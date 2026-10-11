"""Combine original geography with reviewed, document-bound Ranni content."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--geography", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("candidate content already exists")
    content = json.loads(args.geography.read_text(encoding="utf-8"))
    review = json.loads((ROOT / "config/ranni_dialogue_review.json").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in (json.loads(line) for line in (ROOT / "data/normalized/documents.jsonl").read_text(encoding="utf-8").splitlines())}
    source = {"source_id": "bwiki_ranni_review", "kind": "opinion", "url": review["source_url"],
              "captured_at": "2026-10-11", "usage_restrictions": "社区整理仅作本地参考；游戏对白取自本地原文"}
    def lines(ids):
        return [{"document_id": "zhocn:NPC对话:" + str(value), "text": docs["zhocn:NPC对话:" + str(value)]["text"]} for value in ids]
    stages = []
    for index, scene in enumerate(review["scenes"]):
        base = lines(scene["document_ids"])
        stages.append({"stage_id": scene["stage_id"], "dialogue": {
            "dialogue_link_id": f"review:ranni:{index}", "document_id": base[0]["document_id"],
            "speaker_attribution": "manual_review", "speaker": {"entity_id": review["entity_id"], "role": "character", "name_zh": "魔女菈妮"},
            "listener_label": "褪色者（玩家）", "lines": base,
            "choices": [{"label": choice["label"], "condition": choice.get("condition"), "response": lines(choice["document_ids"]),
                         "effect": choice["effect"], "evidence_status": "guide"} for choice in scene["choices"]],
            "field_evidence": [{"evidence_id": f"bwiki-ranni-scene-{index}", "field_path": "dialogue",
                "level": "reviewed_derivation", "note": review["review_note"], "source_refs": [source]}]}})
    content.append({"entity_id": review["entity_id"], "section": {"kind": "reviewed_dialogue", "stages": stages}})
    content.append({"entity_id": review["entity_id"], "section": {"kind": "biography", "availability": "available", "context": {},
        "source_refs": [source], "data": {"paragraphs": [
            "菈妮是蕾娜菈与拉达冈的女儿，也是卡利亚王室的月之公主。她以魔女身份行动，初遇褪色者时自称蕾娜。",
            "她拒绝双指为自己安排的神人道路，舍弃原本的肉身，以人偶之身继续追寻自己的目标。布莱泽、伊吉与塞尔维斯是她身边的重要人物；褪色者可以选择接受她的委托。"
        ], "attribution": "根据BWIKI人物背景与游戏对白交叉整理；包含人物背景剧透。"}}})
    # Existing reviewed quest mentions provide directed links without guessing
    # required items from their occurrence in a paragraph.
    quest_root = ROOT / "artifacts/rag/p10/p3/wiki-v1/quest"
    quests = {q["quest_id"]: q for q in (json.loads(l) for l in (quest_root / "questlines.jsonl").read_text(encoding="utf-8").splitlines())}
    stage_quest = {s["stage_id"]: s["quest_id"] for s in (json.loads(l) for l in (quest_root / "quest_stages.jsonl").read_text(encoding="utf-8").splitlines())}
    by_entity = {r["entity_id"]: r["section"] for r in content if r["section"]["kind"] == "geography"}
    entities = {e["entity_id"]: e for e in (json.loads(l) for l in (ROOT / "artifacts/rag/p10/p3/priority-expansion-v1/package-v6/p0/entities.jsonl").read_text(encoding="utf-8").splitlines())}
    for line in (quest_root / "quest_mentions.jsonl").read_text(encoding="utf-8").splitlines():
        mention = json.loads(line)
        if mention.get("review_status") != "reviewed" or mention.get("mapping_status") != "mapped":
            continue
        target = mention.get("entity_id")
        if target not in by_entity:
            continue
        quest = quests[stage_quest[mention["stage_id"]]]
        for character in quest.get("character_entity_ids", []):
            if character not in entities:
                continue
            link = {"entity_id": character, "name": entities[character].get("name_zh") or entities[character]["name_en"],
                    "relation": "quest", "note": "已审核支线正文提及；不等于必需道具"}
            if link not in by_entity[target]["data"]["links"]:
                by_entity[target]["data"]["links"].append(link)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"sections": len(content), "dialogue_scenes": len(stages), "dialogue_lines": sum(len(s["dialogue"]["lines"]) + sum(len(c["response"]) for c in s["dialogue"]["choices"]) for s in stages), "sha256": hashlib.sha256(args.output.read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main()
