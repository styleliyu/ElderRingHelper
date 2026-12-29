"""Corroborated cookbook mentions, without assigning a scripted unlock or a seller."""
from __future__ import annotations

from collections import Counter
import re
import sqlite3
from typing import Any, Literal
from unicodedata import normalize

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import (
    _GAME_BUILD, _SOURCES, UnknownWeaponEntry, _can_read, _local_text, _visible,
)
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.cookbook_recipes import cookbook_evidence
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_routes import _local_record, _local_source
from elden_rag.storage.weapon_effects import _REVISIONS, _approved, _mount

_GOODS = r"er:goods:[1-9][0-9]{0,9}"
_PRODUCT = r"er:(?:goods|weapon):[1-9][0-9]{0,9}"
_INVALID = (AttributeError, LookupError, OSError, TypeError, ValueError, sqlite3.Error)
_Row = dict[str, Any]


class CookbookRecipe(StrictModel):
    recipe_id: str = Field(pattern=r"^er:recipe:[1-9][0-9]{0,9}$")
    product_id: str = Field(pattern=f"^{_PRODUCT}$")
    product_name: str = Field(min_length=1)
    book_id: str = Field(pattern=f"^{_GOODS}$")
    book_name: str = Field(min_length=1)
    output_quantity: int = Field(strict=True, gt=0)


class CookbookRecipes(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    entity_id: str
    game_version: Literal["1.17.1"] = "1.17.1"
    items: tuple[CookbookRecipe, ...] = ()


def _article(catalog: CatalogService, key: str, kind: str, row: _Row) -> bool:
    name = row["name_zh"]
    return (catalog.member_ids.get(key) == (key,) and _visible(catalog, key, kind)
            and catalog.article_names[key] == name and catalog.article_names_en.get(key) == row.get("name_en")
            and isinstance(row.get("name_en"), str) and bool(row["name_en"].strip())
            and name == name.strip() and name.isprintable() and catalog._named_articles([name]) == {key}
            and row.get("form_id") is None and (not row.get("identity_id") or row.get("identity_primary") == 1))


def _list_matches(book: _Row, products: tuple[_Row, ...]) -> bool:
    zh, en = (normalize("NFKC", book[key]) for key in ("name_zh", "name_en"))
    numbers = re.findall(r"[0-9]+", zh)
    if numbers != re.findall(r"[0-9]+", en) or len(numbers) > 1:
        return False
    if numbers and (not zh.endswith("【" + numbers[0] + "】") or not en.endswith("[" + numbers[0] + "]")):
        return False
    lines = [line.strip() for line in book["description"].splitlines() if line.strip()]
    # The final list and the complete flag group must agree in both directions.
    start = len(lines) - len(products)
    if (start < 1 or not lines[start - 1].endswith("：") or any(line.startswith("·") for line in lines[:start])
            or any(marker in book["description"] for marker in ("…", "...", "\ufffd"))):
        return False
    return Counter(lines[start:]) == Counter("·" + row["output_name_zh"] for row in products)


def _ammo(repo: DetailReadOnlyRepository, key: str, row: _Row, revision: str) -> bool:
    if (row["entity_type"] != "weapon" or row["subcategory"] not in ("arrow", "bolt")
            or row["build_id"] != repo.build_id or row["entity_id"] != key
            or row["game_id"] != "Weapon:" + key.removeprefix("er:weapon:")
            or row["verification_status"] != "verified_by_game_id" or not _local_record(row)):
        return False
    source, = row["source_refs"]
    if (not _local_source(source) or source["source_id"] != "detail_recipe_ammo_candidates"
            or source["game_version"] != "1.17.1" or source["revision"] != revision):
        return False
    detail, = repo.detail_records_for_entity(key, game_version="1.17.1", context="shared")
    weapon, = (ref for ref in detail["source_refs"] if ref.get("table") == "EquipParamWeapon")
    return (detail["entity_id"] == key and detail["detail_kind"] == "ammo" and detail["context"] == "shared"
            and detail["game_version"] == "1.17.1" and detail["build_id"] == repo.build_id
            and detail["visibility"] == "local_only" and _local_record(detail)
            and _local_record(weapon) and weapon["visibility"] == "local_only"
            and weapon["source_id"] == "local_regulation" and weapon["game_version"] == "1.17.1"
            and weapon["revision"] == _REVISIONS["EquipParamWeapon"] and "er:weapon:" + weapon["record_id"] == key)


def _lookup(catalog: CatalogService, repo: DetailReadOnlyRepository, key: str) -> tuple[CookbookRecipe, ...]:
    if not re.fullmatch(_PRODUCT, key) or catalog.article_for_member(key) != key:
        return ()
    is_book = catalog.article_types.get(key) == ["item"]
    evidence = cookbook_evidence(repo, key, is_book=is_book, regulation=_SOURCES["local_regulation"], game_build=_GAME_BUILD)
    if evidence is None:
        return ()
    book_id = evidence.book_id
    members = (book_id, *(recipe["output_entity_id"] for recipe in evidence.recipes))
    entities = repo.get_entities_many(members)
    book = entities[book_id]
    if (not _local_text(book, book_id, "item", repo.build_id) or book["subcategory"] != "items.cookbooks"
            or not _article(catalog, book_id, "item", book) or not _list_matches(book, evidence.recipes)):
        return ()
    items = []
    for recipe in evidence.recipes:
        product = recipe["output_entity_id"]
        row = entities[product]
        if (not re.fullmatch(_PRODUCT, product) or row["game_id"] != recipe["output_game_id"]
                or row["name_zh"] != recipe["output_name_zh"] or row["name_en"] != recipe["output_name_en"]):
            return ()
        ammo = product.startswith("er:weapon:")
        if not _article(catalog, product, "ammo" if ammo else "consumable", row):
            return ()
        if ammo:
            if not _ammo(repo, product, row, evidence.ammo_revision):
                return ()
        elif not _local_text(row, product, "consumable", repo.build_id):
            return ()
        if is_book or key == product:
            items.append(CookbookRecipe(
                recipe_id=recipe["recipe_id"], product_id=product, product_name=row["name_zh"],
                book_id=book_id, book_name=book["name_zh"], output_quantity=recipe["output_quantity"],
            ))
    return tuple(items)


def _snapshot(catalog: CatalogService, repository: DetailReadOnlyRepository) -> tuple:
    if (getattr(catalog, "_closed", False) or catalog.repository is not repository
            or catalog.build_id != repository.build_id or repository.manifest["active_build_id"] != repository.build_id):
        raise RuntimeError("cookbook mount changed")
    return _mount(repository), repository._ro_conn(), repository.build_id, repository.manifest["manifest_sha256"]


def read_cookbook_recipes(
    catalog: CatalogService, repository: DetailReadOnlyRepository, *,
    dataset_id: str, entity_id: str, permitted: bool,
) -> CookbookRecipes:
    try:
        approved = (permitted is True and _can_read(catalog, repository, dataset_id, permitted)
                    and _approved(repository))
    except _INVALID:
        approved = False
    if not approved:
        raise UnknownWeaponEntry
    before = _snapshot(catalog, repository)
    result = CookbookRecipes(build_id=repository.build_id, entity_id=entity_id)
    try:
        items = _lookup(catalog, repository, entity_id)
    except _INVALID:
        items = ()
    try:
        if not _approved(repository) or _snapshot(catalog, repository) != before:
            raise RuntimeError("cookbook mount changed")
    except _INVALID as exc:
        raise RuntimeError("cookbook mount changed") from exc
    return result.model_copy(update={"items": items})
