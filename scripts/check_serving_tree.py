"""Build or verify an isolated serving tree. Never write into the source tree."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import tempfile

from elden_rag.evaluation.atlas_release import load_review
from elden_rag.evaluation.catalog_release import (
    available_versions,
    expectations,
    inspect_serving_tree_subprocess,
    serving_order,
)
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.overlay import sha256_file
from elden_rag.storage.serving_reads import prepare, prepare_overlay


def copy_serving_inputs(
    root: Path, dest: Path, *, catalog_version: str, guide_pins: tuple[Path, ...] = (),
) -> None:
    """Copy both layers and their shared baseline attestation into a fresh tree."""
    root, dest = root.resolve(), dest.resolve()
    if dest.is_relative_to(root) or root.is_relative_to(dest):
        raise ValueError("source and destination must be separate serving trees")
    names = serving_order(root, expectations(catalog_version, guide_pins=guide_pins))
    baseline = root / "baseline" / "baseline-manifest.json"
    for layer in ("rag", "detail"):
        mod = root / "the-hollow-throne" / layer
        manifest = json.loads((mod / "current-manifest.json").read_bytes())
        binding = manifest["overlay_base"]
        base = root / "baseline" / layer
        expected = json.loads((base / "current-manifest.json").read_bytes())
        database = (base / expected["database_path"]).resolve()
        if not database.is_relative_to(base.resolve()):
            raise ValueError(f"{layer}: baseline database escapes layer")
        for key, target in (("database_path", database), ("baseline_manifest_path", baseline)):
            if key == "baseline_manifest_path" and key not in binding and "baseline_manifest_sha256" not in binding:
                continue
            raw = binding.get(key)
            if (not isinstance(raw, str) or not raw or Path(raw).is_absolute()
                    or PureWindowsPath(raw).drive or (mod / raw).resolve() != target
                    or not target.is_file()):
                raise ValueError(f"{layer}: non-portable or missing overlay {key}")
        if "baseline_manifest_sha256" in binding and sha256_file(baseline) != binding["baseline_manifest_sha256"]:
            raise ValueError(f"{layer}: baseline manifest digest mismatch")
    dest.mkdir(parents=True, exist_ok=False)
    for name in names:
        for layer in ("rag", "detail"):
            shutil.copytree(
                root / name / layer,
                dest / name / layer,
                ignore=shutil.ignore_patterns("serving-reads.sqlite3", "reports"),
            )
    if baseline.is_file():
        shutil.copy2(baseline, dest / "baseline" / baseline.name)


def build_serving_reads(
    root: Path, *, catalog_version: str = "player-v3", guide_pins: tuple[Path, ...] = (),
) -> None:
    """Rebuild both serving projections per dataset inside an isolated tree."""
    spec = expectations(catalog_version, guide_pins=guide_pins)
    names = serving_order(root.resolve(), spec)
    for layer, cls in (
        ("rag", ReadOnlyRepository),
        ("detail", DetailReadOnlyRepository),
    ):
        base_target: Path | None = None
        for name in names:
            directory = root / name / layer
            expected_id, expected_sha = spec[name][layer]
            overlay = name == "the-hollow-throne"
            detail = layer == "detail"
            with cls.open_current(directory) as repo:
                if (
                    repo.build_id != expected_id
                    or sha256_file(repo.database_path) != expected_sha
                ):
                    raise ValueError(f"{name}/{layer}: source mismatch")
                target = repo.database_path.with_name("serving-reads.sqlite3")
                if target.exists():
                    raise FileExistsError(target)
                if overlay:
                    if base_target is None:
                        raise RuntimeError(f"{layer}: baseline serving-reads missing")
                    prepare_overlay(repo, base_serving_path=base_target, detail=detail)
                else:
                    out = prepare(repo, detail=detail)
                    if name == "baseline":
                        base_target = out


def verify_visual_packages(
    version: str, registry: Path, base_images: Path, mode: str,
) -> dict[str, dict[str, int]]:
    """Reuse the runtime checks against the selected release, without starting a server."""
    from elden_rag.storage.entry_images import EntryImageStore
    from elden_rag.storage.visual_encoder import verify_encoder
    from elden_rag.storage.visual_store import VisualFileVerifier, VisualStore

    releases = expectations(version)
    entries = {item["id"]: item for item in json.loads(registry.read_bytes())["datasets"]}
    root = Path(os.environ["ELDEN_RAG_VISUAL_ROOT"])
    encoder = Path(os.environ["ELDEN_RAG_VISUAL_ENCODER_ROOT"])
    layout = os.environ.get("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256")
    files = VisualFileVerifier()
    stores = {}
    counts = {}
    for name in ["eldenring", *sorted(set(releases) - {"baseline", "eldenring"})]:
        spec = releases[name]
        entry = {"images_root": base_images} if name == "eldenring" else entries[name]
        images = EntryImageStore(
            entry["images_root"], dataset_id=name, rag_build_id=spec["rag"][0],
            mapping_manifest_path=entry.get("image_mapping_manifest"), source_stores=stores,
        )
        stores[name] = images
        store = VisualStore.open(root, images, spec["detail"][0])
        verify_encoder(encoder, store.manifest, files, layout)
        if mode in {"similar", "upload"}:
            manifest, _ = store.open_icons(Path(os.environ["ELDEN_RAG_ICON_ROOT"]))
            if mode == "upload":
                store.open_gallery(Path(os.environ["ELDEN_RAG_ICON_GALLERY_ROOT"]), manifest)
        counts[name] = {"assets": len(store.keys), "bindings": len(store.entries)}
    return counts


def _relocation_copy(source: Path, target: Path) -> None:
    """Check a physically separate tree without moving or modifying the active inputs."""
    if target.resolve().is_relative_to(source):
        raise ValueError("relocation copy must be outside the source")

    def check_entries(directory: str, names: list[str]) -> set[str]:
        for name in names:
            child = Path(directory) / name
            if child.is_symlink() or child.resolve() != child or not (child.is_file() or child.is_dir()):
                raise ValueError("relocation requires a tree of regular files and directories")
        return set()

    shutil.copytree(source, target, symlinks=True, ignore=check_entries)
    # The original is still available. Reject references that could silently read it.
    for pointer in target.glob("*/*/current-manifest.json"):
        layer = pointer.parent
        manifest = json.loads(pointer.read_bytes())
        if not isinstance(manifest, dict):
            raise ValueError("missing serving manifest")
        blocks = [(manifest, layer, ("database_path", "build_manifest_path"))]
        if "overlay_base" in manifest:
            blocks.append((manifest["overlay_base"], target / "baseline",
                           ("database_path", "baseline_manifest_path")))
        for block, boundary, keys in blocks:
            if not isinstance(block, dict) or "database_path" not in block:
                raise ValueError("missing database binding in relocation copy")
            for key in keys:
                if key not in block:
                    continue
                value = block[key]
                if (not isinstance(value, str) or not value or PureWindowsPath(value).anchor
                        or not (layer / value).resolve().is_relative_to(boundary)
                        or not (layer / value).is_file()):
                    raise ValueError("non-portable serving binding")


def verify_relocation(
    root: Path, *, catalog_version: str, guide_pins: tuple[Path, ...], runtime_manifest: Path | None,
) -> list[str]:
    with tempfile.TemporaryDirectory(prefix=".reloc-check-", dir=root.parent) as directory:
        target = Path(directory) / "relocated-tree"
        _relocation_copy(root, target)

        def rebase(path: Path) -> Path:
            absolute = path.resolve()
            return target / absolute.relative_to(root) if absolute.is_relative_to(root) else absolute

        report = inspect_serving_tree_subprocess(
            target, registry_path=None,
            runtime_manifest_path=rebase(runtime_manifest) if runtime_manifest else None,
            catalog_version=catalog_version, guide_pins=tuple(map(rebase, guide_pins)), execute_probes=True,
        )
        if not report["ok"]:
            return [f"relocation/{e}" for e in report["errors"]] or ["relocation/verification"]
        return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--build-to", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--guide-pin", type=Path, action="append", help="Pin an additional text-only guide (repeatable)")
    parser.add_argument("--atlas-review", type=Path,
                        help="Verify all ten libraries with a private atlas-review-v1 file "
                             "(schema from elden_rag.evaluation.atlas_release.AtlasReview.model_json_schema())")
    parser.add_argument("--runtime-manifest", type=Path)
    parser.add_argument(
        "--catalog-version", choices=available_versions(), default="player-v3"
    )
    parser.add_argument("--verify-relocation", action="store_true",
                        help="Probe a temporary sibling copy without moving the source tree")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--check-visual", choices=("text", "similar", "upload"))
    parser.add_argument("--visual-base-images", type=Path)
    args = parser.parse_args()
    guide_pins = tuple(pin.resolve() for pin in args.guide_pin or ())
    if args.atlas_review:
        if (args.catalog_version != "player-v5" or not args.registry or guide_pins or args.build_to
                or args.verify_relocation or args.check_visual):
            parser.error("--atlas-review requires --catalog-version player-v5 --registry, without text-only pins, "
                         "projection rebuilding, relocation or separate visual checks")
        if args.report.exists() or args.report.is_symlink():
            parser.error("choose a new report file for the atlas audit")
        try:
            review = load_review(args.atlas_review)
        except (ValueError, OSError, RuntimeError):
            parser.error("missing or invalid atlas review or asset roots")
        target = args.report.resolve()
        if target == args.registry.resolve() or any(target.is_relative_to(root) for root in review.asset_roots()):
            parser.error("write the report outside the registry and approved assets")
    if args.check_visual and not (args.registry and args.visual_base_images):
        parser.error("--check-visual requires --registry and --visual-base-images")
    root = args.root.resolve()
    report_path = args.report.resolve()
    if report_path.is_relative_to(root) or (args.build_to and report_path.is_relative_to(args.build_to.resolve())):
        parser.error("write the report outside the serving trees")
    if args.build_to:
        dest = args.build_to.resolve()
        copy_serving_inputs(root, dest, catalog_version=args.catalog_version, guide_pins=guide_pins)
        build_serving_reads(dest, catalog_version=args.catalog_version, guide_pins=guide_pins)
        root = dest

    report = inspect_serving_tree_subprocess(
        root,
        registry_path=args.registry,
        runtime_manifest_path=args.runtime_manifest,
        catalog_version=args.catalog_version,
        guide_pins=guide_pins,
        atlas_review=args.atlas_review,
        execute_probes=True,
    )

    if args.check_visual and report["ok"]:
        try:
            report["visual"] = verify_visual_packages(
                args.catalog_version, args.registry, args.visual_base_images, args.check_visual,
            )
            if layout := os.environ.get("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256"):
                report["visual_encoder_layout_sha256"] = layout
        except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError, EOFError) as exc:
            report["ok"] = False
            report["errors"].append(f"visual/{args.check_visual}/{type(exc).__name__}")

    if args.verify_relocation and report["ok"]:
        try:
            errors = verify_relocation(
                root, catalog_version=args.catalog_version, guide_pins=guide_pins,
                runtime_manifest=args.runtime_manifest,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            errors = [f"relocation/{type(exc).__name__}"]
        report["relocation_verified"] = not errors
        report["ok"] = not errors
        report["errors"].extend(errors)

    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("x" if args.atlas_review else "w", encoding="utf8") as stream:
        stream.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    for row in report["files"]:
        print(json.dumps(row, ensure_ascii=False), flush=True)
    if not report["ok"]:
        print(json.dumps({"errors": report["errors"]}, ensure_ascii=False), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
