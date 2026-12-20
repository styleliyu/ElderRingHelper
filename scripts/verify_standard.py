"""Read-only migration checks independent of the import code."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from elden_rag.evaluation.baseline.inputs import DATASETS, current, digest, read, root, write


def compare(db: sqlite3.Connection, key: str, label: str, source: str, actual: str) -> int:
    left = db.execute(source).fetchall()
    right = db.execute(actual, (key,)).fetchall()
    if len(left) != len(right) or set(left) != set(right):
        raise ValueError(f"{label} mismatch")
    return len(left)


def check_release(db: sqlite3.Connection, name: str) -> dict:
    pointer = current(name, "detail")
    path = root(name, "detail") / pointer["database_path"]
    key, detail, rag = db.execute("SELECT id,detail_hash,rag_hash FROM releases WHERE dataset=?", (name,)).fetchone()
    if detail != digest(path) or rag != current(name, "rag")["database_sha256"]:
        raise ValueError("unmatched projection")
    db.execute("ATTACH DATABASE ? AS old", (path.resolve().as_uri() + "?mode=ro",))
    results = {}
    def pair(label: str, source: str, actual: str) -> None:
        results[label] = compare(db, key, label, source, actual)

    pair("entities", "SELECT entity_id,game_id,entity_type,identity_id,form_id,identity_primary,is_dlc FROM old.entities",
         "SELECT id,game_id,kind,identity_id,form,primary_flag,dlc FROM main.entities WHERE release=?")
    pair("aliases", "SELECT entity_id,alias_type,alias,normalized_alias FROM old.aliases",
         "SELECT entity,role,value,normalized FROM names WHERE release=? AND role<>'display'")
    for lang in ("zh", "en"):
        pair(lang, f"SELECT entity_id,name_{lang} FROM old.entities WHERE length(name_{lang})>0",
             f"SELECT entity,value FROM names WHERE release=? AND role='display' AND language='{lang}'")
    pair("stats", "SELECT stat_id,entity_id,game_version,context,upgrade_level,affinity,weight,fp_cost,stamina_cost FROM old.stats",
         "SELECT id,entity,version,context,level,affinity,weight,fp_cost,stamina_cost FROM configurations WHERE release=?")
    for group in ("damage_types", "requirements", "scaling", "status_buildup"):
        pair(group, f"SELECT stat_id,j.key,j.value FROM old.stats,json_each({group}_json) j WHERE j.key IS NOT NULL",
             f"SELECT configuration,attribute,magnitude FROM measurements WHERE release=? AND category='{group}'")
    pair("mechanics", """SELECT detail_record_id,entity_id,detail_kind,game_version,context,upgrade_level,affinity,
         base_json,multipliers_json,scaling_json,computed_json,effects_json FROM old.detail_records""",
         "SELECT id,entity,kind,version,context,level,affinity,base,multipliers,scaling,computed,effects FROM mechanics WHERE release=?")
    pair("defaults", "SELECT weapon_entity_id,skill_entity_id,is_replaceable FROM old.weapon_skill_relations WHERE is_default=1",
         "SELECT weapon,skill,replaceable FROM defaults WHERE release=?")
    pair("compatible", """SELECT weapon_entity_id,j.value,skill_entity_id,compatibility_category
         FROM old.weapon_skill_relations,json_each(gem_entity_ids_json) j WHERE slot_role='compatible_candidate'""",
         "SELECT weapon,ash,skill,category FROM available_skills WHERE release=?")
    pair("routes", """SELECT acquisition_id,entity_id,acquisition_type,source_entity_id,region,location,earliest_stage,
         is_repeatable,local_param_row_id,source_flag_id,source_record_id,source_tags_json,verification_status FROM old.acquisitions""",
         """SELECT id,entity,method,provider,region,location,earliest,repeatable,param_row,flag,record,tags,verification
         FROM routes WHERE release=?""")
    for role in ("requirements", "prerequisites"):
        fields = ("entity_id", "quantity", "currency", "output_quantity", "mapping_status", "summary_zh",
                  "evidence_id", "recipe_id", "document_id")
        expressions = ",".join(f"json_extract(j.value,'$.{field}')" for field in fields)
        pair("route_"+role, f"SELECT acquisition_id,j.key,{expressions} FROM old.acquisitions,json_each({role}_json) j",
             f"""SELECT route,position,entity,quantity,currency,output_quantity,mapping_status,summary_zh,evidence_id,
             recipe_id,document_id FROM conditions WHERE release=? AND kind='{role}'""")
    pair("legacy", """SELECT entity_id,json_extract(section_json,'$.data.paired_entity_id'),
         json_extract(section_json,'$.data.status') FROM old.entry_enrichments WHERE kind='dataset_diff'""",
         "SELECT entity,peer,reported_status FROM legacy_comparisons WHERE release=?")
    if name != "eldenring":
        pair("links", """SELECT entity_id,json_extract(section_json,'$.data.paired_entity_id') AS p
             FROM old.entry_enrichments WHERE kind='dataset_diff' AND p IS NOT NULL""",
             "SELECT target,original FROM correspondences WHERE target_release=? AND status='candidate'")
    pair("stages", """SELECT quest_id,stage_id,display_order,next_zh,warning_zh,script_verification_status,
         conditions_json,state_changes_json FROM old.quest_stages""",
         "SELECT quest,id,position,next_zh,warning_zh,verification,conditions,changes FROM stages WHERE release=?")
    pair("transitions", """SELECT quest_id,transition_id,from_stage_id,to_stage_id,transition_type,branch_group
         FROM old.quest_transitions""",
         "SELECT quest,id,origin,destination,kind,branch FROM transitions WHERE release=?")
    pair("materials", """SELECT i.recipe_id,i.source_entity_id,i.quantity,i.target_entity_id,i.output_quantity
         FROM old.recipe_ingredients i""",
         """SELECT recipe,material,quantity,product,amount FROM ingredients i JOIN crafts c
         ON (c.release,c.id)=(i.release,i.recipe) WHERE i.release=?""")
    pair("drops", "SELECT creature_entity_id,item_entity_id,npc_param_ids_json,item_lot_ids_json FROM old.creature_drop_relations",
         "SELECT creature,item,npc_rows,lots FROM drops WHERE release=?")
    pair("auxiliary", "SELECT fact_key,fact_type,source_entity_key,target_entity_key,payload_json FROM old.structured_facts",
         "SELECT id,kind,coalesce(source_entity,source_auxiliary),target,payload FROM auxiliary_facts WHERE release=?")
    for kind in ("starting_equipment", "starting_items", "starting_spells"):
        pair(kind, f"""SELECT e.entity_id,j.key,json_extract(j.value,'$.slot'),json_extract(j.value,'$.entity_id'),
             json_extract(j.value,'$.quantity') FROM old.entry_enrichments e,
             json_each(e.section_json,'$.data.{kind}') j WHERE e.kind='starting_class'""",
             f"SELECT class,position,slot,item,quantity FROM starting_items WHERE release=? AND category='{kind}'")
    db.execute("DETACH DATABASE old")
    return results


def verify(directory: Path) -> dict:
    target = directory / "standard.sqlite3"
    if digest(target) != read(directory / "verified.json")["sha256"]:
        raise ValueError("standard store changed")
    with closing(sqlite3.connect(target.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        results = {name: check_release(db, name) for name in DATASETS}
        for name in DATASETS:
            if not results[name]["stages"]:
                continue
            folder = directory / name
            links = re.findall(r"\]\((\d+\.md)\)", (folder / "index.md").read_text(encoding="utf8"))
            expected = db.execute("SELECT count(*) FROM quests JOIN releases r ON r.id=quests.release WHERE r.dataset=?",
                                  (name,)).fetchone()[0]
            if len(set(links)) != expected:
                raise ValueError("incomplete quest index")
            stages = 0
            for link in links:
                text = (folder / link).read_text(encoding="utf8")
                anchors = re.findall(r'id="step-(\d+)"', text)
                stages += len(anchors)
                if set(re.findall(r"\(#step-(\d+)\)", text)) - set(anchors):
                    raise ValueError("broken quest jump")
            if stages != results[name]["stages"]:
                raise ValueError("missing stage")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = verify(args.directory)
    write(args.directory / "parity.json", result)
    print(result)
