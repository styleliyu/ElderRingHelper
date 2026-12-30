"""Paired A/B serving benchmark with strict business-JSON equivalence and process memory tracking."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, closing
import ctypes
from ctypes import wintypes
import http.client
import json
import math
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def business(value: Any, path: tuple[str, ...] = ()) -> Any:
    if isinstance(value, dict):
        ignored = {"stage_timings_ms", "substage_timings_ms", "timing_integrity", "channel_latency_ms"}
        if path == ("query_plan", "diagnostics", "evidence_hydration", "diagnostics"):
            ignored.update({"cache_hits", "cache_misses", "rows_read", "evidence_batch_calls",
                            "prefetched_evidence_count"})
        return {k: business(v, (*path, k)) for k, v in value.items() if k not in ignored}
    if isinstance(value, list):
        return [business(v, path) for v in value]
    return value


def equivalent(left: dict, right: dict) -> bool:
    # Python equality merges boolean and numeric values, even inside lists.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def _child_pids_win32(root_pid: int) -> list[int]:
    """Return root_pid plus all descendant PIDs on Windows (handles venv launcher shims)."""
    class _PE32(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_char * 260),
        ]

    TH32CS_SNAPPROCESS = 0x00000002
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return []
    snap = wintypes.HANDLE(snap)
    parent_map: dict[int, list[int]] = {}
    try:
        pe = _PE32()
        pe.dwSize = ctypes.sizeof(_PE32)
        if not kernel32.Process32First(snap, ctypes.byref(pe)):
            return []
        while True:
            parent_map.setdefault(int(pe.th32ParentProcessID), []).append(int(pe.th32ProcessID))
            if not kernel32.Process32Next(snap, ctypes.byref(pe)):
                break
    finally:
        kernel32.CloseHandle(snap)
    seen = [root_pid]
    queue = [root_pid]
    while queue:
        cur = queue.pop(0)
        for child in parent_map.get(cur, ()):
            if child not in seen:
                seen.append(child)
                queue.append(child)
    return seen


def _process_memory_mib(pid: int) -> dict[str, float] | None:
    """Read summed WorkingSet (RSS) and PeakWorkingSet across pid and child processes."""
    if sys.platform != "win32":
        return None
    try:
        class _PMC(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        PROCESS_VM_READ = 0x0010
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.OpenProcess.restype = wintypes.HANDLE
        psapi = ctypes.windll.psapi
        rss = peak = commit = faults = 0
        counted = 0
        for target_pid in _child_pids_win32(pid):
            handle = kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, target_pid
            )
            if not handle:
                return None
            handle = wintypes.HANDLE(handle)
            try:
                pmc = _PMC()
                pmc.cb = ctypes.sizeof(_PMC)
                if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                    return None
                rss += int(pmc.WorkingSetSize)
                peak += int(pmc.PeakWorkingSetSize)
                commit += int(pmc.PagefileUsage)
                faults += int(pmc.PageFaultCount)
                counted += 1
            finally:
                kernel32.CloseHandle(handle)
        if not counted:
            return None
        mib = float(1024 * 1024)
        return {
            "rss_mib": round(rss / mib, 1),
            "peak_mib": round(peak / mib, 1),
            "commit_mib": round(commit / mib, 1),
            "page_faults": int(faults),
            "processes": counted,
        }
    except Exception:
        return None


def call(port: int, url: str, body: dict | None) -> tuple[dict, float]:
    h = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    start = time.perf_counter()
    try:
        h.request(
            "GET" if body is None else "POST",
            url,
            json.dumps(body) if body is not None else None,
            {"Content-Type": "application/json"},
        )
        with closing(h.getresponse()) as resp:
            buf = resp.read()
            ms = round((time.perf_counter() - start) * 1000, 2)
            if resp.status != 200:
                raise RuntimeError((port, url, resp.status))
            data = json.loads(buf)
            if not isinstance(data, dict) or not data or data.get("degraded_reason"):
                raise ValueError("empty, invalid or degraded benchmark response")
            return business(data), ms
    finally:
        h.close()


def stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


SEARCH_QUERIES = (
    "名刀月隐",
    "Moonveil",
    "打刀",
    "黄金树立誓",
    "龙爪盾",
    "化身护符",
    "不存在的测试武器xyz987654",
    "骑士",
    "风铃雪原的蒸汽机票",
    "出血",
)

EQUIP_FILTER_QUERIES = (
    "重量小于5的武器",
    "重量小于 6 且力量需求小于 15 的武器",
    "需要智力大于等于20的武器",
    "出血武器 重量小于8",
)

DETAIL_WEAPON_IDS = ("9060000", "7510000", "61500000", "23030000")

DATASETS = ("the-hollow-throne", "eldenring", "convergence")


def _catalog_payload(dataset: str, index: int) -> dict[str, Any]:
    payload: dict[str, Any] = {"offset": 30 * (index % 6), "limit": 30}
    mode = index % 4
    if mode == 1:
        payload["types"] = ["weapon"]
    elif mode == 2:
        payload["types"] = ["talisman"]
    elif mode == 3 and dataset != "eldenring":
        payload["mod_diff"] = "changed"
    elif mode == 3:
        payload["scope"] = "dlc"
    return payload


def _number(value: Any) -> bool:
    return type(value) in (float, int) and 0 <= value <= sys.float_info.max


def _plan(samples: int, detail_samples: int | None, equip_samples: int | None, idle: float) -> dict:
    detail = samples if detail_samples is None else detail_samples
    equip = detail if equip_samples is None else equip_samples
    if (type(samples) is not int or samples < 1 or not _number(idle)
            or any(type(n) is not int or not 0 <= n <= samples for n in (detail, equip))):
        raise ValueError("require positive samples, detail/equip counts in [0,samples] and finite nonnegative idle")
    return dict(samples=samples, detail_samples=detail, equip_samples=equip, idle=idle)


def run(args: argparse.Namespace, iteration: int) -> dict[str, Any]:
    ports = [19262, 19263]
    plan = _plan(args.samples, args.detail_samples, args.equip_samples, args.idle)
    meta: dict[str, Any] = {"iteration": iteration, "startup_ms": {}, "memory": {}, "plan": plan}
    with ExitStack() as stack:
        procs: dict[int, subprocess.Popen] = {}
        for port, label, factory in zip(
            ports, ("before", "after"), (args.before, args.after)
        ):
            log = args.output / f"{iteration}-{port}.log"
            stream = stack.enter_context(log.open("wb"))
            start = time.perf_counter()
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    factory.stem + ":app_factory",
                    "--factory",
                    "--app-dir",
                    str(factory.parent),
                    "--port",
                    str(port),
                    "--no-access-log",
                ],
                stderr=stream,
            )
            stack.callback(stop, proc)
            procs[port] = proc
            while b"Uvicorn running" not in log.read_bytes():
                if proc.poll() is not None or time.perf_counter() - start > 180:
                    raise RuntimeError(f"uvicorn failed: {log}")
                time.sleep(0.2)
            startup_ms = round((time.perf_counter() - start) * 1000, 1)
            meta["startup_ms"][label] = startup_ms
            meta["memory"][f"{label}_ready"] = _process_memory_mib(proc.pid)
            print("startup", label, port, startup_ms, flush=True)

        detail_samples = plan["detail_samples"]
        equip_samples = plan["equip_samples"]
        total_steps = args.samples + 2

        with (args.output / f"{iteration}.jsonl").open("x", encoding="utf8") as out:
            for i in range(total_steps):
                if i == args.samples + 1:
                    time.sleep(args.idle)
                phase = "first" if i == 0 else ("idle" if i == args.samples + 1 else "warm")
                for d in DATASETS:
                    prefix = ("/datasets/" + d if d != "eldenring" else "") + "/v1/"
                    q = SEARCH_QUERIES[i % len(SEARCH_QUERIES)]
                    ops: list[tuple[str, str, dict[str, Any] | None]] = [
                        ("search", "search", {"query": q}),
                        ("catalog", "catalog", _catalog_payload(d, i)),
                    ]
                    if phase in ("first", "idle") or i <= equip_samples:
                        eq = EQUIP_FILTER_QUERIES[i % len(EQUIP_FILTER_QUERIES)]
                        ops.append(("equip_filter", "search", {"query": eq}))
                    if phase in ("first", "idle") or i <= detail_samples:
                        eid = DETAIL_WEAPON_IDS[i % len(DETAIL_WEAPON_IDS)]
                        ops.append(("detail", f"entries/er:weapon:{eid}/detail", None))

                    for op, url, payload in ops:
                        order = ports[:: 1 if (i + iteration) % 2 == 0 else -1]
                        data = {p: call(p, prefix + url, payload) for p in order}
                        (x, t), (y, u) = (data[ports[0]], data[ports[1]])
                        eq_ok = equivalent(x, y)
                        row = [i, phase, d, op, t, u, eq_ok]
                        print(json.dumps(row), file=out, flush=True)
                        if not eq_ok:
                            raise RuntimeError((iteration, i, phase, d, op, "business mismatch"))

        for port, label in zip(ports, ("before", "after")):
            meta["memory"][f"{label}_end"] = _process_memory_mib(procs[port].pid)
    return meta


def _pct(sorted_values: list[float], ratio: float) -> float:
    idx = max(0, min(len(sorted_values) - 1, math.ceil(ratio * len(sorted_values)) - 1))
    return sorted_values[idx]


def _metadata(meta: dict, index: int) -> tuple[dict, int]:
    try:
        plan = _plan(**meta["plan"])
        if meta["plan"] != plan or type(meta["iteration"]) is not int or meta["iteration"] != index:
            raise ValueError("inconsistent benchmark plan or iteration")
        observed = 0
        for label in ("before", "after"):
            elapsed = meta["startup_ms"][label]
            if not _number(elapsed) or elapsed == 0:
                raise ValueError("invalid startup duration")
            for phase in ("ready", "end"):
                memory = meta["memory"][f"{label}_{phase}"]
                if memory is None:
                    continue
                if (not all(_number(memory[k]) for k in ("rss_mib", "peak_mib", "commit_mib"))
                        or memory["rss_mib"] > memory["peak_mib"]
                        or type(memory["processes"]) is not int or memory["processes"] < 1
                        or type(memory["page_faults"]) is not int or memory["page_faults"] < 0):
                    raise ValueError("invalid memory sample")
                observed += 1
    except (KeyError, TypeError) as exc:
        raise ValueError("incomplete round metadata") from exc
    return plan, observed


def _expected(plan: dict):
    for i in range(plan["samples"] + 2):
        phase = "first" if i == 0 else "idle" if i > plan["samples"] else "warm"
        for dataset in DATASETS:
            for op in ("search", "catalog", "equip_filter", "detail"):
                if phase == "warm" and (
                    (op == "equip_filter" and i > plan["equip_samples"])
                    or (op == "detail" and i > plan["detail_samples"])
                ):
                    continue
                yield [i, phase, dataset, op]


def summarize(output: Path, rounds: int, round_metas: list[dict[str, Any]]) -> dict[str, Any]:
    if type(rounds) is not int or rounds < 1 or len(round_metas) != rounds:
        raise ValueError("wrong number of rounds")
    rows: list[list[Any]] = []
    observed = 0
    for index in range(rounds):
        plan, available = _metadata(round_metas[index], index)
        if plan != round_metas[0]["plan"]:
            raise ValueError("inconsistent plans across rounds")
        observed += available
        per_round = len(DATASETS) * (8 + 2 * plan["samples"] + plan["detail_samples"] + plan["equip_samples"])
        lines = (output / f"{index}.jsonl").read_text(encoding="utf-8").splitlines()
        if len(lines) != per_round:
            raise ValueError(f"incomplete round {index}")
        for line, expected in zip(lines, _expected(plan), strict=True):
            row = json.loads(line)
            if (not isinstance(row, list) or len(row) != 7 or type(row[0]) is not int or row[:4] != expected
                    or row[6] is not True or not all(_number(ms) for ms in row[4:6])):
                raise ValueError(f"invalid or unequal pair in round {index}")
            rows.append(row)

    latency: dict[str, Any] = {}
    for d, op, phase in sorted({(r[2], r[3], r[1]) for r in rows}):
        subset = [r for r in rows if r[2] == d and r[3] == op and r[1] == phase]
        stats: dict[str, Any] = {"count": len(subset), "errors": 0}
        for col, label in ((4, "before"), (5, "after")):
            times = sorted(r[col] for r in subset)
            stats[label] = {
                "p50": round(statistics.median(times), 2),
                "p95": _pct(times, 0.95),
                "max": times[-1],
            }
        before_p95 = stats["before"]["p95"]
        after_p95 = stats["after"]["p95"]
        stats["p95_delta_pct"] = (
            round((after_p95 - before_p95) / before_p95 * 100.0, 2)
            if before_p95 > 0
            else None
        )
        latency[f"{d}/{op}/{phase}"] = stats

    startup_summary = {}
    for label in ("before", "after"):
        vals = sorted(m["startup_ms"][label] for m in round_metas)
        startup_summary[label] = {
            "p50": round(statistics.median(vals), 1),
            "max": vals[-1],
            "raw": vals,
        }

    return {
        "rounds": rounds,
        "plan": plan,
        "expected_pairs": per_round * rounds,
        "equal_pairs": len(rows),
        "mismatch_pairs": 0,
        "startup_ms": startup_summary,
        "memory_by_round": [m["memory"] for m in round_metas],
        "memory_samples": {"expected": rounds * 4, "available": observed},
        "latency_ms": latency,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--samples", type=int, default=40)
    parser.add_argument("--detail-samples", type=int, default=None)
    parser.add_argument("--equip-samples", type=int, default=None)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--idle", type=float, default=15.0)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("positive rounds required")
    try:
        _plan(args.samples, args.detail_samples, args.equip_samples, args.idle)
    except ValueError as exc:
        parser.error(str(exc))
    args.output.mkdir(parents=True, exist_ok=False)
    metas = [run(args, iteration) for iteration in range(args.rounds)]
    summary = summarize(args.output, args.rounds, metas)
    (args.output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
    )
    print("equal_pairs:", summary["equal_pairs"], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
