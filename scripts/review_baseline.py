"""Create a private offline inspection page from completed v0.2.8 runs."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from html import escape
from pathlib import Path
from statistics import median

from elden_rag.evaluation.baseline.inputs import DATASETS, read
from elden_rag.evaluation.baseline.performance import QUERIES, verify_inputs
from elden_rag.evaluation.baseline.probes import probes
from elden_rag.evaluation.baseline.suite import fingerprint, load_entities

LABEL = {"eldenring": "原版", "convergence": "法魂"}
SPLITS = {"regression": "回归", "independent": "独立", "dev": "开发"}


def outcome(row: dict) -> str:
    if row["failed"]:
        return "请求失败"
    if row["forbidden"]:
        return "命中排除项"
    if row["kind"] == "typo":
        return "建议命中" if set(row["weak"]) & set(row["required"]) else "建议未中"
    if row["expected"] == "empty":
        return "正确拒识" if row["rejected"] else ("误召" if row["ids"] else "待澄清")
    if not row["first"]:
        return "未命中"
    return ("部分命中" if row["recall20"] < 1 else "命中") + f" · #{row['first']}"


def render(folder: Path, expanded: Path) -> str:
    data = folder / "quality"
    binding = verify_inputs()
    for path in (data, folder / "cold", expanded / "cold"):
        if read(path / "run.json")["inputs"] != binding:
            raise ValueError("run inputs differ")
    cases = read(data / "cases.json")
    if fingerprint(cases) != read(data / "suite.json")["fingerprint"]:
        raise ValueError("suite changed")
    tables = {n: load_entities(n) for n in DATASETS}

    def names(name: str, ids: list[str]) -> str:
        return "、".join(tables[name][eid][0] or eid for eid in ids) or "—"

    records = []
    for path, extended in ((folder / "cold", False), (expanded / "cold", True)):
        batches = defaultdict(list)
        for file in sorted(path.glob("*-*.json")):
            b = read(file)
            batches[b["name"], b["key"]].append(b["rows"])
        if set(batches) != {(n, k) for n in DATASETS for k in probes(n, extended)}:
            raise ValueError("incomplete performance samples")
        for (name, key), samples in batches.items():
            first = [s[0] for s in samples]
            query = first[0].get("query") or QUERIES[key]
            repeat = [r["ms"] for s in samples for r in s if r["phase"] == "repeat"]
            records.append(("首查", LABEL[name], query, names(name, first[0]["ids"][:3]),
                            f"{len(first)} 轮 · {first[0]['status']}", median(r["ms"] for r in first),
                            f"{median(repeat):.1f} ms", key))
    seen = set()
    for line in (data / "rows.jsonl").read_text("utf8").splitlines():
        r = json.loads(line)
        if r["mode"] != "serving":
            continue
        if r["id"] in seen:
            raise ValueError("duplicate result")
        seen.add(r["id"])
        name = r["dataset"]
        note = "目标 " + names(name, r["required"])
        if r.get("weak"):
            note += " · 建议 " + names(name, r["weak"][:3])
        if r["forbidden"]:
            note += " · 排除 " + names(name, r["forbidden"])
        records.append((SPLITS[r["split"]], LABEL[name], r["query"], names(name, r["ids"][:3]),
                        outcome(r), r["ms"], note, r["id"]))
    if seen != {c["id"] for c in cases}:
        raise ValueError("incomplete results")
    markup = []
    for split, dataset, query, hits, status, ms, note, key in sorted(records, key=lambda x: -x[5]):
        fields = (dataset, query, hits, status, f"{ms:,.1f}", note)
        cells = "".join(f"<td>{escape(value)}</td>" for value in fields)
        markup.append(f'<tr data-group="{split}" data-ms="{ms}" title="{escape(key)}">{cells}</tr>')
    return TEMPLATE.replace("<!--rows-->", "\n".join(markup))


TEMPLATE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>双库逐题复核 · ElderRingHelper v0.2.8</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f5f0;color:#172e32;font:15px/1.6 system-ui}
main{max-width:1380px;margin:auto;padding:3vw}small{letter-spacing:.1em;color:#30675f;font-weight:700}
h1{font-size:clamp(24px,3vw,36px);margin:6px 0}p{margin:6px 0 20px;color:#456067}
section{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px}
select,input{background:white;border:1px solid #becac9;border-radius:7px;padding:9px;color:inherit;font:inherit}
input{flex:1;min-width:180px}div{overflow:auto;max-height:68vh;border:1px solid #ced9d6;border-radius:8px}
table{width:100%;border-collapse:collapse;background:white;min-width:910px}
th,td{text-align:left;padding:12px;border-bottom:1px solid #e1e8e6}
th{position:sticky;top:0;background:#173739;color:white;white-space:nowrap}
td:first-child,td:nth-child(4),td:nth-child(5){white-space:nowrap}td:nth-child(2){width:23%;font-weight:600}
td:nth-child(3){width:26%}td:nth-child(5){text-align:right;font-variant-numeric:tabular-nums}
tr:hover{background:#f0f7f3}.slow{color:#a44318;font-weight:bold}output{font-weight:bold}
</style><main><small>ELDERRINGHELPER　/　v0.2.8　/　本地资料</small>
<h1>双库逐题复核</h1>
<p>默认按服务内部耗时降序。首查展示新进程中位数、第一轮前三项与复访中位数。其他页展示当前服务单次结果，排名取前 20 项。仅限本机使用。</p>
<section><select aria-label="分组" id="group"><option>首查</option><option>回归</option><option>独立</option><option>开发</option></select>
<select aria-label="资料库" id="dataset"><option value="">全部资料库</option><option>原版</option><option>法魂</option></select>
<input type="search" id="query" placeholder="搜索词条、结果、状态或题号" aria-label="搜索">
<output id="count"></output></section>
<div><table><thead><tr><th>资料库</th><th>查询</th><th>前三项</th><th>状态</th><th>耗时 ms</th><th id="last">复访</th></tr></thead>
<tbody><!--rows--></tbody></table></div></main>
<script>
const byId = id => document.getElementById(id);
function update(){
 const group=byId('group').value, dataset=byId('dataset').value, q=byId('query').value.trim().toLowerCase();
 let n=0;
 for(const row of document.querySelectorAll('tbody tr')){
  row.hidden=row.dataset.group!==group || (dataset && row.cells[0].textContent!==dataset)
    || !(row.textContent+row.title).toLowerCase().includes(q);
  row.cells[4].classList.toggle('slow',Number(row.dataset.ms)>=1000);
  if(!row.hidden)n++;
 }
 byId('last').textContent=group==='首查'?'复访':'核对信息';
 byId('count').textContent=n+' 条';
}
document.addEventListener('input',update);update();
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("expanded_id")
    args = parser.parse_args()
    root = Path("artifacts/rag")
    if any(not value.replace("-", "").isalnum() for value in (args.run_id, args.expanded_id)):
        parser.error("invalid run ID")
    folder = root / args.run_id
    page = render(folder, root / args.expanded_id)
    with (folder / "review.html").open("x", encoding="utf8") as stream:
        stream.write(page)
