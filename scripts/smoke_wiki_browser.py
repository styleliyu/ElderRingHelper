"""Run the Wiki reading paths against the local, fully mounted ten-library preview.

    uv run --offline --no-project --with playwright python -B scripts/smoke_wiki_browser.py --port 5198

Pass --chromium PATH for a preinstalled headless shell. No install, service startup,
profile reuse, feedback submission or external browser navigation is performed.
Use --case places --case acquisition to run only the location and acquisition paths.
Repeat --width to override the mobile, breakpoint and desktop widths.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import TYPE_CHECKING, Callable
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page, Route


GUIDE = "onimusha-guide"
STAFF = "er:weapon:33280000"
MOON = "er:weapon:9060000"
REPLACEMENT = "er:weapon:onimusha-guide-buraitou"
SKILL = "er:skill:100"
SWORD = "er:weapon:3000000"
RANNI = "er:npc:110600"
MILLICENT = "er:npc:134800"
ALEXANDER = "er:npc:122000"
MALENIA = "er:npc:902120000"
SMITHING_STONE = "er:goods:10100"
HEAVY_SWORD = "er:weapon:3000100"
PROVIDER = "er:npc:904660310"
ALEXANDER_REWARD = "er:accessory:1231"
ALEXANDER_STAGE = "quest-stage-er:quest:alexander:stage:s8"
BLACK_KNIFE = "er:weapon:1010000"
BELL_BEARING = "er:goods:8947"
ROUNDTABLE = "er:place:11100"
MILLICENT_CHOICE = "quest-stage-er:quest:millicent:stage:s6"
LATENNA = "er:npc:122800"
LATENNA_PLACE = "er:place:65002"
LATENNA_STAGE = "er:quest:latenna:stage:s99"
DLC_MENTION = "er:place:430101"
FIRE_GREASE = "er:goods:1400"
ROOT = Path(__file__).resolve().parents[1]
QUERY_POST = re.compile(r"(?:/datasets/[a-z][a-z0-9-]*)?/v1/(?:catalog|search|entries/summary|entry-suggestions)")


def allowed(url: str, method: str, port: int) -> bool:
    try:
        address = urlsplit(url)
    except ValueError:
        return False
    if address.scheme != "http" or address.netloc != f"127.0.0.1:{port}":
        return False
    if unquote(address.path).rstrip("/").endswith(("/entry-feedback", "/site-feedback")):
        return False
    return method == "GET" or (method == "POST" and QUERY_POST.fullmatch(address.path) is not None)


def report_path(path: Path) -> Path:
    target = ROOT / path
    if (not target.is_relative_to(ROOT / "artifacts" / "rag") or target.suffix != ".json"
            or ".." in target.parts or target.resolve() != target or target.exists()):
        raise ValueError("report needs a new .json path under artifacts/rag")
    return target


def entry(entity_id: str) -> str:
    return "#/entry/" + quote(entity_id, safe="")


class CheckFailed(AssertionError):
    """Only receives a fixed failure code, never the contents of the page."""


@dataclass
class Probe:
    page: Page
    port: int
    width: int
    requests: Counter[str] = field(default_factory=Counter)
    errors: Counter[str] = field(default_factory=Counter)
    step: str = "start"
    network_error: type[Exception] = OSError
    language_switches: int = 0
    provided_counts: tuple[int, int] | None = None
    topic_counts: tuple[int, int, int] | None = None
    topic_build: str = ""

    def intercept(self, route: Route) -> None:
        request = route.request
        if not allowed(request.url, request.method, self.port):
            self.errors["blocked"] += 1
            route.abort()
            return
        path = unquote(urlsplit(request.url).path)
        if "/v1/" in path:
            self.requests[path] += 1
        # continue_() would let the browser follow a redirect outside the approved origin.
        try:
            response = route.fetch(max_redirects=0)
        except self.network_error:
            self.errors["connection_failed"] += 1
            route.abort()
            return
        try:
            if 300 <= response.status < 400:
                self.errors["redirect"] += 1
                route.abort()
                return
            if response.status >= 400:
                self.errors[f"http_{response.status}"] += 1
            route.fulfill(response=response)
        finally:
            response.dispose()

    def check(self, ok: bool, reason: str) -> None:
        if not ok:
            raise CheckFailed(reason)

    def viewport(self) -> None:
        self.check(self.page.evaluate("document.documentElement.scrollWidth") <= self.width, "horizontal_overflow")

    def open(self, fragment: str = "") -> None:
        self.page.goto(f"http://127.0.0.1:{self.port}/ui/{fragment}", wait_until="domcontentloaded")

    def language(self, language: str) -> None:
        self.page.locator(".lang-toggle").click()
        self.page.locator(f'html[lang="{language}"]').wait_for()
        self.language_switches += 1

    def expand(self, selector: str) -> None:
        section = self.page.locator(selector)
        section.wait_for(state="attached")
        if section.evaluate("el => !el.open"):
            section.locator(":scope > summary").click()

    def choose_guide(self) -> None:
        self.page.locator(".dataset-picker__trigger").click()
        self.page.locator(".dataset-picker__single select").select_option(GUIDE)
        self.page.locator(".dataset-picker__apply").click()
        self.page.locator(".entry-switch__actions .button--secondary").wait_for()
        self.viewport()

    def check_detail(self, entity_id: str, owner: str = "eldenring", *, requested: str | None = None) -> None:
        self.page.wait_for_function(
            """([owner, id]) => {
              const first = JSON.parse(localStorage.getItem('atlas.recent') || '[]')[0];
              return first?.owner === owner && first?.id === id;
            }""", arg=[owner, entity_id],
        )
        self.page.locator(f'.app-shell[data-dataset="{owner}"] .entry-heading h1').wait_for()
        url = urlsplit(self.page.url)
        self.check(parse_qs(url.query).get("dataset", ["eldenring"]) == [owner], "wrong_library")
        self.check(unquote(url.fragment.split("?")[0]) == "/entry/" + entity_id, "wrong_article")
        path = ("" if owner == "eldenring" else "/datasets/" + owner) + f"/v1/entries/{requested or entity_id}/detail"
        self.check(self.requests[path] > 0, "detail_not_loaded")
        self.viewport()


def home_and_switch(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "home.categories"
    p.open()
    page.locator(".wiki-home__directory").wait_for()
    p.viewport()
    page.locator('.wiki-home__directory a[href*="category=weapons"]').click()
    page.locator(f'a.result-link[href="{entry(STAFF)}"]').click()
    p.check_detail(STAFF)
    p.step = "switch.no_match"
    section = page.locator('[data-section-kind="acquisition"]').first
    page.locator(".weapon-effects[data-enchant=blocked]").wait_for(state="attached")
    section.evaluate('s => s.scrollIntoView({block:"start", behavior:"instant"})')
    previous = page.url
    scroll = page.evaluate("window.scrollY")
    p.choose_guide()
    p.check(page.locator(".entry-switch__candidate").count() == 0, "unexpected_match")
    inspect = page.locator(".entry-switch__reading button.same-name-trigger")
    expect(inspect).to_be_visible()
    expect(page.locator(".entry-switch__actions button")).to_have_count(2)
    p.step = "switch.scoped_lookup"
    inspect.click()
    dialog = page.locator(".entry-switch dialog[open]")
    targets = dialog.locator(".world-reading__search select option")
    expect(targets).to_have_count(1)
    expect(targets).to_have_attribute("value", GUIDE)
    expect(dialog.locator(".world-reading__suggestion")).to_have_count(0)
    p.viewport()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(inspect).to_be_focused()
    p.check(page.url == previous and abs(page.evaluate("window.scrollY") - scroll) <= 2, "position_moved")
    p.check_detail(STAFF)
    p.step = "switch.browse_then_back"
    page.locator(".entry-switch__actions .button--secondary").click()
    page.locator(f'.app-shell[data-dataset="{GUIDE}"] .catalog-results li').first.wait_for()
    page.go_back()
    p.check_detail(STAFF)
    page.wait_for_function("y => Math.abs(window.scrollY - y) <= 3", arg=scroll)
    p.check(page.url == previous, "url_changed")
    p.step = "switch.explicit_replacement"
    p.open(entry(MOON))
    p.check_detail(MOON)
    p.choose_guide()
    choice = page.locator(".entry-switch__candidate")
    choice.wait_for()
    page.locator(".entry-switch__reading .same-name-trigger").click()
    expect(dialog.locator(".world-reading__suggestion")).to_contain_text("舞雷刀")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    p.check_detail(MOON)
    p.check(not any(path.startswith("/datasets/") and path.endswith("/detail") for path in p.requests),
            "foreign_detail_before_choice")
    choice.click()
    p.check_detail(REPLACEMENT, GUIDE)
    p.check(p.requests[f"/datasets/{GUIDE}/v1/entries/{REPLACEMENT}/detail"] == 1, "duplicate_destination_read")
    page.go_back()
    p.check_detail(MOON)


def reader(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "reader.reverse_links"
    p.open(entry(SKILL))
    p.check_detail(SKILL)
    group = page.locator('.skill-links__group[data-kind="ash_compatible"]')
    positive = re.compile(r"^[1-9]\d*$")
    expect(page.locator('[data-kind="built_in"] .skill-links__count')).to_have_text(positive)
    count = group.locator(".skill-links__count")
    expect(count).to_have_text(positive)
    total = int(count.inner_text())
    links = group.locator("a.skill-links__entry")
    preview_size = links.count()
    p.viewport()
    p.step = "reader.page_two"
    pages = group.locator(".skill-links__pages")
    pages.locator("button").first.click()
    status = pages.locator("[role=status]")
    expect(status).to_have_text(re.compile(r"^1 / \d+$"))
    list_hashes = "nodes => nodes.map(n => n.hash)"
    first_page = links.evaluate_all(list_hashes)
    page_size = len(first_page)
    p.check(0 < preview_size < page_size < total, "missing_pagination")
    second_page = f"2 / {(total + page_size - 1) // page_size}"
    pages.get_by_role("button", name="下一页").click()
    expect(status).to_have_text(second_page)
    hashes = links.evaluate_all(list_hashes)
    p.check(len(hashes) == min(page_size, total - page_size), "incomplete_page")
    p.check(len(set(first_page + hashes)) == page_size + len(hashes), "duplicate_page_items")
    trigger = group.locator("[data-preview-id]").first
    target = trigger.get_attribute("data-preview-id") or ""
    p.check(entry(target) == hashes[0], "preview_target")
    origin = page.url
    if p.width < 960:
        p.step = "reader.mobile_history"
        trigger.click()
        page.locator(".wiki-reader--sheet .wiki-reader__body").wait_for()
        page.go_back()
        expect(page.locator(".wiki-reader")).to_have_count(0)
        expect(trigger).to_be_focused()
        p.check(page.url == origin, "lost_article")
        page.go_forward()
        page.locator(".wiki-reader--sheet .wiki-reader__body").wait_for()
    else:
        p.step = "reader.pin"
        links.first.hover()
        page.locator(".wiki-reader--floating .wiki-reader__body").wait_for()
        page.locator(".wiki-reader__tools button").first.click()
        page.locator(".wiki-reader--side .wiki-reader__body").wait_for()
    p.viewport()
    p.step = "reader.promote_then_back"
    page.locator(".wiki-reader [data-promote]").click()
    p.check_detail(target)
    page.go_back()
    expect(page.locator(".wiki-reader")).to_have_count(0)
    expect(status).to_have_text(second_page)
    p.check(page.url == origin and hashes == links.evaluate_all(list_hashes), "page_lost")
    p.step = "reader.filter"
    group.locator("select").select_option("14")
    expect(count).not_to_have_text(str(total))
    expect(count).to_have_text(positive)
    filtered = int(count.inner_text())
    p.check(filtered < total, "filter_did_not_narrow")
    expect(links).to_have_count(min(filtered, page_size))
    p.step = "reader.filtered_then_back"
    filtered_target = trigger.get_attribute("data-preview-id") or ""
    p.check(entry(filtered_target) == links.first.evaluate("a => a.hash"), "filtered_target")
    links.first.click()
    p.check_detail(filtered_target)
    page.go_back()
    expect(group.locator("select")).to_have_value("14")
    expect(count).to_have_text(str(filtered))
    expect(links).to_have_count(min(filtered, page_size))
    expect(links.first).to_be_focused()
    p.viewport()


def matrix(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "matrix.search"
    p.open()
    query = page.locator(".wiki-home input[name=query]")
    query.fill("大剑 +12")
    query.press("Enter")
    row = page.locator(f'.catalog-results li[data-article-id="{SWORD}"]').first
    row.locator(".result-matched-configuration summary").click()
    row.locator('.result-configuration-link[href*="affinity=heavy"][href*="upgrade=12"]').first.click()
    p.check_detail(SWORD)
    affinity = page.locator(".weapon-affinity-selector select").first
    upgrade = page.locator(".weapon-upgrade-selector select").first
    expect(affinity).to_have_value("heavy")
    expect(upgrade).to_have_value("12")
    p.step = "matrix.affinities"
    panel = page.locator("details.weapon-matrix")
    route = f"/v1/entries/{SWORD}/matrix"
    panel.locator("summary").wait_for()
    p.check(p.requests[route] == 0, "eager_read")
    panel.locator("summary").click()
    expect(panel.locator("tbody tr")).to_have_count(13)
    panel.locator('.matrix-pin[data-key="heavy"]').click()
    panel.locator("tbody td small").first.wait_for()
    panel.locator('.matrix-select[data-key="keen"]').click()
    expect(panel.locator('.matrix-select[data-key="keen"]')).to_have_attribute("aria-pressed", "true")
    expect(affinity).to_have_value("keen")
    p.viewport()
    p.step = "matrix.levels"
    panel.locator('button[data-axis="level"]').click()
    expect(panel.locator("tbody tr")).to_have_count(26)
    panel.locator('.matrix-select[data-key="15"]').click()
    expect(panel.locator('.matrix-select[data-key="15"]')).to_have_attribute("aria-pressed", "true")
    expect(upgrade).to_have_value("15")
    p.step = "matrix.comparison"
    panel.locator(".matrix-heading .compare-toggle").click()
    compare = page.locator('.site-nav a[href^="#/compare"]').first
    href = compare.get_attribute("href") or ""
    slots = parse_qs(urlsplit(href).fragment.partition("?")[2])
    expected = {"l": SWORD, "l_ds": "eldenring", "l_upgrade": "15", "l_affinity": "keen", "l_context": "shared"}
    p.check(all(slots.get(key) == [value] for key, value in expected.items()), "comparison_mismatch")
    p.step = "matrix.scaling"
    panel.locator('button[data-axis="growth"]').click()
    panel.locator(".matrix-controls select").select_option("dexterity")
    expect(panel.locator(".matrix-chart circle")).to_have_count(26)
    upgrade.select_option("19")
    expect(panel.locator(".matrix-chart figcaption")).to_contain_text("+19")
    expect(compare).to_have_attribute("href", re.compile(r"[?&]l_upgrade=19(?:&|$)"))
    p.check(p.requests[route] == 1, "unexpected_matrix_reads")
    p.viewport()
    p.step = "matrix.language"
    reference = panel.locator('.matrix-pin[data-key="12"]')
    reference.click()
    expect(reference).to_have_attribute("aria-pressed", "true")
    p.language("en")
    expect(panel).to_have_js_property("open", True)
    expect(panel.locator(".matrix-controls select")).to_have_attribute("aria-label", "Scaling attribute")
    expect(panel.locator(".matrix-controls select")).to_have_value("dexterity")
    expect(reference).to_have_attribute("aria-pressed", "true")
    expect(panel.locator(".matrix-chart figcaption")).to_contain_text("+19")
    p.viewport()
    p.step = "matrix.reload"
    page.reload()
    expect(affinity).to_have_value("keen")
    expect(upgrade).to_have_value("19")
    p.check_detail(SWORD)
    p.step = "matrix.continue_reading"
    page.locator(".brand").click()
    page.locator(".wiki-home__recent li a").first.click()
    expect(affinity).to_have_value("keen")
    expect(upgrade).to_have_value("19")
    p.check_detail(SWORD)
    p.step = "matrix.comparison_return"
    p.open(href)
    left = page.locator('.compare-slot-card[data-compare-side="left"]')
    expect(left.locator(".compare-slot-context")).to_contain_text("+15")
    expect(left.locator(".compare-slot-problem")).to_have_count(0)
    p.viewport()
    left.locator("a.compare-slot-card__title").click()
    expect(affinity).to_have_value("keen")
    expect(upgrade).to_have_value("15")
    p.check_detail(SWORD)


def shield_matrix(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    panel = page.locator("details.weapon-matrix")
    selected = panel.locator(".matrix-selected")
    stats = page.locator('[data-section-kind="weapon"] .mechanic-list dd')
    for member, affinity in (("er:weapon:30030000", "standard"), ("er:weapon:32130000", "fire")):
        p.step = "shield_matrix." + affinity
        p.open(entry(member) + "?context=shared&upgrade=25&affinity=" + affinity)
        p.check_detail(member)
        panel.locator("summary").click()
        expect(panel.locator("caption")).to_contain_text("+25")
        expect(selected).to_have_attribute("data-member", member)
        expect(selected.locator(".matrix-select")).to_have_attribute("data-key", affinity)
        if affinity == "standard":
            expect(selected.locator("td").last).to_have_text("60.72 点")
            selected.locator(".matrix-pin").click()
            panel.locator('.matrix-select[data-key="heavy"]').click()
            expect(selected.locator(".matrix-select")).to_have_attribute("data-key", "heavy")
            expect(panel.locator(".matrix-reference .matrix-pin")).to_have_attribute("data-key", "standard")
            expect(panel.locator("td:not(:last-child) small")).to_have_count(0)
            expect(panel).not_to_contain_text("百分点")
            boost = selected.locator("td").last
            expect(boost.locator("span")).to_have_text("50.6 点")
            expect(boost.locator(".matrix-down")).to_have_text("−10.12 点")
            expect(stats.filter(has_text=re.compile(r"^50\.6$"))).to_have_count(1)
        else:
            expect(panel.locator("thead th").nth(3)).to_have_text("火焰")
            expect(selected.locator("td").nth(2)).to_have_text("101.25%")
            expect(stats.filter(has_text="101.25%")).to_have_count(1)
        p.viewport()


def selected_member(detail: dict, article: str, level: int, affinity: str) -> str | None:
    """Check the visible stat and resolve its label to exactly one member of this article."""
    group = detail.get("weapon_affinities") or {}
    if group.get("canonical_entity_id") != article or (detail.get("entry") or {}).get("entity_id") != article:
        return None
    stats = [
        row for section in detail.get("sections", []) if section.get("kind") == "weapon"
        for row in (section.get("data") or {}).get("stats", [])
    ]
    if len(stats) != 1 or stats[0].get("affinity") != affinity or stats[0].get("upgrade_level") != level:
        return None
    members = [item.get("entity_id") for item in group.get("variants", []) if item.get("label") == affinity]
    return members[0] if len(members) == 1 else None


def convergence(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "convergence.search"
    page = p.page
    query = "厚重质变 大剑 +12"
    p.open("?dataset=convergence#/search?" + urlencode({"q": query}))
    row = page.locator(f'.catalog-results li[data-article-id="{SWORD}"]').first
    title = row.locator("a.result-link")
    title.wait_for()
    target, _, params = title.evaluate("a => a.hash").partition("?")
    p.check(target == entry(HEAVY_SWORD), "wrong_result_member")
    selection = parse_qs(params)
    p.check(selection.get("affinity") == ["heavy"] and selection.get("upgrade") == ["12"], "wrong_result_config")
    for action, requested in (("open", HEAVY_SWORD), ("reload", SWORD)):
        p.step = "convergence." + action
        path = f"/datasets/convergence/v1/entries/{requested}/detail"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
            if action == "open":
                title.click()
            else:
                page.reload()
        expect(page.locator(".weapon-affinity-selector select").first).to_have_value("厚重")
        expect(page.locator(".weapon-upgrade-selector select").first).to_have_value("12")
        p.check_detail(SWORD, "convergence", requested=requested)
        p.check(selected_member(response.value.json(), SWORD, 12, "厚重") == HEAVY_SWORD, "wrong_detail_member")
        canonical = parse_qs(urlsplit(page.url).fragment.partition("?")[2])
        p.check(canonical.get("affinity") == ["厚重"] and canonical.get("upgrade") == ["12"], "config_lost")


def limits(p: Probe) -> None:
    from playwright.sync_api import expect

    for code, size in [(MOON, 11), (STAFF, 26), ("er:weapon:33250000", 1)]:
        p.step = f"limits.{size}"
        p.open(entry(code))
        p.check_detail(code)
        panel = p.page.locator("details.weapon-matrix")
        panel.locator("summary").click()
        expect(panel.locator("tbody tr")).to_have_count(size)
        p.check(panel.locator(".matrix-select").evaluate_all("items => items.map(b => Number(b.dataset.key))")
                == list(range(size)), "invented_level")
        p.check(panel.locator('button[data-axis="affinity"]').count() == 0, "unexpected_affinity")
        if size == 1:
            p.check(panel.locator(".matrix-views").count() == 0, "unexpected_curve")
            expect(panel.locator(".matrix-note").last).to_contain_text("仅部分数据")
        p.viewport()


def open_map_filters(page: Page) -> None:
    control = page.locator(".map-filter-more")
    control.wait_for(state="attached")
    if control.is_visible() and control.get_attribute("aria-expanded") != "true":
        control.click()


def places(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "places.region"
    page = p.page
    p.open()
    page.locator('.wiki-home a[href*="#/map"]').first.click()
    methods = page.locator(".map-filter select")
    region, method = methods.first, methods.last
    open_map_filters(page)
    region.select_option("Weeping")
    page.locator('.map-clue a[href*="region=Weeping"]').first.wait_for()
    p.viewport()
    p.step = "places.merchant"
    query = page.locator(".map-filter input")
    query.fill("混种大剑")
    open_map_filters(page)
    method.select_option("merchant")
    group = page.locator(".map-clues > li").filter(has=page.locator(f'[data-route-key="{SWORD}"]'))
    links = group.locator("a[data-acquisition-id]")
    links.first.wait_for()
    expect(region).to_have_value("Weeping")
    expect(method).to_have_value("merchant")
    open_map_filters(page)
    region.select_option("")
    expect(region).to_have_value("")
    expect(page.locator('[data-route-key="by-item"]')).to_have_attribute("aria-current", "page")
    expect(links).to_have_count(1)
    page.locator('[data-route-key="by-clue"]').click()
    expect(page.locator('[data-route-key="by-clue"]')).to_have_attribute("aria-current", "page")
    links.nth(1).wait_for()
    expect(region).to_have_value("")
    clues = links.evaluate_all("items => items.map(a => a.dataset.acquisitionId)")
    p.check(len(set(clues)) == len(clues), "duplicate_clue")
    origin = urlsplit(page.url).fragment
    for index, label in enumerate(("商人购买", "Merchant")):
        p.step = "places.localized_return" if index else "places.acquisition"
        if index:
            p.language("en")
            expect(region).to_have_attribute("aria-label", "Region")
        link = links.nth(index)
        expect(link).to_have_attribute("data-acquisition-id", clues[index])
        member = record_target(link.evaluate("a => a.hash"), clues[index], link.get_attribute("data-build"))
        p.check(member == SWORD, "wrong_map_member")
        expect(group.locator(".map-clue strong").nth(index)).to_have_text(label)
        link.scroll_into_view_if_needed()
        y = page.evaluate("window.scrollY")
        link.click()
        p.check_detail(SWORD)
        card = page.locator(".acquisition-card:focus")
        expect(card.locator("strong").first).to_have_text(label)
        ids = card.evaluate("el => JSON.parse(el.dataset.acquisitionIds)")
        p.check(set(clues[:2]).issubset(ids), "split_merchant_card")
        back = page.locator("a.entry-back")
        expect(back).to_have_attribute("href", "#" + origin)
        if index:
            page.go_back()
        else:
            back.click()
        expect(link).to_be_focused()
        expect(page.locator('[data-route-key="by-clue"]')).to_have_attribute("aria-current", "page")
        expect(method).to_have_value("merchant")
        expect(query).to_have_value("混种大剑")
        page.wait_for_function("y => Math.abs(window.scrollY - y) <= 3", arg=y)
        p.check(urlsplit(page.url).fragment == origin, "map_query_lost")
        p.viewport()


def search_home(p: Probe, query: str, *, english: bool = False) -> None:
    p.open()
    field = p.page.locator(".wiki-home input[name=query]")
    field.wait_for()
    if english:
        p.language("en")
    field.fill(query)
    field.press("Enter")


def grouped_articles(rows: list[dict], size: int, previous: set[str] | None = None) -> set[str]:
    articles = set()
    for row in rows:
        key = row.get("article")
        if not key or key in articles or (previous and key in previous):
            raise CheckFailed("duplicate_or_missing_map_item")
        if row.get("clues") != 1:
            raise CheckFailed("wrong_representative_count")
        articles.add(key)
    if len(articles) != size:
        raise CheckFailed("wrong_grouped_page_size")
    return articles


def grace(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "grace.search"
    search_home(p, "关卡前方附近有什么")
    page = p.page
    shortcut = page.locator('a.search-topic[href^="#/map?"]')
    location = parse_qs(shortcut.evaluate("a => a.hash").partition("?")[2]).get("grace_id")
    p.check(bool(location) and len(location) == 1, "missing_grace")
    shortcut.click()
    head = page.locator(".map-result-head")
    title = head.locator("h2")
    expect(page.locator(".map-scope strong").first).to_contain_text("关卡前方")
    expect(title).to_have_text("25 篇词条 · 61 条获取线索")
    distance = page.locator("select.map-distance")
    expect(distance).to_have_value("")
    items = page.locator(".map-clues > li")

    def articles(size: int, previous: set[str] | None = None) -> set[str]:
        expect(head.locator('[data-route-key="by-item"]')).to_have_attribute("aria-current", "page")
        rows = items.evaluate_all("""items => items.map(item => ({
          article: item.querySelector('.map-clues__item')?.dataset.routeKey,
          clues: item.querySelectorAll('.map-clue').length,
        }))""")
        p.viewport()
        return grouped_articles(rows, size, previous)

    p.step = "grace.pagination"
    first = articles(20)
    pager = head.locator(".map-pages")
    next_page = pager.get_by_role("button", name="下一页")
    next_page.click()
    expect(pager.locator("span")).to_have_text("2 / 2")
    expect(next_page).to_be_disabled()
    all_items = first | articles(5, first)
    p.step = "grace.radius"
    distance.select_option("50")
    expect(title).to_have_text("16 篇词条 · 25 条获取线索")
    nearest = articles(16)
    p.check(nearest <= all_items, "unrelated_nearby_item")
    origin = urlsplit(page.url).fragment
    params = parse_qs(origin.partition("?")[2])
    p.check(params.get("grace_id") == location and params.get("within_m") == ["50"], "wrong_radius")
    more = page.locator("a.map-item-all").first
    key = more.get_attribute("data-route-key") or ""
    article = key.removeprefix("all/")
    p.check(article in nearest, "wrong_nearby_item")
    match = re.search(r"([0-9]+) 条线索", more.inner_text())
    if not match or int(match[1]) < 2:
        raise CheckFailed("missing_nearby_clues")
    count = int(match[1])
    p.step = "grace.all_clues"
    more.click()
    expect(title).to_have_text(f"1 篇词条 · {count} 条获取线索")
    expect(distance).to_have_value("50")
    expect(page.locator(".map-clues__item")).to_have_attribute("data-route-key", article)
    expect(items.locator(".map-clue")).to_have_count(count)
    p.viewport()
    p.step = "grace.return"
    page.go_back()
    expect(page.locator(f'a.map-item-all[data-route-key="{key}"]')).to_be_focused()
    expect(distance).to_have_value("50")
    p.check(urlsplit(page.url).fragment == origin and articles(16) == nearest, "nearby_items_lost")


def visible_shadow_regions(regions: list[dict], bounds: list[float]) -> tuple[str, int]:
    # Use the authored anchor coordinates, before the UI clusters and repositions its labels.
    layout = (ROOT / "web/src/map/world-layout.ts").read_text(encoding="utf-8")
    sheet = re.search(r"realm_of_shadow:\s*\{[^{}]*anchors:\s*\[(.*?)\]", layout, re.S)
    if not sheet:
        raise CheckFailed("missing_shadow_layout")
    anchors = re.findall(r'id:\s*"([^"]+)",\s*x:\s*(\d+),\s*y:\s*(\d+)', sheet[1])
    totals = {row["id"]: row["total"] for row in regions}
    left, top, right, bottom = bounds
    ids = sorted(key for key, x, y in anchors
                 if totals.get(key) and left <= int(x) <= right and top <= int(y) <= bottom)
    if len(ids) < 2:
        raise CheckFailed("missing_visible_regions")
    return "|".join(ids), sum(totals[key] for key in ids)


def visible_regions(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "visible_regions.move"
    page = p.page
    path = "/v1/map/routes"
    with page.expect_response(lambda r: urlsplit(r.url).path == path) as overview:
        p.open("#/map")
    layer = page.locator('.world-layer[data-layer="realm_of_shadow"]')
    viewport = page.locator(".world-viewport")
    search = page.locator(".world-search-visible")
    title = page.locator(".map-result-head h2")
    layer.click()
    page.get_by_role("button", name="放大地图", exact=True).click()
    viewport.press("ArrowRight")
    viewport.press("ArrowDown")
    expect(page.locator(".world-zoom")).to_have_text("2×")
    p.check(urlsplit(page.url).fragment == "/map" and p.requests[path] == 1, "premature_region_search")
    land = viewport.locator('.world-tiles[data-layer="M10"]')
    camera = land.get_attribute("data-center")
    bounds = land.evaluate("""tiles => {
      const [x, y, scale] = tiles.dataset.center.split(",").map(Number);
      const dx = tiles.clientWidth / (2 * scale), dy = tiles.clientHeight / (2 * scale);
      return [x-dx, y-dy, x+dx, y+dy];
    }""")
    ids, total = visible_shadow_regions(overview.value.json()["regions"], bounds)
    expect(search.locator("span")).to_have_text(f"{len(ids.split('|'))} 个地区 · {total} 条线索")
    p.step = "visible_regions.search"
    with page.expect_response(lambda r: urlsplit(r.url).path == path and "regions=" in r.url) as result:
        search.click()
    data = result.value.json()
    p.check(parse_qs(urlsplit(result.value.url).query).get("regions") == [ids]
            and data.get("total") == total and data.get("article_total", 0) > 0, "wrong_visible_regions")
    expect(title).to_have_text(f'{data["article_total"]} 篇词条 · {total} 条获取线索')
    p.viewport()
    p.step = "visible_regions.return"
    page.go_back()
    expect(search).to_be_focused()
    expect(layer).to_have_attribute("aria-pressed", "true")
    expect(land).to_have_attribute("data-center", camera)
    p.viewport()
    p.step = "visible_regions.linked_views"
    group = "Limgrave|Stormhill|Weeping"
    p.open("#/map?" + urlencode({"regions": group}))
    expect(title).to_have_text("241 篇词条 · 513 条获取线索")
    for name, caption in (("按地点浏览", "13 个地点"), ("赐福附近", "35 处赐福参照")):
        page.get_by_role("link", name=name, exact=True).click()
        expect(title).to_have_text(re.compile("^" + caption + " · "))
        p.check(parse_qs(urlsplit(page.url).fragment.partition("?")[2]).get("regions") == [group], "lost_regions")
        p.viewport()


def original_atlas(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "atlas.overview"
    page = p.page
    p.open("#/map")
    land = page.locator(".world-tiles")
    controls = page.locator(".world-tools")
    panel = page.locator(".world-panel")
    field = page.locator(".map-filter input")

    def loaded(layer: str) -> None:
        expect(land).to_have_attribute("data-layer", layer)
        page.wait_for_function("""layer => {
          const images = Array.from(document.querySelectorAll(".world-tiles img"));
          return images.length > 0 && images.every(i => i.complete && i.naturalWidth > 0
            && i.src.includes("/" + layer + "/") && i.style.visibility === "visible");
        }""", arg=layer)
        p.viewport()

    loaded("M00")
    page.locator(".world-label").first.wait_for()
    p.check(page.locator(".world-label").count() > 0 and not page.locator(".world-pin").count(), "missing_overview")
    page.locator(".world-expand").click()
    expect(page.locator(".world-full")).to_be_visible()
    layer = page.locator('.world-layer[data-layer="underground"]')
    layer.click()
    loaded("M01")
    page.locator('.world-layer[data-layer="realm_of_shadow"]').click()
    loaded("M10")
    page.keyboard.press("Escape")
    expect(page.locator(".world-full")).to_have_count(0)
    p.step = "atlas.zoom"
    page.locator('.world-layer[data-layer="lands_between"]').click()
    group = page.locator(".world-cluster").first
    group.click()
    page.get_by_role("button", name="放大地图", exact=True).click()
    page.locator(".world-pin").first.wait_for()
    expect(page.locator(".world-zoom")).to_have_text("4×")
    p.step = "atlas.place"
    field.fill("史东薇尔城")
    field.press("Enter")
    expect(panel.locator(".world-card a").first).to_have_attribute("href", entry("er:place:10000"))
    loaded("M00")
    selected = page.locator('.world-pin[aria-pressed="true"]')
    expect(selected).to_have_attribute("data-kind", "place")
    center = land.get_attribute("data-center")
    p.check(selected.evaluate("""pin => {
      const r = pin.getBoundingClientRect(), v = pin.closest('.world-viewport').getBoundingClientRect();
      return Math.abs(r.left + r.width/2 - v.left - v.width/2) < 2 &&
        Math.abs(r.top + r.height/2 - v.top - v.height/2) < 2;
    }"""), "off_center_pin")
    card_box = panel.bounding_box()
    tools_box = controls.bounding_box()
    p.check(bool(card_box and tools_box and card_box["y"] + card_box["height"] <= tools_box["y"]), "covered_controls")
    panel.locator(".world-card a").first.click()
    p.check_detail("er:place:10000")
    placement = page.get_by_role("link", name="在地图上查看", exact=True)
    expect(placement).to_have_attribute("href", "#/map?place_id=er%3Aplace%3A10000")
    placement.click()
    expect(panel).to_contain_text("史东薇尔城")
    expect(page.locator(".map-results")).to_contain_text("暂无关联的获取线索")
    page.go_back()
    p.check_detail("er:place:10000")
    page.go_back()
    expect(land).to_have_attribute("data-center", center)
    expect(field).to_have_value("史东薇尔城")
    p.step = "atlas.namesakes"
    field.fill("画家的破屋")
    field.press("Enter")
    huts = page.locator('.map-matches button[data-kind="place"]').filter(has_text="画家的破屋")
    expect(huts).to_have_count(3)
    expect(huts.locator("..").filter(has_text="地表 · 偏北")).to_have_count(1)
    expect(huts.locator("..").filter(has_text="地表 · 偏南")).to_have_count(1)
    huts.locator("..").filter(has_text="幽影之地").locator("button").click()
    loaded("M10")
    expect(panel.locator(".world-card a").first).to_have_attribute("href", entry("er:place:6805901"))
    p.step = "atlas.suggest"
    field.fill("夜与火")
    page.locator(".map-search .suggestions__option").filter(has_text="夜与火之剑").first.wait_for()
    field.press("ArrowDown")
    field.press("Enter")
    expect(panel).to_contain_text("卡利亚城寨（正门）")
    expect(panel).to_contain_text("附近赐福")
    expect(selected).to_have_attribute("data-kind", "grace")
    loaded("M00")
    p.step = "atlas.pins"
    p.open("#/map?region=Caelid")
    page.locator(".world-kind").select_option("item_reference")
    expect(page.locator('.world-pin[data-kind="grace"], .world-pin[data-kind="place"]')).to_have_count(0)
    page.locator('.world-pin[data-kind="item_reference"]').first.click()
    expect(panel).to_contain_text("物品参照")
    page.locator(".world-kind").select_option("off")
    expect(page.locator(".world-pin")).to_have_count(0)
    expect(panel).to_be_hidden()
    expect(page.locator(".world-total")).to_have_text("已隐藏标记")
    expect(page.locator(".world-layer span:visible")).to_have_count(0)
    p.viewport()


def map_sources(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    panel = page.locator(".world-panel")
    first = panel.locator(".world-card a").first
    field = page.locator(".map-filter input")
    p.step = "map_sources.suggestion"
    p.open("#/map?q=月隐")
    expect(first).to_have_attribute("href", entry("er:place:32070"))
    field.fill("名刀月隐")
    page.locator(".map-search .suggestions__option").filter(has_text="名刀月隐").first.click()
    expect(page.locator(".map-scope")).to_contain_text("名刀月隐")
    expect(first).to_have_attribute("href", entry("er:place:32070"))
    p.viewport()
    p.step = "map_sources.mention"
    field.fill("玛雷家行刑剑")
    field.press("Enter")
    expect(first).to_have_attribute("href", entry("er:place:630051"))
    expect(panel).to_contain_text("未核实距离")
    expect(panel).not_to_contain_text("附近物品")
    origin = page.locator(".world-tiles").get_attribute("data-center")
    source = panel.get_by_role("link", name="查看出处")
    record = "er-ap:7773802:10820:er:weapon:3150000"
    p.check(parse_qs(urlsplit(source.get_attribute("href")).fragment.split("?")[-1]).get("record") == [record],
            "map_mention_wrong_source")
    source.click()
    p.check_detail("er:weapon:3150000")
    page.locator(f'.acquisition-card[data-acquisition-ids*="{record}"]').first.wait_for()
    page.go_back()
    expect(page.locator(".world-tiles")).to_have_attribute("data-center", origin)
    expect(first).to_have_attribute("href", entry("er:place:630051"))
    p.step = "map_sources.place_edge"
    p.open("#/map?route_id=4fd424b4564d67bf6dc456bc8cb1df16584ce2ba504212fa481869d8abb9627e")
    expect(first).to_have_attribute("href", entry("er:place:210201"))
    expect(source).to_have_attribute("href", entry("er:gem:404000"))
    p.viewport()
    p.step = "map_sources.excludes_other_methods"
    p.open("#/map?method=merchant")
    page.locator(".map-result-head").wait_for()
    expect(page.locator('.world-kind option[value="item_reference"]')).to_have_count(0)
    p.viewport()
    p.step = "map_sources.lookups"
    p.open("#/map?q=暗月大剑")
    lookup = page.locator(".map-lookups a").first
    expect(lookup).to_contain_text("玛努斯·瑟利斯大教堂")
    expect(page.locator(".world-pin")).to_have_count(0)
    p.viewport()
    lookup.click()
    expect(first).to_have_attribute("href", entry("er:place:621001"))
    page.go_back()
    expect(lookup).to_be_focused()
    field.fill("猎犬长牙")
    field.press("Enter")
    expect(lookup).to_have_attribute("href", entry("er:npc:904290520"))
    expect(page.locator(".world-pin")).to_have_count(0)
    field.fill("尸山血海")
    field.press("Enter")
    expect(lookup).to_have_attribute("href", entry("er:weapon:9040000"))
    expect(page.locator(".world-pin")).to_have_count(0)
    p.viewport()


def map_filters(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "map_filters.combine"
    page = p.page
    p.open()
    page.locator('.wiki-home a[href*="#/map"]').first.click()
    filters = {"scope": "dlc", "entity_type": "weapon", "method": "pickup"}
    for value in filters.values():
        open_map_filters(page)
        page.locator(f'.map-filter select:has(option[value="{value}"])').select_option(value)
        page.locator(".map-result-head").wait_for()
    results = page.locator(".map-clues__item small")
    methods = page.locator(".map-clue strong")
    keys = page.locator(".map-clue > a[data-route-key][data-build]")
    original = None
    for caption, label in (("武器 · DLC", "拾取"), ("Weapon · DLC", "Pickup")):
        if original is not None:
            p.step = "map_filters.language"
            p.language("en")
        expect(results.first).to_have_text(caption)
        expect(methods.first).to_have_text(label)
        p.check(set(results.all_inner_texts()) == {caption}, "scope_mismatch")
        p.check(set(methods.all_inner_texts()) == {label}, "method_mismatch")
        params = parse_qs(urlsplit(page.url).fragment.partition("?")[2])
        for key, value in filters.items():
            p.check(params.get(key) == [value], "map_filter_lost")
            expect(page.locator(f'.map-filter select:has(option[value="{value}"])')).to_have_value(value)
        found = keys.evaluate_all("links => links.map(a => a.dataset.routeKey)")
        p.check(len(found) == len(set(found)) == methods.count(), "missing_route")
        p.check(original is None or found == original, "localized_routes_changed")
        original = found
        p.viewport()


def provided(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "provided.group"
    page = p.page
    p.open(entry(PROVIDER))
    p.check_detail(PROVIDER)
    area = page.locator(".provided-items")
    links = area.locator(".provided-items__link")
    record = links.nth(12)
    record.wait_for(state="attached")
    counts = [int(n) for n in re.findall(r"\d+", area.locator(".provided-items__head strong").inner_text())]
    ids = links.evaluate_all("items => items.map(a => a.dataset.acquisitionId)")
    p.check(counts == [area.locator(".provided-items__list > li").count(), len(ids)], "record_count_mismatch")
    p.check(len(set(ids)) == len(ids) and all(ids), "duplicate_record")
    p.provided_counts = (counts[0], counts[1])
    sibling = record.evaluate('a => a.closest("details")?.querySelector(".provided-items__link")?.dataset.acquisitionId')
    p.check(bool(sibling) and sibling != ids[12], "not_grouped")
    group = area.locator("details").filter(has=page.locator(f'[data-acquisition-id="{ids[12]}"]'))
    group.locator("summary").click()
    expect(record).to_be_visible()
    item = record_target(record.evaluate("a => a.hash"), ids[12], record.get_attribute("data-build"))
    p.viewport()
    p.step = "provided.acquisition"
    record.click()
    p.check_detail(item)
    card = page.locator(".acquisition-card:focus")
    card.wait_for()
    p.check(ids[12] in card.evaluate("c => JSON.parse(c.dataset.acquisitionIds)"), "wrong_acquisition")
    p.step = "provided.return"
    back = page.locator(".entry-back")
    expect(back).to_have_attribute("href", entry(PROVIDER))
    back.click()
    p.check_detail(PROVIDER)
    expect(record).to_be_focused()
    expect(record).to_have_attribute("data-acquisition-id", ids[12])
    expect(group).to_have_js_property("open", True)
    p.viewport()


def acquisition(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "acquisition.expand"
    page = p.page
    p.open(entry(SMITHING_STONE))
    p.check_detail(SMITHING_STONE)
    method = page.locator(".acquisition-filter select")
    method.select_option("pickup")
    cards = page.locator(".acquisition-card")
    initial = cards.count()
    toggle = page.locator(".acquisition-more-toggle")
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    collect = "items => items.map(c => c.dataset.acquisitionIds).sort()"
    expanded = cards.evaluate_all(collect)
    p.check(len(expanded) > initial > 0 and all(expanded), "missing_acquisitions")
    p.step = "acquisition.language"
    p.language("en")
    expect(method).to_have_value("pickup")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(toggle).to_contain_text("Show fewer")
    p.check(cards.evaluate_all(collect) == expanded, "localized_acquisitions_changed")
    p.viewport()
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(cards).to_have_count(initial)


def star(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "star.one_hop"
    p.open(entry(RANNI))
    p.check_detail(RANNI)
    p.expand("#section-relations")
    modes = page.locator(".explorer-controls button")
    modes.last.click()
    expect(page.locator(".depth-controls button").first).to_have_attribute("aria-pressed", "true")
    modes.first.click()
    edges = page.locator('.relation-graph-keys [data-graph-kind="edge"]')
    relation = page.locator(".relation-type")

    def edge_ids() -> set[str]:
        page.locator(".relation-graph-status.visually-hidden").wait_for(state="attached")
        page.locator(".relation-graph-canvas svg [data-star-node]").first.wait_for()
        page.locator(".relation-graph-canvas svg [data-star-edge]").first.wait_for()
        ids = edges.evaluate_all("items => items.map(b => b.dataset.graphId)")
        p.check(bool(ids) and len(ids) == len(set(ids)), "invalid_edge_keys")
        p.viewport()
        return set(ids)

    original = edge_ids()
    p.step = "star.filter"
    relation.select_option("serves")
    subset = edge_ids()
    p.check(subset < original, "filter_did_not_narrow")
    edge = edges.first
    selected = edge.get_attribute("data-graph-id")
    edge.press("Enter")
    expect(edge).to_have_attribute("aria-pressed", "true")
    inspector = page.locator(".graph-selection")
    expect(inspector).to_be_focused()
    expect(inspector.locator("[data-relation-id]")).to_have_attribute("data-relation-id", selected)
    inspector.locator("[data-evidence-id]").first.wait_for(state="attached")
    p.step = "star.recenter"
    recenter = inspector.locator("[data-recenter]")
    other = recenter.get_attribute("data-recenter")
    recenter.click()
    expect(page.locator(".relation-center a")).to_have_attribute("data-node-id", other)
    page.locator(".relation-back").click()
    expect(page.locator(".relation-back")).to_have_count(0)
    expect(relation).to_have_value("serves")
    p.check(edge_ids() == subset, "previous_center_lost")
    p.step = "star.language"
    p.language("en")
    expect(page.locator("#section-relations")).to_have_js_property("open", True)
    expect(relation).to_have_attribute("aria-label", "Relationship type")
    expect(relation).to_have_value("serves")
    p.check(edge_ids() == subset, "localized_filter_lost")
    p.step = "star.reset"
    relation.select_option("")
    p.check(edge_ids() == original, "edges_not_restored")
    p.check_detail(RANNI)


def quest(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "quest.exclusive"
    page = p.page
    p.open(entry(MILLICENT))
    p.check_detail(MILLICENT)
    p.expand("#section-questline")
    decision = page.locator('.questline-stage:has(.quest-branch[data-kind="exclusive"])').first
    source = decision.get_attribute("id")
    decision.locator(".questline-stage__heading").click()
    decision.locator(".quest-step__risk").wait_for()
    decision.locator(".quest-branches__notice").wait_for()
    branches = decision.locator('.quest-branch[data-kind="exclusive"] a[data-quest-anchor]')
    targets = branches.evaluate_all("links => links.map(a => a.dataset.questAnchor)")
    p.check(len(set(targets)) >= 2, "no_distinct_choices")
    for target in dict.fromkeys(targets):
        p.step = "quest.branch_return"
        decision.locator(f'.quest-branch a[data-quest-anchor="{target}"]').first.click()
        current = page.locator(".questline-stage--current")
        expect(current).to_have_attribute("id", target)
        expect(current).to_be_focused()
        current.locator(".quest-step[open]").wait_for()
        p.viewport()
        current.locator(f'.quest-step__choices a[data-quest-anchor="{source}"]').click()
        expect(current).to_have_attribute("id", source)
        expect(current).to_be_focused()

    p.step = "quest.reward"
    p.open(entry(ALEXANDER))
    p.check_detail(ALEXANDER)
    p.language("en")
    p.expand("#section-questline")
    # Only structured rewards qualify. A linked mention in the walkthrough is not evidence of a reward.
    block = page.locator(".questline-block").filter(
        has=page.get_by_role("heading", name="Rewards", exact=True, include_hidden=True),
    )
    reward = block.locator('a.questline-link[href*="accessory"]').first
    reward.wait_for(state="attached")
    stage = reward.evaluate('a => a.closest(".questline-stage").id')
    p.expand(f'.questline-stage[id="{stage}"] > details')
    item = unquote(reward.evaluate("a => a.hash")).removeprefix("#/entry/")
    reward.click()
    p.check_detail(item)
    p.step = "quest.reward_return"
    reverse = entry(ALEXANDER) + "?anchor=" + quote(stage, safe="")
    page.locator(f'.acquisition-card a[href="{reverse}"]').wait_for()
    page.locator(".quest-return").wait_for()
    page.go_back()
    p.check_detail(ALEXANDER)
    expect(reward).to_be_focused()
    expect(page.locator(".questline-stage--current")).to_have_attribute("id", stage)
    p.viewport()


def quest_reward(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "quest_reward.source"
    page = p.page
    p.open(entry(ALEXANDER_REWARD))
    p.check_detail(ALEXANDER_REWARD)
    expected = entry(ALEXANDER) + "?anchor=" + quote(ALEXANDER_STAGE, safe="")
    source = page.locator(f'a.quest-rewards__step[href="{expected}"]')
    for language, caption in (("zh", "第 8 步"), ("en", "Step 8")):
        p.step = f"quest_reward.{language}.open"
        if language == "en":
            p.language("en")
        expect(source).to_contain_text(caption)
        source.scroll_into_view_if_needed()
        y = page.evaluate("scrollY")
        source.click()
        p.check_detail(ALEXANDER)
        stage = page.locator(".questline-stage--current")
        expect(stage).to_be_focused()
        expect(stage).to_have_attribute("id", ALEXANDER_STAGE)
        expect(stage.locator(".quest-step__index")).to_have_text("8")
        stage.locator(f'.quest-step[open] a[href="{entry(ALEXANDER_REWARD)}"]').first.wait_for()
        p.step = f"quest_reward.{language}.return"
        page.go_back()
        p.check_detail(ALEXANDER_REWARD)
        expect(source).to_be_focused()
        page.wait_for_function("y => Math.abs(window.scrollY - y) <= 3", arg=y)
        p.viewport()


def mention_anchor(data: dict, order: int, languages: list[str]) -> str:
    stage = f"er:quest:millicent:stage:s{order}"
    if any(item.get("stage_id") == stage for item in data.get("items", [])):
        raise CheckFailed("mention_promoted_to_reward")
    for row in data.get("mentions", []):
        if (row.get("stage_id") == stage and row.get("display_order") == order
                and row.get("relation") == "text_mention" and row.get("evidence_level") == "guide"
                and row.get("mention_fields") == ["next"] and row.get("mention_languages") == languages
                and any(actor.get("member_id") == MILLICENT for actor in row.get("characters", []))):
            return "quest-stage-" + stage
    raise CheckFailed("wrong_item_mention")


def quest_mentions(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    mentions = page.locator(".quest-item-mentions")
    rewards = page.locator(".quest-rewards__step")
    for item, order, languages in (("er:accessory:1250", 7, ["zh"]), ("er:goods:10168", 8, ["zh", "en"])):
        p.step = f"quest_mentions.source_{order}"
        path = f"/v1/entries/{item}/quest-rewards"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
            p.open(entry(item))
        p.check_detail(item)
        data = response.value.json()
        anchor = mention_anchor(data, order, languages)
        href = entry(MILLICENT) + "?anchor=" + quote(anchor, safe="")
        link = mentions.locator(f'a.quest-places__step[href="{href}"]')
        link.wait_for()
        label = "中文" if len(languages) == 1 else "中英文"
        expect(mentions.locator(".quest-places__basis")).to_contain_text(f"下一步 · {label} · 攻略提及")
        if order == 7:
            p.check(data.get("total") == 0 and data.get("items") == [], "unexpected_item_reward")
            expect(rewards).to_have_count(0)
        else:
            reward = "quest-stage-er:quest:latenna:stage:s4"
            expect(rewards).to_have_attribute("href", entry(LATENNA) + "?anchor=" + quote(reward, safe=""))
            expect(page.locator(".quest-rewards__basis")).to_contain_text("审核推断")
        p.viewport()
        p.step = f"quest_mentions.step_{order}"
        link.click()
        p.check_detail(MILLICENT)
        stage = page.locator(".questline-stage--current")
        expect(stage).to_have_attribute("id", anchor)
        expect(stage).to_be_focused()
        block = stage.locator(".quest-step[open] .questline-block")
        reverse = f'a[href="{entry(item)}"]'
        block.filter(has=page.get_by_role("heading", name="步骤", exact=True)).locator(reverse).first.wait_for()
        expect(block.filter(has=page.get_by_role("heading", name="奖励", exact=True)).locator(reverse)).to_have_count(0)
        page.go_back()
        p.check_detail(item)
        expect(link).to_be_focused()
        p.viewport()


def enchantment_target(data: dict) -> str:
    items = data.get("items")
    if (data.get("entity_id") != FIRE_GREASE or data.get("dataset_id") != "eldenring"
            or not data.get("build_id") or not data.get("source_revision") or data.get("hand") != "unspecified"
            or data.get("context") != "shared" or data.get("upgrade_level") != 0
            or data.get("availability") != "available" or not items):
        raise CheckFailed("missing_enchantable_weapons")
    members = set()
    for item in items:
        member = item.get("member_id")
        if (not member or member != item.get("entity_id") or member in members
                or item.get("affinities") != ["heavy"] or item.get("weapon_type") != 5):
            raise CheckFailed("wrong_enchantable_selection")
        members.add(member)
    if SWORD not in members:
        raise CheckFailed("missing_enchantable_sword")
    return SWORD


def check_enchantment(data: dict, index: dict, member: str, affinity: str, level: int, enabled: bool) -> None:
    row = data.get("conditions") or {}
    if (data.get("dataset_id") != "eldenring" or data.get("build_id") != index.get("build_id")
            or data.get("context") != "shared" or data.get("availability") != "available"
            or data.get("game_version") != index.get("game_version")
            or row.get("source_revision") != index.get("source_revision")
            or data.get("entity_id") != member or row.get("member_id") != member
            or data.get("affinity") != affinity or data.get("upgrade_level") != level):
        raise CheckFailed("wrong_effect_configuration")
    linked = any(item.get("id") == FIRE_GREASE for item in row.get("links", []))
    if row.get("can_enchant") is not enabled or linked != enabled:
        raise CheckFailed("wrong_enchantment")


def enchantment(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "enchantment.filters"
    page = p.page
    p.open(entry(FIRE_GREASE))
    p.check_detail(FIRE_GREASE)
    section = page.locator(".enchantable-weapons:not([aria-busy])")
    affinity = section.locator('select[aria-label="质变"]')
    category = section.locator('select[aria-label="武器类型"]')
    affinity.select_option("heavy")
    expect(affinity).to_have_value("heavy")
    path = f"/v1/entries/{FIRE_GREASE}/enchantable-weapons"
    with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
        category.select_option("5")
    params = parse_qs(urlsplit(response.value.url).query)
    p.check(params.get("affinity") == ["heavy"] and params.get("weapon_type") == ["5"], "missing_grease_filter")
    index = response.value.json()
    member = enchantment_target(index)
    count = section.locator(".skill-links__head strong")
    expect(count).to_have_text(f'{index["total"]} 把武器')
    expect(section.locator("a.skill-links__entry")).to_have_count(len(index["items"]))
    link = section.locator(f'a[data-affinity="heavy"][href^="{entry(member)}?"]')
    href = link.get_attribute("href") or ""
    config = parse_qs(href.partition("?")[2])
    p.check(reading_target(href, "section-weapon") == member and config.get("upgrade") == ["0"]
            and config.get("context") == ["shared"] and config.get("affinity") == ["heavy"], "wrong_grease_target")
    p.viewport()

    def inspect(key: str, level: int, enabled: bool, action: Callable[[], object]) -> None:
        p.step = f"enchantment.{key}_{level}"
        effects = f"/v1/entries/{member}/weapon-effects"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == effects
                                  and parse_qs(urlsplit(r.url).query).get("affinity") == [key]) as result:
            action()
        check_enchantment(result.value.json(), index, member, key, level, enabled)
        p.check_detail(member)
        expect(page.locator(".weapon-affinity-selector select").first).to_have_value(key)
        expect(page.locator(".weapon-upgrade-selector select").first).to_have_value(str(level))
        panel = page.locator(".weapon-effects")
        expect(panel).to_have_attribute("data-enchant", "allowed" if enabled else "blocked")
        label = "厚重" if key == "heavy" else "火焰"
        expect(panel.locator(".weapon-effects__head span")).to_have_text(f"{label} +{level}")
        expect(panel.locator("dd strong")).to_have_text("可附魔" if enabled else "不可附魔")
        expect(panel.locator(f'a[href="{entry(FIRE_GREASE)}?anchor=section-overview"]')).to_have_count(int(enabled))
        p.viewport()

    inspect("heavy", 0, True, link.click)
    p.step = "enchantment.return"
    page.go_back()
    p.check_detail(FIRE_GREASE)
    expect(link).to_be_focused()
    expect(affinity).to_have_value("heavy")
    expect(category).to_have_value("5")
    expect(count).to_have_text(f'{index["total"]} 把武器')
    p.viewport()
    inspect("fire", 12, False, lambda: p.open(entry(member) + "?context=shared&upgrade=12&affinity=fire"))
    inspect("heavy", 12, True, lambda: page.locator(".weapon-affinity-selector select").first.select_option("heavy"))


def quest_place_target(data: dict, place: str) -> tuple[str, str, int]:
    items = data.get("items")
    if (data.get("entity_id") != place or data.get("dataset_id") != "eldenring" or not data.get("build_id")
            or data.get("availability") != "available" or not items or data.get("total") != len(items)):
        raise CheckFailed("missing_place_steps")
    for row in items:
        if row.get("location_id") != place:
            continue
        members = [actor.get("member_id") for actor in row.get("characters", [])]
        if place == LATENNA_PLACE and row.get("stage_id") == LATENNA_STAGE:
            if (row.get("relation") == "stage_location" and row.get("evidence_level") == "reviewed_derivation"
                    and row.get("mention_languages") == [] and row.get("display_order") == 5 and LATENNA in members):
                return LATENNA, LATENNA_STAGE, 5
        if (place == DLC_MENTION and row.get("scope") == "dlc" and row.get("relation") == "text_mention"
                and row.get("evidence_level") == "guide" and row.get("mention_languages") == ["en"]
                and members and members[0] and row.get("stage_id") and row.get("display_order")):
            if any(other.get("location_id") == place and other.get("stage_id") == row["stage_id"]
                   and other.get("relation") == "stage_location" for other in items):
                raise CheckFailed("mention_promoted_to_location")
            return members[0], row["stage_id"], row["display_order"]
    raise CheckFailed("wrong_place_evidence")


def quest_places(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    for place, relation in ((LATENNA_PLACE, "stage_location"), (DLC_MENTION, "text_mention")):
        p.step = f"quest_places.{relation}"
        path = f"/v1/entries/{place}/quest-places"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
            p.open(entry(place))
        p.check_detail(place)
        member, stage_id, order = quest_place_target(response.value.json(), place)
        mention = relation == "text_mention"
        if mention:
            p.language("en")
        group = page.locator(f'.quest-places__group[data-relation="{relation}"]')
        anchor = "quest-stage-" + stage_id
        href = entry(member) + "?anchor=" + quote(anchor, safe="")
        selector = f'a.quest-places__step[href="{href}"]'
        link = group.locator(selector)
        card = group.locator("article").filter(has=page.locator(selector))
        expect(card.locator("h4")).to_contain_text(f"Step {order} ·" if mention else f"第 {order} 步")
        if mention:
            expect(card.locator(".quest-places__quest")).to_contain_text("DLC")
            expect(card.locator(".quest-places__basis")).to_contain_text("Next step · English · Guide mention")
            expect(group.locator(".quest-places__note")).to_contain_text("cannot locate a character")
            expect(page.locator('[data-relation="stage_location"]').locator(selector)).to_have_count(0)
        else:
            expect(card.locator(".quest-places__basis")).to_contain_text("地点依据")
        p.viewport()
        p.step = f"quest_places.{relation}.open"
        link.click()
        p.check_detail(member)
        stage = page.locator(".questline-stage--current")
        expect(stage).to_have_attribute("id", anchor)
        expect(stage).to_be_focused()
        expect(stage.locator(".quest-step__index")).to_have_text(str(order))
        blocks = stage.locator(".quest-step[open] .questline-block")
        locations = blocks.filter(has=page.get_by_role(
            "heading", name="Locations at this step" if mention else "本步地点", exact=True,
        ))
        reverse = f'a[href="{entry(place)}"]'
        if mention:
            blocks.filter(has=page.get_by_role("heading", name="Step", exact=True)).locator(reverse).first.wait_for()
            expect(locations.locator(reverse)).to_have_count(0)
        else:
            locations.locator(reverse).first.wait_for()
        p.viewport()
        p.step = f"quest_places.{relation}.return"
        page.go_back()
        p.check_detail(place)
        expect(link).to_be_focused()
        p.viewport()


def topic_counts(data: dict, slug: str) -> tuple[int, int, int]:
    if (slug not in {"remembrances", "quest-choices"} or not isinstance(data, dict)
            or data.get("id") != slug or data.get("dataset_id") != "eldenring"
            or not data.get("build_id") or data.get("availability") != "available"):
        raise CheckFailed("topic_unavailable")
    groups = data.get("items")
    if not isinstance(groups, list) or not groups:
        raise CheckFailed("empty_topic")
    try:
        if slug == "remembrances":
            articles = {item["entity_id"] for group in groups for item in group["rewards"]}
            relations = sum(len(group["rewards"]) for group in groups)
        else:
            articles = {item["entity_id"] for group in groups for item in group["characters"]}
            relations = sum(len(group["choices"]) for group in groups)
    except (KeyError, TypeError):
        raise CheckFailed("invalid_topic_group") from None
    counts = (len(groups), len(articles), relations)
    declared = tuple(data.get(key) for key in ("total", "article_total", "relation_total"))
    if not all(counts) or any(type(value) is not int for value in declared) or counts != declared:
        raise CheckFailed("topic_count_mismatch")
    return counts


def collection_index(data: dict) -> dict[str, list[str]]:
    if data.get("dataset_id") != "eldenring" or not data.get("build_id") or not data.get("items"):
        raise CheckFailed("missing_collections")
    groups = {}
    complete = set()
    try:
        for item in data["items"]:
            slug, target = item["slug"], item["target"]
            ids = [key for chapter in item["chapters"] for key in chapter["entries"]]
            if not ids or slug in groups or len(ids) != len(set(ids)):
                raise CheckFailed("invalid_collection_entries")
            if type(target) is not int or target not in (0, len(ids)):
                raise CheckFailed("incomplete_collection")
            if target:
                complete.add(slug)
            groups[slug] = ids
    except (TypeError, KeyError):
        raise CheckFailed("invalid_collection") from None
    if complete != {"legendary-" + category for category in ("armaments", "talismans", "spells", "spirit-ashes")}:
        raise CheckFailed("wrong_legendary_groups")
    if len(groups["legendary-armaments"]) != 9 or "ancient-dragon-lightning" not in groups:
        raise CheckFailed("missing_armament_topics")
    return groups


def collections(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "collections.directory"
    p.open()
    index = page.locator('.wiki-home__topics .wiki-home__line a[href*="#/topic/collections"]')
    with page.expect_response(lambda r: urlsplit(r.url).path == "/v1/topics/collections") as response:
        index.click()
    groups = collection_index(response.value.json())
    ids = [key for group in groups.values() for key in group]
    p.topic_counts = (len(groups), len(set(ids)), len(ids))
    base = "#/topic/collections?set="
    directory = page.locator(".collection-group a.home-topic")
    expected = {base + slug for slug in groups} | {"#/topic/remembrances", "#/topic/quest-choices"}
    expect(directory).to_have_count(len(expected))
    p.check(set(directory.evaluate_all("links => links.map(a => a.hash)")) == expected, "wrong_topic_directory")
    p.viewport()
    p.step = "collections.armaments"
    armaments, lightning = "legendary-armaments", "ancient-dragon-lightning"
    page.locator(f'.collection-group a[href="{base + armaments}"]').click()
    articles = page.locator(".collection-item .topic-article")
    expect(articles).to_have_count(9)
    p.check(articles.evaluate_all("links => links.map(a => a.dataset.topicKey)") == groups[armaments],
            "wrong_armament_members")
    dark_moon = "er:weapon:3090000"
    moon = page.locator(f'.collection-item .topic-article[href="{entry(dark_moon)}"]')
    expect(moon).to_contain_text("暗月大剑")
    moon.click()
    p.check_detail(dark_moon)
    p.step = "collections.return"
    back = page.locator(".entry-back")
    expect(back).to_have_attribute("href", base + armaments)
    back.click()
    expect(moon).to_be_focused()
    p.viewport()
    p.step = "collections.shared"
    bolt = "er:weapon:16090000"
    shared = page.locator(f'.collection-item .topic-article[href="{entry(bolt)}"]')
    expect(shared).to_contain_text("古兰桑克斯的雷电")
    shared.click()
    p.check_detail(bolt)
    links = page.locator('[data-section-kind="overview"] .entry-topic-link')
    expect(links).to_have_count(2)
    pick = "&" + urlencode({"pick": bolt})
    targets = {base + slug + pick for slug in (armaments, lightning)}
    p.check(set(links.evaluate_all("anchors => anchors.map(a => a.hash)")) == targets, "wrong_shared_topics")
    page.locator(f'.entry-topic-link[href="{base + lightning + pick}"]').click()
    expect(articles).to_have_count(len(groups[lightning]))
    expect(shared).to_have_attribute("aria-current", "true")
    expect(page.locator(".collection-item .topic-article[aria-current]")).to_have_count(1)
    p.check("#" + urlsplit(page.url).fragment == base + lightning + pick, "wrong_topic_pick")
    p.viewport()


def open_topic(p: Probe, slug: str) -> list[dict]:
    p.step = slug + ".home"
    page = p.page
    p.open()
    tile = page.locator(f'a.home-topic[href*="topic/{slug}"]')
    tile.wait_for()
    shown = tuple(int(n) for n in re.findall(r"\d+", tile.locator("small").inner_text()))
    p.viewport()
    with page.expect_response(lambda r: urlsplit(r.url).path == f"/v1/topics/{slug}") as response:
        tile.click()
    data = response.value.json()
    p.topic_counts = topic_counts(data, slug)
    p.topic_build = data["build_id"]
    groups, articles, relations = p.topic_counts
    p.check(shown == (groups, articles if slug == "remembrances" else relations), "home_counts_stale")
    p.check(urlsplit(page.url).fragment.split("?")[0] == "/topic/" + slug, "wrong_topic")
    page.locator(".topic-detail").first.wait_for()
    p.check(page.locator(".topic-picker option").count() == page.locator(".topic-list .topic-row").count() == groups,
            "topic_index_incomplete")
    p.viewport()
    return data["items"]


def exchange_target(groups: list[dict]) -> tuple[str, str, str, str]:
    try:
        material = groups[-1]
        reward = material["rewards"][0]
        record = reward["acquisitions"][0]
        fields = (material["name"], reward["entity_id"], record["member_id"], record["acquisition_id"])
    except (KeyError, TypeError, IndexError):
        raise CheckFailed("missing_exchange") from None
    if not all(isinstance(value, str) and value.strip() for value in fields):
        raise CheckFailed("incomplete_exchange")
    return fields


def remembrances(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    groups = open_topic(p, "remembrances")
    p.step = "remembrances.search"
    name, article, member, key = exchange_target(groups)
    search = page.locator("input.topic-search")
    search.fill(name)
    cards = page.locator(".topic-detail .topic-exchanges .topic-option")
    selector = f'[data-acquisition-id="{key}"]'
    source = cards.locator(selector)
    expect(source).to_have_attribute("data-build", p.topic_build)
    p.check(record_target(source.evaluate("a => a.hash"), key, p.topic_build) == member, "wrong_exchange_member")
    expect(page.locator(".topic-picker")).to_have_value(groups[-1]["entity_id"])
    expect(cards).to_have_count(len(groups[-1]["rewards"]))
    exchange = cards.filter(has=page.locator(selector))
    expect(exchange.locator(".topic-reward a")).to_have_attribute("href", entry(article))
    p.viewport()
    p.step = "remembrances.reward"
    source.click()
    p.check_detail(article, requested=member)
    card = page.locator(".acquisition-card:focus")
    card.wait_for()
    p.check(key in card.evaluate("c => JSON.parse(c.dataset.acquisitionIds)"), "wrong_exchange_card")
    p.step = "remembrances.return"
    back = page.locator(".entry-back")
    expect(back).to_have_attribute("href", re.compile(r"^#/topic/remembrances(?:\?|$)"))
    back.click()
    expect(search).to_have_value(name)
    expect(source).to_be_focused()
    p.viewport()


def choice_target(groups: list[dict]) -> tuple[str, dict, dict]:
    try:
        for kind in ("failure", "exclusive"):
            for group in groups:
                for choice in group["choices"]:
                    if choice["kind"] != kind:
                        continue
                    person, stage = group["characters"][0], choice["target"]
                    if (person["member_id"] and person["entity_id"] and stage["stage_id"]
                            and isinstance(stage["display_order"], int)):
                        return kind, group, stage
                    raise CheckFailed("incomplete_choice")
    except (IndexError, KeyError, TypeError):
        raise CheckFailed("invalid_choice") from None
    raise CheckFailed("missing_choice")


def quest_choices(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    groups = open_topic(p, "quest-choices")
    p.step = "quest_choices.filter"
    kind, group, target = choice_target(groups)
    person = group["characters"][0]
    control = page.locator("select.topic-kind")
    control.select_option(kind)
    expect(control).to_have_value(kind)
    expected_groups = sum(any(edge["kind"] == kind for edge in row["choices"]) for row in groups)
    expect(page.locator(".topic-picker option")).to_have_count(expected_groups)
    anchor = "quest-stage-" + target["stage_id"]
    href = entry(person["member_id"]) + "?anchor=" + quote(anchor, safe="")
    branches = page.locator(".topic-detail .topic-branches")
    options = group["choices"]
    matches = sum(option["kind"] == kind for option in options)
    chosen = ".topic-option.is-match" if matches < len(options) else ".topic-option"
    step = branches.locator(f'{chosen} .topic-step-link[href="{href}"]').first
    step.wait_for()
    expect(branches.locator(".topic-option")).to_have_count(len(options))
    expect(branches.locator(chosen)).to_have_count(matches)
    p.viewport()
    p.step = "quest_choices.stage"
    step.click()
    # A character's quest can be attached only to one named member (e.g. Boc).
    p.check_detail(person["member_id"])
    current = page.locator(".questline-stage--current")
    expect(current).to_have_attribute("id", anchor)
    expect(current).to_be_focused()
    expect(current.locator(".quest-step__index")).to_have_text(str(target["display_order"]))
    current.locator(".quest-step[open]").wait_for()
    p.viewport()
    p.step = "quest_choices.return"
    back = page.locator(".entry-back")
    expect(back).to_have_attribute("href", re.compile(r"^#/topic/quest-choices(?:\?|$)"))
    back.click()
    expect(control).to_have_value(kind)
    expect(step).to_be_focused()
    p.viewport()
    p.step = "quest_choices.language"
    p.language("en")
    expect(control).to_have_value(kind)
    expect(control.locator("option:checked")).to_contain_text(
        "Possible lockout" if kind == "failure" else "Exclusive choice",
    )
    expect(page.locator(".topic-picker option")).to_have_count(expected_groups)
    step.wait_for()
    p.viewport()


def reading_target(href: str, anchor: str, *, mention: str | None = None) -> str:
    path, _, query = href.partition("?")
    article = unquote(path.removeprefix("#/entry/"))
    params = parse_qs(query, keep_blank_values=True)
    if not article or path != entry(article) or params.get("anchor") != [anchor]:
        raise CheckFailed("wrong_reading_target")
    if mention is not None and params.get("mention") != [mention]:
        raise CheckFailed("wrong_mention_target")
    return article


def record_target(href: str, key: str, build: str | None) -> str:
    article = reading_target(href, "section-acquisition")
    params = parse_qs(href.partition("?")[2], keep_blank_values=True)
    if not key or params.get("record") != [key]:
        raise CheckFailed("wrong_record_key")
    if not build or not build.strip() or params.get("edition") != [build]:
        raise CheckFailed("wrong_record_edition")
    return article


def search_intents(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    for query, anchor, expected in (
        ("黑刀在哪里", "section-acquisition", BLACK_KNIFE),
        ("菈妮的追随者", "section-relations", None),
        ("菈妮支线", "section-questline", RANNI),
    ):
        p.step = "intent." + anchor
        p.open()
        field = page.locator(".wiki-home input[name=query]")
        field.fill(query)
        field.press("Enter")
        row = page.locator(".catalog-results li[data-article-id]").first
        article = row.get_attribute("data-article-id") or ""
        p.check(article == expected if expected else bool(article) and article != RANNI, "wrong_search_result")
        title = row.locator("a.result-link")
        requested = reading_target(title.get_attribute("href") or "", anchor)
        title.click()
        p.check_detail(article, requested=requested)
        section = page.locator("#" + anchor)
        expect(section).to_be_focused()
        if anchor == "section-acquisition":
            section.locator(".acquisition-card").first.wait_for()
        elif anchor == "section-questline":
            section.locator(".quest-flow__inspector").wait_for()
        else:
            section.locator(".relation-type").select_option("serves")
            person = section.locator(f'[data-graph-kind="node"][data-graph-id="{RANNI}"]')
            person.press("Enter")
            section.locator(f'.graph-selection [data-node-id="{RANNI}"]').wait_for()
            section.locator(".graph-selection [data-relation-id]").first.wait_for()
        p.viewport()


def quest_steps(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "quest_steps.missable"
    search_home(p, "米莉森支线会错过什么")
    shortcut = page.locator('a.search-topic[href^="#/topic/quest-choices?"]')
    shortcut.click()
    expect(page.locator("input.topic-search")).to_have_value("米莉森")
    stage = page.locator('.topic-detail .topic-step-link[href*="anchor=quest-stage-"]').first
    target = unquote(stage.get_attribute("href") or "")
    p.check(target.startswith(f"#/entry/{MILLICENT}?anchor=quest-stage-er:quest:millicent:stage:"),
            "wrong_quest_topic")
    p.viewport()
    # The display order can differ from the stage ID, especially at the end of a branch.
    for query, order, stage_id in (("米莉森支线第6步", 6, "s6"), ("Millicent quest step 9", 9, "s99")):
        p.step = f"quest_steps.search_{order}"
        search_home(p, query, english=order == 9)
        row = page.locator(".catalog-results li[data-article-id]").first
        expect(row).to_have_attribute("data-article-id", MILLICENT)
        link = row.locator('a[href*="anchor=quest-stage-"]').first
        href = link.get_attribute("href") or ""
        anchor = f"quest-stage-er:quest:millicent:stage:{stage_id}"
        p.check(reading_target(href, anchor) == MILLICENT, "wrong_step_character")
        origin = urlsplit(page.url).fragment
        link.click()
        p.step = f"quest_steps.open_{order}"
        p.check_detail(MILLICENT)
        current = page.locator(".questline-stage--current")
        expect(current).to_have_attribute("id", anchor)
        expect(current).to_be_focused()
        expect(current.locator(".quest-step__index")).to_have_text(str(order))
        current.locator(".quest-step[open]").wait_for()
        p.viewport()
        p.step = f"quest_steps.return_{order}"
        page.locator(".entry-back").click()
        expect(link).to_have_attribute("href", href)
        expect(link).to_be_focused()
        p.check(urlsplit(page.url).fragment == origin, "search_query_lost")
        p.viewport()


def mentions(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "mentions.description"
    p.open(entry(BELL_BEARING))
    p.check_detail(BELL_BEARING)
    page.locator(f'.detail-description a.reading-mention[href="{entry(ROUNDTABLE)}"]').first.click()
    p.check_detail(ROUNDTABLE)
    p.step = "mentions.page_two"
    panel = page.locator(".reading-mentions")
    nav = panel.locator(".reading-mentions__nav")
    links = panel.locator('ul a[href*="mention="]')
    toggle = nav.locator('button[aria-expanded]')
    expect(toggle).to_have_attribute("aria-expanded", "false")
    preview = links.count()
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    progress = nav.locator("span")
    expect(progress).to_have_text(re.compile(r"^1 / \d+$"))
    pages = progress.inner_text().split("/")[-1].strip()
    hashes = "items => items.map(a => a.hash)"
    first = links.evaluate_all(hashes)
    p.check(len(first) > preview > 0, "mentions_not_expanded")
    nav.get_by_role("button", name="下一页").click()
    expect(progress).to_have_text("2 / " + pages)
    second = links.evaluate_all(hashes)
    p.check(bool(second) and len(set(first + second)) == len(first + second), "duplicate_mentions")
    p.viewport()
    p.step = "mentions.highlight"
    index = next((i for i, href in enumerate(second) if href.startswith(entry(BELL_BEARING) + "?")), 0)
    target = reading_target(second[index], "section-overview", mention=ROUNDTABLE)
    source = links.nth(index)
    source.click()
    p.check_detail(target)
    highlight = page.locator('.detail-description a.reading-mention[aria-current="location"]')
    expect(highlight.first).to_have_attribute("href", entry(ROUNDTABLE))
    expect(highlight.first).to_be_visible()
    p.step = "mentions.return"
    page.go_back()
    p.check_detail(ROUNDTABLE)
    expect(progress).to_have_text("2 / " + pages)
    expect(source).to_be_focused()
    p.check(links.evaluate_all(hashes) == second, "mentions_page_lost")
    p.viewport()


def quest_flow(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "flow.millicent"
    p.open(entry(MILLICENT))
    p.check_detail(MILLICENT)
    p.expand("#section-questline")
    flow = page.locator(".quest-flow")
    inspector = flow.locator(".quest-flow__inspector")
    decision = flow.locator(f'.quest-flow__route [data-flow-step="{MILLICENT_CHOICE}"]')
    decision.click()
    expect(decision).to_have_attribute("aria-current", "step")
    expect(inspector).to_have_attribute("data-flow-origin", MILLICENT_CHOICE)
    inspector.locator(".quest-flow__outcomes .quest-flow__danger").wait_for()
    routes = inspector.locator('.quest-flow__option[data-flow-kind="exclusive"] [data-flow-target]')
    targets = routes.evaluate_all("items => items.map(b => b.dataset.flowTarget)")
    text_targets = page.locator('.questline-stage--current .quest-branch[data-kind="exclusive"] a[data-quest-anchor]')
    actual = text_targets.evaluate_all("items => items.map(a => a.dataset.questAnchor)")
    p.check(len(set(targets)) >= 2 and sorted(targets) == sorted(actual), "choice_mismatch")
    for target in dict.fromkeys(targets):
        p.step = "flow.follow_choice"
        inspector.locator(f'[data-flow-target="{target}"]').first.click()
        expect(inspector).to_have_attribute("data-flow-origin", target)
        expect(page.locator(".questline-stage--current")).to_have_attribute("id", target)
        expect(inspector.locator(".quest-flow__jump")).to_have_attribute("data-quest-anchor", target)
        decision.click()
        expect(inspector).to_have_attribute("data-flow-origin", MILLICENT_CHOICE)
    p.viewport()

    p.step = "flow.alexander"
    p.open(entry(ALEXANDER))
    p.check_detail(ALEXANDER)
    p.expand("#section-questline")
    itinerary = flow.locator('[data-flow-view="stops"]')
    itinerary.click()
    expect(itinerary).to_have_attribute("aria-pressed", "true")
    stops = flow.locator(".quest-flow__stops [data-flow-step]")
    steps = "nodes => nodes.map(n => n.dataset.flowStep).sort()"
    route = flow.locator(".quest-flow__route [data-flow-step]").evaluate_all(steps)
    p.check(bool(route) and stops.evaluate_all(steps) == route, "missing_stops")
    destination = flow.locator(f'.quest-flow__stops [data-flow-step="{ALEXANDER_STAGE}"]')
    destination.click()
    expect(inspector).to_have_attribute("data-flow-origin", ALEXANDER_STAGE)
    inspector.locator(f'a[data-flow-key^="reward-"][href="{entry(ALEXANDER_REWARD)}"]').wait_for()
    p.step = "flow.place_return"
    place = inspector.locator('a[data-flow-key^="place-"]').first
    location = place.evaluate("a => a.hash")
    location_label = destination.locator(".quest-flow__badge:not([data-flow-kind])")
    expect(location_label).to_contain_text(place.inner_text())
    place.click()
    p.check_detail(unquote(location).removeprefix("#/entry/"))
    page.go_back()
    p.check_detail(ALEXANDER)
    expect(itinerary).to_have_attribute("aria-pressed", "true")
    expect(place).to_be_focused()
    expect(inspector).to_have_attribute("data-flow-origin", ALEXANDER_STAGE)
    inspector.locator(".quest-flow__jump").click()
    expect(page.locator(".questline-stage--current")).to_have_attribute("id", ALEXANDER_STAGE)
    page.locator(".questline-stage--current .quest-flow__return").click()
    expect(flow.locator('[data-flow-view="route"]')).to_have_attribute("aria-pressed", "true")
    expect(flow.locator(f'.quest-flow__route [data-flow-step="{ALEXANDER_STAGE}"]')).to_be_focused()
    p.viewport()
    p.step = "flow.language"
    p.language("en")
    p.expand("#section-questline")
    expect(itinerary).to_have_text("Locations & rewards")
    itinerary.click()
    destination.click()
    expect(place).to_have_attribute("href", location)
    expect(location_label).to_contain_text(place.inner_text())
    p.viewport()


def world_reading(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "world.replacement"
    p.open(entry(MOON))
    p.check_detail(MOON)
    origin = page.url
    trigger = page.locator(".same-name-trigger")
    trigger.click()
    dialog = page.locator("dialog.same-name-lookup")
    target = dialog.locator(".world-reading__suggestion").filter(has_text="舞雷刀")
    target.locator(".world-reading__open").click()
    p.step = "world.side_by_side"
    table = dialog.locator(".world-reading__body table").first
    titles = table.locator("thead a")
    expect(titles).to_have_count(2)
    for index, (owner, entity) in enumerate([("eldenring", MOON), (GUIDE, REPLACEMENT)]):
        link = urlsplit(titles.nth(index).evaluate("a => a.href"))
        p.check(parse_qs(link.query).get("dataset", ["eldenring"]) == [owner], "wrong_reading_library")
        p.check(unquote(link.fragment.partition("?")[0]) == "/entry/" + entity, "wrong_reading_article")
    table.locator("tbody tr").first.wait_for()
    p.check(p.requests[f"/datasets/{GUIDE}/v1/entries/{REPLACEMENT}/detail"] > 0, "replacement_not_loaded")
    p.check(page.url == origin, "reading_replaced_origin")
    p.viewport()
    p.step = "world.return"
    dialog.locator(".same-name-lookup__heading button").click()
    expect(dialog).to_have_count(0)
    expect(trigger).to_be_focused()
    p.check(page.url == origin, "reading_origin_lost")
    p.check_detail(MOON)


def weapon_peers(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "peers.same_limit"
    p.open(entry(MOON))
    p.check_detail(MOON)
    origin = page.url
    p.expand("details.weapon-peers")
    cards = page.locator(".weapon-peers__item")
    for name, aligned in (("尸山血海", True), ("打刀", False)):
        p.step = "peers.same_limit" if aligned else "peers.different_limit"
        title = page.locator(".weapon-peers__read strong").filter(has_text=re.compile("^" + re.escape(name) + "$"))
        row = cards.filter(has=title)
        row.locator("button[aria-expanded]").click()
        card = row.locator(".weapon-peers__selection")
        compare = card.locator(".weapon-peers__compare")
        compare.wait_for()
        expect(page.locator(".weapon-peers__selection")).to_have_count(1)
        candidate = unquote(row.locator(".weapon-peers__read").evaluate("a => a.hash")).removeprefix("#/entry/")
        params = parse_qs(compare.evaluate("a => a.hash").partition("?")[2])
        p.check(params.get("l") == [MOON] and params.get("r") == [candidate], "wrong_peer_comparison")
        if aligned:
            card.locator(".weapon-peers__stats tbody tr").first.wait_for()
            expect(card.locator(".weapon-peers__stats thead th").last).to_have_text(name)
        else:
            expect(card.locator("p.muted")).to_contain_text("强化上限不同")
            expect(card.locator("p.muted")).to_contain_text("+10 / +25")
            expect(card.locator(".weapon-peers__stats")).to_have_count(0)
            p.check("r_upgrade" not in params, "incompatible_level_forced")
        p.check(page.url == origin, "peer_replaced_origin")
        p.viewport()
    p.check_detail(MOON)


def boss(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "boss.phases"
    page = p.page
    p.open(entry(MALENIA))
    p.check_detail(MALENIA)
    control = page.locator(".enemy-control select").first
    current = page.locator(".enemy-current-phase")

    def inspect_phase() -> list[str]:
        title = control.evaluate("s => s.selectedOptions[0].text")
        expect(current).to_have_text(title)
        expect(page.locator(".enemy-scope")).to_contain_text(title)
        values = page.locator(".enemy-resistance dd")
        values.first.wait_for()
        p.check(values.count() == page.locator(".enemy-resistance dt").count(), "missing_threshold")
        page.locator(".enemy-negation dd").first.wait_for()
        p.viewport()
        return values.evaluate_all(r"items => items.map(el => el.textContent.match(/\d+/)?.[0] || '')")

    baseline = inspect_phase()
    first = current.inner_text()
    control.select_option(index=1)
    second = inspect_phase()
    p.check(any(second) and current.inner_text() != first, "phase_unchanged")
    p.step = "boss.language"
    p.language("en")
    expect(page.locator(".enemy-control span").first).to_have_text("Phase / Form")
    expect(control).to_have_value("1")
    p.check(inspect_phase() == second, "localized_thresholds_changed")
    control.select_option(index=0)
    p.check(inspect_phase() == baseline, "first_phase_lost")
    p.check_detail(MALENIA)


def boss_pin(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "boss_pin.baseline"
    page = p.page
    p.open(entry(MALENIA))
    p.check_detail(MALENIA)
    phase = page.locator(".enemy-control select").first
    current = page.locator(".enemy-current-phase")
    stats = page.locator(".enemy-card dd")
    pin = page.locator('[data-enemy-action="pin"]')
    clear = page.locator('[data-enemy-action="clear"]')
    baseline = current.inner_text()
    values = stats.all_inner_texts()
    p.check(bool(values), "missing_boss_stats")
    pin.click()
    expect(pin).to_have_attribute("aria-disabled", "true")
    expect(page.locator(".enemy-pin-state")).to_contain_text(baseline)
    p.step = "boss_pin.compare"
    phase.select_option(index=1)
    other = phase.evaluate("s => s.selectedOptions[0].text")
    p.check(other != baseline, "phase_unchanged")
    expect(page.locator(".enemy-comparison__baseline")).to_contain_text(baseline)
    expect(page.locator(".enemy-comparison__current")).to_contain_text(other)
    expect(page.locator('tr[data-metric] td[data-side="baseline"]')).to_have_text(values)
    compared = page.locator('tr[data-metric] td[data-side="current"]').all_inner_texts()
    p.check(len(compared) == len(values), "incomplete_current_stats")
    p.viewport()
    p.step = "boss_pin.unpin"
    clear.click()
    expect(pin).to_be_focused()
    expect(clear).to_be_hidden()
    expect(current).to_have_text(other)
    expect(stats).to_have_text(compared)
    p.viewport()


SCENARIOS = {
    "switch": home_and_switch, "reader": reader, "matrix": matrix, "limits": limits,
    "places": places, "acquisition": acquisition, "star": star, "quest": quest, "boss": boss,
    "convergence": convergence, "provided": provided, "quest_reward": quest_reward, "map_filters": map_filters,
    "remembrances": remembrances, "quest_choices": quest_choices, "collections": collections,
    "intents": search_intents, "mentions": mentions, "quest_flow": quest_flow,
    "world": world_reading, "peers": weapon_peers, "grace": grace,
    "quest_steps": quest_steps, "boss_pin": boss_pin,
    "quest_places": quest_places, "enchantment": enchantment,
    "shield_matrix": shield_matrix, "visible_regions": visible_regions, "quest_mentions": quest_mentions,
    "original_atlas": original_atlas, "map_sources": map_sources,
}


def run_case(browser: Browser, width: int, port: int, name: str, timeout: int) -> dict:
    from playwright.sync_api import Error

    mobile = width < 960
    context = browser.new_context(
        viewport={"width": width, "height": 844 if mobile else 960}, locale="zh-CN",
        is_mobile=mobile, has_touch=mobile, service_workers="block",
    )
    context.set_default_timeout(timeout)
    p = Probe(context.new_page(), port, width, network_error=Error)
    context.route("**/*", p.intercept)
    context.route_web_socket("**/*", lambda _: None)
    p.page.on("pageerror", lambda _: p.errors.update(["page_error"]))
    result = {"width": width, "case": name}
    try:
        SCENARIOS[name](p)
    except (AssertionError, Error, json.JSONDecodeError) as exc:
        # Never put Playwright call logs, page text, request URLs or system paths in a report.
        result.update(step=p.step, failure=str(exc) if isinstance(exc, CheckFailed) else type(exc).__name__)
    finally:
        context.unroute_all(behavior="wait")
        context.close()
    result.update(ok=not p.errors and "failure" not in result, errors=dict(p.errors),
                  language_switches=p.language_switches,
                  api_requests=sum(p.requests.values()),
                  matrix_requests=sum(count for path, count in p.requests.items() if path.endswith("/matrix")))
    if p.provided_counts is not None:
        result.update(provided_items=p.provided_counts[0], provided_records=p.provided_counts[1])
    if p.topic_counts is not None:
        result.update(topic_groups=p.topic_counts[0], topic_articles=p.topic_counts[1], topic_relations=p.topic_counts[2])
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=5198, help="Local UI port with same-origin API proxy")
    parser.add_argument("--chromium", type=Path, help="Path to a local browser executable")
    parser.add_argument("--width", type=int, action="append", help="Repeatable, defaults to 320, 390, 959, 960 and 1440")
    parser.add_argument("--case", action="append", choices=SCENARIOS, help="Repeatable, defaults to all")
    parser.add_argument("--timeout", type=int, default=10, help="Seconds per UI action")
    parser.add_argument("--report", type=Path, help="Optional new JSON file under artifacts/rag")
    args = parser.parse_args(argv)
    widths = args.width or [320, 390, 959, 960, 1440]
    if not 1 <= args.port <= 65535 or not 1 <= args.timeout <= 120 or not all(320 <= w <= 4096 for w in widths):
        parser.error("expected port 1..65535, timeout 1..120 and widths 320..4096")
    if args.chromium and not args.chromium.is_file():
        parser.error("browser executable not found")
    try:
        report = report_path(args.report) if args.report else None
    except ValueError as exc:
        parser.error(str(exc))
    try:
        from playwright.sync_api import Error, expect, sync_playwright
    except ImportError:
        parser.error("provide Playwright using uv run --offline --no-project --with playwright")
    timeout = args.timeout * 1000
    expect.set_options(timeout=timeout)
    cases = []
    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(
                headless=True, executable_path=args.chromium, args=["--no-proxy-server"],
            )
            chromium_version = browser.version
            try:
                for width in widths:
                    for name in args.case or SCENARIOS:
                        case = run_case(browser, width, args.port, name, timeout)
                        cases.append(case)
                        print(json.dumps(case), flush=True)
            finally:
                browser.close()
    except Error:
        parser.error("browser unavailable; check --chromium, browser version and local preview")
    passed = sum(case["ok"] for case in cases)
    summary = {
        "schema_version": 1, "scope": "local-wiki", "chromium": chromium_version, "locale": "zh-CN",
        "timeout_seconds": args.timeout, "cases": cases, "passed": passed, "total": len(cases),
    }
    print(f"{passed}/{len(cases)} scenarios passed")
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        with report.open("x", encoding="utf-8") as output:
            json.dump(summary, output, indent=2)
            output.write("\n")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
