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

from elden_rag.evaluation import atlas_release as atlas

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


def expectations(
    version: str = "player-v3", *, guide_pins: tuple[Path, ...] = (),
) -> dict[str, Any]:
    raw = json.loads(MANIFEST.read_bytes())
    if version not in raw:
        raise ValueError(f"unknown catalog release version: {version}")
    spec = dict(raw[version])
    if guide_pins:
        from elden_rag.evaluation.guide_release import guide_expectations

        guides = guide_expectations(guide_pins)
        if "baseline" not in spec or spec.keys() & guides.keys():
            raise ValueError("guides require a full release with separate dataset IDs")
        spec.update(guides)
    return spec


def catalog_total(version: str) -> int:
    return int(expectations(version)["the-hollow-throne"]["total"])


def violations(
    report: dict[str, Any],
    max_skipped: int,
    *,
    catalog_version: str = "player-v3",
    guide_pins: tuple[Path, ...] = (),
) -> list[str]:
    expected = expectations(catalog_version, guide_pins=guide_pins)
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
        if "publication" in expected[name]:
            entity = expected[name]["entity_id"]
            probe = row["search_probes"].get(expected[name]["query"], {})
            hits = probe.get("top3")
            if (row.get("dataset_id") != name or entity not in cat["ids"]
                    or not isinstance(hits, list) or entity not in hits[:3]):
                errors.append(f"{name}/probe")
            images = row.get("image_http_spot_check", {})
            coverage = row.get("image_coverage_by_type", {})
            if (images.get("checked") or images.get("ok") or images.get("failed")
                    or any(item.get("with_image") for item in coverage.values())):
                errors.append(f"{name}/image")
        elif row["image_http_spot_check"]["failed"]:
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
    guide_pins: tuple[Path, ...] = (),
    atlas_review: Path | None = None,
    raise_on_error: bool = True,
) -> dict[str, Any]:
    """Check the registry against independent release pins, never its own claimed inventory."""
    spec = expectations(catalog_version, guide_pins=guide_pins)
    if atlas_review is None:
        return _check_registry(path, spec, None, raise_on_error=raise_on_error)
    if guide_pins or catalog_version != "player-v5":
        raise ValueError("atlas review requires player-v5 without text-only pins")
    try:
        review = atlas.load_review(atlas_review)
        review.extend(spec)
        return _check_registry(path, spec, review, raise_on_error=raise_on_error)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        if raise_on_error:
            raise
        return {"ok": False, "errors": [f"atlas review or registry invalid ({type(exc).__name__})"],
                "collections": {}, "bindings": {}, "image_mapping": {}}


def _check_registry(
    path: Path, spec: dict[str, Any], review: atlas.AtlasReview | None, *, raise_on_error: bool,
) -> dict[str, Any]:
    registry = atlas.read_object(atlas.regular(path.absolute()) if review else path)
    errors: list[str] = []
    image_mapping: dict[str, dict[str, Any]] = {}
    bindings: dict[str, dict[str, Any]] = {}

    collections = {}
    mods = registry.get("datasets")
    if not isinstance(mods, list) or not all(isinstance(row, dict) for row in mods):
        errors.append("dataset_set: malformed datasets")
        mods = []
    expected_mods = set(spec) - {"eldenring", "baseline"}
    if any("publication" in release for release in spec.values()) and registry.get("schema_version") != 2:
        errors.append("guides require a v2 registry")
    actual_mod_ids = [row.get("id") if isinstance(row.get("id"), str) else None for row in mods]
    if len(mods) != len(expected_mods) or set(actual_mod_ids) != expected_mods:
        errors.append("dataset_set: missing or duplicate dataset")

    base = registry.get("base") if isinstance(registry.get("base"), dict) else {}
    if review:
        try:
            serving_order(review.tree, spec)
            atlas.check_game_identity("eldenring", base)
        except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
            errors.append(f"atlas input mismatch ({type(exc).__name__})")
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
        if name not in expected_mods:
            continue
        pub = row.get("publication") if isinstance(row.get("publication"), dict) else {}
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
        if review:
            try:
                atlas.check_paths(path.absolute().parent, row, spec[name], review)
                if "collection" not in spec[name]:
                    atlas.check_game_identity(name, pub, row.get("version"))
            except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
                errors.append(f"{name}: atlas path or identity mismatch ({type(exc).__name__})")
                continue
        if "publication" in spec[name]:
            publication = spec[name]["publication"]
            if (row.get("label") != spec[name]["label"]
                    or row.get("version") != publication["identity"]["release"]):
                errors.append(f"{name}: guide label or version mismatch")
            if pub != publication:
                errors.append(f"{name}: guide publication mismatch")
            if not review and any(row.get(key) is not None for key in (
                "images_root", "image_mapping_manifest", "mod_items_manifest", "mod_items_sha256",
            )):
                errors.append(f"{name}: guide images forbidden")
            if ("overlay_base" in row or row.get("overlay") or row.get("overlay_isolated")
                    or row.get("isolate_overlay_failure") or row.get("baseline") is not None):
                errors.append(f"{name}: guide overlay forbidden")
            if row.get("require_hybrid", True) is not True:
                errors.append(f"{name}: guide requires hybrid search")
            continue
        exp_alias_sha = spec[name].get("aliases_sha256")
        raw_alias = row.get("image_mapping_manifest")
        alias_path = Path(raw_alias) if isinstance(raw_alias, str) and raw_alias else None
        if review and alias_path is not None:
            alias_path = path.parent / alias_path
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

    if review and not errors:
        try:
            actual = atlas.check_game_images(review.game_images, spec)
            if actual != {name: approval.rendered_sha256 for name, approval in review.game_approvals.items()}:
                errors.append("game images differ from approved release")
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError) as exc:
            errors.append(f"game image binding failed ({type(exc).__name__})")
        for pin in review.guides:
            name = pin.publication.identity.dataset
            try:
                collections[name] = atlas.check_collection(pin)
            except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, sqlite3.Error) as exc:
                errors.append(f"{name}: item, source or image verification failed ({type(exc).__name__})")

    result = {
        "ok": not errors,
        "errors": errors,
        "bindings": bindings,
        "image_mapping": image_mapping,
    }
    if review:
        result["collections"] = collections
    if raise_on_error and errors:
        raise ValueError("; ".join(errors))
    return result


def _package(root: Path, name: str, release: dict[str, Any]) -> Path:
    pin = release.get("collection")
    return pin.directory / "package" if pin else root / name


def serving_order(root: Path, spec: dict[str, Any]) -> tuple[str, ...]:
    """Reject unpinned layers before copying, and mount the baseline before overlays."""
    root = root.resolve()
    for path in root.iterdir():
        if path.name not in spec and any((path / layer).is_dir() for layer in ("rag", "detail")):
            raise ValueError(f"{path.name}: unexpected serving dataset")
    assembled = any("collection" in release for release in spec.values())
    for name, release in spec.items():
        package = _package(root, name, release)
        if assembled:
            atlas.regular(package, directory=True)
            for layer in ("rag", "detail"):
                atlas.regular(package / layer / "current-manifest.json")
                if "collection" not in release:
                    baseline = None
                    if name == "the-hollow-throne":
                        baseline = root / "baseline" / layer / spec["baseline"][layer][0] / "knowledge.sqlite3"
                    atlas.check_game_layer(package / layer, release[layer], baseline)
        if "publication" not in release:
            continue
        if package.resolve() != package or (package / "images").exists() or (package / "images").is_symlink():
            raise ValueError(f"{name}: guide requires an independent text-only directory")
        for layer in ("rag", "detail"):
            directory = package / layer
            build, sha = release[layer]
            pointer = directory / "current-manifest.json"
            if not pointer.is_file():
                raise ValueError(f"{name}/{layer}: missing guide manifest")
            if directory.resolve() != directory or any(
                p.is_symlink() or p.resolve() != p for p in directory.rglob("*")
            ):
                raise ValueError(f"{name}/{layer}: guide layer must be self-contained")
            manifest = atlas.read_object(pointer)
            if "images_root" in manifest or "image_mapping_manifest" in manifest:
                raise ValueError(f"{name}/{layer}: guide images forbidden")
            if ("overlay_base" in manifest
                    or any((directory / build / f"{kind}-overlay.json").exists()
                           for kind in ("fuzzy", "structured"))):
                raise ValueError(f"{name}/{layer}: guide overlay forbidden")
            if (manifest.get("database_path") != f"{build}/knowledge.sqlite3"
                    or manifest.get("active_build_id") != build
                    or manifest.get("database_sha256") != sha):
                raise ValueError(f"{name}/{layer}: guide source mismatch")
            if layer == "detail" and manifest.get("rag_baseline") != {
                "build_id": release["rag"][0], "database_sha256": release["rag"][1],
            }:
                raise ValueError(f"{name}/detail: guide rag binding mismatch")
    return tuple(sorted(spec, key=lambda name: name != "baseline"))


def _guide_vector_binding(path: Path, repo: Any, release: dict[str, Any]) -> tuple[str | None, str | None]:
    from elden_rag.storage.vector_store import NumpyVectorStore, VectorStoreError

    identity = release["publication"]["identity"]
    try:
        with NumpyVectorStore.open(path) as store:
            actual = store.manifest.get("database_sha256")
            if actual != release["rag"][1]:
                return actual, "database_sha256_mismatch"
            if (store.build_id != repo.build_id
                    or store.manifest.get("selection", {}).get("dataset_id") != identity["dataset"]
                    or store.manifest.get("plan_id") != identity["release"]):
                return actual, "guide_vector_binding_mismatch"
            links = {row["chunk_id"]: set(row["entity_ids"]) for row in repo.iter_chunks()}
            if set(store.chunk_ids) != links.keys() or len(links) != 2 * release["total"]:
                return actual, "guide_vector_coverage_mismatch"
            for chunk, payload in zip(store.chunk_ids, store.payloads, strict=True):
                if (payload["chunk_id"] != chunk
                        or {r["entity_id"] for r in payload["entity_records"]} != links[chunk]):
                    return actual, "guide_vector_links_mismatch"
            return actual, None
    except (VectorStoreError, OSError, ValueError, KeyError, AttributeError, TypeError, EOFError):
        return None, "guide_vector_invalid"


def _vector_status(repo: Any, release: dict[str, Any], runtime: Path | None) -> dict[str, Any]:
    path = repo.database_path.parent / "hybrid/vector-manifest.json"
    expected = release["rag"][1]
    if not path.is_file():
        actual, reason = None, "file_missing"
    elif "publication" in release:
        actual, reason = _guide_vector_binding(path, repo, release)
    else:
        actual = json.loads(path.read_bytes()).get("database_sha256")
        reason = None if actual == expected else "database_sha256_mismatch"
    if reason is None and runtime is not None and not runtime.is_file():
        reason = "runtime_manifest_missing"
    return {"expected": expected, "actual": actual, "loaded": reason is None, "fallback_reason": reason}


def inspect_serving_tree(
    root: Path,
    *,
    registry_path: Path | None = None,
    runtime_manifest_path: Path | None = None,
    catalog_version: str = "player-v3",
    guide_pins: tuple[Path, ...] = (),
    atlas_review: Path | None = None,
    execute_probes: bool = True,
) -> dict[str, Any]:
    """Verify source DB hashes and projection loading for all pinned datasets.

    Reports expected / actual / loaded / fallback_reason for serving_reads, catalog,
    structured_search, fuzzy, vector, image_mapping, and overlay bindings.
    """
    from elden_rag.application.catalog import CatalogQuery, CatalogService
    from elden_rag.retrieval.fuzzy import FuzzyAliasIndex, FuzzySearchConfig
    from elden_rag.retrieval.structured import StructuredRetriever
    from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
    from elden_rag.storage.serving_reads import _RULES

    spec = expectations(catalog_version, guide_pins=guide_pins)
    fuzzy_cfg = FuzzySearchConfig.from_toml(REPO_ROOT / "config/rag/fuzzy.toml")
    root = root.resolve()
    errors: list[str] = []
    files: list[dict[str, Any]] = []
    datasets_report: dict[str, dict[str, Any]] = {}
    baseline_targets: dict[str, tuple[Path, str]] = {}
    reg_check = None
    try:
        if atlas_review is not None:
            if catalog_version != "player-v5" or guide_pins or not registry_path or not execute_probes:
                raise ValueError("atlas requires player-v5, full probes and an assembled registry")
            review = atlas.load_review(atlas_review)
            if root != review.tree or (runtime_manifest_path and runtime_manifest_path.resolve() != review.runtime_manifest):
                raise ValueError("wrong atlas tree or runtime")
            runtime_manifest_path = review.runtime_manifest
            review.extend(spec)
            reg_check = _check_registry(registry_path, spec, review, raise_on_error=False)
        names = serving_order(root, spec) if not reg_check or reg_check["ok"] else ()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        if atlas_review is not None:
            return {"schema_version": 2, "catalog_version": catalog_version, "ok": False, "files": [],
                    "errors": [f"atlas review or registry invalid ({type(exc).__name__})"], "datasets": {}}
        errors.append(str(exc))
        names = ()

    for layer, cls in (
        ("rag", ReadOnlyRepository),
        ("detail", DetailReadOnlyRepository),
    ):
        for name in names:
            directory = _package(root, name, spec[name]) / layer
            expected_id, expected_sha = spec[name][layer]
            guide = "publication" in spec[name]
            probe_id = spec[name]["entity_id"] if guide else "er:weapon:9060000"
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
                        or (guide and "overlay_base" in meta)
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
                    if guide and execute_probes and not structured.entity_metadata(probe_id):
                        errors.append(f"{name}/rag: structured probe missing")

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

                    runtime = None if name == "baseline" else runtime_manifest_path
                    ds_entry["vector"] = _vector_status(repo, spec[name], runtime)
                    reason = ds_entry["vector"]["fallback_reason"]
                    if reason and name != "baseline":
                        detail_text = "missing" if reason == "file_missing" else f"mismatch ({reason})"
                        errors.append(f"{name}/rag: vector manifest {detail_text}")

                    if execute_probes and name != "baseline":
                        chunks = repo.chunks_for_entities((probe_id,), limit=2).get(probe_id, ())
                        ds_entry["rag_probe"] = {
                            "entity_id": probe_id,
                            "chunks": len(chunks),
                            "serving_reads_active": repo._serving_reads is not None,
                        }
                        if guide and ({c.get("language") for c in chunks} != {"zh-CN", "en"}
                                      or any(probe_id not in c.get("entity_ids", ()) for c in chunks)):
                            errors.append(f"{name}/rag: guide probe missing bilingual chunks")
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
                            if (guide and execute_probes
                                    and probe_id not in catalog.eligible_entity_ids(CatalogQuery())):
                                errors.append(f"{name}/detail: guide catalog probe missing")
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
                            ent = repo.get_entity(probe_id)
                            ds_entry["detail_probe"] = {
                                "entity_id": probe_id,
                                "found": ent is not None,
                                "prepared_equipment_filtering": bool(
                                    repo.prepared_equipment_filtering
                                ),
                            }
                            if guide and (not ent or ent.get("entity_id") != probe_id
                                          or ent.get("name_zh") != spec[name]["query"]):
                                errors.append(f"{name}/detail: guide probe missing")
                files.append(row)

    image_mapping: dict[str, Any] | None = None
    if registry_path is not None:
        reg_check = reg_check or check_registry(
            registry_path, catalog_version=catalog_version, guide_pins=guide_pins, raise_on_error=False
        )
        image_mapping = reg_check["image_mapping"]
        if not reg_check["ok"]:
            errors.extend(f"registry/{err}" for err in reg_check["errors"])

    report = {
        "schema_version": 2,
        "catalog_version": catalog_version,
        "rules": _RULES,
        "ok": not errors,
        "errors": errors,
        "files": files,
        "datasets": datasets_report,
        "image_mapping": image_mapping,
    }
    if atlas_review is not None and reg_check:
        report["scope"] = "current-atlas"
        report["collections"] = reg_check["collections"]
    return report


def inspect_serving_tree_subprocess(
    root: Path,
    *,
    registry_path: Path | None = None,
    runtime_manifest_path: Path | None = None,
    catalog_version: str = "player-v3",
    guide_pins: tuple[Path, ...] = (),
    atlas_review: Path | None = None,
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
        "guide_pins=tuple(Path(pin) for pin in p['guide_pins']), "
        "atlas_review=Path(p['atlas_review']) if p['atlas_review'] else None, "
        "execute_probes=p['probes']); "
        "print(json.dumps(res, ensure_ascii=False))"
    )
    payload = {
        "root": str(root.resolve()),
        "registry": str(registry_path.absolute() if atlas_review else registry_path.resolve()) if registry_path else None,
        "runtime": str(runtime_manifest_path.resolve()) if runtime_manifest_path else None,
        "version": catalog_version,
        "guide_pins": [str(pin.resolve()) for pin in guide_pins],
        "atlas_review": str(atlas_review.absolute()) if atlas_review else None,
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
        if atlas_review:
            raise RuntimeError(f"atlas audit subprocess failed (rc={proc.returncode})")
        raise RuntimeError(
            f"serving tree subprocess failed (rc={proc.returncode}): {proc.stderr.strip()}"
        )
    return json.loads(proc.stdout)
