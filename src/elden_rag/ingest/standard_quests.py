"""Validate and organize quest guides while keeping branch and evidence boundaries."""
from collections import defaultdict
import json
from pathlib import Path
import sqlite3

from elden_rag.domain.p0 import QuestStage, QuestTransition
from .knowledge import Writer, encode

LABELS = {"normal": "推进", "optional": "可选", "exclusive": "互斥", "failure": "失败", "terminal": "结束"}


def record(row: sqlite3.Row) -> dict:
    return dict(schema_version=1, **{
        k.removesuffix("_json"): json.loads(v) if k.endswith("_json") else v
        for k, v in dict(row).items() if k not in ("build_id", "visibility")
    })


def stage_sources(data: dict) -> list[dict]:
    refs = list(data["source_refs"])
    evidence = list(data["field_evidence"])
    for key in ("conditions", "state_changes", "rewards"):
        for item in data[key]:
            evidence.extend(item["field_evidence"])
    for item in evidence:
        for ref in item["source_refs"]:
            if ref not in refs:
                refs.append(ref)
    return refs


def import_quests(w: Writer, source: sqlite3.Connection) -> list[str]:
    supplemented = []
    for q in source.execute("SELECT * FROM questlines"):
        w.db.execute("INSERT INTO quests VALUES(?,?,?,?,?,?,?,?)",
                     (w.key, q["quest_id"], q["name_zh"], q["name_en"], q["scope"], q["character_names_json"],
                      w.evidence(json.loads(q["source_refs_json"])), q["field_evidence_json"]))
    w.db.executemany("INSERT INTO quest_members VALUES(?,?,?,?)",
                     ((w.key, *row) for row in source.execute(
                         "SELECT quest_id,character_entity_id,display_order FROM questline_characters")))
    for row in source.execute("SELECT * FROM quest_stages"):
        data = record(row)
        refs = stage_sources(data)
        if refs != data["source_refs"]:
            supplemented.append(data["stage_id"])
        stage = QuestStage.model_validate(dict(data, source_refs=refs))
        key = w.key, stage.quest_id, stage.stage_id
        w.db.execute("INSERT INTO stages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (*key, stage.display_order, stage.title_zh, stage.title_en, stage.recap_zh, stage.recap_en,
                      stage.next_zh, stage.next_en, stage.hint_zh, stage.hint_en, stage.warning_zh, stage.warning_en,
                      stage.script_verification_status, row["location_names_json"], row["conditions_json"],
                      row["state_changes_json"], row["field_evidence_json"], w.evidence(refs)))
        w.db.executemany("INSERT INTO stage_locations VALUES(?,?,?,?)",
                         ((*key, location) for location in stage.location_entity_ids))
        for reward in stage.rewards:
            w.db.execute("INSERT INTO rewards VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (*key, reward.reward_ref_id, reward.entity_id, reward.name_zh, reward.name_en, reward.amount,
                          reward.mapping_status, encode(reward.model_dump(mode="json")["field_evidence"])))
    for row in source.execute("SELECT * FROM quest_transitions"):
        edge = QuestTransition.model_validate(record(row))
        w.db.execute("INSERT INTO transitions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                     (w.key, edge.quest_id, edge.transition_id, edge.from_stage_id, edge.to_stage_id, edge.transition_type,
                      edge.branch_group, edge.label_zh, edge.label_en, row["condition_ids_json"],
                      row["field_evidence_json"], w.evidence(json.loads(row["source_refs_json"]))))
    return supplemented


def guide(db: sqlite3.Connection, release: str, directory: Path) -> None:
    directory.mkdir()
    index = ["# 支线索引", "", "按资料顺序列出阶段。实际推进以分支为准。未核验的条件不可视作必经步骤。", ""]
    for number, q in enumerate(db.execute("SELECT * FROM quests WHERE release=? ORDER BY id", (release,)), 1):
        key = release, q["id"]
        stages = list(db.execute("SELECT * FROM stages WHERE release=? AND quest=? ORDER BY position", key))
        stages_by_id = {r["id"]: r for r in stages}
        edges = defaultdict(list)
        incoming = set()
        for edge in db.execute("SELECT * FROM transitions WHERE release=? AND quest=? ORDER BY id", key):
            edges[edge["origin"]].append(edge)
            incoming.add(edge["destination"])
        name = q["name_zh"] or q["name_en"]
        filename = f"{number:02}.md"
        index.append(f"- [{name}]({filename}) · {len(stages)} 阶段")
        page = [f"# {name}", "", "关联人物 " + "、".join(json.loads(q["characters"])),
                "", "以下按展示顺序编排。无入边仅表示资料未连接上一阶段。", ""]
        for s in stages:
            title = s["title_zh"] or s["title_en"]
            page += [f'<a id="step-{s["position"]}"></a>', f'## {s["position"]} · {title}', "",
                     f'脚本核验 {s["verification"]}' + (" · 无入边" if s["id"] not in incoming else ""), ""]
            for label, value in [("地点", "、".join(json.loads(s["locations"]))), ("进展", s["recap_zh"]),
                                 ("下一步", s["next_zh"]), ("提示", s["hint_zh"]), ("注意", s["warning_zh"])]:
                if value:
                    page += [f"**{label}**　{value}", ""]
            for column, label in [("conditions", "条件"), ("changes", "变化")]:
                for item in json.loads(s[column]):
                    page.append(f'- {label}　{item.get("summary_zh") or item.get("summary_en") or "待核对"}')
            for reward in db.execute("SELECT * FROM rewards WHERE release=? AND quest=? AND stage=? ORDER BY id",
                                     (*key, s["id"])):
                amount = f' × {reward["amount"]}' if reward["amount"] else ""
                page.append(f'- 奖励　{reward["name_zh"] or reward["name_en"]}{amount}（{reward["status"]}）')
            for edge in edges[s["id"]]:
                target = stages_by_id.get(edge["destination"])
                link = f'[{target["title_zh"] or target["title_en"]}](#step-{target["position"]})' if target else ""
                page.append(f'- {LABELS[edge["kind"]]}　{edge["label_zh"] or ""} {link}'.rstrip())
            page += ["", f'依据编号 `{s["proof"]}`', ""]
        (directory / filename).write_text("\n".join(page), encoding="utf8")
    (directory / "index.md").write_text("\n".join(index) + "\n", encoding="utf8")
