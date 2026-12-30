"""Exercise every ordered library pair on the local Wiki. No service or browser installation.

    uv run --offline --no-project --with playwright python -B scripts/smoke_wiki_switches.py --chromium PATH

Use --source, --target and --width to repeat individual checks in a fresh report.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, unquote, urlsplit

if __package__:
    from . import smoke_wiki_browser as smoke
else:
    import smoke_wiki_browser as smoke

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Locator


BASE = "eldenring"
GAMES = (BASE, "convergence", "the-hollow-throne")
GUIDES = ("reforged-guide", "graceborne-guide", "clever-guide", smoke.GUIDE,
          "age-of-night-guide", "erte-guide", "golden-age-guide")
LIBRARIES = GAMES + GUIDES
CONTROLS = (
    ("missing", BASE, smoke.GUIDE, smoke.STAFF, None),
    ("replacement", BASE, smoke.GUIDE, smoke.MOON, smoke.REPLACEMENT),
    ("original", smoke.GUIDE, BASE, smoke.REPLACEMENT, smoke.MOON),
)


class Unverified(Exception):
    """No safe expectation or readable endpoint for this case."""


def prefix(owner: str) -> str:
    return "" if owner == BASE else "/datasets/" + owner


def registry(data: dict) -> dict[str, dict]:
    rows = data.get("datasets") or []
    books = {row["id"]: row for row in rows if isinstance(row, dict) and row.get("id") in LIBRARIES}
    if data.get("default") != BASE or len(books) != len(rows) or set(books) != set(LIBRARIES):
        raise Unverified("registry_mismatch")
    return books


def require_book(row: dict) -> None:
    caps = row.get("capabilities") or {}
    if (row.get("available") is not True or row.get("api_prefix") != prefix(row["id"])
            or not all(caps.get(k) is True for k in ("detail", "catalog"))
            or not (row.get("release") or {}).get("release")
            or (row["id"] in GUIDES and not (row.get("mod_collection") or {}).get("items"))):
        raise Unverified("library_unavailable")


def destination(books: dict[str, dict], source: str, target: str, detail: dict) -> str | None:
    """Only a directed, same-edition replacement can authorize a replacement button."""
    require_book(books[target])
    if BASE in (source, target) and all(books[k]["capabilities"].get("dataset_comparison") for k in (source, target)):
        raise Unverified("comparison_requires_review")
    links = [row for row in detail.get("replacements") or [] if row.get("dataset") == target]
    if not links:
        return None
    guide = target if source == BASE else source
    direction = "replaced_by" if source == BASE else "replaces"
    if (len(links) != 1 or BASE not in (source, target) or guide not in GUIDES
            or links[0].get("direction") != direction or not links[0].get("entity_id")
            or links[0].get("version") != books[guide]["release"]["release"]):
        raise Unverified("ambiguous_or_stale_replacement")
    return links[0]["entity_id"]


def citation(source: str, target: str, detail: dict) -> tuple[str, str] | None:
    """A Mod comparison can cite the base article without establishing a replacement."""
    if source not in GAMES[1:] or target != BASE:
        return None
    diffs = [row for row in detail.get("sections") or [] if row.get("kind") == "dataset_diff"]
    if len(diffs) > 1:
        raise Unverified("ambiguous_citation")
    if not diffs or diffs[0].get("availability") not in ("available", "partial"):
        return None
    data = diffs[0].get("data") or {}
    if (data.get("dataset_id") != source or data.get("paired_dataset_id") != BASE
            or data.get("status") not in ("modified", "unchanged", "partial")):
        return None
    key = data.get("paired_entity_id")
    if (not isinstance(key, str) or not re.fullmatch(r"er:[a-z_]+:[0-9]+", key)
            or not all(isinstance(data.get(field), str) and data[field].strip()
                       for field in ("paired_name_zh", "paired_name_en"))):
        return None
    return key, data["paired_name_zh"]


def no_match_message(book: dict) -> str:
    if book["capabilities"].get("catalog_names_only") is True:
        return "所选库只提供名称，已保留原文。"
    if book["id"] in GUIDES and book.get("scope") == "excerpt":
        return "图鉴暂无已核实的替换记录，已保留原文。"
    return "暂无可靠的对应词条，已保留当前阅读位置。"


def catalog(p: smoke.Probe, owner: str) -> Locator:
    first = p.page.locator(f'.app-shell[data-dataset="{owner}"] .catalog-results a.result-link').first
    first.wait_for()
    url = urlsplit(p.page.url)
    query = parse_qs(url.query)
    p.check(query.get("dataset", [BASE]) == [owner] and "datasets" not in query
            and url.fragment.partition("?")[0] == "/search", "wrong_catalog")
    p.check(p.requests[f"{prefix(owner)}/v1/catalog"] > 0, "missing_catalog_read")
    p.viewport()
    return first


def source_reads_only(reads: Counter[str], owner: str, sample: str) -> bool:
    """One article plus at most three distinct, same-book mechanics for further reading."""
    base = f"{prefix(owner)}/v1/entries/"
    details = {path: count for path, count in reads.items() if path.endswith("/detail")}
    if details.pop(base + sample + "/detail", None) != 1:
        return False
    if not details:
        return True
    if owner == BASE and sample.startswith("er:weapon:"):
        rules = {base + "er:mechanic:vanilla-" + rule + "/detail" for rule in ("equip-load", "weapon-scaling")}
        return details.keys() <= rules and all(count == 1 for count in details.values())
    if owner == BASE or not sample.startswith("er:mechanic:") or len(details) > 3:
        return False
    namespace = {"convergence": "conv", "the-hollow-throne": "tht"}.get(owner, owner)
    pattern = re.escape(base + "er:mechanic:" + namespace + "-") + r"[a-z0-9]+(?:-[a-z0-9]+)*/detail"
    return all(count == 1 and re.fullmatch(pattern, path) for path, count in details.items())


def check_source(
    p: smoke.Probe, owner: str, sample: str, before: Counter[str], links: tuple[str, ...] = (),
) -> None:
    p.check_detail(sample, owner)
    # Finish and account for this article's own suggestions before measuring
    # the picker. No further detail request is allowed while the picker is open.
    if links:
        # Hash navigation does not start a new document load. Networkidle may
        # still describe the previous article, so require these links to return.
        p.page.wait_for_function(
            """expected => {
                const links = [...document.querySelectorAll(".mod-rules a")];
                return links.length === expected.length && links.every((link, i) => link.hash === expected[i]);
            }""", arg=list(links),
        )
    elif sample.startswith("er:mechanic:") or (owner == BASE and sample.startswith("er:weapon:")):
        p.page.wait_for_load_state("networkidle")
    p.check(source_reads_only(p.requests - before, owner, sample), "unexpected_source_detail")


def read_source(p: smoke.Probe, source: str, sample: str | None) -> tuple[dict, dict, str]:
    page = p.page
    p.step = "registry"
    query = "dataset=" + source
    same_document = urlsplit(page.url).query == query
    with page.expect_response(lambda r: urlsplit(r.url).path == "/v1/datasets") as response:
        p.open("?" + query + ("#/search" if sample is None else "#/home"))
        if same_document:
            page.reload(wait_until="domcontentloaded")
    books = registry(response.value.json())
    require_book(books[source])
    p.step = "source_catalog"
    link = None
    if sample is None:
        link = catalog(p, source)
        href = link.evaluate("a => a.hash")
        sample = unquote(href.removeprefix("#/entry/"))
        p.check(href == smoke.entry(sample) and sample.startswith("er:"), "bad_catalog_link")
    p.step = "source_detail"
    path = f"{prefix(source)}/v1/entries/{sample}/detail"
    before = p.requests.copy()
    with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as detail:
        if link is not None:
            link.click()
        else:
            p.open("?dataset=" + source + smoke.entry(sample))
    current = detail.value.json()
    p.check(current.get("profile") == "local-full" and current.get("status") == "found"
            and current.get("build_id") and current.get("entry", {}).get("entity_id") == sample, "invalid_source")
    check_source(p, source, sample, before)
    return books, current, sample


def activate(p: smoke.Probe, button: Locator) -> None:
    # Locator.click can scroll a sticky header to the document top before the app records the reading position.
    box = button.bounding_box()
    if not box:
        raise smoke.CheckFailed("missing_action")
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    p.check(button.evaluate("(b, [x, y]) => b.contains(document.elementFromPoint(x, y))", [x, y]), "covered_action")
    if p.width < 960:
        p.page.touchscreen.tap(x, y)
    else:
        p.page.mouse.click(x, y)


def switch(p: smoke.Probe, books: dict, detail: dict, source: str, target: str, case: str) -> str:
    from playwright.sync_api import expect

    p.step = "evidence"
    match = destination(books, source, target, detail)
    cited = citation(source, target, detail)
    if case != "pair":
        p.check(match == next(row[-1] for row in CONTROLS if row[0] == case), "control_mismatch")
    page = p.page
    sample = detail["entry"]["entity_id"]
    p.step = "switch"
    origin = page.url
    links = tuple(page.locator(".mod-rules a").evaluate_all("links => links.map(link => link.hash)"))
    y = page.evaluate("""() => {
      window.scrollTo({top: 110, behavior:'instant'});
      return scrollY;
    }""")
    before = sum(n for path, n in p.requests.items() if path.endswith("/detail"))
    page.locator(".dataset-picker__trigger").click()
    picker = page.locator(".dataset-picker__single select")
    picker.select_option(target)
    expect(picker).to_have_value(target)
    page.locator(".dataset-picker__apply").click()
    browse = page.locator(".entry-switch__actions .button--secondary")
    browse.wait_for()
    # A lazily mounted reading button moves the browse action after the panel first appears.
    page.locator(".entry-switch__reading .same-name-trigger").wait_for()
    p.step = "preserve"
    p.check(page.url == origin and abs(page.evaluate("scrollY") - y) <= 3, "origin_moved")
    p.check_detail(sample, source)
    p.check(sum(n for path, n in p.requests.items() if path.endswith("/detail")) == before, "premature_detail")
    candidate = page.locator(".entry-switch__candidate")
    status = page.locator(".entry-switch__status")
    requested = match or (cited[0] if cited else None)
    if requested:
        p.step = "explicit_replacement" if match else "explicit_citation"
        expect(candidate).to_have_count(1)
        if match:
            expect(status).to_have_text("两版存在替换关系。")
            replacement = next(row for row in detail["replacements"] if row["dataset"] == target)
            direction = "替换为" if source == BASE else "原版物品"
            expect(candidate).to_have_text(f"{direction} · {replacement['name']}")
            expect(page.locator(".entry-switch__reading button")).to_have_text(f"并读「{replacement['name']}」")
        else:
            expect(status).to_have_text("本篇引用了以下原版词条，尚未确认同物。")
            expect(candidate).to_have_text(f"查看原版引用 · {cited[1]}")
            expect(page.locator(".entry-switch__reading button")).to_have_text("留在原文并排查阅")
        path = f"{prefix(target)}/v1/entries/{requested}/detail"
        reads = p.requests[path]
        activate(p, candidate)
        p.check_detail(requested, target)
        p.check(p.requests[path] == reads + 1, "replacement_detail_count")
    else:
        expect(page.locator(".entry-switch__reading button")).to_have_text("留在原文并排查阅")
        expect(status).to_have_text(no_match_message(books[target]))
        expect(candidate).to_have_count(0)
        p.step = "browse_target"
        activate(p, browse)
        catalog(p, target)
    p.step = "return_source"
    previous = p.requests.copy()
    page.go_back()
    check_source(p, source, sample, previous, links)
    p.check(page.url == origin, "wrong_return_route")
    p.step = "return_position"
    page.wait_for_function("y => Math.abs(scrollY - y) <= 3", arg=y)
    if cited:
        return "explicit_citation"
    return "explicit_replacement" if match else "retained_no_verified_match"


def run_source(browser: Browser, port: int, timeout: int, width: int, source: str, targets: list[str],
               case: str = "pair", sample: str | None = None) -> list[dict]:
    from playwright.sync_api import Error, expect

    mobile = width < 960
    context = browser.new_context(
        viewport={"width": width, "height": 844 if mobile else 960}, locale="zh-CN",
        is_mobile=mobile, has_touch=mobile, service_workers="block",
    )
    context.set_default_timeout(timeout)
    p = smoke.Probe(context.new_page(), port, width, network_error=Error)
    context.route("**/*", p.intercept)
    context.route_web_socket("**/*", lambda _: None)
    p.page.on("pageerror", lambda _: p.errors.update(["page_error"]))
    outcomes = []
    checks = [(case, target) for target in targets]
    if case == "pair":
        checks.append(("catalog_return", source))
    detail = None
    previous = Counter()
    try:
        for name, target in checks:
            row = {"source": source, "target": target, "case": name, "width": width}
            try:
                if detail is None:
                    books, detail, article = read_source(p, source, sample)
                if name == "catalog_return":
                    p.step = "catalog_return"
                    p.page.locator(".entry-back").click()
                    link = catalog(p, source)
                    expect(link).to_have_attribute("href", smoke.entry(article))
                    expect(link).to_be_focused()
                    result = "catalog_focus_restored"
                else:
                    result = switch(p, books, detail, source, target, name)
                row.update(status="pass", result=result)
            except Unverified as exc:
                row.update(status="unverified", result=str(exc), step=p.step)
            except (AssertionError, Error, ValueError, TypeError, KeyError) as exc:
                row.update(status="fail", result=type(exc).__name__, step=p.step)
                detail = None
            errors = p.errors - previous
            if errors:
                row.update(status="fail", errors=dict(errors))
            previous = p.errors.copy()
            outcomes.append(row)
            if row.get("step") in {"registry", "source_catalog", "source_detail"}:
                for pending, owner in checks[len(outcomes):]:
                    outcomes.append(dict(row, case=pending, target=owner, status="unverified", result="source_blocked"))
                break
    finally:
        context.unroute_all(behavior="wait")
        context.close()
    if errors := p.errors - previous:
        errors.update(outcomes[-1].get("errors", {}))
        outcomes[-1].update(status="fail", errors=dict(errors))
    return outcomes


def jobs(sources: list[str], targets: list[str]):
    for source in sources:
        others = [target for target in targets if source != target]
        if others:
            yield source, others, "pair", None
    for case, source, target, sample, _ in CONTROLS:
        if source in sources and target in targets:
            yield source, [target], case, sample


def summary(rows: list[dict], widths: list[int], port: int) -> dict:
    pairs = [row for row in rows if row["case"] == "pair" and row["status"] == "pass"]
    counts = {}
    for width in widths:
        here = [row for row in pairs if row["width"] == width]
        counts[str(width)] = {
            "distinct_passed_pairs": len({(row["source"], row["target"]) for row in here}),
            "paths": dict(Counter(row["result"] for row in here)),
            "controls": dict(Counter(row["case"] for row in rows if row["width"] == width
                                     and row["case"] != "pair" and row["status"] == "pass")),
        }
    return {
        "scope": "local-full", "port": port, "scenario": "wiki_switches_v1", "widths": counts,
        "checks": dict(Counter(row["status"] for row in rows)),
        "full_pair_count_per_width": len(LIBRARIES) * (len(LIBRARIES) - 1),
        "not_exercised": ["automatic_comparison", "revoked_access", "concurrent_switches", "physical_devices"],
        "criteria": {
            "sample": "First catalog article per source. Pair counts do not measure all articles.",
            "retained_no_verified_match": "No verified match for this sample. Original stays open, browse target, back.",
            "explicit_replacement": "Direction and edition checked. Open only after click, then back.",
            "explicit_citation": "Check base-game reference and names. Open only after click, then back.",
            "return": "URL, active library, article and scroll restored. Source catalog focus checked separately.",
            "unverified": "No verdict. Disabled capabilities, partial editions and ambiguous evidence are not matches.",
        },
    }


def report_directory(path: Path | None = None) -> Path:
    root = smoke.ROOT / "artifacts/rag"
    output = (root / "wiki-dev-8288" / datetime.now(timezone.utc).strftime("switches-%Y%m%dT%H%M%S%fZ")
              if path is None else smoke.ROOT / path)
    if (not output.is_relative_to(root) or output == root or ".." in output.parts
            or output.resolve() != output or output.exists()):
        raise ValueError("report path must stay in the local artifact directory")
    output.mkdir(parents=True, exist_ok=False)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chromium", type=Path)
    parser.add_argument("--port", type=int, choices=(5198, 8937, 8941, 8971, 8972, 8973), default=5198)
    parser.add_argument("--report-directory", type=Path, help="New directory under artifacts/rag")
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--width", action="append", type=int, choices=(320, 390, 959, 960, 1440))
    parser.add_argument("--source", action="append", choices=LIBRARIES)
    parser.add_argument("--target", action="append", choices=LIBRARIES)
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 120 or (args.chromium and not args.chromium.is_file()):
        parser.error("expected a 1..120 second timeout and a local browser executable")
    planned = list(jobs(list(dict.fromkeys(args.source or LIBRARIES)), list(dict.fromkeys(args.target or LIBRARIES))))
    if not planned:
        parser.error("select at least one distinct source and target")
    widths = list(dict.fromkeys(args.width or [1440, 390]))
    from playwright.sync_api import Error, expect, sync_playwright

    try:
        output = report_directory(args.report_directory)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(output.relative_to(smoke.ROOT).as_posix(), flush=True)
    rows = []
    timeout = args.timeout * 1000
    expect.set_options(timeout=timeout)
    try:
        with sync_playwright() as engine, (output / "cases.jsonl").open("x", encoding="utf-8") as stream:
            browser = engine.chromium.launch(headless=True, executable_path=args.chromium, args=["--no-proxy-server"])
            try:
                for width in widths:
                    for source, targets, case, sample in planned:
                        batch = run_source(browser, args.port, timeout, width, source, targets, case, sample)
                        for row in batch:
                            print(json.dumps(row), file=stream, flush=True)
                            if row["status"] != "pass":
                                print(json.dumps(row), flush=True)
                        rows.extend(batch)
                        print(width, source, case, dict(Counter(row["status"] for row in batch)), flush=True)
            finally:
                browser.close()
    except Error:
        print("Browser interrupted. Partial results remain in cases.jsonl.")
        return 2
    result = summary(rows, widths, args.port)
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["widths"]))
    return int(any(row["status"] != "pass" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
