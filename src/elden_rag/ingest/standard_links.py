"""Normalize mechanical, acquisition and location references without inferring new links."""
import json
import sqlite3

from .knowledge import Writer, encode


def import_links(w: Writer, source: sqlite3.Connection) -> None:
    def proof(r: sqlite3.Row) -> str:
        return w.evidence(json.loads(r["source_refs_json"]))

    auxiliary = set()
    for r in source.execute("SELECT * FROM structured_entities"):
        auxiliary.add(r["entity_key"])
        w.db.execute("INSERT INTO auxiliary_entities VALUES(?,?,?,?,?,?,?)",
                     (w.key, r["entity_key"], r["entity_kind"], r["authoritative_id"], r["name_en"],
                      r["payload_json"], proof(r)))
    for r in source.execute("SELECT * FROM structured_facts"):
        key = r["source_entity_key"]
        left = (None, key) if key in auxiliary else (key, None)
        w.db.execute("INSERT INTO auxiliary_facts VALUES(?,?,?,?,?,?,?,?)",
                     (w.key, r["fact_key"], r["fact_type"], *left, r["target_entity_key"], r["payload_json"], proof(r)))
    for r in source.execute("SELECT * FROM structured_issues"):
        w.db.execute("INSERT INTO import_issues VALUES(?,?,?,?,?,?,?,?)",
                     (w.key, r["issue_key"], r["issue_kind"], r["table_name"], r["record_id"],
                      r["field_name"], r["referenced_value"], r["detail"]))
    for r in source.execute("SELECT * FROM recipes"):
        w.db.execute("INSERT INTO crafts VALUES(?,?,?,?,?,?,?,?,?)",
                     (w.key, r["recipe_id"], r["output_entity_id"], r["output_quantity"], r["game_version"],
                      r["unlock_event_flag"], r["unlock_status"], r["unlock_entity_id"], proof(r)))
    for r in source.execute("""SELECT i.*,r.output_entity_id expected,r.output_quantity amount,r.game_version version
                               FROM recipe_ingredients i LEFT JOIN recipes r USING(recipe_id)"""):
        if (r["expected"], r["amount"], r["version"]) != (r["target_entity_id"], r["output_quantity"], r["game_version"]):
            raise ValueError("inconsistent crafting edge")
        w.db.execute("INSERT INTO ingredients VALUES(?,?,?,?,?)",
                     (w.key, r["recipe_id"], r["source_entity_id"], r["quantity"], proof(r)))
    for r in source.execute("SELECT * FROM creature_drop_relations"):
        w.db.execute("INSERT INTO drops VALUES(?,?,?,?,?,?)",
                     (w.key, r["creature_entity_id"], r["item_entity_id"], r["npc_param_ids_json"],
                      r["item_lot_ids_json"], proof(r)))
    for r in source.execute("SELECT * FROM entry_enrichments WHERE kind='starting_class'"):
        section = json.loads(r["section_json"])
        data = section["data"]
        if data.pop("dataset_id") != w.pub.identity.dataset:
            raise ValueError("foreign class")
        groups = {group: data.pop(group) for group in
                  ("starting_equipment", "starting_spells", "starting_items")}
        level, stats = data.pop("level"), data.pop("stats")
        w.db.execute("INSERT INTO classes VALUES(?,?,?,?,?,?)",
                     (w.key, r["entity_id"], level, encode(stats), encode(data), w.evidence(section["source_refs"])))
        for group, items in groups.items():
            for position, item in enumerate(items):
                w.db.execute("INSERT INTO starting_items VALUES(?,?,?,?,?,?,?,?,?)",
                             (w.key, r["entity_id"], group, position, item["slot"], item["slot_label"], item["name"],
                              item["entity_id"], item["quantity"]))
