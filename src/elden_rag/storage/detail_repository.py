"""Read-only access to schema-v2 mechanical detail records."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from functools import cached_property
from pathlib import Path
from typing import Any

from elden_rag.domain.equipment import FIELD_LABELS, NumericPredicate, matches_selection
from elden_rag.domain.weapon_scaling import requires_source_rows
from elden_rag.storage.armor_slots import SLOTS, reviewed_slot_changes
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT, display_configuration
from elden_rag.storage.equipment_sources import read_configuration_sources
from elden_rag.storage.guide_links import GuideArticle, GuideLink, GuideLinkIndex, guide_articles, guide_dataset_id
from elden_rag.storage.repository import ReadOnlyRepository, RepositoryVersionError
from elden_rag.storage.scaling_bundle import open_scaling_bundle
from elden_rag.storage.scaling_index import ScalingIndex
from elden_rag.storage.skill_owners import SkillBinding, SkillOwnerHit, SkillOwnerIndex, SkillOwnerMode
from elden_rag.storage.weapon_scaling import check_scaling_sources, matching_source_configurations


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
        "questlines": frozenset(
            {
                "character_names_json",
                "character_entity_ids_json",
                "source_refs_json",
                "field_evidence_json",
            }
        ),
        "quest_stages": frozenset(
            {
                "conditions_json",
                "state_changes_json",
                "location_names_json",
                "location_entity_ids_json",
                "rewards_json",
                "source_refs_json",
                "field_evidence_json",
            }
        ),
        "quest_mentions": frozenset({"payload_json"}),
        "quest_transitions": frozenset(
            {"condition_ids_json", "source_refs_json", "field_evidence_json"}
        ),
        "quest_dialogue_links": frozenset(
            {"source_refs_json", "field_evidence_json"}
        ),
        "quest_search_documents": frozenset(
            {
                "projection_fields_json",
                "evidence_levels_json",
                "source_labels_json",
            }
        ),
        "character_directory_reviews": frozenset({"evidence_ids_json"}),
        "character_relation_reviews": frozenset({"evidence_json", "source_refs_json"}),
    }

    def iter_character_factions(self):
        if self.public_only or not self._table_exists('character_factions'):
            return iter(())
        return iter(dict(row) for row in self._connection.execute(
            'SELECT entity_id,faction_id,label,affiliation,note,evidence_json FROM character_factions WHERE build_id=?',
            (self.build_id,),
        ).fetchall())

    def _article_member_ids(self, entity_id: str, entity: Mapping[str, Any] | None) -> tuple[str, ...]:
        options = self._current_manifest.get('options') or {}
        if (not self.public_only and options.get('entry_content') and entity
                and entity.get('identity_id') and entity.get('identity_primary')
                and entity['entity_type'] in {'character', 'boss', 'creature'}):
            return tuple(row[0] for row in self._connection.execute(
                "SELECT entity_id FROM entities WHERE build_id=? AND identity_id=? AND entity_type IN ('character','boss','creature') ORDER BY entity_id",
                (self.build_id, entity['identity_id']),
            ))
        return super()._article_member_ids(entity_id, entity)

    @property
    def database_schema_version(self) -> int:
        return 2

    def iter_guide_source_notices(self) -> Iterator[dict[str, Any]]:
        """Read only the source family and usage notices for this mounted guide."""
        if self.public_only or not self.is_mod_guide or not self.guide_dataset_id or self._closed:
            return
        for row in self._connection.execute(
            "SELECT source_id, license, usage_restrictions FROM main.sources WHERE build_id=? AND dataset=?",
            (self.build_id, self.guide_dataset_id),
        ):
            yield dict(row)

    def guide_articles(self, entity_ids: Iterable[str]) -> dict[str, GuideArticle]:
        """Read only the requested guide endpoints, using the detail reader's language proof."""
        if self.public_only or not self.is_mod_guide or not self.guide_dataset_id or self._closed:
            return {}
        release = self.manifest.get("options", {}).get("detail_game_version")
        if not isinstance(release, str) or not release.strip():
            return {}
        articles = {}
        for batch in self._batches(self._normalise_id_batch(entity_ids)):
            articles.update(guide_articles(self._connection, self.build_id, self.guide_dataset_id, release, batch))
        return articles

    def guide_links(self, entity_id: str | None = None) -> tuple[GuideLink, ...]:
        """Return reviewed text links only from this repository's guide build."""
        if self.public_only or not self.is_mod_guide or self._closed:
            return ()
        index = self._guide_link_index
        if index is None:
            with self._conn_lock:
                if self._closed or self.guide_dataset_id is None:
                    return ()
                index = self._guide_link_index
                if index is None:
                    index = GuideLinkIndex.load(self._connection, self.build_id, self.guide_dataset_id)
                    self._guide_link_index = index
        return index.links if entity_id is None else index.by_entity.get(entity_id, ())

    def enrichments_for_entity(self, entity_id: str) -> tuple[dict[str, Any], ...]:
        if self.public_only:
            return ()
        if not self._table_exists("entry_enrichments"):
            return ()
        rows = self._connection.execute(
            "SELECT section_json FROM entry_enrichments WHERE entity_id=? AND build_id=? "
            "AND visibility='local_only' ORDER BY kind", (entity_id, self.build_id),
        ).fetchall()
        return tuple(json.loads(row[0]) for row in rows)

    def _has_character_review_table(self) -> bool:
        cached = getattr(self, "_character_review_table_available", None)
        if cached is None:
            cached = self._connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'character_directory_reviews'"
            ).fetchone() is not None
            self._character_review_table_available = cached
        return cached

    def overlay_npc_roles(self) -> Iterator[tuple[str, str, str | None, int]]:
        """Only the verified, attached baseline may supply roles for matched NPCs."""
        if not self._overlay_mode:
            return
        rows = self._connection.execute(
            """SELECT e.entity_id, b.entity_type, b.identity_id, b.identity_primary
               FROM entities e
               JOIN main.ov_members m ON m.entity_id=e.entity_id
               JOIN base.entities b ON b.build_id=? AND b.entity_id=COALESCE(m.base_entity_id,m.entity_id)
               WHERE e.build_id=? AND m.mapping_status='matched' AND e.entity_type='npc'
                 AND b.name_zh=e.name_zh AND e.name_zh<>''
                 AND b.entity_type IN ('character','boss','creature')""",
            (self._overlay_base_info["build_id"], self.build_id),
        )
        for eid, role, identity, primary in rows:
            yield eid, role, identity, primary

    def character_directory_reviews(self) -> dict[str, dict[str, Any]]:
        """Build-bound classifications; local source locators never enter public responses."""

        if not self._has_character_review_table():
            return {}
        rows = self._connection.execute(
            "SELECT * FROM character_directory_reviews WHERE build_id = ? ORDER BY entity_id",
            (self.build_id,),
        ).fetchall()
        reviews = {
            row["entity_id"]: self._decode_row("character_directory_reviews", row)
            for row in rows
        }
        if self.public_only:
            return {
                entity_id: {"classification": row["classification"], "relation_review": "pending"}
                for entity_id, row in reviews.items()
            }
        return reviews

    def get_relation(self, relationship_id: str) -> dict[str, Any] | None:
        baseline = super().get_relation(relationship_id)
        if baseline is not None or self.public_only or not self._has_character_review_table():
            return baseline
        row = self._connection.execute(
            "SELECT * FROM character_relation_reviews WHERE build_id = ? AND relationship_id = ?",
            (self.build_id, relationship_id),
        ).fetchone()
        return self._decode_row("character_relation_reviews", row) if row is not None else None

    def relations_for_entities(
        self, entity_ids: Iterable[str], *, limit: int = 10000
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        ids = self._normalise_id_batch(entity_ids)
        baseline = super().relations_for_entities(ids, limit=limit)
        if self.public_only or not self._has_character_review_table():
            return baseline
        grouped = {entity_id: list(baseline[entity_id]) for entity_id in ids}
        for batch in self._batches(ids):
            placeholders = ",".join("?" for _ in batch)
            rows = self._connection.execute(
                f"SELECT * FROM character_relation_reviews WHERE build_id = ? "
                f"AND (source_entity_id IN ({placeholders}) OR target_entity_id IN ({placeholders})) "
                "ORDER BY relationship_id",
                (self.build_id, *batch, *batch),
            ).fetchall()
            for row in rows:
                value = self._decode_row("character_relation_reviews", row)
                for entity_id in {value["source_entity_id"], value["target_entity_id"]}.intersection(grouped):
                    if len(grouped[entity_id]) < limit and all(
                        item["relationship_id"] != value["relationship_id"] for item in grouped[entity_id]
                    ):
                        grouped[entity_id].append(value)
        return {
            entity_id: tuple(sorted(grouped[entity_id], key=lambda row: row["relationship_id"]))
            for entity_id in ids
        }

    def relations_for_entity(self, entity_id: str, *, limit: int = 100) -> tuple[dict[str, Any], ...]:
        return self.relations_for_entities((entity_id,), limit=limit)[entity_id]

    adjacent_relations_for_entity = relations_for_entity

    def relation_count(self) -> int:
        baseline = super().relation_count()
        if self.public_only or not self._has_character_review_table():
            return baseline
        return baseline + int(self._connection.execute(
            "SELECT COUNT(*) FROM character_relation_reviews WHERE build_id = ?", (self.build_id,)
        ).fetchone()[0])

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
        members = self.article_member_ids(entity_id)
        clauses = ["build_id = ?", "entity_id IN (" + ','.join('?' for _ in members) + ')']
        parameters: list[Any] = [self.build_id, *members]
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

    def iter_catalog_geography(self):
        if self.public_only or not self._table_exists("entry_enrichments"):
            return
        for row in self._connection.execute(
            "SELECT entity_id, section_json FROM entry_enrichments "
            "WHERE build_id=? AND visibility='local_only' AND kind='geography' ORDER BY entity_id",
            (self.build_id,),
        ):
            yield row[0], (json.loads(row[1]).get("data") or {}).get("links", [])

    def iter_catalog_mod_diff(self):
        if self.public_only or not self._table_exists("entry_enrichments"):
            return
        for row in self._connection.execute(
            "SELECT ee.entity_id, json_extract(ee.section_json, '$.data.status') "
            "FROM entry_enrichments AS ee "
            "JOIN entities AS e ON e.build_id = ee.build_id AND e.entity_id = ee.entity_id "
            "WHERE ee.build_id=? AND ee.visibility='local_only' AND ee.kind='dataset_diff' "
            "AND (e.identity_primary = 1 OR e.identity_id IS NULL OR e.identity_id NOT LIKE '%:goods-appearance:%') "
            "ORDER BY ee.entity_id",
            (self.build_id,),
        ):
            if row[1]:
                yield row[0], str(row[1])

    def iter_catalog_armor_slots(self):
        if self.public_only:
            return
        changes = reviewed_slot_changes(self)
        for row in self._connection.execute(
            "SELECT entity_id,CASE WHEN json_type(base_json,'$.slots')='object' "
            "THEN json_extract(base_json,'$.slots') END FROM detail_records "
            "WHERE build_id=? AND detail_kind='armor'", (self.build_id,),
        ):
            if row[0] in changes:
                slot = changes[row[0]]
                if slot is not None:
                    yield {'entity_id': row[0], 'slots': {part: part == slot for part in SLOTS}}
                continue
            yield {'entity_id': row[0], 'slots': json.loads(row[1] or '{}')}

    _armor_slot_ids: dict[str, frozenset[str]] | None = None

    def eligible_armor_slots(self, slots: Sequence[str]) -> frozenset[str] | None:
        """None denotes a mount with no usable slot evidence, distinct from an empty match."""
        if self.public_only:
            return None
        if not slots:
            return frozenset()
        with self._conn_lock:
            if self._closed:
                raise RepositoryVersionError("armor slot lookup on a closed repository")
            if self._armor_slot_ids is None:
                groups: dict[str, set[str]] = {}
                for row in self.iter_catalog_armor_slots():
                    for key, equipped in row["slots"].items():
                        if equipped is True and key in {"head", "body", "arms", "legs"}:
                            groups.setdefault(key, set()).add(row["entity_id"])
                self._armor_slot_ids = {key: frozenset(ids) for key, ids in groups.items()}
            index = self._armor_slot_ids
        if not index:
            return None
        return frozenset().union(*(index.get(slot, ()) for slot in slots))

    def _decode_row(self, table: str, row: sqlite3.Row) -> dict[str, Any]:
        values = super()._decode_row(table, row)
        if table == "detail_records":
            comp = values.get("computed")
            if isinstance(comp, dict) and comp.get("_ov_patch") == 1:
                from elden_rag.storage.overlay import merge_equipment_computed_dict
                values["computed"] = merge_equipment_computed_dict(
                    comp.get("base"),
                    comp.get("meta"),
                    comp.get("ov"),
                    comp.get("rm"),
                    values.get("source_refs") or (),
                )
        return values

    def iter_catalog_weapons(self):
        """Read only the fields and base variant used by catalog facets."""
        if self.public_only:
            return
        if getattr(self, "_overlay_mode", False):
            for rec in self.iter_detail_records():
                if rec["detail_kind"] not in ("weapon", "shield", "ammo"):
                    continue
                base = rec.get("base") or {}
                cats = base.get("categories") or {}
                rows = ((rec.get("computed") or {}).get("equipment") or {}).get("rows") or ()
                base_rows = [
                    r for r in rows
                    if (r.get("affinity") in ("standard", None)) and r.get("upgrade_level") == 0
                ]
                yield {
                    "entity_id": rec["entity_id"],
                    "detail_kind": rec["detail_kind"],
                    "context": rec["context"],
                    "base": {"categories": {"weapon_type": cats.get("weapon_type")}, "weight": base.get("weight")},
                    "computed": {"equipment": {"rows": base_rows}},
                }
            return
        for row in self._connection.execute(
            """
            SELECT entity_id,
                   detail_kind, context,
                   json_extract(base_json, '$.categories.weapon_type') AS weapon_type,
                   json_extract(base_json, '$.weight') AS weight,
                   (SELECT json_group_array(json(v.value))
                    FROM json_each(d.computed_json, '$.equipment.rows') AS v
                    WHERE (json_extract(v.value, '$.affinity')='standard' OR json_extract(v.value, '$.affinity') IS NULL)
                      AND json_extract(v.value, '$.upgrade_level')=0) AS equipment_rows
            FROM detail_records AS d WHERE build_id=? AND detail_kind IN ('weapon','shield','ammo')
            ORDER BY detail_record_id
            """,
            (self.build_id,),
        ):
            yield {"entity_id": row["entity_id"], "detail_kind": row["detail_kind"], "context": row["context"],
                   "base": {"categories": {"weapon_type": row["weapon_type"]}, "weight": row["weight"]},
                   "computed": {"equipment": {"rows": json.loads(row["equipment_rows"])}}}

    def entity_weights(self, entity_ids: frozenset[str], contexts: frozenset[str]) -> dict[str, float]:
        if self.public_only:
            return {}
        return {row[0]: float(row[1]) for row in self._connection.execute(
            "SELECT entity_id,MIN(json_extract(base_json,'$.weight')) FROM detail_records "
            "WHERE build_id=? AND entity_id IN (SELECT value FROM json_each(?)) "
            "AND context IN (SELECT value FROM json_each(?)) "
            "AND json_type(base_json,'$.weight') IN ('integer','real') GROUP BY entity_id",
            (self.build_id, json.dumps(sorted(entity_ids)), json.dumps(sorted(contexts))))}

    @property
    def prepared_equipment_filtering(self) -> bool:
        projection = getattr(self, '_serving_reads', None)
        return projection is not None and projection.kind == 'detail'

    def configuration_sources(
        self, rows_by_entity: Mapping[str, Sequence[Mapping[str, Any]]],
    ) -> dict[str, tuple[tuple[dict[str, Any], ...], ...]]:
        """Return row-level provenance in page order, leaving unverified positions empty."""
        sources = read_configuration_sources(self, rows_by_entity)
        return check_scaling_sources(self, rows_by_entity, sources)

    def matching_equipment_configurations(
        self, *, branches: Sequence[Sequence[NumericPredicate]], manual: Sequence[NumericPredicate],
        entity_ids: frozenset[str], contexts: frozenset[str], include_configurations: bool = True,
        selected: Mapping[str, str | int] | None = None,
    ) -> tuple[dict[str, tuple[dict[str, Any], ...]], frozenset[str]]:
        """Filter the stored complete configurations without retaining a second numeric index."""
        if selected and requires_source_rows(selected):
            return matching_source_configurations(
                self, branches=branches, manual=manual, entity_ids=entity_ids, contexts=contexts,
                include_configurations=include_configurations, selected=selected,
            )
        if self.public_only:
            return {}, frozenset()
        projection = getattr(self, '_serving_reads', None)
        if projection is not None and projection.kind == 'detail':
            return projection.equipment(branches=branches, manual=manual, entity_ids=entity_ids,
                                        contexts=contexts, include_configurations=include_configurations,
                                        selected=selected)
        if getattr(self, "_overlay_mode", False):
            equipment_ids = frozenset(row[0] for row in self._connection.execute(
                "SELECT DISTINCT entity_id FROM detail_records WHERE build_id=? AND detail_kind IN ('weapon','shield','ammo')",
                (self.build_id,),
            ))
            matches_ov: dict[str, list[dict[str, Any]]] = {}
            by_ent = self.detail_records_for_entities(entity_ids)
            for eid, recs in by_ent.items():
                for rec in recs:
                    if (eid not in entity_ids or rec["entity_id"] != eid or rec["context"] not in contexts
                            or rec["detail_kind"] not in ("weapon", "shield", "ammo")):
                        continue
                    for values in ((rec.get("computed") or {}).get("equipment") or {}).get("rows") or ():
                        if selected and not matches_selection(values, selected):
                            continue
                        if not all(p.matches(values) for p in manual):
                            continue
                        if branches:
                            hits = [i for i, branch in enumerate(branches) if all(p.matches(values) for p in branch)]
                            if not hits:
                                continue
                        else:
                            hits = []
                        if not include_configurations:
                            matches_ov[eid] = []
                            break
                        configs = matches_ov.setdefault(eid, [])
                        if len(configs) < DISPLAY_LIMIT:
                            configs.append(display_configuration(rec["context"], values, hits))
            return {eid: tuple(rows) for eid, rows in matches_ov.items()}, equipment_ids

        def predicate_sql(predicate: NumericPredicate) -> tuple[str, list[Any]]:
            if predicate.field not in FIELD_LABELS:
                raise ValueError('unsupported numeric field')
            path = '$.' + predicate.field
            if predicate.operator == 'between':
                return "json_type(v.value,?) IN ('integer','real') AND json_extract(v.value,?) BETWEEN ? AND ?", [path, path, predicate.value, predicate.upper]
            if predicate.operator == 'not_gt':
                return "(COALESCE(json_type(v.value,?), '') NOT IN ('integer','real') OR json_extract(v.value,?) <= ?)", [path, path, predicate.value]
            operator = {'gt': '>', 'lt': '<', 'eq': '='}[predicate.operator]
            return "json_type(v.value,?) IN ('integer','real') AND json_extract(v.value,?)" + operator + '?', [path, path, predicate.value]

        args = [self.build_id, json.dumps(sorted(entity_ids)), json.dumps(sorted(contexts))]
        checks = []
        for key, value in (selected or {}).items():
            path = "$." + key
            checks.append("json_type(v.value,?)=? AND json_extract(v.value,?)=?")
            args.extend([path, "integer" if type(value) is int else "text", path, value])
        for predicate in manual:
            check, params = predicate_sql(predicate)
            checks.append('(' + check + ')')
            args.extend(params)
        alternatives = []
        for branch in branches:
            parts = []
            for predicate in branch:
                check, params = predicate_sql(predicate)
                parts.append('(' + check + ')')
                args.extend(params)
            alternatives.append('(' + (' AND '.join(parts) or '1') + ')')
        if alternatives:
            checks.append('(' + ' OR '.join(alternatives) + ')')
        where = ' AND ' + ' AND '.join(checks) if checks else ''
        equipment_ids = frozenset(row[0] for row in self._connection.execute(
            "SELECT DISTINCT entity_id FROM detail_records WHERE build_id=? AND detail_kind IN ('weapon','shield','ammo')",
            (self.build_id,),
        ))
        matches: dict[str, list[dict[str, Any]]] = {}
        columns = 'd.entity_id,d.context,v.value' if include_configurations else 'DISTINCT d.entity_id'
        for row in self._connection.execute(
            'SELECT ' + columns + " FROM detail_records d, json_each(d.computed_json,'$.equipment.rows') v "
            "WHERE d.build_id=? AND d.entity_id IN (SELECT value FROM json_each(?)) "
            "AND d.context IN (SELECT value FROM json_each(?)) AND d.detail_kind IN ('weapon','shield','ammo')" + where,
            args,
        ):
            if not include_configurations:
                matches[row[0]] = []
                continue
            configs = matches.setdefault(row[0], [])
            if len(configs) >= DISPLAY_LIMIT:
                continue
            values = json.loads(row[2])
            hits = [i for i, branch in enumerate(branches) if all(p.matches(values) for p in branch)]
            configs.append(display_configuration(row[1], values, hits))
        return {eid: tuple(rows) for eid, rows in matches.items()}, equipment_ids

    def shared_weapon_types(self, members: Sequence[str], game_version: str) -> dict[str, int]:
        if self.public_only or self._overlay_mode or not members:
            return {}
        rows = self._ro_conn().execute(
            """
            SELECT entity_id, json_extract(base_json, '$.categories.weapon_type')
            FROM detail_records
            WHERE build_id=? AND game_version=? AND visibility='local_only'
              AND detail_kind='weapon' AND context='shared'
              AND affinity IS NULL AND upgrade_level IS NULL
              AND entity_id IN (SELECT value FROM json_each(?))
            GROUP BY entity_id
            HAVING count(*)=1 AND json_type(base_json, '$.categories.weapon_type')='integer'
            """,
            (self.build_id, game_version, json.dumps(members)),
        )
        return {member: kind for member, kind in rows if type(kind) is int and kind > 0}

    def eligible_weapon_types(self, weapon_types: Sequence[int]) -> frozenset[str]:
        if self.public_only or not weapon_types:
            return frozenset()
        # Detail rows are immutable for this mount. Group all types on the first
        # lookup so repeated requests avoid decoding the overlay's JSON view.
        with self._conn_lock:
            if self._closed:
                raise RepositoryVersionError("weapon type lookup on a closed repository")
            if self._weapon_type_ids is None:
                groups: dict[int, set[str]] = {}
                rows = self._connection.execute(
                    "SELECT entity_id, json_extract(base_json,'$.categories.weapon_type') "
                    "FROM detail_records WHERE build_id=? AND detail_kind IN ('weapon','shield','ammo')",
                    (self.build_id,),
                )
                for entity_id, kind in rows:
                    if isinstance(kind, int):
                        groups.setdefault(kind, set()).add(entity_id)
                self._weapon_type_ids = {k: frozenset(ids) for k, ids in groups.items()}
            index = self._weapon_type_ids
        return frozenset().union(*(index.get(kind, ()) for kind in weapon_types))

    _weapon_type_ids: dict[int, frozenset[str]] | None = None
    _skill_owner_index: SkillOwnerIndex | None = None
    _scaling_index: ScalingIndex | None = None

    def attach_scaling_bundle(self, manifest: Path, sha256: str) -> bool:
        with self._conn_lock:
            if self._closed or self._scaling_index is not None:
                raise RepositoryVersionError("scaling attachment requires an open, unbound detail repository")
        # Overlay validation can acquire _conn_lock to create a thread-local reader.
        index = open_scaling_bundle(self, manifest, sha256)
        if index is None:
            return False
        with self._conn_lock:
            if not self._closed and self._scaling_index is None:
                self._scaling_index = index
                return True
        index.close()
        raise RepositoryVersionError("detail repository changed while attaching the scaling index")

    def eligible_skill_owners(
        self, skill_ids: Sequence[str], *, mode: SkillOwnerMode = "any",
    ) -> dict[str, tuple[SkillOwnerHit, ...]] | None:
        """Match any exact skill or ash ID. None indicates unavailable evidence for this mode."""
        if mode not in ("any", "default", "compatible"):
            raise ValueError("unsupported skill owner mode")
        if isinstance(skill_ids, (str, bytes)):
            raise ValueError("skill_ids must be a sequence of non-empty IDs")
        ids = {self._require_text(k, "skill_id") for k in skill_ids}
        if not ids:
            return {}
        if self.public_only:
            return None
        return self._skill_owners().find(ids, mode)

    def equipment_with_skill_bindings(
        self, *, mode: SkillOwnerMode, exclude: Sequence[str] = (),
    ) -> frozenset[str] | None:
        """Equipment with at least one confirmed record, independent of a named ability."""
        if mode not in ("default", "compatible"):
            raise ValueError("expected a specific skill binding type")
        if self.public_only:
            return None
        index = self._skill_owners()
        if mode not in index.available:
            return None
        return frozenset(
            owner for hit, owners in index.owners.items()
            if hit.mode == mode and hit.skill_id not in exclude for owner in owners
        )

    def eligible_weapon_ashes(self, weapon_id: str) -> frozenset[str] | None:
        """Return the compatible ash IDs from this build's skill bindings."""
        weapon_id = self._require_text(weapon_id, "weapon_id")
        if self.public_only:
            return None
        return self._skill_owners().ashes_for_weapon(weapon_id)

    def skill_bindings(
        self, members: set[str], *, incoming: bool, compatible: bool,
    ) -> tuple[SkillBinding, ...] | None:
        if self.public_only or getattr(self, "is_mod_guide", False):
            return None
        return self._skill_owners().bindings(members, incoming=incoming, compatible=compatible)

    def _skill_owners(self) -> SkillOwnerIndex:
        with self._conn_lock:
            if self._closed:
                raise RepositoryVersionError("skill lookup on a closed repository")
            index = SkillOwnerIndex.for_repository(self, self._skill_owner_index)
            # A rollback to a savepoint can invalidate a transaction's view.
            self._skill_owner_index = None if self._connection.in_transaction else index
            return index

    def close(self) -> None:
        try:
            super().close()
        finally:
            self._weapon_type_ids = None
            self._skill_owner_index = None
            self._guide_link_index = None
            self._armor_slot_ids = None
            scaling, self._scaling_index = self._scaling_index, None
            if scaling is not None:
                scaling.close()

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
        for table in ("structured_entities", "structured_facts", "entry_enrichments"):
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
        for table in (
            "questlines",
            "questline_characters",
            "quest_stages",
            "quest_mentions",
            "quest_transitions",
            "quest_dialogue_links",
            "quest_search_documents",
        ):
            if self._table_exists(table):
                visibility = " AND visibility = 'public_only'" if self.public_only else ""
                counts[table] = int(
                    self._connection.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE build_id = ?" + visibility,
                        (self.build_id,),
                    ).fetchone()[0]
                )
        return counts

    @property
    def quest_search_enabled(self) -> bool:
        """Whether the selected immutable build contains the opt-in projection."""

        if not self._table_exists("quest_search_documents"):
            return False
        options = self.manifest.get("options")
        return isinstance(options, dict) and bool(
            options.get("quest_search_enabled", options.get("quest_enabled", False))
        )

    def search_quest_projection(
        self,
        terms: Iterable[str] | str,
        *,
        scope: str = "all",
        limit: int = 200,
        require_all_terms: bool = False,
        public_only: bool = False,
    ) -> tuple[dict[str, Any], ...]:
        """Return bounded, release-filtered rows from the controlled projection."""

        if not self._table_exists("quest_search_documents"):
            return ()
        self._validate_limit(limit)
        if isinstance(terms, str):
            values = (terms,)
        else:
            values = tuple(terms)
        normalized = tuple(
            dict.fromkeys(
                " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())
                for value in values
                if " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())
            )
        )
        if not normalized:
            return ()
        if scope not in {"all", "base", "dlc"}:
            raise ValueError("scope must be all, base or dlc")

        clauses = ["build_id = ?"]
        parameters: list[Any] = [self.build_id]
        term_clauses: list[str] = []
        for value in normalized:
            escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            term_clauses.append("search_text LIKE ? ESCAPE '\\'")
            parameters.append(f"%{escaped}%")
        clauses.append(
            "(" + (" AND " if require_all_terms else " OR ").join(term_clauses) + ")"
        )
        if scope != "all":
            clauses.append("scope = ?")
            parameters.append("dlc" if scope == "dlc" else "base_game")
        if self.public_only or public_only:
            clauses.append("visibility = 'public_only'")
        parameters.append(limit)
        rows = self._connection.execute(
            "SELECT * FROM quest_search_documents WHERE "
            + " AND ".join(clauses)
            + " ORDER BY CASE WHEN stage_id IS NULL THEN 0 ELSE 1 END, quest_id, stage_id, entity_id LIMIT ?",
            parameters,
        ).fetchall()
        return tuple(self._decode_row("quest_search_documents", row) for row in rows)

    _QUEST_TABLES = frozenset(
        {
            "questlines",
            "questline_characters",
            "quest_stages",
            "quest_transitions",
            "quest_dialogue_links",
        }
    )

    def questline_storage_status(self) -> str:
        """Return ``available`` or ``unavailable`` without exposing SQL errors."""

        return (
            "available"
            if all(self._table_exists(table) for table in self._QUEST_TABLES)
            else "unavailable"
        )

    def questline_status_for_character(self, entity_id: str) -> str:
        """Distinguish empty public data from rows hidden by the profile."""

        if self.questline_storage_status() == "unavailable":
            return "unavailable"
        entity_id = self._require_text(entity_id, "entity_id")
        base = (
            "FROM questline_characters AS c "
            "JOIN questlines AS q ON q.build_id = c.build_id AND q.quest_id = c.quest_id "
            "WHERE c.build_id = ? AND c.character_entity_id = ?"
        )
        total = int(
            self._connection.execute(
                "SELECT COUNT(*) " + base,
                (self.build_id, entity_id),
            ).fetchone()[0]
        )
        if total == 0:
            return "empty"
        if not self.public_only:
            return "available"
        visible = int(
            self._connection.execute(
                "SELECT COUNT(*) "
                + base
                + " AND c.visibility = 'public_only' AND q.visibility = 'public_only'",
                (self.build_id, entity_id),
            ).fetchone()[0]
        )
        return "available" if visible else "restricted"

    def questlines_for_character(
        self,
        entity_id: str,
        *,
        limit: int = 50,
    ) -> tuple[dict[str, Any], ...]:
        if self.questline_storage_status() == "unavailable":
            return ()
        self._validate_limit(limit)
        entity_id = self._require_text(entity_id, "entity_id")
        visibility = (
            " AND c.visibility = 'public_only' AND q.visibility = 'public_only'"
            if self.public_only
            else ""
        )
        rows = self._connection.execute(
            "SELECT q.* FROM questlines AS q "
            "JOIN questline_characters AS c "
            "ON c.build_id = q.build_id AND c.quest_id = q.quest_id "
            "WHERE q.build_id = ? AND c.character_entity_id = ?"
            + visibility
            + " ORDER BY q.scope, q.quest_id LIMIT ?",
            (self.build_id, entity_id, limit),
        ).fetchall()
        return tuple(self._decode_row("questlines", row) for row in rows)

    questlines_for_entity = questlines_for_character
    get_questlines_for_character = questlines_for_character

    def questline_by_id(self, quest_id: str) -> dict[str, Any] | None:
        if self.questline_storage_status() == "unavailable":
            return None
        quest_id = self._require_text(quest_id, "quest_id")
        clauses = ["build_id = ?", "quest_id = ?"]
        parameters: list[Any] = [self.build_id, quest_id]
        if self.public_only:
            clauses.append("visibility = 'public_only'")
        row = self._connection.execute(
            "SELECT * FROM questlines WHERE " + " AND ".join(clauses),
            parameters,
        ).fetchone()
        return self._decode_row("questlines", row) if row is not None else None

    get_questline = questline_by_id

    def quest_stages_for_quest(
        self,
        quest_id: str,
        *,
        limit: int = 1000,
    ) -> tuple[dict[str, Any], ...]:
        if self.questline_storage_status() == "unavailable":
            return ()
        self._validate_limit(limit)
        quest_id = self._require_text(quest_id, "quest_id")
        visibility = " AND visibility = 'public_only'" if self.public_only else ""
        rows = self._connection.execute(
            "SELECT * FROM quest_stages WHERE build_id = ? AND quest_id = ?"
            + visibility
            + " ORDER BY display_order, stage_id LIMIT ?",
            (self.build_id, quest_id, limit),
        ).fetchall()
        return tuple(self._decode_row("quest_stages", row) for row in rows)

    def quest_mentions_for_stage(self, stage_id: str) -> tuple[dict[str, Any], ...]:
        """Old immutable builds have no spans and remain readable."""
        if not self._table_exists("quest_mentions"):
            return ()
        visibility = " AND visibility = 'public_only'" if self.public_only else ""
        rows = self._connection.execute(
            "SELECT payload_json FROM quest_mentions WHERE build_id = ? AND stage_id = ?"
            + visibility + " ORDER BY field_path, start",
            (self.build_id, self._require_text(stage_id, "stage_id")),
        ).fetchall()
        return tuple(json.loads(row[0]) for row in rows)

    get_quest_stages = quest_stages_for_quest

    def quest_transitions_for_quest(
        self,
        quest_id: str,
        *,
        limit: int = 2000,
    ) -> tuple[dict[str, Any], ...]:
        if self.questline_storage_status() == "unavailable":
            return ()
        self._validate_limit(limit)
        quest_id = self._require_text(quest_id, "quest_id")
        visibility = " AND visibility = 'public_only'" if self.public_only else ""
        rows = self._connection.execute(
            "SELECT * FROM quest_transitions WHERE build_id = ? AND quest_id = ?"
            + visibility
            + " ORDER BY from_stage_id, transition_type, transition_id LIMIT ?",
            (self.build_id, quest_id, limit),
        ).fetchall()
        return tuple(self._decode_row("quest_transitions", row) for row in rows)

    get_quest_transitions = quest_transitions_for_quest

    def quest_dialogue_links_for_quest(
        self,
        quest_id: str,
        *,
        limit: int = 2000,
    ) -> tuple[dict[str, Any], ...]:
        if self.questline_storage_status() == "unavailable":
            return ()
        self._validate_limit(limit)
        quest_id = self._require_text(quest_id, "quest_id")
        visibility = " AND d.visibility = 'public_only'" if self.public_only else ""
        rows = self._connection.execute(
            "SELECT d.* FROM quest_dialogue_links AS d "
            "JOIN quest_stages AS s ON s.build_id = d.build_id AND s.stage_id = d.stage_id "
            "WHERE d.build_id = ? AND s.quest_id = ?"
            + visibility
            + " ORDER BY d.stage_id, d.dialogue_link_id LIMIT ?",
            (self.build_id, quest_id, limit),
        ).fetchall()
        return tuple(self._decode_row("quest_dialogue_links", row) for row in rows)

    get_quest_dialogue_links = quest_dialogue_links_for_quest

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

    @cached_property
    def crafting_members(self) -> frozenset[str] | None:
        """All recipe endpoints of this immutable build, or unknown when access is limited."""
        if self.public_only or not all(self._table_exists(t) for t in ("recipes", "recipe_ingredients")):
            return None
        rows = self._connection.execute(
            "SELECT output_entity_id FROM recipes WHERE build_id = ? "
            "UNION ALL SELECT source_entity_id FROM recipe_ingredients WHERE build_id = ?",
            (self.build_id, self.build_id),
        )
        return frozenset(row[0] for row in rows)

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
        if getattr(self, "_overlay_mode", False):
            if (
                self._connection.execute(
                    "SELECT 1 FROM sqlite_temp_master WHERE type IN ('table', 'view') AND name = ?",
                    (table,),
                ).fetchone()
                is not None
            ):
                return True
        return (
            self._connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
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
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError) as exc:
            raise RepositoryVersionError("database manifest_json is invalid") from exc
        semantic_hash = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if semantic_hash != row["manifest_sha256"]:
            raise RepositoryVersionError("database semantic manifest hash is corrupt")
        self.guide_dataset_id = guide_dataset_id(payload)
        self.is_mod_guide = self.guide_dataset_id is not None
        self._guide_link_index: GuideLinkIndex | None = None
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
