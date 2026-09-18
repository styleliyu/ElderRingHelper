"""Read-only access to schema-v2 mechanical detail records."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import Any

from elden_rag.storage.repository import ReadOnlyRepository, RepositoryVersionError


class DetailReadOnlyRepository(ReadOnlyRepository):
    """Schema-v2 repository with the v1 query surface plus detail records."""

    _JSON_COLUMNS = {
        **ReadOnlyRepository._JSON_COLUMNS,
        "detail_records": frozenset(
            {
                "base_json",
                "multipliers_json",
                "scaling_json",
                "computed_json",
                "effects_json",
                "source_refs_json",
            }
        ),
        "recipes": frozenset({"source_refs_json"}),
        "recipe_ingredients": frozenset({"source_refs_json"}),
        "structured_entities": frozenset({"payload_json", "source_refs_json"}),
        "structured_facts": frozenset({"payload_json", "source_refs_json"}),
    }

    @property
    def database_schema_version(self) -> int:
        return 2

    def get_detail_record(
        self,
        entity_id: str,
        *,
        game_version: str | None = None,
        context: str | None = None,
        upgrade_level: int | None = None,
        affinity: str | None = None,
    ) -> dict[str, Any] | None:
        """Read the best matching normalized record for one entity.

        P5-T2 stores all upgrade levels and infusion mappings in one record,
        so an upgrade/affinity selector is a compatibility filter rather than
        a request for an unbounded row expansion.
        """

        clauses = ["build_id = ?", "entity_id = ?"]
        parameters: list[Any] = [self.build_id, entity_id]
        if self.public_only:
            clauses.append("visibility = 'public_only'")
        if game_version is not None:
            clauses.append("game_version = ?")
            parameters.append(game_version)
        if context is not None:
            if context not in {"shared", "pve", "pvp"}:
                raise ValueError("context must be shared, pve or pvp")
            clauses.append("context = ?")
            parameters.append(context)
        if upgrade_level is not None:
            if type(upgrade_level) is not int or upgrade_level < 0:
                raise ValueError("upgrade_level must be a non-negative integer")
            clauses.append("(upgrade_level IS NULL OR upgrade_level = ?)")
            parameters.append(upgrade_level)
        if affinity is not None:
            if not isinstance(affinity, str) or not affinity.strip():
                raise ValueError("affinity must be a non-empty string")
            clauses.append("(affinity IS NULL OR affinity = ?)")
            parameters.append(affinity)
        row = self._connection.execute(
            "SELECT * FROM detail_records WHERE "
            + " AND ".join(clauses)
            + " ORDER BY game_version, context, detail_record_id LIMIT 1",
            parameters,
        ).fetchone()
        return self._decode_row("detail_records", row) if row is not None else None

    def detail_records_for_entity(
        self,
        entity_id: str,
        *,
        game_version: str | None = None,
        context: str | None = None,
    ) -> tuple[dict[str, Any], ...]:
        clauses = ["build_id = ?", "entity_id = ?"]
        parameters: list[Any] = [self.build_id, entity_id]
        if self.public_only:
            clauses.append("visibility = 'public_only'")
        if game_version is not None:
            clauses.append("game_version = ?")
            parameters.append(game_version)
        if context is not None:
            if context not in {"shared", "pve", "pvp"}:
                raise ValueError("context must be shared, pve or pvp")
            clauses.append("context = ?")
            parameters.append(context)
        rows = self._connection.execute(
            "SELECT * FROM detail_records WHERE "
            + " AND ".join(clauses)
            + " ORDER BY game_version, context, detail_record_id",
            parameters,
        ).fetchall()
        return tuple(self._decode_row("detail_records", row) for row in rows)

    get_detail_records = detail_records_for_entity
    details_for_entity = detail_records_for_entity

    def detail_records_for_entities(
        self,
        entity_ids: Iterable[str],
        *,
        game_version: str | None = None,
        context: str | None = None,
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        ids = self._normalise_id_batch(entity_ids)
        grouped: dict[str, list[dict[str, Any]]] = {entity_id: [] for entity_id in ids}
        for batch in self._batches(ids):
            placeholders = ",".join("?" for _ in batch)
            clauses = [
                "d.build_id = ?",
                f"d.entity_id IN ({placeholders})",
            ]
            parameters: list[Any] = [self.build_id, *batch]
            if self.public_only:
                clauses.append("d.visibility = 'public_only'")
            if game_version is not None:
                clauses.append("d.game_version = ?")
                parameters.append(game_version)
            if context is not None:
                if context not in {"shared", "pve", "pvp"}:
                    raise ValueError("context must be shared, pve or pvp")
                clauses.append("d.context = ?")
                parameters.append(context)
            rows = self._connection.execute(
                "SELECT d.* FROM detail_records AS d WHERE "
                + " AND ".join(clauses)
                + " ORDER BY d.entity_id, d.game_version, d.context, d.detail_record_id",
                parameters,
            ).fetchall()
            for row in rows:
                value = self._decode_row("detail_records", row)
                entity_id = str(value.get("entity_id") or "")
                if entity_id in grouped:
                    grouped[entity_id].append(value)
        return {entity_id: tuple(grouped[entity_id]) for entity_id in ids}

    def iter_detail_records(self, *, limit: int | None = None):
        sql = "SELECT * FROM detail_records WHERE build_id = ?"
        parameters: list[Any] = [self.build_id]
        if self.public_only:
            sql += " AND visibility = 'public_only'"
        sql += " ORDER BY detail_record_id"
        if limit is not None:
            self._validate_limit(limit)
            sql += " LIMIT ?"
            parameters.append(limit)
        for row in self._connection.execute(sql, parameters):
            yield self._decode_row("detail_records", row)

    def counts(self) -> dict[str, int]:
        counts = super().counts()
        counts["detail_records"] = int(
            self._connection.execute(
                "SELECT COUNT(*) FROM detail_records WHERE build_id = ?"
                + (" AND visibility = 'public_only'" if self.public_only else ""),
                (self.build_id,),
            ).fetchone()[0]
        )
        if self._table_exists("recipes"):
            counts["recipes"] = int(
                self._connection.execute(
                    "SELECT COUNT(*) FROM recipes WHERE build_id = ?"
                    + (" AND visibility = 'public_only'" if self.public_only else ""),
                    (self.build_id,),
                ).fetchone()[0]
            )
        if self._table_exists("recipe_ingredients"):
            counts["recipe_ingredients"] = int(
                self._connection.execute(
                    "SELECT COUNT(*) FROM recipe_ingredients WHERE build_id = ?"
                    + (" AND visibility = 'public_only'" if self.public_only else ""),
                    (self.build_id,),
                ).fetchone()[0]
            )
        for table in ("structured_entities", "structured_facts"):
            if self._table_exists(table):
                counts[table] = int(
                    self._connection.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE build_id = ?"
                        + (" AND visibility = 'public_only'" if self.public_only else ""),
                        (self.build_id,),
                    ).fetchone()[0]
                )
        if self._table_exists("structured_issues"):
            counts["structured_issues"] = (
                0
                if self.public_only
                else int(
                    self._connection.execute(
                        "SELECT COUNT(*) FROM structured_issues WHERE build_id = ?",
                        (self.build_id,),
                    ).fetchone()[0]
                )
            )
        return counts

    def get_structured_entity(self, entity_key: str) -> dict[str, Any] | None:
        if not self._table_exists("structured_entities") or self.public_only:
            return None
        entity_key = self._require_text(entity_key, "entity_key")
        row = self._connection.execute(
            "SELECT * FROM structured_entities WHERE build_id = ? AND entity_key = ?",
            (self.build_id, entity_key),
        ).fetchone()
        return self._decode_row("structured_entities", row) if row is not None else None

    def structured_facts_for_entity(
        self,
        entity_key: str,
        *,
        direction: str = "both",
    ) -> tuple[dict[str, Any], ...]:
        if not self._table_exists("structured_facts") or self.public_only:
            return ()
        entity_key = self._require_text(entity_key, "entity_key")
        if direction == "outgoing":
            predicate = "source_entity_key = ?"
        elif direction == "incoming":
            predicate = "target_entity_key = ?"
        elif direction == "both":
            predicate = "(source_entity_key = ? OR target_entity_key = ?)"
        else:
            raise ValueError("direction must be outgoing, incoming or both")
        parameters: tuple[Any, ...] = (
            (self.build_id, entity_key, entity_key)
            if direction == "both"
            else (self.build_id, entity_key)
        )
        rows = self._connection.execute(
            "SELECT * FROM structured_facts WHERE build_id = ? AND "
            + predicate
            + " ORDER BY fact_type, source_entity_key, target_entity_key, fact_key",
            parameters,
        ).fetchall()
        return tuple(self._decode_row("structured_facts", row) for row in rows)

    def structured_issues(self) -> tuple[dict[str, Any], ...]:
        if not self._table_exists("structured_issues") or self.public_only:
            return ()
        rows = self._connection.execute(
            "SELECT * FROM structured_issues WHERE build_id = ? ORDER BY issue_kind, table_name, record_id, issue_key",
            (self.build_id,),
        ).fetchall()
        return tuple(dict(row) for row in rows)

    def get_recipe(
        self,
        recipe_id: str,
        *,
        include_ingredients: bool = True,
    ) -> dict[str, Any] | None:
        """Read one recipe aggregate and, by default, its material rows."""

        if not self._table_exists("recipes"):
            return None
        recipe_id = self._require_text(recipe_id, "recipe_id")
        clauses = ["build_id = ?", "recipe_id = ?"]
        parameters: list[Any] = [self.build_id, recipe_id]
        if self.public_only:
            clauses.append("visibility = 'public_only'")
        row = self._connection.execute(
            "SELECT * FROM recipes WHERE " + " AND ".join(clauses),
            parameters,
        ).fetchone()
        if row is None:
            return None
        value = self._decode_row("recipes", row)
        if include_ingredients:
            value["ingredients"] = self.ingredients_for_recipe(recipe_id)
        return value

    recipe_by_id = get_recipe

    def recipes_for_output(
        self,
        entity_id: str,
        *,
        game_version: str | None = None,
        include_ingredients: bool = True,
    ) -> tuple[dict[str, Any], ...]:
        """Return the recipes that produce an entity (product -> materials)."""

        if not self._table_exists("recipes"):
            return ()
        entity_id = self._require_text(entity_id, "entity_id")
        clauses = ["build_id = ?", "output_entity_id = ?"]
        parameters: list[Any] = [self.build_id, entity_id]
        self._append_game_version_filter(clauses, parameters, game_version)
        if self.public_only:
            clauses.append("visibility = 'public_only'")
        rows = self._connection.execute(
            "SELECT * FROM recipes WHERE "
            + " AND ".join(clauses)
            + " ORDER BY game_version, recipe_id",
            parameters,
        ).fetchall()
        values: list[dict[str, Any]] = []
        for row in rows:
            value = self._decode_row("recipes", row)
            if include_ingredients:
                value["ingredients"] = self.ingredients_for_recipe(value["recipe_id"])
            values.append(value)
        return tuple(values)

    recipes_for_product = recipes_for_output
    crafting_recipes_for_output = recipes_for_output

    def ingredients_for_recipe(
        self,
        recipe_id: str,
        *,
        game_version: str | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Return the positive material edges for one recipe in stable order."""

        if not self._table_exists("recipe_ingredients"):
            return ()
        recipe_id = self._require_text(recipe_id, "recipe_id")
        clauses = ["build_id = ?", "recipe_id = ?"]
        parameters: list[Any] = [self.build_id, recipe_id]
        self._append_game_version_filter(clauses, parameters, game_version)
        if self.public_only:
            clauses.append("visibility = 'public_only'")
        rows = self._connection.execute(
            "SELECT * FROM recipe_ingredients WHERE "
            + " AND ".join(clauses)
            + " ORDER BY relation_id",
            parameters,
        ).fetchall()
        return tuple(self._decode_row("recipe_ingredients", row) for row in rows)

    recipe_ingredients_for_recipe = ingredients_for_recipe
    recipe_edges_for_recipe = ingredients_for_recipe

    def recipes_for_ingredient(
        self,
        entity_id: str,
        *,
        game_version: str | None = None,
        include_ingredients: bool = True,
    ) -> tuple[dict[str, Any], ...]:
        """Return products that can be made from one material.

        The returned recipe row carries ``ingredient`` and ``edge`` aliases
        for the matching edge, so reverse lookup retains its quantity,
        output quantity, unlock state and source marker without losing the
        aggregate recipe fields.
        """

        if not self._table_exists("recipe_ingredients"):
            return ()
        entity_id = self._require_text(entity_id, "entity_id")
        clauses = ["i.build_id = ?", "i.source_entity_id = ?"]
        parameters: list[Any] = [self.build_id, entity_id]
        self._append_game_version_filter(clauses, parameters, game_version, column="i.game_version")
        if self.public_only:
            clauses.append("i.visibility = 'public_only'")
        rows = self._connection.execute(
            "SELECT i.* FROM recipe_ingredients AS i WHERE "
            + " AND ".join(clauses)
            + " ORDER BY i.game_version, i.recipe_id, i.relation_id",
            parameters,
        ).fetchall()
        values: list[dict[str, Any]] = []
        for row in rows:
            edge = self._decode_row("recipe_ingredients", row)
            recipe = self.get_recipe(edge["recipe_id"], include_ingredients=include_ingredients)
            if recipe is None:
                continue
            value = dict(recipe)
            value["ingredient"] = edge
            value["edge"] = edge
            value["ingredient_quantity"] = edge["quantity"]
            value["edge_source_refs"] = edge["source_refs"]
            # These flat aliases make the reverse result convenient for a
            # list renderer while the nested edge remains the canonical row.
            for key in (
                "relation_id",
                "source_entity_id",
                "target_entity_id",
                "relation_type",
                "quantity",
                "output_quantity",
            ):
                value[key] = edge[key]
            values.append(value)
        return tuple(values)

    recipes_for_material = recipes_for_ingredient
    crafting_recipes_for_ingredient = recipes_for_ingredient

    def recipe_edges_for_output(
        self,
        entity_id: str,
        *,
        game_version: str | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Return material -> product edges for an output entity."""

        return self._recipe_edges_for_endpoint(
            entity_id,
            endpoint_column="target_entity_id",
            game_version=game_version,
        )

    def recipe_edges_for_ingredient(
        self,
        entity_id: str,
        *,
        game_version: str | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Return material -> product edges for an ingredient entity."""

        return self._recipe_edges_for_endpoint(
            entity_id,
            endpoint_column="source_entity_id",
            game_version=game_version,
        )

    recipe_links_for_output = recipe_edges_for_output
    recipe_links_for_ingredient = recipe_edges_for_ingredient

    def crafting_links_for_entity(
        self,
        entity_id: str,
        *,
        game_version: str | None = None,
    ) -> dict[str, Any]:
        """Return both crafting directions from a single stable entity ID."""

        entity_id = self._require_text(entity_id, "entity_id")
        return {
            "entity_id": entity_id,
            "build_id": self.build_id,
            "produced_by": self.recipes_for_output(
                entity_id,
                game_version=game_version,
            ),
            "used_in": self.recipes_for_ingredient(
                entity_id,
                game_version=game_version,
            ),
        }

    get_crafting_links = crafting_links_for_entity
    get_recipe_links = crafting_links_for_entity

    def iter_recipes(self, *, limit: int | None = None):
        if not self._table_exists("recipes"):
            return
        sql = "SELECT * FROM recipes WHERE build_id = ?"
        parameters: list[Any] = [self.build_id]
        if self.public_only:
            sql += " AND visibility = 'public_only'"
        sql += " ORDER BY recipe_id"
        if limit is not None:
            self._validate_limit(limit)
            sql += " LIMIT ?"
            parameters.append(limit)
        for row in self._connection.execute(sql, parameters):
            yield self._decode_row("recipes", row)

    def iter_recipe_ingredients(self, limit: int | None = None):
        yield from self._iter_recipe_ingredients(limit=limit)

    def _iter_recipe_ingredients(self, *, limit: int | None = None):
        if not self._table_exists("recipe_ingredients"):
            return
        sql = "SELECT * FROM recipe_ingredients WHERE build_id = ?"
        parameters: list[Any] = [self.build_id]
        if self.public_only:
            sql += " AND visibility = 'public_only'"
        sql += " ORDER BY relation_id"
        if limit is not None:
            self._validate_limit(limit)
            sql += " LIMIT ?"
            parameters.append(limit)
        for row in self._connection.execute(sql, parameters):
            yield self._decode_row("recipe_ingredients", row)

    def _recipe_edges_for_endpoint(
        self,
        entity_id: str,
        *,
        endpoint_column: str,
        game_version: str | None,
    ) -> tuple[dict[str, Any], ...]:
        if not self._table_exists("recipe_ingredients"):
            return ()
        if endpoint_column not in {"source_entity_id", "target_entity_id"}:
            raise ValueError("unsupported recipe endpoint")
        entity_id = self._require_text(entity_id, "entity_id")
        clauses = ["build_id = ?", f"{endpoint_column} = ?"]
        parameters: list[Any] = [self.build_id, entity_id]
        self._append_game_version_filter(clauses, parameters, game_version)
        if self.public_only:
            clauses.append("visibility = 'public_only'")
        rows = self._connection.execute(
            "SELECT * FROM recipe_ingredients WHERE "
            + " AND ".join(clauses)
            + " ORDER BY game_version, recipe_id, relation_id",
            parameters,
        ).fetchall()
        return tuple(self._decode_row("recipe_ingredients", row) for row in rows)

    @staticmethod
    def _require_text(value: Any, field: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string")
        return value.strip()

    @staticmethod
    def _append_game_version_filter(
        clauses: list[str],
        parameters: list[Any],
        game_version: str | None,
        *,
        column: str = "game_version",
    ) -> None:
        if game_version is None:
            return
        if not isinstance(game_version, str) or not game_version.strip():
            raise ValueError("game_version must be a non-empty string")
        clauses.append(f"{column} = ?")
        parameters.append(game_version.strip())

    def _table_exists(self, table: str) -> bool:
        return (
            self._connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            ).fetchone()
            is not None
        )

    def _validate_database(self) -> None:
        row = self._connection.execute(
            "SELECT build_id, schema_version, manifest_sha256, manifest_json FROM build_manifest"
        ).fetchone()
        if row is None:
            raise RepositoryVersionError("database has no build_manifest row")
        if row["build_id"] != self.build_id or row["schema_version"] != 2:
            raise RepositoryVersionError(
                "database build ID or schema version does not match schema-v2 repository"
            )
        if self._current_manifest.get("schema_version") != 2:
            raise RepositoryVersionError("selected manifest is not schema version 2")
        if row["manifest_sha256"] != self._current_manifest.get("manifest_sha256"):
            raise RepositoryVersionError("database semantic manifest hash does not match current manifest")
        try:
            payload = json.loads(row["manifest_json"])
        except json.JSONDecodeError as exc:
            raise RepositoryVersionError("database manifest_json is invalid") from exc
        semantic_hash = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if semantic_hash != row["manifest_sha256"]:
            raise RepositoryVersionError("database semantic manifest hash is corrupt")
        if self._connection.execute("PRAGMA query_only").fetchone()[0] != 1:
            raise RepositoryVersionError("repository connection is not query-only")
        try:
            self._connection.execute("SELECT 1 FROM detail_records LIMIT 1").fetchone()
        except Exception as exc:
            raise RepositoryVersionError("schema-v2 database has no detail_records table") from exc
        options = self._current_manifest.get("options")
        if isinstance(options, dict) and options.get("crafting_enabled") is True:
            for table in ("recipes", "recipe_ingredients"):
                if not self._table_exists(table):
                    raise RepositoryVersionError(
                        f"crafting-enabled schema-v2 database has no {table} table"
                    )


DetailRepository = DetailReadOnlyRepository
SchemaV2Repository = DetailReadOnlyRepository
CraftingReadOnlyRepository = DetailReadOnlyRepository
RecipeReadOnlyRepository = DetailReadOnlyRepository


__all__ = [
    "DetailReadOnlyRepository",
    "DetailRepository",
    "SchemaV2Repository",
    "CraftingReadOnlyRepository",
    "RecipeReadOnlyRepository",
]
