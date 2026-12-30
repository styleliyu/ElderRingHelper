"""Small phase reports, without a worker, network or model files."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import verify_visual_capacity as capacity
    from scripts.visual_capacity_metrics import measures
    from scripts.visual_capacity_probes import execute, requests_for


def test_capability_denials_do_not_reduce_success_latency():
    good = {"ok": True, "code": 200, "ms": 120.0, "bytes": 50}
    denied = {"ok": True, "code": 503, "ms": 1.0, "bytes": 17}
    data = measures([good, denied, denied])
    assert data["p50_ms"] == data["p95_ms"] == 120
    assert data["requests"] == 3 and data["errors"] == 0 and data["denied"] == 2
    assert data["bytes"] == 84 and measures([denied])["p95_ms"] is None


@pytest.mark.parametrize("bad", [True, -1, float("nan"), float("inf"), 10**400])
def test_invalid_measurements_cannot_be_reported_as_success(bad):
    with pytest.raises(ValueError):
        measures([{"ok": True, "code": 200, "ms": bad, "bytes": 1}])


@pytest.mark.parametrize("kind,changes", [
    ("search", {"status": "unknown"}),
    ("search", {"total": True}),
    ("search", {"total": 0}),
    ("search", {"groups": [{"results": [{"entity_id": None}]}]}),
    ("search", {"groups": [{"results": [{"entity_id": "  "}]}]}),
    ("search", {"ordered_result_ids": "a"}),
    ("search", {"ordered_result_ids": [None]}),
    ("catalog", {"total": True}),
    ("catalog", {"items": []}),
    ("catalog", {"items": [{"id": False}]}),
])
def test_invalid_payload_is_excluded_even_when_http_succeeds(kind, changes):
    spec = {"rag": ["s", "pin"], "detail": ["d", "pin"], "total": 1}
    probe = requests_for("off", "")[kind]
    doc = (dict(build_id="s", status="ambiguous", total=1, ordered_result_ids=["a"],
                groups=[{"results": [{"entity_id": "a"}]}]) if kind == "search"
           else dict(build_id="d", total=1, items=[{"id": "a"}]))
    response = SimpleNamespace(status_code=200, content=b"data", json=lambda: doc)
    client = SimpleNamespace(request=lambda *a, **kw: response)
    assert execute(client, "eldenring", spec, kind, probe)["ok"]
    doc.update(changes)
    row = execute(client, "eldenring", spec, kind, probe)
    assert not row["ok"] and row["code"] == 200 and row["signature"] is None
    assert measures([row]) == dict(requests=1, errors=1, p50_ms=None, p95_ms=None, bytes=4)


@pytest.mark.parametrize("fault", ["missing", "duplicate", "wrong_gate"])
def test_consistent_but_incomplete_stages_cannot_confirm_a_mount(tmp_path, monkeypatch, fault):
    spec = {"eldenring": {}, "other-guide": {"publication": {}, "query": "test", "entity_id": "q"}}
    counts = dict(max=0, oom=0, oom_kill=0, pgmajfault=0, usage_usec=0, nr_throttled=0)
    monkeypatch.setattr(capacity, "counters", lambda _: dict(counts))
    monkeypatch.setattr(capacity, "mounted", lambda *a, **kw: [])
    monkeypatch.setattr(capacity, "verify_first", lambda *a, **kw: None)

    def batch(*args, gate, rounds, **kw):
        keys = ["eldenring/" + k for k in ["search", "catalog", "detail"]]
        if gate:
            keys += ["eldenring/" + k for k in ["text", "similar", "upload"]]
        if fault != "missing":
            keys += ["other-guide/" + k for k in ["search", "catalog", "detail"]]
        if fault == "duplicate":
            keys[-1] = keys[-2]
        rows = []
        for key in keys:
            deny = key.rsplit("/", 1)[1] in {"text", "similar", "upload"} and fault != "wrong_gate"
            rows.append(dict(key=key, code=503 if deny else 200, bytes=10, ms=1.0, ok=True,
                             signature=None if deny else "1" * 64))
        return [deepcopy(row) for _ in range(rounds) for row in rows]

    monkeypatch.setattr(capacity, "_stage", batch)
    log = tmp_path / "run.jsonl"
    known = {}
    with pytest.raises(ValueError):
        capacity.exercise(None, spec, "off", "", SimpleNamespace(rounds=2, concurrency=4, idle=0), log, known)
    assert not known and json.loads(log.read_text(encoding="utf-8").splitlines()[0])["phase"] == "first"


@pytest.mark.parametrize("fault", ["wrong_group", "elapsed", "errors", "nan"])
def test_report_reconciliation_checks_actual_groups_elapsed_and_failures(fault):
    events = [dict(phase="before", mode="off"), dict(phase="startup", elapsed_ms=1)]
    for phase, n in [("first", 1), ("warm", 2), ("concurrent", 2), ("idle", 0), ("wake", 1)]:
        row = dict(phase=phase, elapsed_ms=3)
        if n:
            stats = dict(requests=n, errors=0, bytes=n, p50_ms=1, p95_ms=2)
            row.update(**stats, results={"root/catalog": dict(stats)}, failures={})
        events.append(row)
    events.extend([dict(phase="lifetime", elapsed_ms=20), dict(phase="complete")])
    capacity._verify_phases(events, "off", 2, models=False)
    if fault == "wrong_group":
        events[4]["results"] = {"root/search": events[4]["results"]["root/catalog"]}
    elif fault == "elapsed":
        events[4]["elapsed_ms"] = -10
    elif fault == "errors":
        events[4]["errors"] = False
    else:
        events[4]["p95_ms"] = float("nan")
    with pytest.raises(ValueError):
        capacity._verify_phases(events, "off", 2, models=False)


def test_capacity_counts_auxiliary_calls_and_dispatch_wait_separately(tmp_path, monkeypatch):
    counts = dict(max=0, oom=0, oom_kill=0, pgmajfault=0, usage_usec=0, nr_throttled=0)
    monkeypatch.setattr(capacity, "counters", lambda _: dict(counts))
    monkeypatch.setattr(capacity, "mounted", lambda client, *a, **kw: client.get("/v1/datasets"))
    monkeypatch.setattr(capacity, "verify_first", lambda client, *a: client.post("/v1/catalog"))

    def execute(client, name, release, key, probe, **opts):
        return dict(key=name+"/"+key, code=probe.status, ms=0.5, ok=True, bytes=4,
                    signature=None if probe.status == 503 else "1" * 64)

    monkeypatch.setattr(capacity, "execute", execute)
    log = tmp_path / "report.jsonl"
    spec = {"eldenring": {}, "other-guide": {"publication": {}, "query": "test", "entity_id": "q"}}
    dummy = SimpleNamespace(get=lambda _: [], post=lambda _: None)
    extra = capacity.exercise(dummy, spec, "off", "", SimpleNamespace(rounds=2, concurrency=2, idle=0), log, {})
    assert extra["discovery"]["requests"] == 1 and extra["verification"]["requests"] == 1
    stages = [json.loads(s) for s in log.read_text(encoding="utf-8").splitlines()]
    first, warm, concurrent, idle, wake = stages
    assert [s["requests"] for s in (first, warm, concurrent, wake)] == [9, 12, 12, 6]
    assert first["denied"] == 3 and first["results"]["eldenring/text"]["p95_ms"] is None
    for event in (first, warm, concurrent, wake):
        assert event["requests"] == event["planned_requests"] == event["dispatch_wait"]["requests"]
        assert event["dispatch_wait"]["p50_ms"] >= 0
        assert event["dispatch_wait"]["p95_ms"] >= event["dispatch_wait"]["p50_ms"]
    assert concurrent["workers"] == 2 and wake["workers"] == 1
    assert "requests" not in idle
    assert concurrent["results"].keys() == warm["results"].keys()
    events = [dict(phase="before", mode="off"), dict(phase="startup", elapsed_ms=1), *stages,
              dict(phase="lifetime", elapsed_ms=10000), dict(phase="complete")]
    capacity._verify_phases(events, "off", 2, models=False)
    for key, bad in (("planned_requests", 2), ("elapsed_ms", None), ("dispatch_wait", {})):
        broken = deepcopy(events)
        broken[6][key] = bad
        with pytest.raises(ValueError):
            capacity._verify_phases(broken, "off", 2, models=False)
    events[-2]["elapsed_ms"] = .001
    with pytest.raises(ValueError):
        capacity._verify_phases(events, "off", 2, models=False)



def _worker_report():
    counts = dict(max=0, oom=0, oom_kill=0, pgmajfault=0, usage_usec=0, nr_throttled=0)
    events = [dict(phase="before", mode="off", cgroup=counts), dict(phase="startup", elapsed_ms=10)]
    reads = ["eldenring/" + k for k in ("catalog", "detail", "search")]
    gates = ["eldenring/" + k for k in ("text", "similar", "upload")]
    for phase, repeat in (("first", 1), ("warm", 2), ("concurrent", 2), ("idle", 0), ("wake", 1)):
        row = dict(phase=phase, elapsed_ms=1000 if not repeat else 10)
        if repeat:
            results = {key: dict(requests=repeat, errors=0, bytes=repeat, p50_ms=1, p95_ms=1) for key in reads}
            if phase == "first":
                results.update({k: dict(requests=1, denied=1, errors=0, bytes=1, p50_ms=None, p95_ms=None)
                                for k in gates})
            n = repeat * len(results)
            row.update(results=results, requests=n, errors=0, denied=3 if phase == "first" else 0,
                       bytes=n, p50_ms=1, p95_ms=1, failures={}, planned_requests=n,
                       dispatch_wait=dict(requests=n, p50_ms=.1, p95_ms=.2),
                       workers=4 if phase == "concurrent" else 1)
        events.append(row)
    extras = {"discovery": dict(requests=1, elapsed_ms=1), "verification": dict(requests=0, elapsed_ms=0)}
    events.extend([dict(phase="lifetime", elapsed_ms=1052),
                   dict(phase="complete", signatures={k: "a"*64 for k in reads}, auxiliary=extras)])
    for event in events[1:-1]:
        event.update(cgroup=counts, delta=counts)
    return [dict(event, catalog_version="player-v5") for event in events]


@pytest.mark.parametrize("change", [
    "none", "wrong_library", "wrong_gate", "different_workers", "short_idle", "no_discovery",
    "extra_call", "extra_time", "missing_signature", "missing_cgroup", "latency_exceeds_stage",
])
def test_parent_rechecks_completed_worker_against_its_plan(tmp_path, monkeypatch, change):
    events = _worker_report()
    extras = events[-1]["auxiliary"]
    if change == "wrong_library":
        for event in events:
            if "results" in event:
                event["results"] = {k.replace("eldenring", "other"): v for k, v in event["results"].items()}
        events[-1]["signatures"] = {k.replace("eldenring", "other"): v for k, v in events[-1]["signatures"].items()}
    elif change == "wrong_gate":
        results = events[2]["results"]
        results["other/text"] = results.pop("eldenring/text")
    elif change == "different_workers":
        events[4]["workers"] = 1
    elif change == "short_idle":
        events[5]["elapsed_ms"] = .001
    elif change == "no_discovery":
        extras["discovery"]["requests"] = False
    elif change == "extra_call":
        extras["verification"]["requests"] = 1
    elif change == "extra_time":
        extras["discovery"]["elapsed_ms"] = 20
    elif change == "missing_signature":
        del events[-1]["signatures"]["eldenring/detail"]
    elif change == "missing_cgroup":
        del events[0]["cgroup"]
    elif change == "latency_exceeds_stage":
        events[4]["results"]["eldenring/catalog"]["p95_ms"] = 11
    log = tmp_path / "baseline.jsonl"
    log.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
    worker = SimpleNamespace(start=lambda: None, is_alive=lambda: False, close=lambda: None, exitcode=0)
    monkeypatch.setattr(capacity.multiprocessing, "get_context", lambda _: SimpleNamespace(Process=lambda **kw: worker))
    monkeypatch.setattr(capacity, "counters", lambda _: _worker_report()[0]["cgroup"])
    options = SimpleNamespace(rounds=2, concurrency=4, idle=1, timeout=10, catalog_version="player-v5",
                              probe_spec={"eldenring": {}})
    known = {}
    if change == "none":
        capacity._start(options, tmp_path, "baseline", "off", known)
        assert known == events[-1]["signatures"]
    else:
        with pytest.raises(ValueError):
            capacity._start(options, tmp_path, "baseline", "off", known)
        assert not known




def test_ten_library_parent_reconciles_each_mode_without_payloads():
    games = ("eldenring", "game-b", "game-c")
    guides = tuple(f"guide-{i}" for i in range(7))
    options = SimpleNamespace(rounds=24, concurrency=4, idle=1,
                              probe_spec={k: {} for k in games} | {k: {"publication": True} for k in guides})
    known = {}
    for (_, mode), levels in zip(capacity.PLAN, (0, 3, 2, 1, 0, 3), strict=True):
        events = _worker_report()
        events[0]["mode"] = mode
        visual = ("text", "similar", "upload")
        ordinary = [f"{n}/{kind}" for n in games+guides for kind in ("catalog", "detail", "search")]
        reads = ordinary + [f"{n}/{kind}" for n in games for kind in visual[:levels]]
        denials = [f"{n}/{kind}" for n in games for kind in visual[levels:]]
        calls = 0
        for stage in (events[2], events[3], events[4], events[6]):
            rounds = 24 if stage["phase"] in {"warm", "concurrent"} else 1
            results = {k: dict(requests=rounds, errors=0, bytes=rounds, p50_ms=1, p95_ms=1) for k in reads}
            denied = len(denials) if stage["phase"] == "first" else 0
            if denied:
                results.update({k: dict(requests=1, denied=1, errors=0, bytes=1, p50_ms=None, p95_ms=None)
                                for k in denials})
            n = len(reads) * rounds + denied
            calls += n
            stage.update(results=results, requests=n, bytes=n, denied=denied, planned_requests=n, elapsed_ms=n + 1)
            stage["dispatch_wait"]["requests"] = n
        events[-1]["signatures"] = known | {k: "a"*64 for k in reads}
        events[-1]["auxiliary"]["verification"] = dict(requests=3*levels, elapsed_ms=3*levels)
        events[-2]["elapsed_ms"] = 1100 + calls
        capacity._verify_phases(events, mode, 24, models=False)
        capacity._verify_plan(events, options, mode, known)
        assert calls == 39 + 49 * (30 + 3*levels)
        known.update(events[-1]["signatures"])
    assert len(known) == 39
