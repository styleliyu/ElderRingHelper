"""Independent release expectations, registry checks, and projection load audits."""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST = REPO_ROOT / "config/rag/catalog-release.json"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def available_versions() -> tuple[str, ...]:
    return tuple(json.loads(MANIFEST.read_bytes()).keys())


def expectations(version: str = "player-v3") -> dict[str, Any]:
    raw = json.loads(MANIFEST.read_bytes())
    if version not in raw:
        raise ValueError(f"unknown catalog release version: {version}")
    return dict(raw[version])


def catalog_total(version: str) -> int:
    return int(expectations(version)["the-hollow-throne"]["total"])


def violations(
    report: dict[str, Any],
    max_skipped: int,
    *,
    catalog_version: str = "player-v3",
) -> list[str]:
    expected = expectations(catalog_version)
    expected.pop("baseline", None)
    datasets = report["datasets"]
    errors: list[str] = []
    if set(datasets) != set(expected) or report["dataset_count"] != len(expected):
        errors.append("dataset-set")
    for name in datasets.keys() & expected.keys():
        row = datasets[name]
        cat, scan, ssr = row["catalog"], row["detail_scan"], row["ssr_audit"]
        if row["build_id"] != expected[name]["detail"][0]:
            errors.append(f"{name}/binding")
        if (
            cat["failed_pages"]
            or scan["failed_count"]
            or ssr["failed"]
            or any("error" in probe for probe in row["search_probes"].values())
            or any(
                not isinstance(v, int) or v < 0
                for group in row["category_filter_matrix"].values()
                for v in group.values()
            )
        ):
            errors.append(f"{name}/request")
        if (
            cat["duplicate_count"]
            or cat["expected_total"] != expected[name]["total"]
            or cat["fetched_unique"] != expected[name]["total"]
            or not set(cat["ids"]).issubset(scan["ids"])
            or len(set(cat["ids"])) != expected[name]["total"]
        ):
            errors.append(f"{name}/coverage")
        if scan["skipped_count"] > max_skipped:
            errors.append(f"{name}/skipped")
        if row["image_http_spot_check"]["failed"]:
            errors.append(f"{name}/image")
        if ssr["hits"] or any(row["findings_by_section_and_reason"].values()):
            errors.append(f"{name}/content")
        if (
            row["unknown_diff_fields_top40"]
            or row["unknown_diff_labels_top40"]
            or row["novel_acq_phrases_top30"]
        ):
            errors.append(f"{name}/review")
    return sorted(errors)


def check_registry(
    path: Path,
    *,
    catalog_version: str = "player-v3",
    raise_on_error: bool = True,
) -> dict[str, Any]:
    """Validate private three-dataset registry bindings and image-alias manifests."""
    spec = expectations(catalog_version)
    registry = json.loads(path.read_bytes())
    errors: list[str] = []
    image_mapping: dict[str, dict[str, Any]] = {}
    bindings: dict[str, dict[str, Any]] = {}

    mods = registry.get("datasets") or []
    expected_mods = {"convergence", "the-hollow-throne"}
    actual_mod_ids = [row.get("id") for row in mods]
    if len(mods) != len(expected_mods) or set(actual_mod_ids) != expected_mods:
        errors.append("dataset_set: missing or duplicate dataset")

    base = registry.get("base") or {}
    for layer in ("rag", "detail"):
        exp_sha = spec["eldenring"][layer][1]
        act_sha = base.get(layer + "_sha256")
        loaded = act_sha == exp_sha
        bindings[f"eldenring/{layer}"] = {
            "expected": exp_sha,
            "actual": act_sha,
            "loaded": loaded,
            "fallback_reason": None if loaded else "sha256_mismatch",
        }
        if not loaded:
            errors.append(f"eldenring/{layer}: base mismatch")

    for row in mods:
        name = str(row.get("id") or "")
        if name not in spec:
            continue
        pub = row.get("publication") or {}
        for layer in ("rag", "detail"):
            exp = list(spec[name][layer])
            act = [row.get(layer + "_build_id"), pub.get(layer + "_sha256")]
            loaded = act == exp
            bindings[f"{name}/{layer}"] = {
                "expected": exp,
                "actual": act,
                "loaded": loaded,
                "fallback_reason": None if loaded else "binding_mismatch",
            }
            if not loaded:
                errors.append(f"{name}/{layer}: binding mismatch")
        exp_alias_sha = spec[name].get("aliases_sha256")
        raw_alias = row.get("image_mapping_manifest")
        alias_path = Path(raw_alias) if isinstance(raw_alias, str) and raw_alias else None
        if alias_path is None or not alias_path.is_file():
            image_mapping[name] = {
                "expected": exp_alias_sha,
                "actual": None,
                "loaded": False,
                "fallback_reason": "file_missing",
            }
            errors.append(f"{name}: image aliases missing")
        else:
            act_alias_sha = _sha256_file(alias_path)
            ok = act_alias_sha == exp_alias_sha
            image_mapping[name] = {
                "expected": exp_alias_sha,
                "actual": act_alias_sha,
                "loaded": ok,
                "fallback_reason": None if ok else "sha256_mismatch",
            }
            if not ok:
                errors.append(f"{name}: image aliases mismatch")

    result = {
        "ok": not errors,
        "errors": errors,
        "bindings": bindings,
        "image_mapping": image_mapping,
    }
    if raise_on_error and errors:
        raise ValueError("; ".join(errors))
    return result


def inspect_serving_tree(
    root: Path,
    *,
    registry_path: Path | None = None,
    runtime_manifest_path: Path | None = None,
    catalog_version: str = "player-v3",
    execute_probes: bool = True,
) -> dict[str, Any]:
    """Verify source DB hashes and actual projection loading across the 4-tree layout.

    Reports expected / actual / loaded / fallback_reason for serving_reads, catalog,
    structured_search, fuzzy, vector, image_mapping, and overlay bindings.
    """
    from elden_rag.application.catalog import CatalogQuery, CatalogService
    from elden_rag.retrieval.fuzzy import FuzzyAliasIndex, FuzzySearchConfig
    from elden_rag.retrieval.structured import StructuredRetriever
    from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
    from elden_rag.storage.serving_reads import _RULES

    spec = expectations(catalog_version)
    fuzzy_cfg = FuzzySearchConfig.from_toml(REPO_ROOT / "config/rag/fuzzy.toml")
    root = root.resolve()
    errors: list[str] = []
    files: list[dict[str, Any]] = []
    datasets_report: dict[str, dict[str, Any]] = {}
    baseline_targets: dict[str, tuple[Path, str]] = {}

    for layer, cls in (
        ("rag", ReadOnlyRepository),
        ("detail", DetailReadOnlyRepository),
    ):
        for name in ("baseline", "eldenring", "convergence", "the-hollow-throne"):
            directory = root / name / layer
            expected_id, expected_sha = spec[name][layer]
            overlay = name == "the-hollow-throne"
            detail = layer == "detail"
            ds_entry = datasets_report.setdefault(name, {})

            with cls.open_current(directory) as repo:
                actual_db_sha = _sha256_file(repo.database_path)
                if repo.build_id != expected_id or actual_db_sha != expected_sha:
                    errors.append(f"{name}/{layer}: source mismatch")
                target = repo.database_path.with_name("serving-reads.sqlite3")
                sr_status = dict(getattr(repo, "_serving_reads_status", None) or {})
                sr_loaded = repo._serving_reads is not None
                sr_sha = _sha256_file(target) if target.is_file() else None
                if not sr_loaded:
                    errors.append(
                        f"{name}/{layer}: serving_reads fallback ({sr_status.get('fallback_reason')})"
                    )
                if target.is_file():
                    with closing(
                        sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)
                    ) as db:
                        meta = json.loads(
                            db.execute("SELECT payload FROM metadata").fetchone()[0]
                        )
                    if (
                        meta.get("kind") != layer
                        or meta.get("rules") != _RULES
                        or bool(meta.get("overlay")) != overlay
                    ):
                        errors.append(f"{name}/{layer}: projection metadata mismatch")
                    if name == "baseline" and sr_sha is not None:
                        baseline_targets[layer] = (target, sr_sha)
                    if overlay:
                        binding = meta.get("overlay_base") or {}
                        raw_path = binding.get("path")
                        exp_base = baseline_targets.get(layer)
                        resolved_ok = False
                        rel_ok = False
                        sha_ok = False
                        if isinstance(raw_path, str) and exp_base is not None:
                            p = Path(raw_path)
                            rel_ok = not p.is_absolute()
                            resolved_ok = (target.parent / p).resolve() == exp_base[0].resolve()
                            sha_ok = binding.get("sha256") == exp_base[1]
                        ov_ok = rel_ok and resolved_ok and sha_ok and sr_loaded
                        ds_entry[f"overlay_{layer}"] = {
                            "expected": {
                                "relative_path": True,
                                "base_sha256": exp_base[1] if exp_base else None,
                            },
                            "actual": {
                                "path": raw_path,
                                "relative_path": rel_ok,
                                "base_sha256": binding.get("sha256"),
                            },
                            "loaded": ov_ok,
                            "fallback_reason": None
                            if ov_ok
                            else (
                                "absolute_base_path"
                                if not rel_ok
                                else "base_path_mismatch"
                                if not resolved_ok
                                else "base_sha256_mismatch"
                                if not sha_ok
                                else sr_status.get("fallback_reason")
                            ),
                        }
                        if not ov_ok:
                            errors.append(f"{name}/{layer}: overlay baseline mismatch")

                ds_entry[f"serving_reads_{layer}"] = {
                    "expected": {
                        "rules": _RULES,
                        "build_id": expected_id,
                        "database_sha256": expected_sha,
                        "overlay": overlay,
                    },
                    "actual": {
                        "rules": sr_status.get("actual_rules"),
                        "build_id": sr_status.get("actual_build_id"),
                        "database_sha256": sr_status.get("actual_database_sha256"),
                        "file_sha256": sr_sha,
                        "overlay": sr_status.get("overlay"),
                    },
                    "loaded": sr_loaded,
                    "fallback_reason": sr_status.get("fallback_reason"),
                }

                row: dict[str, Any] = {
                    "dataset": name,
                    "layer": layer,
                    "build_id": expected_id,
                    "sha256": sr_sha,
                    "loaded": sr_loaded,
                    "fallback_reason": sr_status.get("fallback_reason"),
                }

                if not detail:
                    # structured_search
                    structured = StructuredRetriever(repo, use_prepared=True)
                    struct_expected = (
                        "structured-overlay.json" if overlay else "structured-search.json"
                    )
                    struct_path = repo.database_path.with_name(struct_expected)
                    struct_ok = bool(structured.prepared)
                    ds_entry["structured_search"] = {
                        "expected": struct_expected,
                        "actual": struct_path.name if struct_path.is_file() else None,
                        "loaded": struct_ok,
                        "fallback_reason": None
                        if struct_ok
                        else ("file_missing" if not struct_path.is_file() else "fallback_to_source"),
                    }
                    if not struct_ok and name != "baseline":
                        errors.append(f"{name}/rag: structured_search fallback")

                    # fuzzy
                    fuzzy_index = FuzzyAliasIndex(repo, fuzzy_cfg)
                    fuzzy_expected = "fuzzy-overlay.json" if overlay else "fuzzy-index.bin"
                    fuzzy_path = repo.database_path.with_name(fuzzy_expected)
                    fuzzy_ok = bool(fuzzy_index.loaded_from_cache or fuzzy_index._overlay_fuzzy)
                    ds_entry["fuzzy"] = {
                        "expected": fuzzy_expected,
                        "actual": fuzzy_path.name if fuzzy_path.is_file() else None,
                        "loaded": fuzzy_ok,
                        "fallback_reason": None
                        if fuzzy_ok
                        else ("file_missing" if not fuzzy_path.is_file() else "rebuilt_in_memory"),
                    }
                    if not fuzzy_ok and name != "baseline":
                        errors.append(f"{name}/rag: fuzzy cache fallback")

                    # vector
                    vec_manifest_path = repo.database_path.parent / "hybrid/vector-manifest.json"
                    if vec_manifest_path.is_file():
                        vec_meta = json.loads(vec_manifest_path.read_bytes())
                        vec_db_sha = vec_meta.get("database_sha256")
                        vec_ok = vec_db_sha == expected_sha
                        vec_reason = None if vec_ok else "database_sha256_mismatch"
                        if vec_ok and runtime_manifest_path is not None and name != "baseline":
                            if not runtime_manifest_path.is_file():
                                vec_ok = False
                                vec_reason = "runtime_manifest_missing"
                        ds_entry["vector"] = {
                            "expected": expected_sha,
                            "actual": vec_db_sha,
                            "loaded": vec_ok,
                            "fallback_reason": vec_reason,
                        }
                        if not vec_ok and name != "baseline":
                            errors.append(f"{name}/rag: vector manifest mismatch ({vec_reason})")
                    else:
                        ds_entry["vector"] = {
                            "expected": expected_sha,
                            "actual": None,
                            "loaded": False,
                            "fallback_reason": "file_missing",
                        }
                        if name != "baseline":
                            errors.append(f"{name}/rag: vector manifest missing")

                    if execute_probes and name != "baseline":
                        probe_chunks = repo.chunks_for_entities(("er:weapon:9060000",), limit=2)
                        ds_entry["rag_probe"] = {
                            "entity_id": "er:weapon:9060000",
                            "chunks": len(probe_chunks.get("er:weapon:9060000", ())),
                            "serving_reads_active": repo._serving_reads is not None,
                        }
                else:
                    if name != "baseline":
                        cat_path = repo.database_path.with_name("catalog.sqlite3")
                        with closing(CatalogService(repo, use_prepared=True)) as catalog:
                            cat_loaded = bool(catalog.prepared)
                            cat_total = (
                                catalog.browse(CatalogQuery(limit=1))["total"]
                                if execute_probes
                                else None
                            )
                        row["total"] = cat_total
                        exp_total = spec[name]["total"]
                        cat_ok = cat_loaded and (
                            not execute_probes or cat_total == exp_total
                        )
                        ds_entry["catalog"] = {
                            "expected": {"prepared": True, "total": exp_total},
                            "actual": {
                                "prepared": cat_loaded,
                                "file_sha256": _sha256_file(cat_path)
                                if cat_path.is_file()
                                else None,
                                "total": cat_total,
                            },
                            "loaded": cat_ok,
                            "fallback_reason": None
                            if cat_ok
                            else (
                                "file_missing"
                                if not cat_path.is_file()
                                else "catalog_fallback"
                                if not cat_loaded
                                else "total_mismatch"
                            ),
                        }
                        if not cat_ok:
                            errors.append(f"{name}/detail: catalog check failed ({cat_total} vs {exp_total})")
                        if execute_probes:
                            ent = repo.get_entity("er:weapon:9060000")
                            ds_entry["detail_probe"] = {
                                "entity_id": "er:weapon:9060000",
                                "found": ent is not None,
                                "prepared_equipment_filtering": bool(
                                    repo.prepared_equipment_filtering
                                ),
                            }
                files.append(row)

    image_mapping: dict[str, Any] | None = None
    if registry_path is not None:
        reg_check = check_registry(
            registry_path, catalog_version=catalog_version, raise_on_error=False
        )
        image_mapping = reg_check["image_mapping"]
        if not reg_check["ok"]:
            errors.extend(f"registry/{err}" for err in reg_check["errors"])

    return {
        "schema_version": 2,
        "catalog_version": catalog_version,
        "rules": _RULES,
        "ok": not errors,
        "errors": errors,
        "files": files,
        "datasets": datasets_report,
        "image_mapping": image_mapping,
    }


def inspect_serving_tree_subprocess(
    root: Path,
    *,
    registry_path: Path | None = None,
    runtime_manifest_path: Path | None = None,
    catalog_version: str = "player-v3",
    execute_probes: bool = True,
) -> dict[str, Any]:
    """Run inspect_serving_tree inside a fresh Python process to prevent cached false positives."""
    code = (
        "import json, sys; from pathlib import Path; "
        "from elden_rag.evaluation.catalog_release import inspect_serving_tree; "
        "p = json.loads(sys.argv[1]); "
        "res = inspect_serving_tree("
        "Path(p['root']), "
        "registry_path=Path(p['registry']) if p['registry'] else None, "
        "runtime_manifest_path=Path(p['runtime']) if p['runtime'] else None, "
        "catalog_version=p['version'], "
        "execute_probes=p['probes']); "
        "print(json.dumps(res, ensure_ascii=False))"
    )
    payload = {
        "root": str(root.resolve()),
        "registry": str(registry_path.resolve()) if registry_path else None,
        "runtime": str(runtime_manifest_path.resolve()) if runtime_manifest_path else None,
        "version": catalog_version,
        "probes": execute_probes,
    }
    proc = subprocess.run(
        [sys.executable, "-c", code, json.dumps(payload)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"serving tree subprocess failed (rc={proc.returncode}): {proc.stderr.strip()}"
        )
    return json.loads(proc.stdout)
