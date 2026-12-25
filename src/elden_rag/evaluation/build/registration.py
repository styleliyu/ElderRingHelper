"""Verify a local package or write a new v2 registry. Never edit the input registry."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from elden_rag.domain.dataset import Publication, ReleaseSpec
from elden_rag.evaluation.baseline.inputs import digest, read, write
from elden_rag.evaluation.build.derived import PROJECT_ROOT
from elden_rag.ingest.reforged import DATASET_ID, load_transfer

_PATHS = ("project_root", "data_root", "rag_root", "detail_root", "config_path", "feedback_root",
          "hybrid_config_path", "vector_manifest_path", "runtime_manifest_path", "images_root",
          "image_mapping_manifest")


@dataclass(frozen=True)
class CheckedPackage:
    directory: Path
    report: dict
    publication: Publication
    report_sha256: str


def _check_database(root: Path, report: dict, publication: Publication, kind: str) -> None:
    folder = root / kind
    pointer = read(folder / "current-manifest.json")
    build = report[kind + "_build_id"]
    name = f"{build}/knowledge.sqlite3"
    expected = publication.rag_sha256 if kind == "rag" else publication.detail_sha256
    if (pointer["active_build_id"] != build or pointer["database_path"] != name
            or pointer["database_sha256"] != expected or report["files"].get(f"{kind}/{name}") != expected):
        raise ValueError("release database binding mismatch")
    if kind == "detail" and pointer["rag_baseline"] != {
        "build_id": report["rag_build_id"], "database_sha256": publication.rag_sha256,
    }:
        raise ValueError("detail baseline mismatch")
    with closing(sqlite3.connect((folder / name).as_uri() + "?mode=ro", uri=True)) as db:
        row, = db.execute("SELECT build_id,manifest_sha256,manifest_json FROM build_manifest")
        data = json.loads(row[2])
        if (row[0] != build or row[1] != pointer["manifest_sha256"] or sha256(row[2].encode()).hexdigest() != row[1]
                or data["dataset_id"] != publication.identity.dataset or data["release_version"] != publication.identity.release
                or data["bindings"]["transfer_sha256"] != report["transfer_sha256"]):
            raise ValueError("build manifest mismatch")


def check_package(directory: Path, source: Path, *, base: Publication, approval: str | None = None) -> CheckedPackage:
    """An explicit approval pins the exact reviewed report for staging, never a synthetic evaluation."""
    transfer = load_transfer(source, base=base)
    return verify_package(directory, approval=approval, base=base, purpose=transfer.manifest.purpose,
                          release=transfer.manifest.release, transfer_sha256=transfer.digest)


def verify_package(directory: Path, *, approval: str | None, base: Publication | None, purpose: str,
                   release: ReleaseSpec, transfer_sha256: str) -> CheckedPackage:
    directory = directory.resolve()
    raw = (directory / "report.json").read_bytes()
    fingerprint = sha256(raw).hexdigest()
    if approval is not None and approval != fingerprint:
        raise ValueError("package approval mismatch")
    report = json.loads(raw)
    if approval is not None and purpose != "release":
        raise ValueError("evaluation packages cannot be registered")
    baseline = Publication.model_validate(report["baseline"]) if report["baseline"] is not None else None
    if (report["transfer_sha256"] != transfer_sha256 or purpose != report["purpose"] or baseline != base):
        raise ValueError("package review and baseline mismatch")
    files = {}
    for path in directory.rglob("*"):
        if path.is_symlink() or not path.resolve().is_relative_to(directory):
            raise ValueError("package path escapes its root")
        if path.is_file() and path != directory / "report.json":
            files[path.relative_to(directory).as_posix()] = digest(path)
    if files != report["files"]:
        raise ValueError("package integrity failure")
    publication = Publication.model_validate(read(directory / "publication.json"))
    if publication.model_dump(exclude={"rag_sha256", "detail_sha256"}) != release.model_dump():
        raise ValueError("wrong package release")
    for kind in ("rag", "detail"):
        _check_database(directory, report, publication, kind)
    with closing(sqlite3.connect((directory / "standard.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        rows = set(db.execute("SELECT dataset,version,rag_hash,detail_hash FROM releases"))
        if rows != {(p.identity.dataset, p.identity.release, p.rag_sha256, p.detail_sha256)
                    for p in (publication, base) if p is not None}:
            raise ValueError("standard release binding mismatch")
    return CheckedPackage(directory, report, publication, fingerprint)


def load_registry(path: Path) -> dict:
    registry = read(path)
    if registry.get("schema_version") != 2 or not isinstance(registry.get("datasets"), list):
        raise ValueError("an explicitly versioned v2 registry is required")
    ids = [item["id"] for item in registry["datasets"]]
    if len(set(ids)) != len(ids) or "eldenring" in ids:
        raise ValueError("duplicate dataset")
    for item in registry["datasets"]:
        for key in _PATHS:
            if item.get(key):
                item[key] = str((path.parent / item[key]).resolve())
    return registry


def _entry(package: CheckedPackage, runtime: Path, feedback: Path, label: str) -> dict:
    dataset = package.publication.identity.dataset
    root, report = package.directory, package.report
    if not report["hybrid"]:
        raise ValueError("staging requires a complete hybrid package")
    manifest = root / "rag" / report["rag_build_id"] / "hybrid/vector-manifest.json"
    vector = read(manifest)
    if (vector["selection"]["dataset_id"] != dataset or vector["build_id"] != report["rag_build_id"]
            or vector["database_sha256"] != package.publication.rag_sha256):
        raise ValueError("vector binding mismatch")
    feedback = feedback.resolve()
    if feedback.is_relative_to(root) or root.is_relative_to(feedback):
        raise ValueError("feedback must remain separate")
    return dict(id=dataset, label=label, version=package.publication.identity.release,
                publication=package.publication.model_dump(), project_root=str(PROJECT_ROOT), data_root=str(root),
                rag_root=str(root / "rag"), detail_root=str(root / "detail"), feedback_root=str(feedback),
                config_path=str(PROJECT_ROOT / "config/rag/local-full.toml"),
                hybrid_config_path=str(PROJECT_ROOT / "config/rag/hybrid-serving.toml"),
                rag_build_id=report["rag_build_id"], detail_build_id=report["detail_build_id"],
                vector_manifest_path=str(manifest), runtime_manifest_path=str(runtime.resolve(strict=True)))


def stage(current: Path, destination: Path, *, directory: Path, source: Path, approval: str,
          runtime: Path, feedback: Path) -> None:
    registry = load_registry(current)
    if not approval:
        raise ValueError("missing package approval")
    base = Publication.model_validate(registry["base"])
    package = check_package(directory, source, base=base, approval=approval)
    stage_checked(registry, destination, package=package, label="法环重铸", runtime=runtime, feedback=feedback)


def stage_checked(registry: dict, destination: Path, *, package: CheckedPackage, label: str,
                  runtime: Path, feedback: Path) -> None:
    if any(item["id"] == package.publication.identity.dataset for item in registry["datasets"]):
        raise ValueError("withdraw existing registration into a new file first")
    if destination.resolve().is_relative_to(package.directory):
        raise ValueError("keep the registry outside the immutable package")
    entry = _entry(package, runtime, feedback, label)
    for other in registry["datasets"]:
        for key in ("feedback_root", "rag_root", "detail_root", "data_root"):
            if other.get(key):
                path = Path(other[key]).resolve()
                if feedback.resolve().is_relative_to(path) or path.is_relative_to(feedback.resolve()):
                    raise ValueError("feedback overlaps another dataset")
    write(destination, {**registry, "datasets": [*registry["datasets"], entry]})


def withdraw(current: Path, destination: Path) -> None:
    withdraw_dataset(current, destination, DATASET_ID)


def withdraw_dataset(current: Path, destination: Path, dataset: str) -> None:
    registry = load_registry(current)
    remaining = [item for item in registry["datasets"] if item["id"] != dataset]
    if len(remaining) == len(registry["datasets"]):
        raise ValueError("dataset not present")
    registry["datasets"] = remaining
    write(destination, registry)
