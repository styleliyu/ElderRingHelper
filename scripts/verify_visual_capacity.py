"""Offline, single-worker ASGI rehearsal in a fresh network-disabled cgroup v2 container.

Run from the image workdir with python -m scripts.verify_visual_capacity.
No server address, Docker API, package installation or production switch is used.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
import json
import multiprocessing
import os
from pathlib import Path
import platform
import socket
import sys
from time import perf_counter, sleep
from typing import Any

from scripts.visual_capacity_inputs import (
    CATALOG_VERSIONS, MODEL_FILES, RELEASE, application, bind, checked_pin, control_digests, digest,
    guide_paths, input_digests, model_digests, registry, sample_rgb, source_digest,
)
from scripts.visual_capacity_metrics import counters, delta, isolated, measures
from scripts.visual_capacity_probes import execute, expected_models, loaded_models, mounted, requests_for, verify_first


CGROUP = Path("/sys/fs/cgroup")
PLAN = (("baseline", "off"), ("candidate", "upload"), ("no-upload", "similar"),
        ("text-only", "text"), ("rollback", "off"), ("restart", "upload"))


def arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--catalog-version", choices=CATALOG_VERSIONS, action="append",
                        help=f"Single catalog release matching the rehearsal bundle (default: {RELEASE})")
    parser.add_argument("--guide-pin", type=Path, action="append",
                        help="Independent approved guide pin in the read-only bundle (repeatable)")
    for name, path in MODEL_FILES.items():
        parser.add_argument(f"--{name.replace('_', '-')}-sha256", type=checked_pin, action="append",
                            help=f"Independent approved lowercase SHA-256 of {path}")
    parser.add_argument("--run", required=True)
    parser.add_argument("--rounds", type=int, default=24)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--idle", type=int, default=15)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--memory-mib", type=int, default=1200)
    args = parser.parse_args(argv)
    if args.catalog_version and len(args.catalog_version) > 1:
        parser.error("select exactly one catalog version")
    args.catalog_version = args.catalog_version[0] if args.catalog_version else RELEASE
    args.guide_pin = tuple(args.guide_pin or ())
    for name in MODEL_FILES:
        key = name + "_sha256"
        values = getattr(args, key)
        if values and len(values) != 1:
            parser.error(f"provide only one approval for {MODEL_FILES[name]}")
        setattr(args, key, values[0] if values else None)
    if not args.run.isascii() or not args.run.replace("-", "").isalnum():
        parser.error("use an ASCII alphanumeric run ID with optional hyphens")
    if min(args.rounds, args.concurrency, args.memory_mib) < 1 or args.idle < 0 or args.timeout <= args.idle:
        parser.error("require positive sizes and a worker timeout longer than the idle interval")
    return args


def _pins(args: argparse.Namespace) -> dict[str, str]:
    return {key: value for key in MODEL_FILES if (value := getattr(args, key + "_sha256", None)) is not None}


def validate_calls(rows: list[dict], known: dict[str, str]) -> None:
    for row in rows:
        if not row["ok"]:
            raise ValueError(f"unexpected response for {row['key']}")
        signature = row["signature"]
        if signature is not None and known.setdefault(row["key"], signature) != signature:
            raise ValueError(f"unstable result for {row['key']}")


def _stage(client: Any, spec: dict, mode: str, sample: str, *, gate: bool, rounds: int, workers: int,
           samples: dict[str, dict]) -> list[dict]:
    probes = requests_for(mode, sample, gate=gate)
    per_dataset = {
        name: requests_for(mode, sample, guide=release) if "publication" in release else probes
        for name, release in spec.items()
    }
    jobs = [(name, key, group[key]) for key in probes for name, group in per_dataset.items() if key in group]

    def run(job: tuple) -> dict:
        name, key, probe = job
        return execute(client, name, spec[name], key, probe, capture=samples.get(name))

    if workers == 1:
        return [run(job) for _ in range(rounds) for job in jobs]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return [row for _ in range(rounds) for row in pool.map(run, jobs)]


def _append(path: Path, catalog_version: str, data: dict) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(dict(catalog_version=catalog_version, **data), sort_keys=True) + "\n")


def _checkpoint(log: Path, phase: str, start: float, before: dict, catalog_version: str = RELEASE,
                *, rows: list[dict] | None = None) -> None:
    elapsed = round((perf_counter() - start) * 1000, 3)
    now = counters(CGROUP)
    event = dict(phase=phase, elapsed_ms=elapsed, cgroup=now)
    if rows:
        groups = defaultdict(list)
        for row in rows:
            groups[row["key"]].append(row)
        event.update(measures(rows), results={key: measures(group) for key, group in groups.items()})
    try:
        event["delta"] = delta(before, now)
    finally:
        _append(log, catalog_version, event)


def exercise(client: Any, spec: dict, mode: str, sample: str, args: argparse.Namespace,
             log: Path, known: dict[str, str]) -> None:
    catalog_version = getattr(args, "catalog_version", RELEASE)
    guides = frozenset(name for name, release in spec.items() if "publication" in release)
    rows = mounted(client, set(spec), mode, guides=guides)
    for phase, count, workers in (
        ("first", 1, 1), ("warm", args.rounds, 1),
        ("concurrent", args.rounds, args.concurrency), ("wake", 1, 1),
    ):
        if phase == "wake":
            before = counters(CGROUP)
            start = perf_counter()
            sleep(args.idle)
            _checkpoint(log, "idle", start, before, catalog_version)
        before = counters(CGROUP)
        start = perf_counter()
        samples = {name: {} for name in guides} if phase == "first" else {}
        results = _stage(client, spec, mode, sample, gate=phase == "first", rounds=count,
                         workers=workers, samples=samples)
        _checkpoint(log, phase, start, before, catalog_version, rows=results)
        validate_calls(results, known)
        if phase == "first" and (guides or mode != "off"):
            verify_first(client, rows, spec, mode, samples)


def _run(args: argparse.Namespace, out: Path, name: str, mode: str, known: dict[str, str]) -> None:
    catalog_version = getattr(args, "catalog_version", RELEASE)
    start = perf_counter()
    before = counters(CGROUP)
    log = out / (name + ".jsonl")
    _append(log, catalog_version, dict(phase="before", mode=mode, cgroup=before))
    from elden_rag.evaluation.catalog_release import expectations
    from fastapi.testclient import TestClient

    spec = expectations(catalog_version, guide_pins=args.guide_pin)
    spec.pop("baseline", None)
    pins = _pins(args)
    bind(args.bundle, mode, spec, pins)
    sample = sample_rgb(args.bundle)
    app = application(args.bundle, out)
    receipt = {}
    with TestClient(app) as client:
        _checkpoint(log, "startup", start, before, catalog_version)
        if pins:
            loaded = loaded_models(app, args.bundle, spec, pins)
            receipt = {"model_sha256": pins, "loaded_models": loaded}
            _append(log, catalog_version, {"phase": "models", **receipt})
            if loaded != expected_models(spec, mode, pins):
                raise ValueError("optional model activation differs from approvals")
        exercise(client, spec, mode, sample, args, log, known)
        if pins and loaded_models(app, args.bundle, spec, pins) != receipt["loaded_models"]:
            raise ValueError("model activation changed during rehearsal")
    _checkpoint(log, "lifetime", start, before, catalog_version)
    _append(log, catalog_version, {"phase": "complete", "signatures": known, **receipt})


def _start(args: argparse.Namespace, out: Path, name: str, mode: str,
           known: dict[str, str]) -> dict[str, list[str]] | None:
    catalog_version = getattr(args, "catalog_version", RELEASE)
    ctx = multiprocessing.get_context("spawn")
    worker = ctx.Process(target=_run, args=(args, out, name, mode, known))
    before = counters(CGROUP)
    start = perf_counter()
    worker.start()
    try:
        while worker.is_alive():
            remaining = args.timeout - (perf_counter() - start)
            if remaining <= 0:
                raise TimeoutError(f"{name} exceeded its timeout")
            worker.join(min(1, remaining))
            if worker.is_alive():
                _checkpoint(out / "samples.jsonl", name, start, before, catalog_version)
    finally:
        if worker.is_alive():
            worker.kill()
            worker.join()
        code = worker.exitcode
        worker.close()
        _checkpoint(out / "workers.jsonl", name, start, before, catalog_version)
    if code != 0:
        raise RuntimeError(f"{name} worker failed ({code})")
    report = out / (name + ".jsonl")
    events = [json.loads(line) for line in report.read_text(encoding="utf-8").splitlines()]
    if not events or events[-1]["phase"] != "complete":
        raise ValueError("incomplete worker report")
    if any(event.get("catalog_version") != catalog_version for event in events):
        raise ValueError("worker report catalog version mismatch")
    pins = _pins(args)
    if pins:
        mounts = [event for event in events if event["phase"] == "models"]
        if (len(mounts) != 1 or mounts[0].get("model_sha256") != pins or events[-1].get("model_sha256") != pins
                or not mounts[0].get("loaded_models") or mounts[0]["loaded_models"] != events[-1].get("loaded_models")):
            raise ValueError("worker model approvals or mounts mismatch")
    known.update(events[-1]["signatures"])
    return events[-1].get("loaded_models")


def main() -> None:
    args = arguments()
    if sys.platform != "linux":
        raise SystemExit("requires an isolated Linux cgroup v2 container")
    isolated(CGROUP, interfaces={name for _, name in socket.if_nameindex()}, pid=os.getpid(),
             memory_mib=args.memory_mib)
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    args.bundle = args.bundle.resolve(strict=True)
    root = Path.cwd() / "artifacts/rag"
    out = root / "capacity" / args.run
    if out.resolve() != out or out.is_relative_to(args.bundle) or args.bundle.is_relative_to(out):
        raise ValueError("use a separate, fresh report mount")
    out.mkdir(exist_ok=False, parents=True)
    from elden_rag.evaluation.catalog_release import expectations

    args.guide_pin = guide_paths(args.bundle, args.guide_pin)
    controls = control_digests(args.bundle, args.guide_pin)
    spec = expectations(args.catalog_version, guide_pins=args.guide_pin)
    pins = _pins(args)
    approved = model_digests(args.bundle, spec, pins)
    controls.update({args.bundle / MODEL_FILES[key]: pin for key, pin in pins.items()})
    registered = registry(args.bundle, out, catalog_version=args.catalog_version, guide_pins=args.guide_pin)
    inputs = input_digests(args.bundle, spec, args.guide_pin)
    inputs.update(approved)
    code_digest, registry_digest = source_digest(Path.cwd()), digest(registered)
    if controls:
        controls[registered] = registry_digest
    expected = {name: {k: v for k, v in release.items() if k in {"rag", "detail", "total", "aliases_sha256"}}
                for name, release in spec.items()}
    _append(out / "workers.jsonl", args.catalog_version, {
        "phase": "inputs", "sha256": inputs, "registry_sha256": registry_digest,
        "source_sha256": code_digest,
        "packages": {name: version(name) for name in ("fastapi", "onnxruntime", "numpy", "tokenizers")},
        "expected": expected, "runtime": sys.version, "machine": platform.machine(),
        "kernel": platform.release(), "threads": 1, "cpus": 2, "swap_mib": 848,
        "options": {k: v for k, v in vars(args).items() if k not in {"bundle", "guide_pin"} and v is not None},
    })
    known = {}
    mounts = {}
    for name, mode in PLAN:
        if any(path.resolve(strict=True) != path or digest(path) != sha for path, sha in controls.items()):
            raise ValueError("approved inputs or registry changed before worker startup")
        loaded = _start(args, out, name, mode, known)
        if pins:
            if loaded != expected_models(spec, mode, pins):
                raise ValueError("worker report missing required model mounts")
            mounts[name] = loaded
    if (digest(registered) != registry_digest or source_digest(Path.cwd()) != code_digest
            or any(digest(args.bundle / item) != value for item, value in inputs.items())):
        raise ValueError("inputs changed during rehearsal")
    summary = {"model_sha256": pins, "loaded_models": mounts} if pins else {}
    _append(out / "workers.jsonl", args.catalog_version, {"phase": "complete", "status": "checked", **summary})
    print("ASGI rehearsal complete. Review latency, swap and cgroup events before making capacity decisions.")


if __name__ == "__main__":
    main()
