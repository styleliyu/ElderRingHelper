"""Synthetic checks for the public-dev Wiki replay. No model or running server."""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest

from elden_rag.domain.search import EvidenceView, ResultGroup, ResultView, SearchResponse
from scripts import evaluate_wiki_search as checks

pytestmark = pytest.mark.synthetic_contract


def test_only_fixed_public_dev_files_can_be_read(tmp_path, monkeypatch):
    monkeypatch.setattr(checks, "ROOT", tmp_path)
    folder = tmp_path / "evals/p1"
    folder.mkdir(parents=True)
    path = folder / "dev.jsonl"
    manifest = folder / "manifest.json"

    def bind(split="dev", name="dev", records=1):
        path.write_text(json.dumps({"query_id": "example", "split": split}), encoding="utf-8")
        spec = {"path": f"evals/p1/{name}.jsonl", "records": records,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        manifest.write_text(json.dumps({"files": {"dev": spec}}), encoding="utf-8")

    bind()
    assert checks.load_questions("p1")[1][0]["query_id"] == "example"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash"):
        checks.load_questions("p1")
    with pytest.raises(ValueError, match="unregistered"):
        checks.load_questions("../other")
    bind("other")
    with pytest.raises(ValueError, match="dev"):
        checks.load_questions("p1")
    bind(name="other")
    with pytest.raises(ValueError, match="unexpected_dev_path"):
        checks.load_questions("p1")
    bind(records=2)
    with pytest.raises(ValueError, match="incomplete_dev_suite"):
        checks.load_questions("p1")


def hit(entity_id, score=1.0, **fields):
    return ResultView(group_id=entity_id, entity_id=entity_id, entity_type="weapon",
                      display_name="private-text", score=score, matched_fields=[], channels=[],
                      reasons=[], evidence=fields.pop("evidence", []), variants=fields.pop("variants", []), **fields)


def response(*rows, status="ok"):
    return SearchResponse(build_id="local", status=status, request={}, query_plan={}, total=len(rows),
                          groups=[ResultGroup(name="weapon", total=len(rows), results=list(rows))],
                          group_totals={}, weak_total=0, weak_results=[], retrieval_profile="p1",
                          ordered_result_ids=[r.entity_id for r in rows])


def question(key, *required, expected="results", forbidden=()):
    return dict(query_id=key, query=key, primary_stratum="exact_name_alias", intent="exact_entity",
                required_entity_ids=required, forbidden_entity_ids=forbidden, expected_status=expected,
                evidence_requirements={"minimum_evidence_count": 1, "evidence_types": ["entity_name"]})


def service(responses):
    repo = SimpleNamespace(
        get_entity=lambda key: None if key == "not_in_build" else {"entity_id": key},
        get_evidence=lambda key: dict(evidence_type="chunk", content_type="item_description",
                                      entity_ids=["A"], source_refs=[{"source_id": "private-text"}]),
    )
    return SimpleNamespace(repository=repo, build_id="local", search=lambda req: responses[req.query])


def test_display_order_variant_recall_status_and_evidence_are_separate():
    actual = response(
        hit("wrong", score=0.5),
        hit("A", variants=[{"entity_id": "folded"}], evidence=[
            EvidenceView(evidence_id="ref", evidence_type="chunk", text="private-text")
        ]),
    )
    actual.weak_results = [hit("not_in_build")]
    actual.weak_total = 1
    checks_run = checks.replay(
        service({"first": actual, "empty": response(hit("wrong"))}),
        (question("first", "A", "folded", "not_in_build", forbidden=("wrong",)),
         question("empty", expected="empty")),
    )
    first, empty = checks_run["rows"]
    assert [row["id"] for row in first["display"]] == ["wrong", "A"]
    assert first["expanded_order"] == ["A", "folded", "wrong"]
    display = first["display_ranking"]
    assert display["ranked_entity_ids"] == ["wrong", "A"]
    assert display["first_relevant_rank"] == 2
    assert display["missing_required_at_20"] == ["folded", "not_in_build"]
    assert display["folded_required"] == ["folded"]
    assert display["forbidden_at_20"] == ["wrong"]
    assert first["missing_required_at_20"] == first["weak_ids"] == first["absent_in_build"] == ["not_in_build"]
    assert first["forbidden_at_20"] == ["wrong"]
    assert first["evidence_diagnostics"]["observed_types_for_failed_entities"]["A"] == ["description"]
    assert set(first["issues"]) == {
        "missing_required_at_20", "forbidden_at_20", "evidence_contract", "missing_display_source"
    }
    assert set(empty["issues"]) == {"status", "missing_display_source"}
    assert checks_run["metrics"]["recall_at_20"] == pytest.approx(2 / 3)
    assert checks_run["display_metrics"]["recall_at_20"] == pytest.approx(1 / 3)
    assert checks_run["display_metrics"]["mrr"] == 0.5
    assert checks_run["display_metrics"]["top_1_hits"] == 0
    assert checks_run["display_metrics"]["queries_with_folded_required"] == 1
    assert checks_run["display_categories"]["empty"]["mrr"] is None
    assert checks_run["display_categories"]["empty"]["recall_at_5"] is None
    assert checks_run["counts"]["retrieval"] == checks_run["counts"]["contracts"] == 1
    assert checks_run["counts"]["correct_status"] == 1 and checks_run["counts"]["questions"] == 2
    assert checks_run["categories"]["empty"]["retrieval"] == 0
    assert "private-text" not in json.dumps(checks_run)


def test_display_ranking_follows_api_order_and_skips_unlisted_or_repeated_articles():
    actual = response(hit("A"), hit("B"), hit("C"), hit("D"), hit("stale"))
    actual.ordered_result_ids = ["stale", "D", "A", "B", "C"]
    articles = {"A": "same", "D": "same", "B": "B", "C": "C"}
    catalog = SimpleNamespace(article_for_member=articles.get, article_links=articles)
    query = dict(question("example", "A", "C", "stale"), acceptable_entity_ids=["B"])
    run = checks.replay(service({"example": actual}), (query,), catalog=catalog)
    rank = run["rows"][0]["display_ranking"]
    assert rank["ranked_entity_ids"] == ["D", "B", "C"]
    assert rank["first_relevant_rank"] == 2
    assert rank["recall_at_5"] == pytest.approx(1 / 3)
    assert rank["unlisted_ids"] == ["stale"]
    assert rank["folded_required"] == ["A"]
    assert run["metrics"]["recall_at_20"] == 1
    assert run["display_metrics"]["mrr"] == 0.5


def test_display_metrics_keep_misses_in_denominator_and_exclude_negatives_and_weak_hits():
    weak = response(status="no_results")
    weak.weak_results = [hit("A")]
    weak.weak_total = 1
    active = service({"miss": weak, "empty": response(status="no_results"), "hit": response(hit("B"))})
    queries = (question("miss", "A"), question("empty", expected="empty"),
               dict(question("hit"), acceptable_entity_ids=["B"]))
    run = checks.replay(active, queries)
    miss, empty, _ = run["rows"]
    assert miss["display_ranking"]["first_relevant_rank"] is None
    assert miss["display_ranking"]["reciprocal_rank"] == 0
    assert empty["display_ranking"]["reciprocal_rank"] is None
    metrics = run["display_metrics"]
    assert metrics["retrieval_queries"] == 2
    assert metrics["recall_queries"] == 1
    assert metrics["top_1_hits"] == 1 and metrics["top_1_rate"] == 0.5
    assert metrics["mrr"] == 0.5
    assert metrics["recall_at_20"] == 0


def test_display_recall_uses_only_first_k_representatives():
    actual = response(*(hit(str(i)) for i in range(6)))
    run = checks.replay(service({"sixth": actual}), (question("sixth", "5"),))
    metrics = run["display_categories"]["exact_entity"]
    assert metrics["recall_at_5"] == 0
    assert metrics["recall_at_20"] == 1
    assert metrics["mrr"] == pytest.approx(1 / 6)


def test_source_only_results_are_not_mistaken_for_missing_sources_or_evidence_contracts():
    direct = hit("A", source_refs=[{"source_id": "private-text"}], hit_channels=["questline"])
    report = checks.replay(service({"test": response(direct)}), (question("test", "A"),))
    assert report["rows"][0]["issues"] == ["evidence_contract"]
    assert report["counts"]["displayed_with_source_refs"] == 1
    assert report["counts"]["expanded_with_evidence"] == 0
    assert report["counts"]["displayed_without_evidence_or_sources"] == 0
    assert "private-text" not in json.dumps(report)


def test_mixed_runtime_and_missing_order_fail_before_scoring():
    actual = response(hit("A"))
    actual.ordered_result_ids = ["other"]
    with pytest.raises(ValueError, match="display_order"):
        checks.replay(service({"query": actual}), (question("query", "A"),))
    actual.retrieval_profile = "hybrid"
    with pytest.raises(ValueError, match="runtime"):
        checks.replay(service({"query": actual}), (question("query", "A"),))


def test_configuration_proof_must_match_the_same_owner_affinity_level_and_values():
    axes = dict(context="shared", affinity="heavy", upgrade_level=12)
    values = dict(weight=4, status_buildup={"bleed": 0})
    config = dict(axes, values=values, entity_id="A")
    fact = dict(axes, **values, configuration_id="stat")
    row = hit("A", evidence=[EvidenceView(entity_id="A", evidence_id="stat", evidence_type="stat",
                                          structured_fact=fact, source_refs=[{"source_id": "proof"}])])
    assert checks.supported_configuration("heavy_12", row, config)
    assert checks.supported_configuration("weight_without_bleed", row, config)
    for key, value in (("entity_id", "B"), ("upgrade_level", 11), ("affinity", "cold")):
        assert not checks.supported_configuration("heavy_12", row, dict(config, **{key: value}))
    row.evidence[0].structured_fact["upgrade_level"] = 11
    assert not checks.supported_configuration("heavy_12", row, config)
    row.evidence[0].structured_fact["upgrade_level"] = 12
    for bleed in (None, 1):
        adjusted = dict(values, status_buildup={"bleed": bleed})
        assert not checks.supported_configuration("weight_without_bleed", row, dict(config, values=adjusted))
    row.evidence[0].source_refs = []
    assert not checks.supported_configuration("heavy_12", row, config)


def test_followers_do_not_pass_on_matching_ids_with_reverse_or_unconfirmed_edges():
    rows = []
    for owner, key in checks.FOLLOWERS.items():
        fact = dict(relationship_id=key, source_entity_id=owner, target_entity_id="er:npc:110600",
                    evidence=[{"ref": "doc"}], certainty="confirmed", assertion_type="direct_fact",
                    relationship_type="serves", directionality="directed")
        rows.append(hit(owner, evidence=[EvidenceView(evidence_id=key, evidence_type="relation",
                                                       source_refs=[{"source_id": "proof"}], structured_fact=fact)]))
    active = service({"followers": response(*rows)})
    assert checks.probe(active, "followers", "followers")["passed"]
    edge = rows[0].evidence[0].structured_fact
    edge["certainty"] = "high"
    assert not checks.probe(active, "followers", "followers")["passed"]
    edge.update(certainty="confirmed", source_entity_id=edge["target_entity_id"], target_entity_id=rows[0].entity_id)
    assert not checks.probe(active, "followers", "followers")["passed"]


def test_no_result_probes_distinguish_unsupported_contradictions_and_weak_hits():
    ambiguous = response(status="ambiguous")
    empty = response(status="no_results")
    active = service({"conflict": ambiguous, "unknown": empty})
    assert checks.probe(active, "contradiction", "conflict")["passed"]
    assert not checks.probe(active, "contradiction", "unknown")["passed"]
    assert checks.probe(active, "missing_step", "unknown")["passed"]
    empty.weak_total = 1
    assert not checks.probe(active, "missing_step", "unknown")["passed"]


def test_report_keeps_failures_and_rejects_reuse_or_unsafe_names(tmp_path, monkeypatch):
    monkeypatch.setattr(checks, "OUTPUT", tmp_path)
    report = {"suites": {"p1": {"flagged_queries": ["miss"]}}, "product_checks": [{"passed": True}]}
    monkeypatch.setattr(checks, "evaluate", lambda registry: report)
    assert checks.main(["--run", "trial"]) == 1
    assert checks.main(["--run", "trial"]) == 2
    assert checks.main(["--run", "../escape"]) == 2
    assert json.loads((tmp_path / "search-trial.json").read_text(encoding="utf-8")) == report
    report["suites"]["p1"]["flagged_queries"] = []
    assert checks.main(["--run", "clear"]) == 0
    report["product_checks"][0]["passed"] = False
    assert checks.main(["--run", "probe-failure"]) == 1
