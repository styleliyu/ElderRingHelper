"""Build a new, pinned comparison projection from explicit review decisions."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from elden_rag.domain.comparison import ComparisonManifest
from elden_rag.domain.dataset import Address, Fact, Mapping
from elden_rag.evaluation.baseline.inputs import digest
from elden_rag.evaluation.comparison_inventory import Snapshot, validate_review
from elden_rag.ingest.comparison_review import ComparisonReview
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.review_input import parse_review


def _write_database(plan: ComparisonReview, path: Path) -> None:
    facts: dict[Address, list[Fact]] = defaultdict(list)
    for fact in plan.facts:
        facts[fact.address].append(fact)
    with create_store(path) as db:
        base = Writer(db, plan.base)
        mods = {m.identity: Writer(db, m) for m in plan.mods}
        written: set[Address] = set()
        for link in plan.mappings:
            original = link.original
            assert original is not None
            if original not in written:
                base.comparison_endpoint(original.entity)
                base.resolve(Mapping(target=original, status="unknown"), facts[original], [], [])
                written.add(original)
            mod = mods[link.target.owner]
            if link.target in written:
                mod.map(link)
            else:
                mod.comparison_endpoint(link.target.entity, removed=link.status == "removed")
                mod.resolve(link, facts[link.target], [], [])
                written.add(link.target)


def build_comparisons(
    source: Path, root: Path, *, approved_review: str, stores: dict[str, Snapshot],
) -> tuple[str, int]:
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != approved_review:
        raise ValueError("review approval does not match input")
    plan = parse_review(raw, ComparisonReview, "review")
    validate_review(plan, stores)
    root.mkdir(parents=True, exist_ok=False)
    database = root / "comparisons.sqlite3"
    _write_database(plan, database)
    manifest = ComparisonManifest(
        schema_version=1, base=plan.base, mods=plan.mods, slots=plan.slots,
        review_sha256=approved_review, database_sha256=digest(database),
    )
    output = root / "manifest.json"
    with output.open("x", encoding="utf-8") as stream:
        stream.write(manifest.model_dump_json(indent=2))
    return digest(output), len(plan.mappings)
