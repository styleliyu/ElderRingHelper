from __future__ import annotations

from pathlib import Path
from typing import Any
import pytest

from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.fuzzy import (
    FuzzyAliasIndex,
    FuzzySearchConfig,
    bounded_damerau_levenshtein,
    normalize_fuzzy_text,
    _delete_signatures,
)


def _config(**overrides: Any) -> FuzzySearchConfig:
    values = {
        "schema_version": 1,
        "config_version": "test-fuzzy-v1",
        "enabled": True,
        "min_query_length": 3,
        "short_query_length": 4,
        "max_edit_distance": 2,
        "min_similarity": 0.66,
        "max_candidates": 8,
        "max_results": 5,
        "max_delete_variants": 128,
        "max_bucket_size": 64,
        "path": Path("fuzzy.toml"),
        "sha256": "test",
    }
    values.update(overrides)
    return FuzzySearchConfig(**values)


class _Repository:
    build_id = "test-build"

    def __init__(self) -> None:
        self.entities = {
            "weapon:night-and-flame": {
                "entity_id": "weapon:night-and-flame",
                "entity_type": "weapon",
                "name_zh": "夜与火之剑",
                "name_en": "Sword of Night and Flame",
                "is_dlc": 0,
            },
            "weapon:black-knife": {
                "entity_id": "weapon:black-knife",
                "entity_type": "weapon",
                "name_zh": "黑刀",
                "name_en": "Black Knife",
                "is_dlc": 0,
            },
        }
        self.aliases = (
            {
                "alias_id": "1",
                "entity_id": "weapon:night-and-flame",
                "alias": "夜与火之剑",
                "normalized_alias": "夜与火之剑",
                "alias_type": "name_zh",
            },
            {
                "alias_id": "2",
                "entity_id": "weapon:night-and-flame",
                "alias": "Sword of Night and Flame",
                "normalized_alias": "sword of night and flame",
                "alias_type": "name_en",
            },
            {
                "alias_id": "3",
                "entity_id": "weapon:black-knife",
                "alias": "Black Knife",
                "normalized_alias": "black knife",
                "alias_type": "name_en",
            },
        )

    def iter_alias_records(self):
        for row in self.aliases:
            entity = self.entities[row["entity_id"]]
            yield {**row, "entity_type": entity["entity_type"], "is_dlc": entity["is_dlc"]}

    def get_entities_many(self, entity_ids):
        return {
            entity_id: self.entities[entity_id]
            for entity_id in entity_ids
            if entity_id in self.entities
        }


def test_bounded_distance_supports_one_transposition_and_hard_limit() -> None:
    assert bounded_damerau_levenshtein("balckknife", "blackknife", 1) == 1
    assert bounded_damerau_levenshtein("unrelated", "blackknife", 2) is None


def test_grouped_spellings_preserve_original_bucket_order_and_entity_cap() -> None:
    from collections import defaultdict

    repository = _Repository()
    repository.aliases = tuple(
        {"alias_id": str(i), "entity_id": entity, "alias": spelling,
         "normalized_alias": spelling, "alias_type": "alias"}
        for i, (entity, spelling) in enumerate((
            ("weapon:night-and-flame", "abcdef"),
            ("weapon:black-knife", "abcdeg"),
            ("weapon:night-and-flame", "abcdeg"),
            ("weapon:black-knife", "abcdef"),
            ("weapon:night-and-flame", "abcdef"),
        ))
    )
    config = _config(max_bucket_size=1)
    expected = defaultdict(list)
    counts = defaultdict(int)
    for i, row in enumerate(repository.iter_alias_records()):
        for signature in _delete_signatures(
            normalize_fuzzy_text(row["alias"]), config.max_edit_distance,
            limit=config.max_delete_variants,
        ):
            key = (signature, row["entity_id"])
            if counts[key] < config.max_bucket_size:
                expected[signature].append(i)
                counts[key] += 1
    index = FuzzyAliasIndex(repository, config)
    assert index.deletions == {key: tuple(value) for key, value in expected.items()}
    assert len(index.records) == len(repository.aliases)


def test_fuzzy_index_recalls_deletion_and_substitution_from_aliases_only() -> None:
    index = FuzzyAliasIndex(_Repository(), _config())

    chinese = index.find(SearchRequest("夜与火剑", limit=5))
    english = index.find(SearchRequest("Black Kife", limit=5))

    assert [item["entity_id"] for item in chinese] == ["weapon:night-and-flame"]
    assert [item["entity_id"] for item in english] == ["weapon:black-knife"]
    assert chinese[0]["edit_distance"] == 1
    assert english[0]["similarity"] >= 0.9


def test_format_equivalent_name_is_not_discarded_as_zero_distance() -> None:
    index = FuzzyAliasIndex(_Repository(), _config())
    result = index.find(SearchRequest("Sword-of-Night-and-Flame"))
    assert result[0]["entity_id"] == "weapon:night-and-flame"
    assert result[0]["match_kind"] == "exact"
    assert result[0]["edit_distance"] == 0
    assert result[0]["similarity"] == 1.0


def test_meaningful_symbol_is_not_promoted_to_format_equivalent_exact_name() -> None:
    result = FuzzyAliasIndex(_Repository(), _config()).find(SearchRequest("夜与火之剑＋"))
    assert result[0]["entity_id"] == "weapon:night-and-flame"
    assert result[0]["match_kind"] == "fuzzy"
    assert result[0]["edit_distance"] == 1


def test_fuzzy_index_rejects_short_ambiguous_terms_and_can_be_disabled() -> None:
    repository = _Repository()

    assert FuzzyAliasIndex(repository, _config()).find(SearchRequest("黑到")) == ()
    assert FuzzyAliasIndex(repository, _config(enabled=False)).find(
        SearchRequest("Black Kife")
    ) == ()


def test_fuzzy_index_reports_candidate_truncation_at_configured_bound() -> None:
    repository = _Repository()
    shared = tuple(
        {
            "alias_id": str(index),
            "entity_id": "weapon:black-knife",
            "alias": f"Black Knif{suffix}",
            "normalized_alias": f"black knif{suffix}",
            "alias_type": "alias",
        }
        for index, suffix in enumerate("abcdefgh")
    )
    repository.aliases = (*repository.aliases, *shared)
    index = FuzzyAliasIndex(repository, _config(max_candidates=2))

    results = index.find(SearchRequest("Black Kniff", limit=5))

    assert results
    assert results[0]["fuzzy_candidate_count"] == 2
    assert results[0]["fuzzy_candidate_truncated"] is True


@pytest.mark.parametrize("boundary", ["type", "scope", "selected_ids"])
def test_scoped_fuzzy_budget_is_not_consumed_by_out_of_scope_aliases(boundary) -> None:
    repository = _Repository()
    repository.entities["noise"] = {
        "entity_type": "armor" if boundary == "type" else "weapon", "is_dlc": 1,
    }
    repository.aliases = (
        {"alias_id": "noise", "entity_id": "noise", "alias": "Black Kniff", "alias_type": "name_en"},
        *repository.aliases,
    )
    index = FuzzyAliasIndex(repository, _config(max_candidates=1, max_bucket_size=1))
    request = SearchRequest("Black Kniff", entity_types=("weapon",),
                            content_scope="base" if boundary == "scope" else "all",
                            allowed_entity_ids=frozenset({"weapon:black-knife"}) if boundary == "selected_ids" else None)
    assert [r["entity_id"] for r in index.find(request)] == ["weapon:black-knife"]


def test_prepared_index_keeps_order_and_rebuilds_on_corruption_or_wrong_binding(tmp_path, monkeypatch):
    repository = _Repository()
    repository.database_path = tmp_path / "index.sqlite"
    repository.manifest = {"database_sha256": "fixture"}
    index = FuzzyAliasIndex(repository, _config())
    expected = dict(index.deletions)
    index.write_cache()
    import elden_rag.retrieval.fuzzy as module
    original = module._delete_signatures
    monkeypatch.setattr(module, "_delete_signatures", lambda *a, **kw: pytest.fail("prepared index should avoid rebuilding"))
    prepared = FuzzyAliasIndex(repository, _config())
    assert dict(prepared.deletions) == expected
    assert prepared.deletions._keys.readonly
    prepared.write_cache()  # Reusing a verified mapped file does not truncate it.
    del prepared
    monkeypatch.setattr(module, "_delete_signatures", original)
    (tmp_path / "fuzzy-index.bin").write_bytes(b"corrupt")
    rebuilt = FuzzyAliasIndex(repository, _config())
    assert dict(rebuilt.deletions) == expected
    rebuilt.write_cache()
    repository.manifest = {"database_sha256": "different"}
    assert dict(FuzzyAliasIndex(repository, _config()).deletions) == expected


@pytest.mark.parametrize("bad", ["missing", "wrong_config", "wrong_build", "malformed", "missing_bin"])
def test_optional_index_falls_back_without_rewriting(tmp_path, bad):
    repository = _Repository()
    repository.database_path = tmp_path / "knowledge.sqlite3"
    original = FuzzyAliasIndex(repository, _config())
    original.write_cache()
    assert FuzzyAliasIndex(repository, _config()).loaded_from_cache
    config = _config()
    if bad == "missing":
        (tmp_path / "fuzzy-index.json").unlink()
    elif bad == "missing_bin":
        (tmp_path / "fuzzy-index.bin").unlink()
    elif bad == "malformed":
        (tmp_path / "fuzzy-index.json").write_text("[]")
    elif bad == "wrong_config":
        config = _config(sha256="changed")
    else:
        repository.build_id = "other"
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    fallback = FuzzyAliasIndex(repository, config)
    assert not fallback.loaded_from_cache
    assert dict(fallback.deletions) == dict(original.deletions)
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}


@pytest.mark.parametrize("accelerated", [True, False])
@pytest.mark.parametrize("field", ["offset", "posting"])
def test_mapped_index_validates_internal_bounds_even_with_matching_checksum(tmp_path, monkeypatch, accelerated, field):
    import hashlib
    import json
    import struct
    import sys

    import numpy

    monkeypatch.setitem(sys.modules, "numpy", numpy if accelerated else None)
    repository = _Repository()
    repository.database_path = tmp_path / "index.sqlite"
    index = FuzzyAliasIndex(repository, _config())
    index.write_cache()
    path = tmp_path / "fuzzy-index.bin"
    payload = bytearray(path.read_bytes())
    keys, offsets, _, _ = struct.unpack_from("<4Q", payload)
    position = 32 + keys + (4 if field == "offset" else offsets)
    struct.pack_into("<I", payload, position, 0xFFFFFFFF)
    path.write_bytes(payload)
    meta = path.with_suffix(".json")
    data = json.loads(meta.read_bytes())
    data["sha256"] = hashlib.sha256(payload).hexdigest()
    meta.write_text(json.dumps(data), encoding="utf8")
    fallback = FuzzyAliasIndex(repository, _config())
    assert not fallback.loaded_from_cache
    assert dict(fallback.deletions) == dict(index.deletions)


@pytest.mark.parametrize("fault", ["database", "records", "truncated", "empty"])
def test_invalid_prepared_index_preserves_bilingual_suggestions(tmp_path: Path, fault: str) -> None:
    import json

    repository = _Repository()
    repository.database_path = tmp_path / "index.sqlite"
    repository.manifest = {"database_sha256": "original"}
    original = FuzzyAliasIndex(repository, _config())
    requests = [SearchRequest(q) for q in ("夜与火剑", "Black Kife", "Tincloud Passport")]
    expected = [original.find(request) for request in requests]
    assert expected[0] and expected[1] and not expected[2]
    original.write_cache()
    meta = tmp_path / "fuzzy-index.json"
    binary = tmp_path / "fuzzy-index.bin"
    if fault == "database":
        repository.manifest = {"database_sha256": "other"}
    elif fault == "records":
        binding = json.loads(meta.read_bytes())
        binding["records"] += 1
        meta.write_text(json.dumps(binding), encoding="utf8")
    else:
        binary.write_bytes(binary.read_bytes()[:12] if fault == "truncated" else b"")
    before = (meta.read_bytes(), binary.read_bytes())
    fallback = FuzzyAliasIndex(repository, _config())
    assert not fallback.loaded_from_cache
    assert [fallback.find(request) for request in requests] == expected
    assert (meta.read_bytes(), binary.read_bytes()) == before
