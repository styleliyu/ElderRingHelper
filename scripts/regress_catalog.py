"""Compare additional bilingual catalog samples and boundary probes across source snapshots."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path

from compare_search_responses import business
import elden_rag
from elden_rag import __version__
from elden_rag.evaluation.baseline.inputs import DATASETS, lf_digest, read, service, write
from elden_rag.evaluation.baseline.performance import QUERIES, start_run
from elden_rag.evaluation.baseline.probes import probes
from elden_rag.evaluation.baseline.quality import locked_cases
from elden_rag.evaluation.baseline.suite import fingerprint, load_entities, normalized
from elden_rag.retrieval import SearchRequest

LOCK = Path("evals/v0.2.10/expanded.json")
PROBES = {
    "class_base": "伊德斯骑士", "class_mod": "诺克斯神谕官",
    "place": "啜泣半岛", "homonym": "落雷", "homonym_en": "Determination",
    "boss": "老将尼奥", "short": "玛莲妮亚", "npc": "铁匠修古",
    "typo": "水鸟乱午", "typo_en": "Bloodhound's Fng",
    "description": "有没有能让我走路没声音的护符", "effect": "哪种箭能让敌人睡着",
    "acquisition": "打完满月女王能换什么法术", "relation": "米凯拉和玛莲妮亚是什么关系",
    "combined": "重量小于4且力量需求低于12的盾牌", "conflict": "重量大于20且重量小于3的武器",
    "empty": "极光码头的航海罗盘", "empty_en": "Tincloud Observatory Passport",
}


def samples(tables: dict, cases: list[dict]) -> list[dict]:
    used = {eid for c in cases for field in ("required", "acceptable", "forbidden") for eid in c[field]}
    reserved = {normalized(c["query"]) for c in cases}
    for name in DATASETS:
        reserved.update(normalized(q) for q in [*QUERIES.values(), *probes(name, True).values()])
    if reserved.intersection(map(normalized, PROBES.values())):
        raise ValueError("probe repeats a baseline query")
    reserved.update(map(normalized, PROBES.values()))
    identities = {v[3] for table in tables.values() for eid, v in table.items() if eid in used and v[3]}
    for table in tables.values():
        for eid, entry in table.items():
            if eid in used or entry[3] in identities:
                reserved.update(normalized(q) for q in entry[:2] if q)
    rows = []
    for name, table in tables.items():
        counts = Counter()
        freq = Counter(normalized(q) for v in table.values() for q in v[:2] if q)
        for eid in sorted(table, key=lambda k: fingerprint(["0210", name, k])):
            zh, en, kind, identity, primary, _ = table[eid]
            if not zh or not en or counts[kind] >= 8 or (identity and not primary):
                continue
            keys = {normalized(zh), normalized(en)}
            if (eid in used or identity in identities or keys & reserved or
                    any(len(k) < 2 or freq[k] != 1 for k in keys)):
                continue
            index = counts[kind] % 2
            rows.append(dict(dataset=name, kind=kind, language=("zh", "en")[index],
                             query=(zh, en)[index], target=eid))
            counts[kind] += 1
            used.add(eid)
            reserved.update(keys)
            if identity:
                identities.add(identity)
        rows.extend(dict(dataset=name, kind="probe-" + key, query=q, target=None) for key, q in PROBES.items())
    return rows


def suite() -> tuple[list[dict], dict]:
    tables = {n: load_entities(n) for n in DATASETS}
    cases, meta = locked_cases(tables)
    rows = samples(tables, cases)
    return rows, dict(baseline=meta["fingerprint"], fingerprint=fingerprint(rows),
                      counts={n: dict(Counter(r["kind"] for r in rows if r["dataset"] == n)) for n in DATASETS})


def replay(out: Path, reference: Path | None) -> None:
    cases, meta = suite()
    if read(LOCK) != meta:
        raise ValueError("expanded suite drift")
    start_run(out)
    root = Path(elden_rag.__file__).parent
    sources = {p.relative_to(root).as_posix(): lf_digest(p) for p in root.rglob("*.py")}
    write(out / "suite.json", dict(meta, version=__version__, package=fingerprint(sources)))
    rows = []
    for name in DATASETS:
        with closing(service(name)) as s:
            for case in cases:
                if case["dataset"] != name:
                    continue
                response = s.search(SearchRequest(case["query"], limit=20, limit_per_group=20))
                if response.build_id != s.repository.build_id or response.degraded_reason or response.status == "error":
                    raise ValueError(f"invalid response for {case}")
                ids = response.ordered_result_ids or [r.entity_id for g in response.groups for r in g.results]
                rows.append(dict(case, ids=list(ids), status=response.status,
                                 weak=[r.entity_id for r in response.weak_results],
                                 response=fingerprint(business(response.model_dump(mode="json")))))
    write(out / "rows.json", rows)
    if reference:
        prior = read(reference / "rows.json")
        changes = [i for i, (a, b) in enumerate(zip(prior, rows, strict=True)) if a != b]
        write(out / "changes.json", changes)
        if changes:
            raise SystemExit(f"{len(changes)} changed responses")
    print(len(rows), "responses", __version__)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    replay(args.output, args.reference)
