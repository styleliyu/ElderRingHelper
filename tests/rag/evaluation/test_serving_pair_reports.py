"""Serving A/B reports reconstructed from inert rows. No process or connection is started."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    import benchmark_serving_pair as serving

pytestmark = pytest.mark.synthetic_contract


def _round() -> tuple[dict, list]:
    samples = dict(rss_mib=10.0, peak_mib=12.0, commit_mib=4.0, page_faults=77, processes=1)
    meta = dict(iteration=0, startup_ms={"before": 10.0, "after": 11.0},
                plan=dict(samples=2, detail_samples=1, equip_samples=0, idle=0.0),
                memory={f"{k}_{phase}": samples.copy() for k in ("before", "after") for phase in ("ready", "end")})
    rows = []
    for i, phase in enumerate(("first", "warm", "warm", "idle")):
        for name in ("the-hollow-throne", "eldenring", "convergence"):
            ops = ["search", "catalog"]
            if i in (0, 3):
                ops.append("equip_filter")
            if i != 2:
                ops.append("detail")
            for op in ops:
                rows.append([i, phase, name, op, 0.0 if i == 0 else 1.5, 2.5, True])
    return meta, rows


@pytest.mark.parametrize("defect", [
    "clean", "unavailable", "truncated", "duplicate", "missing_idle", "phase", "dataset", "index",
    "operation", "type", "false", "nan", "negative", "startup", "round", "extra_meta", "lost_plan",
    "invalid_plan", "idle", "extra_column", "missing_column", "rss", "processes", "faults", "missing_memory",
])
def test_summary_requires_complete_equal_timed_pairs(tmp_path, defect):
    meta, rows = _round()
    metas = [meta]
    if defect == "truncated":
        rows.pop()
    elif defect == "duplicate":
        rows[1] = rows[0]
    elif defect == "missing_idle":
        rows = rows[:-12]
    elif defect == "phase":
        rows[0][1] = "warm"
    elif defect == "dataset":
        rows[-1][2] = "sample"
    elif defect == "index":
        rows[0][0] = False
    elif defect == "operation":
        rows[-1][3] = "unused"
    elif defect == "type":
        rows[1][6] = "false"
    elif defect == "false":
        rows[1][6] = False
    elif defect == "nan":
        rows[1][4] = float("nan")
    elif defect == "negative":
        rows[4][5] = -0.1
    elif defect == "startup":
        meta["startup_ms"]["after"] = True
    elif defect == "round":
        meta["iteration"] = 1
    elif defect == "extra_meta":
        metas.append(meta)
    elif defect == "lost_plan":
        del meta["plan"]
    elif defect == "invalid_plan":
        meta["plan"]["detail_samples"] = 3
    elif defect == "idle":
        meta["plan"]["idle"] = float("inf")
    elif defect == "extra_column":
        rows[1].append("ignored")
    elif defect == "missing_column":
        rows[1].pop()
    elif defect == "rss":
        meta["memory"]["after_end"]["rss_mib"] = 22.0
    elif defect == "processes":
        meta["memory"]["before_ready"]["processes"] = 0
    elif defect == "faults":
        meta["memory"]["after_end"]["page_faults"] = False
    elif defect == "missing_memory":
        del meta["memory"]["after_end"]
    elif defect == "unavailable":
        meta["memory"]["after_end"] = None
    (tmp_path / "0.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
    if defect not in ("clean", "unavailable"):
        with pytest.raises(ValueError):
            serving.summarize(tmp_path, 1, metas)
        return
    result = serving.summarize(tmp_path, 1, metas)
    assert result["expected_pairs"] == result["equal_pairs"] == 39
    assert result["memory_samples"] == {"expected": 4, "available": 3 if defect == "unavailable" else 4}
    assert result["latency_ms"]["eldenring/search/first"]["p95_delta_pct"] is None
    assert result["latency_ms"]["convergence/search/warm"]["count"] == 2
    assert result["latency_ms"]["the-hollow-throne/detail/warm"]["count"] == 1
    assert "eldenring/equip_filter/warm" not in result["latency_ms"]


@pytest.mark.parametrize("key", ["evidence_by_entity", "rejected", "candidate_entity_ids", "contract", "evidence_row_ids"])
def test_business_retains_hydration_decisions(key):
    def business(claim, hits):
        return serving.business({"query_plan": {"diagnostics": {"evidence_hydration": {
            key: claim, "diagnostics": {"cache_hits": hits, "rows_read": 1 - hits},
        }}}})
    assert business(["one"], 1) == business(["one"], 0)
    assert business(["one"], 1) != business(["two"], 1)


def test_business_equivalence_is_type_sensitive():
    assert serving.equivalent({"claims": [{"permit": True}]}, {"claims": [{"permit": True}]})
    assert not serving.equivalent({"claims": [{"permit": True}]}, {"claims": [{"permit": 1}]})


@pytest.mark.parametrize("outcome", ["ok", "interrupted", "http", "invalid", "degraded"])
def test_response_and_connection_are_both_closed(monkeypatch, outcome):
    closed = []

    class Body:
        status = 503 if outcome == "http" else 200

        def read(self):
            if outcome == "interrupted":
                raise InterruptedError("incomplete read")
            if outcome == "invalid":
                return b"[]"
            if outcome == "degraded":
                return b'{"degraded_reason":"unavailable"}'
            return b'{"status":"ok"}'

        def close(self):
            closed.append("response")

    class Connection:
        def request(self, *args):
            pass

        def getresponse(self):
            return Body()

        def close(self):
            closed.append("connection")

    monkeypatch.setattr(serving.http.client, "HTTPConnection", lambda *a, **kw: Connection())
    if outcome == "ok":
        assert serving.call(0, "/v1/search", {})[0]["status"] == "ok"
    else:
        with pytest.raises({"interrupted": InterruptedError, "http": RuntimeError}.get(outcome, ValueError)):
            serving.call(0, "/v1/search", {})
    assert closed == ["response", "connection"]


@pytest.mark.parametrize("args", [
    ["--detail-samples", "-1"], ["--equip-samples", "3"], ["--idle", "nan"], ["--idle", "inf"],
])
def test_bad_schedule_is_rejected_before_output_or_startup(tmp_path, monkeypatch, args):
    target = tmp_path / "output"
    monkeypatch.setattr(serving.sys, "argv", ["bench", "a", "b", str(target), "--samples", "2", *args])
    monkeypatch.setattr(serving, "run", lambda *a: pytest.fail("invalid plan passed to runner"))
    with pytest.raises(SystemExit) as failure:
        serving.main()
    assert failure.value.code == 2
    assert not target.exists()


@pytest.mark.parametrize("fault", ["none", "open", "read", "interrupted", "missing_tree"])
def test_partial_process_sampling_never_looks_complete(monkeypatch, fault):
    """Use inert Win32 functions, including a synthetic handle above the 32-bit range."""
    from types import SimpleNamespace

    handles = []
    first = 2**33 + 140 if serving.ctypes.sizeof(serving.ctypes.c_void_p) == 8 else 140

    def open_process(_access, _inherit, pid):
        if fault == "open" and pid == 2:
            return None
        return first + pid

    def read_memory(handle, counters, _size):
        if handle.value == first + 2:
            if fault == "interrupted":
                raise KeyboardInterrupt
            if fault == "read":
                return False
        counters._obj.WorkingSetSize = 2**20
        counters._obj.PeakWorkingSetSize = 2**21
        counters._obj.PagefileUsage = 2**22
        counters._obj.PageFaultCount = 4
        return True

    kernel = SimpleNamespace(OpenProcess=open_process, CloseHandle=lambda h: handles.append(h.value))
    api = SimpleNamespace(GetProcessMemoryInfo=read_memory)
    monkeypatch.setattr(serving.sys, "platform", "win32")
    monkeypatch.setattr(serving.ctypes, "WinDLL", lambda _: kernel, raising=False)
    monkeypatch.setattr(serving.ctypes, "windll", SimpleNamespace(psapi=api), raising=False)
    monkeypatch.setattr(serving, "_child_pids_win32", lambda _: [] if fault == "missing_tree" else [1, 2])
    if fault == "interrupted":
        with pytest.raises(KeyboardInterrupt):
            serving._process_memory_mib(1)
    else:
        data = serving._process_memory_mib(1)
        if fault == "none":
            assert data == dict(rss_mib=2, peak_mib=4, commit_mib=8, page_faults=8, processes=2)
        else:
            assert data is None
    assert handles == ([] if fault == "missing_tree" else [first+1] if fault == "open" else [first+1, first+2])
