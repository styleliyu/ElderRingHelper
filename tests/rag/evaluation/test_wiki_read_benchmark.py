"""No service, game files or real network access are needed for the V01 contract."""
from __future__ import annotations

from copy import deepcopy
import json
import sys
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from scripts import benchmark_wiki_reads as bench

pytestmark = pytest.mark.synthetic_contract
PRIVATE = "private-sentinel-never-log"
BUILD = "detail-example"
ITEM = "er:accessory:42"
BASE = dict(build_id=BUILD, dataset_id="eldenring", availability="available")


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Unexpected network request")

    monkeypatch.setattr(bench.http.client, "HTTPConnection", blocked)
    monkeypatch.setattr(bench, "time", SimpleNamespace(sleep=lambda _: None, perf_counter=lambda: 1.25))


def detail(entity, **sections):
    return dict(build_id=BUILD, schema_version="entry-detail-v1", status="found", data_version="v1",
                entry={"entity_id": entity, "description": PRIVATE},
                sections=[dict(kind=k, availability="available", data=v) for k, v in sections.items()])


def payloads():
    levels = list(range(26))
    affinities = ["heavy", "blood", "cold"] + [f"fixture-{i}" for i in range(10)]
    stats = dict(attack_power={"physical": 101.8}, requirements={"strength": 12}, scaling_coefficients={"strength": .8})
    cells = [dict(member_id=bench.SWORD, fact_id=f"{a}:{n}", applicability="recorded", affinity=a, upgrade_level=n,
                  status_buildup={"bleed": 40 if a == "blood" else 0, "frost": 30 if a == "cold" else None},
                  **stats) for a in affinities for n in levels]

    def link_page(start, count, single=False):
        def row(i):
            binding = dict(edge_id=f"edge-{i}", skill_id=bench.SKILL, weapon_id=f"member-{i}",
                           slot_role="default_active" if single else "compatible_candidate",
                           ash_id=None if single else "er:gem:1")
            return dict(id=f"entry-{i}", entity_type="weapon", bindings=[binding])
        return dict(BASE, entity_id=bench.SKILL, direction="in", total=1 if single else 99,
                    kind="built_in" if single else "ash_compatible",
                    items=[row(i) for i in range(start, start + count)],
                    next_cursor=PRIVATE if count == 50 else None)

    def search_page(start):
        hits = []
        for index in range(start, start + 5):
            entity = bench.SWORD if not index else f"er:weapon:{index}"
            config = dict(entity_id=entity, affinity="heavy", context="shared", upgrade_level=12)
            hits.append(dict(entity_type="weapon", entity_id=entity, matching_configurations=[config]))
        return dict(build_id="search-example", status="ok", total=10, groups=[dict(results=hits)],
                    next_cursor=PRIVATE if not start else None)

    def phase(name):
        fields = ("physical", "slash", "strike", "pierce", "magic", "fire", "lightning", "holy")
        effects = ("bleed", "death_blight", "frost", "madness", "poison", "scarlet_rot", "sleep")
        resistances = {key: {"state": "known", "threshold": 999.0} for key in effects}
        resistances["death_blight"] = {"state": "immune", "threshold": None}
        resistances["sleep"] = {"state": "unknown", "threshold": None}
        return dict(variant_id=name, phase=name, value_scope="npc_base", source_refs=[PRIVATE],
                    damage_negation=dict.fromkeys(fields, 0), resistances=resistances)

    route = dict(entity_id=bench.SWORD, method="merchant", region="Weeping", entity_type="weapon",
                 scope="base", source_kind="acquisition", route_id=PRIVATE, acquisition_id=PRIVATE,
                 member_id=bench.SWORD, precision="region")
    mapping = dict(BASE, total=1, article_total=1, items=[route])
    source = dict(mapping_status="mapped", amount=1, entity={"entity_id": ITEM})
    stage = dict(stage_id="stage", rewards=[source], script_verification_status="unverified")
    reward = dict(character_id=bench.NPC, quest_id="quest", stage_id="stage", reward_id=ITEM,
                  amount=1, evidence_level="guide", script_verification_status="unverified")
    capabilities = dict.fromkeys(("entry_links", "weapon_matrix", "map_routes", "detail", "quest_rewards"), True)
    return dict(
        registry={"datasets": [dict(id="eldenring", available=True, capabilities=capabilities,
                                    release=dict(game="eldenring", dataset="eldenring", release="1.17.1"))]},
        built_in=link_page(0, 1, True), ash_first=link_page(0, 50), ash_next=link_page(50, 49),
        matrix=dict(BASE, entity_id=bench.SWORD, game_version="1.17.1", context="shared",
                    upgrade_levels=levels, affinities=affinities, rows=cells),
        search_first=search_page(0), search_next=search_page(5),
        search_conflict=dict(build_id="search-example", status="no_results", total=0, groups=[]),
        map_filter=mapping, map_return=deepcopy(mapping),
        weapon_detail=detail(bench.SWORD, weapon={"stats": [dict(
            **stats, game_version="1.17.1", context="shared", affinity="heavy", upgrade_level=12, source_refs=[PRIVATE],
        )]}, acquisition={"records": [dict(acquisition_type="merchant", acquisition_id=PRIVATE)]}),
        boss=detail(bench.BOSS, enemy={"stats": [phase("blade_of_miquella"), phase("goddess_of_rot")]}),
        quest=detail(bench.NPC, questline={"quest_id": "quest", "stages": [stage]}),
        quest_reward=dict(BASE, entity_id=ITEM, total=1, items=[reward]),
    )


def wire(monkeypatch, *, corrupt=None):
    calls = []
    payload = payloads()

    def mock(step, seen):
        path, body = bench.request_for(step, seen)
        iteration = len(calls) // len(bench.STEPS)
        calls.append((step, path, body))
        if corrupt and (failed := corrupt(step, iteration)):
            return failed
        return bench.Response(200, len(body), json.dumps(payload[step]).encode(), [900, 4, 1, 17][iteration])

    monkeypatch.setattr(bench, "read", mock)
    return calls


def test_fixed_reads_and_successful_warm_percentiles(monkeypatch):
    calls = wire(monkeypatch)
    report = bench.benchmark(3)
    assert report["passed"] and report["failures"] == [] and len(calls) == 56
    assert report["versions"] == dict(release="1.17.1", detail_build=BUILD, detail_data="v1", search_build="search-example")
    assert report["totals"]["requests"] == 56 and report["totals"]["failed"] == 0
    assert report["totals"]["request_body_bytes"] == sum(len(body) for _, _, body in calls)
    assert report["totals"]["response_body_bytes"] == sum(len(json.dumps(p).encode()) for p in payloads().values()) * 4
    assert PRIVATE not in json.dumps(report)
    for step, path, body in calls:
        assert path.startswith("/v1/") and not urlsplit(path).netloc and "feedback" not in path
        if body:
            assert path == "/v1/search?view=player" and json.loads(body)["retain_results"] is False
        if step == "search_next":
            assert json.loads(body)["cursor"] == PRIVATE
        if step == "ash_next":
            assert parse_qs(urlsplit(path).query)["cursor"] == [PRIVATE]
    for case in report["steps"].values():
        assert case["first"]["ms"] == 900
        assert case["warm_latency"] == {"n": 3, "p50_ms": 4, "p95_ms": 17}
    assert report["steps"]["boss"]["first"]["observed"]["states"] == {"known": 10, "immune": 2, "unknown": 2}


@pytest.mark.parametrize("step,path,value,reason", [
    ("registry", ("datasets", 0, "capabilities", "weapon_matrix"), False, "capability_disabled"),
    ("built_in", ("kind",), "ash_compatible", "wrong_link_group"),
    ("ash_first", ("items", 0, "bindings", 0, "ash_id"), None, "link_binding"),
    ("ash_next", ("items", 0, "id"), "entry-4", "overlapping_links"),
    ("ash_next", ("dataset_id",), "another", "wrong_dataset"),
    ("matrix", ("rows", 0, "upgrade_level"), 1, "matrix_cells"),
    ("matrix", ("rows", 12, "member_id"), "wrong", "matrix_selected_member"),
    ("matrix", ("rows", 12, "fact_id"), None, "matrix_facts"),
    ("matrix", ("rows", 38, "status_buildup", "frost"), 1, "conflict_fixture_changed"),
    ("search_first", ("groups", 0, "results", 0, "matching_configurations", 0, "upgrade_level"), 0, "wrong_configuration"),
    ("search_first", ("dataset_id",), "foreign", "wrong_dataset"),
    ("search_first", ("degraded_reason",), "stale index", "degraded_search"),
    ("search_next", ("groups", 0, "results", 0, "article_entity_id"), bench.SWORD, "overlapping_search_pages"),
    ("search_conflict", ("total",), 1, "cross_configuration_match"),
    ("map_filter", ("items", 0, "method"), "pickup", "route_mismatch"),
    ("map_return", ("items", 0, "acquisition_id"), "different", "route_not_restored"),
    ("weapon_detail", ("sections", 0, "data", "stats", 0, "affinity"), "cold", "detail_settings"),
    ("weapon_detail", ("sections", 1, "data", "records", 0, "acquisition_id"), "other", "acquisition_mismatch"),
    ("boss", ("build_id",), "changed", "version_changed"),
    ("boss", ("dataset_id",), "foreign", "wrong_dataset"),
    ("boss", ("sections", 0, "data", "stats", 0, "resistances", "bleed", "state"), "immune", "boss_threshold"),
    ("quest", ("sections", 0, "data", "stages", 0, "rewards", 0, "mapping_status"), "ambiguous", "missing_mapped_reward"),
    ("quest_reward", ("items", 0, "stage_id"), "wrong", "reward_not_reversible"),
    ("quest_reward", ("items", 0, "script_verification_status"), "verified", "reward_not_reversible"),
])
def test_blocks_mismatched_evidence(step, path, value, reason):
    payload = payloads()
    obj = payload[step]
    for part in path[:-1]:
        obj = obj[part]
    obj[path[-1]] = value
    seen, versions = {}, {}
    for key in bench.STEPS:
        if step == key:
            with pytest.raises(bench.CheckError, match=reason):
                bench.validate(key, payload[key], seen, versions)
            return
        bench.validate(key, payload[key], seen, versions)
    pytest.fail("Unknown fixture step")


@pytest.mark.parametrize("step,seen", [
    ("feedback", {}), ("http://example.invalid/", {}), ("quest_reward", {"award": "er:accessory:3/../../other"}),
    ("search_next", {"search_cursor": "https://example.invalid/"}), ("ash_next", {"ash_cursor": "\r\nX: test"}),
])
def test_rejects_untrusted_paths_before_connecting(step, seen):
    with pytest.raises(bench.CheckError):
        bench.read(step, seen)


@pytest.mark.parametrize("status,error", [(302, "redirect_refused"), (429, "http_status"), (503, "http_status")])
def test_stops_after_one_request_without_redirect_or_retry(monkeypatch, status, error):
    log = []

    class LocalConnection:
        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1" and port == 8937 and 0 < timeout <= 8

        def request(self, method, path, body, headers):
            log.append((method, path))
            assert body is None and headers["Accept-Encoding"] == "identity"

        def getresponse(self):
            return SimpleNamespace(status=status, read=lambda n: PRIVATE.encode(), close=lambda: None,
                                   getheader=lambda *_: "http://example.invalid/")

        def close(self):
            log.append("closed")

    monkeypatch.setattr(bench.http.client, "HTTPConnection", LocalConnection)
    report = bench.benchmark(2)
    assert log == [("GET", "/v1/datasets?include_unavailable=true"), "closed"]
    assert report["stopped"] == error and not report["passed"]
    assert report["totals"]["failed"] == 1 and report["totals"]["skipped"] == len(bench.STEPS) * 3 - 1
    assert PRIVATE not in json.dumps(report)
    assert report["steps"]["registry"]["warm_latency"] == dict(n=0, p50_ms=None, p95_ms=None)


def test_protocol_build_and_results_must_match_before_comparison(monkeypatch):
    wire(monkeypatch)
    current = bench.benchmark(2)
    old = deepcopy(current)
    old["steps"]["matrix"]["warm"][0]["ms"] += 30
    assert bench.comparison(current, old)["warm_delta_ms"]["matrix"]["p95_ms"] == -30
    for key in ("schema", "protocol", "versions"):
        assert bench.comparison(current, dict(old, **{key: {}})) == {"status": "mismatch_" + key}
    old["steps"]["matrix"]["first"]["observed"]["rows"] = 1
    assert bench.comparison(current, old) == {"status": "mismatch_results"}


@pytest.mark.parametrize("path,bad_value", [
    (("stopped",), "transport"),
    (("failures",), [{"step": "boss"}]),
    (("totals", "passed"), 1),
    (("steps", "boss", "totals", "requests"), 0),
    (("steps", "boss", "first", "http_status"), 503),
    (("steps", "boss", "warm", 0, "requested"), 1),
    (("steps", "boss", "warm", 0, "ms"), -1.0),
    (("steps", "boss", "warm", 0, "ms"), float("nan")),
    (("steps", "boss", "warm", 0, "ms"), True),
    (("steps", "boss", "warm", 0, "response_body_bytes"), -1),
])
def test_baseline_must_prove_success_even_when_passed_flag_is_true(monkeypatch, path, bad_value):
    wire(monkeypatch)
    current = bench.benchmark(2)
    old = deepcopy(current)
    target = old
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = bad_value
    assert bench.comparison(current, old) == {"status": "invalid_run"}


def test_failed_reads_do_not_enter_percentiles_or_disclose_error_bodies(monkeypatch):
    def corrupt(step, iteration):
        if step == "boss" and iteration == 1:
            return bench.Response(200, 0, PRIVATE.encode(), 10000)
    wire(monkeypatch, corrupt=corrupt)
    report = bench.benchmark(3)
    assert not report["passed"] and report["totals"]["failed"] == 1
    assert report["steps"]["boss"]["warm_latency"] == {"n": 2, "p50_ms": 1, "p95_ms": 17}
    assert report["failures"] == [{"error": "invalid_payload", "step": "boss", "iteration": 1}]
    assert PRIVATE not in json.dumps(report)
    assert bench.comparison(report, report) == {"status": "invalid_run"}


def test_rejects_inconsistent_warm_reads_even_if_the_individual_page_is_valid(monkeypatch):
    def intermittent(step, iteration):
        if step == "built_in" and iteration == 2:
            changed = payloads()["built_in"]
            changed["items"][0]["id"] = "another-article"
            return bench.Response(200, 0, json.dumps(changed).encode(), 0.1)

    wire(monkeypatch, corrupt=intermittent)
    report = bench.benchmark(2)
    assert report["failures"] == [{"error": "changing_results", "step": "built_in", "iteration": 2}]
    assert report["steps"]["built_in"]["warm_latency"]["n"] == 1


@pytest.mark.parametrize("failure", ["timeout", "too_large", "bad_length"])
def test_transport_limits_and_body_accounting(monkeypatch, failure):
    limit = 12
    closed = []
    monkeypatch.setattr(bench, "MAX_BYTES", limit)

    class LocalConnection:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("127.0.0.1", 8937)

        def request(self, method, path, body, headers):
            assert method == "POST" and path == "/v1/search?view=player" and body
            if failure == "timeout":
                raise TimeoutError(PRIVATE)

        def getresponse(self):
            headers = {"Content-Type": "application/json", "Content-Length": "20"}
            return SimpleNamespace(status=200, close=lambda: None,
                                   read=lambda n: b"x" * n if failure == "too_large" else b"{}",
                                   getheader=headers.get)

        def close(self):
            closed.append(True)

    monkeypatch.setattr(bench.http.client, "HTTPConnection", LocalConnection)
    row = bench.sample("search_first", {}, {})
    assert closed == [True] and row["request_body_bytes"] > 0
    assert row["error"] == {"timeout": "timeout", "too_large": "body_limit", "bad_length": "length_mismatch"}[failure]
    assert row["response_body_bytes"] == {"timeout": 0, "too_large": limit + 1, "bad_length": 2}[failure]
    assert PRIVATE not in json.dumps(row)


@pytest.mark.parametrize("case,expected", [
    ("normal", None), ("unexpected_type", "unexpected_content"), ("gzip", "unexpected_encoding"),
    ("oversize", "body_limit"), ("timeout", "timeout"), ("response_close", "transport"),
    ("connection_close", "transport"),
])
def test_closes_detached_response_and_connection_on_all_read_paths(monkeypatch, case, expected):
    events = []
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if case == "unexpected_type":
        headers["Content-Type"] = "application/jsonp"
    if case == "gzip":
        headers["Content-Encoding"] = "gzip"
    monkeypatch.setattr(bench, "MAX_BYTES", 10)

    def read(n):
        if case == "timeout":
            raise TimeoutError(PRIVATE)
        return b"x" * n if case == "oversize" else b"{}"

    def close(resource):
        events.append(resource)
        if case == resource + "_close":
            raise OSError(PRIVATE)

    response = SimpleNamespace(status=200, getheader=headers.get, read=read, close=lambda: close("response"))
    conn = SimpleNamespace(request=lambda *a: None, getresponse=lambda: response, close=lambda: close("connection"))
    monkeypatch.setattr(bench.http.client, "HTTPConnection", lambda *a, **kw: conn)
    result = bench.read("registry", {})
    assert events == ["response", "connection"]
    assert result.error == expected and PRIVATE not in repr(result)


def test_cli_writes_only_local_reports_and_rejects_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(bench, "ROOT", tmp_path.resolve())
    monkeypatch.setattr(bench, "OUTPUT", tmp_path.resolve() / "out")
    for invalid in [["--baseline", "../outside.json"], ["--warm", "100"], ["--host", "example.invalid"]]:
        monkeypatch.setattr(sys, "argv", ["check", *invalid])
        with pytest.raises(SystemExit):
            bench.main()
    wire(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["check", "--warm", "2"])
    assert bench.main() == 0
    path, = bench.OUTPUT.iterdir()
    assert json.loads(path.read_text())["baseline"]["status"] == "not_provided"
    wire(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["check", "--warm", "2", "--baseline", path.name])
    assert bench.main() == 0
    reports = [json.loads(f.read_text()) for f in bench.OUTPUT.iterdir()]
    assert {r["baseline"]["status"] for r in reports} == {"matched", "not_provided"}
