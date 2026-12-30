"""V01. Sequential, fixed-route HTTP checks on the local Wiki. No external targets."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import math
import os
import platform
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/rag/wiki-dev-8288/performance"
SCHEMA = "wiki-reads-v1"
HOST, PORT = "127.0.0.1", 8937
TIMEOUT, GAP, MAX_BYTES = 8, 0.35, 2_000_000
SKILL, SWORD = "er:skill:100", "er:weapon:3000000"
BOSS, NPC = "er:npc:902120000", "er:npc:122000"
MAP_FILTERS = dict(q="混种大剑", method="merchant", region="Weeping", scope="base", entity_type="weapon", limit=20)
SEARCH = dict(query="大剑 +12", entity_types=["weapon"], stat_context="shared",
              limit=80, limit_per_group=5, retain_results=False, include_facets=False)
STEPS = (
    "registry", "built_in", "ash_first", "ash_next", "matrix", "search_first", "search_next",
    "search_conflict", "map_filter", "weapon_detail", "map_return", "boss", "quest", "quest_reward",
)
Json = dict[str, Any]


class CheckError(Exception):
    """Only fixed codes enter the report, never response text, URLs or exception messages."""


def require(ok: Any, reason: str) -> None:
    if not ok:
        raise CheckError(reason)


def digest(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def request_for(step: str, seen: Json) -> tuple[str, bytes]:
    def entry(entity: str, resource: str, **query: Any) -> str:
        suffix = "?" + urlencode(query) if query else ""
        return "/v1/entries/" + quote(entity, safe="") + "/" + resource + suffix

    def cursor(key: str) -> str:
        value = seen.get(key)
        require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,2048}={0,2}", value), "missing_cursor")
        return value

    if step == "registry":
        return "/v1/datasets?include_unavailable=true", b""
    if step in ("built_in", "ash_first", "ash_next"):
        page = {"cursor": cursor("ash_cursor")} if step == "ash_next" else {}
        return entry(SKILL, "links", kind="built_in" if step == "built_in" else "ash_compatible",
                     direction="in", limit=50, **page), b""
    if step == "matrix":
        return entry(SWORD, "matrix"), b""
    if step in ("search_first", "search_next", "search_conflict"):
        body = dict(SEARCH)
        if step == "search_next":
            body["cursor"] = cursor("search_cursor")
        if step == "search_conflict":
            body["query"] = "混种大剑 +12"
            body["catalog_filters"] = {"numeric_conditions": [
                {"field": "status_buildup." + key, "operator": "gt", "value": 0} for key in ("bleed", "frost")
            ]}
        return "/v1/search?view=player", json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    if step in ("map_filter", "map_return"):
        return "/v1/map/routes?" + urlencode(MAP_FILTERS), b""
    if step == "weapon_detail":
        return entry(SWORD, "detail", affinity="heavy", upgrade_level=12, context="shared"), b""
    if step == "boss":
        return entry(BOSS, "detail"), b""
    if step == "quest":
        return entry(NPC, "detail"), b""
    if step == "quest_reward":
        award = seen.get("award")
        require(isinstance(award, str) and re.fullmatch(r"er:accessory:[0-9]{1,12}", award), "missing_award")
        return entry(award, "quest-rewards"), b""
    raise CheckError("unknown_step")


@dataclass(frozen=True)
class Response:
    status: int | None
    sent: int
    received: bytes
    ms: float
    error: str | None = None


def read(step: str, seen: Json) -> Response:
    path, body = request_for(step, seen)
    conn = http.client.HTTPConnection(HOST, PORT, timeout=TIMEOUT)
    status, data, error = None, b"", None
    response = None
    start = time.perf_counter()
    try:
        conn.request("POST" if body else "GET", path, body or None, {
            "Accept": "application/json", "Accept-Encoding": "identity",
            "Content-Type": "application/json", "Connection": "close",
        })
        response = conn.getresponse()
        status = response.status
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            error = "body_limit"
        elif 300 <= status < 400:
            error = "redirect_refused"
        elif status != 200:
            error = "http_status"
        elif response.getheader("Content-Type", "").partition(";")[0].strip().lower() != "application/json":
            error = "unexpected_content"
        elif response.getheader("Content-Encoding", "identity").strip().lower() != "identity":
            error = "unexpected_encoding"
        elif response.getheader("Content-Length") not in (None, str(len(data))):
            error = "length_mismatch"
    except TimeoutError:
        error = "timeout"
    except http.client.IncompleteRead as exc:
        # Chunked reads can surface the already decoded part on interruption.
        data, error = exc.partial[:MAX_BYTES + 1], "transport"
    except (http.client.HTTPException, OSError):
        error = "transport"
    finally:
        ms = round((time.perf_counter() - start) * 1000, 3)
        # A Connection: close response can already own the detached socket.
        # Always attempt both closes, retaining the original read error if present.
        for resource in (response, conn):
            if resource is not None:
                try:
                    resource.close()
                except (http.client.HTTPException, OSError):
                    error = error or "transport"
    return Response(status, len(body), data, ms, error)


def pin(versions: Json, key: str, value: Any) -> None:
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9.:_-]{1,96}", value), "missing_version")
    require(versions.setdefault(key, value) == value, "version_changed")


def section(data: Json, entity: str, kind: str) -> Json:
    require(data["entry"]["entity_id"] == entity and data["status"] == "found"
            and data["schema_version"] == "entry-detail-v1", "wrong_entry")
    matches = [s for s in data["sections"] if s["kind"] == kind and s["availability"] in ("available", "partial")]
    require(len(matches) == 1, "missing_section")
    return matches[0]["data"]


def links(step: str, data: Json, seen: Json) -> Json:
    built_in = step == "built_in"
    kind = "built_in" if built_in else "ash_compatible"
    require(data["entity_id"] == SKILL and data["kind"] == kind and data["direction"] == "in"
            and data["availability"] == "available", "wrong_link_group")
    expected = 1 if built_in else 99
    ids = [row["id"] for row in data["items"]]
    count = 1 if built_in else 50 if step == "ash_first" else 49
    require(data["total"] == expected and len(ids) == len(set(ids)) == count, "link_count")
    edges = []
    for row in data["items"]:
        require(row["entity_type"] in ("weapon", "shield") and row["bindings"], "link_without_member")
        for binding in row["bindings"]:
            require(binding["skill_id"] == SKILL and binding["weapon_id"] and binding["edge_id"]
                    and binding["slot_role"] == ("default_active" if built_in else "compatible_candidate")
                    and (built_in or binding["ash_id"]), "link_binding")
            edges.append(binding["edge_id"])
    require(len(edges) == len(set(edges)), "duplicate_link")
    if step == "ash_first":
        require(data.get("next_cursor"), "missing_link_page")
        seen.update(ash_cursor=data["next_cursor"], ash_ids=set(ids), ash_edges=set(edges))
    else:
        require(not data.get("next_cursor"), "unexpected_link_page")
        if not built_in:
            require(seen["ash_ids"].isdisjoint(ids) and seen["ash_edges"].isdisjoint(edges), "overlapping_links")
    return {"total": expected, "articles": count, "bindings": len(edges), "identity": digest([ids, edges])}


def matrix(data: Json, seen: Json, versions: Json) -> Json:
    require(data["entity_id"] == SWORD and data["game_version"] == versions["release"]
            and data["context"] == "shared" and data["availability"] in ("available", "partial"), "matrix_identity")
    levels, affinities, rows = data["upgrade_levels"], data["affinities"], data["rows"]
    require(levels == list(range(26)) and len(set(affinities)) == len(affinities) == 13, "matrix_axes")
    cells = {(row["affinity"], row["upgrade_level"]): row for row in rows}
    require(len(rows) == 338 and cells.keys() == {(a, n) for a in affinities for n in levels}, "matrix_cells")
    require(all(row["member_id"] and row["fact_id"] and row["applicability"] == "recorded" for row in rows)
            and len({row["fact_id"] for row in rows}) == 338, "matrix_facts")
    heavy = cells["heavy", 12]
    require(heavy["member_id"] == SWORD and heavy["attack_power"]["physical"] > 0, "matrix_selected_member")
    statuses = [cells[a, 12]["status_buildup"] for a in affinities]
    positive = [{a for a, effects in zip(affinities, statuses)
                 if type(effects[k]) in (int, float) and math.isfinite(effects[k]) and effects[k] > 0}
                for k in ("bleed", "frost")]
    require(all(positive) and positive[0].isdisjoint(positive[1]), "conflict_fixture_changed")
    seen["heavy"] = heavy
    return {"rows": len(rows), "affinities": len(affinities), "levels": len(levels),
            "separate_status_counts": list(map(len, positive)), "identity": digest(rows)}


def search(step: str, data: Json, seen: Json) -> Json:
    hits = [row for group in data["groups"] for row in group["results"]]
    ids = [hit.get("article_entity_id") or hit["entity_id"] for hit in hits]
    require(len(ids) == len(set(ids)), "duplicate_search_hit")
    if step == "search_conflict":
        require("heavy" in seen, "missing_matrix_witness")
        require(data["status"] == "no_results" and data["total"] == 0 and not hits
                and not data.get("next_cursor"), "cross_configuration_match")
        return {"strong_hits": 0}
    require(data["status"] == "ok" and len(hits) == 5 and data["total"] == 10, "search_page_size")
    keys = []
    for hit in hits:
        configs = hit["matching_configurations"]
        require(hit["entity_type"] == "weapon" and configs, "missing_configuration")
        for config in configs:
            require(config["context"] == "shared" and config["upgrade_level"] == 12
                    and config["entity_id"] == hit["entity_id"] and config["affinity"], "wrong_configuration")
            keys.append((config["entity_id"], config["affinity"]))
    if step == "search_first":
        require(data.get("next_cursor") and (SWORD, "heavy") in keys, "missing_search_target")
        seen.update(search_cursor=data["next_cursor"], search_ids=set(ids), found=True)
    else:
        require(not data.get("next_cursor") and seen["search_ids"].isdisjoint(ids), "overlapping_search_pages")
    return {"strong_hits": len(ids), "configurations": len(keys), "identity": digest([ids, keys])}


def routes(step: str, data: Json, seen: Json) -> Json:
    require(data["availability"] == "available" and data["total"] == data["article_total"] == 1
            and len(data["items"]) == 1 and not data.get("next_cursor"), "route_count")
    row = data["items"][0]
    require(row["entity_id"] == SWORD and row["source_kind"] == "acquisition"
            and row["route_id"] and row["acquisition_id"]
            and all(row[k] == MAP_FILTERS[k] for k in ("region", "method", "entity_type", "scope")), "route_mismatch")
    key = (row["route_id"], row["acquisition_id"], row["member_id"], row["precision"])
    if step == "map_filter":
        seen["clue"] = key
    else:
        require(seen.get("visited") and seen.get("clue") == key, "route_not_restored")
    return {"routes": 1, "articles": 1, "identity": digest(key)}


def weapon(data: Json, seen: Json, versions: Json) -> Json:
    rows = section(data, SWORD, "weapon")["stats"]
    require(len(rows) == 1 and seen.get("found") and "heavy" in seen, "missing_search_or_matrix")
    stat = rows[0]
    require(stat["game_version"] == versions["release"] and stat["context"] == "shared"
            and stat["affinity"] == "heavy" and stat["upgrade_level"] == 12 and stat["source_refs"], "detail_settings")
    observed = {}
    for group, field in (("attack_power", "physical"), ("requirements", "strength"), ("scaling_coefficients", "strength")):
        number = stat[group][field]
        require(type(number) in (float, int) and math.isfinite(number)
                and number == seen["heavy"][group][field], "matrix_detail_divergence")
        observed[field + "." + group] = number
    records = section(data, SWORD, "acquisition")["records"]
    require("clue" in seen and any(row["acquisition_id"] == seen["clue"][1]
            and row["acquisition_type"] == MAP_FILTERS["method"] for row in records), "acquisition_mismatch")
    seen["visited"] = True
    return {"matching_stats": len(observed), "acquisitions": len(records), "identity": digest(observed)}


def boss(data: Json) -> Json:
    rows = section(data, BOSS, "enemy")["stats"]
    require(len(rows) == 2 and {s["phase"] for s in rows} == {"blade_of_miquella", "goddess_of_rot"}
            and len({s["variant_id"] for s in rows}) == 2, "boss_phases")
    states: Counter[str] = Counter()
    for row in rows:
        require(row["value_scope"] == "npc_base" and row["source_refs"], "boss_source")
        negation = row["damage_negation"]
        require(set(negation) == {"physical", "slash", "strike", "pierce", "magic", "fire", "lightning", "holy"}
                and all(type(v) in (int, float) and math.isfinite(v) for v in negation.values()), "boss_negation")
        require(set(row["resistances"]) == {"bleed", "death_blight", "frost", "madness", "poison", "scarlet_rot", "sleep"},
                "boss_resistances")
        for entry in row["resistances"].values():
            state, threshold = entry["state"], entry.get("threshold")
            require((state == "known" and type(threshold) in (int, float) and math.isfinite(threshold) and threshold >= 0)
                    or (state in ("immune", "unknown") and threshold is None), "boss_threshold")
            states[state] += 1
    require(states["known"] > 0, "missing_boss_thresholds")
    return {"phases": len(rows), "states": dict(states), "identity": digest(rows)}


def quest(data: Json, seen: Json) -> Json:
    line = section(data, NPC, "questline")
    stages = line["stages"]
    require(len(stages) == len({s["stage_id"] for s in stages}), "duplicate_stage")
    for stage in stages:
        for reward in stage["rewards"]:
            item = (reward.get("entity") or {}).get("entity_id")
            if reward["mapping_status"] == "mapped" and isinstance(item, str) and re.fullmatch(r"er:accessory:[0-9]{1,12}", item):
                seen.update(award=item, stage=stage["stage_id"], quest=line["quest_id"], amount=reward.get("amount"),
                            script=stage["script_verification_status"])
                return {"stages": len(stages), "identity": digest([item, seen["stage"], seen["quest"]])}
    raise CheckError("missing_mapped_reward")


def validate(step: str, data: Json, seen: Json, versions: Json) -> Json:
    if step == "registry":
        candidates = [d for d in data["datasets"] if d["id"] == "eldenring" and d["available"]]
        require(len(candidates) == 1, "missing_base_game")
        base = candidates[0]
        release = base["release"]
        require(release["game"] == release["dataset"] == "eldenring", "wrong_release")
        pin(versions, "release", release["release"])
        caps = base["capabilities"]
        require(all(caps.get(k) is True for k in ("entry_links", "weapon_matrix", "map_routes", "detail", "quest_rewards")),
                "capability_disabled")
        return {"markers_enabled": caps.get("map_markers") is True, "datasets": len(data["datasets"])}
    require(data.get("dataset_id", "eldenring") == "eldenring", "wrong_dataset")
    if step.startswith("search_"):
        require(not data.get("degraded_reason"), "degraded_search")
        pin(versions, "search_build", data["build_id"])
        return search(step, data, seen)
    pin(versions, "detail_build", data["build_id"])
    if step in ("weapon_detail", "boss", "quest"):
        pin(versions, "detail_data", data["data_version"])
        if step == "weapon_detail":
            return weapon(data, seen, versions)
        return boss(data) if step == "boss" else quest(data, seen)
    require(data["dataset_id"] == "eldenring", "wrong_dataset")
    if step in ("built_in", "ash_first", "ash_next"):
        return links(step, data, seen)
    if step == "matrix":
        return matrix(data, seen, versions)
    if step in ("map_filter", "map_return"):
        return routes(step, data, seen)
    require(step == "quest_reward" and data["entity_id"] == seen["award"] and data["availability"] == "available"
            and data["total"] == len(data["items"]), "reward_identity")
    matches = [r for r in data["items"] if r["character_id"] == NPC and r["quest_id"] == seen["quest"]
               and r["stage_id"] == seen["stage"] and r["reward_id"] == seen["award"] and r.get("amount") == seen["amount"]]
    require(len(matches) == 1 and matches[0]["evidence_level"] in ("guide", "game_script", "reviewed_derivation", "unknown")
            and matches[0]["script_verification_status"] == seen["script"]
            and seen["script"] in ("unverified", "partial", "verified", "conflicted"),
            "reward_not_reversible")
    return {"matches": len(matches), "identity": digest(matches), "script_status": seen["script"],
            "evidence_level": matches[0]["evidence_level"]}


def sample(step: str, seen: Json, versions: Json) -> Json:
    try:
        response = read(step, seen)
    except CheckError as exc:
        return {"requested": False, "error": str(exc)}
    row: Json = {"requested": True, "http_status": response.status, "ms": response.ms,
                 "request_body_bytes": response.sent, "response_body_bytes": len(response.received)}
    if response.error:
        row["error"] = response.error
        return row
    try:
        data = json.loads(response.received)
        row["observed"] = validate(step, data, seen, versions)
    except CheckError as exc:
        row["error"] = str(exc)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
        row["error"] = "invalid_payload"
    return row


def summarize(rows: list[Json]) -> Json:
    totals = {key: sum(r.get(key, 0) for r in rows) for key in ("request_body_bytes", "response_body_bytes")}
    totals.update(requests=sum(r["requested"] for r in rows), passed=sum("error" not in r for r in rows),
                  failed=sum(r["requested"] and "error" in r for r in rows), skipped=sum(not r["requested"] for r in rows))
    return totals


def latency(rows: list[Json]) -> Json:
    values = sorted(r["ms"] for r in rows if r["requested"] and "error" not in r)

    def nearest(p: float) -> float | None:
        return values[math.ceil(len(values) * p) - 1] if values else None

    return {"n": len(values), "p50_ms": nearest(.5), "p95_ms": nearest(.95)}


def benchmark(warm: int) -> Json:
    if type(warm) is not int or not 2 <= warm <= 5:
        raise ValueError("warm must be between 2 and 5")
    start = datetime.now(timezone.utc)
    protocol = {
        "client": platform.python_implementation() + " " + platform.python_version(),
        "system": [platform.system(), platform.release(), platform.machine(), os.cpu_count()],
        "scenario": digest(Path(__file__).read_text(encoding="utf-8")),
        "origin": f"http://{HOST}:{PORT}", "concurrency": 1, "warm_passes": warm, "pause_seconds": GAP,
        "languages": ["zh-query", "api-structured"], "dataset": "eldenring", "profile": "local-full",
        "timeout_seconds": TIMEOUT, "max_response_bytes": MAX_BYTES, "connection_reuse": False,
        "timing": "client_connect_to_body_read_ms", "percentile": "nearest_rank_successful_warm_only",
        "service_cache": "uncontrolled", "cold_start": "not_measured", "network": "loopback_identity",
    }
    versions: Json = {}
    samples: dict[str, list[Json]] = {step: [] for step in STEPS}
    rounds = []
    clock = time.perf_counter()
    stop = None
    for iteration in range(warm + 1):
        tick = time.perf_counter()
        seen: Json = {}
        for step in STEPS:
            if stop:
                row = {"requested": False, "error": "stopped"}
            else:
                if step != STEPS[0] or iteration:
                    time.sleep(GAP)
                row = sample(step, seen, versions)
                if iteration and "observed" in row and "observed" in samples[step][0]:
                    if row["observed"] != samples[step][0]["observed"]:
                        row["error"] = "changing_results"
                if (row.get("error") in {"timeout", "transport", "redirect_refused", "body_limit", "version_changed"}
                        or row.get("http_status") in {429, 503, 504} or step == "registry" and "error" in row):
                    stop = row["error"]
            samples[step].append(row)
        batch = [samples[step][-1] for step in STEPS]
        rounds.append({
            "iteration": iteration, "phase": "warm" if iteration else "first",
            "start_ms": round((tick - clock) * 1000, 3),
            "elapsed_ms": round((time.perf_counter() - tick) * 1000, 3),
            "totals": summarize(batch), "latency": latency(batch),
        })
    rows = [row for group in samples.values() for row in group]
    totals = summarize(rows)
    return {
        "schema": SCHEMA, "started_utc": start.isoformat(), "finished_utc": datetime.now(timezone.utc).isoformat(),
        "protocol": protocol, "versions": versions, "totals": totals, "stopped": stop, "rounds": rounds,
        "round_timing": "monotonic_wall_including_pacing_and_checks",
        "passed": totals["passed"] == len(rows),
        "failures": [{"step": step, "iteration": i, "error": row["error"]}
                     for step, group in samples.items() for i, row in enumerate(group) if "error" in row],
        "steps": {step: {"first": group[0], "warm": group[1:], "warm_latency": latency(group[1:]),
                         "totals": summarize(group)} for step, group in samples.items()},
        "baseline": {"status": "not_provided"},
    }


def _counts_match(totals: Json, rows: list[Json]) -> bool:
    return (isinstance(totals, dict) and all(type(v) is int for v in totals.values())
            and totals == summarize(rows))


def _valid_latency(summary: Json, expected: int) -> bool:
    """Validate the reported sample count. Comparison always recomputes percentiles from the raw rows."""
    return (isinstance(summary, dict) and type(summary.get("n")) is int and summary["n"] == expected
            and all(type(summary.get(k)) in (float, int) and math.isfinite(summary[k])
                    for k in ("p50_ms", "p95_ms"))
            and 0 <= summary["p50_ms"] <= summary["p95_ms"])


def _successful_run(report: Json, warm: int) -> bool:
    """Cross-check raw observations before using a saved report as a baseline."""
    protocol = report["protocol"]
    if (type(protocol["warm_passes"]) is not int or protocol["warm_passes"] != warm
            or type(protocol["concurrency"]) is not int or protocol["concurrency"] != 1
            or report.get("passed") is not True or report.get("stopped") is not None
            or report.get("failures") != [] or set(report["steps"]) != set(STEPS)):
        return False
    started, finished = (datetime.fromisoformat(report[key]) for key in ("started_utc", "finished_utc"))
    if started.tzinfo is None or finished.tzinfo is None or finished < started:
        return False
    rows = []
    for group in report["steps"].values():
        if not isinstance(group["warm"], list) or len(group["warm"]) != warm:
            return False
        trials = [group["first"], *group["warm"]]
        for trial in trials:
            if (trial.get("requested") is not True or "error" in trial
                    or type(trial.get("http_status")) is not int or trial["http_status"] != 200
                    or type(trial.get("ms")) not in (float, int) or not math.isfinite(trial["ms"])
                    or trial["ms"] < 0 or not isinstance(trial.get("observed"), dict)
                    or trial["observed"] != group["first"]["observed"]
                    or type(trial.get("request_body_bytes")) is not int or trial["request_body_bytes"] < 0
                    or type(trial.get("response_body_bytes")) is not int
                    or not 0 < trial["response_body_bytes"] <= MAX_BYTES):
                return False
        if not _counts_match(group.get("totals"), trials) or not _valid_latency(group.get("warm_latency"), warm):
            return False
        rows.extend(trials)
    batches = report["rounds"]
    if not isinstance(batches, list) or len(batches) != warm + 1:
        return False
    previous_end = 0
    for i, batch in enumerate(batches):
        if (type(batch["iteration"]) is not int or batch["iteration"] != i
                or batch["phase"] != ("warm" if i else "first")
                or not _counts_match(batch.get("totals"), rows[i::warm + 1])
                or not _valid_latency(batch.get("latency"), len(STEPS))
                or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0
                       for v in (batch["start_ms"], batch["elapsed_ms"]))
                or batch["start_ms"] + .0011 < previous_end):
            return False
        previous_end = batch["start_ms"] + batch["elapsed_ms"]
    return _counts_match(report.get("totals"), rows)


def comparison(current: Json, previous: Json) -> Json:
    try:
        return _compare(current, previous)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
        return {"status": "invalid_run"}


def _compare(current: Json, previous: Json) -> Json:
    if not current["passed"] or previous.get("passed") is not True:
        return {"status": "invalid_run"}
    for key in ("schema", "versions", "protocol"):
        if previous.get(key) != current[key]:
            return {"status": "mismatch_" + key}
    deltas = {}
    for step, row in current["steps"].items():
        before = previous["steps"][step]
        if before["first"]["observed"] != row["first"]["observed"]:
            return {"status": "mismatch_results"}
    warm = current["protocol"]["warm_passes"]
    if type(warm) is not int or not 2 <= warm <= 5:
        return {"status": "invalid_run"}
    if not all(_successful_run(report, warm) for report in (current, previous)):
        return {"status": "invalid_run"}
    for step in STEPS:
        old = latency(previous["steps"][step]["warm"])
        new = latency(current["steps"][step]["warm"])
        deltas[step] = {key: round(new[key] - old[key], 3) for key in ("p50_ms", "p95_ms")}
    return {"status": "matched", "warm_delta_ms": deltas, "baseline_id": digest(previous)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warm", type=int, choices=range(2, 6), default=3)
    parser.add_argument("--baseline", help="Filename of a previous report under the fixed local output directory")
    args = parser.parse_args()
    if OUTPUT.resolve() != OUTPUT:
        parser.error("The report directory must not redirect outside the expected location")
    previous = None
    if args.baseline:
        if not re.fullmatch(r"wiki-reads-[0-9]{8}T[0-9]{12}Z\.json", args.baseline):
            parser.error("Invalid report filename")
        path = OUTPUT / args.baseline
        if path.resolve() != path or not path.is_file() or path.stat().st_size > MAX_BYTES:
            parser.error("Invalid baseline file")
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            parser.error("Invalid baseline report")
        if not isinstance(previous, dict):
            parser.error("Invalid baseline report")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    report = benchmark(args.warm)
    if previous is not None:
        try:
            report["baseline"] = comparison(report, previous)
        except (AttributeError, TypeError, KeyError, ValueError, OverflowError):
            report["baseline"] = {"status": "invalid_report"}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = OUTPUT / f"wiki-reads-{stamp}.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    print(output.relative_to(ROOT), report["totals"], report["baseline"]["status"])
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
