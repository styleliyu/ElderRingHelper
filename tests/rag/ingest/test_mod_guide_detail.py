"""End-to-end guide detail reads from synthetic reviewed packages."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.evaluation.build.mod_guide import build_guide
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from test_mod_guide import _save
from test_mod_guide_links import _entries, _links, _source


pytestmark = pytest.mark.synthetic_contract
MACE = "er:weapon:tidal-guide-mace"
CHIME = "er:skill:tidal-guide-chime"
MIST = "er:ash_of_war:tidal-guide-mist"
SHIELD = "er:shield:tidal-guide-shield"
TOWER = "er:location:tidal-guide-tower"


@pytest.fixture
def reviewed(tmp_path):
    build_guide(_source(tmp_path / "source"), tmp_path / "package")
    return tmp_path / "package" / "detail"


def test_single_lazy_load_across_workers_and_repository_lifecycle(reviewed):
    with DetailReadOnlyRepository.open_current(reviewed) as repo:
        assert repo.is_mod_guide and repo.guide_dataset_id == "tidal-guide"
        assert repo._guide_link_index is None
        trace = []
        repo._connection.set_trace_callback(trace.append)
        with ThreadPoolExecutor(max_workers=4) as workers:
            results = tuple(workers.map(repo.guide_links, [MACE] * 16))
        assert len(results[0]) == 3 and all(rows is results[0] for rows in results)
        assert len(repo.guide_links()) == 4
        assert {link.source_id for link in repo.guide_links(CHIME)} == {MACE, SHIELD}
        assert repo.guide_links("er:weapon:other-guide-mace") == ()
        assert repo.guide_links("") == ()
        assert sum("FROM main.guide_links AS l" in sql for sql in trace) == 1
    assert repo._guide_link_index is None and not repo.guide_links()
    with DetailReadOnlyRepository.open_current(reviewed, public_only=True) as public:
        assert public.guide_links() == () and public.guide_links(CHIME) == ()
        assert public._guide_link_index is None


def test_rag_only_fallback_never_borrows_detail_links(reviewed):
    with ReadOnlyRepository.open_current(reviewed.parent / "rag") as repo:
        with SearchService(repo, defer_retrieval=True) as service:
            service.serving_dataset_id = "tidal-guide"
            assert repo.is_mod_guide
            assert "guide_links" not in KnowledgeFacade(service).get_entry_detail(MACE).model_dump()
            skill = KnowledgeFacade(service).get_entry_detail(CHIME)
            assert not skill.guide_links and all(s.kind != "skill" for s in skill.sections)


def test_detail_wire_preserves_guide_text_and_direction_without_claiming_parameters(reviewed, tmp_path):
    with DetailReadOnlyRepository.open_current(reviewed) as repo, SearchService(repo, defer_retrieval=True) as service:
        app = create_app(facade=KnowledgeFacade(service), dataset_id="tidal-guide",
                         project_root=tmp_path, mcp_enabled=False, ui_enabled=False)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            response = client.get(f"/v1/entries/{MACE}/detail")
            assert response.status_code == 200
            data = response.json()
            assert data["entry"]["subcategory"] == "mod_guide"
            assert data["build_id"] == repo.build_id
            assert not any(s["kind"] == "skill" and s.get("data") for s in data["sections"])
            links = {row["entity_id"]: row for row in data["guide_links"]}
            assert links[MIST] == {
                "source_type": "mod_guide", "entity_id": MIST, "entity_type": "ash_of_war",
                "name_zh": "雾", "name_en": "Mist", "direction": "outgoing", "kind": "compatible_ash",
                "evidence_id": MIST, "evidence_zh": "试验锤可用雾", "evidence_en": "the mace can use Mist",
                "qualifier_zh": "敲钟后", "qualifier_en": "After ringing the bell",
            }
            assert links[CHIME]["kind"] == "default_skill" and links[CHIME]["evidence_id"] == MACE
            assert links[TOWER]["kind"] == "related" and links[TOWER]["direction"] == "incoming"
            assert links[TOWER]["qualifier_zh"] is links[TOWER]["qualifier_en"] is None
            article = client.get(f"/v1/entries/{CHIME}/detail").json()
            assert article["entry"]["detail_kind"] == "skill"
            assert [s["kind"] for s in article["sections"]] == ["overview", "evidence"]
            assert article["sections"][0]["source_refs"]
            reverse = article["guide_links"]
            assert {r["entity_id"] for r in reverse} == {SHIELD, MACE}
            assert all(r["direction"] == "incoming" for r in reverse)
            fixed, = [r for r in reverse if r["kind"] == "fixed_skill"]
            assert fixed["entity_type"] == "shield" and fixed["evidence_id"] == CHIME
            selected = client.get(f"/v1/entries/{CHIME}/detail?include=skill").json()
            assert selected["guide_links"] == reverse
            section, = selected["sections"]
            assert section["kind"] == "skill" and section["availability"] == "not_applicable"
            assert section["data"] is None and not section["source_refs"]
            assert "guide_links" not in client.get(f"/v1/entities/{MACE}").json()
        assert "guide_links" in EntryDetail.model_json_schema(mode="serialization")["properties"]


@pytest.mark.parametrize("with_table", [False, True])
def test_unlinked_detail_keeps_previous_wire_keys_and_dataset_boundary(tmp_path, with_table):
    source = tmp_path / "source"
    if with_table:
        _source(source, _links()[:1])
    else:
        _save(source, list(_entries()))
    build_guide(source, tmp_path / "package")
    with DetailReadOnlyRepository.open_current(tmp_path / "package" / "detail") as repo:
        with SearchService(repo, defer_retrieval=True) as service:
            facade = KnowledgeFacade(service)
            assert bool(repo.guide_links(MACE)) is with_table
            assert not repo.guide_links(TOWER)
            detail = facade.get_entry_detail(TOWER)
            assert detail.guide_links == ()
            assert "guide_links" not in detail.model_dump()
            assert "guide_links" not in detail.model_dump_json()
            assert bool(facade.get_entry_detail(MACE).guide_links) is with_table
            assert all(s.kind != "skill" for s in facade.get_entry_detail(CHIME).sections)
            service.serving_dataset_id = "different-guide"
            assert "guide_links" not in facade.get_entry_detail(MACE).model_dump(mode="json")
            skill = facade.get_entry_detail(CHIME)
            assert not skill.guide_links and all(s.kind != "skill" for s in skill.sections)


@pytest.mark.parametrize("dataset", ["eldenring", "convergence", "the-hollow-throne", "tidal-guide"])
def test_game_skill_behavior_uses_repository_identity_not_labels(dataset):
    entity = dict(entity_id="er:skill:1", entity_type="skill", name_zh="鸣响", name_en="Chime",
                  subcategory="mod_guide" if dataset.endswith("-guide") else "shared",
                  source_refs=[{"source_id": "game-skill", "revision": "r1"}])
    service = SimpleNamespace(
        repository=SimpleNamespace(is_mod_guide=False), serving_dataset_id=dataset, build_id="game-build",
        get_entity=lambda _: {"status": "found", "entity": entity},
    )
    detail = EntryDetailService(service).get_detail(entity["entity_id"])
    skill, = [s for s in detail.sections if s.kind == "skill"]
    record, = skill.data.records
    assert skill.availability == "available" and record.entity_id == entity["entity_id"]
    assert not detail.guide_links
