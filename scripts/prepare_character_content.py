"""Enrich the whole character catalog using current original text and reviewed notes."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

from elden_rag.ingest.original_dialogue import read_original_dialogue, read_original_lore
from elden_rag.domain.entry_detail import DetailSourceRef

ROOT = Path(__file__).resolve().parents[1]


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def detail_evidence(evidence):
    return [{**entry, "source_refs": [{key: value for key, value in source.items()
                                      if key in DetailSourceRef.model_fields}
                                     for source in entry["source_refs"]]} for entry in evidence]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "inventory", "dialogue_root", "lore_root", "output"):
        parser.add_argument("--" + name.replace("_", "-"), type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("choose a new candidate output")
    content = json.loads(args.input.read_text(encoding="utf-8"))
    inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
    docs, talk, menus, dialogue_manifest = read_original_dialogue(args.dialogue_root)
    lore, titles, lore_manifest = read_original_lore(args.lore_root)
    catalog = rows(ROOT / "artifacts/rag/p10/p3/character-directory-v6/candidates.jsonl")
    entities = {e["entity_id"]: e for e in rows(ROOT / "artifacts/rag/p10/p3/priority-expansion-v1/package-v6/p0/entities.jsonl")}
    stages = {s["stage_id"]: s for s in rows(ROOT / "artifacts/rag/p10/p3/wiki-v1/quest/quest_stages.jsonl")}
    reviews = json.loads((ROOT / "config/character_dialogue_reviews.json").read_text(encoding="utf-8"))
    effects = {r["id"]: r for r in reviews["choice_effects"]}
    actors = inventory["actors"]
    for record in inventory["unresolved_scripts"]:
        if record["talk_name"] != reviews["shared_script"]:
            continue
        for actor, ids in reviews["speakers"].items():
            copied = {**record, "conversations": [c for c in record["conversations"] if c["talk_param_id"] in ids],
                      "manual_review": True, "menu_text_ids": []}
            if copied["conversations"]:
                actors.setdefault(actor, []).append(copied)
    source = {"source_id": "original_game_character_text", "kind": "fact", "game_version": "1.17.1",
              "license": "游戏专有内容", "usage_restrictions": "仅限本地使用"}
    archives = {}
    for eid, records in sorted(actors.items()):
        if eid not in entities:
            continue
        conversations, seen, options = [], set(), {}
        for record in records:
            evidence_source = {**source, "source_id": "original_talk_script", "revision": "sha256:" + record["source_sha256"]}
            for scene in record["conversations"]:
                signature = tuple(scene["message_ids"])
                if not signature or signature in seen:
                    continue
                if any(message not in talk for message in signature):
                    raise ValueError("current game dialogue is incomplete")
                seen.add(signature)
                lines = [{"document_id": talk[message], "text": docs[talk[message]]} for message in signature]
                manual = record.get("manual_review", False)
                conversations.append({"dialogue_link_id": f"archive:{eid}:{scene['talk_param_id']}", "document_id": lines[0]["document_id"],
                    "speaker_attribution": "manual_review" if manual else "script",
                    "speaker": {"entity_id": eid, "role": "character", "name_zh": entities[eid].get("name_zh") or entities[eid]["name_en"]},
                    "listener_label": "褪色者（玩家）", "lines": lines, "choices": [],
                    "field_evidence": [{"evidence_id": f"talk:{record['talk_name']}:{scene['talk_param_id']}", "field_path": "dialogue",
                        "level": "reviewed_derivation" if manual else "game_script", "source_refs": [evidence_source],
                        "note": reviews["review_note"] if manual else "NPC名称参数→场景talk_id→ESD TalkToPlayer→TalkParam→当前原版FMG；动态条件未当作已满足。"}]})
            for number in record["menu_text_ids"]:
                if number not in menus:
                    continue
                label = docs[menus[number]]
                if label.startswith("%"):
                    continue
                review = effects.get(number)
                if review:
                    effect, status = review["effect"], "guide"
                    if review["stage"] not in stages:
                        raise ValueError("choice review refers to a missing stage")
                else:
                    effect, status = "具体分支影响尚未核对；不能据此认定选择无影响。", "unknown"
                options[number] = {"label": label, "label_document_id": menus[number], "response": [], "effect": effect,
                                   "condition": "选项是否出现取决于当时进度", "evidence_status": status,
                                   "field_evidence": detail_evidence(stages[review["stage"]]["field_evidence"]) if review else [],
                                   "guide_stage_id": review["stage"] if review else None}
        if conversations:
            section = {"kind": "dialogue_archive", "availability": "partial", "context": {}, "source_refs": [source],
                "data": {"conversations": conversations, "menu_options": list(options.values()),
                         "coverage_note": "以下对白由原版脚本与当前游戏文本对应整理。分支并非发生顺序，也不代表当前进度都能触发；阶段归属与选择影响以明确标注的依据为准。"}}
            archives[eid] = section
            content.append({"entity_id": eid, "section": section})
    introductions, introduction_sources = {}, {}
    for profile in json.loads((ROOT / "config/character_biography_reviews.json").read_text(encoding="utf-8"))["profiles"]:
        for eid in profile["ids"]:
            if eid not in entities:
                raise ValueError("biography review refers to an unknown character")
            introductions[eid] = profile["text"]
            introduction_sources[eid] = [{"source_id": "character_profile_review", "kind": "fact",
                "usage_restrictions": "项目撰写的简介摘要，依据社区攻略和已审核支线；不作为脚本触发条件证据。",
                **({"url": profile["source_url"]} if profile.get("source_url") else {})}]
    existing_bios = {r["entity_id"] for r in content if r["section"]["kind"] == "biography"}
    terms = json.loads((ROOT / "config/p10_character_relation_search_terms.json").read_text(encoding="utf-8"))["terms"]
    biography_counts = {}
    for actor in catalog:
        eid = actor["entity_id"]
        if actor["classification"] != "story_actor" or eid in existing_bios:
            continue
        name = re.sub(r"“[^”]+”", "", actor["name_zh"])
        actor_terms = {term for term in (name, *terms) if term and len(term) >= 2
                       and term in actor["name_zh"] and re.search(r"[\u4e00-\u9fff]", term)}
        if eid == "er:npc:160700":
            actor_terms = {"玛莉卡"}
        # Full names take priority. Search fragments are only used to select
        # explicitly attributed original excerpts, never to invent identities.
        # Names that are prefixes of other characters must not attach unrelated
        # item lore (Anna/Anastasia, Mary/Marika, Renna/Rennala).
        collisions = {"安娜": "安娜塔西亚", "玛莉": "玛莉卡", "蕾娜": "蕾娜菈"}
        def mentions_actor(body):
            return any(term in body.replace(collisions.get(term, "\0"), "") for term in actor_terms)
        minion_title_re = re.compile(
            r"(?:士兵|骑士|步兵|卫兵|小兵|民兵|精兵|佣兵|流刑).{0,6}(?:头盔|铠甲|臂甲|腿甲|腕套|护手|大盾|盾|剑|直剑|大剑|刺剑|矛|枪|戟|斧|骨灰)"
        )
        minion_body_re = re.compile(r"(?:侍奉|并肩作战|追随|效忠|属于).{0,16}(?:士兵|骑士|部下)(?:们)?(?:穿戴|持有|使用)")
        core_title_re = re.compile(r"(?:追忆|大卢恩|火种|王斧|义手刀|圣剑|飞翼头盔|肖像|狮子铠)")

        def excerpt_sort_key(pair):
            key, body = pair
            title = titles[key]
            is_minion = (not core_title_re.search(title)) and (
                bool(minion_title_re.search(title))
                or (len(body) < 120 and bool(minion_body_re.search(body)))
            )
            has_term_in_title = any(term in title for term in actor_terms)
            is_remembrance_or_rune = ("追忆" in title or "大卢恩" in title) and (
                has_term_in_title or any(term in body for term in actor_terms)
            )
            if is_remembrance_or_rune:
                tier = 0
            elif not is_minion and (has_term_in_title or core_title_re.search(title)):
                tier = 1
            elif not is_minion and any(term in body.split("\n\n")[0] for term in actor_terms):
                tier = 2
            elif not is_minion:
                tier = 3
            else:
                tier = 4
            return (tier, -min(len(body), 260), key)

        matches = [(key, body) for key, body in lore.items()
                   if not titles[key].startswith("说明：") and mentions_actor(body)]
        matches.sort(key=excerpt_sort_key)
        excerpts, used_text = [], set()
        for key, body in matches:
            if body in used_text:
                continue
            used_text.add(body)
            excerpts.append({"document_id": key, "title": titles[key], "text": body})
            if len(excerpts) == 2:
                break
        paragraphs = [introductions[eid]] if eid in introductions else []
        if paragraphs or excerpts:
            content.append({"entity_id": eid, "section": {"kind": "biography", "availability": "partial", "context": {},
                "source_refs": [source, *introduction_sources.get(eid, [])], "data": {"paragraphs": paragraphs, "excerpts": excerpts,
                    "attribution": "简介按已审核支线整理；人物记述保留游戏原文和物品出处，涉及剧情剧透。原文提及人物不等于此形态独有的经历。"}}})
            biography_counts[eid] = {"introduction": bool(paragraphs), "excerpts": len(excerpts)}
    all_bios = existing_bios | biography_counts.keys()
    coverage = []
    for actor in catalog:
        eid = actor["entity_id"]
        data = archives.get(eid, {}).get("data", {})
        coverage.append({"entity_id": eid, "name": actor["name_zh"], "classification": actor["classification"],
            "biography": "available" if eid in all_bios else "not_applicable" if actor["classification"] != "story_actor" else "missing",
            "intro_review": biography_counts.get(eid, {}).get("introduction", eid in existing_bios),
            "conversations": len(data.get("conversations", [])),
            "dialogue_lines": sum(len(c["lines"]) for c in data.get("conversations", [])),
            "choice_count": len(data.get("menu_options", [])),
            "choice_effects_reviewed": sum(c["evidence_status"] != "unknown" for c in data.get("menu_options", [])),
            "dialogue_status": "script_bound" if data else "unresolved_or_no_script_match"})
    args.output.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    report = {"catalog": coverage, "original_dialogue_inputs": dialogue_manifest, "original_lore_inputs": lore_manifest,
              "summary": {"catalog": len(catalog), "biographies": len(all_bios), "authored_introductions": sum(r['intro_review'] for r in coverage),
                          "dialogue_actors": len(archives), "dialogue_lines": sum(r['dialogue_lines'] for r in coverage),
                          "missing_biographies": [r for r in coverage if r['biography']=='missing']}}
    args.output.with_suffix(".coverage.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k,v in report["summary"].items() if k!='missing_biographies'} | {"missing_biographies": len(report['summary']['missing_biographies'])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
