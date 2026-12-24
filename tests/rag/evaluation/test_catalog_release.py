import importlib.util
import json
from pathlib import Path

import pytest

from elden_rag.evaluation.catalog_release import (
    available_versions,
    catalog_total,
    check_registry,
    expectations,
    violations,
)


def _load_audit_module():
    script = Path(__file__).resolve().parents[3] / "scripts/audit_player_catalog_repair.py"
    spec = importlib.util.spec_from_file_location("audit_player_catalog_repair", script)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def report():
    rows = {}
    for name, spec in expectations().items():
        if name == "baseline":
            continue
        n = spec["total"]
        rows[name] = dict(
            build_id=spec["detail"][0],
            catalog=dict(
                failed_pages=[],
                duplicate_count=0,
                expected_total=n,
                fetched_unique=n,
                ids=list(range(n)),
            ),
            detail_scan=dict(ids=list(range(n)), failed_count=0, skipped_count=0),
            ssr_audit=dict(failed=[], hits=[]),
            image_http_spot_check=dict(failed=[]),
            search_probes={},
            category_filter_matrix={},
            findings_by_section_and_reason={},
            unknown_diff_fields_top40=[],
            unknown_diff_labels_top40=[],
            novel_acq_phrases_top30=[],
        )
    return dict(dataset_count=3, datasets=rows)


def test_versions_and_missing_dataset(report):
    assert "v031" in available_versions() and "player-v3" in available_versions()
    assert catalog_total("v031") == 4479
    assert catalog_total("player-v3") == 4332
    assert violations(report, 0) == []
    del report["datasets"]["convergence"]
    assert violations(report, 0) == ["dataset-set"]


@pytest.mark.parametrize(
    "section,key,value,reason",
    [
        (None, "build_id", "wrong", "binding"),
        ("catalog", "expected_total", 4479, "coverage"),
        ("catalog", "duplicate_count", 1, "coverage"),
        ("detail_scan", "ids", [], "coverage"),
        ("detail_scan", "skipped_count", 1, "skipped"),
        ("image_http_spot_check", "failed", ["bad"], "image"),
        ("ssr_audit", "hits", ["wrong_label"], "content"),
        ("ssr_audit", "failed", ["404"], "request"),
        ("findings_by_section_and_reason", "entry", {"empty_content": 1}, "content"),
        (None, "unknown_diff_labels_top40", ["unknown"], "review"),
    ],
)
def test_strict_report_blocks_invalid_release(report, section, key, value, reason):
    row = report["datasets"]["the-hollow-throne"]
    (row[section] if section else row)[key] = value
    assert violations(report, 0) == ["the-hollow-throne/" + reason]


def test_check_registry_detects_missing_dataset_wrong_hash_and_missing_aliases(tmp_path: Path):
    spec = expectations("player-v3")
    valid_conv_alias = tmp_path / "conv-aliases.json"
    valid_tht_alias = tmp_path / "tht-aliases.json"
    valid_conv_alias.write_text("{}", encoding="utf-8")
    valid_tht_alias.write_text("{}", encoding="utf-8")

    reg = {
        "schema_version": 2,
        "base": {
            "rag_sha256": spec["eldenring"]["rag"][1],
            "detail_sha256": spec["eldenring"]["detail"][1],
        },
        "datasets": [
            {
                "id": "convergence",
                "rag_build_id": spec["convergence"]["rag"][0],
                "detail_build_id": spec["convergence"]["detail"][0],
                "publication": {
                    "rag_sha256": spec["convergence"]["rag"][1],
                    "detail_sha256": spec["convergence"]["detail"][1],
                },
                "image_mapping_manifest": str(valid_conv_alias),
            },
            {
                "id": "the-hollow-throne",
                "rag_build_id": spec["the-hollow-throne"]["rag"][0],
                "detail_build_id": spec["the-hollow-throne"]["detail"][0],
                "publication": {
                    "rag_sha256": spec["the-hollow-throne"]["rag"][1],
                    "detail_sha256": spec["the-hollow-throne"]["detail"][1],
                },
                "image_mapping_manifest": str(tmp_path / "missing-tht-aliases.json"),
            },
        ],
    }
    reg_path = tmp_path / "registry.json"
    reg_path.write_text(json.dumps(reg), encoding="utf-8")

    result = check_registry(reg_path, raise_on_error=False)
    assert not result["ok"]
    assert result["image_mapping"]["convergence"]["fallback_reason"] == "sha256_mismatch"
    assert result["image_mapping"]["the-hollow-throne"]["fallback_reason"] == "file_missing"
    with pytest.raises(ValueError, match="image aliases"):
        check_registry(reg_path, raise_on_error=True)

    # Missing sub-dataset must also be caught
    reg["datasets"] = reg["datasets"][:1]
    reg_path.write_text(json.dumps(reg), encoding="utf-8")
    res_missing = check_registry(reg_path, raise_on_error=False)
    assert not res_missing["ok"]
    assert any("missing or duplicate dataset" in err for err in res_missing["errors"])


def test_audit_detail_payload_flags_empty_content_and_wrong_identity():
    mod = _load_audit_module()
    empty = mod._audit_detail_payload("the-hollow-throne", "er:weapon:1", {"entry": {}, "sections": []})
    reasons_empty = {f["reason"] for f in empty["findings"]}
    assert "empty_content" in reasons_empty
    assert "wrong_identity" in reasons_empty

    wrong_id = mod._audit_detail_payload(
        "the-hollow-throne",
        "er:weapon:1",
        {"entry": {"entity_id": "er:weapon:2", "entity_type": "weapon"}, "sections": [{"kind": "overview", "data": {}}]},
    )
    assert {f["reason"] for f in wrong_id["findings"]} == {"wrong_identity"}


def test_audit_cli_strict_vs_non_strict_exit_codes(tmp_path: Path, monkeypatch):
    mod = _load_audit_module()

    class _FakePool:
        def __init__(self, base_url: str) -> None:
            self.base_url = base_url

        def get_json(self, path: str):
            if path == "/v1/datasets":
                return 200, {"datasets": [{"id": "eldenring", "api_prefix": ""}]}
            return 404, {}

    def _fake_audit_dataset(pool, ds, *, workers, max_linked_extra):
        return {
            "dataset_id": ds["id"],
            "api_prefix": "",
            "build_id": "wrong-build",
            "elapsed_seconds": 0.01,
            "catalog": {
                "expected_total": 1,
                "fetched_unique": 1,
                "missing_count": 0,
                "duplicate_count": 0,
                "ids": ["er:weapon:1"],
                "duplicate_ids": [],
                "failed_pages": [],
            },
            "detail_scan": {
                "ids": ["er:weapon:1"],
                "primary_count": 1,
                "extra_linked_scanned": 0,
                "total_unique_scanned": 1,
                "failed_count": 0,
                "failed_samples": [],
                "skipped_count": 0,
                "skipped_sample": [],
            },
            "image_http_spot_check": {"checked": 0, "ok": 0, "failed": []},
            "search_probes": {},
            "category_filter_matrix": {},
            "findings_by_section_and_reason": {},
            "unknown_diff_fields_top40": [],
            "unknown_diff_labels_top40": [],
            "novel_acq_phrases_top30": [],
            "ssr_audit": {"checked": 0, "failed": [], "hits": []},
        }

    monkeypatch.setattr(mod, "_HttpPool", _FakePool)
    monkeypatch.setattr(mod, "_audit_dataset", _fake_audit_dataset)

    out_relaxed = tmp_path / "relaxed.json"
    monkeypatch.setattr("sys.argv", ["audit", "--base-url", "http://127.0.0.1:9", "--output", str(out_relaxed)])
    assert mod.main() == 0
    saved = json.loads(out_relaxed.read_text(encoding="utf-8"))
    assert "dataset-set" in saved["violations"]
    assert "eldenring/binding" in saved["violations"]

    out_strict = tmp_path / "strict.json"
    monkeypatch.setattr("sys.argv", ["audit", "--base-url", "http://127.0.0.1:9", "--output", str(out_strict), "--strict"])
    assert mod.main() == 1
