from collections import defaultdict
import json
from pathlib import Path

import pytest

from elden_rag.ingest.er_ap_cleaning import build_cleaned_er_ap_acquisitions
from elden_rag.evaluation.build.overlay_builder import _plan_acquisition_v2
from elden_rag.ingest.route_identity import attach_enemy_providers, attach_reviewed_places
from elden_rag.ingest.tht_snapshot import inject_mechanics_into_snapshot, project_tutorial_claims


@pytest.mark.parametrize("method,record", [
    ("enemy_drop", "ItemLotParam_enemy:15:2"),
    ("pickup", "ItemLotParam_map:15:1"),
    ("pickup", "777999"),
])
def test_map_route_needs_matching_source_and_slot(method: str, record: str) -> None:
    mod = dict(entity_id="item", acquisition_id="mod", acquisition_type="map_lot",
               local_param_row_id=15, source_record_id="ItemLotParam_map:15:2")
    base = dict(mod, acquisition_id="base", acquisition_type=method,
                location="old place", source_record_id=record)
    link, _, _ = _plan_acquisition_v2(mod, [base], mod_entity_ids={"item"}, entity_relation="same_entity")
    assert link is None


def test_single_mismatched_shop_product_is_quarantined() -> None:
    rows, audit, _ = build_cleaned_er_ap_acquisitions(
        entities=[dict(entity_id="er:goods:1", name_en="Spell", name_zh="法术", entity_type="sorcery")],
        locations={"A": [("A :: Different Product - from Merchant", 123, 10)]},
        location_tags={}, shop_row_ids={"123": [100]}, check_lots={},
        lot_rows={"enemy": {}, "map": {}}, shop_rows={"100": dict(equipType=3, equipId=1)},
        source_refs=[],
    )
    assert audit[0]["status"] == "pending_review"
    assert not rows


def test_different_release_cannot_publish_mechanics(tmp_path: Path) -> None:
    path = tmp_path / "declarations.jsonl"
    declaration = dict(mechanic_id="er:mechanic:test", dataset_id="the-hollow-throne",
                       release="old", status="published", name_zh="规则", summary_zh="说明",
                       rules=[dict(title="规则", description="旧版本")],
                       evidence_level="author_manual", source_refs=[dict(source_id="manual", locator="manual", revision="1")])
    path.write_text(json.dumps(declaration), encoding="utf-8")
    snapshot = dict(entity_map={}, entities=[], aliases_by_entity=defaultdict(list), enrichments=[])
    assert inject_mechanics_into_snapshot(snapshot, path, "new")[1] == 0


def test_reviewed_route_preserves_place_and_overrides_quantity() -> None:
    mod = dict(entity_id="item", acquisition_id="mod", acquisition_type="map_lot",
               local_param_row_id=15, source_record_id="ItemLotParam_map:15:2", source_tags=[],
               source_refs=[], requirements=[{"output_quantity": 3}], source_flag_id=12)
    base = dict(mod, acquisition_id="original", acquisition_type="pickup", location="Camp",
                region="East", source_record_id="123", requirements=None, source_tags=[])
    place = dict(base, source_tags=["ItemLotParam_map:15:2"],
                 verification_status="verified_item_id_with_derived_region")
    attach_reviewed_places([mod], [place], {"item": {"mapping_status": "matched", "original_entity_id": "item"}})
    link, _, _ = _plan_acquisition_v2(mod, [base], mod_entity_ids={"item"}, entity_relation="same_entity")
    assert link and link["location_mode"] == "inherit"
    assert link["output_quantity"] == 3 and link["requirements_mode"] == "set"
    assert not _plan_acquisition_v2(mod, [base], mod_entity_ids={"item"}, entity_relation="unresolved")[0]


def test_enemy_provider_requires_same_npc_and_product_slot() -> None:
    mod = dict(entity_id="item", acquisition_type="enemy_drop", source_record_id="ItemLotParam_enemy:42:1",
               source_tags=["npc_param:4", "unnamed_npc"])
    base = dict(acquisition_id="p10-enemy:npc:42:1:item", source_entity_id="npc", source_tags=["npc_param:3"])
    identities = {key: {"mapping_status": "matched"} for key in ("item", "npc")}
    attach_enemy_providers([mod], {"item": [base]}, identities)
    assert not mod.get("source_entity_id")
    base["source_tags"].append("npc_param:4")
    attach_enemy_providers([mod], {"item": [base]}, identities)
    assert mod["source_entity_id"] == "npc"


def test_manual_route_requires_matching_digest_and_review(tmp_path: Path) -> None:
    path = tmp_path / "tutorial-claims.jsonl"
    digest = "sha256:" + "1" * 64
    manifest = dict(dataset_id="the-hollow-throne", release="v1", manual_source_digest=digest)
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    claim = dict(claim_id="guide", dataset=manifest["dataset_id"], release="v1", mode="standard",
                 subject="item", predicate="acquisition_route", value="完成支线", page_or_table="表1",
                 review_status="approved", source_digest=digest)
    snapshot = dict(entity_map={"item": {"source_refs": []}}, acquisitions=[])
    path.write_text(json.dumps(claim), encoding="utf-8")
    project_tutorial_claims(snapshot, path, manifest["dataset_id"], "v1")
    assert len(snapshot["acquisitions"]) == 1
    assert snapshot["acquisitions"][0]["source_refs"][0]["revision"] == digest
    path.write_text(json.dumps(dict(claim, source_digest="sha256:" + "2" * 64)), encoding="utf-8")
    with pytest.raises(ValueError, match="stale manual"):
        project_tutorial_claims(snapshot, path, manifest["dataset_id"], "v1")
