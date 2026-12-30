"""Synthetic controls for the isolated ASGI/cgroup rehearsal. No live target."""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import Request

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import verify_visual_capacity as verify
    from scripts.visual_capacity_inputs import bind, registry, sample_rgb
    from scripts.visual_capacity_metrics import counters, delta, isolated, measures
    from scripts.visual_capacity_probes import SOURCE, execute, requests_for, selected


@pytest.fixture
def group(tmp_path):
    values = {
        "memory.current": "3072", "memory.peak": "8192", "memory.swap.current": "512",
        "memory.events": "max 6\noom 0\noom_kill 0\n",
        "memory.stat": "anon 2048\nfile 1024\npgmajfault 3\n",
        "cpu.stat": "usage_usec 1901\nnr_throttled 2\n",
        "memory.max": str(1200 << 20), "memory.swap.max": str(848 << 20), "cpu.max": "200000 100000",
    }
    for name, value in values.items():
        (tmp_path / name).write_text(value, encoding="ascii")
    return tmp_path


def test_samples_distinguish_bytes_counters_and_oom(group):
    isolated(group, interfaces={"lo"}, pid=1)
    before = counters(group)
    (group / "memory.events").write_text("max 13\noom 0\noom_kill 0\n", encoding="ascii")
    (group / "memory.current").write_text("1024", encoding="ascii")
    after = counters(group)
    assert before["anon"] == 2048 and before["pgmajfault"] == 3
    assert after["current"] == 1024 and after["swap"] == 512
    assert delta(before, after)["max"] == 7
    assert "peak" not in delta(before, after)
    for field in ("oom", "oom_kill"):
        with pytest.raises(ValueError, match="oom"):
            delta(before, {**after, field: 1})
    with pytest.raises(ValueError, match="counter"):
        delta(before, {**after, "pgmajfault": 1})


@pytest.mark.parametrize("name,value", [
    ("memory.max", "max"), ("memory.swap.max", "0"), ("cpu.max", "100 100"),
])
def test_refuse_unmatched_cgroup_limits(group, name, value):
    (group / name).write_text(value, encoding="ascii")
    with pytest.raises(ValueError):
        isolated(group, interfaces={"lo"}, pid=1)


def test_refuse_host_network_or_existing_container(group):
    with pytest.raises(ValueError):
        isolated(group, interfaces={"lo", "eth0"}, pid=1)
    with pytest.raises(ValueError):
        isolated(group, interfaces={"lo"}, pid=19)
    (group / "memory.events").write_text("max 1\noom 1\noom_kill 1", encoding="ascii")
    with pytest.raises(ValueError):
        isolated(group, interfaces={"lo"}, pid=1)


def test_missing_kernel_measurements_are_not_treated_as_zero(group):
    (group / "memory.stat").write_text("anon 1024\nfile 1024\n", encoding="ascii")
    with pytest.raises(ValueError, match="pgmajfault"):
        counters(group)


def test_measures_report_failed_and_successful_calls_separately():
    stats = measures([{"ok": i != 21, "ms": i, "bytes": i * 2} for i in range(1, 22)])
    assert stats == {"requests": 21, "errors": 1, "p50_ms": 10, "p95_ms": 19, "bytes": 462}
    assert measures([{"ok": False, "ms": 1, "bytes": 0}])["p95_ms"] is None


@pytest.mark.parametrize("mode, enabled", [
    ("off", set()), ("text", {"text"}), ("similar", {"text", "similar"}),
    ("upload", {"text", "similar", "upload"}),
])
def test_rollback_only_exercises_disabled_endpoints_during_gate(mode, enabled):
    assert set(selected(mode)) == enabled
    regular = requests_for(mode, "sample")
    assert set(regular) == {"catalog", "detail", "search"} | enabled
    for key, request in requests_for(mode, "sample", gate=True).items():
        assert request.status == (200 if key in regular else 503)


def test_search_validation_fails_on_cross_build_degradation_or_redirect():
    spec = {"rag": ["current", "sha"], "detail": ["detail", "sha"], "total": 7}
    query = requests_for("off", "sample")["search"]
    body = {"build_id": "current", "status": "ok", "total": 1, "groups": [{"results": [{"entity_id": "a"}]}]}
    def call(status=200, **changes):
        def request(method, path, **options):
            assert path == "/datasets/test/v1/search" and options.get("follow_redirects") is False
            return SimpleNamespace(status_code=status, json=lambda: body | changes, content=b"test")
        return execute(SimpleNamespace(request=request), "test", spec, "search", query)
    assert call()["ok"]
    assert not call(build_id="foreign")["ok"]
    assert not call(degraded_reason="absent")["ok"]
    assert not call(status=302)["ok"]
    assert not call(dataset_id="foreign")["ok"]
    assert call()["signature"] != call(groups=[{"results": [{"entity_id": "b"}]}])["signature"]


def test_cli_refuses_remote_target_and_invalid_rounds(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for override in (["--url", "https://invalid.example/"], ["--rounds", "0"], ["--concurrency", "0"]):
        with pytest.raises(SystemExit):
            verify.arguments(["--bundle", "input", "--run", "sample", *override])
    with pytest.raises(SystemExit):
        verify.arguments(["--bundle", "input", "--run", "../old"])


def test_rehearsal_accepts_exactly_one_supported_catalog_version():
    args = ["--bundle", "input", "--run", "sample"]
    assert verify.arguments(args).catalog_version == "player-v4"
    for version in ("player-v4", "player-v5"):
        assert verify.arguments([*args, "--catalog-version", version]).catalog_version == version
    for flags in (["--catalog-version", "player-v3"], ["--catalog-version", "unknown"],
                  ["--catalog-version", "player-v4", "--catalog-version", "player-v5"]):
        with pytest.raises(SystemExit):
            verify.arguments([*args, *flags])


def test_rehearsal_binds_a_fresh_registry_without_touching_source(tmp_path, monkeypatch):
    from elden_rag.evaluation import catalog_release

    bundle = tmp_path / "private"
    out = tmp_path / "scratch"
    out.mkdir()
    spec = catalog_release.expectations("player-v4")
    for name in ("bge", "data", "images", "m1", "m2", "encoder"):
        (bundle / name).mkdir(parents=True)
    (bundle / "bge/runtime-manifest.json").write_text("{}")
    for ds in ("eldenring", "convergence", "the-hollow-throne"):
        base = bundle / "release" / ds
        hybrid = base / "rag" / spec[ds]["rag"][0] / "hybrid"
        hybrid.mkdir(parents=True)
        (hybrid / "vector-manifest.json").write_text("{}")
        (base / "detail").mkdir()
        (bundle / "images" / ds).mkdir()
        (bundle / "images" / (ds + ".json")).write_text("{}")
    entries = [{"id": name, "feedback_root": "unused", "rag_root": "unused"}
               for name in ("convergence", "the-hollow-throne")]
    original = bundle / "release/registry.json"
    payload = json.dumps({"schema_version": 2, "datasets": entries}).encode()
    original.write_bytes(payload)
    checked = []
    monkeypatch.setattr(catalog_release, "check_registry", lambda path, *, catalog_version: checked.append(path))
    copy = registry(bundle, out)
    assert checked == [copy]
    assert original.read_bytes() == payload
    for row in json.loads(copy.read_bytes())["datasets"]:
        assert Path(row["feedback_root"]).is_relative_to(out)
        assert Path(row["vector_manifest_path"]).is_relative_to(bundle)
        assert Path(row["rag_root"]).is_relative_to(bundle)
    with pytest.raises(FileExistsError):
        registry(bundle, out)
    monkeypatch.setattr(os, "environ", {"ELDEN_RAG_ICON_ROOT": "external"})
    for mode, count in (("upload", 7), ("similar", 6), ("text", 5), ("off", 3)):
        bind(bundle, mode, spec)
        assert len(os.environ) == count and all(Path(v).is_relative_to(bundle) for v in os.environ.values())
    raw = bundle / "sample.rgb"
    raw.write_bytes(b"bad")
    with pytest.raises(ValueError):
        sample_rgb(bundle)
    raw.write_bytes(b"a" * (224 * 224 * 3))
    assert len(sample_rgb(bundle)) == 200704


def test_oom_preserves_the_last_sample_and_no_complete_record(tmp_path, group, monkeypatch):
    monkeypatch.setattr(verify, "CGROUP", group)
    log = tmp_path / "failed.jsonl"
    before = counters(group)
    (group / "memory.events").write_text("max 8\noom 1\noom_kill 1\n", encoding="ascii")
    with pytest.raises(ValueError, match="oom"):
        verify._checkpoint(log, "first", 0, before)
    event = json.loads(log.read_text(encoding="utf-8"))
    assert event["phase"] == "first" and event["cgroup"]["oom_kill"] == 1


def test_timed_out_worker_is_stopped_and_never_counts_as_complete(group, monkeypatch):
    monkeypatch.setattr(verify, "CGROUP", group)
    activity = []
    worker = SimpleNamespace(
        start=lambda: activity.append("start"), is_alive=lambda: True,
        kill=lambda: activity.append("kill"), join=lambda: activity.append("join"),
        close=lambda: activity.append("close"), exitcode=-9,
    )
    monkeypatch.setattr(verify.multiprocessing, "get_context",
                        lambda method: SimpleNamespace(Process=lambda **kwargs: worker))
    with pytest.raises(TimeoutError):
        verify._start(SimpleNamespace(timeout=0), group, "start", "off", {})
    assert activity == ["start", "kill", "join", "close"]
    event = json.loads((group / "workers.jsonl").read_text(encoding="utf-8"))
    assert event["phase"] == "start" and event["worker_status"] == "timeout"


def _worker_events():
    events = [dict(phase="before", mode="upload"), dict(phase="startup")]
    for phase, n in (("first", 1), ("warm", 2), ("concurrent", 2), ("idle", 0), ("wake", 1)):
        events.append(dict(phase=phase, requests=n, errors=0) if n else dict(phase=phase))
    events.extend([dict(phase="lifetime"), dict(phase="complete", signatures={"sample": "ok"})])
    return [dict(event, catalog_version="player-v5") for event in events]


@pytest.mark.parametrize("recorded", ["player-v5", "player-v4", None])
def test_spawn_and_all_worker_events_must_agree_with_parent(group, monkeypatch, recorded):
    monkeypatch.setattr(verify, "CGROUP", group)
    args = SimpleNamespace(timeout=30, rounds=2, catalog_version="player-v5")
    known = {}

    def process(*, target, args):
        options, out, name, mode, _ = args
        assert target is verify._run and options.catalog_version == "player-v5"
        events = _worker_events()
        if recorded:
            events[0]["catalog_version"] = recorded
        else:
            del events[0]["catalog_version"]
        live = iter([True, True, False, False])
        return SimpleNamespace(
            start=lambda: (out / f"{name}.jsonl").write_text("\n".join(map(json.dumps, events))),
            is_alive=lambda: next(live), join=lambda timeout: None, close=lambda: None, exitcode=0,
        )

    monkeypatch.setattr(verify.multiprocessing, "get_context", lambda _: SimpleNamespace(Process=process))
    if recorded == "player-v5":
        verify._start(args, group, "restart", "upload", known)
        assert known == {"sample": "ok"}
    else:
        with pytest.raises(ValueError, match="catalog version mismatch"):
            verify._start(args, group, "restart", "upload", known)
        assert not known
    for name in ("workers", "samples"):
        assert json.loads((group / f"{name}.jsonl").read_bytes())["catalog_version"] == "player-v5"


@pytest.mark.parametrize("fault", ["no_idle", "duplicate", "mode", "errors", "short", "changed", "missing"])
def test_worker_complete_line_cannot_override_failed_or_incomplete_evidence(group, monkeypatch, fault):
    events = _worker_events()
    if fault == "no_idle":
        del events[5]
    elif fault == "duplicate":
        events.insert(4, events[4])
    elif fault == "mode":
        events[0]["mode"] = "off"
    elif fault == "errors":
        events[4]["errors"] = 1
    elif fault == "short":
        events[4]["requests"] = 1
    elif fault == "changed":
        events[-1]["signatures"] = {"sample": "changed"}
    else:
        events[-1]["signatures"] = {"other": "ok"}
    (group / "candidate.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
    worker = SimpleNamespace(start=lambda: None, is_alive=lambda: False, close=lambda: None, exitcode=0)
    monkeypatch.setattr(verify, "CGROUP", group)
    monkeypatch.setattr(verify.multiprocessing, "get_context",
                        lambda _: SimpleNamespace(Process=lambda **kwargs: worker))
    known = {"sample": "ok"}
    args = SimpleNamespace(timeout=30, rounds=2, catalog_version="player-v5")
    with pytest.raises(ValueError, match="worker"):
        verify._start(args, group, "candidate", "upload", known)
    assert known == {"sample": "ok"}


def test_event_stream_detects_missing_or_changed_signatures():
    rows = [{"key": "eldenring/catalog", "ok": True, "signature": "a"}]
    known = {}
    verify.validate_calls(rows, known)
    assert known == {"eldenring/catalog": "a"}
    with pytest.raises(ValueError):
        verify.validate_calls([{**rows[0], "signature": "b"}], known)
    with pytest.raises(ValueError):
        verify.validate_calls([{**rows[0], "ok": False}], known)


def test_drift_and_missing_success_signatures_are_excluded_from_latency(group, monkeypatch):
    monkeypatch.setattr(verify, "CGROUP", group)
    monkeypatch.setattr(verify, "mounted", lambda *args, **kwargs: [])
    key = "eldenring/search"
    known = {key: "previous"}
    rows = [
        dict(key=key, ok=True, signature="previous", code=200, bytes=3, ms=7),
        dict(key=key, ok=True, signature="changed", code=200, bytes=4, ms=200),
        dict(key=key, ok=True, signature=None, code=200, bytes=5, ms=300),
        dict(key="eldenring/detail", ok=True, signature="new", code=200, bytes=6, ms=9),
    ]
    monkeypatch.setattr(verify, "_stage", lambda *args, **kwargs: rows)
    log = group / "drift.jsonl"
    with pytest.raises(ValueError):
        verify.exercise(None, {}, "off", "", SimpleNamespace(rounds=1, concurrency=2), log, known)
    assert known == {key: "previous"}
    event = json.loads(log.read_bytes())
    assert event["requests"] == 4 and event["errors"] == 2 and event["bytes"] == 18
    assert event["results"][key] == dict(requests=3, errors=2, p50_ms=7, p95_ms=7, bytes=12)
    assert event["failures"] == {"unstable_result": 1, "missing_signature": 1}


def test_failed_batch_does_not_publish_partial_signatures():
    known = {"test/search": "old"}
    rows = [
        dict(key="test/detail", ok=True, signature="new", code=200),
        dict(key="test/search", ok=False, signature=None, code=500),
    ]
    with pytest.raises(ValueError):
        verify.validate_calls(rows, known)
    assert known == {"test/search": "old"}


@pytest.mark.parametrize("kind", ["text", "upload", "similar"])
def test_disabled_probe_requires_a_bound_error_without_stale_cards(kind):
    spec = {"rag": ["current", "sha"]}
    probe = requests_for("off", "sample", gate=True)[kind]
    body = dict(schema_version="p1-search-v1", code="index_not_ready", build_id="current", message="disabled")

    def call(doc):
        response = SimpleNamespace(status_code=503, content=b"redacted", json=lambda: doc)
        return execute(SimpleNamespace(request=lambda *a, **kw: response), "eldenring", spec, kind, probe)

    assert call(body)["ok"]
    for wrong in ({}, dict(body, build_id="stale"), dict(body, code="unknown"),
                  dict(body, cards=["withdrawn"]), dict(body, schema_version="unrelated")):
        row = call(wrong)
        assert not row["ok"] and row["code"] == 503 and "withdrawn" not in json.dumps(row)


def test_capacity_observes_order_across_groups_in_the_player_view():
    probe = requests_for("off", "sample")["search"]
    spec = {"rag": ["current", "sha"]}

    def call(order):
        doc = dict(build_id="current", total=2, status="ok", ordered_result_ids=order,
                   groups=[{"results": [{"entity_id": name}]} for name in ("a", "b")])
        response = SimpleNamespace(status_code=200, content=b"sample", json=lambda: doc)
        return execute(SimpleNamespace(request=lambda *a, **kw: response), "eldenring", spec, "search", probe)

    first, second = call(["a", "b"]), call(["b", "a"])
    assert first["ok"] and second["ok"] and first["signature"] != second["signature"]


def test_worker_start_failure_closes_process_and_records_failure(group, monkeypatch):
    monkeypatch.setattr(verify, "CGROUP", group)
    closed = []

    def start():
        raise OSError("private-path")

    worker = SimpleNamespace(start=start, close=lambda: closed.append(True), is_alive=lambda: False, exitcode=None)
    context = SimpleNamespace(Process=lambda **kw: worker)
    monkeypatch.setattr(verify.multiprocessing, "get_context", lambda _: context)
    with pytest.raises(OSError, match="private-path"):
        verify._start(SimpleNamespace(timeout=1), group, "candidate", "upload", {})
    assert closed == [True]
    event = json.loads((group / "workers.jsonl").read_bytes())
    assert event["phase"] == "candidate" and event["worker_status"] == "start_failed"
    assert "private-path" not in json.dumps(event)


@pytest.mark.parametrize("guides,catalog_version", [
    ((), "player-v4"), (("tidal-guide", "mist-guide", "garden-guide"), "player-v4"),
    (("tidal-guide", "mist-guide", "garden-guide", "fourth-guide"), "player-v5"),
])
def test_synthetic_asgi_activation_fallback_rollback_and_restart(group, monkeypatch, guides, catalog_version):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    monkeypatch.setattr(verify, "CGROUP", group)
    sample = "positive-synthetic-rgb"
    spec = {
        ds: {"detail": ["d-" + ds, ""], "rag": ["s-" + ds, ""], "total": 4}
        for ds in ("eldenring", "convergence", "the-hollow-throne")
    }
    for ds in guides:
        pub = dict(identity=dict(dataset=ds, release="edition-1"), scope="excerpt", languages=["zh-CN", "en"],
                   label_en=ds, baseline=None)
        spec[ds] = dict(detail=["d-" + ds, ""], rag=["s-" + ds, ""], total=1, publication=pub, label=ds,
                        entity_id=f"er:mechanic:{ds}-bell", query="潮钟" + ds)
    names = {"text": "visual_search", "similar": "similar_icons", "upload": "icon_search"}
    from scripts import smoke_catalog_release

    checked = []
    check = smoke_catalog_release.verify_guide_api

    def verify_guide(row, expected, **docs):
        check(row, expected, **docs)
        checked.append(row["id"])

    monkeypatch.setattr(smoke_catalog_release, "verify_guide_api", verify_guide)

    def setup(mode):
        from fastapi.responses import JSONResponse
        app = FastAPI()
        mounted = {
            ds: {"id": ds, "available": True, "api_prefix": "" if ds == "eldenring" else "/datasets/" + ds,
                 "capabilities": {"catalog": True, "detail": True, "hybrid": True,
                                  **{names[k]: True for k in selected(mode) if ds not in guides}}}
            for ds in spec
        }
        for ds in guides:
            pub = spec[ds]["publication"]
            mounted[ds].update(pub, label=ds, version="edition-1", release=pub["identity"])

        @app.get("/v1/datasets")
        def datasets():
            return {"datasets": list(mounted.values())}

        async def handle(path: str, request: Request):
            prefix, endpoint = path.split("v1/")
            ds = prefix.split("/")[1] if prefix else "eldenring"
            if ds in guides:
                expected = spec[ds]
                eid = expected["entity_id"]
                if endpoint == "search":
                    assert await request.json() == {"query": expected["query"]}
                    return dict(build_id="s-" + ds, status="ok", total=1, ordered_result_ids=[eid],
                                groups=[dict(results=[dict(entity_id=eid)])])
                if endpoint == "catalog":
                    assert await request.json() == {"limit": 1}
                    return dict(build_id="d-" + ds, total=1, items=[dict(id=eid)], mod_diff_applicable=False)
                assert endpoint == f"entries/{eid}/detail" and request.method == "GET"
                entry = dict(entity_id=eid, name_zh=expected["query"], name_en="Bell", description="潮汐",
                             subcategory="mod_guide")
                english = dict(language="en", owner_entity_id=eid, text="Turn the tide.")
                return dict(build_id="d-" + ds, entry=entry, sections=[
                    dict(kind="overview", source_refs=[dict(url="https://example.org/tide", revision="1")]),
                    dict(kind="evidence", data=dict(items=[english])),
                ])
            if endpoint == "search":
                return {"build_id": "s-" + ds, "status": "ok", "groups": [{"results": [{"entity_id": "x"}]}],
                        "total": 1}
            meta = {"dataset_id": ds, "build_id": "d-" + ds}
            if endpoint == "catalog":
                return {**meta, "total": 4}
            if endpoint.endswith("/detail"):
                return {**meta, "entry": {"entity_id": SOURCE}}
            query = await request.json()
            kind = "text" if endpoint == "visual-search" else "upload" if "rgb" in query else "similar"
            if kind not in selected(mode):
                return JSONResponse(dict(schema_version="p1-search-v1", build_id="s-" + ds,
                                         code="index_not_ready", message="disabled"), status_code=503)
            eid = "neighbor" if kind == "similar" else SOURCE
            cards = [{"entries": [{"id": eid, "type": "weapon"}], "thumbnail": eid}]
            return {**meta, "cards": cards if query.get("rgb", sample) == sample else []}

        app.add_api_route("/{path:path}", handle, methods=["GET", "POST"])
        return app

    options = SimpleNamespace(rounds=1, concurrency=2, idle=0)
    if catalog_version == "player-v5":
        options.catalog_version = catalog_version
    known = {}
    assert [mode for _, mode in verify.PLAN] == ["off", "upload", "similar", "text", "off", "upload"]
    for stage, mode in verify.PLAN:
        log = group / (stage + ".jsonl")
        with TestClient(setup(mode)) as client:
            verify.exercise(client, spec, mode, sample, options, log, known)
        stages = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        assert all(event["catalog_version"] == catalog_version for event in stages)
        loads = [event for event in stages if "requests" in event]
        assert [event["phase"] for event in loads] == ["first", "warm", "concurrent", "wake"]
        verify._verify_phases([dict(phase="before", mode=mode), dict(phase="startup"), *stages,
                               dict(phase="lifetime"), dict(phase="complete")], mode, options.rounds, models=False)
        assert loads[0]["requests"] == 18 + len(guides) * 3
        assert loads[-1]["requests"] == (3 + len(selected(mode))) * 3 + len(guides) * 3
        assert all(event["errors"] == 0 for event in loads)
        for ds in guides:
            for event in loads:
                assert {k for k in event["results"] if k.startswith(ds + "/")} == {
                    f"{ds}/{kind}" for kind in ("catalog", "search", "detail")
                }
        assert not any(value in log.read_text(encoding="utf-8")
                       for value in (sample, "Turn the tide", "example.org", "er:mechanic:"))
    assert checked == list(guides) * len(verify.PLAN)
    assert len(known) == 18 + len(guides) * 3
