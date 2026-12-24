"""Build a private, non-activated standard store from the locked legacy projections."""
from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import sys

from elden_rag.domain.dataset import Publication, Release
from elden_rag.evaluation.baseline.inputs import DATASETS, current, digest, root, write
from elden_rag.evaluation.baseline.performance import verify_inputs
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.standard_equipment import import_routes, import_skills, import_stats
from elden_rag.ingest.standard_quests import guide, import_quests
from elden_rag.ingest.standard_links import import_links


def migrate(out: Path) -> None:
    if not out.resolve().is_relative_to(Path("artifacts/rag").resolve()):
        raise ValueError("use an isolated artifacts/rag directory")
    verify_inputs()
    out.mkdir(parents=True, exist_ok=False)
    target = out / "standard.sqlite3"
    counts = {}
    with ExitStack() as stack, create_store(target) as db:
        adapters = {}
        sources = {}
        for name in DATASETS:
            detail = current(name, "detail")
            path = root(name, "detail") / detail["database_path"]
            source = stack.enter_context(closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)))
            source.row_factory = sqlite3.Row
            sources[name] = source
            release = Release(game="eldenring", dataset=name, release=detail["options"]["detail_game_version"])
            w = Writer(db, Publication(identity=release, scope="excerpt", languages=("zh-CN", "en"), label_en=name,
                                       rag_sha256=current(name, "rag")["database_sha256"], detail_sha256=digest(path)))
            adapters[name] = w
            w.import_entities(source)
            import_links(w, source)
            import_stats(w, source)
            import_skills(w, source)
            import_routes(w, source)
            supplemented = import_quests(w, source)
            write(out / f"{name}-supplemented.json", supplemented)
            if source.execute("SELECT 1 FROM questlines LIMIT 1").fetchone():
                guide(db, w.key, out / name)
        for name, other in zip(DATASETS, reversed(DATASETS)):
            for row in sources[name].execute("SELECT * FROM entry_enrichments WHERE kind='dataset_diff'"):
                adapters[name].comparison(row, adapters[other].pub.identity)
        for row in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')"):
            counts[row[0]] = db.execute(f'SELECT count(*) FROM "{row[0]}"').fetchone()[0]
        counts["multiple_targets"] = db.execute(
            "SELECT count(*) FROM (SELECT original FROM correspondences GROUP BY base_release,original HAVING count(*)>1)"
        ).fetchone()[0]
    write(out / "verified.json", dict(sha256=digest(target), counts=counts))
    print(counts)


if __name__ == "__main__":
    migrate(Path(sys.argv[1]))
