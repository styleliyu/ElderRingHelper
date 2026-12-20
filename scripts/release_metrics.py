"""Rebuild the local v0.2.11 evidence summary. Never export individual queries or machine paths."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from elden_rag.evaluation.baseline.performance import distribution
from elden_rag.evaluation.baseline.scoring import summarize
from elden_rag.evaluation.baseline.suite import fingerprint

ROOT = Path("artifacts/rag")
DOC = Path("docs/METRICS.md")
ARCHIVE = Path("docs/archive/releases/v0.2.11")
NAMES = {"eldenring": "原版", "convergence": "法魂"}
RUNS = {
    "v028/cold": "fe777e7", "v028wide/http": "4c57e39", "v029wide/http": "ef5ca26",
    "v0210a/quality": "266d39b", "v0210a/audit": "266d39b", "v0210a/cold": "266d39b",
    "v0210/holdout": "dce8ad3", "v0210wide/http": "ebce7e6",
    "v0210/prepared": "266d39b", "v0210/indexed": "11903e6",
    "v0211/prepared": "59e5474", "v0211/indexed": "59e5474",
}


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def parity(old: dict, new: dict, size: int) -> None:
    require(len(old) == size and old.keys() == new.keys(), "missing or unexpected replay cases")
    for key, row in new.items():
        require(row["dataset"] == old[key]["dataset"] and row["response"] == old[key]["response"]
                and row["status"] == old[key]["status"] != "error" and not row.get("degraded"),
                "changed, failed or degraded response")


def test_counts(xml: bytes) -> tuple[dict, Counter]:
    cases = ET.fromstring(xml).findall(".//testcase")
    require(bool(cases), "empty test report")
    issues = Counter()
    counts = Counter()
    for case in cases:
        outcome = next((e for e in case if e.tag in ("failure", "error", "skipped")), None)
        if outcome is None:
            counts["passed"] += 1
            continue
        counts[outcome.tag] += 1
        cause = next((s for s in ("p1-4529453fc01e697b", "p9-questlines-p3-t3-check")
                      if s in ET.tostring(outcome, encoding="unicode")), "other")
        issues[case.get("classname"), case.get("name"), outcome.tag, cause] += 1
    return dict(counts), issues


def quality(rows: list[dict]) -> dict:
    require(bool(rows) and len({r["id"] for r in rows}) == len(rows), "empty or duplicate samples")
    require(not any(r["failed"] or r.get("scope_errors") or r.get("degraded") for r in rows),
            "failed, out-of-scope or degraded query")
    return {k: v for k, v in summarize(rows).items() if k != "latency_ms"}


def collect() -> dict:
    hashes = {}

    def raw(path: str) -> bytes:
        content = (ROOT / path).read_bytes()
        hashes[path] = hashlib.sha256(content).hexdigest()
        return content

    def read(path: str):
        return json.loads(raw(path))

    inputs = json.loads(Path("evals/v0.2.8/inputs.json").read_bytes())
    inputs.pop("config_lf")
    original = deepcopy(inputs)
    prepared = read("v0211/prepared/run.json")["inputs"]
    for name in NAMES:
        binding = prepared["datasets"][name]
        prefix = "rag/" + binding["rag"] + "/fuzzy-index."
        for suffix in ("bin", "json"):
            inputs["datasets"][name]["files"][prefix + suffix] = binding["files"][prefix + suffix]
    runs = {}
    for folder, commit in RUNS.items():
        run = read(folder + "/run.json")
        expected = original if folder.startswith("v028") else inputs
        require(run["commit"].startswith(commit) and run["inputs"] == expected,
                f"wrong build or inputs in {folder}")
        runs[folder] = dict(commit=run["commit"], lock=run["lock"],
                            date=datetime.fromtimestamp(run["start"], timezone(timedelta(hours=8))).date().isoformat())
    suite = json.loads(Path("evals/v0.2.8/suite.json").read_bytes())
    require(read("v0210a/quality/suite.json") == suite, "scoring or suite drift")
    old, new = [read(v + "/prepared/results.json") for v in ("v0210", "v0211")]
    require(old["suite"] == new["suite"] == suite["fingerprint"], "different replay suite")
    parity(old["rows"], new["rows"], 570)
    expanded = read("v0211/indexed/rows.json")
    lock = json.loads(Path("evals/v0.2.10/expanded.json").read_bytes())
    require(expanded == read("v0210/indexed/rows.json") and len(expanded) == 309 and
            read("v0211/indexed/suite.json")["fingerprint"] == lock["fingerprint"], "expanded replay drift")
    require(read("v0211/prepared/changes.json") == {} and read("v0211/indexed/changes.json") == [],
            "unresolved changes")
    rows = [json.loads(line) for line in raw("v0210a/quality/rows.jsonl").splitlines()]
    require(len(rows) == 2044, "incomplete quality run")
    serving = [r for r in rows if r["mode"] == "serving"]
    fresh = read("v0210/holdout/rows.json")
    fields = "id dataset split kind query language types scope required acceptable forbidden expected".split()
    cases = [{k: r[k] for k in fields} for r in sorted(fresh, key=lambda r: int(r["id"].split("-")[-1]))]
    holdout = json.loads(Path("evals/v0.2.10/holdout.json").read_bytes())
    require(fingerprint(cases) == holdout["fingerprint"], "holdout drift")
    groups = {"dev": 150, "regression": 234, "independent": 124, "holdout": 152}
    scores = {}
    for split, count in groups.items():
        part = fresh if split == "holdout" else [r for r in serving if r["split"] == split]
        require(len(part) == count, "incorrect split size")
        scores[split] = {"all": quality(part), **{n: quality([r for r in part if r["dataset"] == n]) for n in NAMES}}
    detail = [r for r in fresh if r["kind"] == "description"]
    names = [r for r in fresh if r["kind"] not in ("description", "negative")]
    checks = {}
    for n in NAMES:
        audit = read(f"v0210a/audit/{n}.json")
        hits = [h for q in audit["numeric"] for h in q["hits"]]
        diag = read(f"v0210wide/http/{n}.json")
        binding = inputs["datasets"][n]
        require(diag["diag"]["build_id"] == binding["rag"] and
                diag["diag"]["detail"]["build_id"] == binding["detail"], "catalog build mismatch")
        require(audit["guides"] and all(audit["guides"].values()) and hits and
                all(q["ok"] for q in audit["numeric"]) and all(h["ok"] for h in hits), "audit failure")
        checks[n] = dict(catalog=diag["catalog"], guides=len(audit["guides"]), hits=len(hits),
                         **{k: binding[k] for k in ("rag", "detail", "version", "points")})
    http = {}
    for v in ("v028wide", "v029wide", "v0210wide"):
        base = v + "/http/"
        stats = {}
        for level in ("1", "2"):
            data = read(base + f"http-{level}.json")
            require(len(data["rows"]) == 250 and all(not r["degraded"] and
                    r["build"] == checks[r["name"]]["rag"] for r in data["rows"]), "invalid HTTP run")
            stats[level] = {k: data[k] for k in ("qps", "latency", "memory")}
        browser = read(base + "browser.json")
        stats["browser"] = browser["browser"]
        for action in ("search", "switch"):
            stats[action] = distribution([r["visibleMs"] for r in browser["rows"]
                                          if (r["action"] == "switch") == (action == "switch")])
            require(stats[action]["n"] == (9 if action == "switch" else 33), "incomplete browser run")
        http[v] = stats
    cold = {v: read(v + "/cold/summary.json") for v in ("v028", "v0210a")}
    for v, summary in cold.items():
        require(len(summary) == 30 and all(s["n"] == (18 if k.endswith("/open") else
                15 if k.endswith("/repeat") else 3) for k, s in summary.items()), f"incomplete timings in {v}")
    old_counts, prior = test_counts(raw("v0210/tests.xml"))
    counts, issues = test_counts(raw("v0211/tests.xml"))
    require(issues == prior and counts == old_counts, "review changed backend test outcomes")
    web = raw("v0211/web.log").decode("utf8")
    tests = re.search(r"Tests\s+(\d+) passed \((\d+)\)", web)
    require(tests is not None and tests[1] == tests[2] and '"violations": 0' in web and
            '"status": "passed"' in web, "incomplete web verification")
    return dict(version="0.2.11", scope="local", runs=runs, evidence=hashes, datasets=checks, scores=scores,
                replay=len(new["rows"]), expanded=len(expanded), names=quality(names), description=quality(detail),
                cold=cold, http=http, pytest=counts, web_tests=int(tests[1]))


def render(data: dict) -> str:
    tests = data["pytest"]
    lines = [
        "# ElderRingHelper 检索指标 · v0.2.11",
        "",
        "**2026-12-20 本地交付，未发布。** 本版更新报告和版本声明，未改检索。"
        "线上最近一次有据可查的交付为 2026-11-28 的 v0.2.6（79e7af5），本次未访问生产环境。"
        "当前部署、私有包、在线质量与延迟均未核验。见[生产记录](project/CURRENT-STATE.md)。",
        "",
        "## 本次实测 · v0.2.11 候选 59e5474",
        "",
        f"- 与 v0.2.10 同一预建双库回放，常规 {data['replay']} 份、扩展 {data['expanded']} 份业务响应均一致。"
        "常规含 508 题和 62 个场景。按请求计数，有重复词条。只忽略计时，核对顺序、弱建议、配置和证据。",
        f"- 前端 {data['web_tests']} 项通过，构建及静态审计通过。后端全量 {tests['passed']} 通过、"
        f"{tests['failure']} 失败、{tests['error']} 准备错误、{tests['skipped']} 跳过。"
        "与上版逐项核对，旧 P1 构建缺失影响 60 项，P9 支线投影缺失影响 1 项。全量未通过。",
        "- 未重测性能或新增独立题。以下沿用数据限相同检索实现、依赖、模型与双库绑定。"
        "首次独立验收与已曝光题回放不可合并计分。",
        "",
        "## 沿用 · 2026-12-20 v0.2.10 本地质量",
        "",
        "| 库 | 资料版本 | 检索 / 详情 | 目录 / 向量 | 获取目标 / 配置命中核对 |",
        "|---|---|---|---:|---:|",
    ]
    for n, label in NAMES.items():
        d = data["datasets"][n]
        lines.append(f"| {label} | {d['version']} | {d['rag']} / {d['detail']} | {d['catalog']} / "
                     f"{d['points']} | {d['guides']} / {d['hits']} |")
    lines += [
        "",
        "下表正例按题宏平均，拒识只计应空题。开发和回归取自 266d39b，新独立题取自 dce8ad3。"
        "旧独立题在 v0.2.8 已曝光。新题由程序和 AI 基于本机资料生成，未经外部盲审，现也已曝光。",
        "",
        "| 用途 | 库 | 正例 | Hit@1 | MRR@20 | Recall@5 | Recall@20 | 正确拒识 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for split, title in (("dev", "开发"), ("regression", "回归"), ("independent", "旧独立回放"), ("holdout", "新独立")):
        for n, label in NAMES.items():
            s = data["scores"][split][n]
            count = s["negative"]
            rejected = f"{round(s['rejected'] * count)}/{count}" if count else "无负例"
            lines.append(f"| {title} | {label} | {s['positive']} | {s['hit1']:.2%} | {s['rr20']:.4f} | "
                         f"{s['recall5']:.2%} | {s['recall20']:.2%} | {rejected} |")
    desc, names = data["description"], data["names"]
    fresh = data["scores"]["holdout"]["all"]
    lines += [
        "",
        f"- 新独立查名首位 {names['hit1']:.2%}（{names['n']} 题）。描述首位 "
        f"{round(desc['hit1'] * desc['n'])}/{desc['n']}，前五 {round(desc['recall5'] * desc['n'])}/{desc['n']}。"
        "原版熔岩增伤、踢击踏地强化漏召。虚构名称 12 题中 5 题误召，均为中文。旧版复核同样失误。",
        f"- 新独立题中有 {round(fresh['with_source'] * fresh['with_source_n'])} 题命中且有来源，"
        f"{round(fresh['located_chunk'] * fresh['located_chunk_n'])} 题有可定位块。"
        "来源可定位不保证语义支持。旧回归 9 道歧义仅 3 道集齐目标，法魂仍有 1 道命中禁止结果。"
        "旧错字题有 1 道类型标注过期，原分母保留。",
        "",
        "## 沿用 · Windows 本机耗时与资源",
        "",
        "以下对照 2026-12-19 v0.2.8 与 2026-12-20 v0.2.10。Python 3.11.9，保留系统文件缓存，"
        "BLAS、OMP、MKL 各一线程。每库每场景 3 个新进程，每进程复访 5 次。表中为中位数，单位 ms。"
        "v0.2.10 使用匹配的预建纠错索引。不同日测量且部分与其他测试重叠，无法分离机器负载影响。",
        "",
        "| 场景 | 原版首查 | 法魂首查 | 原版复访 | 法魂复访 |",
        "|---|---:|---:|---:|---:|",
    ]

    def pair(key: str) -> str:
        return " → ".join(f"{data['cold'][v][key]['p50']:.1f}" for v in ("v028", "v0210a"))

    for key, label in (("full", "全名"), ("alias", "简称"), ("typo", "错字"), ("description", "坠落减伤"),
                       ("combined", "重量智力"), ("voice", "发声道具")):
        values = [pair(f"{n}/{key}/{phase}") for phase in ("first", "repeat") for n in NAMES]
        lines.append("| " + " | ".join([label, *values]) + " |")
    lines.append("")
    for n, label in NAMES.items():
        lines.append(f"- {label}服务打开 {pair(n+'/open')} ms。闲置 15 秒后简称 {pair(n+'/alias/idle')} ms，"
                     f"减伤 {pair(n+'/description/idle')} ms。")
    lines += ["", "回环 HTTP 预热 50 次，每档 250 次，两库各半。峰值与结束工作集取并发 2 结束时，含客户端与映射页。",
              "", "| 版本 | 并发 | 原版 P50 / P95 ms | 法魂 P50 / P95 ms | 合计请求/秒 |",
              "|---|---:|---:|---:|---:|"]
    versions = {"v028wide": "v0.2.8", "v029wide": "v0.2.9", "v0210wide": "v0.2.10"}
    for v, label in versions.items():
        for level in ("1", "2"):
            perf = data["http"][v][level]
            lat = [perf["latency"][n] for n in NAMES]
            lines.append(f"| {label} | {level} | " + " | ".join(f"{s['p50']:.0f} / {s['p95']:.0f}" for s in lat)
                         + f" | {perf['qps']:.1f} |")
    lines += ["", "| 版本 | 峰值 / 结束 MiB | Edge 搜索 P50 / P95 ms | 切库 P50 / P95 ms |",
              "|---|---:|---:|---:|"]
    for v, label in versions.items():
        info = data["http"][v]
        mem = info["2"]["memory"]
        lines.append(f"| {label} | {mem['peak']/2**20:.0f} / {mem['rss']/2**20:.0f} | "
                     + " | ".join(f"{info[k]['p50']:.0f} / {info[k]['p95']:.0f}" for k in ("search", "switch")) + " |")
    lines += [
        "",
        "Edge 英文桌面页每版 33 次搜索、9 次切库。v0.2.10 结束工作集比优化前高约 59 MiB，"
        "普通搜索 P95 高于 v0.2.9。浏览器补丁版本不同，保留观察，未证明长期增长或确定退化原因。",
        "",
        "## 未测与复现",
        "",
        "本版未实测手机、生产图标和部署包、长时驻留、付费模型、发布恢复或线上性能。"
        "双语详情仍有地点与正文缺译。历史输入恢复后需重跑受阻测试。"
        "详见[交付记录](archive/releases/v0.2.11/EXECUTION.md)、[机器摘要](archive/releases/v0.2.11/REPORT.json)"
        "与[逐项回归口径](archive/releases/v0.2.10/EXECUTION.md)。",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="create the version snapshot and metrics page")
    args = parser.parse_args()
    data = collect()
    snapshot = ARCHIVE / "REPORT.json"
    outputs = {snapshot: json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", DOC: render(data)}
    if args.write and not snapshot.exists():
        snapshot.write_text(outputs[snapshot], encoding="utf8", newline="\n")
    if args.write and DOC.exists():
        require(DOC.read_text(encoding="utf8").startswith("# ElderRingHelper 检索指标 · v0.2.11\n"),
                "refuse to replace another version's metrics page")
    for path, content in outputs.items():
        if args.write and path == DOC:
            path.write_text(content, encoding="utf8", newline="\n")
        require(path.read_text(encoding="utf8") == content, f"report drift in {path}")
    print("v0.2.11 evidence and reports match")


if __name__ == "__main__":
    main()
