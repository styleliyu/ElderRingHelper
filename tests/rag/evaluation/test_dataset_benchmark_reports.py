"""Small synthetic benchmark reports. No live databases, workers or HTTP listeners."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI, Request, Response
import pytest

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    import benchmark_datasets as pair
    import benchmark_tht_datasets as tht
    import check_standard_performance as verify

from elden_rag.interfaces.public_read import public_read

pytestmark = pytest.mark.synthetic_contract
BASE = ("eldenring", "convergence")
THT = "the-hollow-throne"
SAMPLE = "雾港试验剑0000"
COMMON = ("名刀月隐", "月隐", "名刀月影", "有没有减少坠落伤害的护符", "重量低于7且智力需求超过20的武器", "能发出声音的道具", "Moonveil")


def _row(name: str, query: str) -> dict:
    return dict(name=name, query=query, ms=1.25, response=hashlib.sha256(f"{name}/{query}".encode()).hexdigest())


def _run(extra: str | None) -> dict:
    first = [_row(n, "名刀月隐") for n in BASE]
    warm = [_row(n, q) for q in COMMON for n in BASE]
    if extra != THT:
        warm.extend(_row(n, SAMPLE) for n in BASE)
    if extra:
        terms = (("风暴王剑", "化身护符", "Longsword", "梅琳娜", "贝勒的灾暴") if extra == THT
                 else (SAMPLE, "Mistport Blade 0000", "名刀月隐", "试验台"))
        first.append(_row(extra, terms[0]))
        warm.extend(_row(extra, q) for q in terms)
    first.append(_row("eldenring", "名刀月隐"))
    memory = dict(peak=2**21, rss=2**20, page_faults=10)
    batches = {}
    for key in ("1", "2"):
        rows = [dict(row) for row in warm * (4 if extra == THT else 5)]
        batches[key] = dict(rows=rows, elapsed_s=0.5, qps=len(rows) * 2, memory=memory.copy())
    return dict(startup=50, before=memory.copy(), loaded=memory.copy(), first=first, warm=warm,
                batches=batches, end=memory.copy(), shutdown_ms=5, closed=memory.copy())


def _write(path: Path, obj: object) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj), encoding="utf8")


@pytest.mark.parametrize("extra", [None, "sample", THT])
@pytest.mark.parametrize("defect", [
    "valid", "short", "order", "response", "digest", "first", "warm", "elapsed", "qps", "nan",
    "negative", "faults", "peak", "rss", "missing_worker", "bool", "shutdown", "missing_shutdown",
])
def test_summary_recounts_the_entire_schedule(tmp_path, extra, defect):
    data = _run(extra)
    single = data["batches"]["1"]
    if defect == "short":
        single["rows"].pop()
    elif defect == "order":
        single["rows"].reverse()
    elif defect == "response":
        single["rows"][-1]["response"] = "b" * 64
    elif defect == "digest":
        data["first"][1]["response"] = "unknown"
    elif defect == "first":
        data["first"][-1]["response"] = "a" * 64
    elif defect == "warm":
        data["warm"][1]["query"] = "unexpected"
    elif defect == "elapsed":
        single["elapsed_s"] = 0
    elif defect == "qps":
        single["qps"] += 5
    elif defect == "nan":
        data["warm"][0]["ms"] = float("nan")
    elif defect == "negative":
        single["rows"][1]["ms"] = -1
    elif defect == "faults":
        data["end"]["page_faults"] -= 1
    elif defect == "peak":
        data["loaded"]["peak"] += 1
    elif defect == "rss":
        single["memory"]["rss"] = 2**22
    elif defect == "missing_worker":
        del data["batches"]["2"]
    elif defect == "bool":
        data["before"]["page_faults"] = False
    elif defect == "shutdown":
        data["shutdown_ms"] = -1
    elif defect == "missing_shutdown":
        del data["closed"]
    if extra == THT:
        _write(tmp_path / "run-0/result.json", data)
        summarize = tht.summarize
    else:
        _write(tmp_path / "2-0/result.json", data if extra is None else _run(None))
        _write(tmp_path / "3-0/result.json", data if extra else _run("sample"))
        summarize = pair.summarize
    if defect != "valid":
        with pytest.raises(ValueError):
            summarize(tmp_path, 1)
        return
    result = summarize(tmp_path, 1)
    stats = result if extra == THT else result[3 if extra else 2]
    assert stats["searches_per_round"] == {None: 179, "sample": 224, THT: 175}[extra]
    assert stats["shutdown_ms"] == {"n": 1, "p50": 5, "p95": 5}
    assert stats["closed_mib"] == [1.0]
    assert stats["latency_ms"]["2"]["eldenring"]["n"] == (28 if extra == THT else 40)


@pytest.mark.parametrize("module", [pair, tht])
@pytest.mark.parametrize("defect", ["valid", "public", "unavailable", "capabilities", "prefix", "status", "count"])
def test_worker_uses_direct_local_asgi_and_rejects_invalid_responses(module, defect, tmp_path, monkeypatch):
    """Stop at the first fingerprint. Never construct a real service or start a batch."""
    app = FastAPI()
    names = (*BASE, THT) if module is tht else BASE
    seen, closed = [], []
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    if defect == "public":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://atlas.invalid")

    @app.get("/v1/datasets")
    def datasets():
        choices = [dict(id=n, available=True, api_prefix=f"/datasets/{n}" if i else "",
                        capabilities=dict(hybrid=True, detail=True, catalog=True)) for i, n in enumerate(names)]
        if defect == "unavailable":
            choices[1]["available"] = False
        if defect == "capabilities":
            choices[1]["capabilities"] = {}
        if defect == "prefix":
            choices[1]["api_prefix"] = ""
        return {"default": "eldenring", "datasets": choices}

    @app.post("/v1/search")
    def search(request: Request, response: Response):
        seen.append(public_read(request))
        response.headers["x-elden-dataset"] = "eldenring"
        payload = dict(build_id="fixture", groups=[], total=False if defect == "count" else 0,
                       status="invalid" if defect == "status" else "no_results")
        if not seen[-1]:
            payload["query_plan"] = {"diagnostics": {"retrieval_profile": "hybrid"}}
        return payload

    class ReachedFingerprint(Exception):
        pass

    def verified(_):
        raise ReachedFingerprint

    path = tmp_path / "mock.json"
    _write(path, dict(datasets=[dict(id=n, rag_build_id="fixture") for n in names[1:]]))
    monkeypatch.setattr(module, "registration" if module is pair else "make_three_dataset_registry", lambda *a, **k: path)
    monkeypatch.setattr(module, "current", lambda *a: {"active_build_id": "fixture"})
    monkeypatch.setattr(module, "root", lambda *a: tmp_path)
    monkeypatch.setattr(module, "service", lambda *a: SimpleNamespace(close=lambda: closed.append(True)))
    monkeypatch.setattr(module, "create_app", lambda *a, **k: app)
    monkeypatch.setattr(module, "fingerprint", verified)
    monkeypatch.setattr(module, "memory", lambda: dict(peak=20, rss=10, page_faults=1))
    out = tmp_path / "bench"
    with pytest.raises(ReachedFingerprint if defect == "valid" else ValueError):
        if module is pair:
            module.run(out, None)
        else:
            module.run_worker(out, tmp_path)
    assert closed == [True] and not (out / "result.json").exists()
    assert seen == ([] if defect in ("unavailable", "capabilities", "prefix") else [defect == "public"])


def _comparison(directory: Path) -> None:
    _write(directory / "run.json", dict(inputs=["fixture"], threads_env={}, lock="v", platform="test",
                                        cpu="one", python="3.11", commit="abc"))
    for k in (2, 3):
        for i in range(4):
            folder = directory / f"{k}-{i}"
            entries = [dict(id=n, rag_build_id="rag", detail_build_id="detail", publication=dict(identity=dict(dataset=n)))
                       for n in ("convergence", "sample")[:k-1]]
            _write(folder / "v2.json", dict(schema_version=2, base=dict(identity=dict(dataset="eldenring")), datasets=entries))
            _write(folder / "result.json", _run(None if k == 2 else "sample"))
    _write(directory / "summary.json", pair.summarize(directory, 4))


def test_compare_requires_two_separate_internally_bound_runs(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    _comparison(before)
    _comparison(after)
    comparison = verify.compare(before, after)
    assert [comparison[n]["compared"] for n in ("2", "3")] == [716, 896]
    with pytest.raises(ValueError):
        verify.compare(before, before)
    registry = after / "3-2/v2.json"
    data = json.loads(registry.read_bytes())
    data["datasets"][1]["id"] = "unexpected"
    _write(registry, data)
    with pytest.raises(ValueError):
        verify.compare(before, after)


@pytest.mark.parametrize("module", [pair, tht])
@pytest.mark.parametrize("fail", ["none", "lifespan", "service"])
def test_only_successful_shutdown_can_leave_a_complete_report(tmp_path, monkeypatch, module, fail):
    """Replay in memory, using a serial pool and inert client for all scheduled jobs."""
    names = (*BASE, THT) if module is tht else BASE
    events = []

    def release(name):
        events.append(name)
        if name == fail:
            raise OSError(fail)

    def response(payload, dataset=None):
        return SimpleNamespace(json=lambda: payload, raise_for_status=lambda: response(payload),
                               headers={"x-elden-dataset": dataset}, status_code=404 if payload is None else 200)

    class Client:
        def get(self, url):
            if url == "/v1/datasets":
                return response({"datasets": [dict(id=n, api_prefix=f"/datasets/{n}" if i else "",
                    available=True, capabilities=dict(hybrid=True, detail=True, catalog=True)) for i, n in enumerate(names)]})
            if url.endswith("/detail"):
                return response(dict(entry=dict(entity_id="er:weapon:3120000")))
            assert url == "/datasets/sample/v1/health"
            return response(None)

        def post(self, url, json):
            if url.endswith("/catalog"):
                return response(dict(total=10))
            n = url.split("/")[2] if url.startswith("/datasets/") else "eldenring"
            return response(dict(groups=[dict(results=[dict(entity_id="er:weapon:3120000")])],
                                 total=1, status="ok", query_plan=dict(diagnostics=dict(retrieval_profile="hybrid")),
                                 build_id="fixture"), n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            release("lifespan")

    from contextlib import nullcontext
    registry = tmp_path / "v2.json"
    _write(registry, dict(datasets=[dict(id=n, rag_build_id="fixture") for n in names[1:]]))
    if module is tht:
        monkeypatch.setattr(module, "catalog_total", lambda _: 10)
    monkeypatch.setattr(module, "registration" if module is pair else "make_three_dataset_registry", lambda *a, **k: registry)
    monkeypatch.setattr(module, "current", lambda *a: {"active_build_id": "fixture"})
    monkeypatch.setattr(module, "root", lambda *a: tmp_path)
    monkeypatch.setattr(module, "service", lambda *a: SimpleNamespace(close=lambda: release("service")))
    monkeypatch.setattr(module, "create_app", lambda *a, **k: None)
    monkeypatch.setattr(module, "TestClient", lambda *a, **k: Client())
    monkeypatch.setattr(module, "ThreadPoolExecutor", lambda workers: nullcontext(SimpleNamespace(map=map)))
    monkeypatch.setattr(module, "memory", lambda: dict(peak=20, rss=10 if not events else 5, page_faults=1))
    out = tmp_path / "bench"
    with (nullcontext() if fail == "none" else pytest.raises(OSError, match=fail)):
        if module is pair:
            module.run(out, None)
        else:
            module.run_worker(out, tmp_path)
    assert events == ["lifespan", "service"]
    path = out / "result.json"
    if fail == "none":
        result = json.loads(path.read_bytes())
        assert result["end"]["rss"] == 10 and result["closed"]["rss"] == 5
    else:
        assert not path.exists()



@pytest.mark.parametrize("phase", ["first", "warm"])
def test_same_phase_drift_is_checked_across_rounds(tmp_path, phase):
    # A cache-backed cold prefetch counter may differ from the warm counter.
    report = _run(THT)
    report["first"][1]["response"] = "c" * 64
    for i in range(2):
        _write(tmp_path / f"run-{i}/result.json", report)
    assert tht.summarize(tmp_path, 2)["startup_ms"]["n"] == 2
    report[phase][1]["response"] = "b" * 64
    if phase == "warm":
        for batch in report["batches"].values():
            for row in batch["rows"][1::19]:
                row["response"] = "b" * 64
    _write(tmp_path / "run-1/result.json", report)
    with pytest.raises(ValueError, match=f"{phase} response drift"):
        tht.summarize(tmp_path, 2)
