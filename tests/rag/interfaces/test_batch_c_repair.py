"""Batch C tests: controlled image permission mapping, vanilla skill/manifest rebinding, and /v1/entries/summary."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from elden_rag.ingest.image_mapping import (
    audit_armor_variants,
    build_cross_dataset_image_mapping,
    build_skill_image_bindings,
    rebind_image_manifest,
)
from elden_rag.storage.entry_images import EntryImageStore


def _write_fake_image_pack(
    root: Path,
    *,
    asset_version: str,
    rag_build_id: str,
    detail_build_ids: list[str],
    entries: dict[str, dict[str, Any]],
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for kind in ("thumb", "detail"):
        (root / asset_version / kind).mkdir(parents=True, exist_ok=True)
    for binding in entries.values():
        variants = [binding, *(binding.get("alternatives") or ())]
        for var in variants:
            for key in ("thumbnail", "detail"):
                url = var[key]["url"]
                rel = url.split(f"/media/entry-images/{asset_version}/", 1)[1]
                target = root / asset_version / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"RIFF\x00\x00\x00\x00WEBPVP8 ")
    manifest_path = root / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "asset_version": asset_version,
                "rag_build_id": rag_build_id,
                "detail_build_ids": detail_build_ids,
                "entries": entries,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return manifest_path


def _img_binding(version: str, code: str, *, alts: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "thumbnail": {"url": f"/media/entry-images/{version}/thumb/{code}.webp", "width": 160, "height": 160},
        "detail": {"url": f"/media/entry-images/{version}/detail/{code}.webp", "width": 1024, "height": 1024},
    }
    if alts:
        out["alternatives"] = alts
    return out


def test_skill_bindings_armor_audit_and_manifest_rebind(tmp_path: Path) -> None:
    ver = "ei-0123456789abcdef"
    source_entries = {
        "er:gem:100": _img_binding(ver, "00100"),
        "er:weapon:200": _img_binding(ver, "00200"),
        "er:weapon:300": _img_binding(ver, "00300"),
        "er:weapon:301": _img_binding(ver, "00301"),
        "er:protector:5000": _img_binding(
            ver,
            "05000",
            alts=[
                {"label": "男式外观", **_img_binding(ver, "05000")},
                {"label": "女式外观", **_img_binding(ver, "05001")},
            ],
        ),
    }
    bindings, audit = build_skill_image_bindings(
        skill_entity_ids=["er:skill:1", "er:skill:2", "er:skill:3"],
        weapon_skill_relations=[
            # Skill 1 has direct Ash of War (tier 1) and also multiple weapons
            {"skill_entity_id": "er:skill:1", "weapon_entity_id": "er:weapon:300", "binding_kind": "default", "gem_entity_ids": ["er:gem:100"]},
            {"skill_entity_id": "er:skill:1", "weapon_entity_id": "er:weapon:301", "binding_kind": "default", "gem_entity_ids": ["er:gem:100"]},
            # Skill 2 has no ash, unique weapon 200 (tier 2)
            {"skill_entity_id": "er:skill:2", "weapon_entity_id": "er:weapon:200", "binding_kind": "default", "gem_entity_ids": []},
            # Skill 3 has two weapons with distinct icons and no ash -> must stay unmapped!
            {"skill_entity_id": "er:skill:3", "weapon_entity_id": "er:weapon:300", "binding_kind": "default", "gem_entity_ids": []},
            {"skill_entity_id": "er:skill:3", "weapon_entity_id": "er:weapon:301", "binding_kind": "default", "gem_entity_ids": []},
        ],
        source_entries=source_entries,
    )
    assert bindings["er:skill:1"]["source_entity_id"] == "er:gem:100"
    assert bindings["er:skill:1"]["verification_basis"] == "skill_direct_ash"
    assert bindings["er:skill:2"]["source_entity_id"] == "er:weapon:200"
    assert bindings["er:skill:2"]["verification_basis"] == "skill_unique_weapon"
    assert "er:skill:3" not in bindings
    assert audit["counts"]["ambiguous_multiple_weapons"] == 1

    armor_audit = audit_armor_variants(
        source_entries=source_entries,
        protector_param_rows={"5000": {"iconIdM": "5000", "iconIdF": "5001"}},
    )
    assert armor_audit["armor_with_alternatives_count"] == 1
    assert armor_audit["armor_distinct_mf_without_alternatives_count"] == 0

    # Rebind manifest without copying WebP assets
    src_manifest = _write_fake_image_pack(
        tmp_path / "vanilla",
        asset_version=ver,
        rag_build_id="p1-old",
        detail_build_ids=["p5-old"],
        entries=source_entries,
    )
    rebound_manifest = tmp_path / "vanilla" / "manifest-rebound.json"
    info = rebind_image_manifest(
        source_manifest_path=src_manifest,
        target_rag_build_id="p1-new",
        target_detail_build_ids=["p5-new"],
        extra_entries={"er:skill:1": source_entries["er:gem:100"]},
        output_manifest_path=rebound_manifest,
    )
    assert info["added_entry_count"] == 1
    assert info["rag_build_id"] == "p1-new"
    rebound_data = json.loads(rebound_manifest.read_text(encoding="utf-8"))
    assert "er:skill:1" in rebound_data["entries"]


def test_controlled_mapping_store_security_precedence_and_pure_mapping_mode(tmp_path: Path) -> None:
    van_ver = "ei-aaaaaaaaaaaaaaaa"
    mod_ver = "ei-bbbbbbbbbbbbbbbb"
    van_entries = {
        "er:weapon:1": _img_binding(van_ver, "00001"),
        "er:goods:232000": _img_binding(van_ver, "02320"),
        "er:protector:5000": _img_binding(
            van_ver,
            "05000",
            alts=[
                {"label": "男式外观", **_img_binding(van_ver, "05000")},
                {"label": "女式外观", **_img_binding(van_ver, "05001")},
            ],
        ),
    }
    van_manifest = _write_fake_image_pack(
        tmp_path / "vanilla",
        asset_version=van_ver,
        rag_build_id="p1-van",
        detail_build_ids=["p5-van"],
        entries=van_entries,
    )
    van_store = EntryImageStore(tmp_path / "vanilla", rag_build_id="p1-van")

    # Mod native pack owns er:goods:232000 (replaced ash: Melina)
    mod_entries = {
        "er:goods:232000": _img_binding(mod_ver, "40005"),
    }
    _write_fake_image_pack(
        tmp_path / "tht",
        asset_version=mod_ver,
        rag_build_id="p1-tht",
        detail_build_ids=["p5-tht"],
        entries=mod_entries,
    )

    mapping_doc, mreport = build_cross_dataset_image_mapping(
        target_dataset="the-hollow-throne",
        target_release="tht-v1",
        target_rag_build_id="p1-tht",
        target_detail_build_ids=["p5-tht"],
        source_manifest_path=van_manifest,
        target_entities=[
            {"entity_id": "er:weapon:1"},
            {"entity_id": "er:goods:232000"},
            {"entity_id": "er:protector:5000"},
            {"entity_id": "er:weapon:999999"},
        ],
        identity_relations={
            "er:weapon:1": ("same_entity", "er:weapon:1"),
            "er:goods:232000": ("replaced", "er:goods:232000"),
            "er:protector:5000": ("same_entity", "er:protector:5000"),
            "er:weapon:999999": ("added", None),
        },
        target_icon_ids={"er:weapon:1": 1, "er:protector:5000": 5000},
        source_icon_ids={"er:weapon:1": 1, "er:protector:5000": 5000},
        native_entity_ids={"er:goods:232000"},
    )
    assert "er:weapon:1" in mapping_doc["entries"]
    assert "er:protector:5000" in mapping_doc["entries"]
    assert "er:goods:232000" not in mapping_doc["entries"]
    assert "er:weapon:999999" not in mapping_doc["entries"]
    assert mreport["counts"]["blocked_relation:added"] == 1

    mapping_path = tmp_path / "tht" / "image-mapping.json"
    mapping_path.write_text(json.dumps(mapping_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    tht_store = EntryImageStore(
        tmp_path / "tht",
        rag_build_id="p1-tht",
        api_prefix="/datasets/the-hollow-throne",
        dataset_id="the-hollow-throne",
        mapping_manifest_path=mapping_path,
        source_stores={"eldenring": van_store},
    )
    # 1. Native icon wins and uses dataset prefix
    melina_img = tht_store.get("er:goods:232000", build_id="p5-tht")
    assert melina_img is not None
    assert melina_img.thumbnail.url.startswith("/datasets/the-hollow-throne/media/entry-images/")

    # 2. Controlled mapped icon reuses vanilla /media/ URL (no duplication)
    wep_img = tht_store.get("er:weapon:1", build_id="p5-tht")
    assert wep_img is not None
    assert wep_img.thumbnail.url.startswith(f"/media/entry-images/{van_ver}/")

    # 3. Unverified alternatives are NOT implicitly inherited from vanilla
    armor_img = tht_store.get("er:protector:5000", build_id="p5-tht")
    assert armor_img is not None
    assert armor_img.alternatives == ()

    # 4. Wrong build_id returns None
    assert tht_store.get("er:weapon:1", build_id="p5-wrong") is None

    # 5. Pure mapping mode (no native manifest.json, e.g. Convergence) works cleanly
    conv_doc, _ = build_cross_dataset_image_mapping(
        target_dataset="convergence",
        target_release="conv-v1",
        target_rag_build_id="p1-conv",
        target_detail_build_ids=["p5-conv"],
        source_manifest_path=van_manifest,
        target_entities=[{"entity_id": "er:weapon:1"}],
        identity_relations={"er:weapon:1": ("same_entity", "er:weapon:1")},
    )
    assert not conv_doc["entries"]
    conv_doc, _ = build_cross_dataset_image_mapping(
        target_dataset="convergence",
        target_release="conv-v1",
        target_rag_build_id="p1-conv",
        target_detail_build_ids=["p5-conv"],
        source_manifest_path=van_manifest,
        target_entities=[{"entity_id": "er:weapon:1"}],
        identity_relations={"er:weapon:1": ("same_entity", "er:weapon:1")},
        target_icon_ids={"er:weapon:1": 1},
        source_icon_ids={"er:weapon:1": 1},
    )
    conv_map_path = tmp_path / "conv-mapping.json"
    conv_map_path.write_text(json.dumps(conv_doc), encoding="utf-8")
    conv_store = EntryImageStore(
        None,
        rag_build_id="p1-conv",
        api_prefix="/datasets/convergence",
        dataset_id="convergence",
        mapping_manifest_path=conv_map_path,
        source_stores={"eldenring": van_store},
    )
    assert conv_store.get("er:weapon:1", build_id="p5-conv") is not None
    assert conv_store.file(van_ver, "thumb", "00001.webp") is None  # served by base app, not child

    wrong_icon = json.loads(conv_map_path.read_bytes())
    wrong_icon["entries"]["er:weapon:1"]["icon_id"] = 2
    conv_map_path.write_text(json.dumps(wrong_icon), encoding="utf-8")
    with pytest.raises(ValueError, match="verified icon ID"):
        EntryImageStore(
            None, rag_build_id="p1-conv", dataset_id="convergence",
            mapping_manifest_path=conv_map_path, source_stores={"eldenring": van_store},
        )

    # 6. Tampered source_manifest_sha256 rejects the entire mapping
    tampered = dict(conv_doc, source_manifest_sha256="0" * 64)
    tampered_path = tmp_path / "tampered-mapping.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="source_manifest_sha256"):
        EntryImageStore(
            None,
            rag_build_id="p1-conv",
            dataset_id="convergence",
            mapping_manifest_path=tampered_path,
            source_stores={"eldenring": van_store},
        )


def test_entries_summary_endpoint_batch_dedup_limit_and_images(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from elden_rag.interfaces.api import create_app

    entities = {
        "er:weapon:1000000": {
            "entity_id": "er:weapon:1000000",
            "entity_type": "weapon",
            "subcategory": "straight_sword",
            "name_zh": "长剑",
            "name_en": "Longsword",
        },
        "er:weapon:2000000": {
            "entity_id": "er:weapon:2000000",
            "entity_type": "weapon",
            "subcategory": "katana",
            "name_zh": "打刀",
            "name_en": "Uchigatana",
        },
        "er:goods:232000": {
            "entity_id": "er:goods:232000",
            "entity_type": "spirit_ash",
            "subcategory": "spirit_ash",
            "name_zh": "梅琳娜",
            "name_en": None,
        },
    }
    van_ver = "ei-1111222233334444"
    mod_ver = "ei-5555666677778888"
    van_manifest = _write_fake_image_pack(
        tmp_path / "van_imgs",
        asset_version=van_ver,
        rag_build_id="p1-van-test",
        detail_build_ids=[],
        entries={"er:weapon:1000000": _img_binding(van_ver, "00001")},
    )
    _write_fake_image_pack(
        tmp_path / "tht_imgs",
        asset_version=mod_ver,
        rag_build_id="p1-tht-test",
        detail_build_ids=[],
        entries={"er:goods:232000": _img_binding(mod_ver, "40005")},
    )
    mapping_doc, _ = build_cross_dataset_image_mapping(
        target_dataset="the-hollow-throne",
        target_release="tht-v1",
        target_rag_build_id="p1-tht-test",
        target_detail_build_ids=[],
        source_manifest_path=van_manifest,
        target_entities=[{"entity_id": "er:weapon:1000000"}, {"entity_id": "er:goods:232000"}],
        identity_relations={
            "er:weapon:1000000": ("same_entity", "er:weapon:1000000"),
            "er:goods:232000": ("replaced", "er:goods:232000"),
        },
        target_icon_ids={"er:weapon:1000000": 1},
        source_icon_ids={"er:weapon:1000000": 1},
        native_entity_ids={"er:goods:232000"},
    )
    mapping_path = tmp_path / "tht_imgs" / "image-mapping.json"
    mapping_path.write_text(json.dumps(mapping_doc), encoding="utf-8")

    def _make_stub_service(bid: str) -> Any:
        repo = SimpleNamespace(
            build_id=bid,
            get_entities_many=lambda ids: {eid: entities[eid] for eid in ids if eid in entities},
        )
        return SimpleNamespace(repository=repo, vector_retriever=None, profile="local-full")

    van_app = create_app(
        _make_stub_service("p1-van-test"),
        ui_enabled=False,
        ui_default_entry=False,
        detail_enabled=False,
        mcp_enabled=False,
        entry_images_root=tmp_path / "van_imgs",
    )
    van_client = TestClient(van_app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210))
    res = van_client.post(
        "/v1/entries/summary",
        json={"entity_ids": ["er:weapon:1000000", "er:weapon:2000000", "er:weapon:1000000", "er:missing:999"]},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["schema_version"] == "entry-summary-v1"
    assert data["dataset_id"] == "eldenring"
    assert [item["entity_id"] for item in data["items"]] == ["er:weapon:1000000", "er:weapon:2000000"]
    assert data["items"][0]["image"]["thumbnail"]["url"] == f"/media/entry-images/{van_ver}/thumb/00001.webp"
    assert data["items"][1]["image"] is None
    assert data["missing_ids"] == ["er:missing:999"]

    # Reject > 100 IDs with 422
    too_many = van_client.post(
        "/v1/entries/summary",
        json={"entity_ids": [f"er:weapon:{i}" for i in range(101)]},
    )
    assert too_many.status_code == 422

    # Child dataset app receives both native /datasets/the-hollow-throne/media/... and controlled vanilla /media/...
    tht_app = create_app(
        _make_stub_service("p1-tht-test"),
        dataset_id="the-hollow-throne",
        ui_enabled=False,
        ui_default_entry=False,
        detail_enabled=False,
        mcp_enabled=False,
        entry_images_root=tmp_path / "tht_imgs",
        entry_image_mapping_path=mapping_path,
        source_image_stores={"eldenring": van_app.state.entry_images},
    )
    tht_client = TestClient(tht_app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210))
    tht_res = tht_client.post(
        "/v1/entries/summary",
        json={"entity_ids": ["er:goods:232000", "er:weapon:1000000"]},
    )
    assert tht_res.status_code == 200
    tht_data = tht_res.json()
    assert tht_data["dataset_id"] == "the-hollow-throne"
    by_id = {it["entity_id"]: it for it in tht_data["items"]}
    assert by_id["er:goods:232000"]["image"]["thumbnail"]["url"].startswith(
        f"/datasets/the-hollow-throne/media/entry-images/{mod_ver}/thumb/"
    )
    assert by_id["er:weapon:1000000"]["image"]["thumbnail"]["url"].startswith(
        f"/media/entry-images/{van_ver}/thumb/"
    )

    # Tampered mapping falls back cleanly to native pack only (no cross-dataset leak)
    bad_mapping = tmp_path / "bad-mapping.json"
    bad_mapping.write_text(json.dumps({**mapping_doc, "source_manifest_sha256": "f" * 64}), encoding="utf-8")
    tht_bad_app = create_app(
        _make_stub_service("p1-tht-test"),
        dataset_id="the-hollow-throne",
        ui_enabled=False,
        ui_default_entry=False,
        detail_enabled=False,
        mcp_enabled=False,
        entry_images_root=tmp_path / "tht_imgs",
        entry_image_mapping_path=bad_mapping,
        source_image_stores={"eldenring": van_app.state.entry_images},
    )
    bad_res = TestClient(tht_bad_app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)).post(
        "/v1/entries/summary",
        json={"entity_ids": ["er:goods:232000", "er:weapon:1000000"]},
    ).json()
    bad_by_id = {it["entity_id"]: it for it in bad_res["items"]}
    assert bad_by_id["er:goods:232000"]["image"] is not None
    assert bad_by_id["er:weapon:1000000"]["image"] is None
