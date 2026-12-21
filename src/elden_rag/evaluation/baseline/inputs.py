from __future__ import annotations

import hashlib
import json
import sqlite3
import os
from pathlib import Path

BASE = Path(os.environ.get("ELDEN_RAG_BENCHMARK_ROOT", "artifacts/rag/v0.2.6-candidate"))
LOCK = Path("evals/v0.2.8/inputs.json")
DATASETS = ("eldenring", "convergence")
CONFIG = Path("config/rag/local-full.toml")
HYBRID = Path("config/rag/hybrid-serving.toml")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def lf_digest(path: Path) -> str:
    """Git normalizes text to LF. Keep the actual file hash in each run too."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def write(path: Path, value: object) -> None:
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def root(name: str, kind: str) -> Path:
    return BASE / name / kind


def current(name: str, kind: str) -> dict:
    return read(root(name, kind) / "current-manifest.json")


def database(name: str) -> sqlite3.Connection:
    path = root(name, "rag") / current(name, "rag")["database_path"]
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def vector_path(name: str) -> Path:
    return root(name, "rag") / current(name, "rag")["active_build_id"] / "hybrid/vector-manifest.json"


def benchmark_runtime(vector: dict) -> Path:
    return Path(os.environ.get("ELDEN_RAG_BENCHMARK_ONNX", vector["selection"]["runtime_manifest_path"]))


def bindings(name: str) -> dict:
    rag, detail = (current(name, k) for k in ("rag", "detail"))
    vector = read(vector_path(name))
    for kind, pointer in (("rag", rag), ("detail", detail)):
        path = root(name, kind)
        manifest = read(path / pointer["build_manifest_path"])
        if (manifest["build_id"] != pointer["active_build_id"]
                or manifest["database_sha256"] != pointer["database_sha256"]
                or digest(path / pointer["database_path"]) != pointer["database_sha256"]):
            raise ValueError(f"{name}/{kind} database mismatch")
    for source in (detail["rag_baseline"], vector):
        if (source["build_id"], source["database_sha256"]) != (rag["active_build_id"], rag["database_sha256"]):
            raise ValueError(f"{name} source mismatch")
    runtime = benchmark_runtime(vector)
    return dict(rag=rag["active_build_id"], detail=detail["active_build_id"],
                version=detail["options"]["detail_game_version"], points=vector["point_count"],
                model=vector["candidate"], runtime=digest(runtime),
                files={p.relative_to(BASE / name).as_posix(): digest(p)
                       for p in sorted((BASE / name).rglob("*")) if p.is_file()})


def inventory(db: sqlite3.Connection, name: str) -> dict:
    def count(sql: str) -> int:
        return db.execute(sql).fetchone()[0]

    sources = dict(db.execute("SELECT json_extract(value,'$.dataset'),count(*) "
                              "FROM chunks,json_each(sources_json) GROUP BY 1"))
    if not sources or (set(sources) != {"convergence"} if name == "convergence" else "convergence" in sources):
        raise ValueError("dataset provenance mismatch")
    return dict(
        sources=sources, entities=count("SELECT count(*) FROM entities"),
        chunks=count("SELECT count(*) FROM chunks"),
        english_names=count("SELECT count(*) FROM entities WHERE trim(name_en) != ''"),
        acquisition=count("SELECT count(DISTINCT entity_id) FROM acquisitions"),
        repeated_names=count("SELECT count(*) FROM (SELECT name_zh FROM entities GROUP BY 1 HAVING count(*)>1)"),
        orphan_links=count("SELECT count(*) FROM chunk_entities l LEFT JOIN entities e USING(entity_id) "
                           "LEFT JOIN chunks c USING(chunk_id) WHERE e.entity_id IS NULL OR c.chunk_id IS NULL"),
        disk_bytes=sum(p.stat().st_size for p in (BASE / name).rglob("*") if p.is_file()),
    )


def service(name: str, hybrid: bool = True):
    from elden_rag.application import SearchService

    instance = SearchService.open(output_root=root(name, "rag"), detail_output_root=root(name, "detail"),
                                  config_path=CONFIG, data_root="data", detailed_timing=True,
                                  hybrid_enabled=None if hybrid else False,
                                  runtime_manifest_path=os.environ.get("ELDEN_RAG_BENCHMARK_ONNX") if hybrid else None,
                                  vector_manifest_path=vector_path(name) if hybrid else None)
    if instance.repository.build_id != current(name, "rag")["active_build_id"] or (
            hybrid and instance.vector_retriever is None) or instance.quest_projection_repository is None:
        instance.close()
        raise ValueError("incomplete runtime")
    return instance
