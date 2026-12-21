"""Stage-4 special checks: configuration/context scoping, skills, acquisitions, classes & icons."""
from __future__ import annotations

import json
from pathlib import Path
import runpy
import sqlite3
import struct

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_tht_standard
from elden_rag.ingest.tht_icons import audit_tht_icons, bind_tht_icons
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.knowledge_queries import Bound, configurations, routes

_ADAPTER_TEST = runpy.run_path(str(Path(__file__).with_name("test_tht_adapter.py")))
_create_mini_decoded_tht = _ADAPTER_TEST["_create_mini_decoded_tht"]
ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("stale_layer", ["standard", "rag", "detail"])
def test_mount_rejects_per_item_grace_shop_in_any_layer(tmp_path: Path, stale_layer: str) -> None:
    verify = runpy.run_path(str(ROOT / "scripts/verify_tht_integration.py"))["verify_merchant_exclusion"]
    for layer in ("standard", "rag", "detail"):
        if layer == "standard":
            path = tmp_path / "standard.sqlite3"
            table, column = "routes", "method"
        else:
            folder = tmp_path / layer
            folder.mkdir()
            path = folder / "db.sqlite3"
            (folder / "current-manifest.json").write_text(json.dumps({"database_path": path.name}), encoding="utf-8")
            table, column = "acquisitions", "acquisition_type"
        db = sqlite3.connect(path)
        try:
            db.execute(f"CREATE TABLE {table} ({column} TEXT)")
            db.execute(f"INSERT INTO {table} VALUES ('merchant')")
            if layer == stale_layer:
                db.execute(f"INSERT INTO {table} VALUES ('omnipotent_merchant')")
            db.commit()
        finally:
            db.close()
    with pytest.raises(ValueError, match=f"^{stale_layer}: found 1 "):
        verify(tmp_path)


def _write_fake_dds(path: Path, width: int = 1024, height: int = 1024) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = bytearray(128)
    header[0:4] = b"DDS "
    struct.pack_into("<IIII", header, 4, 124, 0x1007, height, width)
    header[84:88] = b"DX10"
    path.write_bytes(bytes(header) + b"\x00" * 64)


def test_stage4_configuration_scoping_pve_pvp_and_skill_route_isolation(tmp_path: Path) -> None:
    decoded = _create_mini_decoded_tht(tmp_path)
    store_path = tmp_path / "stage4.sqlite3"
    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)

    with create_store(store_path) as db:
        writer = Writer(
            db,
            ReleaseSpec(identity=owner, scope="excerpt", languages=("zh-CN",), label_en="THT"),
        )
        import_tht_standard(writer, decoded)
        rel = release_id(owner)

        # Inject a distinct PvP configuration for er:weapon:2000000 to prove shared/pve/pvp separation
        pvp_proof = writer.evidence([{"source": "tht-pvp-test", "revision": "1"}])
        db.execute(
            "INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (rel, "er:weapon:2000000", THT_RELEASE_VERSION, "pvp", "affinity:standard", "standard", 0,
             "stat:pvp-sword-0", 3.5, None, None, pvp_proof),
        )
        db.execute(
            "INSERT INTO measurements VALUES(?,?,?,?,?,?)",
            (rel, "stat:pvp-sword-0", "damage_types", "physical", 75.0, "attack_points"),
        )
        writer.bind("4" * 64, "4" * 64)

        # 1. Same-config checks across affinity, upgrade level & context
        # standard +0 has physical=100; standard +1 has physical=110; heavy +0 has physical=92 & strength scaling=0.65
        assert configurations(
            db, rel, "shared",
            (Bound("damage_types", "physical", "attack_points", ">=", 108),),
            version=THT_RELEASE_VERSION, affinity="standard", level=0,
        ) == []
        assert configurations(
            db, rel, "shared",
            (Bound("damage_types", "physical", "attack_points", ">=", 108),),
            version=THT_RELEASE_VERSION, affinity="standard", level=1,
        ) != []
        # Cannot mix heavy +0 scaling (0.65) with standard +1 physical (110)
        assert configurations(
            db, rel, "shared",
            (
                Bound("scaling", "strength", "factor", ">=", 0.6),
                Bound("damage_types", "physical", "attack_points", ">=", 108),
            ),
            version=THT_RELEASE_VERSION,
        ) == []
        # PvP context strictly isolated from shared context
        assert configurations(
            db, rel, "pvp",
            (Bound("damage_types", "physical", "attack_points", "<=", 80),),
            version=THT_RELEASE_VERSION, affinity="standard", level=0,
        ) == [("er:weapon:2000000", "stat:pvp-sword-0")]
        assert configurations(
            db, rel, "pve",
            (Bound("damage_types", "physical", "attack_points", "<=", 80),),
            version=THT_RELEASE_VERSION,
        ) == []

        # 2. Fixed skill cannot accept compatible ashes (DB trigger enforcement)
        bundle = writer.evidence([{"source": "trigger-test"}])
        with pytest.raises(sqlite3.IntegrityError, match="not replaceable"):
            db.execute(
                "INSERT INTO compatible_ashes VALUES(?,?,?,?,?)",
                (rel, "er:weapon:3120000", "er:gem:12700", "greatsword", bundle),
            )

        # 3. Acquisition routes never mix methods, and omnipotent_merchant is dropped at source
        assert routes(db, rel, "er:goods:2007015", method="dragon_communion_exchange", price=("dragon_heart", 1)) == ["tht:shop:102352"]
        assert routes(db, rel, "er:goods:2007015", method="merchant", price=("dragon_heart", 1)) == []
        assert routes(db, rel, "er:weapon:2000000", method="omnipotent_merchant") == []
        assert routes(db, rel, "er:weapon:2000000", method="merchant", price=("runes", 1000)) == []

        # 4. Recommended gear stays out of starting_items
        extras = json.loads(db.execute("SELECT extras FROM classes WHERE release=? AND entity='er:class:3007'", (rel,)).fetchone()[0])
        assert extras["recommended_weapons"] == []
        origins = {
            (r[0], r[1])
            for r in db.execute("SELECT item, kind FROM item_origins WHERE release=?", (rel,))
        }
        assert ("er:goods:150", "craft") in origins
        assert ("er:goods:20680", "possible_drop") in origins
        assert ("er:weapon:50010000", "starting_equipment") in origins
        assert ("er:accessory:1500", "acquisition") in origins


def test_stage4_icon_audit_ownership_permission_gate_and_digest_verification(tmp_path: Path) -> None:
    decoded = _create_mini_decoded_tht(tmp_path)
    solo_dir = tmp_path / "decoded_icons/solo"
    _write_fake_dds(solo_dir / "MENU_Knowledge_40011-tpf-dcx/MENU_Knowledge_40011.dds", 1024, 1024)
    _write_fake_dds(solo_dir / "MENU_Knowledge_40005-tpf-dcx/MENU_Knowledge_40005.dds", 1024, 1024)

    store_path = tmp_path / "icons.sqlite3"
    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    with create_store(store_path) as db:
        writer = Writer(
            db,
            ReleaseSpec(identity=owner, scope="excerpt", languages=("zh-CN",), label_en="THT"),
        )
        import_tht_standard(writer, decoded)
        audit = audit_tht_icons(db, release_id(owner), decoded / "regulation-bin", solo_dir)

        assert audit["summary"]["mod_native_dds_files"] == 2
        assert audit["summary"]["mod_native_bound_entities"] == 3  # 3120000 + 232000 + 232001 (shared icon!)
        assert audit["summary"]["vanilla_baseline_icon_entities"] >= 1
        assert audit["summary"]["missing_mod_overlay_icons"] == 2  # 40001 and 40012 referenced in fixture without DDS

        # Default permission policy ('local' only, no 'display') MUST block display binding!
        with pytest.raises(ValueError, match="unlicensed"):
            bind_tht_icons(writer, audit, solo_dir, allow_local_display=False)

        # Explicit local-only preview approval binds verified DDS digests and multi-entity shared links
        bound = bind_tht_icons(writer, audit, solo_dir, allow_local_display=True)
        writer.bind("5" * 64, "5" * 64)
        assert bound["assets_bound"] == 2
        assert bound["links_bound"] == 3
        links = db.execute(
            "SELECT entity, asset FROM icon_links WHERE release=? ORDER BY entity",
            (release_id(owner),),
        ).fetchall()
        assert [(r[0], r[1]) for r in links] == [
            ("er:goods:232000", "MENU_Knowledge_40005"),
            ("er:goods:232001", "MENU_Knowledge_40005"),
            ("er:weapon:3120000", "MENU_Knowledge_40011"),
        ]


def test_stage4_missing_or_broken_image_manifest_preserves_text_queries(tmp_path: Path) -> None:
    broken = tmp_path / "broken_images"
    broken.mkdir()
    (broken / "manifest.json").write_text("{not-valid-json", encoding="utf-8")
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        app = create_app(
            SearchService(repo),
            dataset_id="the-hollow-throne",
            entry_images_root=broken,
            mcp_enabled=False,
            ui_enabled=False,
        )
        with TestClient(app) as client:
            catalog = client.post("/v1/catalog", json={})
            search = client.post("/v1/search", json={"query": "Moonveil"})
            assert catalog.status_code == 200
            assert search.status_code == 200
            assert all(item.get("image") is None for item in catalog.json()["items"])
            assert client.get("/media/entry-images/ei-1234567890abcdef/detail/40011.webp").status_code == 404


def test_stage4_replaceable_non_infusable_bow_mounts_compatible_ash(tmp_path: Path) -> None:
    decoded = _create_mini_decoded_tht(tmp_path)
    reg = decoded / "regulation-bin"
    # Inject a non-infusable bow (gemMountType=2, disableGemAttr=1, wepType=51) and a bow ash
    wep_xml = (reg / "EquipParamWeapon.param.xml").read_text(encoding="utf-8")
    wep_xml = wep_xml.replace(
        "  </rows>",
        '    <row id="41000000" originEquipWep="41000000" swordArtsParamId="115" wepType="51" gemMountType="2" disableGemAttr="1" weight="4.0" />\n  </rows>',
    )
    (reg / "EquipParamWeapon.param.xml").write_text(wep_xml, encoding="utf-8")

    gem_xml = (reg / "EquipParamGem.param.xml").read_text(encoding="utf-8")
    gem_xml = gem_xml.replace(
        '    <field name="canMountWep_SwordLarge" type="u8" defaultValue="0" />',
        '    <field name="canMountWep_SwordLarge" type="u8" defaultValue="0" />\n    <field name="canMountWep_BowNormal" type="u8" defaultValue="0" />',
    ).replace(
        "  </rows>",
        '    <row id="40700" swordArtsParamId="127" iconId="8314" canMountWep_BowNormal="1" />\n  </rows>',
    )
    (reg / "EquipParamGem.param.xml").write_text(gem_xml, encoding="utf-8")

    wname_path = decoded / "msg/zhocn/item_dlc02-msgbnd-dcx/WeaponName.fmg.xml"
    wname_path.write_text(
        wname_path.read_text(encoding="utf-8").replace("  </entries>", '    <text id="41000000">长弓</text>\n  </entries>'),
        encoding="utf-8",
    )
    gname_path = decoded / "msg/zhocn/item_dlc02-msgbnd-dcx/GemName.fmg.xml"
    gname_path.write_text(
        gname_path.read_text(encoding="utf-8").replace("  </entries>", '    <text id="40700">战灰：白金射击</text>\n  </entries>'),
        encoding="utf-8",
    )

    store_path = tmp_path / "bow-ash.sqlite3"
    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    with create_store(store_path) as db:
        writer = Writer(db, ReleaseSpec(identity=owner, scope="excerpt", languages=("zh-CN",), label_en="THT"))
        import_tht_standard(writer, decoded)
        writer.bind("6" * 64, "6" * 64)
        rel = release_id(owner)
        row = db.execute("SELECT replaceable FROM defaults WHERE release=? AND weapon='er:weapon:41000000'", (rel,)).fetchone()
        assert row is not None and int(row[0]) == 1
        compat = db.execute(
            "SELECT ash, category FROM compatible_ashes WHERE release=? AND weapon='er:weapon:41000000'",
            (rel,),
        ).fetchall()
        assert [(r[0], r[1]) for r in compat] == [("er:gem:40700", "bow")]
