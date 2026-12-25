from __future__ import annotations

import json
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn

from .inputs import CONFIG, DATASETS, HYBRID, benchmark_runtime, current, digest, read, root, service, vector_path, write
from .probes import probes
from .performance import distribution, memory, start_run


def convergence_entry(out: Path) -> dict:
    name = "convergence"
    vector = vector_path(name)
    entry = dict(id=name, label="Convergence", project_root=str(Path.cwd()), data_root=str(Path("data").resolve()),
                 rag_root=str(root(name, "rag").resolve()), detail_root=str(root(name, "detail").resolve()),
                 config_path=str(CONFIG.resolve()), hybrid_config_path=str(HYBRID.resolve()),
                 feedback_root=str((out / "feedback").resolve()), vector_manifest_path=str(vector.resolve()),
                 runtime_manifest_path=str(benchmark_runtime(read(vector))),
                 rag_build_id=current(name, "rag")["active_build_id"],
                 detail_build_id=current(name, "detail")["active_build_id"])
    return entry


def registry(out: Path) -> Path:
    entry = convergence_entry(out)
    path = out / "registry.json"
    write(path, dict(schema_version=1, datasets=[entry]))
    return path


def request(origin: str, name: str, endpoint: str, payload: dict | None = None) -> tuple[dict, float]:
    prefix = "" if name == "eldenring" else "/datasets/convergence"
    body = None if payload is None else json.dumps(payload).encode()
    req = Request(origin + prefix + "/v1/" + endpoint, data=body, headers={"Content-Type": "application/json"})
    client = build_opener(ProxyHandler({}))
    start = time.perf_counter()
    with client.open(req, timeout=60) as response:
        data = response.read()
    return json.loads(data), (time.perf_counter() - start) * 1000


def http(out: Path, browser: bool, expanded: bool, *, create_app: Callable) -> None:
    start_run(out)
    registry_path = registry(out)
    ui = Path("web/dist").resolve()
    if not (ui / "index.html").is_file():
        raise FileNotFoundError("build web/dist first")
    write(out / "web.json", {str(p.relative_to(ui)): digest(p) for p in ui.rglob("*") if p.is_file()})
    start = time.perf_counter()
    with closing(service("eldenring")) as main, socket.socket() as sock:
        app = create_app(main, output_root=root("eldenring", "rag"), detail_output_root=root("eldenring", "detail"),
                         config_path=CONFIG, ui_enabled=True, ui_dist=ui, datasets_config_path=registry_path)
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            while not server.started:
                if not thread.is_alive() or time.perf_counter() - start > 90:
                    raise RuntimeError("server failed to start")
                time.sleep(.01)
            write(out / "startup.json", dict(ms=(time.perf_counter() - start) * 1000, memory=memory()))
            builds = {n: current(n, "rag")["active_build_id"] for n in DATASETS}
            for name in DATASETS:
                diag, _ = request(origin, name, "diagnostics")
                catalog, _ = request(origin, name, "catalog", {})
                if (diag["build_id"] != builds[name] or diag["retrieval"]["retrieval_profile"] != "hybrid"
                        or diag["detail"]["build_id"] != current(name, "detail")["active_build_id"]):
                    raise ValueError("wrong dataset")
                write(out / f"{name}.json", dict(diag=diag, catalog=catalog["total"]))

            def search(job: tuple[str, str]) -> dict:
                name, key = job
                result, ms = request(origin, name, "search", {"query": probes(name, expanded)[key]})
                if result["build_id"] != builds[name]:
                    raise ValueError("cross-dataset response")
                return dict(name=name, key=key, query=probes(name, expanded)[key], ms=ms, status=result["status"], total=result["total"],
                            build=result["build_id"], degraded=result.get("degraded_reason"),
                            stages=result["query_plan"]["diagnostics"].get("stage_timings_ms"))

            jobs = [(name, key) for key in probes(DATASETS[0], expanded) for name in DATASETS]
            write(out / "warmup.json", [search(job) for job in jobs])
            for concurrency in (1, 2):
                with ThreadPoolExecutor(concurrency) as pool:
                    begin = time.perf_counter()
                    rows = list(pool.map(search, jobs * 5))
                    elapsed = time.perf_counter() - begin
                write(out / f"http-{concurrency}.json", dict(rows=rows, memory=memory(), qps=len(rows) / elapsed,
                      latency={n: distribution([r["ms"] for r in rows if r["name"] == n]) for n in DATASETS}))
            if browser:
                path = out / "browser.json"
                subprocess.run(["node", "scripts/baseline_browser.cjs", origin, str(path)], check=True, timeout=180)
                if any(row["build"] != builds[row["name"]] for row in read(path)["rows"]):
                    raise ValueError("browser build mismatch")
        finally:
            server.should_exit = True
            thread.join(timeout=20)
