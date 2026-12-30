"""Attach source-backed equipment facts only for the configurations on the current page."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
import re
from typing import Any

from elden_rag.application.search_facets import _bound
from elden_rag.domain.answer import Evidence, EvidenceSourceRef
from elden_rag.domain.equipment_evidence import configuration_fact, matches_detail_configuration
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse
from elden_rag.domain.weapon_scaling import scaling_pointer
from elden_rag.retrieval.base import available_record
from elden_rag.storage.equipment_inheritance import InheritedConfiguration


def _paired(repository: Any, detail: Any, response: SearchResponse) -> bool:
    if getattr(repository, "public_only", True) or getattr(detail, "public_only", True):
        return False
    manifest = getattr(detail, "manifest", None)
    if (not isinstance(manifest, Mapping) or detail is repository
            or not _bound(repository, detail, manifest) or repository.build_id != response.build_id):
        return False
    layers = (repository.manifest, manifest, manifest["rag_baseline"], manifest.get("options", {}))
    return all(available_record(layer) and (layer.get("dataset_id") is None
               or _matches_dataset(response, layer["dataset_id"])) for layer in layers)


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
    if not raw or not available_record(row) or not all(
        isinstance(source, Mapping) and "inherited_from" not in source and available_record(source)
        and all(source.get(key) in (None, owner) for key in ("entity_id", "member_id", "owner_entity_id"))
        for source in raw
    ):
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
    if not callable(lookup) or not _paired(repository, detail, response):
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
    if not _paired(repository, detail, response):
        return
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


def recheck_configuration_evidence(
    response: SearchResponse, selected: Sequence[Evidence], repository: Any, detail: Any,
) -> bool:
    """Rebuild just the selected configuration IDs from their current source pointers."""
    if not _paired(repository, detail, response) or not callable(getattr(detail, "configuration_sources", None)):
        return False
    pending: dict[str, list[tuple[str, Mapping[str, Any]]]] = defaultdict(list)
    results = [result for group in response.groups for result in group.results]
    for item in selected:
        owner = item.entity_id
        fact = item.structured_fact
        if not owner or not fact:
            return False
        rows = (
            row for result in results if any(view.evidence_id == item.evidence_id for view in result.evidence)
            if result.entity_id == owner or any(v.get("entity_id") == owner for v in result.variants)
            for row in result.matching_configurations if row.get("entity_id") == owner
            and all(row.get(k) == fact.get(k) for k in ("context", "affinity", "upgrade_level"))
        )
        match = next((row for row in rows if matches_detail_configuration(item, (row,))), None)
        if match is None:
            return False
        pending[owner].append((item.evidence_id, match))
    records = detail.configuration_sources({owner: [row for _, row in pairs] for owner, pairs in pending.items()})
    for owner, pairs in pending.items():
        sources = records.get(owner, ())
        if len(sources) != len(pairs):
            return False
        for (key, row), raw in zip(pairs, sources, strict=True):
            current = _configuration_view(row, owner, raw, repository, detail, response)
            if current is None or current.evidence_id != key:
                return False
    return _paired(repository, detail, response)
