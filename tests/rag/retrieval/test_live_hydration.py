"""Revoke and recover evidence while retaining the same query and reader."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from elden_rag.retrieval import EvidenceHydrator, FusedCandidate
from elden_rag.retrieval.evidence_hydrator import EvidenceContract


class Reader:
    public_only = False
    build_id = "current"

    def __init__(self):
        self.manifest = {"active_build_id": "current"}
        self.entity = {"entity_id": "a", "name_zh": "风行护符", "build_id": "current", "is_dlc": False}
        self.rows = {"proof": {
            "evidence_id": "proof", "evidence_type": "chunk", "chunk_id": "ch", "build_id": "current",
            "content_type": "item_description", "entity_ids": ["a"], "title": "风行护符", "text": "加速",
            "sources": [{"source_id": "record"}], "publicly_releasable": 1,
        }}
        self.calls = []

    def get_entity(self, key):
        return self.entity

    def chunks_for_entity(self, key, *, limit):
        return tuple({"evidence_id": k} for k in self.rows)

    def get_evidence_many(self, keys):
        self.calls.append(tuple(keys))
        return {k: deepcopy(self.rows[k]) for k in keys if k in self.rows}

    def relations_for_entities(self, ids, *, limit):
        return {"a": tuple(self.rows.values())}


def _hydrate(hydrator, typed=None, ids=("proof",)):
    plan = SimpleNamespace(normalized_query="风行护符", content_scope="base")
    candidate = FusedCandidate(entity_id="a", score=1, channels=("exact",), matched_fields=("name_zh",),
                               build_id="current", evidence_ids=ids)
    contract = typed or EvidenceContract("test", ("description",))
    return hydrator.hydrate(plan, (candidate,), contract=contract)


@pytest.mark.parametrize("cached", [False, True])
@pytest.mark.parametrize("fault", [
    "gone", "ref", "record", "owner", "member", "entity", "dlc", "build", "key", "kind", "visibility",
    "manifest", "no_source", "source_use", "reader", "redacted",
])
def test_invalid_or_retired_proof_never_admits_or_sticks_in_cache(cached, fault):
    reader = Reader()
    hydrator = EvidenceHydrator(reader)
    if cached:
        assert _hydrate(hydrator).evidence_by_entity["a"] == ("proof",)
        assert _hydrate(hydrator).diagnostics["cache_hits"] == 1
    row = reader.rows["proof"]
    old = deepcopy(row)
    if fault == "gone":
        reader.rows.clear()
    elif fault == "ref":
        row["sources"][0]["withdrawn"] = True
    elif fault == "source_use":
        row["sources"][0]["uses"] = ["display"]
    elif fault == "entity":
        reader.entity["revoked"] = True
    elif fault == "dlc":
        reader.entity["is_dlc"] = True
    elif fault == "manifest":
        reader.manifest["active_build_id"] = "other"
    elif fault == "reader":
        reader._closed = True
    elif fault == "redacted":
        reader.public_only = True
        row["publicly_releasable"] = 0
    else:
        row.update({
            "record": {"withdrawn": True}, "owner": {"entity_ids": ["b"]}, "member": {"member_id": "b"},
            "build": {"build_id": "other"}, "key": {"evidence_id": "stranger"},
            "kind": {"content_type": "dialogue"}, "visibility": {"availability": "unavailable"},
            "no_source": {"sources": []},
        }[fault])
    result = _hydrate(hydrator)
    assert result.rejected.keys() == {"a"} and not result.candidates
    assert not result.evidence_by_entity["a"]
    assert all(call == ("proof",) for call in reader.calls)
    reader.rows["proof"] = old
    reader._closed = reader.public_only = False
    reader.entity.update(is_dlc=False, revoked=False)
    reader.manifest["active_build_id"] = "current"
    assert _hydrate(hydrator).evidence_by_entity["a"] == ("proof",)


@pytest.mark.parametrize("mode", ["confirmed_only", "direct_or_inference"])
def test_other_valid_relationship_cannot_stand_in_for_a_required_edge(mode):
    reader = Reader()
    row = {"relationship_id": "other", "source_entity_id": "a", "target_entity_id": "b",
           "evidence_type": "relation", "certainty": "confirmed", "assertion_type": "direct_fact",
           "source_refs": [{"source_id": "confirmed"}]}
    reader.rows = {"other": row}
    hydrator = EvidenceHydrator(reader)
    contract = EvidenceContract("relationship", ("relationship",), relationship_mode=mode,
                                required_relationship_ids=("required",))

    def run():
        return _hydrate(hydrator, contract, ("other",))

    assert run().rejected == {"a": "missing_required_relation_evidence"}
    reader.rows["required"] = dict(row, relationship_id="required")
    assert run().candidates[0].evidence_ids == ("required", "other")
    reader.rows["required"]["certainty"] = "unconfirmed"
    assert run().rejected == {"a": "missing_required_relation_evidence"}
    reader.rows["required"]["certainty"] = "confirmed"
    assert run().candidates[0].evidence_ids == ("required", "other")


def test_empty_cache_entry_does_not_hide_a_later_supplement():
    reader = Reader()
    hydrator = EvidenceHydrator(reader)
    row = reader.rows.pop("proof")
    assert not _hydrate(hydrator, ids=()).candidates
    reader.rows["proof"] = row
    assert _hydrate(hydrator, ids=()).candidates[0].evidence_ids == ("proof",)
