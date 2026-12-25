"""Attach source-backed equipment facts only for the configurations on the current page."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
import re
from typing import Any

from elden_rag.domain.answer import EvidenceSourceRef
from elden_rag.domain.equipment_evidence import configuration_fact
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse


def _paired(repository: Any, detail: Any, build_id: str) -> bool:
    if getattr(repository, "public_only", True) or getattr(detail, "public_only", True):
        return False
    baseline = getattr(detail, "manifest", {}).get("rag_baseline") or {}
    sha = getattr(repository, "manifest", {}).get("database_sha256")
    return bool(
        isinstance(baseline, Mapping) and sha and baseline.get("database_sha256") == sha
        and build_id == baseline.get("build_id") == repository.build_id
    )


def _pointer(source: Mapping[str, Any]) -> EvidenceSourceRef | None:
    # Pass only table and revision identifiers, never arbitrary metadata or local paths.
    fields = (source.get("source_id"), source.get("table"), source.get("record_id"))
    if not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]+", value)
               and ".." not in value for value in fields):
        return None
    revision = source.get("revision")
    if not isinstance(revision, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", revision):
        return None
    return EvidenceSourceRef(
        kind="fact", source_id=fields[0], table=fields[1], record_ids=(fields[2],), revision=revision,
    )


def _configuration_view(
    row: Mapping[str, Any], owner: str, build_id: str, raw: Sequence[Mapping[str, Any]],
) -> EvidenceView | None:
    if not raw or not all(isinstance(source, Mapping) for source in raw):
        return None
    version = raw[0].get("game_version")
    if not isinstance(version, str) or not version or any(s.get("game_version") != version for s in raw):
        return None
    pointers = []
    for source in raw:
        pointer = _pointer(source)
        if pointer is None:
            return None
        if pointer not in pointers:
            pointers.append(pointer)
    fact = configuration_fact(row, build_id=build_id, entity_id=owner, game_version=version, sources=pointers)
    if fact is None:
        return None
    return EvidenceView(
        evidence_id=fact["configuration_id"], entity_id=owner, evidence_type="stat",
        evidence_kind="structured_fact", structured_fact=fact,
        source_refs=[ref.model_dump(mode="json", exclude_none=True) for ref in pointers],
        game_version=version, strength="direct", publicly_releasable=False,
    )


def attach_configuration_evidence(response: SearchResponse, repository: Any, detail: Any) -> None:
    lookup = getattr(detail, "configuration_sources", None)
    if not callable(lookup) or not _paired(repository, detail, response.build_id):
        return
    pending: dict[str, list[tuple[ResultView, dict[str, Any]]]] = defaultdict(list)
    for group in response.groups:
        for result in group.results:
            members = {result.entity_id}
            members.update(v["entity_id"] for v in result.variants if isinstance(v.get("entity_id"), str))
            for row in result.matching_configurations:
                owner = row.get("entity_id")
                if (
                    isinstance(owner, str) and owner and owner in members
                    and not row.get("unknown") and row.get("stat_id") is None
                ):
                    pending[owner].append((result, row))
    if not pending:
        return
    records = lookup({owner: [row for _, row in items] for owner, items in pending.items()})
    for owner, items in pending.items():
        rows = records.get(owner, ())
        if len(rows) != len(items):
            continue
        for (result, row), sources in zip(items, rows, strict=True):
            evidence = _configuration_view(row, owner, response.build_id, sources)
            if evidence is None or any(prev.evidence_id == evidence.evidence_id for prev in result.evidence):
                continue
            result.evidence.append(evidence)
            for source in evidence.source_refs:
                if source not in result.source_refs:
                    result.source_refs.append(source)
