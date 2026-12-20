"""One serving-only evaluation of the frozen local 0.2.10 holdout."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path

from elden_rag.evaluation.baseline import scoring
from elden_rag.evaluation.baseline.inputs import DATASETS, database, lf_digest, read, service, write
from elden_rag.evaluation.baseline.performance import start_run
from elden_rag.evaluation.baseline.quality import evaluate, locked_cases
from elden_rag.evaluation.baseline.suite import fingerprint, load_entities, normalized
from regress_catalog import LOCK, QUERIES, probes, samples

HOLDOUT = Path("evals/v0.2.10/holdout.json")
DESCRIPTIONS = {
    "eldenring": {
        8170: "想提高熔岩伤害应该挂哪个护符",
        8130: "翻滚或后跃接攻击能增伤的饰品",
        8110: "把武器扔出去打人更疼的锤子形护符",
        8090: "挡住攻击时减少非物理伤害的护符",
        8070: "既加弓射程又提高弩箭伤害的护符",
        8030: "哪块石头能增强踢击和踏地招式",
    },
    "convergence": {
        9160: "把燔祭延长到五秒的秘宝叫什么",
        9150: "想让免疫流血的怪也能出血要带什么秘宝",
        9140: "让冻伤扣百分之十二血的秘宝",
        9130: "能让召唤的仆从分担两成伤害的秘宝",
        9110: "附近打出失衡就回满精力的秘宝",
        9080: "能二段跳又能提高负重上限的秘宝",
    },
}
EMPTY = ("风铃雪原的蒸汽机票", "琉璃群岛广播塔", "碧潮港潜水相机", "棕熊车站的列车时刻表",
         "星砂河谷的发电机", "苍松航空登机牌", "霜叶谷自动售货机", "云海公园的摩天轮",
         "Amber Ferry Timetable", "Ivory Metro Ticket", "Opal Orchard Radio", "Copper Valley Telescope")


def build(tables: dict) -> tuple[list[dict], dict]:
    prior, _ = locked_cases(tables)
    expanded = samples(tables, prior)
    if fingerprint(expanded) != read(LOCK)["fingerprint"]:
        raise ValueError("prior exposure changed")
    used = {eid for c in prior for key in ("required", "acceptable", "forbidden") for eid in c[key]}
    used.update(r["target"] for r in expanded if r["target"])
    seen = {normalized(r["query"]) for r in prior + expanded}
    for name in DATASETS:
        seen.update(normalized(q) for q in [*QUERIES.values(), *probes(name, True).values()])
    identities = {v[3] for t in tables.values() for eid, v in t.items() if eid in used and v[3]}
    for table in tables.values():
        for eid, entry in table.items():
            if eid in used or entry[3] in identities or any(normalized(q) in seen for q in entry[:2] if q):
                seen.update(normalized(q) for q in entry[:2] if q)
    cases = []

    def add(dataset: str, kind: str, q: str, target: str | None) -> None:
        if normalized(q) in seen or target in used or (target and target not in tables[dataset]):
            raise ValueError("duplicate or missing target")
        seen.add(normalized(q))
        if target:
            used.add(target)
            entry = tables[dataset][target]
            seen.update(normalized(v) for v in entry[:2] if v)
            if entry[3]:
                identities.add(entry[3])
        cases.append(dict(id=f"holdout-0210-{len(cases)}", dataset=dataset, split="independent",
                          kind=kind, query=q, language="en" if q.isascii() else "zh", types=[], scope={},
                          required=[target] if target else [], acceptable=[], forbidden=[],
                          expected="results" if target else "empty"))

    for name, questions in DESCRIPTIONS.items():
        for number, query in questions.items():
            add(name, "description", query, f"er:accessory:{number}")
    for i, name in enumerate(DATASETS):
        table = tables[name]
        freq = Counter(normalized(q) for v in table.values() for q in v[:2] if q)
        for q in EMPTY[i::2]:
            if normalized(q) in freq:
                raise ValueError("negative matches catalog")
            add(name, "negative", q, None)
        counts = Counter()
        for eid in sorted(table, key=lambda k: fingerprint(["holdout-0210", name, k])):
            zh, en, kind, identity, primary, _ = table[eid]
            if not zh or not en or (identity and not primary) or eid in used or identity in identities:
                continue
            keys = {normalized(zh), normalized(en)}
            if counts[kind] >= 4 or keys & seen or any(len(k) < 2 or freq[k] != 1 for k in keys):
                continue
            add(name, kind, (zh, en)[counts[kind] % 2], eid)
            counts[kind] += 1
    return cases, dict(fingerprint=fingerprint(cases), scorer=lf_digest(Path(scoring.__file__)),
                       counts={n: dict(Counter(c["kind"] for c in cases if c["dataset"] == n)) for n in DATASETS})


def summarize(out: Path) -> None:
    rows = read(out / "rows.json")
    cases, meta = build({n: load_entities(n) for n in DATASETS})
    expected = [c for n in DATASETS for c in cases if c["dataset"] == n]
    if meta != read(HOLDOUT) or len(expected) != len(rows) or any(
        any(row[key] != value for key, value in case.items()) for case, row in zip(expected, rows)
    ):
        raise ValueError("incomplete or altered holdout")
    write(out / "summary.json", scoring.groups([dict(r, source="holdout-0210") for r in rows]))
    if any(r["failed"] or r.get("degraded") or r.get("scope_errors") for r in rows):
        raise SystemExit("review invalid holdout run")


def run(out: Path) -> None:
    tables = {n: load_entities(n) for n in DATASETS}
    cases, meta = build(tables)
    if meta != read(HOLDOUT):
        raise ValueError("holdout or scoring changed")
    start_run(out)
    rows = []
    for name in DATASETS:
        with closing(database(name)) as db, closing(service(name)) as instance:
            chunks = {r[0] for r in db.execute("SELECT chunk_id FROM chunks")}
            rows.extend(evaluate(instance, c, "serving", tables[name], chunks)
                        for c in cases if c["dataset"] == name)
    write(out / "rows.json", rows)
    summarize(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
