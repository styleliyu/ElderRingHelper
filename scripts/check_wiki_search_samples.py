"""Preflight a private text-query batch against public dev and recorded prior use."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Literal

from elden_rag.domain.dataset import Digest, Release
from elden_rag.domain.p0 import StrictModel
from elden_rag.evaluation.atlas_release import CURRENT_ATLAS
from elden_rag.evaluation.wiki_samples import (
    FILLERS, Blocked, Source, artifact, check_permissions, pinned_manifest, review_sources, run_cli,
)
from elden_rag.ingest.mod_guide import Text
from elden_rag.ingest.review_input import parse_review
from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.query import normalize_user_query

if __package__:
    from . import evaluate_wiki_search as dev
else:
    import evaluate_wiki_search as dev


ROOT = Path(__file__).resolve().parents[1] / "artifacts/rag/wiki-search-samples"


class PriorUse(StrictModel):
    reviewer: Text
    sessions: tuple[Digest, ...]
    groups: tuple[Digest, ...]
    queries: tuple[Digest, ...]
    annotations: tuple[Digest, ...]


class Sample(StrictModel):
    session: Digest
    group: Digest
    query: str
    annotation_sha256: Digest
    binding_sha256: Digest


class Batch(StrictModel):
    format: Literal["wiki-search-samples-v1"]
    identity: Release
    prior_use: PriorUse
    sources: dict[Digest, Source]
    samples: tuple[Sample, ...]


def query_digest(query: str) -> str:
    """Compare question variants without collapsing numeric operators or decimal points."""
    text = normalize_user_query(FILLERS.sub("", query)).rstrip(" ?!。")
    text = re.sub(r" *([+<>=≤≥]) *", r"\1", text)
    if not text.isprintable() or not any(char.isalnum() for char in text):
        raise Blocked("invalid_query")
    return sha256(text.encode()).hexdigest()


def group_digest(group: str) -> str:
    key = normalize_query(FILLERS.sub("", group))
    if not key or not key.isprintable():
        raise Blocked("invalid_group")
    return sha256(key.encode()).hexdigest()


def _public_exposure() -> tuple[set[str], set[str]]:
    queries = {query_digest(q) for probes in dev.PROBES.values() for q in probes}
    groups = set()
    for suite in dev.SUITES:
        _, records = dev.load_questions(suite)
        for record in records:
            queries.add(query_digest(record["query"]))
            groups.add(group_digest(record["equivalence_group"]))
    return queries, groups


def _binding(identity: Release, sample: Sample) -> str:
    # The annotator pins this receipt against the unmodified input, not the exposure key.
    values = ["wiki-search-samples-v1", identity.game, identity.dataset, identity.release,
              sample.session, sample.group, sample.query, sample.annotation_sha256]
    return sha256(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def preflight(batch: str, pin: str | None) -> dict[str, int]:
    root, raw = pinned_manifest(ROOT, batch, pin)
    manifest = parse_review(raw, Batch, "search samples")
    if not manifest.samples:
        raise Blocked("no_samples")
    prior = manifest.prior_use
    proofs = review_sources(manifest.identity, prior.reviewer, manifest.sources, kind="player_query")
    sessions = {s.session for s in manifest.samples}
    groups = {s.group for s in manifest.samples}
    empty = sha256(b"").hexdigest()
    if empty in sessions or empty in prior.sessions:
        raise Blocked("invalid_session")
    if empty in groups or empty in prior.groups:
        raise Blocked("invalid_group")
    queries = {query_digest(s.query) for s in manifest.samples}
    labels = {s.annotation_sha256 for s in manifest.samples}
    if sessions != manifest.sources.keys():
        raise Blocked("source_mismatch")
    if len(queries) != len(manifest.samples) or len(labels) != len(manifest.samples):
        raise Blocked("duplicate_sample")
    known_queries, known_groups = _public_exposure()
    if sessions.intersection(prior.sessions):
        raise Blocked("exposed_session")
    if groups.intersection(known_groups.union(prior.groups)):
        raise Blocked("exposed_group")
    if queries.intersection(known_queries.union(prior.queries)) or labels.intersection(prior.annotations):
        raise Blocked("exposed_sample")

    all_labels = labels.union(prior.annotations)
    raw_queries = {sha256(s.query.encode()).hexdigest() for s in manifest.samples}
    inputs = queries.union(raw_queries, known_queries, prior.queries, sessions, prior.sessions,
                           groups, known_groups, prior.groups)
    if all_labels.intersection(proofs) or inputs.intersection(all_labels | proofs):
        raise Blocked("reused_artifact")
    for sample in manifest.samples:
        if sample.binding_sha256 != _binding(manifest.identity, sample):
            raise Blocked("annotation_mismatch")
    check_permissions(root, proofs)
    for label in labels:
        artifact(root, label, "labels", "annotation")
    return {"queries": len(queries), "sessions": len(sessions), "equivalence_groups": len(groups)}


def main(argv: list[str] | None = None) -> int:
    return run_cli(preflight, __doc__, argv)


if __name__ == "__main__":
    raise SystemExit(main())
