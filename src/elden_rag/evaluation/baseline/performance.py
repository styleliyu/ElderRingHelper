import ctypes
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from math import ceil
from pathlib import Path

from .inputs import CONFIG, DATASETS, HYBRID, LOCK, BASE, bindings, digest, lf_digest, read, service, write

QUERIES = {
    "full": "名刀月隐", "alias": "月隐", "typo": "名刀月影",
    "description": "有没有减少坠落伤害的护符", "combined": "重量低于7且智力需求超过20的武器",
    "voice": "能发出声音的道具",
}


def memory() -> dict:
    if sys.platform == "linux":
        import resource

        status = Path("/proc/self/status").read_text(encoding="ascii", errors="replace")
        fields = {
            line.split(":", 1)[0]: int(line.split()[1]) * 1024
            for line in status.splitlines()
            if line.startswith(("VmRSS:", "VmHWM:"))
        }
        usage = resource.getrusage(resource.RUSAGE_SELF)
        return dict(peak=fields["VmHWM"], rss=fields["VmRSS"],
                    page_faults=usage.ru_minflt + usage.ru_majflt)
    if os.name != "nt":
        return {}
    # PROCESS_MEMORY_COUNTERS has two DWORDs followed by eight SIZE_T fields.
    class Counters(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                    ("peak", ctypes.c_size_t), ("rss", ctypes.c_size_t), ("rest", ctypes.c_size_t * 6)]

    counters = Counters()
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(-1), ctypes.byref(counters), ctypes.sizeof(counters)):
        raise ctypes.WinError()
    return dict(peak=counters.peak, rss=counters.rss, page_faults=counters.faults)


def distribution(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    return dict(n=len(values), p50=statistics.median(values), p95=sorted(values)[ceil(.95 * len(values)) - 1])


def timed(s, key: str, phase: str, query: str) -> dict:
    from elden_rag.retrieval import SearchRequest

    request = SearchRequest(query, limit_per_group=20)
    start = time.perf_counter()
    response = s.search(request)
    elapsed = (time.perf_counter() - start) * 1000
    diag = response.query_plan["diagnostics"]
    return dict(phase=phase, key=key, query=query, ms=elapsed, memory=memory(), status=response.status,
                total=response.total, profile=response.retrieval_profile, degraded=response.degraded_reason,
                ids=response.ordered_result_ids or [v.entity_id for g in response.groups for v in g.results],
                stages=diag["stage_timings_ms"], sub=diag["substage_timings_ms"])


def worker(name: str, key: str, idle: int) -> dict:
    from .probes import COMMON, SPECIFIC

    query = {**QUERIES, **COMMON, **SPECIFIC[name]}[key]
    start = time.perf_counter()
    s = service(name)
    opened = (time.perf_counter() - start) * 1000
    try:
        initial = memory()
        rows = [timed(s, key, "first", query)]
        rows.extend(timed(s, key, "repeat", query) for _ in range(5))
        if key in ("alias", "description") and idle:
            time.sleep(idle)
            rows.append(timed(s, key, "idle", query))
        return dict(name=name, key=key, open_ms=opened, initial=initial, rows=rows)
    finally:
        s.close()


def verify_inputs() -> dict:
    actual = dict(config=digest(CONFIG), hybrid=digest(HYBRID), datasets={n: bindings(n) for n in DATASETS})
    expected = read(LOCK)
    canonical = expected.pop("config_lf")
    if actual["config"] != expected["config"] and lf_digest(CONFIG) == canonical:
        expected["config"] = actual["config"]
    if os.environ.get("ELDEN_RAG_BENCHMARK_ROOT"):
        for name, binding in expected["datasets"].items():
            if actual["datasets"][name].get("rag") != binding["rag"]:
                raise ValueError("unmatched candidate build")
            prefix = f"rag/{binding['rag']}/fuzzy-index"
            meta = read(BASE / name / (prefix + ".json"))
            hashes = actual["datasets"][name]["files"]
            if (meta["build_id"] != binding["rag"] or meta["config_sha256"] != digest(CONFIG.with_name("fuzzy.toml"))
                    or meta["database_sha256"] != binding["files"][f"rag/{binding['rag']}/knowledge.sqlite3"]
                    or meta["sha256"] != hashes[prefix + ".bin"]):
                raise ValueError("unmatched fuzzy index")
            for suffix in (".bin", ".json"):
                binding["files"][prefix + suffix] = hashes[prefix + suffix]
    if actual != expected:
        raise ValueError("unmatched candidate or config")
    return actual


def start_run(out: Path) -> None:
    if subprocess.check_output(["git", "status", "--porcelain"]):
        raise ValueError("commit the candidate before measuring")
    if any(os.environ.get(key) for key in ("ELDEN_RAG_ONNX_MANIFEST", "ELDEN_RAG_VECTOR_MANIFEST",
                                            "ELDEN_RAG_ENTRY_IMAGES_ROOT", "ELDEN_RAG_DATASETS_CONFIG")):
        raise ValueError("clear external runtime overrides before measuring")
    actual = verify_inputs()
    out.mkdir(parents=True, exist_ok=False)
    write(out / "run.json", dict(inputs=actual, threads_env={k: os.environ.get(k) for k in
                                 ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")},
                                 scorer_sha256=digest(Path(__file__).with_name("scoring.py")), start=time.time(), argv=sys.argv, python=sys.version,
                                 platform=platform.platform(), cpu=platform.processor(), threads=os.cpu_count(),
                                 commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                                 lock=digest(Path("uv.lock")), cache="OS cache retained", memory=memory()))


def cold(out: Path, rounds: int, idle: int, expanded: bool = False) -> None:
    from .probes import probes

    start_run(out)
    env = dict(os.environ, PYTHONUTF8="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    samples = {}
    for i in range(rounds):
        for key in probes(DATASETS[0], expanded):
            for name in DATASETS[::1 if i % 2 == 0 else -1]:
                result = subprocess.run([sys.executable, "-m", __name__, name, key, str(idle)],
                                        check=True, capture_output=True, text=True, encoding="utf8", env=env)
                batch = json.loads(result.stdout)
                write(out / f"{name}-{key}-{i}.json", batch)
                samples.setdefault(f"{name}/open", []).append(batch["open_ms"])
                for row in batch["rows"]:
                    samples.setdefault(f"{name}/{key}/{row['phase']}", []).append(row["ms"])
    write(out / "summary.json", {k: distribution(v) for k, v in samples.items()})


if __name__ == "__main__":
    print(json.dumps(worker(sys.argv[1], sys.argv[2], int(sys.argv[3]))))
