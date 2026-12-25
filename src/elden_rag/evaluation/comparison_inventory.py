"""Audit private legacy comparison hints without turning them into identity decisions."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.baseline.inputs import read
from elden_rag.ingest.comparison_review import ComparisonReview
from elden_rag.storage.comparison_source import ComparisonSource


@dataclass(frozen=True)
class Snapshot:
    publication: Publication
    articles: frozenset[str]
    entities: frozenset[str]
    hints: dict[str, dict]
    root: Path | None = None


def _snapshot(root: Path, pub: Publication) -> Snapshot:
    with ComparisonSource.open_current(root) as repo:
        if (repo.manifest["database_sha256"] != pub.detail_sha256
                or repo.manifest["rag_baseline"]["database_sha256"] != pub.rag_sha256):
            raise ValueError("comparison source binding mismatch")
        with closing(CatalogService(repo)) as catalog:
            articles = frozenset(catalog.article_names)
        entities = frozenset(repo.entity_ids())
        hints = {}
        for entity, raw, visibility in repo.hints():
            data = json.loads(raw)["data"]
            if entity in hints or data["dataset_id"] != pub.identity.dataset:
                raise ValueError("foreign or duplicate comparison hint")
            hints[entity] = dict(peer=data["paired_dataset_id"], entity=data.get("paired_entity_id"),
                                 status=data["status"], visibility=visibility,
                                 source_sha256=sha256(raw.encode()).hexdigest(),
                                 differences=len(data.get("diff_items") or ()))
    return Snapshot(pub, articles, entities, hints, root)


def snapshots(registry: Path, original: Path) -> dict[str, Snapshot]:
    config = read(registry)
    if config["schema_version"] != 2:
        raise ValueError("a versioned registry is required")
    base = Publication.model_validate(config["base"])
    if base.identity.dataset != "eldenring":
        raise ValueError("expected original dataset")
    result = {"eldenring": _snapshot(original, base)}
    for entry in config["datasets"]:
        pub = Publication.model_validate(entry["publication"])
        if entry["id"] != pub.identity.dataset or entry["id"] in result:
            raise ValueError("duplicate or inconsistent dataset")
        result[entry["id"]] = _snapshot(registry.parent / entry["detail_root"], pub)
    return result


def inventory(stores: dict[str, Snapshot]) -> dict:
    base = stores["eldenring"]
    summary = {}
    rows = []
    for ds, target in stores.items():
        if ds == "eldenring":
            continue
        exact = target.publication.baseline == base.publication.identity
        counts = Counter()
        for entity in sorted(target.articles | target.hints.keys()):
            hint = target.hints.get(entity)
            original = hint["entity"] if hint and hint["peer"] == "eldenring" else None
            reverse = base.hints.get(original)
            reciprocal = bool(reverse and (reverse["peer"], reverse["entity"]) == (ds, entity))
            reachable = entity in target.articles and original in base.articles
            state = "candidate" if original else "unknown" if hint else "uncompared"
            counts[state] += 1
            counts["reciprocal"] += int(reciprocal)
            counts["both_in_catalog"] += int(reachable)
            rows.append(dict(dataset=ds, target=entity, original=original, status=state, reciprocal=reciprocal,
                             both_in_catalog=reachable, hint=hint))
        summary[ds] = dict(counts, exact_baseline=exact, catalog=len(target.articles),
                           visibility=Counter(h["visibility"] for h in target.hints.values()))
    return dict(purpose="private-review-only", publications=[s.publication.model_dump() for s in stores.values()],
                summary=summary, rows=rows)


def validate_review(plan: ComparisonReview, stores: dict[str, Snapshot]) -> None:
    for pub in (plan.base, *plan.mods):
        snapshot = stores.get(pub.identity.dataset)
        if snapshot is None or snapshot.publication != pub:
            raise ValueError("unbound publication")
    for link in plan.mappings:
        side = stores[link.target.owner.dataset]
        if link.original is None or link.original.entity not in stores["eldenring"].articles:
            raise ValueError("unreachable original")
        if link.status == "removed":
            if link.target.entity in side.entities:
                raise ValueError("tombstone is still present")
        elif link.target.entity not in side.articles:
            raise ValueError("unreachable target")
