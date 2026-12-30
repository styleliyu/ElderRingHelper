"""Offline, single-worker ASGI rehearsal in a fresh network-disabled cgroup v2 container.

Run from the image workdir with python -m scripts.verify_visual_capacity.
No server address, Docker API, package installation or production switch is used.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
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
from scripts.visual_capacity_probes import (
    execute, expected_models, loaded_models, mounted, requests_for, selected, verify_first,
)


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
    """Mark every bad sample before aggregation. Publish only a complete batch."""
    pending = known.copy()
    if not rows:
        raise ValueError("empty capacity stage")
    for row in rows:
        if not row["ok"]:
            continue
        signature = row["signature"]
        if signature is None and row.get("code") == 503:
            continue  # A validated capability denial has no results to compare.
        if not isinstance(signature, str) or not signature:
            row.update(ok=False, error="missing_signature")
        elif pending.setdefault(row["key"], signature) != signature:
            row.update(ok=False, error="unstable_result")
    for row in rows:
        if not row["ok"]:
            raise ValueError(f"unexpected response for {row['key']}")
    known.update(pending)


def _expected_calls(spec: dict, mode: str, *, gate: bool, rounds: int) -> Counter:
    """Derive the independent denominator from the release, not the collected rows."""
    active = selected(mode)
    expected = Counter()
    for name, release in spec.items():
        for key in ("search", "catalog", "detail"):
            expected[(f"{name}/{key}", 200)] = rounds
        if "publication" not in release:
            for key in (("text", "similar", "upload") if gate else active):
                expected[(f"{name}/{key}", 200 if key in active else 503)] = rounds
    return expected


def _stage(client: Any, spec: dict, mode: str, sample: str, *, gate: bool, rounds: int, workers: int,
           samples: dict[str, dict]) -> list[dict]:
    probes = requests_for(mode, sample, gate=gate)
    per_dataset = {
        name: requests_for(mode, sample, guide=release) if "publication" in release else probes
        for name, release in spec.items()
    }
    jobs = [(name, key, group[key]) for key in probes for name, group in per_dataset.items() if key in group]

    def run(ticket: tuple) -> dict:
        (name, key, probe), queued = ticket
        wait = round((perf_counter() - queued) * 1000, 3)
        return dict(execute(client, name, spec[name], key, probe, capture=samples.get(name)), dispatch_ms=wait)

    if workers == 1:
        return [run((job, perf_counter())) for _ in range(rounds) for job in jobs]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return [row for _ in range(rounds) for row in pool.map(run, ((job, perf_counter()) for job in jobs))]


def _append(path: Path, catalog_version: str, data: dict) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(dict(catalog_version=catalog_version, **data), sort_keys=True) + "\n")


def _checkpoint(log: Path, phase: str, start: float, before: dict, catalog_version: str = RELEASE,
                worker_status: str | None = None, *, rows: list[dict] | None = None,
                workers: int = 1, planned: int | None = None) -> None:
    elapsed = round((perf_counter() - start) * 1000, 3)
    now = counters(CGROUP)
    event = dict(phase=phase, elapsed_ms=elapsed, cgroup=now)
    if worker_status is not None:
        event["worker_status"] = worker_status
    if rows is not None:
        groups = defaultdict(list)
        for row in rows:
            groups[row["key"]].append(row)
        event.update(measures(rows), results={key: measures(group) for key, group in groups.items()})
        event.update(planned_requests=planned, workers=workers)
        if all("dispatch_ms" in row for row in rows):
            wait = measures([dict(ok=True, ms=row["dispatch_ms"], bytes=0) for row in rows])
            event["dispatch_wait"] = {k: wait[k] for k in ("requests", "p50_ms", "p95_ms")}
        event["failures"] = Counter(row.get("error", "unexpected_status") for row in rows if not row["ok"])
    try:
        event["delta"] = delta(before, now)
    finally:
        _append(log, catalog_version, event)


class _ControlCalls:
    """Count reads outside the probe batches without retaining bodies."""

    def __init__(self, client: Any) -> None:
        self.client, self.requests = client, 0

    def get(self, *args: Any, **options: Any) -> Any:
        self.requests += 1
        return self.client.get(*args, **options)

    def post(self, *args: Any, **options: Any) -> Any:
        self.requests += 1
        return self.client.post(*args, **options)


def exercise(client: Any, spec: dict, mode: str, sample: str, args: argparse.Namespace,
             log: Path, known: dict[str, str]) -> dict:
    catalog_version = getattr(args, "catalog_version", RELEASE)
    guides = frozenset(name for name, release in spec.items() if "publication" in release)
    controls = _ControlCalls(client)
    tick = perf_counter()
    rows = mounted(controls, set(spec), mode, guides=guides)
    extras = {"discovery": dict(requests=controls.requests, elapsed_ms=round((perf_counter()-tick)*1000, 3)),
              "verification": dict(requests=0, elapsed_ms=0)}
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
        planned = _expected_calls(spec, mode, gate=phase == "first", rounds=count)
        results = _stage(client, spec, mode, sample, gate=phase == "first", rounds=count,
                         workers=workers, samples=samples)
        pending = known.copy()
        try:
            validate_calls(results, pending)
            actual = Counter((row["key"], row["code"]) for row in results)
            if actual != planned:
                raise ValueError("capacity stage differs from planned dataset calls")
        finally:
            _checkpoint(log, phase, start, before, catalog_version, rows=results,
                        workers=workers, planned=planned.total())
        if phase == "first" and (guides or mode != "off"):
            verification = _ControlCalls(client)
            tick = perf_counter()
            verify_first(verification, rows, spec, mode, samples)
            extras["verification"] = dict(requests=verification.requests,
                                          elapsed_ms=round((perf_counter()-tick)*1000, 3))
        known.update(pending)
    return extras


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
        auxiliary = exercise(client, spec, mode, sample, args, log, known)
        if pins and loaded_models(app, args.bundle, spec, pins) != receipt["loaded_models"]:
            raise ValueError("model activation changed during rehearsal")
    _checkpoint(log, "lifetime", start, before, catalog_version)
    _append(log, catalog_version, {"phase": "complete", "signatures": known, "auxiliary": auxiliary, **receipt})


def _verify_phases(events: list[dict], mode: str, rounds: int, *, models: bool) -> None:
    expected = ["before", "startup"]
    if models:
        expected.append("models")
    expected.extend(("first", "warm", "concurrent", "idle", "wake", "lifetime", "complete"))
    if [event.get("phase") for event in events] != expected or events[0].get("mode") != mode:
        raise ValueError("unexpected worker mode or phase sequence")
    counts = {}
    detailed = "cgroup" in events[0]
    grouped = detailed or any("results" in event for event in events)
    timed = detailed or any("elapsed_ms" in event for event in events)
    stages = {"first", "warm", "concurrent", "idle", "wake"}
    outer = detailed or "elapsed_ms" in events[1] or "elapsed_ms" in events[-2]
    elapsed_sum = 0.0
    active = None
    for event in events:
        phase = event["phase"]
        if (timed and phase in stages) or (outer and phase in ("startup", "lifetime")):
            elapsed = event.get("elapsed_ms")
            if type(elapsed) not in (int, float) or not 0 <= elapsed <= sys.float_info.max:
                raise ValueError("invalid worker phase time")
            if phase == "lifetime":
                if elapsed + .004 < elapsed_sum:  # up to seven rounded millisecond readings
                    raise ValueError("impossible worker lifetime")
            else:
                elapsed_sum += elapsed
        if phase in ("first", "warm", "concurrent", "wake"):
            n = event.get("requests")
            if (type(n) is not int or n <= 0 or type(event.get("errors")) is not int
                    or event["errors"] != 0 or event.get("failures")):
                raise ValueError("failed or empty worker phase")
            counts[phase] = n
            if detailed or "planned_requests" in event or "dispatch_wait" in event:
                wait = event.get("dispatch_wait")
                if (type(event.get("planned_requests")) is not int or event["planned_requests"] != n
                        or type(event.get("workers")) is not int or event["workers"] < 1
                        or (phase != "concurrent" and event["workers"] != 1)
                        or not isinstance(wait, dict) or wait.get("requests") != n):
                    raise ValueError("incorrect worker stage denominator")
                _check_statistics({**wait, "errors": 0, "bytes": 0})
            if grouped:
                groups = event.get("results")
                if not isinstance(groups, dict) or not groups:
                    raise ValueError("missing worker results")
                per_key = rounds if phase in ("warm", "concurrent") else 1
                for stats in (event, *groups.values()):
                    _check_statistics(stats)
                denied = {key for key, row in groups.items() if row.get("denied")}
                if (any(row["requests"] != per_key for row in groups.values())
                        or (denied and phase != "first")
                        or any(event.get(k, 0) != sum(g.get(k, 0) for g in groups.values())
                               for k in ("requests", "bytes", "denied"))):
                    raise ValueError("inconsistent worker result totals")
                current = groups.keys() - denied
                if active is not None and active != current:
                    raise ValueError("inconsistent worker result keys")
                active = current
    # The first pass also probes disabled capabilities. Other phases use only active probes.
    if (counts["first"] < counts["wake"]
            or counts["warm"] != counts["concurrent"] or counts["warm"] != rounds * counts["wake"]):
        raise ValueError("inconsistent worker request counts")


def _check_statistics(row: dict) -> None:
    if (not isinstance(row, dict) or any(type(row.get(k)) is not int or row[k] < 0
                                         for k in ("requests", "errors", "bytes"))
            or row["errors"] or type(row.get("denied", 0)) is not int
            or not 0 <= row.get("denied", 0) <= row["requests"]):
        raise ValueError("invalid worker statistics")
    p50, p95 = row.get("p50_ms"), row.get("p95_ms")
    if row["requests"] == row.get("denied", 0):
        if p50 is not None or p95 is not None:
            raise ValueError("unexpected worker denial latency")
    elif (any(type(v) not in (int, float) or not 0 <= v <= sys.float_info.max for v in (p50, p95))
          or p50 > p95):
        raise ValueError("invalid worker latency")


def _verify_plan(events: list[dict], args: argparse.Namespace, mode: str, known: dict[str, str]) -> None:
    """Check the worker's full report against the parent's approved mounts and workload."""
    stages = {e["phase"]: e for e in events}
    spec = args.probe_spec
    active = set()
    elapsed = 0.0
    for phase in ("startup", "first", "warm", "concurrent", "idle", "wake"):
        event = stages[phase]
        if "cgroup" not in event or "delta" not in event:
            raise ValueError("missing worker resource sample")
        elapsed += event["elapsed_ms"]
        if phase in ("startup", "idle"):
            continue
        rounds = args.rounds if phase in ("warm", "concurrent") else 1
        planned = _expected_calls(spec, mode, gate=phase == "first", rounds=rounds)
        observed = Counter({(key, 503 if row.get("denied") else 200): row["requests"]
                            for key, row in event["results"].items()})
        if observed != planned or event["workers"] != (args.concurrency if phase == "concurrent" else 1):
            raise ValueError("worker calls differ from parent plan")
        active.update(key for key, code in planned if code == 200)
        for stats in (event, event["dispatch_wait"], *event["results"].values()):
            if (stats["p95_ms"] or 0) > event["elapsed_ms"] + .001:
                raise ValueError("worker latency exceeds phase duration")
    if stages["idle"]["elapsed_ms"] + .001 < args.idle * 1000:
        raise ValueError("worker idle interval too short")
    complete = stages["complete"]
    signatures = complete.get("signatures")
    if not isinstance(signatures, dict) or signatures.keys() != active | known.keys():
        raise ValueError("worker signatures differ from active keys")
    # Guide verification reuses first-pass responses. Visual verification issues
    # one extra call per enabled capability on each non-guide dataset.
    extras = complete.get("auxiliary")
    main = sum("publication" not in release for release in spec.values())
    expected = {"discovery": 1, "verification": main * len(selected(mode))}
    if not isinstance(extras, dict) or extras.keys() != expected.keys():
        raise ValueError("missing worker auxiliary calls")
    for key, n in expected.items():
        row = extras[key]
        if (not isinstance(row, dict) or type(row.get("requests")) is not int or row["requests"] != n
                or type(row.get("elapsed_ms")) not in (float, int) or not 0 <= row["elapsed_ms"] <= sys.float_info.max):
            raise ValueError("incorrect worker auxiliary calls")
        elapsed += row["elapsed_ms"]
    lifetime = stages["lifetime"]
    if lifetime["elapsed_ms"] + .005 < elapsed:
        raise ValueError("worker lifetime excludes auxiliary calls")
    try:
        measured = delta(stages["before"]["cgroup"], lifetime["cgroup"])
    except (KeyError, TypeError) as exc:
        raise ValueError("missing worker resource totals") from exc
    if lifetime.get("delta") != measured:
        raise ValueError("inconsistent worker resource totals")


def _start(args: argparse.Namespace, out: Path, name: str, mode: str,
           known: dict[str, str]) -> dict[str, list[str]] | None:
    catalog_version = getattr(args, "catalog_version", RELEASE)
    ctx = multiprocessing.get_context("spawn")
    before = counters(CGROUP)
    worker = ctx.Process(target=_run, args=(args, out, name, mode, known))
    start = perf_counter()
    status = "start_failed"
    try:
        worker.start()
        status = "interrupted"
        while worker.is_alive():
            remaining = args.timeout - (perf_counter() - start)
            if remaining <= 0:
                status = "timeout"
                raise TimeoutError(f"{name} exceeded its timeout")
            worker.join(min(1, remaining))
            if worker.is_alive():
                _checkpoint(out / "samples.jsonl", name, start, before, catalog_version)
        code = worker.exitcode
        status = "exited" if code == 0 else "failed"
    finally:
        if status != "start_failed" and worker.is_alive():
            worker.kill()
            worker.join()
        worker.close()
        _checkpoint(out / "workers.jsonl", name, start, before, catalog_version, status)
    if code != 0:
        raise RuntimeError(f"{name} worker failed ({code})")
    report = out / (name + ".jsonl")
    events = [json.loads(line) for line in report.read_text(encoding="utf-8").splitlines()]
    if not events or any(not isinstance(event, dict) for event in events) or events[-1].get("phase") != "complete":
        raise ValueError("incomplete worker report")
    if any(event.get("catalog_version") != catalog_version for event in events):
        raise ValueError("worker report catalog version mismatch")
    pins = _pins(args)
    if pins:
        mounts = [event for event in events if event.get("phase") == "models"]
        if (len(mounts) != 1 or mounts[0].get("model_sha256") != pins or events[-1].get("model_sha256") != pins
                or not mounts[0].get("loaded_models") or mounts[0]["loaded_models"] != events[-1].get("loaded_models")):
            raise ValueError("worker model approvals or mounts mismatch")
    if hasattr(args, "probe_spec") and "cgroup" not in events[0]:
        raise ValueError("missing initial worker resource sample")
    _verify_phases(events, mode, args.rounds, models=bool(pins))
    if hasattr(args, "probe_spec"):
        _verify_plan(events, args, mode, known)
    signatures = events[-1].get("signatures")
    if (not isinstance(signatures, dict) or not signatures
            or any(not isinstance(value, str) or not value for value in signatures.values())
            or any(signatures.get(key) != value for key, value in known.items())):
        raise ValueError("missing or inconsistent worker signatures")
    known.update(signatures)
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
    # Only names and guide classification are needed by the parent for reconciliation.
    args.probe_spec = {name: {"publication": True} if "publication" in release else {}
                       for name, release in spec.items() if name != "baseline"}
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
