"""Reading a ranked page or compact projection must respect live sources."""
from dataclasses import replace
from pathlib import Path

import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.pagination import CursorMismatch, filter_hash
from elden_rag.storage import ReadOnlyRepository

from .test_search_retention import _payload


@pytest.mark.parametrize("change", ["release", "closed", "dataset", "build"])
def test_withdrawal_during_first_page_leaves_no_title_count_or_trace_and_recovers(monkeypatch, change):
    path = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(path) as reader, SearchService(reader) as service:
        request = SearchRequest("焰星短刃的介绍")
        expected = service.search(request).ordered_result_ids
        assert expected
        trace = []
        project = service._projection_evidence_map
        with monkeypatch.context() as patch:
            def changed(*args, **kwargs):
                rows = project(*args, **kwargs)
                if change == "closed":
                    patch.setattr(reader, "_closed", True)
                elif change == "dataset":
                    patch.setattr(service, "serving_dataset_id", "other", raising=False)
                elif change == "build":
                    patch.setitem(reader._current_manifest, "active_build_id", "other")
                else:
                    patch.setitem(reader._current_manifest, "revoked", True)
                return rows

            patch.setattr(service, "_projection_evidence_map", changed)
            result = service.search(request, trace_sink=trace)
            assert not trace and not result.total and not result.weak_total
            assert not result.groups and not result.weak_results and not result.next_cursor
            assert not result._strong_entity_ids
            assert expected[0] not in result.model_dump_json()
        assert service.search(request).ordered_result_ids == expected


class Reader:
    public_only = False
    build_id = "local"

    def __init__(self):
        self.manifest = {"active_build_id": self.build_id}
        self.entity = {"entity_id": "main-1-0", "entity_type": "weapon", "is_dlc": 1, "build_id": "local",
                       "name_zh": "测试 · main 🗡 1", "description": "寒气", "source_refs": [{"source_id": "owner"}]}
        self.row = {"evidence_type": "chunk", "entity_ids": ["main-1-0"], "evidence_id": "e-main-1-0",
                    "chunk_id": "chunk", "text": "寒气", "build_id": "local", "publicly_releasable": 1,
                    "sources": [{"source_id": "s", "kind": "fact", "revision": "v1"}]}
        self.fallback = 0

    def get_entities_many(self, ids):
        return {"main-1-0": self.entity} if self.entity else {}

    def get_evidence_many(self, ids):
        return {"e-main-1-0": self.row} if self.row else {}

    def get_evidence(self, key):
        self.fallback += 1
        return self.row


def _retained(service, scope="dlc"):
    request = SearchRequest("测试", content_scope=scope, limit_per_group=1, retain_results=True, include_configuration_sources=False)
    payload = _payload(3, 0)
    payload.update(version=service._results_version(), fingerprint=filter_hash(request), configurations={})
    return replace(request, cursor=service.search_results.retain(**payload))


def test_live_resume_reads_the_right_body_once():
    reader = Reader()
    with SearchService(reader, defer_retrieval=True) as service:
        response = service.search(_retained(service))
    item = response.groups[0].results[0]
    assert item.entity_id == "main-1-0"
    assert [v.text for v in item.evidence] == ["寒气"]
    assert item.preview.text == "寒气" and not reader.fallback


def test_all_content_resume_refreshes_classification_without_changing_members():
    reader = Reader()
    with SearchService(reader, defer_retrieval=True) as service:
        request = _retained(service, "all")
        reader.entity["is_dlc"] = 0
        item = service.search(request).groups[0].results[0]
        assert item.entity_id == "main-1-0" and item.variants[0]["is_dlc"] is False


@pytest.mark.parametrize("change", [
    "gone", "withdrawn", "foreign", "source", "manifest", "other_build", "retired", "different_member", "scope",
])
def test_live_resume_rejects_an_invalidated_member_or_proof(change):
    reader = Reader()
    with SearchService(reader, defer_retrieval=True) as service:
        query = _retained(service)
        if change == "gone":
            reader.entity = None
        elif change == "withdrawn":
            reader.entity["withdrawn"] = True
        elif change == "foreign":
            reader.entity["entity_id"] = "foreign"
        elif change == "source":
            reader.entity["source_refs"][0]["withdrawn"] = True
        elif change == "manifest":
            reader.manifest["availability"] = "removed"
        elif change == "other_build":
            reader.row["build_id"] = "other"
        elif change == "different_member":
            reader.row["entity_ids"] = ["main-0-0"]
        elif change == "scope":
            reader.entity["is_dlc"] = 0
        else:
            reader.row["sources"][0]["revoked"] = True
        with pytest.raises(CursorMismatch):
            service.search(query)
        assert reader.fallback == 0


@pytest.mark.parametrize("public", [False, True])
@pytest.mark.parametrize("change", [
    "withdrawn", "ref", "revoked", "uses", "foreign", "member", "unavailable", "different_id", "missing",
])
def test_raw_invalid_proof_cannot_leak_preview_or_variant_evidence_ids(change, public):
    reader = Reader()
    reader.public_only = public
    group = _payload(2, 0)["main"][1]
    with SearchService(reader, defer_retrieval=True) as service:
        def project():
            return service._project_result(group, entity=reader.entity, evidence_map=reader.get_evidence_many(()))

        assert project().evidence[0].evidence_id == "e-main-1-0"
        if change == "missing":
            reader.get_evidence_many = lambda ids: {}
        elif change in ("ref", "uses", "foreign"):
            reader.row["sources"][0].update({
                "ref": {"reviewed": False}, "uses": {"uses": ["local" if public else "display"]},
                "foreign": {"owner_entity_id": "outsider"},
            }[change])
        else:
            reader.row.update({
                "withdrawn": {"withdrawn": True}, "revoked": {"revoked": True}, "member": {"member_id": "other"},
                "unavailable": {"availability": "unknown"}, "different_id": {"evidence_id": "other"},
            }[change])
        item = project()
        assert not item.evidence and not item.source_refs and not item.preview
        assert not item.variants[0]["evidence_ids"]
        assert reader.fallback == 0
