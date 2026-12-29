"""Exercise the labels on the same exchange record in both reading directions."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application.entry_chapters import compose_entry
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.domain.acquisition import sanitize_condition_value
from elden_rag.ingest.player_acquisition import _source
from elden_rag.interfaces.seo_pages import _render_acquisition_section
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.topic_remembrances import exchange_rows


@pytest.fixture
def exchange():
    root = Path(__file__).resolve().parents[3]
    config = json.loads((root / "config/p0_sources.json").read_bytes())
    refs = [dict(source_id=key, captured_at=config["captured_at"], game_version=config["game_version"],
                 **{k: v for k, v in config["sources"][key].items() if k != "language"})
            for key in ("local_game_zh_text", "local_game_en_text", "local_regulation")]
    shop = _source(root / "data/sources/p10-acquisition/archipelago-b8173e6-tables", "shop_rows.tsv", root)
    material = dict(entity_id="er:goods:2", build_id="detail", entity_type="consumable", game_id="Goods:2",
                    subcategory="items.remembrances", verification_status="verified_by_game_id",
                    name_zh="示例追忆", name_en="Example Remembrance", source_refs=refs)
    row = dict(build_id="detail", acquisition_type="remembrance_exchange", entity_id="er:weapon:1",
               acquisition_id="p10-shop:101900:er:weapon:1", local_param_row_id="101900",
               source_record_id="shop_rows.tsv:454", verification_status="pending_region",
               source_refs=[refs[-1], shop], requirements=[
                   dict(currency="runes", quantity=20, evidence_id="ShopLineupParam:101900:value"),
                   dict(entity_id="er:goods:2", quantity=1, summary_zh="交换需要 示例追忆 × 1",
                        evidence_id="EquipMtrlSetParam:900000:1"),
               ])
    repo = SimpleNamespace(
        build_id="detail", public_only=False, is_mod_guide=False, verified_database_identity=(1, 2, 3, 4),
        manifest={"database_sha256": "b" * 64, "options": {"detail_game_version": "1.17.1",
                  "entry_content": {"version": "entry-content-build-v1", "enrichments": "a" * 64}}},
        iter_acquisitions=tuple, _ro_conn=object, exchange_offers=object(),
        get_entity=lambda key: material if key == "er:goods:2" else None,
        remembrance_rewards=lambda key: (row,) if key == "er:goods:2" else (),
    )
    service = EntryDetailService(SimpleNamespace(
        repository=repo, build_id="detail", serving_dataset_id="eldenring", profile="local-full",
    ))
    return service, row, material


@pytest.mark.synthetic_contract
def test_local_label_adds_only_english_to_the_material_and_preserves_the_source(exchange):
    service, row, material = exchange
    original = deepcopy((row, material))
    record = service.project_acquisition(row).model_dump(mode="json")
    price, cost = record["requirements"]
    assert price["summary_en"] == "20 Runes"
    assert cost["summary_en"] == "Requires Example Remembrance × 1"
    assert cost["summary_zh"] == "交换需要 示例追忆 × 1" and cost["entity_id"] == material["entity_id"]
    assert "evidence_id" not in cost and record["source_refs"]
    for lang, label in (("en", cost["summary_en"]), ("zh", cost["summary_zh"])):
        rendered = _render_acquisition_section({"records": [record]}, lang, dataset_id="eldenring")
        assert label in rendered
    assert (row, material) == original
    row["requirements"][1]["summary_en"] = "Existing English wording"
    assert service.project_acquisition(row).requirements[1]["summary_en"] == "Existing English wording"


@pytest.mark.synthetic_contract
def test_rejects_restricted_or_stale_material_names(exchange):
    service, row, material = exchange
    repo = service.search_service.repository
    for change in (
        {"entity_id": "er:goods:3"}, {"build_id": "old"}, {"subcategory": "items.other"}, {"game_id": "Goods:4"},
        {"name_zh": "其他追忆"}, {"name_en": None}, {"name_en": "示例追忆"}, {"name_en": "https://example.invalid"},
        {"display_allowed": False}, {"visibility": "withheld"},
        {"availability": "restricted_by_profile"}, {"revoked": True}, {"source_refs": material["source_refs"][2:]},
        {"source_refs": [dict(x, withdrawn=True) for x in material["source_refs"]]},
    ):
        repo.get_entity = lambda key, value={**material, **change}: value
        assert "summary_en" not in service.project_acquisition(row).requirements[1], change


@pytest.mark.synthetic_contract
def test_unrelated_offers_and_other_readers_never_resolve_the_material(exchange):
    service, row, _ = exchange
    repo = service.search_service.repository
    repo.get_entity = lambda key: pytest.fail("untrusted record looked up a material")
    for change in ({"build_id": "other"}, {"source_refs": row["source_refs"][:1]},
                   {"source_entity_id": "er:npc:3"}, {"acquisition_type": "merchant"}):
        assert "summary_en" not in service.project_acquisition({**row, **change}).requirements[1]
    for change in ({"quantity": True}, {"quantity": 2}, {"evidence_id": "EquipMtrlSetParam:900001:1"}):
        other = deepcopy(row)
        other["requirements"][1].update(change)
        assert "summary_en" not in service.project_acquisition(other).requirements[1]
    for obj, field, value in (
        (service.search_service, "serving_dataset_id", "convergence"),
        (service.search_service, "profile", "public"), (repo, "build_id", "other"),
        (repo, "public_only", True), (repo, "exchange_offers", None), (repo, "verified_database_identity", None),
    ):
        original = getattr(obj, field)
        setattr(obj, field, value)
        assert "summary_en" not in service.project_acquisition(row).requirements[1], field
        setattr(obj, field, original)


@pytest.mark.private_current
def test_current_vanilla_exchange_costs_match_the_exact_same_build_material():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    with DetailReadOnlyRepository.open_current(Path(root) / "detail") as repo, closing(
        SearchService(repo, defer_retrieval=True, owns_repository=False)
    ) as lookup:
        lookup.serving_dataset_id = "eldenring"
        service = EntryDetailService(lookup)
        offers = exchange_rows(repo)
        materials = {offer.material_id for offer in offers}
        assert len(offers) == 50 and len(materials) == 25
        reverse = {
            (key, reward.entity_id): reward for key in materials
            for reward in service.get_detail({"entity_id": key, "include": ["overview"]}).remembrance_rewards
        }
        paid = 0
        for offer in offers:
            row, key = offer.row, offer.material_id
            member = row["entity_id"]
            expected = deepcopy(row["requirements"])
            cost, = (c for c in expected if "entity_id" in c)
            material = repo.get_entity(key)
            assert cost["entity_id"] == material["entity_id"] == key
            assert material["build_id"] == row["build_id"] == repo.build_id
            cost["summary_en"] = f"Requires {material['name_en']} × {cost['quantity']}"
            paid += any(c.get("currency") == "runes" for c in expected)
            detail = service.get_detail({"entity_id": member, "include": ["acquisition"]})
            section, = (s for s in detail.sections if s.kind == "acquisition")
            record, = (r for r in section.data.records if r.acquisition_id == row["acquisition_id"])
            assert list(record.requirements) == list(sanitize_condition_value(expected))
            public = compose_entry(detail.model_dump(mode="json"), dataset_id="eldenring", lang="en", guide=False)
            assert not any(chapter.kind == "acquisition" for chapter in public.chapters)
            reward = reverse[key, member]
            assert list(reward.requirements) == expected and reward.source_refs == record.source_refs
            raw, = (r for r in repo.remembrance_rewards(key) if r["acquisition_id"] == row["acquisition_id"])
            assert raw == row
        assert paid == 10
