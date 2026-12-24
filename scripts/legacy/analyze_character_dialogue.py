"""Build a complete local script inventory, with unresolved actors kept explicit."""
from __future__ import annotations
import argparse
from collections import defaultdict, Counter
import json
from pathlib import Path

from elden_rag.ingest.esd_dialogue import static_commands, talk_message_ids
from elden_rag.ingest.player_acquisition import read_param

ROOT = Path(__file__).resolve().parents[1]


def rows(path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("choose a new inventory output")
    npcs = read_param(ROOT / "data/sources/eldenring-local-params/regulation-bin/NpcParam.param.xml")
    bindings = defaultdict(set)
    for instance in rows(ROOT / "data/sources/p10-acquisition/local-game-v13/npc-instances.jsonl"):
        name_id = int(npcs.get(str(instance["npc_param_id"]), {}).get("nameId", -1))
        if instance.get("talk_id", -1) > 0 and name_id > 0:
            bindings[f"t{instance['talk_id']:09}.esd"].add(f"er:npc:{name_id}")
    talk_rows = {r["id"]: r for r in rows(ROOT / "artifacts/rag/map-research-20261011/TalkParam.jsonl")}
    actors, unresolved = defaultdict(list), []
    for graph in rows(ROOT / "artifacts/rag/p10/character-content-v1/scripts/state-graphs.jsonl"):
        commands = static_commands(graph)
        calls = {c["args"][0] for c in commands if c["command_id"] == 1 and c["args"] and type(c["args"][0]) is int}
        menus = {c["args"][1] for c in commands if c["command_id"] in (19, 149) and len(c["args"]) > 1 and type(c["args"][1]) is int}
        if not calls and not menus:
            continue
        owners = bindings[graph["talk_name"]]
        record = {"map_id": graph["map_id"], "talk_name": graph["talk_name"], "source_path": graph["asset_path"],
                  "source_sha256": graph["asset_sha256"], "speaker_candidates": sorted(owners),
                  "conversations": [{"talk_param_id": key, "message_ids": talk_message_ids(key, talk_rows)} for key in sorted(calls)],
                  "menu_text_ids": sorted(menus)}
        if len(owners) != 1:
            unresolved.append(record)
        else:
            actors[next(iter(owners))].append(record)
    candidates = rows(ROOT / "artifacts/rag/p10/p3/character-directory-v6/candidates.jsonl")
    quests = rows(ROOT / "artifacts/rag/p10/p3/wiki-v1/quest/questlines.jsonl")
    quest_actors = {eid for q in quests for eid in q["character_entity_ids"]}
    result = {"actors": dict(actors), "unresolved_scripts": unresolved,
              "catalog": [{"entity_id": c["entity_id"], "name": c["name_zh"], "classification": c["classification"],
                           "script_dialogue": "bound" if c["entity_id"] in actors else "unresolved",
                           "has_quest": c["entity_id"] in quest_actors} for c in candidates]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"actors": len(actors), "quest_actors": len(quest_actors), "quest_actors_bound": len(quest_actors & actors.keys()),
                      "unresolved_scripts": len(unresolved), "missing_quest_actors": sorted(quest_actors - actors.keys()),
                      "distinct_lines": len({message for records in actors.values() for r in records for c in r['conversations'] for message in c['message_ids']})}, ensure_ascii=False))


if __name__ == "__main__":
    main()
