"""Tests for The Hollow Throne (重回巅峰) runtime RAG/Detail/Catalog projection."""
from __future__ import annotations

import json
from pathlib import Path
import runpy
import sqlite3

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.domain.dataset import Publication, Release, ReleaseSpec
from elden_rag.domain.entry_detail import DatasetDiffSection, StartingClassSection
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_tht_standard
from elden_rag.ingest.tht_diff import compare_tht_against_vanilla
from elden_rag.evaluation.build.tht_projection import project_tht_from_standard
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository

_DIFF_TEST = runpy.run_path(str(Path(__file__).with_name("test_tht_diff.py")))
_ADAPTER_TEST = runpy.run_path(str(Path(__file__).with_name("test_tht_adapter.py")))
_create_mini_decoded_tht = _ADAPTER_TEST["_create_mini_decoded_tht"]
_write_xml = _DIFF_TEST["_write_xml"]
_fmg = _DIFF_TEST["_fmg"]
_param = _DIFF_TEST["_param"]


def _build_mini_stage3_store(tmp_path: Path) -> tuple[Path, Path, Path]:
    decoded = _create_mini_decoded_tht(tmp_path)
    van_params = tmp_path / "van_params"
    van_zh = tmp_path / "van_zh"
    van_en = tmp_path / "van_en"

    # Copy all standard regulation-bin tables to vanilla baseline, then revert Mod-only changes:
    # - remove Mod-new 3120000 (Storm King Sword)
    # - keep 2000000 (Longsword) & 2000100 identical -> truly unchanged!
    # - revert SpEffectParam#9001 & EquipParamAccessory#1500 -> truly modified!
    # - revert CharaInitParam#3007 arrowNum -> truly modified!
    van_params.mkdir(parents=True, exist_ok=True)
    for xml_file in (decoded / "regulation-bin").glob("*.param.xml"):
        (van_params / xml_file.name).write_text(xml_file.read_text(encoding="utf-8"), encoding="utf-8")

    mod_wep_xml = (decoded / "regulation-bin/EquipParamWeapon.param.xml").read_text(encoding="utf-8")
    van_wep_lines = [ln for ln in mod_wep_xml.splitlines() if 'id="3120000"' not in ln]
    (van_params / "EquipParamWeapon.param.xml").write_text("\n".join(van_wep_lines) + "\n", encoding="utf-8")

    _write_xml(
        van_params / "EquipParamAccessory.param.xml",
        _param([("weight", "f32", "0.8"), ("refId", "s32", "9001")], [{"id": 1500, "weight": 0.8, "refId": 9001}]),
    )
    _write_xml(
        van_params / "SpEffectParam.param.xml",
        _param([("physicsAttackPowerRate", "f32", "1.0")], [{"id": 9001, "physicsAttackPowerRate": 1.0}]),
    )
    _write_xml(
        van_params / "CharaInitParam.param.xml",
        _param(
            [("soulLv", "s16", "9"), ("equip_Arrow", "s32", "-1"), ("arrowNum", "s16", "0")],
            [{"id": 3007, "equip_Arrow": 50010000, "arrowNum": 20}],
        ),
    )
    _write_xml(van_zh / "WeaponName.fmg.xml", _fmg([(2000000, "长剑"), (50010000, "火箭")]))
    _write_xml(van_zh / "WeaponCaption.fmg.xml", _fmg([(2000000, "常见直剑。")]))
    _write_xml(van_en / "WeaponName.fmg.xml", _fmg([(2000000, "Longsword"), (50010000, "Fire Arrow")]))
    _write_xml(van_zh / "ProtectorName.fmg.xml", _fmg([(10000, "武士兜")]))
    _write_xml(van_en / "ProtectorName.fmg.xml", _fmg([(10000, "Land of Reeds Helm")]))
    _write_xml(van_zh / "AccessoryName.fmg.xml", _fmg([(1500, "化身护符")]))
    _write_xml(van_zh / "AccessoryCaption.fmg.xml", _fmg([(1500, "强化百相化身。")]))
    _write_xml(van_en / "AccessoryName.fmg.xml", _fmg([(1500, "Avatar Talisman")]))
    _write_xml(van_zh / "GR_MenuText.fmg.xml", _fmg([(288107, "武士")]))
    _write_xml(van_en / "GR_MenuText.fmg.xml", _fmg([(288107, "Samurai")]))

    store_path = tmp_path / "standard-review.sqlite3"
    base_rel = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    mod_rel = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)

    with create_store(store_path) as db:
        bw = Writer(
            db,
            Publication(
                identity=base_rel, scope="excerpt", languages=("zh-CN", "en"), label_en="Base Game",
                rag_sha256="a" * 64, detail_sha256="b" * 64,
            ),
        )
        src_ref = json.dumps([{"source_id": "base:test", "revision": "1.17.1"}])
        for row in [
            {"entity_id": "er:weapon:2000000", "game_id": "Weapon:2000000", "entity_type": "weapon", "subcategory": "weapon",
             "name_zh": "长剑", "name_en": "Longsword", "name_zh_normalized": "长剑", "name_en_normalized": "longsword",
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0, "description": "常见直剑。",
             "verification_status": "verified", "source_refs_json": src_ref},
            {"entity_id": "er:weapon:50010000", "game_id": "Weapon:50010000", "entity_type": "weapon", "subcategory": "arrow",
             "name_zh": "火箭", "name_en": "Fire Arrow", "name_zh_normalized": "火箭", "name_en_normalized": "fire arrow",
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0, "description": "",
             "verification_status": "verified", "source_refs_json": src_ref},
            {"entity_id": "er:protector:10000", "game_id": "Protector:10000", "entity_type": "armor", "subcategory": "armor",
             "name_zh": "武士兜", "name_en": "Land of Reeds Helm", "name_zh_normalized": "武士兜", "name_en_normalized": "land of reeds helm",
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0, "description": "",
             "verification_status": "verified", "source_refs_json": src_ref},
            {"entity_id": "er:accessory:1500", "game_id": "Accessory:1500", "entity_type": "talisman", "subcategory": "talisman",
             "name_zh": "化身护符", "name_en": "Avatar Talisman", "name_zh_normalized": "化身护符", "name_en_normalized": "avatar talisman",
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0, "description": "强化百相化身。",
             "verification_status": "verified", "source_refs_json": src_ref},
            {"entity_id": "er:class:3007", "game_id": "CharaInit:3007", "entity_type": "class", "subcategory": "class",
             "name_zh": "武士", "name_en": "Samurai", "name_zh_normalized": "武士", "name_en_normalized": "samurai",
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0, "description": "",
             "verification_status": "verified", "source_refs_json": src_ref},
            {"entity_id": "er:goods:232000", "game_id": "Goods:232000", "entity_type": "spirit_ash", "subcategory": "spirit_ash",
             "name_zh": "离群野狼的骨灰", "name_en": "Lone Wolf Ashes", "name_zh_normalized": "离群野狼的骨灰", "name_en_normalized": "lone wolf ashes",
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0, "description": "",
             "verification_status": "verified", "source_refs_json": src_ref},
        ]:
            bw.entity(row)

        mw = Writer(
            db,
            ReleaseSpec(
                identity=mod_rel, baseline=base_rel, scope="overlay",
                languages=("zh-CN", "zh-Hant"), label_en="The Hollow Throne Mod",
            ),
        )
        import_tht_standard(mw, decoded)
        review = compare_tht_against_vanilla(
            base_writer=bw,
            mod_writer=mw,
            vanilla_param_dir=van_params,
            vanilla_zh_dir=van_zh,
            vanilla_en_dir=van_en,
            mod_decoded_root=decoded,
        )
        mw.bind("c" * 64, "d" * 64)

    review_path = tmp_path / "review-manifest.json"
    review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    return decoded, store_path, review_path


def test_tht_projection_builds_servable_rag_detail_catalog_and_filters_omnipotent_merchant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    decoded, store_path, review_path = _build_mini_stage3_store(tmp_path)
    out_dir = tmp_path / "release_out"

    result = project_tht_from_standard(
        standard_store_path=store_path,
        review_manifest_path=review_path,
        output_dir=out_dir,
        release_version=THT_RELEASE_VERSION,
        prepare_serving=True,
        build_vectors=False,
    )

    assert result["dataset_id"] == "the-hollow-throne"
    rag_manifest = json.loads((out_dir / "rag/current-manifest.json").read_text(encoding="utf-8"))
    detail_manifest = json.loads((out_dir / "detail/current-manifest.json").read_text(encoding="utf-8"))
    assert detail_manifest["rag_baseline"]["build_id"] == rag_manifest["active_build_id"]
    assert detail_manifest["rag_baseline"]["database_sha256"] == rag_manifest["database_sha256"]

    # Verify strict database hygiene: zero tombstones, zero omnipotent_merchant, strict dataset ownership
    detail_db_path = out_dir / "detail" / detail_manifest["database_path"]
    with sqlite3.connect(detail_db_path) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT COUNT(*) FROM entities WHERE entity_type='tombstone'").fetchone()[0] == 0
        acq_types = {r[0] for r in db.execute("SELECT DISTINCT acquisition_type FROM acquisitions")}
        assert "omnipotent_merchant" not in acq_types
        assert "dragon_communion_exchange" in acq_types

        # Validate strict Pydantic contracts on all enrichments
        for kind, raw in db.execute("SELECT kind, section_json FROM entry_enrichments"):
            payload = json.loads(raw)
            if kind == "dataset_diff":
                DatasetDiffSection.model_validate(payload)
            elif kind == "starting_class":
                StartingClassSection.model_validate(payload)

    # Verify ReadOnlyRepository ownership check and end-to-end FastAPI search/catalog/detail
    with ReadOnlyRepository.open_current(out_dir / "rag") as repo:
        assert repo.has_foreign_chunk_sources("the-hollow-throne") is False

    service = SearchService.open(
        output_root=out_dir / "rag",
        detail_output_root=out_dir / "detail",
        config_path=Path("config/rag/local-full.toml"),
        project_root=Path("."),
        data_root=decoded,
    )
    app = None
    try:
        app = create_app(
            service,
            output_root=out_dir / "rag",
            detail_output_root=out_dir / "detail",
            config_path=Path("config/rag/local-full.toml"),
            project_root=Path("."),
            dataset_id="the-hollow-throne",
            ui_enabled=False,
            ui_default_entry=False,
            mcp_enabled=False,
        )
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            client.headers["Via"] = "edge"
            # Five-tier catalog filtering
            cat_all = client.post("/v1/catalog", json={}).json()
            cat_added = client.post("/v1/catalog", json={"mod_diff": "added"}).json()
            cat_modified = client.post("/v1/catalog", json={"mod_diff": "modified"}).json()
            cat_changed = client.post("/v1/catalog", json={"mod_diff": "changed"}).json()
            cat_unchanged = client.post("/v1/catalog", json={"mod_diff": "unchanged"}).json()
            assert cat_all["total"] >= 8
            assert any(item["id"] == "er:weapon:3120000" for item in cat_added["items"])
            assert any(item["id"] == "er:goods:232000" for item in cat_added["items"])  # Reused ID replacement -> added!
            assert any(item["id"] == "er:accessory:1500" for item in cat_modified["items"])
            assert cat_changed["total"] == cat_added["total"] + cat_modified["total"]
            assert any(item["id"] == "er:protector:10000" for item in cat_unchanged["items"])
            cat_partial = client.post("/v1/catalog", json={"mod_diff": "partial"}).json()
            assert any(item["id"] == "er:weapon:2000000" for item in cat_partial["items"])

            # Search: Simplified Chinese, Traditional Chinese alias, reviewed inherited English
            for query, expected_id in [
                ("风暴王剑", "er:weapon:3120000"),
                ("風暴王劍", "er:weapon:3120000"),
                ("Longsword", "er:weapon:2000000"),
                ("梅琳娜", "er:goods:232000"),
            ]:
                resp = client.post("/v1/search", json={"query": query})
                assert resp.status_code == 200
                hits = [r["entity_id"] for g in resp.json()["groups"] for r in g["results"]]
                assert expected_id in hits, f"query={query!r} missed {expected_id} in {hits}"

            public_class = client.get("/v1/entries/er:class:3007/detail").json()
            assert public_class["entry"]["entity_id"] == "er:class:3007"
            assert public_class["entry"]["description"] is None
            assert not any(s["kind"] == "starting_class" for s in public_class["sections"])
            assert "er:weapon:50010000" not in json.dumps(public_class)
            public_weapon = client.get("/v1/entries/er:weapon:2000000/detail").json()
            assert public_weapon["entry"]["name_en"] == "Longsword"
            assert public_weapon["weapon_affinities"] is None
            assert client.get("/v1/entries/er:goods:232000/detail").json()["reinforcement"] is None

            del client.headers["Via"]
            d_class = client.get("/v1/entries/er:class:3007/detail").json()
            sc_sec = next(s for s in d_class["sections"] if s["kind"] == "starting_class")
            assert sc_sec["data"]["dataset_id"] == "the-hollow-throne"
            assert any(eq["entity_id"] == "er:weapon:50010000" and eq["quantity"] == 15 for eq in sc_sec["data"]["starting_equipment"])

            d_wep = client.get("/v1/entries/er:weapon:2000000/detail").json()
            assert d_wep["entry"]["name_en"] == "Longsword"
            assert d_wep["weapon_affinities"] is not None
            assert len(d_wep["weapon_affinities"]["variants"]) == 2
            skill_sec = next(s for s in d_wep["sections"] if s["kind"] == "skill")
            assert skill_sec["availability"] == "available"

            d_melina = client.get("/v1/entries/er:goods:232000/detail").json()
            assert d_melina["entry"]["name_en"] is None  # Reused ID must NOT inherit Lone Wolf Ashes!
            assert d_melina["reinforcement"] is not None
            assert len(d_melina["reinforcement"]["variants"]) == 2
    finally:
        service.close()
        if app is not None and hasattr(app.state, "detail_projection_service") and app.state.detail_projection_service:
            app.state.detail_projection_service.close()
        if app is not None and hasattr(app.state, "catalog_service") and app.state.catalog_service:
            app.state.catalog_service.close()


def test_tht_projection_normalizes_flag_gated_recipes_to_schema_v2_unmapped(tmp_path: Path) -> None:
    _decoded, store_path, review_path = _build_mini_stage3_store(tmp_path)
    # Mark recipe as flag_gated (as produced by tht_adapter for event-flag-locked cookbooks)
    with sqlite3.connect(store_path) as db, db:
        db.execute("UPDATE crafts SET unlock_flag=67000, unlock_status='flag_gated', unlock_item=NULL")
    out_dir = tmp_path / "flag_gated_out"
    project_tht_from_standard(
        standard_store_path=store_path,
        review_manifest_path=review_path,
        output_dir=out_dir,
        release_version=THT_RELEASE_VERSION,
        prepare_serving=False,
        build_vectors=False,
    )
    detail_manifest = json.loads((out_dir / "detail/current-manifest.json").read_text(encoding="utf-8"))
    with sqlite3.connect(out_dir / "detail" / detail_manifest["database_path"]) as db:
        rows = db.execute("SELECT unlock_event_flag, unlock_status, unlock_entity_id FROM recipes").fetchall()
        assert rows and all(r == (67000, "unmapped", None) for r in rows)


def test_tht_projection_dedups_goods_appearance_and_preserves_old_ids_diff_routes_and_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    decoded = _create_mini_decoded_tht(tmp_path)
    reg = decoded / "regulation-bin"
    zh_item = decoded / "msg/zhocn/item_dlc02-msgbnd-dcx"

    _write_xml(
        reg / "EquipParamGoods.param.xml",
        _param(
            [
                ("goodsType", "u8", "0"),
                ("isConsume", "u8", "0"),
                ("consumeMP", "s16", "-1"),
                ("consumeHP", "s16", "-1"),
                ("reinforceGoodsId", "s32", "-1"),
                ("appearanceReplaceItemId", "s32", "-1"),
                ("refId_default", "s32", "-1"),
                ("iconId", "u16", "2000"),
            ],
            [
                {"id": 2007015, "goodsType": 5, "iconId": 40012},
                {"id": 20680, "goodsType": 2, "iconId": 2100},
                {"id": 150, "goodsType": 0, "isConsume": 1, "iconId": 2101},
                {"id": 232000, "goodsType": 7, "consumeMP": 100, "reinforceGoodsId": 232001, "iconId": 40005},
                {"id": 232001, "goodsType": 7, "consumeMP": 105, "reinforceGoodsId": -1, "iconId": 40005},
                {"id": 100, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 170, "iconId": 1},
                {"id": 170, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1, "iconId": 575},
                {"id": 111, "goodsType": 0, "isConsume": 1, "appearanceReplaceItemId": 183, "iconId": 8},
                {"id": 183, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1, "iconId": 675},
            ],
        ),
    )
    _write_xml(
        reg / "ItemLotParam_map.param.xml",
        _param(
            [("lotItemId01", "s32", "0"), ("lotItemCategory01", "s32", "0"), ("lotItemNum01", "u16", "0"), ("getItemFlagId", "u32", "0")],
            [
                {"id": 100100, "lotItemId01": 100, "lotItemCategory01": 1, "lotItemNum01": 1, "getItemFlagId": 8100},
                {"id": 100170, "lotItemId01": 170, "lotItemCategory01": 1, "lotItemNum01": 1, "getItemFlagId": 8170},
            ],
        ),
    )
    _write_xml(
        zh_item / "GoodsName.fmg.xml",
        _fmg([
            (2007015, "贝勒的灾暴"), (20680, "罗亚果实"), (150, "火焰壶"),
            (232000, "梅琳娜"), (232001, "梅琳娜＋１"),
            (100, "褪色者勾指"), (170, "褪色者勾指"),
            (111, "溃烂血指"), (183, "溃烂血指"),
        ]),
    )
    _write_xml(
        zh_item / "GoodsCaption.fmg.xml",
        _fmg([
            (100, "多人联机游玩专用道具。写下协助召唤记号。"),
            (170, "多人联机游玩专用道具。写下协助召唤记号。"),
            (111, "多人联机游玩专用道具。能尝试入侵其他世界。"),
            (183, "多人联机游玩专用道具。能尝试入侵其他世界。"),
        ]),
    )

    van_params = tmp_path / "van_params"
    van_zh = tmp_path / "van_zh"
    van_en = tmp_path / "van_en"
    van_params.mkdir(parents=True, exist_ok=True)
    for xml_file in reg.glob("*.param.xml"):
        (van_params / xml_file.name).write_text(xml_file.read_text(encoding="utf-8"), encoding="utf-8")
    _write_xml(van_zh / "GoodsName.fmg.xml", _fmg([(100, "褪色者勾指"), (170, "褪色者勾指"), (111, "溃烂血指"), (183, "溃烂血指")]))
    _write_xml(
        van_zh / "GoodsCaption.fmg.xml",
        _fmg([
            (100, "多人联机游玩专用道具。写下协助召唤记号。"),
            (170, "多人联机游玩专用道具。写下协助召唤记号。"),
            (111, "多人联机游玩专用道具。能尝试入侵其他世界。"),
            (183, "多人联机游玩专用道具。能尝试入侵其他世界。"),
        ]),
    )
    _write_xml(
        van_en / "GoodsName.fmg.xml",
        _fmg([
            (100, "Tarnished's Furled Finger"),
            (170, "Tarnished's Furled Finger"),
            (111, "Festering Bloody Finger"),
            (183, "Festering Bloody Finger"),
        ]),
    )

    store_path = tmp_path / "standard-dedup.sqlite3"
    base_rel = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    mod_rel = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    src_ref = json.dumps([{"source_id": "base:test", "revision": "1.17.1"}])

    with create_store(store_path) as db:
        bw = Writer(
            db,
            Publication(
                identity=base_rel, scope="excerpt", languages=("zh-CN", "en"), label_en="Base Game",
                rag_sha256="a" * 64, detail_sha256="b" * 64,
            ),
        )
        for gid, gkind, gzh, gen, gdesc in [
            ("er:goods:100", "item", "褪色者勾指", "Tarnished's Furled Finger", "多人联机游玩专用道具。写下协助召唤记号。"),
            ("er:goods:170", "item", "褪色者勾指", "Tarnished's Furled Finger", "多人联机游玩专用道具。写下协助召唤记号。"),
            ("er:goods:111", "consumable", "溃烂血指", "Festering Bloody Finger", "多人联机游玩专用道具。能尝试入侵其他世界。"),
            ("er:goods:183", "item", "溃烂血指", "Festering Bloody Finger", "多人联机游玩专用道具。能尝试入侵其他世界。"),
        ]:
            bw.entity({
                "entity_id": gid, "game_id": f"Goods:{gid.rsplit(':', 1)[1]}", "entity_type": gkind,
                "subcategory": "items.multiplayer", "name_zh": gzh, "name_en": gen,
                "name_zh_normalized": gzh, "name_en_normalized": gen.lower(),
                "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0,
                "description": gdesc, "verification_status": "verified", "source_refs_json": src_ref,
            })

        mw = Writer(
            db,
            ReleaseSpec(
                identity=mod_rel, baseline=base_rel, scope="overlay",
                languages=("zh-CN", "zh-Hant"), label_en="The Hollow Throne Mod",
            ),
        )
        import_tht_standard(mw, decoded)
        review = compare_tht_against_vanilla(
            base_writer=bw,
            mod_writer=mw,
            vanilla_param_dir=van_params,
            vanilla_zh_dir=van_zh,
            vanilla_en_dir=van_en,
            mod_decoded_root=decoded,
        )
        mw.bind("c" * 64, "d" * 64)

    review_path = tmp_path / "review-dedup.json"
    review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    out_dir = tmp_path / "release_dedup"
    project_tht_from_standard(
        standard_store_path=store_path,
        review_manifest_path=review_path,
        output_dir=out_dir,
        release_version=THT_RELEASE_VERSION,
        prepare_serving=True,
        build_vectors=False,
    )

    service = SearchService.open(
        output_root=out_dir / "rag",
        detail_output_root=out_dir / "detail",
        config_path=Path("config/rag/local-full.toml"),
        project_root=Path("."),
        data_root=decoded,
    )
    app = None
    try:
        app = create_app(
            service,
            output_root=out_dir / "rag",
            detail_output_root=out_dir / "detail",
            config_path=Path("config/rag/local-full.toml"),
            project_root=Path("."),
            dataset_id="the-hollow-throne",
            ui_enabled=False,
            ui_default_entry=False,
            mcp_enabled=False,
        )
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            client.headers["Via"] = "edge"
            # 1. Catalog groups 100 & 170 into one primary entry, keeps 111 & 183 separate
            cat_finger = client.post("/v1/catalog", json={"query": "褪色者勾指"}).json()
            assert cat_finger["total"] == 1
            assert [i["id"] for i in cat_finger["items"]] == ["er:goods:100"]

            cat_blood = client.post("/v1/catalog", json={"query": "溃烂血指"}).json()
            assert cat_blood["total"] == 2
            assert {i["id"] for i in cat_blood["items"]} == {"er:goods:111", "er:goods:183"}

            # 2. Search returns a single deduplicated result for 褪色者勾指 (and article link maps old ID 170 -> 100)
            s_resp = client.post("/v1/search", json={"query": "褪色者勾指", "limit": 10}).json()
            s_ids = [r["entity_id"] for g in s_resp["groups"] for r in g["results"]]
            assert s_ids.count("er:goods:100") == 1
            assert "er:goods:170" not in s_ids
            assert app.state.catalog_service.article_links.get("er:goods:170") == "er:goods:100"

            # 3. Primary detail aggregates both member records' raw routes in DB while filtering unactionable tech placeholders from public output
            d_100 = client.get("/v1/entries/er:goods:100/detail").json()
            assert d_100["entry"]["identity_id"] == "er:identity:entry:the-hollow-throne:goods-appearance:100"
            assert d_100["entry"]["identity_primary"] is True
            raw_acqs = [
                r["acquisition_id"]
                for r in service.repository.iter_acquisitions()
                if r["entity_id"] in {"er:goods:100", "er:goods:170"}
            ]
            assert {"tht:map_lot:100100:1", "tht:map_lot:100170:1"} <= set(raw_acqs)
            acq_sec = next(s for s in d_100["sections"] if s["kind"] == "acquisition")
            assert acq_sec["availability"] == "no_data" and acq_sec["data"] is None
            assert client.get("/v1/entities/er:goods:170").status_code == 404
            public_member = client.get("/v1/entries/er:goods:170/detail")
            assert public_member.status_code == 200
            assert public_member.json()["entry"]["entity_id"] == "er:goods:170"
            assert "the-hollow-throne:EquipParamGoods" not in public_member.text

            del client.headers["Via"]
            d_100 = client.get("/v1/entries/er:goods:100/detail").json()
            diff_100 = next(s for s in d_100["sections"] if s["kind"] == "dataset_diff")
            assert diff_100["data"]["status"] == "unchanged"
            assert diff_100["data"]["paired_entity_id"] == "er:goods:100"

            # 4. Old link er:goods:170 stays 200 OK with preserved original ID, identity, sources & dataset_diff
            leg_170 = client.get("/v1/entities/er:goods:170")
            assert leg_170.status_code == 200 and leg_170.json()["status"] == "found"
            d_170_resp = client.get("/v1/entries/er:goods:170/detail")
            assert d_170_resp.status_code == 200
            d_170 = d_170_resp.json()
            assert d_170["entry"]["entity_id"] == "er:goods:170"
            assert d_170["entry"]["identity_id"] == "er:identity:entry:the-hollow-throne:goods-appearance:100"
            assert d_170["entry"]["identity_primary"] is False
            overview_170 = next(s for s in d_170["sections"] if s["kind"] == "overview")
            src_170 = {r["source_id"] for r in overview_170["source_refs"]}
            assert {"the-hollow-throne:EquipParamGoods:100", "the-hollow-throne:EquipParamGoods:170"} <= src_170
            diff_170 = next(s for s in d_170["sections"] if s["kind"] == "dataset_diff")
            assert diff_170["data"]["status"] == "unchanged"
            assert diff_170["data"]["paired_entity_id"] == "er:goods:170"
    finally:
        service.close()
        if app is not None and hasattr(app.state, "detail_projection_service") and app.state.detail_projection_service:
            app.state.detail_projection_service.close()
        if app is not None and hasattr(app.state, "catalog_service") and app.state.catalog_service:
            app.state.catalog_service.close()
