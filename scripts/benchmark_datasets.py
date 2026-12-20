"""Compare independent ASGI application starts with two and three mounted databases."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from fastapi.testclient import TestClient

from compare_search_responses import business
from elden_rag.evaluation.baseline.http import registry
from elden_rag.evaluation.baseline.inputs import CONFIG, DATASETS, current, read, root, service, write
from elden_rag.evaluation.baseline.performance import QUERIES, distribution, memory, start_run
from elden_rag.evaluation.baseline.suite import fingerprint
from elden_rag.interfaces.api import create_app


def publication(name: str) -> dict:
    return dict(identity=dict(game="eldenring", dataset=name, release=current(name, "detail")["options"]["detail_game_version"]),
                scope="excerpt", languages=["zh-CN", "en"],
                label_en="Base Game" if name == "eldenring" else "Convergence Mod",
                rag_sha256=current(name, "rag")["database_sha256"],
                detail_sha256=current(name, "detail")["database_sha256"])


def registration(out: Path, sample: Path | None) -> Path:
    entry = read(registry(out))["datasets"][0]
    entry.update(publication=publication("convergence"))
    entries = [entry]
    if sample:
        rag = read(sample / "rag/current-manifest.json")["active_build_id"]
        entries.append(dict(entry, id="sample", label="样例", publication=read(sample / "publication.json"),
                            data_root=str(sample.resolve()), feedback_root=str((out / "sample-feedback").resolve()),
                            rag_root=str((sample / "rag").resolve()), detail_root=str((sample / "detail").resolve()),
                            rag_build_id=rag, detail_build_id=read(sample / "detail/current-manifest.json")["active_build_id"],
                            vector_manifest_path=str((sample / "rag" / rag / "hybrid/vector-manifest.json").resolve())))
    path = out / "v2.json"
    write(path, dict(schema_version=2, base=publication("eldenring"), datasets=entries))
    return path


def check(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def run(out: Path, sample: Path | None) -> None:
    out.mkdir()
    path = registration(out, sample)
    entries = read(path)["datasets"]
    builds = {"eldenring": current("eldenring", "rag")["active_build_id"],
              **{e["id"]: e["rag_build_id"] for e in entries}}
    before = memory()
    start = perf_counter()
    with closing(service("eldenring")) as main:
        app = create_app(main, output_root=root("eldenring", "rag"), detail_output_root=root("eldenring", "detail"),
                         config_path=CONFIG, ui_enabled=False, ui_default_entry=False, datasets_config_path=path)
        with TestClient(app, base_url="https://testserver") as client:
            startup = (perf_counter() - start) * 1000
            loaded = memory()
            choices = client.get("/v1/datasets").json()["datasets"]
            check([c["id"] for c in choices] == list(builds), "unexpected registry")
            check(all(all(c["capabilities"].values()) for c in choices), "missing capability")
            prefixes = {c["id"]: c["api_prefix"] + "/v1/" for c in choices}

            def search(job: tuple[str, str]) -> dict:
                name, query = job
                begin = perf_counter()
                response = client.post(prefixes[name] + "search", json={"query": query})
                elapsed = (perf_counter() - begin) * 1000
                response.raise_for_status()
                result = response.json()
                check(response.headers["x-elden-dataset"] == name and result["build_id"] == builds[name],
                      "wrong dataset")
                check(not result.get("degraded_reason"), "degraded retrieval")
                ids = [r["entity_id"] for group in result["groups"] for r in group["results"]]
                if name == "sample" and query in ("雾港试验剑0000", "Mistport Blade 0000"):
                    check(ids[:1] == ["er:weapon:sample-0"], f"sample miss: {ids[:2]}")
                if name != "sample":
                    check(not any("weapon:sample-" in eid for eid in ids), "leaked synthetic ID")
                data = business(result)
                cache = (data["query_plan"]["diagnostics"].get("evidence_hydration") or {}).get("diagnostics") or {}
                for counter in ("cache_misses", "cache_hits", "rows_read", "evidence_batch_calls",
                                "prefetched_evidence_count"):
                    cache.pop(counter, None)
                return dict(name=name, query=query, ms=elapsed, response=fingerprint(data))

            first = [search((n, "雾港试验剑0000" if n == "sample" else "名刀月隐")) for n in builds]
            first.append(search(("eldenring", "名刀月隐")))
            check(first[0]["response"] == first[-1]["response"], "return to base changed results")
            if sample:
                prefix = prefixes["sample"]
                catalog = client.post(prefix + "catalog", json={}).json()
                check(catalog["total"] == len(read(sample / "records.json")), "incomplete sample catalog")
                detail = client.get(prefix + "entries/er:weapon:sample-0/detail")
                detail.raise_for_status()
                check(detail.json()["entry"]["entity_id"] == "er:weapon:sample-0", "wrong detail")
            else:
                check(client.get("/datasets/sample/v1/health").status_code == 404, "sample still mounted")
            jobs = [(n, q) for q in [*QUERIES.values(), "Moonveil", "雾港试验剑0000"] for n in DATASETS]
            if sample:
                jobs += [("sample", q) for q in ("雾港试验剑0000", "Mistport Blade 0000", "名刀月隐", "试验台")]
            warm = [search(job) for job in jobs]
            batches = {}
            for workers in (1, 2):
                with ThreadPoolExecutor(workers) as pool:
                    started = perf_counter()
                    rows = list(pool.map(search, jobs * 5))
                    duration = perf_counter() - started
                check([r["response"] for r in rows] == [r["response"] for r in warm] * 5, "unstable response")
                batches[str(workers)] = dict(rows=rows, qps=len(rows)/duration, memory=memory())
            write(out / "result.json", dict(startup=startup, before=before, loaded=loaded, first=first,
                                            warm=warm, batches=batches, end=memory()))


def summarize(out: Path, rounds: int) -> dict:
    results = {}
    reference = None
    for k in (2, 3):
        runs = [read(out / f"{k}-{i}/result.json") for i in range(rounds)]
        for result in runs:
            old = [r["response"] for r in result["warm"] if r["name"] in DATASETS]
            reference = reference or old
            check(reference == old, "old dataset responses changed")
        results[k] = dict(startup_ms=distribution([r["startup"] for r in runs]),
                          peak_mib=round(max(r["end"]["peak"] for r in runs)/2**20, 1),
                          loads_mib=[round(r["loaded"]["rss"]/2**20, 1) for r in runs],
                          faults=[r["end"]["page_faults"]-r["before"]["page_faults"] for r in runs],
                          first_ms=[[round(v["ms"], 1) for v in r["first"]] for r in runs],
                          latency_ms={w: {n: distribution([v["ms"] for r in runs for v in r["batches"][w]["rows"]
                                                        if v["name"] == n]) for n in (*DATASETS, "sample")}
                                      for w in ("1", "2")})
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--sample", type=Path)
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    if args.worker:
        run(args.out, args.sample)
    else:
        if not args.sample:
            parser.error("--sample required")
        start_run(args.out)
        for i, order in enumerate(((2, 3), (3, 2), (2, 3), (3, 2))):
            for k in order:
                subprocess.run([sys.executable, __file__, str(args.out / f"{k}-{i}"), "--worker",
                                *(["--sample", str(args.sample)] if k == 3 else [])], check=True)
        write(args.out / "summary.json", summarize(args.out, 4))
