from __future__ import annotations

from dataclasses import replace

import pytest

from elden_rag.domain.dataset import Address, Evidence, Mapping, Publication, Release
from elden_rag.evaluation.comparison_inventory import Snapshot, inventory, validate_review
from elden_rag.ingest.comparison_review import ComparisonReview


def _publication(dataset, baseline=None):
    return Publication(
        identity=Release(game="eldenring", dataset=dataset, release="synthetic"),
        scope="excerpt", languages=("zh-CN",), label_en=dataset, baseline=baseline,
        rag_sha256="a" * 64, detail_sha256="b" * 64,
    )


def _stores():
    original = _publication("eldenring")
    target = _publication("other", original.identity)
    return {
        "eldenring": Snapshot(
            original, frozenset({"one", "two"}), frozenset({"one", "two", "a", "b", "hidden"}), {},
            members={"one": ("one", "a", "b"), "two": ("two",)},
            article_types={"one": ("character",), "two": ("item",)},
        ),
        "other": Snapshot(
            target, frozenset({"first", "second"}), frozenset({"first", "second", "p", "q", "other-hidden"}), {},
            members={"first": ("first", "p"), "second": ("second", "q")},
            article_types={"first": ("character",), "second": ("boss",)},
        ),
    }


def _link(original, status="partial"):
    return dict(peer="eldenring", entity=original, status=status, visibility="local_only")


def test_grouped_old_hints_are_diagnostics_not_new_correspondences():
    stores = _stores()
    raw = {"first": _link("one"), "p": _link("a"), "second": _link("a"), "q": _link("b")}
    stores["other"].hints.update(raw)
    report = inventory(stores)
    summary = report["summary"]["other"]
    assert summary["candidate"] == 4 and summary["both_in_catalog"] == 1
    review = summary["unlisted"]
    assert review["rows"] == 3
    assert review["by_reason"] == {"existing_primary_hint": 1, "needs_review": 2}
    assert review["distinct_pairs"] == {"existing_primary_hint": 1, "needs_review": 1}
    assert review["original"] == {"member": 3}
    assert review["target"] == {"member": 2, "article": 1}
    assert review["flags"] == {"different_categories": 2, "multiple_target_articles": 3}
    items = {row["target"]: row for row in report["rows"]}
    assert "catalog_review" not in items["first"]
    assert items["second"]["catalog_review"]["original_article"] == "one"
    assert items["q"]["catalog_review"]["target_article"] == "second"
    assert items["q"]["catalog_review"]["pair_rows"] == 2
    assert items["p"]["original"] == "a" and not items["p"]["both_in_catalog"]
    assert stores["other"].hints == raw
    with pytest.raises(ValueError):
        ComparisonReview.model_validate(report)


def test_unknown_foreign_and_unlisted_endpoints_stay_distinct():
    stores = _stores()
    stores["other"].hints.update({
        "first": _link("absent"), "second": _link("hidden"), "missing-mod": _link("one"),
        "other-hidden": _link("one"), "p": _link(None), "q": {**_link("one"), "peer": "elsewhere"},
    })
    report = inventory(stores)
    group = report["summary"]["other"]
    assert group["unknown"] == 2 and group["unlisted"]["rows"] == 4
    assert group["unlisted"]["by_reason"] == {"missing_endpoint": 2, "excluded_endpoint": 2}
    assert group["unlisted"]["distinct_pairs"] == {}
    assert all("catalog_review" not in r for r in report["rows"] if r["status"] == "unknown")


def test_review_surfaces_conflicting_status_and_non_unique_owners():
    stores = _stores()
    stores["other"].hints.update({"first": _link("one"), "p": _link("a", "modified"), "q": _link("b")})
    row = next(r for r in inventory(stores)["rows"] if r["target"] == "p")
    assert "different_statuses" in row["catalog_review"]["flags"]
    stores["other"].hints["first"] = _link("two")
    row = next(r for r in inventory(stores)["rows"] if r["target"] == "p")
    assert "multiple_original_articles" in row["catalog_review"]["flags"]
    stores["other"] = replace(stores["other"], members={"first": ("p",), "second": ("p",)})
    with pytest.raises(ValueError, match="member"):
        inventory(stores)


def test_grouped_original_member_cannot_pass_article_review():
    stores = _stores()
    base, mod = stores["eldenring"].publication, stores["other"].publication
    plan = ComparisonReview(
        schema_version=1, base=base, mods=(mod,),
        mappings=(Mapping(
            target=Address(owner=mod.identity, entity="first"), original=Address(owner=base.identity, entity="a"),
            status="matched", proof=Evidence(
                owner=mod.identity, source="synthetic-review", revision="verified-version", locator="approved-key",
                license="local authorization", uses=("local",), reviewed=True,
            ),
        ),),
    )
    stores["other"].hints["first"] = _link("a")
    inventory(stores)
    with pytest.raises(ValueError, match="unreachable original"):
        validate_review(plan, stores)
