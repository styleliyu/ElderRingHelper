"""Literal, local place mentions on selected acquisitions. No inferred item positions."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import cache
import json
import re
from typing import TYPE_CHECKING, Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_routes import MapRoute, Method, _article_scope, _kind, _normal, _region, _text
from elden_rag.application.quest_labels import _label
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.acquisition_repairs import (
    _DETAIL, _GEOGRAPHY, _LOCATION, _RAG, _REGULATION, _REWARD, _SLOTS, _digest,
)
from elden_rag.storage.local_repairs import active_repairs
from elden_rag.storage.map_grace_snapshot import _LANGUAGES, _registered
from elden_rag.storage.map_routes import _geography_sources, acquisition_evidence, vanilla_routes_available
from elden_rag.storage.world_landmarks import WorldReference, _local, _sources

if TYPE_CHECKING:
    from elden_rag.application.world_landmarks import WorldGracePin, WorldLandmark
    from elden_rag.storage import DetailReadOnlyRepository


# Full local completion fact (including its use notice) on P10 event rows.
_COMPLETION = "a5ac15e06eb377e9d9287e74b51469ee211d639c6f3e9c5070649c8f0644fbc0"
_CHEST = "1ae9c449856c11bcf72d32fbcc506915a2a2883f52a4d6684acee1d8aee21121"
_PREPOSITION = re.compile(r"(?:near|around|in|at) (.+)")


class NamedReference(StrictModel):
    entity_id: str
    member_id: str
    route_id: str
    acquisition_id: str | None
    evidence_scope: Literal["member", "article"]
    name: str
    name_en: str | None
    region: str
    method: Method


def _mention(row: MapRoute) -> tuple[str, str] | None:
    if (row.source_kind == "place_link" and row.evidence_scope == "article" and row.precision == "place"
            and row.place_id and row.region_id and row.region_status == "recorded" and row.region
            and not row.member_id and not row.acquisition_id and not row.grace_refs):
        return "id", row.place_id
    if (row.source_kind != "acquisition" or row.evidence_scope != "member" or row.grace_refs
            or row.precision != "text" or row.place_id or row.source_entity_id or not row.member_id
            or not row.acquisition_id or not row.region or not row.location):
        return None
    if (row.acquisition_id.startswith("er-ap:") and row.region_status == "derived"
            and row.method in ("pickup", "boss_reward", "enemy_drop", "chest", "quest_reward")):
        if match := _PREPOSITION.fullmatch(row.location):
            return "en", match[1]
        if row.method in ("pickup", "chest", "quest_reward"):
            return "en", row.location.removeprefix("treasure · ")
    if (row.method in ("boss_reward", "chest") and row.acquisition_id.startswith(f"p10-event:{row.method}:")
            and row.region_status == "unconfirmed" and row.member_id == row.entity_id):
        # This family needs a separate, explicit article→place link below.
        return "zh", row.location
    return None


def _attested(
    repo: DetailReadOnlyRepository, row: MapRoute, raw: dict, registered: set[str],
) -> bool:
    if (not acquisition_evidence(raw) or raw.get("build_id") != repo.build_id
            or raw.get("entity_id") != row.member_id or raw.get("acquisition_id") != row.acquisition_id
            or raw.get("acquisition_type") != row.method or raw.get("region") != row.region
            or raw.get("source_entity_id") or row.acquisition_id in repo.excluded_acquisition_ids):
        return False
    plan = active_repairs(repo)
    if row.acquisition_id.startswith("er-ap:") and (
        row.method in ("chest", "quest_reward") or (plan and row.acquisition_id in plan.method_updates)
    ):
        if not plan or plan.method_updates.get(row.acquisition_id) != raw:
            return False
        raw = plan.original(raw)
    sources = raw["source_refs"]
    keys = {_digest(source) for source in sources}
    lot, origin = raw.get("local_param_row_id"), raw.get("source_record_id")
    if not isinstance(lot, str) or not re.fullmatch(r"[1-9][0-9]*", lot) or not isinstance(origin, str):
        return False
    if row.acquisition_id.startswith("er-ap:"):
        if (raw.get("verification_status") != "verified_item_id_with_derived_region"
                or len(sources) != 2 or keys != {_REGULATION, _LOCATION} or not keys <= registered
                or not re.fullmatch(r"[1-9][0-9]*", origin)
                or row.acquisition_id != f"er-ap:{origin}:{lot}:{row.member_id}"):
            return False
        # Corrected rows retain only the reviewed reference, never the old product header.
        if plan and row.acquisition_id in plan.by_id:
            return raw == plan.by_id[row.acquisition_id] and raw.get("location") == row.location
        products = {row.name_en}
        if row.entity_type in ("sorcery", "incantation"):
            products.add(f"[{row.entity_type.title()}] {row.name_en}")
        return any(raw.get("location") == f"{row.region} :: {product} - {row.location}" for product in products)

    event = re.fullmatch(rf"p10-event:{row.method}:([1-9][0-9]*):([1-9][0-9]*):[1-8]:(.+)", row.acquisition_id)
    if (not event or event[2] != lot or event[3] != row.member_id or raw.get("location") != row.location
            or raw.get("verification_status") != "pending_region" or len(sources) != 4):
        return False
    if row.method == "chest" and event[1] == lot:
        parent = _CHEST
        original = rf"msb_gated_treasures\.tsv:{event[1]}"
    elif row.method == "boss_reward":
        parent = _LOCATION if origin.startswith("er-ap:") else _REWARD
        original = rf"(?:er-ap:[0-9]+:{event[1]}|p10-boss-reward:{event[1]}:[1-8]):er:\w+:[0-9]+"
    else:
        return False
    return (keys == {_REGULATION, parent, _SLOTS, _COMPLETION} and keys - {_COMPLETION} <= registered
            and bool(re.fullmatch(original, origin)))


def _links(repo: DetailReadOnlyRepository, member: str, relation: str) -> list[dict]:
    records = repo._ro_conn().execute("""
        SELECT json_remove(section_json, '$.data.positions', '$.data.map_images', '$.data.map_image')
        FROM main.entry_enrichments
        WHERE build_id=? AND entity_id=? AND kind='geography' AND visibility='local_only'
    """, (repo.build_id, member)).fetchall()
    if len(records) != 1 or not _local(section := json.loads(records[0][0]), repo.build_id):
        return []
    data, context, refs = section.get("data"), section.get("context"), section.get("source_refs")
    if (section.get("kind") != "geography" or section.get("availability") not in ("partial", "available")
            or not _local(context, repo.build_id) or not _local(data, repo.build_id)
            or not _geography_sources(refs) or not _sources(refs, repo.build_id, member)
            or any(_digest(ref) != _GEOGRAPHY for ref in refs if ref["source_id"] == "local_original_game_geography")
            or not isinstance(data.get("links"), list)):
        return []
    return [link for link in data["links"] if _local(link, repo.build_id) and link.get("relation") == relation]


def _visible_item(catalog: CatalogService, row: MapRoute) -> bool:
    if (not row.name_en or catalog.article_for_member(row.member_id or row.entity_id) != row.entity_id
            or _kind(catalog, row.entity_id) != row.entity_type or row.scope == "unknown"
            or _article_scope(catalog, row.entity_id) != row.scope
            or _label(_text(catalog.article_names.get(row.entity_id))) != row.name
            or _label(_text(catalog.article_names_en.get(row.entity_id))) != row.name_en):
        return False
    repo = catalog.repository
    item = repo._ro_conn().execute("""
        SELECT name_zh, name_en, source_refs_json FROM main.entities
        WHERE build_id=? AND entity_id=? AND verification_status='verified_by_game_id'
    """, (repo.build_id, row.member_id or row.entity_id)).fetchone()
    return bool(item and (item[0], item[1]) == (row.name, row.name_en)
                and {_digest(s) for s in json.loads(item[2])} == _LANGUAGES | {_REGULATION})


def _unique_target(
    catalog: CatalogService, point: WorldLandmark | WorldGracePin, language: str, name: str,
    region_id: str | None,
) -> bool:
    repo, member = catalog.repository, point.entity_id
    if (not point.region or point.scope == "unknown" or catalog.article_for_member(member) != member
            or _kind(catalog, member) != "location" or catalog.article_names.get(member) != point.name
            or catalog.article_names_en.get(member) != point.name_en):
        return False
    # A real location edge selects a member. A textual warp mention must
    # independently resolve to a single member, including off-map homonyms.
    if language == "id":
        if name != member or not point.name_en:
            return False
        name = point.name_en
    field = "name_zh_normalized" if language == "zh" else "name_en_normalized"
    matches = repo._ro_conn().execute(f"""
        SELECT entity_id, name_zh, name_en, verification_status, source_refs_json, entity_type
        FROM main.entities WHERE build_id=? AND {field}=?
    """, (repo.build_id, _normal(name))).fetchall()
    if not matches or (point.kind == "grace" and language != "id" and len(matches) != 1):
        return False
    if member not in {m[0] for m in matches}:
        return False
    for eid, zh, en, status, raw, kind in matches:
        if (kind != "location" or catalog.article_for_member(eid) != member or status != "verified_by_game_id"
                or (zh, en) != (point.name, point.name_en) or {_digest(s) for s in json.loads(raw)} != _LANGUAGES):
            return False
    parents = _links(repo, member, "region")
    if len(parents) != 1:
        return False
    parent = parents[0].get("entity_id")
    return bool(parent and parent != member and (not region_id or parent == region_id)
                and catalog.article_for_member(parent) == parent
                and _kind(catalog, parent) == "location" and parents[0].get("name") == catalog.article_names.get(parent)
                and _region(catalog.article_names_en.get(parent)) == point.region)


def _item_edge(catalog: CatalogService, row: MapRoute, point: WorldLandmark | WorldGracePin) -> bool:
    # A merged geography section cannot attest which variant supplied the edge.
    if set(catalog.member_ids.get(row.entity_id, ())) != {row.entity_id}:
        return False
    if (row.evidence_scope == "article"
            and (row.place_id, row.location, row.location_zh) != (point.entity_id, point.name_en, point.name)):
        return False
    prefix = {"boss_reward": "场景事件奖励；", "chest": "宝箱；", "pickup": "场景宝物；"}.get(row.method)
    for edge in _links(catalog.repository, row.entity_id, "location"):
        if edge.get("entity_id") != point.entity_id or edge.get("name") != point.name:
            continue
        note = edge.get("note") if isinstance(edge.get("note"), str) else ""
        if prefix and note.startswith(prefix):
            return True
    return False


def named_references(
    catalog: CatalogService, rows: list[MapRoute], refs: tuple[WorldReference, ...],
    targets: Iterable[WorldLandmark | WorldGracePin],
) -> dict[str, tuple[NamedReference, ...]]:
    """Resolve filtered literal mentions against already verified, visible points only."""
    repo = catalog.repository
    baseline = repo.manifest["rag_baseline"]
    if (catalog.build_id != repo.build_id or not vanilla_routes_available(repo)
            or repo.verified_database_identity is None or (repo.build_id, repo.manifest["database_sha256"]) != _DETAIL
            or (baseline.get("build_id"), baseline.get("database_sha256")) != _RAG):
        return {}
    candidates = [(row, key) for row in rows if (key := _mention(row))]
    if not candidates:
        return {}
    members = Counter(ref.member_id for ref in refs)
    destinations = defaultdict(list)
    for point in targets:
        if members[point.entity_id] != 1 or not point.region:
            continue
        if point.name_en:
            destinations["en", point.name_en, point.region].append(point)
        if point.kind == "place":
            destinations["zh", point.name, point.region].append(point)
        elif point.kind == "grace":
            destinations["id", point.entity_id, point.region].append(point)
    candidates = [(r, key) for r, key in candidates if len(destinations.get((*key, r.region), ())) == 1]
    if not candidates:
        return {}
    ids = {r.member_id for r, _ in candidates if r.member_id}
    registered = _registered(repo._ro_conn(), repo.build_id) if ids else set()
    records = repo.acquisitions_for_entities(ids) if ids else {}
    unique = cache(_unique_target)
    result = defaultdict(dict)
    for row, (language, name) in candidates:
        point, = destinations[language, name, row.region]
        if not _visible_item(catalog, row) or not unique(catalog, point, language, name, row.region_id):
            continue
        if row.member_id:
            raw = [r for r in records.get(row.member_id, ()) if r.get("acquisition_id") == row.acquisition_id]
            if len(raw) != 1 or not _attested(repo, row, raw[0], registered):
                continue
        if language in ("zh", "id") and not _item_edge(catalog, row, point):
            continue
        result[point.entity_id][row.route_id] = NamedReference(
            entity_id=row.entity_id, member_id=row.member_id or row.entity_id, route_id=row.route_id,
            evidence_scope=row.evidence_scope,
            acquisition_id=row.acquisition_id, name=row.name, name_en=row.name_en,
            region=row.region, method=row.method,
        )
    return {member: tuple(routes.values()) for member, routes in result.items()}
