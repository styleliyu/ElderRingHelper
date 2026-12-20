"""Canonical equipment and route adapters for immutable legacy projections."""
import json
import math
import sqlite3

from pydantic import Field, StrictInt

from elden_rag.domain.p0 import StrictModel
from .knowledge import Writer

ATTRIBUTES = {"strength", "dexterity", "intelligence", "faith", "arcane"}
GROUPS = {
    "requirements": (ATTRIBUTES, "attribute_points"),
    "scaling": (ATTRIBUTES, "factor"),
    "damage_types": ({"physical", "magic", "fire", "lightning", "holy"}, "attack_points"),
    "status_buildup": ({"bleed", "frost", "madness", "poison", "scarlet_rot", "sleep", "death"}, "buildup_points"),
}


class RouteCondition(StrictModel):
    entity_id: str | None = None
    quantity: StrictInt | None = Field(default=None, ge=0)
    currency: str | None = None
    output_quantity: StrictInt | None = Field(default=None, gt=0)
    mapping_status: str | None = None
    summary_zh: str | None = None
    evidence_id: str | None = None
    recipe_id: str | None = None
    document_id: str | None = None


def import_stats(w: Writer, source: sqlite3.Connection) -> None:
    for r in source.execute("SELECT s.*,e.form_id FROM stats s JOIN entities e USING(entity_id)"):
        w.db.execute("INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                     (w.key, r["entity_id"], r["game_version"], r["context"], r["form_id"], r["affinity"],
                      r["upgrade_level"], r["stat_id"], r["weight"], r["fp_cost"], r["stamina_cost"],
                      w.evidence(json.loads(r["source_refs_json"]))))
        for group, (keys, unit) in GROUPS.items():
            values = json.loads(r[group + "_json"] or "{}")
            if values is None:
                continue
            for attr, value in values.items():
                if attr not in keys or type(value) not in (int, float) or not math.isfinite(value):
                    raise ValueError(f"invalid {group} measurement")
                if group == "requirements" and (value < 0 or not float(value).is_integer()):
                    raise ValueError("invalid attribute requirement")
                w.db.execute("INSERT INTO measurements VALUES(?,?,?,?,?,?)",
                             (w.key, r["stat_id"], group, attr, value, unit))
    for r in source.execute("SELECT * FROM detail_records"):
        w.db.execute("INSERT INTO mechanics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (w.key, r["entity_id"], r["game_version"], r["context"], r["upgrade_level"], r["affinity"],
                      r["detail_kind"], r["detail_record_id"], r["base_json"], r["multipliers_json"],
                      r["scaling_json"], r["computed_json"], r["effects_json"],
                      w.evidence(json.loads(r["source_refs_json"]))))


def import_skills(w: Writer, source: sqlite3.Connection) -> None:
    kinds = dict(source.execute("SELECT entity_id,entity_type FROM entities"))
    for row in source.execute("SELECT * FROM weapon_skill_relations ORDER BY is_default DESC"):
        weapon, skill = row["weapon_entity_id"], row["skill_entity_id"]
        if (kinds[weapon] not in ("weapon", "shield") or kinds[skill] != "skill"
                or row["resolution_status"] != "resolved"):
            raise ValueError("unresolved weapon or skill")
        proof = w.evidence(json.loads(row["source_refs_json"]))
        if row["slot_role"] == "default_active":
            if not row["is_default"] or not row["is_primary"]:
                raise ValueError("invalid default slot")
            w.db.execute("INSERT INTO defaults VALUES(?,?,?,?,?)", (w.key, weapon, skill, row["is_replaceable"], proof))
            continue
        gems = json.loads(row["gem_entity_ids_json"])
        if not gems or row["is_default"] or not row["is_replaceable"] or row["binding_kind"] != "ash_compatible":
            raise ValueError("invalid ash slot")
        for ash in gems:
            if kinds[ash] != "ash_of_war":
                raise ValueError("unexpected ash type")
            existing = w.db.execute("SELECT skill FROM ashes WHERE release=? AND ash=?", (w.key, ash)).fetchone()
            if existing is None:
                w.db.execute("INSERT INTO ashes VALUES(?,?,?)", (w.key, ash, skill))
            elif existing[0] != skill:
                raise ValueError("conflicting skill for ash")
            w.db.execute("INSERT INTO compatible_ashes VALUES(?,?,?,?,?)",
                         (w.key, weapon, ash, row["compatibility_category"], proof))


def import_routes(w: Writer, source: sqlite3.Connection) -> None:
    for r in source.execute("SELECT * FROM acquisitions"):
        w.db.execute("INSERT INTO routes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (w.key, r["acquisition_id"], r["entity_id"], r["acquisition_type"], r["source_entity_id"],
                      r["region"], r["location"], r["earliest_stage"], r["is_repeatable"], r["local_param_row_id"],
                      r["source_flag_id"], r["source_record_id"], r["source_tags_json"], r["verification_status"],
                      w.evidence(json.loads(r["source_refs_json"]))))
        for kind in ("requirements", "prerequisites"):
            for i, obj in enumerate(json.loads(r[kind + "_json"] or "[]") or []):
                condition = RouteCondition.model_validate(obj)
                w.db.execute("INSERT INTO conditions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (w.key, r["acquisition_id"], kind, i, condition.entity_id, condition.quantity,
                              condition.currency, condition.output_quantity, condition.mapping_status,
                              condition.summary_zh, condition.evidence_id, condition.recipe_id, condition.document_id))
