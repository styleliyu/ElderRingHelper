"""Read-only application service for the schema-v2 crafting projection."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import re
from typing import Any

from elden_rag.domain.crafting import (
    CRAFTING_SCHEMA_VERSION,
    CraftingDirection,
    CraftingLink,
    CraftingLinks,
    CraftingRequest,
    RecipeUnlockStatus,
)
from elden_rag.domain.entry_detail import DetailSourceRef
from elden_rag.domain.recipes import RECIPE_GAME_VERSION, RECIPE_RELATION_TYPE
from elden_rag.retrieval.pagination import filter_hash, paginate


class CraftingNotFound(LookupError):
    """Raised when the requested entity is not in the active build."""


class CraftingDataError(RuntimeError):
    """Raised when a stored crafting row cannot be safely projected."""


class CraftingService:
    """Project product/material links without exposing build-time recipe rows.

    ``recipes_for_output`` is exposed as ``inputs`` to match the API wording:
    a product is queried for the materials that produce it.  Conversely,
    ``recipes_for_ingredient`` is exposed as ``outputs``.  The repository
    remains the only source of rows; this service owns direction selection,
    stable ordering, pagination and the public provenance projection.
    """

    DEFAULT_LIMIT = 50
    MAX_LIMIT = 200
    _WINDOWS_PATH = re.compile(r"(?i)(?<![\w])(?:[a-z]:[\\/]|\\\\)[^\s\"']+")

    def __init__(self, search_service_or_repository: Any) -> None:
        if search_service_or_repository is None:
            raise TypeError("CraftingService requires a search service or repository")
        repository = getattr(search_service_or_repository, "repository", None)
        self.search_service = (
            search_service_or_repository if repository is not None else None
        )
        self.repository = repository or search_service_or_repository

    @property
    def build_id(self) -> str:
        value = getattr(self.repository, "build_id", None)
        text = self._safe_text(value)
        return text or "unbound-build"

    @property
    def profile(self) -> str:
        value = getattr(self.search_service, "profile", None)
        value = getattr(value, "value", value)
        if value is None:
            try:
                value = getattr(self.repository, "manifest", {}).get("profile")
            except Exception:
                value = None
        text = self._safe_text(value)
        if text:
            return text
        return "public-demo" if bool(getattr(self.repository, "public_only", False)) else "local-full"

    @property
    def is_public_profile(self) -> bool:
        return self.profile == "public-demo" or bool(
            getattr(self.repository, "public_only", False)
        )

    def get_crafting_links(
        self,
        request: CraftingRequest | Mapping[str, Any] | str,
    ) -> CraftingLinks:
        """Return one bounded product/material page for a known entity."""

        normalized = self._coerce_request(request)
        if self._get_entity(normalized.entity_id) is None:
            raise CraftingNotFound(normalized.entity_id)

        rows, has_projection = self._load_rows(
            normalized.entity_id,
            game_version=normalized.game_version,
        )
        if self._is_restricted_without_rows(rows, has_projection):
            return self._empty_response(
                normalized,
                status="restricted_by_profile",
                note=(
                    "当前 profile 未发布制作投影；受限数据不会被伪装为空结果"
                ),
            )
        if not has_projection:
            return self._empty_response(
                normalized,
                status="unavailable",
                note="当前 schema 没有可用的制作投影；这不是空制作关系",
            )

        links = self._project_links(
            normalized.entity_id,
            normalized.direction,
            rows,
        )
        page = paginate(
            links,
            limit=normalized.limit,
            cursor=normalized.cursor,
            build_id=self.build_id,
            filter_hash_value=filter_hash(
                {
                    "schema_version": CRAFTING_SCHEMA_VERSION,
                    "entity_id": normalized.entity_id,
                    "direction": normalized.direction,
                    "game_version": normalized.game_version,
                }
            ),
            group="crafting_links",
            key=self.link_sort_key,
        )
        status = "ok" if page.total else "empty"
        note = (
            f"实体 {normalized.entity_id} 当前没有可审核的制作链接"
            if not page.total
            else (
                f"实体 {normalized.entity_id} 返回 {page.total} 条审核制作链接"
                + (
                    "；当前页已分页，继续使用 next_cursor 查看剩余链接"
                    if page.next_cursor is not None
                    else ""
                )
            )
        )
        return CraftingLinks(
            build_id=self.build_id,
            profile=self.profile,
            entity_id=normalized.entity_id,
            direction=normalized.direction,
            game_version=normalized.game_version,
            status=status,
            relationship_state="available" if status == "ok" else "empty",
            links=page.items,
            total_links=page.total,
            limit=normalized.limit,
            next_cursor=page.next_cursor,
            is_truncated=page.next_cursor is not None,
            note=note,
        )

    get_links = get_crafting_links
    get_recipe_links = get_crafting_links
    crafting_links = get_crafting_links
    crafting = get_crafting_links

    @staticmethod
    def link_sort_key(link: CraftingLink) -> tuple[str, str, str, str]:
        return (
            link.game_version,
            link.recipe_id,
            link.relation_id,
            link.direction,
        )

    def _get_entity(self, entity_id: str) -> Mapping[str, Any] | None:
        method = getattr(self.repository, "get_entity", None)
        if callable(method):
            value = method(entity_id)
            return self._as_mapping(value)
        if self.search_service is not None:
            method = getattr(self.search_service, "get_entity", None)
            if callable(method):
                value = method(entity_id)
                if str(getattr(value, "status", "")) == "found":
                    return self._as_mapping(getattr(value, "entity", None))
        raise CraftingDataError("repository has no entity lookup")

    def _load_rows(
        self,
        entity_id: str,
        *,
        game_version: str | None,
    ) -> tuple[Mapping[str, Any], bool]:
        method = None
        for name in (
            "crafting_links_for_entity",
            "get_crafting_links",
            "get_recipe_links",
        ):
            candidate = getattr(self.repository, name, None)
            if callable(candidate):
                method = candidate
                break
        if method is None:
            return {}, False
        try:
            value = method(entity_id, game_version=game_version)
        except TypeError:
            # Small repository doubles and older compatible implementations
            # may not accept the optional version selector.
            value = method(entity_id)
        if not isinstance(value, Mapping):
            raise CraftingDataError("crafting repository returned a non-object")
        return value, self._has_crafting_projection()

    def _has_crafting_projection(self) -> bool:
        schema_version = getattr(self.repository, "database_schema_version", None)
        if schema_version is not None:
            try:
                return int(schema_version) >= 2
            except (TypeError, ValueError):
                return False
        try:
            counts = self.repository.counts()
        except Exception:
            return True
        return isinstance(counts, Mapping) and "recipes" in counts

    def _is_restricted_without_rows(
        self,
        rows: Mapping[str, Any],
        has_projection: bool,
    ) -> bool:
        if not self.is_public_profile:
            return False
        if not has_projection:
            return True
        try:
            counts = self.repository.counts()
        except Exception:
            return not any(rows.get(key) for key in ("produced_by", "used_in"))
        recipe_count = counts.get("recipes") if isinstance(counts, Mapping) else None
        return type(recipe_count) is int and recipe_count == 0

    def _project_links(
        self,
        center_entity_id: str,
        direction: CraftingDirection,
        rows: Mapping[str, Any],
    ) -> tuple[CraftingLink, ...]:
        raw_links: list[tuple[Mapping[str, Any], Mapping[str, Any], str]] = []
        if direction in {"inputs", "both"}:
            for recipe in self._mappings(rows.get("produced_by", rows.get("inputs", ()) )):
                raw_links.extend(
                    (recipe, edge, "inputs")
                    for edge in self._recipe_edges(recipe, center_entity_id=center_entity_id)
                )
        if direction in {"outputs", "both"}:
            for recipe in self._mappings(rows.get("used_in", rows.get("outputs", ()) )):
                edge = self._matching_reverse_edge(recipe, center_entity_id)
                if edge is not None:
                    raw_links.append((recipe, edge, "outputs"))

        projected: dict[str, CraftingLink] = {}
        endpoint_ids = {
            self._safe_text(edge.get("source_entity_id"))
            for _, edge, _ in raw_links
        } | {
            self._safe_text(edge.get("target_entity_id"))
            for _, edge, _ in raw_links
        }
        endpoint_rows = self._load_entities(
            endpoint for endpoint in endpoint_ids if endpoint
        )
        for recipe, edge, edge_direction in raw_links:
            link = self._project_link(
                recipe,
                edge,
                direction=edge_direction,
                endpoint_rows=endpoint_rows,
            )
            existing = projected.get(link.relation_id)
            if existing is None or self.link_sort_key(link) < self.link_sort_key(existing):
                projected[link.relation_id] = link
        return tuple(sorted(projected.values(), key=self.link_sort_key))

    def _project_link(
        self,
        recipe: Mapping[str, Any],
        edge: Mapping[str, Any],
        *,
        direction: Literal["inputs", "outputs"],
        endpoint_rows: Mapping[str, Mapping[str, Any]],
    ) -> CraftingLink:
        recipe_id = self._safe_text(recipe.get("recipe_id"))
        relation_id = self._safe_text(edge.get("relation_id"))
        source_id = self._safe_text(edge.get("source_entity_id"))
        target_id = self._safe_text(edge.get("target_entity_id"))
        if not recipe_id or not relation_id or not source_id or not target_id:
            raise CraftingDataError("crafting row is missing a stable ID or endpoint")
        material = endpoint_rows.get(source_id, {})
        product = endpoint_rows.get(target_id, {})
        ingredient = self._matching_ingredient(recipe, source_id)
        material_name_zh = self._safe_text(
            (ingredient or {}).get("name_zh")
            or material.get("name_zh")
        )
        material_name_en = self._safe_text(
            (ingredient or {}).get("name_en")
            or material.get("name_en")
        )
        product_name_zh = self._safe_text(
            recipe.get("output_name_zh") or product.get("name_zh")
        )
        product_name_en = self._safe_text(
            recipe.get("output_name_en") or product.get("name_en")
        )
        game_version = self._safe_text(
            edge.get("game_version") or recipe.get("game_version")
        ) or RECIPE_GAME_VERSION
        event_flag = self._int_value(
            edge.get("unlock_event_flag")
            if edge.get("unlock_event_flag") is not None
            else recipe.get("unlock_event_flag")
        )
        unlock_status = self._safe_text(
            recipe.get("unlock_status") or edge.get("unlock_status")
        )
        if unlock_status not in {"not_required", "unmapped", "mapped"}:
            unlock_status = "unmapped" if event_flag is not None else "not_required"
        unlock_entity_id = self._safe_text(
            recipe.get("unlock_entity_id") or edge.get("unlock_entity_id")
        )
        if unlock_status != "mapped":
            unlock_entity_id = None
        source_refs = self._source_refs(
            edge.get("source_refs")
            or edge.get("edge_source_refs")
            or recipe.get("source_refs")
        )
        try:
            return CraftingLink(
                relation_id=relation_id,
                recipe_id=recipe_id,
                direction=direction,
                relation_type=(
                    self._safe_text(edge.get("relation_type"))
                    or self._safe_text(recipe.get("relation_type"))
                    or RECIPE_RELATION_TYPE
                ),
                source_entity_id=source_id,
                target_entity_id=target_id,
                material_entity_id=source_id,
                product_entity_id=target_id,
                material_game_id=self._safe_text(
                    (ingredient or {}).get("game_id") or material.get("game_id")
                ),
                product_game_id=self._safe_text(
                    recipe.get("output_game_id") or product.get("game_id")
                ),
                material_name_zh=material_name_zh,
                material_name_en=material_name_en,
                product_name_zh=product_name_zh,
                product_name_en=product_name_en,
                quantity=self._positive_int(edge.get("quantity")),
                output_quantity=self._positive_int(
                    edge.get("output_quantity") or recipe.get("output_quantity")
                ),
                game_version=game_version,
                unlock_event_flag=event_flag,
                unlock_status=unlock_status,  # type: ignore[arg-type]
                unlock_entity_id=unlock_entity_id,
                source_refs=source_refs,
            )
        except (TypeError, ValueError) as exc:
            raise CraftingDataError(
                f"crafting relation cannot be projected: {relation_id}"
            ) from exc

    def _load_entities(self, entity_ids: Iterable[str]) -> dict[str, Mapping[str, Any]]:
        ids = tuple(dict.fromkeys(entity_ids))
        if not ids:
            return {}
        result: dict[str, Mapping[str, Any]] = {}
        method = getattr(self.repository, "get_entities_many", None)
        if callable(method):
            values = method(ids)
            if isinstance(values, Mapping):
                for entity_id, value in values.items():
                    mapped = self._as_mapping(value)
                    if mapped is not None:
                        result[str(entity_id)] = mapped
        method = getattr(self.repository, "get_entity", None)
        if callable(method):
            for entity_id in ids:
                if entity_id not in result:
                    value = self._as_mapping(method(entity_id))
                    if value is not None:
                        result[entity_id] = value
        return result

    @staticmethod
    def _recipe_edges(
        recipe: Mapping[str, Any],
        *,
        center_entity_id: str,
    ) -> tuple[Mapping[str, Any], ...]:
        values = recipe.get("ingredients", ())
        if isinstance(values, Mapping):
            values = (values,)
        edges: list[Mapping[str, Any]] = []
        for value in values if isinstance(values, (list, tuple, set, frozenset)) else ():
            mapped = CraftingService._as_mapping(value)
            if mapped is None:
                continue
            source_id = str(
                mapped.get("source_entity_id") or mapped.get("entity_id") or ""
            )
            target_id = str(
                mapped.get("target_entity_id") or recipe.get("output_entity_id") or ""
            )
            if source_id and target_id == center_entity_id:
                edges.append(
                    {
                        **mapped,
                        "source_entity_id": source_id,
                        "target_entity_id": target_id,
                        "output_quantity": mapped.get(
                            "output_quantity", recipe.get("output_quantity")
                        ),
                    }
                )
        return tuple(edges)

    @staticmethod
    def _matching_reverse_edge(
        recipe: Mapping[str, Any], center_entity_id: str
    ) -> Mapping[str, Any] | None:
        for key in ("ingredient", "edge"):
            mapped = CraftingService._as_mapping(recipe.get(key))
            if mapped is not None:
                source_id = str(mapped.get("source_entity_id") or "")
                if source_id == center_entity_id:
                    return {
                        **mapped,
                        "output_quantity": mapped.get(
                            "output_quantity", recipe.get("output_quantity")
                        ),
                    }
        for edge in CraftingService._mappings(recipe.get("ingredients", ())):
            if str(edge.get("source_entity_id") or edge.get("entity_id") or "") == center_entity_id:
                return {
                    **edge,
                    "source_entity_id": edge.get("source_entity_id") or edge.get("entity_id"),
                    "target_entity_id": edge.get("target_entity_id") or recipe.get("output_entity_id"),
                    "output_quantity": edge.get("output_quantity", recipe.get("output_quantity")),
                }
        return None

    @staticmethod
    def _matching_ingredient(
        recipe: Mapping[str, Any], source_entity_id: str
    ) -> Mapping[str, Any] | None:
        for value in CraftingService._mappings(recipe.get("ingredients", ())):
            value_id = str(value.get("source_entity_id") or value.get("entity_id") or "")
            if value_id == source_entity_id:
                return value
        return None

    def _source_refs(self, raw: Any) -> tuple[DetailSourceRef, ...]:
        if self.is_public_profile:
            return (self._public_release_source(),)
        values = (raw,) if isinstance(raw, Mapping) else raw
        sources: list[DetailSourceRef] = []
        for value in values if isinstance(values, (list, tuple, set, frozenset)) else ():
            mapped = self._as_mapping(value)
            if mapped is None:
                continue
            source_id = self._safe_text(mapped.get("source_id"))
            if not source_id:
                continue
            revision = self._safe_text(mapped.get("revision")) or self.build_id
            game_version = self._safe_text(mapped.get("game_version"))
            try:
                source = DetailSourceRef(
                    source_id=source_id,
                    revision=revision,
                    game_version=game_version,
                )
            except (TypeError, ValueError):
                source = DetailSourceRef(source_id=source_id, revision=self.build_id)
            if source not in sources:
                sources.append(source)
        return tuple(sources) or (self._build_source(),)

    def _public_release_source(self) -> DetailSourceRef:
        try:
            manifest = getattr(self.repository, "manifest", {})
        except Exception:
            manifest = {}
        release_id = self._safe_text(manifest.get("release_id")) or self.build_id
        return DetailSourceRef(source_id=f"release:{release_id}", revision=release_id)

    def _build_source(self) -> DetailSourceRef:
        return DetailSourceRef(source_id=f"build:{self.build_id}", revision=self.build_id)

    def _empty_response(
        self,
        request: CraftingRequest,
        *,
        status: Literal["empty", "restricted_by_profile", "unavailable", "error"],
        note: str,
    ) -> CraftingLinks:
        return CraftingLinks(
            build_id=self.build_id,
            profile=self.profile,
            entity_id=request.entity_id,
            direction=request.direction,
            game_version=request.game_version,
            status=status,
            relationship_state={
                "empty": "empty",
                "restricted_by_profile": "restricted",
                "unavailable": "unavailable",
                "error": "error",
            }[status],
            links=(),
            total_links=0,
            limit=request.limit,
            next_cursor=None,
            is_truncated=False,
            note=note,
        )

    @staticmethod
    def _coerce_request(
        request: CraftingRequest | Mapping[str, Any] | str,
    ) -> CraftingRequest:
        if isinstance(request, CraftingRequest):
            return request
        if isinstance(request, str):
            return CraftingRequest(entity_id=request)
        if isinstance(request, Mapping):
            return CraftingRequest.model_validate(request)
        model_dump = getattr(request, "model_dump", None)
        if callable(model_dump):
            return CraftingRequest.model_validate(model_dump(mode="python"))
        raise TypeError("crafting request must contain an entity_id")

    @classmethod
    def _safe_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text or cls._WINDOWS_PATH.search(text):
            return None if not text else "[redacted]"
        return text

    @staticmethod
    def _as_mapping(value: Any) -> Mapping[str, Any] | None:
        if isinstance(value, Mapping):
            return value
        model_dump = getattr(value, "model_dump", None)
        if callable(model_dump):
            dumped = model_dump(mode="python")
            return dumped if isinstance(dumped, Mapping) else None
        return None

    @classmethod
    def _mappings(cls, value: Any) -> tuple[Mapping[str, Any], ...]:
        if isinstance(value, Mapping):
            return (value,)
        if isinstance(value, (list, tuple, set, frozenset)):
            return tuple(
                mapped
                for item in value
                if (mapped := cls._as_mapping(item)) is not None
            )
        return ()

    @staticmethod
    def _int_value(value: Any) -> int | None:
        if value is None or type(value) is bool:
            return None
        try:
            result = int(value)
        except (TypeError, ValueError):
            return None
        return result if result >= 0 else None

    @staticmethod
    def _positive_int(value: Any) -> int:
        if type(value) is bool:
            raise ValueError("crafting quantity must be an integer")
        try:
            result = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("crafting quantity must be an integer") from exc
        if result <= 0:
            raise ValueError("crafting quantity must be positive")
        return result


CraftingLinksService = CraftingService
RecipeService = CraftingService


__all__ = [
    "CraftingDataError",
    "CraftingLinksService",
    "CraftingNotFound",
    "CraftingService",
    "RecipeService",
]
