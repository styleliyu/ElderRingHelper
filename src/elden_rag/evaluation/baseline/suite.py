"""Build a local, deterministic suite without opening sealed acceptance inputs."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

from .inputs import DATASETS, database, digest

SOURCES = ("v0.2.3/acceptance", "p1/dev", "p2_5/dev", "p8/p3-fuzzy-dev",
           "p2_5/self-authored-challenge", "p2/dev", "p2_1/dev")
EXTRA = (
    ("alias", "月隐", ["er:weapon:9060000"]),
    ("english", "Moonveil", ["er:weapon:9060000"]),
    ("combined", "重量6.5且智力需求23的名刀月隐", ["er:weapon:9060000"]),
    ("acquisition", "盖尔坑道获取的名刀月隐", ["er:weapon:9060000"]),
    ("direction", "自己举盾省精力", ["er:accessory:4100"]),
    ("direction", "打举盾敌人更费精力护符", ["er:accessory:2070"]),
)
DESCRIPTIONS = {
    "eldenring": {
        8230: "处决完再打人能提高攻击力的短刀形护符",
        8220: "需要保持架势一会儿才能增伤的坠饰",
        8200: "喝露滴圣杯瓶时增强强韧度的护符",
        8190: "想让咏唱时间缩到最短，挨打更疼也可以，戴哪个护符",
        8160: "附近有人被催眠时加攻击力的护符是什么",
        8150: "拉弓精密射击时提高伤害的护符",
    },
    "convergence": {
        9260: "喝了灵药过三分钟能自动再补一瓶的秘宝",
        9220: "只能用血焰法术还会给武器常驻血焰刀刃的秘宝",
        9200: "限制神皮法术而且喝恢复瓶能触发宵色祝福的秘宝",
        9190: "古龙信仰武器放战技能用三层电流强化的秘宝",
        9180: "野兽武器战技可以触发熔炉治疗的秘宝",
        9230: "发生出血后增加七秒强韧度的腐败系秘宝",
    },
}
NEGATIVES = ("暮霭星盘投影仪", "寒星港的气压计", "翠羽山谷收音机", "深渊列车驾驶证",
             "青铜浮岛通行卡", "蓝鲸海岸潜航艇", "灰潮邮政无人机", "白塔卫星接收器",
             "翡翠火山测距仪", "紫杉雨林印票机", "水晶荒漠空调机", "暮色电池充电桩")


def normalized(text: str) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", text).casefold())


def fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def load_entities(name: str) -> dict:
    db = database(name)
    try:
        return {eid: (zh, en, kind, identity, primary, dlc) for eid, zh, en, kind, identity, primary, dlc in db.execute(
            "SELECT entity_id,name_zh,name_en,entity_type,identity_id,identity_primary,is_dlc FROM entities ORDER BY 1")}
    finally:
        db.close()


def assemble(entities: dict) -> tuple[list[dict], dict]:
    rows, excluded, hashes = [], [], {}
    seen, used = set(), set()

    def add(name: str, source: str, split: str, kind: str, item: dict) -> None:
        query, key = item["query"], item["query_id"]
        need = item.get("required_entity_ids", [])
        allow = item.get("acceptable_entity_ids", [])
        ban = item.get("forbidden_entity_ids", [])
        scope = item.get("data_scope", {})
        types = item.get("entity_type_filters", [])
        group = item.get("equivalence_group", key)
        signature = (name, normalized(query), tuple(sorted(types)), scope.get("content_scope", "all"),
                     scope.get("stat_context", "any"))
        missing = sorted(set(need + allow + ban) - entities[name].keys())
        if missing or signature in seen:
            excluded.append(dict(id=key, source=source, missing=missing, duplicate=signature in seen))
            return
        if set(need + allow) & set(ban) or bool(need) == (item["expected_status"] == "empty"):
            raise ValueError(key)
        seen.add(signature)
        used.update(need + allow + ban)

        rows.append(dict(id=key, dataset=name, source=source, split=split, kind=kind, group=group,
                         language="zh" if re.search("[一-鿿]", query) else "en", query=query,
                         types=types, scope=scope, required=need, acceptable=allow, forbidden=ban,
                         expected=item["expected_status"], evidence=item.get("evidence_expectation",
                                                                          item.get("evidence_requirements"))))

    for source in SOURCES:
        path = Path("evals") / (source + ".jsonl")
        hashes[source] = digest(path)
        for line in path.read_text("utf8").splitlines():
            item = json.loads(line)
            if source.startswith("p8"):
                target = item["expected_entity_id"]
                item.update(required_entity_ids=[target] if target else [], expected_status="results" if target else "empty")
            kind = item.get("primary_stratum", item.get("case", item["expected_status"]))
            add(item.get("dataset", "eldenring"), source, "regression", kind, item)
    for name in DATASETS:
        for index, (kind, query, ids) in enumerate(EXTRA):
            add(name, "handoff", "regression", kind, dict(query_id=f"{name}-extra-{index}", query=query,
                                                          required_entity_ids=ids, expected_status="results"))
    for name, questions in DESCRIPTIONS.items():
        for number, query in questions.items():
            target = f"er:accessory:{number}"
            if target in used or target not in entities[name]:
                raise ValueError(target)
            add(name, "description-v1", "independent", "description",
                dict(query_id=f"{name}-desc-{number}", query=query, required_entity_ids=[target],
                     expected_status="results"))
    # Reserve all names and identities touched by historical labels, including translations.
    reserved = {normalized(row["query"]) for row in rows}
    identities = {table[e][3] for table in entities.values() for e in used if e in table and table[e][3]}
    for table in entities.values():
        for eid, (zh, en, _, identity, _, _) in table.items():
            if eid in used or identity in identities:
                reserved.update(normalized(v) for v in (zh, en) if v)

    for i, name in enumerate(DATASETS):
        table = entities[name]
        freq = Counter(normalized(v) for entry in table.values() for v in entry[:2] if v)
        candidates = sorted(table, key=lambda eid: fingerprint(["028", name, eid]))
        for split, size in (("independent", 50), ("dev", 75)):
            count = 0
            for eid in candidates:
                zh, en, kind, identity, primary, _ = table[eid]
                if not zh or not en or not re.search("[一-鿿]", zh) or not en.isascii():
                    continue
                keys = {normalized(zh), normalized(en)}
                if (kind not in {"weapon", "talisman", "armor", "sorcery", "incantation"}
                        or eid in used or (identity and not primary) or identity in identities
                        or keys & reserved or any(freq[k] != 1 for k in keys)):
                    continue
                query = (zh, en)[count % 2]
                add(name, "unique-name-v1", split, kind, dict(query_id=f"{name}-{split}-{count}",
                    query=query, required_entity_ids=[eid], expected_status="results"))
                reserved.update(keys)
                if identity:
                    identities.add(identity)
                count += 1
                if count == size:
                    break
            if count != size:
                raise ValueError("insufficient unique names")
        for j, query in enumerate(NEGATIVES[i::2]):
            if normalized(query) in freq or normalized(query) in reserved:
                raise ValueError(query)
            add(name, "invented-v1", "independent", "empty", dict(query_id=f"{name}-negative-{j}",
                                                                 query=query, expected_status="empty"))
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("duplicate ID")
    return rows, dict(sources=hashes, excluded=excluded, fingerprint=fingerprint(rows))
