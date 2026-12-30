"""Coordinate the offline projection of the reviewed standard-mode dataset."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager, ExitStack
from hashlib import sha256
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.evaluation.baseline.inputs import digest, read, vector_path
from elden_rag.evaluation.build.derived import PROJECT_ROOT, build_vector_index, prepare_fuzzy
from elden_rag.ingest.review_input import load_review_json
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.ingest.tht_snapshot import inject_mechanics_into_snapshot, load_standard_snapshot
from elden_rag.storage.overlay import file_identity, open_standard_store_ro
from elden_rag.storage.snapshot_writer import write_snapshot_pair


def _source_state(db: sqlite3.Connection) -> tuple[int, bool, dict[str, tuple[Path | None, int]]]:
    # data_version observes other connections (including WAL commits), while
    # total_changes observes the caller's own writes, even before a commit.
    with closing(db.cursor()) as cursor:
        cursor.row_factory = None
        files = {name: Path(path) if path else None
                 for _, name, path in cursor.execute("PRAGMA database_list") if name in ("main", "base")}
        versions = {name: (path, cursor.execute(f"PRAGMA {name}.data_version").fetchone()[0])
                    for name, path in files.items()}
    return db.total_changes, db.in_transaction, versions


@contextmanager
def _transaction_marker(db: sqlite3.Connection | None) -> Iterator[None]:
    """An outer ROLLBACK TO invalidates nested savepoints but not total_changes."""
    if db is None or not db.in_transaction:
        yield
        return
    marker = "projection_" + uuid4().hex
    db.execute(f"SAVEPOINT {marker}")
    try:
        yield
    except BaseException as exc:
        try:
            db.execute(f"RELEASE {marker}")
        except sqlite3.Error as cleanup:
            exc.add_note(f"projection transaction marker unavailable: {cleanup}")
        raise
    else:
        try:
            db.execute(f"RELEASE {marker}")
        except sqlite3.Error as exc:
            raise ValueError("projection input changed during build") from exc


def project_tht_from_standard(
    *,
    standard_store_path: Path | None = None,
    standard_db: sqlite3.Connection | None = None,
    review_manifest_path: Path,
    output_dir: Path,
    release_version: str = THT_RELEASE_VERSION,
    prepare_serving: bool = True,
    build_vectors: bool = True,
    extra_build_salt: str = "",
    mechanics_declarations_path: Path | None = None,
) -> dict[str, Any]:
    """Project verified standard store + Stage-3 review manifest into rag/detail (+ serving & vectors)."""
    store = standard_store_path if standard_db is None else None
    identities = {path: file_identity(path) for path in (review_manifest_path, store) if path is not None}
    borrowed = _source_state(standard_db) if standard_db is not None else None
    if borrowed is not None:
        main = borrowed[2]["main"][0]
        if standard_store_path is not None and (main is None or not main.samefile(standard_store_path)):
            raise ValueError("standard_store_path does not match the borrowed standard_db")
        for path, _ in borrowed[2].values():
            if path is not None:
                identities[path] = file_identity(path)
    absent = None
    if mechanics_declarations_path is not None:
        claims = mechanics_declarations_path.with_name("tutorial-claims.jsonl")
        # The first missing optional file determines which inputs are consumed.
        for path in (mechanics_declarations_path, claims, claims.with_name("manifest.json")):
            if not path.is_file():
                absent = path
                break
            identities[path] = file_identity(path)

    def check_inputs() -> None:
        if ((absent is not None and absent.is_file())
                or (standard_db is not None and _source_state(standard_db) != borrowed)
                or any(file_identity(path) != original for path, original in identities.items())):
            raise ValueError("projection input changed during build")

    with ExitStack() as pending:
        pending.enter_context(_transaction_marker(standard_db))
        review_bytes = review_manifest_path.read_bytes()
        review_sha = sha256(review_bytes).hexdigest()
        review_manifest = load_review_json(review_bytes)
        del review_bytes
        with ExitStack() as inputs:
            db = standard_db
            if store is not None:
                db = inputs.enter_context(closing(open_standard_store_ro(store)))
                for _, schema, filename in db.execute("PRAGMA database_list"):
                    if schema == "base" and filename:
                        baseline = Path(filename)
                        identities[baseline] = file_identity(baseline)
            snapshot = load_standard_snapshot(standard_store_path, review_manifest, release_version, standard_db=db)
        del review_manifest
        mechanics_sha, mechanics_count = inject_mechanics_into_snapshot(
            snapshot, mechanics_declarations_path, release_version
        )

        store_sha = digest(store) if store is not None else None
        check_inputs()
        counts = {
            "entities": len(snapshot["entities"]),
            "primary_entities": sum(1 for e in snapshot["entities"] if e["identity_primary"] == 1),
            "stats": len(snapshot["stats_rows"]),
            "detail_records": len(snapshot["detail_records"]),
            "weapon_skill_relations": len(snapshot["wsr_rows"]),
            "acquisitions": len(snapshot["acquisitions"]),
            "recipes": len(snapshot["recipes"]),
            "recipe_ingredients": len(snapshot["recipe_ingredients"]),
            "drops": len(snapshot["drops"]),
            "enrichments": len(snapshot["enrichments"]),
            "mechanics": mechanics_count,
        }
        vector_info = None

        def prepare(staged: Path) -> None:
            nonlocal vector_info
            # Both SQLite stores are complete. Release our private materialization
            # before the search, catalog or vector builders allocate their indexes.
            snapshot.clear()
            rag = staged / "rag"
            if prepare_serving:
                prepare_search(rag)
                prepare_fuzzy(rag, PROJECT_ROOT / "config/rag/fuzzy.toml")
                prepare_catalog(staged / "detail", detail=True)
            if build_vectors:
                vector_info = build_vector_index(rag, release_version, DATASET_ID,
                                                 read(vector_path("eldenring")), max_workers=8)
                relative = Path(vector_info["vector_manifest_path"]).resolve().relative_to(rag.resolve())
                vector_info["vector_manifest_path"] = (output_dir.resolve() / "rag" / relative).as_posix()
            check_inputs()
            # Check after both staged stores are built, before either is moved.
            pending.close()

        rag_pointer, detail_pointer = write_snapshot_pair(
            output_dir, snapshot=snapshot, dataset_id=DATASET_ID, release_version=release_version,
            category_label="重回巅峰词条", chunk_version="tht-chunk-v1",
            data_version=f"sha256:{store_sha}" if store_sha else None,
            bindings={"standard_store_sha256": store_sha, "review_manifest_sha256": review_sha,
                      "mechanics_declarations_sha256": mechanics_sha, "salt": extra_build_salt},
            prepare_staged=prepare,
        )

    return {
        "dataset_id": DATASET_ID,
        "release_version": release_version,
        "rag": rag_pointer,
        "detail": detail_pointer,
        "counts": counts,
        "vectors": vector_info,
    }
