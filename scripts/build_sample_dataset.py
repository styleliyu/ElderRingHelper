"""Generate a local, offline-only third corpus from invented bilingual records."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.domain.dataset import Address, Evidence, Fact, Mapping, Release, ReleaseSpec, Slot
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.evaluation.baseline.inputs import digest, read, vector_path, write
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.vector_store import P22NumpyVectorIndexBuilder
from prepare_fuzzy_index import prepare as prepare_fuzzy

SCHEMAS = Path("src/elden_rag/storage")



def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def records(count: int) -> list[dict]:
    return [dict(id=f"er:weapon:sample-{i}", zh=f"雾港试验剑{i:04}", en=f"Mistport Blade {i:04}")
            for i in range(count)]


def normalize(w: Writer, rows: list[dict]) -> list[dict]:
    owner = w.pub.identity
    slot = Slot(field="weight", form="base", affinity="plain", level=0, context="shared", unit="weight")
    for i, row in enumerate(rows):
        eid, zh, en = row["id"], row["zh"], row["en"]
        source = dict(dataset="sample", source_id=f"sample-{i}", kind="fact", file="records.json",
                      path="records.json", revision=owner.release, record_ids=[eid], license="local-only",
                      usage_restrictions="evaluation", url="https://example.invalid/sample",
                      repository_url=None, table=None)
        w.entity(dict(entity_id=eid, game_id=str(i), entity_type="weapon", subcategory="weapon",
                      identity_id=eid, form_id="base", identity_primary=1, is_dlc=0, verification_status="synthetic",
                      description=f"{zh}，用于雾港第{i}号试验台。", name_zh=zh, name_en=en,
                      name_zh_normalized=zh, name_en_normalized=en.lower(), source_refs_json=json.dumps([source])))
        address = Address(owner=owner, entity=eid)
        evidence = Evidence(owner=owner, source=source["source_id"], revision=owner.release, locator=eid,
                            license=source["license"], uses=("local",), reviewed=True)
        fact = Fact(address=address, slot=slot, state="known", value=i % 20, evidence=evidence)
        w.resolve(Mapping(target=address, status="unknown"), [fact], [], [])
    result = [dict(r) for r in w.db.execute("""
        SELECT e.id,e.game_id,zh.value zh,en.value en,e.description,s.metadata,f.value weight
        FROM entities e JOIN names zh ON (zh.release,zh.entity)=(e.release,e.id) AND zh.language='zh'
        JOIN names en ON (en.release,en.entity)=(e.release,e.id) AND en.language='en'
        JOIN evidence_sources b ON (b.release,b.bundle)=(e.release,e.proof)
        JOIN sources s ON (s.release,s.digest)=(e.release,b.source)
        JOIN resolved_fields f ON (f.release,f.entity)=(e.release,e.id)
        WHERE e.release=? AND json_extract(f.slot,'$.field')='weight' ORDER BY CAST(e.game_id AS INTEGER)
    """, (w.key,))]
    if len(result) != len(rows):
        raise ValueError("incomplete sample projection")
    return result


def populate(db: sqlite3.Connection, build: str, rows: list[dict], owner: Release) -> None:
    for row in rows:
        eid, zh, en = row["id"], row["zh"], row["en"]
        source = json.loads(row["metadata"])
        refs = json.dumps([source])
        i = row["game_id"]
        text = row["description"]
        chunk = f"sample:chunk:{i}"
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (eid, build, source["source_id"], "fact", source["path"], "sample", source["file"],
                    source["license"], None, owner.release, None, owner.release, "evaluation",
                    json.dumps([eid]), None, source["url"]))
        db.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (eid, build, i, "weapon", "weapon", zh, en, zh, en.lower(), eid, "base", 1,
                    0, text, "synthetic", refs))
        db.execute("INSERT INTO stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   ("stat:" + sha(eid)[:32], build, eid, owner.release, "shared", None, None, None,
                    float(row["weight"]), None, None, None, 0, "plain", refs))
        for tag, name in (("name_zh", zh), ("name_en", en)):
            db.execute("INSERT INTO aliases VALUES (?,?,?,?,?,?)",
                       (f"{eid}:{tag}", build, eid, name, name.lower(), tag))
        values = (chunk, build, f"sample:evidence:{i}", "item_description", "item", "weapon",
                  zh, text, "zh-CN", json.dumps([eid]), json.dumps([dict(document_id=eid, start=0, end=len(text))]),
                  "[]", 0, 1, None, None, json.dumps([eid]), "original_text", "direct", refs,
                  owner.release, owner.release, "sample-1", sha(text), 0, 0)
        db.execute("INSERT INTO chunks VALUES (" + ",".join("?" for _ in values) + ")", values)
        db.execute("INSERT INTO chunk_entities VALUES (?,?,?,?,?,?)", (build, chunk, eid, "direct", zh, 1))
    db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild')")


def projection(out: Path, rows: list[dict], owner: Release, rag: dict | None = None) -> dict:
    schema = SCHEMAS / ("schema_v2.sql" if rag else "schema.sql")
    version = 2 if rag else 1
    payload = dict(records=digest(out / "records.json"), normalized=sha(json.dumps(rows)),
                   schema=digest(schema), generator=digest(Path(__file__)),
                   release=owner.model_dump(), rag=rag)
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    build = ("p5-" if rag else "p1-") + sha(serialized)[:16]
    folder = out / ("detail" if rag else "rag")
    path = folder / build / "knowledge.sqlite3"
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(schema.read_text(encoding="utf8"))
        db.execute("INSERT INTO build_manifest VALUES (?,?,?,?)", (build, version, sha(serialized), serialized))
        populate(db, build, rows, owner)
    pointer = dict(active_build_id=build, schema_version=version, database_sha256=digest(path),
                   database_path=path.relative_to(folder).as_posix(), manifest_sha256=sha(serialized))
    if rag:
        pointer.update(rag_baseline=dict(build_id=rag["active_build_id"], database_sha256=rag["database_sha256"]),
                       options=dict(detail_game_version=owner.release))
    write(folder / "current-manifest.json", pointer)
    return pointer


def vectors(out: Path, owner: Release) -> None:
    settings = read(vector_path("eldenring"))
    candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
    protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
    runtime = Path(settings["selection"]["runtime_manifest_path"])
    encoder = OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=runtime)
    with ReadOnlyRepository.open_current(out / "rag") as repo:
        chunks = sorted(repo.iter_chunks(), key=lambda c: c["chunk_id"])
        matrix = encoder.encode([protocol.document_text(c) for c in chunks], batch_size=16)
        target = repo.database_path.parent / "hybrid"
        P22NumpyVectorIndexBuilder(
            vectors_path=target / "vectors.npy", sidecar_path=target / "sidecar.json",
            manifest_path=target / "vector-manifest.json", plan_id=owner.release, build_id=repo.build_id,
            chunk_schema_sha256=settings["chunk_schema_sha256"], candidate=candidate, protocol=protocol,
            query_instruction_mode="plain", vector_top_k=200, database_sha256=repo.manifest["database_sha256"],
            selection=dict(dataset_id="sample", runtime_manifest_path=str(runtime)),
        ).build(chunks, matrix, entities={e["entity_id"]: e for e in repo.iter_entities()},
                stats_by_entity={e["entity_id"]: ["shared"] for e in repo.iter_entities()})


def build(out: Path, count: int) -> None:
    if count < 1 or not out.resolve().is_relative_to(Path("artifacts/rag").resolve()):
        raise ValueError("use a new evaluation directory under artifacts/rag and a positive count")
    out.mkdir(parents=True, exist_ok=False)
    owner = Release(game="eldenring", dataset="sample", release=f"sample-standard-1-{count}")
    rows = records(count)
    write(out / "records.json", rows)
    with create_store(out / "standard.sqlite3") as db:
        writer = Writer(db, ReleaseSpec(identity=owner, scope="excerpt", languages=("zh-CN", "en"), label_en="Sample"))
        normalized = normalize(writer, read(out / "records.json"))
        rag = projection(out, normalized, owner)
        detail = projection(out, normalized, owner, rag)
        pub = writer.bind(rag["database_sha256"], detail["database_sha256"])
    prepare_search(out / "rag")
    prepare_fuzzy(out / "rag", Path("config/rag/fuzzy.toml"))
    prepare_catalog(out / "detail", detail=True)
    vectors(out, owner)
    write(out / "publication.json", pub.model_dump())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--count", type=int, default=2048)
    args = parser.parse_args()
    build(args.output, args.count)
