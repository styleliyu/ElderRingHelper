from types import SimpleNamespace

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.domain.entry_detail import GeographyData, GeographySection, MapPosition
from elden_rag.domain.p0 import Entity, SourceRef, TextDocument
from elden_rag.ingest.convergence_npc_display import merge_npc_display


def _entity(eid, name, kind):
    ref = SourceRef(source_id="fixture:" + eid, kind="fact", path="local://fixture", revision="fixture",
                    captured_at="2026-10-26", license="synthetic", game_version="fixture", usage_restrictions="local-full")
    return Entity(schema_version=1, entity_id=eid, game_id=None, entity_type=kind, subcategory=kind,
                  name_zh=name, name_en=None, aliases=(), is_dlc=None, description=None,
                  evidence_document_ids=(eid + ":name",), source_refs=(ref,),
                  verification_status="verified_source_record_identity")


def test_same_name_npc_display_removes_only_matching_places_and_keeps_sources():
    entities = [_entity("er:npc:1", "同名敌人", "creature"), _entity("er:npc:2", "同名敌人", "boss"),
                _entity("er:place:3", "同名敌人", "location"), _entity("er:place:4", "同名敌人洞窟", "location")]
    docs = [TextDocument(schema_version=1, id=e.evidence_document_ids[0], category="fixture", subcategory=e.entity_type,
                         language="zh-CN", title=e.name_zh, text=e.name_zh, metadata={},
                         source={"dataset": "fixture", "file": "fixture", "license": "synthetic", "record_ids": [],
                                 "repository_url": None, "revision": "fixture", "table": "fixture", "url": ""}) for e in entities]
    section = GeographySection(availability="partial", context={},
        source_refs=(entities[2].source_refs[0].model_dump(mode="json", exclude={"path"}),),
        data=GeographyData(coverage_note="reference", positions=(MapPosition(map_id="m10_00_00_00", x=0, y=0, z=0,
            role="reference", label="同名标注", note="仅作参考"),)))
    result, documents, geography, report = merge_npc_display(entities, docs, [
        {"entity_id": "er:place:3", "section": section.model_dump(mode="json")},
    ])
    by_id = {e.entity_id: e for e in result}
    assert set(by_id) == {"er:npc:1", "er:npc:2", "er:place:4"}
    assert by_id["er:npc:2"].identity_primary and not by_id["er:npc:1"].identity_primary
    assert by_id["er:npc:1"].entity_type == "creature"
    assert by_id["er:npc:1"].identity_id == by_id["er:npc:2"].identity_id
    assert {d.id for d in documents} == {"er:npc:1:name", "er:npc:2:name", "er:place:4:name"}
    assert geography[0]["entity_id"] == "er:npc:2"
    assert geography[0]["section"]["data"]["positions"][0]["role"] == "reference"
    assert "尚未核验" in geography[0]["section"]["data"]["coverage_note"]
    assert "fixture:er:place:3" in {ref.source_id for ref in by_id["er:npc:2"].source_refs}
    assert entities[0].identity_id is None and len(docs) == 4
    assert report["removed_place_entries"] == report["npc_catalog_entries_saved"] == 1
    repository = SimpleNamespace(build_id="fixture", public_only=False,
        iter_entities=lambda: (e.model_dump(mode="json") for e in result), iter_acquisitions=lambda: iter(()))
    catalog = CatalogService(repository)
    try:
        assert catalog.browse(CatalogQuery(query="同名敌人", types=["boss", "creature"]))["total"] == 1
        assert catalog.browse(CatalogQuery(query="同名敌人", types=["boss"]))["items"][0]["id"] == "er:npc:2"
        assert catalog.browse(CatalogQuery(types=["location"]))["total"] == 1
    finally:
        catalog.close()
