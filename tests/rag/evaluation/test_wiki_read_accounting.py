"""Exercise the benchmark without ever opening a socket."""
from copy import deepcopy
import http.client
from types import SimpleNamespace

import pytest

from tests.rag.evaluation.test_wiki_read_benchmark import bench, wire

pytestmark = pytest.mark.synthetic_contract


@pytest.mark.parametrize("fault", ["removed_case", "float_status", "bool_counter", "reversed_clock", "overflow"])
def test_baseline_comparison_rejects_invalid_samples_without_aborting(monkeypatch, fault):
    wire(monkeypatch)
    monkeypatch.setattr(bench.time, "sleep", lambda _: None)
    data = bench.benchmark(2)
    prior = deepcopy(data)
    if fault == "removed_case":
        del prior["steps"]["boss"]
    elif fault == "float_status":
        prior["steps"]["boss"]["first"]["http_status"] = 200.0
    elif fault == "bool_counter":
        prior["totals"]["failed"] = False
    elif fault == "reversed_clock":
        prior["finished_utc"] = "2000-01-01T00:00:00+00:00"
    else:
        prior["steps"]["boss"]["warm"][0]["ms"] = 10**400
    assert bench.comparison(data, prior) == {"status": "invalid_run"}


def test_interrupted_chunked_body_counts_only_received_bytes(monkeypatch):
    def fail(_):
        raise http.client.IncompleteRead(b"partial bytes")

    closed = []
    response = SimpleNamespace(status=200, read=fail, close=lambda: closed.append("response"))
    transport = SimpleNamespace(request=lambda *args: None, getresponse=lambda: response,
                                close=lambda: closed.append("connection"))
    monkeypatch.setattr(bench.http.client, "HTTPConnection", lambda *a, **kw: transport)
    row = bench.sample("registry", {}, {})
    assert row["error"] == "transport" and row["response_body_bytes"] == 13
    assert closed == ["response", "connection"]
    assert "partial bytes" not in str(row)


def test_time_windows_cannot_silently_count_skipped_requests(monkeypatch):
    wire(monkeypatch, corrupt=lambda step, i: (
        bench.Response(503, 0, b"", 13, "http_status") if step == "registry" and i == 1 else None
    ))
    monkeypatch.setattr(bench.time, "sleep", lambda _: None)
    data = bench.benchmark(2)
    first, second, final = data["rounds"]
    assert [r["totals"]["requests"] for r in (first, second, final)] == [14, 1, 0]
    assert [r["totals"]["skipped"] for r in (first, second, final)] == [0, 13, 14]
    assert second["totals"]["failed"] == 1 and not data["passed"]
    assert first["elapsed_ms"] >= 0 and final["elapsed_ms"] >= 0
    assert second["latency"]["n"] == final["latency"]["n"] == 0



@pytest.mark.parametrize("fault", ["count", "numeric_string", "inverted", "warm", "concurrency", "type_drift"])
def test_saved_latency_denominators_and_protocol_match_raw_calls(monkeypatch, fault):
    wire(monkeypatch)
    monkeypatch.setattr(bench.time, "sleep", lambda _: None)
    data = bench.benchmark(2)
    prior = deepcopy(data)
    if fault == "count":
        prior["rounds"][1]["latency"]["n"] = 0
    elif fault == "numeric_string":
        prior["steps"]["boss"]["warm_latency"]["p95_ms"] = "17"
    elif fault == "inverted":
        prior["rounds"][0]["latency"].update(p50_ms=2, p95_ms=1)
    elif fault == "warm":
        prior["steps"]["boss"]["warm_latency"]["n"] = 2.0
    elif fault == "concurrency":
        prior["protocol"]["concurrency"] = True
    else:
        prior["protocol"]["warm_passes"] = 2.0
    assert bench.comparison(data, prior) == {"status": "invalid_run"}
