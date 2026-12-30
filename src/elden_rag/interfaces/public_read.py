"""HTTP read boundaries shared by search, cards, article details and media."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any
from weakref import ProxyTypes

from fastapi import HTTPException, Request
from pydantic import ValidationInfo, field_validator

from elden_rag.application.entry_chapters import displayable, displayable_record
from elden_rag.application.search_projection import structured_fact_for_evidence
from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse
from elden_rag.retrieval.equipment_language import form_affinity
from elden_rag.storage import ReadOnlyRepository, RepositoryVersionError
from elden_rag.storage.entry_images import EntryImageStore

from .entry_access import _active_manifest, _local_reader, public_only_state, public_search_bound
from .player_search import PlayerSearchGroup, PlayerSearchResponse, PlayerSearchResult
from .seo_urls import listed_article


GAME_DATASETS = frozenset({"eldenring", "convergence", "the-hollow-throne"})


def public_read(request: Request) -> bool:
    return not _local_reader(request)


def is_public_release(request: Request, *, entity_id: str | None = None) -> bool:
    """Only the release's own filtered reader may supply public evidence."""
    return is_release_state(request.app.state, entity_id=entity_id)


def _released_reader(reader: ReadOnlyRepository) -> bool:
    return reader.verified_public_release and _active_manifest(reader.manifest, reader.build_id)


def is_release_state(state: Any, *, entity_id: str | None = None) -> bool:
    """Check the selected dataset's own services, including in a multi-library picker."""
    try:
        service = state.search_service
        repository = service.repository
        facade, catalog = state.knowledge_facade, state.catalog_service
        return (
            isinstance(repository, ReadOnlyRepository)
            and repository.public_only is True and _released_reader(repository)
            and facade.search_service is service
            and service.serving_dataset_id == state.dataset_id
            and service.quest_projection_repository is repository
            and catalog.repository is repository and not getattr(catalog, "_closed", False)
            and state.detail_projection_service is None
            and facade.build_id == service.build_id == catalog.build_id == repository.build_id
            and public_search_bound(service, repository)
            and (entity_id is None or listed_article(catalog, entity_id) is not None)
        )
    except (AttributeError, RepositoryVersionError, OSError):
        return False


class ReleasedSearchResult(PlayerSearchResult):
    evidence: list[EvidenceView]

    @field_validator("evidence")
    @classmethod
    def released_evidence(cls, rows: list[EvidenceView], info: ValidationInfo) -> list[EvidenceView]:
        released = []
        for row in rows:
            if (row.publicly_releasable is not True or row.entity_id != info.data.get("entity_id")
                    or not displayable_record({"source_refs": row.source_refs})):
                continue
            fact = row.structured_fact
            if row.evidence_type == "chunk":
                # The audited release limits excerpts to 240 characters.
                if not row.chunk_id or not row.text or len(row.text) > 240 or fact is not None:
                    continue
            else:
                if (row.chunk_id is not None or not fact or not displayable_record(fact)
                        or fact.get("entity_id", row.entity_id) != row.entity_id):
                    continue
                # A stored fact payload can contain extra internal fields.
                fact = structured_fact_for_evidence({
                    **{k: v for k, v in fact.items() if k != "payload"}, "evidence_type": row.evidence_type,
                })
                if not fact:
                    continue
            released.append(row.model_copy(update={
                "source_refs": [], "structured_fact": fact, "text": row.text if row.chunk_id else None,
            }))
        return released


class ReleasedSearchGroup(PlayerSearchGroup):
    results: list[ReleasedSearchResult]


class ReleasedSearchResponse(PlayerSearchResponse):
    """Release evidence without raw request parameters, previews or diagnostics."""

    groups: list[ReleasedSearchGroup]
    weak_results: list[ReleasedSearchResult]


def names_only(catalog: Any, dataset_id: str | None = None) -> bool:
    """Call only for public reads. Do not expose a local guide through derived filters."""
    reader = getattr(catalog, "repository", None)
    if isinstance(reader, ReadOnlyRepository) and reader.public_only is True:
        try:
            if not _released_reader(reader):
                return True
        except (OSError, RepositoryVersionError):
            return True
    return _restricted_titles(catalog, dataset_id)


def _restricted_titles(catalog: Any, dataset_id: str | None) -> bool:
    restricted = getattr(catalog, "public_names_only", None)
    if isinstance(restricted, bool):
        return restricted
    # A child catalogue can be unavailable while its cached selector is still visible.
    return dataset_id in {"age-of-night-guide", "golden-age-guide", "erte-guide"}


def public_titles_only(state: Any, dataset_id: str, *, released: bool) -> bool:
    """A catalogue's reader cannot grant the whole service a public release."""
    return (not released and public_only_state(state)) or _restricted_titles(
        getattr(state, "catalog_service", None), dataset_id,
    )


def _changed() -> HTTPException:
    return HTTPException(503, "资料版本或读取权限已变化，请重试", headers={"Cache-Control": "private, no-store"})


@dataclass(frozen=True, slots=True, eq=False)
class ReadAccess:
    """The services and permissions used for one catalogue or search response."""

    dataset: str
    public: bool
    released: bool
    titles_only: bool
    owners: tuple[Any, ...]
    builds: tuple[str | None, ...]
    force_public: bool

    @classmethod
    def capture(
        cls, request: Request, *, dataset_id: str | None = None, force_public: bool = False,
    ) -> ReadAccess:
        return cls._capture(
            request.app.state, request.app, dataset_id, public=force_public or public_read(request),
            force_public=force_public,
        )

    @classmethod
    def public_state(cls, state: Any) -> ReadAccess:
        """Public projections can also be composed without an HTTP request."""
        app = getattr(getattr(state, "dataset_binding", None), "app", None)
        # The API holds a weak proxy to State so its routes do not retain the app.
        if app is not None and app.state is not state and (type(state) not in ProxyTypes or state != app.state):
            raise _changed()
        return cls._capture(state, app, None, public=True, force_public=True)

    @classmethod
    def _capture(
        cls, state: Any, app: Any, dataset_id: str | None, *, public: bool, force_public: bool,
    ) -> ReadAccess:
        dataset = getattr(state, "dataset_id", dataset_id)
        if dataset is None or dataset_id is not None and dataset != dataset_id:
            raise _changed()
        service = getattr(state, "search_service", None)
        detail = getattr(state, "detail_projection_service", None)
        catalog = getattr(state, "catalog_service", None)
        facade = getattr(state, "knowledge_facade", None)
        binding = getattr(state, "dataset_binding", None)
        if binding is not None and (binding.root is not app or binding.publication is not None):
            if binding.app is not app or not (
                binding.catalog_available() if binding.catalog is not None else binding.mounted()
            ):
                raise _changed()
        released = public and is_release_state(state)
        titles = public and public_titles_only(state, dataset, released=released)
        readers = (
            getattr(service, "repository", None), getattr(service, "quest_projection_repository", None),
            getattr(detail, "repository", None), getattr(catalog, "repository", None),
        )
        owners = (app, binding, service, detail, catalog, facade, getattr(facade, "search_service", None),
                  getattr(state, "scope_capability", None), getattr(state, "entry_images", None), *readers)
        try:
            if any(getattr(item, "_closed", False) is True for item in (service, detail, catalog, *readers)):
                # A standalone guide renderer already owns its sourced article.
                # Optional quotation readers can close independently. Every HTTP
                # request, bound reader and explicit withdrawal remains mandatory.
                if (app is not None or binding is not None or service is not None or public_only_state(state)
                        or not any(site.dataset_id == dataset and site.is_guide and site.binding is None
                                   for site in getattr(state, "public_catalogs", ()))):
                    raise _changed()
            builds = []
            # Single-store releases share the same reader in several roles.
            for i, reader in enumerate(readers):
                if reader is None or any(reader is previous for previous in readers[:i]):
                    continue
                build = getattr(reader, "build_id", None)
                builds.append(build)
                # A missing release proof may allow names. An explicit withdrawal never does.
                if not released:
                    manifest = getattr(reader, "manifest", None)
                    if isinstance(manifest, Mapping) and not _active_manifest(manifest, build):
                        if not (titles and isinstance(reader, ReadOnlyRepository) and reader.public_titles_at_mount):
                            raise _changed()
                        builds.append(manifest["build_id"])
            builds.append(getattr(catalog, "build_id", None))
        except (RepositoryVersionError, OSError) as exc:
            raise _changed() from exc
        return cls(dataset, public, released, titles, owners, tuple(builds), force_public)

    def require_current(self, request: Request) -> None:
        self.require_same(self.capture(request, dataset_id=self.dataset, force_public=self.force_public))

    def require_same(self, current: ReadAccess) -> None:
        if (current.dataset != self.dataset or current.public != self.public
                or current.released != self.released or current.titles_only != self.titles_only
                or current.builds != self.builds
                or any(a is not b for a, b in zip(self.owners, current.owners, strict=True))):
            raise _changed()


def show_media(dataset_id: str, *, public: bool) -> bool:
    # Existing game WebP releases have their own reviewed, build-bound store.
    # The separate atlas registration checks file integrity, not publication.
    return not public or not dataset_id.endswith("-guide")


def current_entry_images(
    state: Any, dataset_id: str, *, public: bool, titles_only: bool | None = None,
) -> EntryImageStore | None:
    """Resolve optional artwork once per response, outside loops over results."""
    images = getattr(state, "entry_images", None)
    if images is None or not show_media(dataset_id, public=public):
        return None
    if public:
        if titles_only is None:
            titles_only = public_titles_only(state, dataset_id, released=is_release_state(state))
        if titles_only:
            return None
    if isinstance(images, EntryImageStore):
        if images.dataset_id != dataset_id:
            return None
        try:
            images.check_current()
        except (OSError, ValueError):
            return None
    return images


def listed_identity(catalog: Any, entity_id: str, row: dict[str, Any]) -> str | None:
    if (row.get("entity_id") != entity_id or not displayable(row)
            or row.get("availability", "available") not in ("available", "partial")):
        return None
    # Private text provenance cannot grant access to an identity. The catalogue
    # supplies its own display names. Honour an explicit withdrawal in either.
    for ref in row.get("source_refs") or ():
        if not isinstance(ref, dict):
            return None
        if ref.get("usage_restrictions") in ("local", "local_only", "local-only", "private"):
            return None
        if not displayable({k: v for k, v in ref.items() if k != "usage_restrictions"}):
            return None
    return listed_article(catalog, entity_id)


def _player_configuration(row: dict[str, Any]) -> dict[str, Any]:
    config = {key: row[key] for key in (
        "entity_id", "context", "affinity", "upgrade_level", "branches", "manual_branches",
        "scaling_grades", "is_max_upgrade", "unknown",
    ) if key in row}
    form = row.get("form_affinity")
    if (row.get("entity_id") and "affinity" in row and row["affinity"] is None
            and isinstance(form, str) and form_affinity("affinity:" + form) == form):
        config["form_affinity"] = form
    numeric: dict[str, Any] = {}
    values = row.get("values")
    for field, value in values.items() if isinstance(values, dict) else ():
        if field in FIELD_LABELS and (value is None or type(value) in (int, float)):
            numeric[field] = value
        elif field in ("requirements", "status_buildup"):
            if value is None:
                numeric[field] = None
            elif isinstance(value, dict):
                numeric[field] = {
                    name: amount for name, amount in value.items()
                    if f"{field}.{name}" in FIELD_LABELS and (amount is None or type(amount) in (int, float))
                }
    config["values"] = numeric
    return config


def listed_results(
    response: SearchResponse, catalog: Any, *, allowed: frozenset[str] | None = None,
) -> SearchResponse:
    """Discard stale hits before decoration, including retained and weak hits."""
    def visible(entity_id: str) -> bool:
        return (allowed is None or entity_id in allowed) and listed_article(catalog, entity_id) is not None

    def selected(rows: Iterable[ResultView]) -> Iterator[ResultView]:
        for row in rows:
            if not visible(row.entity_id):
                continue
            configs = [
                _player_configuration(config)
                for config in row.matching_configurations
                if displayable_record(config) and visible(config.get("entity_id", row.entity_id))
            ]
            yield row.model_copy(update={
                "matching_configurations": configs, "mod_item": None, "image": None,
                "article_entity_id": None, "article_name": None,
                # The retrieval service derives this hint from the first line
                # of the full preview, even for items with private evidence.
                "same_name_hint": None,
            })

    groups = []
    hidden = 0
    for group in response.groups:
        results = list(selected(group.results))
        removed = len(group.results) - len(results)
        hidden += removed
        if results or not removed:
            groups.append(group.model_copy(update={"results": results, "total": max(0, group.total - removed)}))
    weak = list(selected(response.weak_results))
    ordered = response.ordered_result_ids
    if ordered is not None:
        ordered = [entity_id for entity_id in ordered if visible(entity_id)]
    updates = {"groups": groups, "weak_results": weak, "ordered_result_ids": ordered}
    if hidden or len(weak) != len(response.weak_results) or ordered != response.ordered_result_ids:
        # Totals, facets and continuation cursors refer to a different catalogue.
        # Count only visible rows on this response and don't replay stale state.
        total = sum(len(group.results) for group in groups)
        updates.update(
            groups=[g.model_copy(update={"total": len(g.results)}) for g in groups],
            total=total, next_cursor=None, facets=None, facet_scope="unavailable",
            status="ok" if total else "no_results", query_conditions={},
        )
    return response.model_copy(update=updates)
