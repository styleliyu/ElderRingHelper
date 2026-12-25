"""Attach source-backed equipment facts only for the configurations on the current page."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
import re
from typing import Any

from elden_rag.domain.answer import EvidenceSourceRef
from elden_rag.domain.equipment_evidence import configuration_fact
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse
from elden_rag.domain.weapon_scaling import scaling_pointer
from elden_rag.storage.equipment_inheritance import InheritedConfiguration


def _paired(repository: Any, detail: Any, build_id: str) -> bool:
    if getattr(repository, "public_only", True) or getattr(detail, "public_only", True):
        return False
    baseline = getattr(detail, "manifest", {}).get("rag_baseline") or {}
    sha = getattr(repository, "manifest", {}).get("database_sha256")
    return bool(
        isinstance(baseline, Mapping) and sha and baseline.get("database_sha256") == sha
        and build_id == baseline.get("build_id") == repository.build_id
    )


def _pointer(source: Mapping[str, Any], dataset: str | None = None) -> EvidenceSourceRef | None:
    # Pass only table and revision identifiers, never arbitrary metadata or local paths.
    fields = (source.get("source_id"), source.get("table"), source.get("record_id"))
    if not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]+", value)
               and ".." not in value for value in fields):
        return None
    revision = source.get("revision")
    if not isinstance(revision, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", revision):
        return None
    return EvidenceSourceRef(
        kind="fact", source_id=fields[0], table=fields[1], record_ids=(fields[2],), revision=revision, dataset=dataset,
    )


def _matches_dataset(response: SearchResponse, dataset: str | None) -> bool:
    scopes = (response.request, response.query_plan, response.query_plan.get("diagnostics"))
    return bool(dataset) and all(scope.get("dataset_id") in (None, dataset)
                                 for scope in scopes if isinstance(scope, Mapping))


def _matches_mount(
    origin: InheritedConfiguration, row: Mapping[str, Any], owner: str,
    repository: Any, detail: Any, response: SearchResponse,
) -> bool:
    rag = repository.manifest.get("overlay_base")
    base = detail.manifest.get("overlay_base")
    options = detail.manifest.get("options")
    if not isinstance(rag, Mapping) or not isinstance(base, Mapping) or not isinstance(options, Mapping):
        return False
    release = base.get("release")
    return bool(
        isinstance(release, Mapping) and release == rag.get("release")
        and base.get("baseline_manifest_sha256")
        and base["baseline_manifest_sha256"] == rag.get("baseline_manifest_sha256")
        and release.get("dataset") == origin.base_dataset and release.get("release") == origin.base_version
        and base.get("build_id") == origin.base_build and detail.build_id == origin.build_id
        and options.get("detail_game_version") == origin.version and origin.owner == owner
        and (origin.context, origin.affinity, origin.level)
        == (row.get("context"), row.get("affinity"), row.get("upgrade_level"))
        and _matches_dataset(response, origin.dataset)
    )


def _configuration_view(
    row: Mapping[str, Any], owner: str, raw: Sequence[Mapping[str, Any]],
    repository: Any, detail: Any, response: SearchResponse,
) -> EvidenceView | None:
    if not raw or not all(isinstance(source, Mapping) and "inherited_from" not in source for source in raw):
        return None
    version = raw[0].get("game_version")
    if not isinstance(version, str) or not version or any(s.get("game_version") != version for s in raw):
        return None
    origin = raw[0].get("_inheritance")
    if any(source.get("_inheritance") != origin for source in raw):
        return None
    dataset = None
    if origin is not None:
        if (not isinstance(origin, InheritedConfiguration) or origin.base_version != version
                or not _matches_mount(origin, row, owner, repository, detail, response)):
            return None
        # The fact is effective in the selected Mod. Its source rows belong
        # to the pinned baseline and retain their own identity and version.
        version, dataset = origin.version, origin.base_dataset
    options = detail.manifest.get("options")
    if isinstance(options, Mapping) and options.get("detail_game_version") != version:
        return None
    menu = scaling_pointer(row)
    if menu is not None:
        if not _matches_dataset(response, menu.dataset) or (origin and menu.dataset != origin.dataset):
            return None
        if origin is None:
            dataset = menu.dataset
    pointers = []
    for source in raw:
        pointer = _pointer(source, dataset)
        if pointer is None:
            return None
        if pointer not in pointers:
            pointers.append(pointer)
    if menu is not None:
        pointers.append(menu)
    fact = configuration_fact(
        row, build_id=response.build_id, entity_id=owner, game_version=version, sources=pointers,
        inherited_from=origin.origin() if origin is not None else None,
    )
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
            evidence = _configuration_view(row, owner, sources, repository, detail, response)
            if evidence is None or any(prev.evidence_id == evidence.evidence_id for prev in result.evidence):
                continue
            result.evidence.append(evidence)
            for source in evidence.source_refs:
                if source not in result.source_refs:
                    result.source_refs.append(source)
