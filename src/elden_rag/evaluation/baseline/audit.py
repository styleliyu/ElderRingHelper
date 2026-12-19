from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from elden_rag.retrieval import SearchRequest

from .inputs import DATASETS, current, database, read, root, service, write
from .performance import start_run
from .quality import locked_cases
from .scoring import groups
from .suite import load_entities

GUIDES = {
    "eldenring": {"er:goods:7300": ("蒙格", "祭坛", "石棺", "蒙葛特"),
                  "er:weapon:34090000": ("海妲", "三指", "触碰")},
    "convergence": {"er:weapon:6030000": ("摩恩城尖塔", "宝箱"),
                    "er:weapon:41510000": ("安帕赫支线",),
                    "er:protector:5184000": ("幽影城大桥",),
                    "er:weapon:18250000": ("法姆·亚兹拉",)},
}


def numeric_checks(instance, db) -> list[dict]:
    rows = []
    for weight, strength in ((5, 15), (8, 12), (12, 18)):
        query = f"重量小于{weight}并且力量需求小于{strength}的武器"
        result = instance.search(SearchRequest(query, limit_per_group=20))
        checks = []
        for group in result.groups:
            for hit in group.results:
                valid = {hit.entity_id, *(v["entity_id"] for v in hit.variants)}
                matches = []
                for config in hit.matching_configurations:
                    eid = config["entity_id"]
                    context = config["context"]
                    records = db.execute(
                        "SELECT v.value FROM detail_records d, json_each(d.computed_json,'$.equipment.rows') v "
                        "WHERE d.entity_id=? AND d.context=? AND d.detail_kind='weapon'", (eid, context))
                    values = config["values"]
                    ok = (eid in valid and context in ("shared", "pve")
                          and values.get("weight") is not None and values["weight"] < weight
                          and (values.get("requirements") or {}).get("strength") is not None
                          and values["requirements"]["strength"] < strength
                          and any(raw.get("affinity") == config.get("affinity")
                                  and raw.get("upgrade_level") == config.get("upgrade_level")
                                  and all(raw.get(k) == v for k, v in values.items())
                                  for raw in (json.loads(record[0]) for record in records)))
                    matches.append(dict(entity=eid, context=context, ok=ok))
                checks.append(dict(id=hit.entity_id, configs=matches,
                                   ok=bool(matches) and all(x["ok"] for x in matches)))
        rows.append(dict(query=query, hits=checks, ok=bool(checks) and all(x["ok"] for x in checks)))
    return rows


def audit(out: Path) -> None:
    source = out.parent / "quality"
    tables = {name: load_entities(name) for name in DATASETS}
    cases, locked = locked_cases(tables)
    previous = read(source / "suite.json")
    previous.setdefault("scorer_lf", locked["scorer_lf"])
    if previous != locked or read(source / "cases.json") != cases:
        raise ValueError("quality suite mismatch")
    rows = [json.loads(line) for line in (source / "rows.jsonl").read_text("utf8").splitlines()]
    expected = {(c["id"], m) for c in cases for m in ("serving", "p1", "no_auto", "vector", "bm25")
                if m == "serving" or c["split"] != "independent"}
    if len(rows) != len(expected) or {(r["id"], r["mode"]) for r in rows} != expected:
        raise ValueError("incomplete quality run")
    start_run(out)
    if read(out / "run.json")["inputs"] != read(source / "run.json")["inputs"]:
        raise ValueError("quality inputs mismatch")
    invalid = []
    for case in cases:
        for eid in case["required"]:
            entry = tables[case["dataset"]][eid]
            scope = case["scope"].get("content_scope", "all")
            if ((case["types"] and entry[2] not in case["types"])
                    or (scope != "all" and (scope == "dlc") != bool(entry[5]))):
                invalid.append(case["id"])
    typo = [dict(id=r["id"], weak=r["weak"], ids=r["ids"], invalid=r["id"] in invalid,
                 suggested=bool(set(r["weak"]) & set(r["required"])))
            for r in rows if r["kind"] == "typo" and r["mode"] == "serving"]
    write(out / "labels.json", dict(invalid=invalid, typo=typo))
    write(out / "without_typo.json", groups([r for r in rows if r["kind"] != "typo" and r["id"] not in invalid]))
    failed = False
    for name in DATASETS:
        with closing(database(name)) as db, closing(service(name)) as instance:
            guides = {}
            for eid, terms in GUIDES[name].items():
                records = db.execute("SELECT acquisition_id,prerequisites_json FROM acquisitions WHERE entity_id=?",
                                     (eid,)).fetchall()
                guides[eid] = [aid for aid, text in records if all(term in (text or "") for term in terms)]
            path = root(name, "detail") / current(name, "detail")["database_path"]
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as detail:
                checks = numeric_checks(instance, detail)
            write(out / f"{name}.json", dict(guides=guides, numeric=checks))
            failed |= not all(guides.values()) or not all(row["ok"] for row in checks)
    if failed:
        raise SystemExit("review acquisition or same-row numeric checks")
