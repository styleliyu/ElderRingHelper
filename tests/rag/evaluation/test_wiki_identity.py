"""Private D01 queue semantics, including explicit synthetic comparison packages."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json

import pytest

from elden_rag.domain.dataset import Address, Evidence, Mapping, Publication, Release
from elden_rag.evaluation.build.comparisons import build_comparisons
from elden_rag.evaluation.comparison_inventory import Snapshot
from elden_rag.ingest.comparison_review import ComparisonReview
from scripts import audit_wiki_identity as audit

pytestmark = pytest.mark.synthetic_contract

BASE = audit.BASE
PAIR = ((BASE, "a"), ("first", "x"))


@pytest.fixture()
def selection():
    stores, articles = {}, {}
    for ds, ids in ((BASE, ("a", "b")), ("first", ("x", "y")), ("second", ("u",))):
        pub = Publication(
            identity=Release(game="eldenring", dataset=ds, release="synthetic-v1"),
            baseline=stores[BASE].publication.identity if stores else None, scope="excerpt",
            languages=("zh-CN", "en"), label_en=ds, rag_sha256="a" * 64, detail_sha256="b" * 64,
        )
        stores[ds] = Snapshot(pub, frozenset(ids), frozenset((*ids, "member")), {},
                              members={ids[0]: (ids[0], "member")},
                              article_types={eid: ("weapon",) for eid in ids})
        for eid in ids:
            articles[ds, eid] = audit.Article("private-" + eid, None, None)
    return stores, articles


def _hint(peer, entity):
    return dict(peer=peer, entity=entity, status="unchanged", visibility="local_only")


def _report(selection, *, replacements=(), matched=(), removed=()):
    return audit.review_queue(*selection, set(replacements), set(matched), set(removed))


def test_bilingual_identical_art_and_reciprocal_hint_remain_unverified(selection):
    stores, articles = selection
    stores[BASE].hints["a"] = _hint("first", "x")
    stores["first"].hints["x"] = _hint(BASE, "a")
    articles[BASE, "a"] = articles["first", "x"] = audit.Article("私有名", "Private name", "a" * 64)
    report = _report(selection)
    assert report["totals"]["visible_matches"] == 0
    assert report["totals"]["visible_removals"] == 0
    assert len(report["rows"]) == 1
    assert set(report["rows"][0]["signals"]) == {
        "legacy_reciprocal", "same_zh", "same_en", "bilingual_title", "same_detail_sha256", "unverified",
    }
    assert "Private name" not in json.dumps(report)
    with pytest.raises(ValueError):
        ComparisonReview.model_validate(report)


def test_legacy_direction_and_member_suggestions_do_not_chain(selection):
    stores, _ = selection
    stores[BASE].hints["a"] = _hint("first", "x")
    stores["second"].hints["u"] = _hint(BASE, "a")
    stores["first"].hints["y"] = _hint(BASE, "member")
    report = _report(selection)
    assert report["by_dataset_pair"]["first/second"] == {}
    assert report["totals"]["legacy_mod_only"] == report["totals"]["legacy_base_only"] == 1
    assert report["totals"]["member_review"] == 1
    assert report["totals"]["unverified"] == 3
    assert report["legacy"]["first"]["unlisted"]["by_reason"] == {"needs_review": 1}


def test_many_to_one_is_scoped_per_target_dataset(selection):
    stores, _ = selection
    stores[BASE].hints["a"] = _hint("first", "x")
    stores["first"].hints.update({"x": _hint(BASE, "a"), "y": _hint(BASE, "a")})
    stores["second"].hints["u"] = _hint(BASE, "a")
    report = _report(selection, matched=[PAIR, ((BASE, "a"), ("first", "y")), ((BASE, "a"), ("second", "u"))])
    assert report["totals"]["multiple_matches"] == report["totals"]["multiple_legacy_targets"] == 2
    assert "multiple_matches" not in report["by_dataset_pair"]["eldenring/second"]
    assert "multiple_legacy_targets" not in report["by_dataset_pair"]["eldenring/second"]


def test_multiple_visible_originals_are_distinct_from_legacy_candidates(selection):
    report = _report(selection, matched=[PAIR, ((BASE, "b"), ("first", "x"))])
    assert report["totals"]["multiple_matches"] == 2
    assert "multiple_legacy_targets" not in report["totals"]


def test_overlapping_signals_keep_every_distinct_cross_dataset_pair(selection):
    stores, articles = selection
    articles[BASE, "a"] = articles[BASE, "b"] = audit.Article("同名", "", "a" * 64)
    articles["first", "x"] = audit.Article("同名", "", "a" * 64)
    articles["first", "y"] = audit.Article("异名", "", "a" * 64)
    stores["first"].article_types["y"] = ("boss",)
    totals = _report(selection)["totals"]
    assert totals["pairs"] == totals["picture_collision"] == 4
    assert totals["same_zh"] == totals["title_collision"] == 2
    assert totals["picture_only"] == totals["different_categories"] == 2
    assert totals.get("same_en", 0) == 0


def test_visible_replacement_is_directional_and_independent_of_identity(selection):
    row, = _report(selection, replacements=[PAIR])["rows"]
    assert (row["left"], row["right"]) == PAIR
    assert row["signals"] == ["replaced_by"]
    report = _report(selection, replacements=[PAIR], matched=[PAIR])
    assert report["totals"]["conflict"] == 1


def test_unknown_and_missing_are_not_removals(selection):
    stores, _ = selection
    stores["first"].hints.update({"x": _hint(BASE, None), "y": _hint(BASE, "absent")})
    report = _report(selection)
    assert not report["rows"] and not report["removals"]
    assert report["legacy"]["first"]["unknown"] == 1
    assert report["legacy"]["first"]["unlisted"]["by_reason"] == {"missing_endpoint": 1}


@pytest.fixture()
def package(tmp_path, selection):
    stores, _ = selection
    base, first, second = (store.publication for store in stores.values())
    links = []
    for pub, eid, status, visible in (
        (first, "x", "matched", True), (first, "y", "matched", False), (second, "retired", "removed", True),
    ):
        evidence = Evidence(
            owner=pub.identity, source="synthetic-source", revision="revision-1", locator="synthetic-locator",
            license="synthetic-test", uses=("local", "display") if visible else ("local",), reviewed=True,
        )
        links.append(Mapping(original=Address(owner=base.identity, entity="a"),
                             target=Address(owner=pub.identity, entity=eid), status=status, proof=evidence))
    review = ComparisonReview(schema_version=1, base=base, mods=(first, second), mappings=tuple(links))
    source = tmp_path / "synthetic.json"
    source.write_bytes(review.model_dump_json().encode())
    root = tmp_path / "package"
    digest, _ = build_comparisons(source, root, approved_review=sha256(source.read_bytes()).hexdigest(), stores=stores)
    return root, digest


def test_pinned_package_only_exposes_visible_bilateral_matches_and_real_removals(selection, package):
    matches, removals, info = audit._decisions(selection[0], *package)
    assert info["status"] == "checked"
    assert matches == {PAIR} and removals == {("second", "a")}
    report = _report(selection, matched=matches, removed=removals)
    assert report["totals"]["visible_matches"] == report["totals"]["visible_removals"] == 1
    assert "retired" not in json.dumps(report) and "synthetic-locator" not in json.dumps(report)


def test_version_drift_only_removes_affected_side(selection, package):
    stores, _ = selection
    old = stores["first"]
    stores["first"] = replace(old, publication=old.publication.model_copy(update={"detail_sha256": "c" * 64}))
    matches, removals, info = audit._decisions(stores, *package)
    assert not matches and removals == {("second", "a")} and info["active"] == [BASE, "second"]


def test_no_package_and_incomplete_or_incorrect_pin_are_distinct(selection, package):
    stores, _ = selection
    root, pin = package
    assert audit._decisions(stores, None, None) == (set(), set(), {"status": "not_supplied"})
    for args in ((root, None), (None, pin), (root, "c" * 64)):
        with pytest.raises(ValueError):
            audit._decisions(stores, *args)


def test_cli_rejects_existing_output_and_does_not_print_private_paths(tmp_path, capsys):
    target = tmp_path / "private.json"
    target.write_bytes(b"preserved")
    assert audit.main(["--registry", str(target), "--output", str(target)]) == 2
    assert target.read_bytes() == b"preserved"
    result = capsys.readouterr()
    assert not result.err and "private" not in result.out
    assert json.loads(result.out)["error"] == "identity_audit_incomplete"
