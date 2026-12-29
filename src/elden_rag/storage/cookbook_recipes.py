"""Local evidence joining a recipe group to one cookbook on the mounted detail build."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
import re
from typing import Any

from elden_rag.domain.recipes import RECIPE_GAME_VERSION, RECIPE_SCHEMA_VERSION
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_routes import _local_record, _local_source
from elden_rag.storage.overlay import canonical_json, sha256_text

_FILES = {
    "detail_recipes": "recipes_sha256",
    "detail_recipe_edges": "recipe_edges_sha256",
    "detail_recipe_ammo_candidates": "unlinked_outputs_sha256",
}
_VERSION = "1.17.1"
_NUMBER = re.compile(r"[1-9][0-9]{0,9}")
_Row = dict[str, Any]


@dataclass(frozen=True, slots=True)
class CookbookEvidence:
    book_id: str
    recipes: tuple[_Row, ...]
    ammo_revision: str


def _sources(repo: DetailReadOnlyRepository, recipes: tuple[_Row, ...], edges: tuple[_Row, ...]) -> dict[str, str]:
    db = repo._ro_conn()
    row, = db.execute("""
        SELECT manifest_json FROM main.build_manifest
        WHERE build_id=? AND schema_version=2 AND manifest_sha256=?
    """, (repo.build_id, repo.manifest["manifest_sha256"]))
    manifest = json.loads(row[0])
    inputs, counts = manifest["recipe_input_manifest"], manifest["counts"]
    acquisitions = db.execute("SELECT count(*) FROM main.acquisitions WHERE build_id=?", (repo.build_id,)).fetchone()[0]
    if (RECIPE_GAME_VERSION != _VERSION or inputs["game_version"] != _VERSION
            or inputs["schema_version"] != RECIPE_SCHEMA_VERSION
            or not _local_record(inputs) or counts["acquisitions"] != acquisitions
            or not len(recipes) == counts["recipes"] == inputs["recipe_records"] == inputs["output_records"]
            or not len(edges) == counts["recipe_ingredients"] == inputs["edge_records"]
            or sum(r["unlock_event_flag"] is not None for r in recipes) != inputs["unlock_flag_records"]):
        return {}
    revisions: dict[str, str] = {}
    for source, key in _FILES.items():
        record, = db.execute("""
            SELECT source_id,kind,revision,game_version,license,usage_restrictions FROM main.sources
            WHERE build_id=? AND source_id=? AND game_version=? AND dataset IS NULL
        """, (repo.build_id, source, _VERSION))
        if (not _local_source(dict(record)) or not re.fullmatch(r"[a-f0-9]{64}", inputs[key])
                or record["revision"] != "sha256:" + inputs[key]):
            return {}
        revisions[source] = record["revision"]
    return revisions


def _book_flags(repo: DetailReadOnlyRepository, book: str) -> set[str]:
    return {row[0] for row in repo._ro_conn().execute("""
        SELECT DISTINCT source_flag_id FROM main.acquisitions
        WHERE build_id=? AND entity_id=? AND source_flag_id IS NOT NULL
    """, (repo.build_id, book))}


def _registered(repo: DetailReadOnlyRepository) -> set[str]:
    keys = set()
    rows = repo._ro_conn().execute("""
        SELECT source_key,source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM main.sources WHERE build_id=? AND kind='fact' AND dataset IS NULL AND source_id IN (
          'local_regulation','local_game_zh_text','local_game_en_text',
          'er_archipelago_locations','p10_archipelago_vanilla_tables')
    """, (repo.build_id,))
    for row in rows:
        source = dict(row)
        key = source.pop("source_key")
        if key == sha256_text(canonical_json(source)):
            keys.add(key)
    return keys


def _acquisition(row: _Row, book: str, regulation: str, game_build: str, registered: set[str]) -> bool:
    key, kind = row["acquisition_id"], row["acquisition_type"]
    record, lot = row["source_record_id"], row["local_param_row_id"]
    if (not _NUMBER.fullmatch(lot) or row["verification_status"] not in
            ("pending_region", "verified_item_id_with_derived_region")):
        return False
    if kind in ("pickup", "merchant"):
        if not _NUMBER.fullmatch(record) or key != f"er-ap:{record}:{lot}:{book}":
            return False
        supporting = "er_archipelago_locations"
    elif kind in ("chest", "quest_reward"):
        if not record or not re.fullmatch(rf"p10-event:{kind}:[0-9]+:{lot}:[0-9]+:{re.escape(book)}", key):
            return False
        supporting = "p10_archipelago_vanilla_tables"
    else:
        return False
    refs = json.loads(row["source_refs_json"])
    if not isinstance(refs, list) or not all(
        _local_source(ref) and sha256_text(canonical_json(ref)) in registered for ref in refs
    ):
        return False
    local = [ref for ref in refs if ref["source_id"] == "local_regulation"]
    return (len(local) == 1 and local[0].get("game_version") == game_build and local[0].get("revision") == regulation
            and any(ref["source_id"] == supporting and ref.get("revision") for ref in refs))


def _book(repo: DetailReadOnlyRepository, flag: int, regulation: str, game_build: str) -> str | None:
    # Count every claimant before considering its type or the quality of its sources.
    rows = [dict(row) for row in repo._ro_conn().execute("""
        SELECT entity_id,acquisition_id,acquisition_type,verification_status,source_refs_json,
               source_record_id,local_param_row_id FROM main.acquisitions
        WHERE build_id=? AND source_flag_id=?
    """, (repo.build_id, str(flag)))]
    owners = {row["entity_id"] for row in rows}
    if len(owners) != 1:
        return None
    book = owners.pop()
    registered = _registered(repo)
    if (not re.fullmatch(r"er:goods:[1-9][0-9]{0,9}", book) or _book_flags(repo, book) != {str(flag)}
            or not all(_acquisition(row, book, regulation, game_build, registered) for row in rows)):
        return None
    return book


def _reference(ref: _Row, table: str, revision: str) -> bool:
    return (_local_record(ref) and ref.get("visibility") == "local_only" and ref.get("game_version") == _VERSION
            and ref.get("source_id") == "detail-recipes" and ref.get("table") == table
            and ref.get("revision") == revision and _NUMBER.fullmatch(ref["row_id"]) is not None)


def _recipe(row: _Row, edges: tuple[_Row, ...], revisions: dict[str, str], build: str, book: str) -> bool:
    key, product = row["recipe_id"], row["output_entity_id"]
    if (row["build_id"] != build or not _local_record(row) or row["visibility"] != "local_only"
            or row["game_version"] != _VERSION or type(row["output_quantity"]) is not int or row["output_quantity"] < 1
            or (row["unlock_status"], row["unlock_entity_id"]) not in (("unmapped", None), ("mapped", book))):
        return False
    shop, materials = row["source_refs"]
    if (not _reference(shop, "ShopLineupParam_Recipe", revisions["detail_recipes"])
            or not _reference(materials, "EquipMtrlSetParam", revisions["detail_recipes"])
            or key != "er:recipe:" + shop["row_id"]):
        return False
    parts = [edge for edge in edges if edge["recipe_id"] == key or edge["target_entity_id"] == product]
    if (not parts or len({edge["source_entity_id"] for edge in parts}) != len(parts)
            or len({edge["relation_id"] for edge in parts}) != len(parts)):
        return False
    for edge in parts:
        ref, = edge["source_refs"]
        payload = {k: v for k, v in edge.items() if k not in ("build_id", "edge_hash")}
        payload["schema_version"] = RECIPE_SCHEMA_VERSION
        if (not _local_record(edge) or edge["build_id"] != build or edge["visibility"] != "local_only"
                or sha256_text(canonical_json(payload)) != edge["edge_hash"]
                or edge["game_version"] != _VERSION or edge["recipe_id"] != key
                or edge["relation_type"] != "crafts_into" or edge["target_entity_id"] != product
                or not re.fullmatch(rf"{re.escape(key)}:ingredient:[1-9][0-9]*", edge["relation_id"])
                or type(edge["quantity"]) is not int or edge["quantity"] < 1
                or type(edge["unlock_event_flag"]) is not int or edge["unlock_event_flag"] != row["unlock_event_flag"]
                or type(edge["output_quantity"]) is not int or edge["output_quantity"] != row["output_quantity"]
                or not _reference(ref, "ShopLineupParam_Recipe", revisions["detail_recipe_edges"])
                or ref["row_id"] != shop["row_id"] or ref["material_set_id"] != materials["row_id"]):
            return False
    return True


def cookbook_evidence(
    repo: DetailReadOnlyRepository, entity_id: str, *, is_book: bool, regulation: str, game_build: str,
) -> CookbookEvidence | None:
    recipes = tuple(repo.iter_recipes())
    if is_book:
        raw, = _book_flags(repo, entity_id)
        if not _NUMBER.fullmatch(raw):
            return None
        flag = int(raw)
    else:
        selected, = (r for r in recipes if r["output_entity_id"] == entity_id)
        flag = selected["unlock_event_flag"]
    if type(flag) is not int or flag <= 0:
        return None
    book = _book(repo, flag, regulation, game_build)
    if not book or (is_book and entity_id != book):
        return None
    group = tuple(r for r in recipes if r["unlock_event_flag"] == flag)
    if not group or any(type(r["unlock_event_flag"]) is not int for r in group):
        return None
    for field in ("recipe_id", "output_entity_id", "output_game_id", "output_name_zh"):
        counts = Counter(r[field] for r in recipes)
        if any(counts[row[field]] != 1 for row in group):
            return None
    edges = tuple(repo.iter_recipe_ingredients())
    revisions = _sources(repo, recipes, edges)
    if not revisions or not all(_recipe(row, edges, revisions, repo.build_id, book) for row in group):
        return None
    return CookbookEvidence(book, group, revisions["detail_recipe_ammo_candidates"])
