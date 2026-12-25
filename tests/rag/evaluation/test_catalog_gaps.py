from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.catalog_gap_audit import _image_bindings, _standard_routes
from elden_rag.evaluation.catalog_gaps import (
    audit_acquisitions,
    catalog_gaps,
    is_global_merchant,
    sample_gaps,
)
from elden_rag.evaluation.player_coverage import sha256


def route(owner, rid, method="unknown", **values):
    return {
        "acquisition_id": rid, "entity_id": owner, "acquisition_type": method,
        "source_refs": [{"source_id": "private", "path": "must-not-be-emitted"}],
        "source_record_id": rid, "build_id": "v1", **values,
    }


def observe(rows, members=None, *, dataset="eldenring"):
    return audit_acquisitions(
        rows, members or {"a": ("a", "b"), "c": ("c",), "d": ("d",)},
        dataset=dataset, build_id="v1", project=lambda r: True if r.get("location") else None,
    )


def test_entity_and_article_denominators_remain_separate():
    result = observe([
        route("a", "a1", "unknown", source_tags=["audit:prerequisites_sanitized"]),
        route("b", "b1", "merchant", location="verified"),
        route("c", "c1", "enemy_drop", source_tags=["unnamed_npc"]),
        route("c", "c2", "map_lot", requirements=[{"summary_zh": "raw text"}]),
    ])
    assert result.totals["rows"] == 4 and result.totals["kept"] == 1
    assert result.entities == {"a", "b", "c"} and result.filtered_entities == {"a", "c"}
    assert result.articles == {"a", "c"} and result.filtered_articles == {"c"}
    assert result.diagnostics["prerequisites_removed"] == 1
    assert result.reasons == {"unknown_method": 1, "missing_actor": 1, "unmapped_location": 1}
    assert list(result.review["c"][0]) == ["entity", "route", "method", "reason"]
    assert "must-not-be-emitted" not in json.dumps(result.report())
    assert "raw text" not in json.dumps(result.review)


@pytest.mark.parametrize("bad", ["foreign", "orphan", "duplicate", "ambiguous_member"])
def test_bad_article_or_build_binding_is_an_error(bad):
    rows = [route("a", "one")]
    members = {"a": ("a", "b")}
    if bad == "foreign":
        rows[0]["build_id"] = "v0"
    if bad == "orphan":
        rows[0]["entity_id"] = "missing"
    if bad == "duplicate":
        rows.append(dict(rows[0]))
    if bad == "ambiguous_member":
        members["c"] = ("b", "c")
    with pytest.raises(ValueError):
        observe(rows, members)


def test_coverage_flags_secondary_risks_without_deduplicating_or_discarding_rows():
    evidence = {"source_record_id": "shared", "local_param_row_id": "1"}
    result = observe([
        route("a", "first", "merchant", **evidence), route("a", "second", "merchant", **evidence),
        route("c", "other", "boss_reward", source_refs=[]),
        route("d", "stale", "pickup", source_entity_id="missing", location="ok"),
    ])
    assert result.totals["rows"] == 4
    assert result.diagnostics == {"repeated_locator": 1, "source_missing": 1, "actor_outside_catalog": 1}
    assert result.reasons == {"unmapped_shop": 2, "unresolved_trigger": 1}


@pytest.mark.parametrize("method, parameter, locator, flagged", [
    ("omnipotent_merchant", None, None, True),
    ("merchant", "9079999", None, False),
    ("merchant", "9080000", None, True),
    ("remembrance_exchange", "9080100", "ShopLineupParam:9080100", True),
    ("remembrance_exchange", "9080300", None, True),
    ("ash_duplication", "9080100", None, True),
    ("dragon_communion_exchange", "9080900", None, True),
    ("crafting", "9080099", "ShopLineupParam_Recipe:9080099", False),
    ("map_lot", "9999999", "ItemLotParam_map:9999999:1", False),
    ("unknown", "1", "ShopLineupParam:9080000", True),
])
def test_global_merchant_policy_is_scoped_to_shop_rows(method, parameter, locator, flagged):
    assert is_global_merchant(method, parameter, locator) == flagged
    row = route("a", "x", method, local_param_row_id=parameter, source_record_id=locator)
    if flagged:
        with pytest.raises(ValueError, match="global merchant"):
            observe([row], dataset="the-hollow-throne")
    else:
        observe([row], dataset="the-hollow-throne")
    observe([row], dataset="another")


def test_deterministic_review_slice_covers_high_value_categories():
    types = ["weapon", "armor", "talisman", "consumable", "spirit_ash", "item"]
    articles = {f"entity{n}": types[n % len(types)] for n in range(72)}
    ids = sample_gaps(articles, limit=30)
    assert len(ids) == len(set(ids)) == 30
    assert {articles[e] for e in ids} == set(types)
    assert ids == sample_gaps(dict(reversed(list(articles.items()))), limit=30)
    assert set(sample_gaps(articles, limit=200)) == set(articles)
    with pytest.raises(ValueError):
        sample_gaps(articles, limit=0)


def test_duplicate_names_require_same_kind_and_hint_and_images_are_not_names():
    def item(eid, kind="location", hint=None, en=None):
        return {"id": eid, "type": kind, "name": "同名", "name_en": en, "disambiguation_hint": hint}

    rows = [item("a"), item("b", en="Second"), item("c", hint="Site"), item("d", "skill", en="Skill")]
    result = catalog_gaps(rows, {"c"})
    assert result["articles"] == 4
    assert result["missing_english"] == {"location": 2}
    assert result["missing_images"] == {"location": 2, "skill": 1}
    assert result["collision_groups"] == [["a", "b"]]
    assert result["missing_english_ids"] == ["a", "c"]
    assert result["missing_image_ids"] == ["a", "b", "d"]
    with pytest.raises(ValueError):
        catalog_gaps([*rows, rows[0]], {"a"})
    with pytest.raises(ValueError):
        catalog_gaps(rows, {"missing"})


@pytest.mark.parametrize("fault", ["valid", "wrong_release", "wrong_hash", "other_owner", "global_merchant"])
def test_standard_routes_require_same_release_and_digest(tmp_path, fault):
    pub = Publication.model_validate({
        "identity": {"game": "eldenring", "dataset": "the-hollow-throne", "release": "v1"},
        "scope": "snapshot", "label_en": "Test", "languages": ("en",),
        "rag_sha256": "a" * 64, "detail_sha256": "b" * 64,
    })
    source = tmp_path / "standard.sqlite3"
    db = sqlite3.connect(source)
    try:
        db.executescript("""
            CREATE TABLE releases(id, game, dataset, version);
            INSERT INTO releases VALUES(42, 'eldenring', 'the-hollow-throne', 'v1');
            CREATE TABLE routes(release, method, param_row, record);
        """)
        db.execute("INSERT INTO routes VALUES(?, ?, ?, ?)", (
            43 if fault == "other_owner" else 42, "merchant",
            "9080000" if fault == "global_merchant" else "10", None,
        ))
        db.commit()
    finally:
        db.close()
    manifest = {
        "dataset": pub.identity.dataset, "release": "v2" if fault == "wrong_release" else "v1",
        "artifacts": {
            "standard_sqlite_sha256": "e" * 64 if fault == "wrong_hash" else sha256(source),
            "rag_database_sha256": pub.rag_sha256, "detail_database_sha256": pub.detail_sha256,
        },
    }
    (tmp_path / "overlay-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if fault == "valid":
        assert _standard_routes(source, pub) == 1
    else:
        with pytest.raises(ValueError):
            _standard_routes(source, pub)


def test_mapped_variants_must_be_available_from_the_approved_source(tmp_path):
    catalog = SimpleNamespace(build_id="v1", article_names={"first": "First", "second": "Second"})
    file = tmp_path / "verified.webp"
    file.write_bytes(b"synthetic")
    variant = SimpleNamespace(
        thumbnail=SimpleNamespace(url="/original/thumb/image.webp"),
        detail=SimpleNamespace(url="/original/detail/image.webp"),
    )
    native = SimpleNamespace(
        thumbnail=SimpleNamespace(url="/new/thumb/clean.webp"),
        detail=SimpleNamespace(url="/new/detail/clean.webp"), alternatives=(variant,),
    )
    original = SimpleNamespace(file=lambda version, kind, name: file if version == "original" else None)
    images = SimpleNamespace(
        build_ids={"v1"}, version="new", get=lambda key, build_id: native,
        file=lambda version, kind, name: file if version == "new" else None,
    )
    assert _image_bindings(catalog, images, original) == ({"first", "second"}, 4)
    with pytest.raises(ValueError, match="manifest"):
        _image_bindings(catalog, images, None)
    file.write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        _image_bindings(catalog, images, original)
    images.build_ids = {"stale"}
    with pytest.raises(ValueError, match="bound"):
        _image_bindings(catalog, images, original)
