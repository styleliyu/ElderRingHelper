"""Trace possible encounter keys while keeping geography separate from award ownership."""
from __future__ import annotations

import ast
import base64
from collections import Counter, defaultdict
from pathlib import Path
import struct

from elden_rag.ingest.enemies import enemy_bindings
from elden_rag.ingest.location_graph import scripted_boss_awards
from elden_rag.ingest.player_acquisition import ITEM_LOT_TYPES, event_lot_groups, lot_groups
from elden_rag.storage.provider_audit import ReviewData


def literal_tables(path: Path) -> dict:
    keys = {"BOSS_REWARD_" + name for name in ("LOT", "DEFEAT", "TILE")}
    result = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.Assign) or not isinstance(node.targets[0], ast.Name):
            continue
        name = node.targets[0].id
        if name not in keys:
            continue
        if name in result or len(node.targets) != 1 or not isinstance(node.value, ast.Dict):
            raise ValueError("ambiguous reward table")
        table = ast.literal_eval(node.value)
        kind = str if name.endswith("_TILE") else int
        if (not table or len(table) != len(node.value.keys)
                or any(type(k) is not int or type(v) is not kind for k, v in table.items())):
            raise ValueError("invalid reward literal")
        result[name] = table
    if result.keys() != keys:
        raise ValueError("missing reward literal")
    return result


def event_key(record: dict, *, effective: bool = False) -> tuple:
    prefix = "target_" if effective and "target_event_id" in record else ""
    return tuple(record[prefix + key] for key in ("asset_path", "asset_sha256", "event_id"))


def event_locator(record: dict) -> dict:
    _, sha, key = event_key(record, effective=True)
    result = {"asset_sha256": sha, "event_id": key,
              "instruction_index": record.get("target_instruction_index", record["instruction_index"])}
    if "target_event_id" in record:
        result["caller"] = {k: record[k] for k in ("asset_sha256", "event_id", "instruction_index")}
    return result


def check_initializers(candidates: dict, awards: list, initializers: list) -> Counter:
    """Recheck literal bytes, without treating an untyped argument as a defeat flag."""
    calls, others = {}, defaultdict(list)
    for line, record in enumerate(initializers, 1):
        if record["parameters"]:
            continue
        raw = base64.b64decode(record["arguments"], validate=True)
        words = struct.unpack_from(f"<{len(raw) // 4}i", raw)
        address = (event_key(record), record["instruction_index"])
        if address in calls:
            raise ValueError("duplicate initializer")
        calls[address] = (line, record, words)
        if record["map_id"] != "common":
            for word in set(words[2:]):
                others[word].append((line, words))

    counts = Counter()
    for flag, candidate in candidates.items():
        records = [awards[line - 1] for line in candidate["root_award_lines"]]
        common = [r for r in records if r["map_id"] == "common"]
        redirected = [r for r in common if "target_event_id" in r]
        if len(redirected) != 1:
            continue
        award, = redirected
        address = (event_key(award), award["instruction_index"])
        if address not in calls:
            continue
        line, call, words = calls[address]
        target = event_key(award, effective=True)
        if (len(words) != 6 or call["instruction_id"] != 0 or call["event_id"] != 0
                or target[:2] != address[0][:2] or words[1] != target[2] or award["argument_offset"] != 4
                or words[3] != candidate["root"] or words[5] != flag):
            continue
        duplicate = any(event_key(r) == target and r["instruction_index"] == award["target_instruction_index"]
                        for r in common if "target_event_id" not in r)
        pairs = [i for i, w in others[words[2]] if candidate["defeat_entity_id"] in w[2:]]
        candidate.update(initializer_line=line, handler=event_locator(award), repeated_locator=duplicate,
                         untyped_pair_lines=pairs)
        counts["checked_initializers"] += 1
        counts["repeated_locators"] += duplicate
        counts["untyped_pairs"] += bool(pairs)
    return counts


def variant_matches(refs: set, proof: dict, rid: str, npc_sha: str) -> bool:
    instance = proof["instance"]
    msb = f"{instance['map_id']}:{instance['entity_id']}:{instance['part']}"
    required = {("local_regulation", "NpcParam", rid, "sha256:" + npc_sha),
                ("local_original_game", "MSB", msb, "sha256:" + instance["asset_sha256"])}
    for event in (proof, *proof.get("argument_call_chain", [])):
        script = Path(event["asset_path"]).name.split(".")[0]
        key = f"{script}:{event['event_id']}:{event['instruction_index']}"
        required.add(("local_original_game", "EMEVD", key, "sha256:" + event["asset_sha256"]))
    return required <= refs


def encounters(data: ReviewData, tables: dict, lots: dict, npc: dict, npc_sha: str,
               instances: list, bars: list, awards: list) -> tuple[dict, dict, Counter]:
    roots, defeat, tiles = (tables["BOSS_REWARD_" + k] for k in ("LOT", "DEFEAT", "TILE"))
    groups = event_lot_groups(lots, set(roots.values()))
    located = {row["reward_flag"]: row for row in scripted_boss_awards(
        maps=tiles, reward_lots=roots, defeat_entities=defeat, lots=lots, awards=awards, healthbars=bars,
    )}
    actors = [{"entity_id": member, "entity_type": kind} for member, (kind, _) in data.actors.items()
              if kind in ("creature", "boss")]
    bindings, _ = enemy_bindings(actors, npc, instances, bars)
    uses = Counter(rid for values in bindings.values() for rid in values)
    by_key, by_entity = defaultdict(list), defaultdict(list)
    for member in bindings:
        by_key[int(member.rsplit(":", 1)[-1])].append(member)
    for index, bar in enumerate(bars, 1):
        by_entity[bar["entity_id"]].append((index, bar))
    candidates = {}
    counts = Counter(roots=len(roots))
    for flag, base in sorted(roots.items()):
        actor = defeat.get(flag)
        candidate = candidates[flag] = {"root": base, "defeat_entity_id": actor}
        if lots.get(str(base), {}).get("getItemFlagId") != str(flag):
            candidate["stage"] = "root_flag_conflict"
            continue
        counts["root_flag"] += 1
        if not actor or actor < 1:
            candidate["stage"] = "missing_defeat"
            continue
        counts["defeat"] += 1
        hits = by_entity[actor]
        if not hits:
            candidate["stage"] = "missing_bar"
            continue
        counts["healthbar"] += 1
        candidate["bar_lines"] = [line for line, _ in hits]
        if flag not in located:
            candidate["stage"] = "ambiguous_origin"
            continue
        counts["located"] += 1
        keys = {bar["name_id"] for _, bar in hits}
        if len(keys) != 1:
            candidate["stage"] = "ambiguous_phase"
            continue
        counts["unique_bar_key"] += 1
        name_id, = keys
        if len(by_key[name_id]) != 1 or by_key[name_id][0] not in data.articles:
            candidate["stage"] = "unresolved_member"
            continue
        member, = by_key[name_id]
        verified = defaultdict(list)
        for rid, binding in bindings[member].items():
            refs = data.variants.get((member, "npc:" + rid), set())
            for proof in binding["evidence"]:
                if (proof["entity_id"] == actor and proof["map_id"] == located[flag]["map_id"]
                        and variant_matches(refs, proof, rid, npc_sha)):
                    verified[rid].append(event_locator(proof))
        if len(verified) != 1:
            candidate["stage"] = "variant_unresolved"
            continue
        rid, = verified
        counts["detail_binding"] += 1
        counts["unshared_binding"] += uses[rid] == 1
        candidate.update(
            candidate_member_id=member, candidate_article_id=data.articles[member],
            actor_type=data.actors[member][0], npc_param_id=rid, bar_events=verified[rid],
            stage="unshared_variant" if uses[rid] == 1 else "shared_variant",
            param_key_agrees=int(npc[rid]["nameId"]) == name_id,
        )
    return candidates, groups, counts


def reward_slots(lot: dict, row: dict) -> list[int]:
    if lot.get("getItemFlagId") != row["source_flag_id"]:
        return []
    result = []
    for i in range(1, 9):
        suffix = f"{i:02}"
        kind = ITEM_LOT_TYPES.get(int(lot["lotItemCategory" + suffix]))
        if (kind and f"er:{kind}:{lot['lotItemId' + suffix]}" == row["entity_id"]
                and int(lot["lotItemNum" + suffix]) > 0 and int(lot["lotItemBasePoint" + suffix]) > 0):
            result.append(i)
    return result


def check_record(row: dict, slot: int, data: ReviewData, flagged: set, groups: dict) -> int:
    key, source = row["acquisition_id"], row["source_record_id"]
    lot, member, flag = row["local_param_row_id"], row["entity_id"], row["source_flag_id"]
    base = lot
    if key.startswith("er-ap:"):
        exact = source.isdecimal() and key == f"er-ap:{source}:{lot}:{member}"
    elif key.startswith("p10-event:"):
        anchor = data.acquisitions[source]
        base = anchor["local_param_row_id"]
        exact = (anchor["acquisition_type"] == "boss_reward" and anchor["source_flag_id"] == flag
                 and source.startswith(("er-ap:", "p10-boss-reward:"))
                 and lot in groups.get(int(base), ())
                 and key == f"p10-event:boss_reward:{base}:{lot}:{slot}:{member}"
                 and (flag, lot, slot, member) in flagged)
    else:
        exact = key == f"p10-boss-reward:{lot}:{slot}:{member}" and source == f"BOSS_REWARD_LOT:{flag}"
    if not exact:
        raise ValueError("reward acquisition key mismatch")
    return int(base)


def review_rewards(data: ReviewData, tables: dict, lots: dict, enemy_lots: dict, npc: dict, npc_sha: str,
                   instances: list, bars: list, awards: list, flag_lots: list,
                   initializers: list) -> tuple[list, dict, dict]:
    candidates, groups, counts = encounters(data, tables, lots, npc, npc_sha, instances, bars, awards)
    flagged = {(r["flag"], r["lot"], int(r["slot"]), f"er:{ITEM_LOT_TYPES.get(int(r['category']))}:{r['item_id']}")
               for r in flag_lots if r["table"] == "map" and 1 <= int(r["slot"]) <= 8
               and lots.get(r["lot"], {}).get(f"lotItemNum{int(r['slot']):02}") == r["num"]}
    anchors = {int(r["local_param_row_id"]) for r in data.acquisitions.values()
               if r["acquisition_type"] == "boss_reward" and not r["acquisition_id"].startswith("p10-event:")}
    anchor_groups = event_lot_groups(lots, anchors)
    npc_roots = {int(r["itemLotId_map"]) for r in npc.values() if int(r["itemLotId_map"]) > 0}
    npc_map = {v for group in event_lot_groups(lots, npc_roots).values() for v in group}
    npc_enemy = {v for group in lot_groups(npc, enemy_lots).values() for v in group}
    counts.update(npc_map_roots=len(npc_roots), npc_map_lots=len(npc_map))
    steps = {(event_key(event), event["instruction_index"])
             for bar in bars for event in (bar, *bar.get("argument_call_chain", []))}
    events = {address for address, _ in steps}
    by_lot = defaultdict(list)
    for line, award in enumerate(awards, 1):
        by_lot[int(award["lot"])].append((line, award))
    for candidate in candidates.values():
        candidate["root_award_lines"] = [i for i, _ in by_lot[candidate["root"]]]
    counts.update(check_initializers(candidates, awards, initializers))
    results = []
    for row in data.acquisitions.values():
        if row["acquisition_type"] != "boss_reward":
            continue
        lot = row["local_param_row_id"]
        slot, = reward_slots(lots[lot], row)
        anchor = check_record(row, slot, data, flagged, anchor_groups)
        flag = int(row["source_flag_id"])
        candidate = candidates.get(flag)
        in_group = bool(candidate and lot in groups.get(candidate["root"], ()))
        exact = in_group and str(candidate["root"]) == lot
        variant = in_group and "candidate_member_id" in candidate
        unique = variant and candidate["stage"] == "unshared_variant"
        hits = by_lot[int(lot)]
        target = any(event_key(r, effective=True) in events for _, r in hits)
        caller = any("target_event_id" in r and event_key(r) in events for _, r in hits)
        caller_step = any("target_event_id" in r and (event_key(r), r["instruction_index"]) in steps for _, r in hits)
        anchor_event = any(event_key(r, effective=True) in events for _, r in by_lot[anchor])
        enemy = bool(reward_slots(enemy_lots.get(lot, {}), row))
        counts.update({
            "exact_root_rows": exact, "group_rows": in_group, "variant_rows": variant,
            "variant_exact_rows": variant and exact, "unshared_rows": unique,
            "unshared_exact_rows": unique and exact, "enemy_lot_rows": enemy,
            "npc_map_group_rows": lot in npc_map, "npc_enemy_group_rows": lot in npc_enemy,
            "boss_variant_rows": variant and candidate["actor_type"] == "boss",
            "param_key_rows": variant and candidate["param_key_agrees"],
            "effective_event_overlap": target, "caller_overlap": caller, "no_direct_award": not hits,
            "caller_instruction_overlap": caller_step, "anchor_effective_event_overlap": anchor_event,
        })
        results.append(data.entry(row, "defeat_instruction", "flag_writer", "award_conditions", "encounter_binding") | {
            "lot_slot": slot, "enemy_lot_match": enemy, "source_anchor_lot": anchor,
            "anchor_award_lines": [i for i, _ in by_lot[anchor]],
            "direct_awards": [{"line": i, **event_locator(r)} for i, r in hits],
            "reward_root_flag": flag if in_group else None,
            "group_status": "root" if exact else "contiguous" if in_group else "unresolved",
            "effective_event_overlap": target, "caller_overlap": caller,
            "caller_instruction_overlap": caller_step, "anchor_effective_event_overlap": anchor_event,
        })
    return results, candidates, dict(counts)
