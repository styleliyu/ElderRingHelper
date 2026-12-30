"""Keep equipment filters and their counts on the request's visible projection."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
import re
from typing import TYPE_CHECKING, Any

from elden_rag.application.configuration_search import _paired_projection
from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.domain.item_categories import ITEM_CATEGORY_LABELS
from elden_rag.retrieval.base import SearchRequest, normalize_query
from elden_rag.retrieval.pagination import filter_hash

if TYPE_CHECKING:
    from elden_rag.application.catalog import CatalogQuery, CatalogService


def _released(reader: Any) -> bool:
    return (getattr(reader, "public_only", False) is True
            and getattr(reader, "verified_public_release", False) is True)


def _current(reader: Any, manifest: Mapping[str, Any], *, same_reader: bool = False) -> bool:
    build = getattr(reader, "build_id", None)
    return bool(
        isinstance(build, str) and build.strip()
        and getattr(reader, "_closed", False) is not True
        and all(manifest.get(key, build) == build for key in ("build_id", "active_build_id"))
        and manifest.get("withdrawn", False) is False and manifest.get("revoked", False) is False
        # A local reader may mount a release manifest. Its content marker
        # neither changes the request's access nor certifies a second reader.
        and (same_reader or manifest.get("public_only") is not True or getattr(reader, "public_only", False) is True)
    )


def equipment_projection(request: SearchRequest, repository: Any, detail: Any) -> Any | None:
    """Check the actual pair on each request, before accessing a subtype or binding index."""
    if detail is None or getattr(detail, "_closed", False) is True:
        return None
    public = (not request.allow_local_descriptions or getattr(repository, "public_only", False) is True
              or getattr(detail, "public_only", False) is True)
    if public and not (_released(detail) and _released(repository)):
        return None
    manifest = getattr(detail, "manifest", None)
    if not isinstance(manifest, Mapping):
        # A local in-process matcher may be supplied without a mounted database.
        return detail if not public and repository is None else None
    return detail if _bound(repository, detail, manifest) else None


def _bound(repository: Any, detail: Any, manifest: Mapping[str, Any]) -> bool:
    if not _current(detail, manifest, same_reader=detail is repository):
        return False
    if detail is repository:
        return True
    rag = getattr(repository, "manifest", None)
    if not isinstance(rag, Mapping) or not _current(repository, rag) or not _paired_projection(repository, detail):
        return False
    baseline = manifest["rag_baseline"]
    if (not _current(repository, baseline)
            or ("manifest_sha256" in baseline and not baseline["manifest_sha256"])):
        return False
    base, source = rag.get("overlay_base"), manifest.get("overlay_base")
    if base is not None or source is not None:
        if (not isinstance(base, Mapping) or not isinstance(source, Mapping)
                or not base.get("release") or base["release"] != source.get("release")
                or base.get("baseline_manifest_sha256") != source.get("baseline_manifest_sha256")):
            return False
    options = manifest.get("options", {})
    if not isinstance(options, Mapping):
        return False
    for keys in (("dataset_id",), ("release_version",), ("game_version", "detail_game_version")):
        versions = [row[key] for row in (rag, manifest, baseline, options) for key in keys if row.get(key) is not None]
        if versions and any(value != versions[0] for value in versions):
            return False
    return True


def equipment_revision(repository: Any, detail: Any) -> str:
    """Partition retained matches when a projection or its permission changes in place."""
    binding = []
    for reader in (repository, detail):
        manifest = getattr(reader, "manifest", None)
        if not isinstance(manifest, Mapping):
            continue
        fields = (
            "active_build_id", "build_id", "dataset_id", "game_version", "detail_game_version",
            "database_sha256", "manifest_sha256", "withdrawn", "revoked", "public_only",
            "baseline_manifest_sha256", "release", "release_version",
        )
        binding.append((
            getattr(reader, "public_only", False) is True, _released(reader),
            getattr(reader, "_closed", False) is True,
            [{key: row.get(key) for key in fields} if isinstance(row, Mapping) else None
             for row in (manifest, manifest.get("rag_baseline"), manifest.get("options"), manifest.get("overlay_base"))],
        ))
    return filter_hash(binding) if binding else ""


def _shared_catalog(catalog: CatalogService, public: bool, repository: Any) -> bool:
    reader = getattr(catalog, "repository", None)
    manifest = getattr(reader, "manifest", None)
    if (getattr(catalog, "_closed", False) is True or getattr(reader, "_closed", False) is True
            or isinstance(manifest, Mapping) and (
                not _bound(reader if repository is None else repository, reader, manifest)
                or getattr(catalog, "build_id", None) != reader.build_id
            )):
        raise ValueError("目录版本已变化，请刷新后重新搜索。")
    public = public or getattr(reader, "public_only", False) is True or getattr(repository, "public_only", False) is True
    return public and not getattr(reader, "is_mod_guide", False) and not _released(reader)


def catalog_subtypes(repository: Any, reader: Any) -> bool:
    """A local single-store catalogue can be the only subtype index."""
    return (reader is not None and reader is repository
            and not any(callable(getattr(reader, key, None))
                        for key in ("eligible_weapon_types", "eligible_armor_slots")))


def _member_query(query: CatalogQuery, *, shared: bool, keep_subtypes: bool = False) -> CatalogQuery:
    """The catalogue folds siblings and indexes buildup at +0. SearchRequest checks actual rows."""
    if any(not value.isdecimal() for value in query.weapon_types):
        raise ValueError("无法确认所选武器类型。")
    if any("status_buildup." + value not in FIELD_LABELS for value in query.effects):
        raise ValueError("无法确认所选异常积累。")
    return query.model_copy(update={
        "types": list(query.selected_types),
        "weapon_types": query.weapon_types if keep_subtypes else [],
        "armor_slots": query.armor_slots if keep_subtypes else [],
        "effects": [], "numeric_conditions": [], "subcategories": [] if shared else query.subcategories,
    })


_TITLE_CATEGORIES = (
    ("items.bell_bearings", re.compile(r".+的铃珠(?:【\d+】|\[\d+\])?")),
    ("items.remembrances", re.compile(r".+的追忆")),
    ("items.great_runes", re.compile(r".+的大卢恩")),
    ("items.reinforcement.smithing", re.compile(r"锻造石(?:【\d+】|\[\d+\])")),
    ("items.reinforcement.somber", re.compile(r"失色锻造石(?:【\d+】|\[\d+\])")),
)


def _title_category(catalog: CatalogService, member: str) -> str | None:
    # Only the named main entry can supply its title. Do not transfer its
    # label to a sibling or infer a mechanical weapon class from a suffix.
    if catalog.article_for_member(member) != member:
        return None
    kinds = catalog.article_types.get(member, ())
    if not kinds or not set(kinds) <= {"item", "material", "consumable"}:
        return None
    title = normalize_query(catalog.article_names.get(member) or "")
    return next((key for key, pattern in _TITLE_CATEGORIES if pattern.fullmatch(title)), None)


def search_catalog_members(
    catalog: CatalogService, query: CatalogQuery, *, public: bool, repository: Any = None,
) -> frozenset[str]:
    """Prefilter for SearchService only. Manual equipment predicates must remain on SearchRequest."""
    shared = _shared_catalog(catalog, public, repository)
    reader = getattr(catalog, "repository", None)
    if not shared and (getattr(reader, "is_mod_guide", False) or _released(reader)):
        return catalog.eligible_entity_ids(query)
    if shared and query.require_all_terms and query.query.strip():
        raise ValueError("公开组合检索请按词条名称匹配全部关键词。")
    keep_subtypes = not shared and catalog_subtypes(repository, reader)
    members = catalog.eligible_entity_ids(_member_query(query, shared=shared, keep_subtypes=keep_subtypes))
    if not shared or not query.subcategories:
        return members
    prefixes = tuple(key + "." for key in query.subcategories)
    return frozenset(eid for eid in members if (value := _title_category(catalog, eid))
                     and (value in query.subcategories or value.startswith(prefixes)))


def search_facets(
    catalog: CatalogService, query: CatalogQuery, *, base_entity_ids: frozenset[str],
    strong_entity_ids: frozenset[str], public: bool, repository: Any = None,
    conditions: Mapping[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """A relaxed query dropped manual conditions. Only the original hits still prove them."""
    shared = _shared_catalog(catalog, public, repository)
    configuration_filtered = any((conditions or {}).get(key) for key in (
        "branches", "equipment", "weapon_types", "armor_slots",
    ))
    manual = bool(query.weapon_types or query.armor_slots or query.effects or query.numeric_conditions)
    reader = getattr(catalog, "repository", None)
    if not shared and (getattr(reader, "is_mod_guide", False) or _released(reader)
                       or not (manual or configuration_filtered)):
        return catalog.facets_for_query(query, base_entity_ids=base_entity_ids)
    if manual or configuration_filtered or shared and query.subcategories:
        base_entity_ids = base_entity_ids & strong_entity_ids
    visible = _member_query(query, shared=shared)
    facets, matched_articles = catalog.facets_and_matches(visible, base_entity_ids=base_entity_ids)
    if not shared:
        # These counts describe the canonical +0 record. A different member,
        # affinity or upgrade can be the only row that satisfied the query.
        result = dict(facets)
        if configuration_filtered or query.effects or query.numeric_conditions:
            result.pop("effects", None)
        for key, method in (("weapon_types", "eligible_weapon_types"), ("armor_slots", "eligible_armor_slots")):
            matcher = getattr(reader, method, None)
            rows = result.pop(key, ())
            if not callable(matcher):
                continue
            options = {row["value"] for row in rows} | set(getattr(query, key))
            counts = []
            for value in sorted(options):
                if key == "weapon_types" and not value.isdecimal():
                    continue
                members = matcher([int(value) if key == "weapon_types" else value])
                if members is None:
                    continue
                articles = {catalog.article_for_member(eid) for eid in members & base_entity_ids}
                articles.discard(None)
                if articles or value in getattr(query, key):
                    counts.append({"value": value, "count": len(articles)})
            result[key] = counts
        return result
    result = {key: rows for key, rows in facets.items()
              if key not in {"weapon_types", "armor_slots", "effects", "subcategories"}}
    if base_entity_ids:
        # A title is evidence only when its primary member was itself in scope.
        # Reuse the already filtered articles instead of re-expanding the whole catalogue.
        counts = Counter(
            key for eid in base_entity_ids & matched_articles if (key := _title_category(catalog, eid))
        )
        result["subcategories"] = [
            {"value": key, "label": ITEM_CATEGORY_LABELS[key.removeprefix("items.")], "count": count}
            for key, count in sorted(counts.items())
        ]
    return result
