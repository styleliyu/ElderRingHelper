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
    from playwright.sync_api import Browser, Locator, Page, Route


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
DRAWSTRING_FIRE = "er:goods:1500"
WORKSHOP = "#section-weapon > details.weapon-workshop"
MATRIX = WORKSHOP + " details.weapon-matrix"
EFFECTS = WORKSHOP + " .stat-toolbar .weapon-effects"
UPGRADE = ".weapon-upgrade-selector input"
AFFINITY = ".weapon-affinity-selector input[type=radio]:checked"
MECHANIC_ITEMS = {
    "er:goods:2010000": "er:mechanic:vanilla-scadutree-blessing",
    "er:goods:2010100": "er:mechanic:vanilla-revered-spirit-ash",
    "er:goods:8185": "er:mechanic:vanilla-remembrance-and-reinforcement",
    "er:goods:8500": "er:mechanic:vanilla-crafting-and-containers",
    "er:goods:8158": "er:mechanic:vanilla-spirit-summoning",
    "er:goods:190": "er:mechanic:vanilla-great-runes",
}
CLASS_ITEMS = {
    "er:weapon:7140000": "er:class:3001",
    "er:goods:4000": "er:class:3004",
    "er:weapon:9000000": "er:class:3007",
}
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
    # Following an equipment marker loads a vanilla-only batch of passive effects.
    if method == "POST" and address.path == "/v1/wearable-effects":
        return not address.query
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
        # Reach nested panels through the same disclosure controls as a reader.
        parents = section.locator("xpath=ancestor::details[not(@open)]")
        for _ in range(parents.count()):
            parents.first.locator(":scope > summary").click()
        self.check(not parents.count(), "closed_parent_panel")
        if section.evaluate("el => !el.open"):
            section.locator(":scope > summary").click()

    def workshop(self) -> Locator:
        self.expand(WORKSHOP)
        panel = self.page.locator(WORKSHOP)
        panel.locator(":scope > .stat-toolbar").wait_for()
        self.check(not self.page.locator(".mechanic-links--weapon").count()
                   and not self.page.get_by_text(re.compile(r"^战灰与质变规则")).count(), "obsolete_ash_rules")
        return panel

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


def header_alignment(p: Probe) -> None:
    """A wider workspace or narrower reading column must not move the navigation."""
    page = p.page
    p.step = "header_alignment.search"
    p.open("#/search")
    page.locator(".catalog-results .result-link").first.wait_for()
    page.locator(".site-nav .nav-places").wait_for()
    header = page.locator(".site-header")

    def positions() -> list[list[int]]:
        return header.evaluate("""bar => [bar, ...bar.querySelectorAll(
            '.brand,.nav-link,.dataset-picker__trigger,.lang-toggle,.theme-toggle,.header-menu > summary'
        )].filter(el => el.offsetWidth).map(el => {
            const {left, top, width, height} = el.getBoundingClientRect();
            return [left, top, width, height].map(Math.round);
        })""")

    expected = positions()
    for route, ready in (
        ("map", ".wiki-map"), ("saved", ".saved-empty"), ("integrations", ".chat-local"),
        ("compare", ".compare-workbench"), ("search", ".catalog-results .result-link"),
    ):
        p.step = f"header_alignment.{route}"
        link = page.locator(f'.site-nav a[href^="#/{route}"]')
        if route == "integrations" and not link.count():
            continue
        link.click()
        page.locator(ready).first.wait_for()
        page.locator("html:not(.previous-page)").wait_for()
        p.check(positions() == expected, "header_moved")
        p.viewport()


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
    page.locator(EFFECTS + "[data-enchant=blocked]").wait_for(state="attached")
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
    origin = page.url
    inspect = page.locator(".entry-switch__reading .same-name-trigger")
    expect(inspect).to_contain_text("舞雷刀")
    p.check(not any(path.startswith("/datasets/") and path.endswith("/detail") for path in p.requests),
            "foreign_detail_before_choice")
    route = f"/datasets/{GUIDE}/v1/entries/{REPLACEMENT}/detail"
    inspect.click()
    titles = dialog.locator(".world-reading__body table").first.locator("thead a")
    expect(titles).to_have_text(["名刀月隐", "舞雷刀"])
    expect(dialog).to_contain_text("右侧替换左侧")
    p.check(p.requests[route] == 1, "duplicate_reading_request")
    dialog.get_by_role("button", name="返回候选").click()
    suggestion = dialog.locator(".world-reading__suggestion")
    expect(suggestion).to_contain_text("舞雷刀")
    expect(suggestion.locator(".world-reading__open")).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(inspect).to_be_focused()
    p.check_detail(MOON)
    p.check(page.url == origin and p.requests[route] == 1, "reading_replaced_origin")
    choice.click()
    p.check_detail(REPLACEMENT, GUIDE)
    p.check(p.requests[route] == 2, "duplicate_destination_read")
    page.go_back()
    p.check_detail(MOON)
    expect(page.locator(".dataset-picker__trigger")).to_be_focused()

    p.step = "switch.explicit_comparison"
    before = p.requests[route]
    previous = page.url
    p.choose_guide()
    choice.wait_for()
    read = page.locator(".entry-switch__reading .same-name-trigger")
    expect(read).to_have_text("并读「舞雷刀」")
    p.check(before == 2 and p.requests[route] == before, "foreign_detail_before_comparison")
    read.click()
    expect(dialog.locator(".world-reading__bar [role=status]")).to_have_text("右侧替换左侧")
    expect(dialog.locator(".world-reading__entry").last).to_contain_text("舞雷刀")
    expect(dialog.locator(".world-reading table")).to_be_visible()
    p.check(p.requests[route] == before + 1, "duplicate_comparison_read")
    dialog.get_by_role("button", name="返回候选", exact=True).click()
    expect(dialog.locator(".world-reading__suggestion")).to_contain_text("舞雷刀")
    expect(dialog.locator(".world-reading__suggestion button").first).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(read).to_be_focused()
    p.check(page.url == previous, "comparison_changed_library")
    p.check_detail(MOON)


def reader(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "reader.reverse_links"
    def incoming(kind: str):
        return page.expect_response(lambda r: unquote(urlsplit(r.url).path) == f"/v1/entries/{SKILL}/links"
                                    and parse_qs(urlsplit(r.url).query).get("kind") == [kind])

    with incoming("built_in") as built, incoming("ash_compatible") as compatible:
        p.open(entry(SKILL))
    p.check_detail(SKILL)
    group = page.locator('.skill-links__group[data-kind="ash_compatible"]')
    native = page.locator('.skill-links__group[data-kind="built_in"]')
    expect(native.locator("h3")).to_have_text("自带此战技")
    expect(group.locator("h3")).to_have_text("可安装此战灰")
    expect(page.locator(".skill-links__count")).to_have_count(0)
    list_hashes = "nodes => nodes.map(n => n.hash)"

    def check_links(section: Locator, data: dict) -> None:
        hashes = [entry(item["id"]) for item in data["items"]]
        p.check(0 < len(hashes) <= data["total"], "missing_linked_equipment")
        listed = section.locator("a.skill-links__entry")
        expect(listed).to_have_count(len(hashes))
        p.check(listed.evaluate_all(list_hashes) == hashes, "wrong_equipment_links")

    check_links(native, built.value.json())
    initial = compatible.value.json()
    check_links(group, initial)
    total = initial["total"]
    links = group.locator("a.skill-links__entry")
    preview_size = links.count()
    p.viewport()
    p.step = "reader.page_two"
    pages = group.locator(".skill-links__pages")
    pages.locator("button").first.click()
    status = pages.locator("[role=status]")
    expect(status).to_have_text(re.compile(r"^1 / \d+$"))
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
    restored = trigger if p.width < 960 else links.first
    expect(restored).to_be_focused()
    expect(restored).to_be_in_viewport()
    p.step = "reader.filter"
    with incoming("ash_compatible") as response:
        group.locator("select").select_option("14")
    p.check(parse_qs(urlsplit(response.value.url).query).get("weapon_type") == ["14"], "wrong_equipment_type")
    selection = response.value.json()
    filtered = selection["total"]
    check_links(group, selection)
    p.check(filtered < total, "filter_did_not_narrow")
    expect(links).to_have_count(min(filtered, page_size))
    p.step = "reader.filtered_then_back"
    filtered_target = trigger.get_attribute("data-preview-id") or ""
    p.check(entry(filtered_target) == links.first.evaluate("a => a.hash"), "filtered_target")
    links.first.click()
    p.check_detail(filtered_target)
    page.go_back()
    expect(group.locator("select")).to_have_value("14")
    check_links(group, selection)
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
    expect(page.locator("#section-weapon > .detail-section__header > h2")).to_have_text("武器工坊")
    expect(page.locator(WORKSHOP)).to_have_js_property("open", False)
    workshop = p.workshop()
    affinity = workshop.locator(AFFINITY)
    upgrade = workshop.locator(UPGRADE)
    expect(affinity).to_have_value("heavy")
    expect(upgrade).to_have_value("12")
    expect(workshop.locator(":scope > summary strong")).to_have_text("厚重 +12")
    p.step = "matrix.affinities"
    panel = page.locator(MATRIX)
    route = f"/v1/entries/{SWORD}/matrix"
    panel.locator(":scope > summary").wait_for(state="attached")
    p.check(p.requests[route] == 0, "eager_read")
    p.expand(MATRIX)
    expect(panel.locator("tbody tr")).to_have_count(13)
    panel.locator('.matrix-pin[data-key="heavy"]').click()
    panel.locator("tbody td small").first.wait_for()
    panel.locator('.matrix-select[data-key="keen"]').click()
    expect(panel.locator('.matrix-select[data-key="keen"]')).to_have_attribute("aria-pressed", "true")
    expect(affinity).to_have_value("keen")
    expect(workshop.locator(":scope > summary strong")).to_have_text("锋利 +12")
    p.viewport()
    p.step = "matrix.levels"
    panel.locator('button[data-axis="level"]').click()
    expect(panel.locator("tbody tr")).to_have_count(26)
    p.step = "matrix.last_row"
    pin = panel.locator('.matrix-pin[data-key="25"]')
    left = pin.evaluate("""button => {
        const area = button.closest('.matrix-scroll');
        area.scrollIntoView({block: 'center', behavior: 'instant'});
        area.scrollTop = area.scrollHeight;
        area.scrollLeft = 32;
        return area.scrollLeft;
    }""")
    for pressed in ("true", "false"):
        # Locator.click scrolls a sticky column into view even if it is already visible.
        x, y = pin.evaluate("""button => {
            const box = button.getBoundingClientRect();
            return [box.x + box.width / 2, box.y + box.height / 2];
        }""")
        page.mouse.click(x, y)
        expect(pin).to_have_attribute("aria-pressed", pressed)
        expect(pin).to_be_focused()
        p.check(pin.evaluate("""(button, left) => {
            const area = button.closest('.matrix-scroll'), box = button.getBoundingClientRect();
            return area.scrollLeft === left && box.top >= area.querySelector('thead th').getBoundingClientRect().bottom
                && box.bottom <= area.getBoundingClientRect().bottom
                && document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) === button;
        }""", left), "matrix_pin_out_of_view")
    p.step = "matrix.choose_level"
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
    upgrade.fill("19")
    upgrade.press("Enter")
    expect(panel.locator(".matrix-chart figcaption")).to_contain_text("+19")
    expect(compare).to_have_attribute("href", re.compile(r"[?&]l_upgrade=19(?:&|$)"))
    p.check(p.requests[route] == 1, "unexpected_matrix_reads")
    p.viewport()
    p.step = "matrix.language"
    reference = panel.locator('.matrix-pin[data-key="12"]')
    reference.click()
    expect(reference).to_have_attribute("aria-pressed", "true")
    p.language("en")
    expect(workshop).to_have_js_property("open", True)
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


def matrix_reading(p: Probe) -> None:
    """Delay one real reply while the reader reselects the previously confirmed row."""
    from playwright.sync_api import expect

    page = p.page
    p.step = "matrix_reading.hold"
    page.add_init_script("""const read = window.fetch;
        window.fetch = async (...args) => {
            const reply = await read(...args);
            const params = new URL(args[0]?.url || args[0], location.href).searchParams;
            if (params.get("include") === "weapon" && params.get("upgrade_level") === "1") {
                await new Promise(resolve => window.resumeStats = resolve);
            }
            return reply;
        };
    """)
    p.open(entry(SWORD) + "?upgrade=6&affinity=standard&context=shared")
    p.check_detail(SWORD)
    workshop = p.workshop()
    panel = page.locator(MATRIX)
    p.expand(MATRIX)
    panel.locator('[data-axis="level"]').click()
    confirmed = panel.locator('.matrix-select[data-key="6"]')
    expect(confirmed).to_have_attribute("aria-pressed", "true")
    panel.locator('.matrix-select[data-key="1"]').click()
    page.wait_for_function("!!window.resumeStats")
    p.step = "matrix_reading.reselect"
    confirmed.click()
    page.evaluate("window.resumeStats()")
    upgrade = workshop.locator(UPGRADE)
    expect(upgrade).to_have_value("6")
    expect(confirmed).to_have_attribute("aria-pressed", "true")
    p.step = "matrix_reading.scroll"
    panel.locator(".matrix-heading .compare-toggle").click()
    compare = page.locator('.site-nav a[href^="#/compare"]').first
    expect(compare).to_have_attribute("href", re.compile(r"[?&]l_upgrade=6(?:&|$)"))
    panel.locator('.matrix-pin[data-key="25"]').click()
    area = panel.locator(".matrix-scroll")
    top, left = area.evaluate("""e => {
        e.scrollTop = e.scrollHeight;
        e.scrollLeft = 44;
        return [e.scrollTop, e.scrollLeft];
    }""")
    p.check(top > 0, "matrix_not_scrolled")
    compare.click()
    expect(page.locator('.compare-slot-card[data-compare-side="left"] .compare-slot-context')).to_contain_text("+6")
    p.step = "matrix_reading.return"
    page.go_back()
    p.check_detail(SWORD)
    expect(workshop).to_have_js_property("open", True)
    expect(panel).to_have_js_property("open", True)
    expect(panel.locator('.matrix-pin[data-key="25"]')).to_have_attribute("aria-pressed", "true")
    expect(confirmed).to_have_attribute("aria-pressed", "true")
    page.wait_for_function("""([y,x]) => {
        const area = document.querySelector('.weapon-matrix .matrix-scroll');
        return area && Math.abs(area.scrollTop-y) <= 2 && Math.abs(area.scrollLeft-x) <= 2;
    }""", arg=[top, left])
    p.viewport()


def shield_matrix(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    panel = page.locator(MATRIX)
    selected = panel.locator(".matrix-selected")
    stats = page.locator('[data-section-kind="weapon"] .mechanic-list dd')
    for member, affinity in (("er:weapon:30030000", "standard"), ("er:weapon:32130000", "fire")):
        p.step = "shield_matrix." + affinity
        p.open(entry(member) + "?context=shared&upgrade=25&affinity=" + affinity)
        p.check_detail(member)
        workshop = p.workshop()
        p.expand(MATRIX)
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
            p.step = "shield_matrix.comparison"
            panel.locator(".matrix-heading .compare-toggle").click()
            compare = page.locator('.site-nav a[href^="#/compare"]').first
            expect(compare).to_have_attribute("href", re.compile(r"[?&]l_affinity=heavy(?:&|$)"))
            href = compare.get_attribute("href") or ""
            slots = parse_qs(urlsplit(href).fragment.partition("?")[2])
            expected = {"l": member, "l_ds": "eldenring", "l_upgrade": "25", "l_context": "shared"}
            p.check(all(slots.get(key) == [value] for key, value in expected.items()), "shield_comparison_mismatch")
            p.open(href)
            left = page.locator('.compare-slot-card[data-compare-side="left"]')
            expect(left.locator(".compare-slot-context")).to_contain_text("+25")
            expect(left.locator(".compare-slot-problem")).to_have_count(0)
            left.locator("a.compare-slot-card__title").click()
            p.check_detail(member)
            expect(workshop.locator(UPGRADE)).to_have_value("25")
            expect(workshop.locator(AFFINITY)).to_have_value("heavy")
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


def saved_reading(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "saved_reading.save"
    p.open("?dataset=eldenring" + entry(MOON))
    p.check_detail(MOON)
    save = page.locator('.entry-heading .entry-actions .save-toggle[aria-label*="名刀月隐"]').first
    expect(page.locator(".entry-heading button.entry-more")).to_have_attribute("aria-expanded", "false")
    expect(save).to_be_visible()
    expect(save).to_have_attribute("aria-pressed", "false")
    save.click()
    expect(save).to_have_attribute("aria-pressed", "true")
    page.locator('a[href$="#/saved"]').first.click()
    row = page.locator(".saved-item__link")
    expect(row).to_have_text("名刀月隐")
    expect(row).to_have_attribute("href", entry(MOON))
    expect(page.locator(".crafting-list-host")).to_be_hidden()
    p.viewport()

    p.step = "saved_reading.export"
    p.expand(".saved-backup")
    with page.expect_download() as download:
        page.locator(".saved-routes__export").click()
    route = download.value.path().read_text(encoding="utf-8-sig")
    p.check("名刀月隐" in route and "盖尔坑道" in route, "saved_route_missing_location")
    exported = [line for line in route.splitlines() if line.startswith("- [")]
    p.check(len(exported) == 1 and f"`{MOON}`" in exported[0], "saved_route_wrong_selection")
    p.check("暂未确认获取方式" not in route and "词条暂不可用" not in route, "saved_route_unverified")
    expect(page.locator(".saved-routes__status")).to_have_text("已导出路线 · 有获取说明 1")
    p.viewport()

    p.step = "saved_reading.return"
    row.click()
    p.check_detail(MOON)
    expect(save).to_have_attribute("aria-pressed", "true")
    page.go_back()
    expect(row).to_have_text("名刀月隐")
    page.reload(wait_until="domcontentloaded")
    expect(row).to_have_text("名刀月隐")
    expect(page.locator(".crafting-list-host")).to_be_hidden()
    p.viewport()


def named_variants(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    owner = "the-hollow-throne"
    search = "?dataset=" + owner + "#/search?"
    results = page.locator(".catalog-results a.result-link")
    for mode, query, target, title in (
        ("text", "预言家长袍（轻装）", "er:protector:621100", "预言家长袍（轻装）"),
        ("name", "龙徽盾护符+2", "er:accessory:4002", "龙徽盾护符＋２"),
    ):
        p.step = "named_variants." + mode
        p.open(search + urlencode({"q": query, "mode": mode}))
        expect(results.first).to_have_attribute("href", entry(target))
        results.first.click()
        p.check_detail(target, owner)
        expect(page.locator(".entry-heading h1")).to_have_text(title)
        page.go_back()
        expect(results.first).to_have_attribute("href", entry(target))
        expect(results.first).to_be_focused()
        p.viewport()

    for mode in ("text", "name"):
        p.step = "named_variants.homonyms." + mode
        p.open(search + urlencode({"q": "蓝露滴圣杯瓶+1", "mode": mode}))
        expect(results).to_have_text(["蓝露滴圣杯瓶＋１"] * 2)
        p.check(
            set(results.evaluate_all("links => links.map(link => link.hash)"))
            == {entry("er:goods:1052"), entry("er:goods:1053")},
            "lost_same_name_variant",
        )
    p.step = "named_variants.unknown_number"
    p.open(search + urlencode({"q": "红琥珀链坠＋１２怎么获得"}))
    expect(page.get_by_text("当前库没找到这枚护符的 +12 版本。请核对编号。", exact=True)).to_be_visible()
    expect(results).to_have_count(0)
    p.language("en")
    expect(page.get_by_text("No +12 version of this talisman was found in this library. Check or remove the number.",
                            exact=True)).to_be_visible()
    expect(results).to_have_count(0)
    p.viewport()


def icon_library_selection(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "icon_library_selection.start"
    page = p.page
    p.open("?dataset=eldenring&datasets=eldenring%2Cconvergence#/search?scope=dlc&type=weapon")
    page.locator("#multi-icon-trigger").click()
    dialog = page.locator(".multi-icon-dialog")
    p.expand(".multi-icon-dialog .icon-libraries")
    apply = dialog.locator(".multi-icon-apply input")
    mod = dialog.locator(".multi-icon-choice input[value=convergence]")
    expect(mod).to_be_disabled()
    apply.uncheck()
    mod.uncheck()
    dialog.locator(".icon-lookup__picker summary").click()
    field = dialog.locator(".icon-lookup__line input")
    for step, owners in (
        ("unchecked", ["eldenring"]),
        ("filtered", ["eldenring"]),
        ("reselected", ["eldenring", "convergence"]),
    ):
        p.step = "icon_library_selection." + step
        if step == "filtered":
            apply.check()
            expect(mod).to_be_disabled()
        if step == "reselected":
            apply.uncheck()
            expect(mod).not_to_be_checked()
            mod.check()
        field.fill("狮子斩")
        with page.expect_request(lambda r: urlsplit(r.url).path == "/v1/entry-suggestions") as req:
            field.press("Enter")
        p.check(req.value.post_data_json["datasets"] == owners, "unexpected_lookup_library")
        expect(dialog.locator(".icon-lookup__option")).to_have_count(4 * len(owners))
        p.viewport()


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
        p.check_detail(SWORD, "convergence", requested=requested)
        workshop = p.workshop()
        expect(workshop.locator(AFFINITY)).to_have_value("厚重")
        expect(workshop.locator(UPGRADE)).to_have_value("12")
        p.check(selected_member(response.value.json(), SWORD, 12, "厚重") == HEAVY_SWORD, "wrong_detail_member")
        canonical = parse_qs(urlsplit(page.url).fragment.partition("?")[2])
        p.check(canonical.get("affinity") == ["厚重"] and canonical.get("upgrade") == ["12"], "config_lost")


def limits(p: Probe) -> None:
    from playwright.sync_api import expect

    for code, size in [(MOON, 11), (STAFF, 26), ("er:weapon:33250000", 1)]:
        p.step = f"limits.{size}"
        p.open(entry(code))
        p.check_detail(code)
        workshop = p.workshop()
        panel = p.page.locator(MATRIX)
        p.expand(MATRIX)
        expect(panel.locator("tbody tr")).to_have_count(size)
        p.check(panel.locator(".matrix-select").evaluate_all("items => items.map(b => Number(b.dataset.key))")
                == list(range(size)), "invented_level")
        p.check(panel.locator('button[data-axis="affinity"]').count() == 0, "unexpected_affinity")
        if size == 1:
            expect(p.page.locator("#section-weapon " + UPGRADE)).to_have_count(0)
            p.check(panel.locator(".matrix-views").count() == 0, "unexpected_curve")
            expect(panel.locator(".matrix-note").last).to_contain_text("仅部分数据")
        else:
            p.step = f"limits.shortcuts_{size}"
            upgrade = workshop.locator(UPGRADE)
            expect(upgrade).to_have_attribute("aria-valuemax", str(size - 1))
            steps = [("满级", size - 1), ("归零", 0)]
            if upgrade.input_value() == str(size - 1):
                steps.reverse()
            for label, level in steps:
                shortcut = workshop.locator(".weapon-upgrade-selector").get_by_role("button", name=label, exact=True)
                shortcut.click()
                expect(shortcut).to_be_disabled()
                expect(upgrade).to_have_value(str(level))
                expect(panel.locator(".matrix-selected .matrix-select")).to_have_attribute("data-key", str(level))
                expect(workshop.locator(":scope > summary strong")).to_have_text(re.compile(rf"\+{level}$"))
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
    expect(page).to_have_url(re.compile(r"#/map\?region=Weeping$"))
    expect(page.locator(".map-clue__where").first).to_contain_text("啜泣半岛")
    expect(page.locator('.map-clue a[href="#/map?region=Weeping"]')).to_have_count(0)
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
    region_link = group.locator('.map-clue a[href="#/map?region=Weeping"]').first
    expect(region_link).to_be_visible()
    expect(region_link).to_have_attribute("href", "#/map?region=Weeping")
    open_map_filters(page)
    read_map(p, lambda: region.select_option(""), 1, 1)
    expect(region).to_have_value("")
    p.step = "places.single_offer"
    expect(page.locator(".map-grouping")).to_have_count(0)
    sword = "er-ap:7770373:100607:" + SWORD
    expect(links).to_have_count(1)
    expect(links).to_have_attribute("data-acquisition-id", sword)
    links.click()
    p.check_detail(SWORD)
    ids = page.locator(".acquisition-card:focus").evaluate("el => JSON.parse(el.dataset.acquisitionIds)")
    p.check(set(ids) == {sword, "p10-shop:100607:" + SWORD}, "split_merchant_card")
    page.go_back()
    expect(links).to_be_focused()

    # The sword has one shop slot with two sources. The lantern has two distinct shop slots.
    p.step = "places.separate_offers"
    lantern = "er:goods:2070"
    pairs = {
        "er-ap:7770385:100658:" + lantern: "p10-shop:100658:" + lantern,
        "er-ap:7770380:100632:" + lantern: "p10-shop:100632:" + lantern,
    }
    query.fill("携带照明灯")
    open_map_filters(page)
    region.select_option("Weeping")
    group = page.locator(".map-clues > li").filter(has=page.locator(f'[data-route-key="{lantern}"]'))
    links = group.locator("a[data-acquisition-id]")
    expect(links).to_have_count(1)
    expect(links).to_have_attribute("data-acquisition-id", "er-ap:7770385:100658:" + lantern)
    open_map_filters(page)
    region.select_option("")
    expect(page.locator('[data-route-key="by-item"]')).to_have_attribute("aria-current", "page")
    expect(links).to_have_count(1)
    page.locator('[data-route-key="by-clue"]').click()
    expect(page.locator('[data-route-key="by-clue"]')).to_have_attribute("aria-current", "page")
    links.nth(1).wait_for()
    expect(region).to_have_value("")
    clues = links.evaluate_all("items => items.map(a => a.dataset.acquisitionId)")
    p.check(len(clues) == 2 and set(clues) == pairs.keys(), "wrong_merchant_clues")
    origin = urlsplit(page.url).fragment
    for index, label in enumerate(("商人购买", "Merchant")):
        p.step = "places.localized_return" if index else "places.acquisition"
        if index:
            p.language("en")
            expect(region).to_have_attribute("aria-label", "Region")
        link = links.nth(index)
        expect(link).to_have_attribute("data-acquisition-id", clues[index])
        member = record_target(link.evaluate("a => a.hash"), clues[index], link.get_attribute("data-build"))
        p.check(member == lantern, "wrong_map_member")
        expect(group.locator(".map-clue strong").nth(index)).to_have_text(label)
        link.scroll_into_view_if_needed()
        y = page.evaluate("window.scrollY")
        link.click()
        p.check_detail(lantern)
        card = page.locator(".acquisition-card:focus")
        expect(card.locator("strong").first).to_have_text(label)
        ids = card.evaluate("el => JSON.parse(el.dataset.acquisitionIds)")
        p.check(set(ids) == {clues[index], pairs[clues[index]]}, "wrong_merchant_pair")
        back = page.locator("a.entry-back")
        expect(back).to_have_attribute("href", "#" + origin)
        if index:
            page.go_back()
        else:
            back.click()
        expect(link).to_be_focused()
        expect(page.locator('[data-route-key="by-clue"]')).to_have_attribute("aria-current", "page")
        expect(method).to_have_value("merchant")
        expect(query).to_have_value("携带照明灯")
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


def reading_flow(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "reading_flow.start"
    page.add_init_script("""(() => {
      window.turns = 0;
      const start = document.startViewTransition?.bind(document);
      if (start) document.startViewTransition = (...args) => {
        ++window.turns;
        return start(...args);
      };
    })()""")
    search_home(p, "名刀月隐")
    link = page.locator(".catalog-results li .result-link").first
    link.wait_for()
    results = page.url
    p.step = "reading_flow.open"
    if p.width < 960:
        link.tap()
    else:
        link.click()
    p.check_detail(MOON)
    length = page.evaluate("history.length")
    p.step = "reading_flow.reader_back"
    back = page.locator(".entry-back")
    if p.width < 960:
        back.tap()
    else:
        back.click()
    expect(link).to_be_focused()
    p.check(page.url == results and page.evaluate("history.length") == length, "reader_added_history")
    p.step = "reading_flow.history"
    page.go_back()
    expect(page.locator(".wiki-home input[name=query]")).to_be_focused()
    page.go_forward()
    expect(link).to_be_focused()
    p.check(page.url == results, "forward_missed_search")

    p.step = "reading_flow.motion"
    turns = page.evaluate("window.turns")
    p.check(not page.evaluate("!!document.startViewTransition") or turns >= 3, "route_animation_missing")
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_function("document.documentElement.dataset.reducedMotion === 'true'")
    link.press("Enter")
    p.check_detail(MOON)
    p.step = "reading_flow.language"
    page.wait_for_load_state("networkidle")
    detail = f"/v1/entries/{MOON}/detail"
    reads = p.requests[detail]
    p.check(reads > 0, "missing_detail_request")
    page.evaluate("""() => {
        scrollTo({top: Math.min(850, document.documentElement.scrollHeight - innerHeight - 100), behavior: "instant"});
        window.readingFrames = [];
        function sample() {
            if (!window.readingFrames) return;
            window.readingFrames.push(scrollY > 0 && !!document.querySelector(".entry-heading h1")
                && !document.querySelector(".content-panel > .state-panel--loading"));
            requestAnimationFrame(sample);
        }
        requestAnimationFrame(sample);
    }""")
    for language, title in (("en", "Moonveil"), ("zh-CN", "名刀月隐")):
        p.language(language)
        expect(page.locator(".entry-heading h1")).to_have_text(title)
        page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        p.viewport()
    frames = page.evaluate("() => { const samples = window.readingFrames; delete window.readingFrames; return samples; }")
    p.check(bool(frames) and all(frames), "translation_lost_article")
    p.check(p.requests[detail] == reads, "translation_reloaded_detail")
    p.step = "reading_flow.reduced_back"
    page.go_back()
    expect(link).to_be_focused()
    p.check(page.evaluate("window.turns") == turns, "reduced_motion_ignored")
    p.viewport()


def compare_reading(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "compare_reading.adjust"
    p.open("#/compare?" + urlencode({
        side + prop: value for side, item in (("l", "er:weapon:9000000"), ("r", MOON))
        for prop, value in (("_ds", "eldenring"), ("", item), ("_upgrade", 1),
                            ("_affinity", "standard"), ("_context", "shared"))
    }))

    def control(name: str) -> Locator:
        return page.locator(f'[data-compare-control="{name}"]')

    highest = control("highest")
    highest.evaluate("""e => window.scrollBy({
        top: e.getBoundingClientRect().top - innerHeight * .3, behavior: "instant"
    })""")
    y = page.evaluate("scrollY")
    p.check(y > 0, "compare_not_scrolled")
    if p.width < 960:
        highest.tap()
    else:
        highest.click()
    expect(highest).to_have_attribute("aria-pressed", "true")
    expect(highest).to_be_focused()
    p.check(abs(page.evaluate("scrollY") - y) <= 2, "compare_position_moved")
    p.step = "compare_reading.switches"
    for mode in ("independent", "raw"):
        control(mode).click()
        expect(control(mode)).to_have_attribute("aria-pressed", "true")
    right = page.locator('.compare-slot-card[data-compare-side="right"] .compare-slot-card__title')
    right.evaluate('e => e.scrollIntoView({block:"center", behavior:"instant"})')
    top = right.evaluate("e => e.getBoundingClientRect().top")
    right.click()
    p.check_detail(MOON)
    p.step = "compare_reading.return"
    page.locator(".entry-back").click()
    expect(right).to_be_focused()
    p.check(abs(right.evaluate("e => e.getBoundingClientRect().top") - top) <= 2, "compare_title_moved")
    for mode in ("independent", "raw"):
        expect(control(mode)).to_have_attribute("aria-pressed", "true")
    expect(control("right-upgrade")).to_have_value("10")
    p.viewport()


def check_search_card(card_id: str | None, href: str | None, article: str, target: str) -> None:
    """The result is grouped under its article even when the title opens a specific member."""
    if card_id != article:
        raise CheckFailed("wrong_result_article")
    if href != entry(target):
        raise CheckFailed("wrong_result_member")


def direct_search(p: Probe, query: str, title: str, article: str, *, member: str = "", role: str = "") -> None:
    from playwright.sync_api import expect

    search_home(p, query)
    page = p.page
    row = page.locator(".result-groups > .catalog-results > li").first
    link = row.locator("a.result-link")
    target = member or article

    def check_result() -> None:
        expect(link).to_have_text(title)
        check_search_card(row.get_attribute("data-article-id"), link.get_attribute("href"), article, target)
        if member:
            expect(row.locator(".result-intent-section")).to_be_visible()
        p.viewport()

    check_result()
    origin = urlsplit(page.url).fragment
    link.click()
    p.check_detail(target)
    if member:
        nav = page.locator("nav.place-variants")
        expect(nav.locator('[aria-current="page"]')).to_have_text(role)
        expect(nav.locator("a")).to_have_attribute("href", entry(article))
    p.step += ".return"
    page.go_back()
    expect(page.locator(".search-form input[name=query]")).to_have_value(query)
    expect(link).to_be_focused()
    p.check(urlsplit(page.url).fragment == origin, "search_query_lost")
    check_result()


def check_map_rows(p: Probe, data: dict, mode: str = "routes") -> None:
    from playwright.sync_api import expect

    items = data["items"]
    if mode == "routes":
        ids = list(dict.fromkeys(item["entity_id"] for item in items))
        rows = p.page.locator(".map-clues__item")
    else:
        prefix = "grace/" if mode == "graces" else ""
        ids = [prefix + item["id"] for item in items]
        rows = p.page.locator(".map-places > li > a[data-route-key]")
    p.check(bool(ids), "empty_map_response")
    expect(rows.first).to_have_attribute("data-route-key", ids[0])
    expect(rows).to_have_count(len(ids))
    p.check(rows.evaluate_all("links => links.map(a => a.dataset.routeKey)") == ids, "wrong_map_row_order")
    if mode == "routes":
        expect(p.page.locator(".map-clues .map-clue")).to_have_count(len(items))
    expect(p.page.locator(".map-result-head h2, .world-total, .world-layer span")).to_have_count(0)


def read_map(
    p: Probe, action: Callable, total: int, clues: int | None = None, *,
    mode: str = "routes", layers: list[int] | None = None,
) -> dict:
    from playwright.sync_api import expect

    def incoming(endpoint: str):
        return p.page.expect_response(lambda r: urlsplit(r.url).path == f"/v1/map/{endpoint}"
                                      and parse_qs(urlsplit(r.url).query).get("limit") != ["1"])

    with incoming(mode) as response:
        if layers is None:
            action()
        else:
            with incoming("landmarks") as sites, incoming("grace-pins") as graces:
                action()
    data = response.value.json()
    p.check(data["total"] == total if clues is None else (data["article_total"], data["total"]) == (total, clues),
            "map_coverage_changed")
    check_map_rows(p, data, mode)
    if layers is not None:
        by_layer = Counter()
        for records in (sites.value.json(), graces.value.json()):
            p.check(records["build_id"] == data["build_id"] and records["total"] == len(records["items"]),
                    "incomplete_map_layer")
            by_layer.update(item["layer"] for item in records["items"])
        p.check([by_layer[key] for key in ("M00", "M01", "M10")] == layers, "wrong_pin_distribution")
        expect(p.page.locator(".world-atlas:not([aria-busy]) .world-layer")).to_have_count(3)
        expect(p.page.locator(".world-viewport .world-pin, .world-viewport .world-label").first).to_be_visible()
    return data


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
    read_map(p, shortcut.click, 25, 61)
    head = page.locator(".map-result-head")
    expect(page.locator(".map-scope strong").first).to_contain_text("关卡前方")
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
    nearby = read_map(p, lambda: distance.select_option("50"), 16, 25)
    nearest = articles(16)
    p.check(nearest <= all_items, "unrelated_nearby_item")
    origin = urlsplit(page.url).fragment
    params = parse_qs(origin.partition("?")[2])
    p.check(params.get("grace_id") == location and params.get("within_m") == ["50"], "wrong_radius")
    more = page.locator("a.map-item-all").first
    key = more.get_attribute("data-route-key") or ""
    article = key.removeprefix("all/")
    p.check(article in nearest, "wrong_nearby_item")
    count = nearby["article_route_totals"].get(article, 0)
    p.check(count >= 2, "missing_nearby_clues")
    expect(more).to_have_text("查看全部线索")
    p.step = "grace.all_clues"
    read_map(p, more.click, 1, count)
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
    layer.click()
    page.locator(".world-controls summary").click()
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
    expect(search).to_have_accessible_name("查此范围")
    expect(search).to_be_enabled()
    p.step = "visible_regions.search"
    with page.expect_response(lambda r: urlsplit(r.url).path == path and "regions=" in r.url) as result:
        search.click()
    data = result.value.json()
    p.check(parse_qs(urlsplit(result.value.url).query).get("regions") == [ids]
            and data.get("total") == total and data.get("article_total", 0) > 0, "wrong_visible_regions")
    check_map_rows(p, data)
    p.viewport()
    p.step = "visible_regions.return"
    page.go_back()
    expect(search).to_be_focused()
    expect(layer).to_have_attribute("aria-pressed", "true")
    expect(land).to_have_attribute("data-center", camera)
    p.viewport()
    p.step = "visible_regions.linked_views"
    group = "Limgrave|Stormhill|Weeping"
    read_map(p, lambda: p.open("#/map?" + urlencode({"regions": group})), 236, 485)
    open_map_filters(page)
    # Includes three Church of Dragon Communion offers, excludes the unverified 500-rune crafting kit.
    types = page.locator('.map-filter select[aria-label="物品类型"]')
    read_map(p, lambda: types.select_option("loot:all"), 244, 515)
    for name, mode, count in (("按地点浏览", "places", 13), ("赐福附近", "graces", 35)):
        read_map(p, page.get_by_role("link", name=name, exact=True).click, count, mode=mode)
        p.check(parse_qs(urlsplit(page.url).fragment.partition("?")[2]).get("regions") == [group], "lost_regions")
        p.viewport()


def map_loot(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "map_loot.default"
    page = p.page
    read_map(p, lambda: p.open("#/map"), 2279, 7329, layers=[822, 89, 158])
    types = page.locator('.map-filter select[aria-label="物品类型"]')
    expect(types).to_have_value("loot:compact")
    p.step = "map_loot.search"
    field = page.locator(".map-filter input")
    field.fill("细小兽骨")
    read_map(p, lambda: field.press("Enter"), 1, 15)
    expect(page.locator(".map-clues__item")).to_have_attribute("data-route-key", "er:goods:15340")
    p.viewport()
    p.step = "map_loot.common"
    read_map(p, lambda: p.open("#/map"), 2279, 7329, layers=[822, 89, 158])
    expect(types).to_have_value("loot:compact")
    open_map_filters(page)
    read_map(p, lambda: types.select_option("loot:common"), 15, 378)
    expect(page.locator(".map-clues__item")).to_have_count(15)
    for view, articles, clues, layers in (
        ("growth", 6, 141, [27, 3, 27]), ("stones", 19, 725, [97, 28, 39]),
        ("gloveworts", 20, 144, [17, 5, 23]), ("tears", 37, 40, [9, 0, 0]),
        ("cookbooks", 97, 109, [42, 5, 21]), ("bearings", 62, 105, [17, 5, 4]),
        ("fragments", 24, 48, [14, 4, 5]),
    ):
        p.step = "map_loot." + view
        open_map_filters(page)
        read_map(p, lambda: types.select_option("loot:" + view), articles, clues, layers=layers)
        p.viewport()
    expect(page.locator('.world-kind option[value="item_reference"]')).to_have_count(0)
    p.step = "map_loot.upgrades"
    open_map_filters(page)
    read_map(p, lambda: types.select_option("loot:upgrades"), 43, 996, layers=[126, 31, 65])
    page.locator(".world-kind").select_option("grace")
    graces = page.locator('.map-matches button[data-kind="grace"]')
    graces.first.wait_for()
    apostate = graces.filter(has_text="离教废屋").first
    more = page.locator(".map-matches > button")
    # The viewport orders visible pins by distance from its center.
    while not apostate.count() and more.is_visible():
        previous = graces.count()
        more.click()
        p.check(graces.count() > previous, "stalled_pin_list")
    p.check(bool(apostate.count()), "missing_apostate_grace")
    apostate.click()
    card = page.locator(".world-preview")
    stone = card.get_by_role("link", name="失色锻造石【９】")
    expect(stone).to_have_attribute("href", entry("er:goods:10200"))
    expect(card).to_contain_text("直线约 114 米")
    p.viewport()
    p.step = "map_loot.return"
    center = page.locator(".world-tiles").get_attribute("data-center")
    stone.click()
    p.check_detail("er:goods:10200")
    page.go_back()
    expect(stone).to_be_focused()
    expect(page.locator(".world-tiles")).to_have_attribute("data-center", center)
    p.step = "map_loot.nearby"
    page.locator(".world-card a").last.click()
    expect(page.locator(".map-scope strong").first).to_contain_text("离教废屋")
    expect(types).to_have_value("loot:upgrades")
    expect(page.locator(".map-clues__item")).to_have_attribute("data-route-key", "er:goods:10200")
    p.viewport()


def map_wording(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "map_wording.ordinal"
    seed = "er-ap:7772845:1042510400:er:goods:10010"
    p.open("#/map?" + urlencode({"acquisition_id": seed}))
    clue = page.locator(".map-clue__where")
    expect(clue).to_contain_text("城外幻影树")
    expect(clue).to_contain_text("（第 1 处）")
    expect(clue).not_to_contain_text("Outer Wall")
    p.viewport()
    p.step = "map_wording.article"
    page.locator(".map-clue a[data-acquisition-id]").click()
    p.check_detail("er:goods:10010")
    card = page.locator(".acquisition-card:focus")
    expect(card).to_contain_text("（第 1 处）")
    p.check(seed in card.evaluate("el => JSON.parse(el.dataset.acquisitionIds)"), "wrong_translated_source")
    card.locator(".acquisition-details > summary").click()
    expect(page.locator(".acquisition-card:focus-within .acquisition-original p")).to_contain_text("Outer Wall Phantom Tree")
    p.viewport()
    p.step = "map_wording.english"
    p.language("en")
    expect(card).to_contain_text("Outer Wall Phantom Tree")
    expect(card).to_contain_text("(1)")
    p.check(seed in card.evaluate("el => JSON.parse(el.dataset.acquisitionIds)"), "lost_original_source")
    p.viewport()
    p.language("zh-CN")
    p.step = "map_wording.uncertain"
    p.open("#/map?" + urlencode({"acquisition_id": "er-ap:7772535:1035440010:er:goods:2900"}))
    expect(clue).to_contain_text("地区待核实")
    expect(clue).to_contain_text("雷亚卢卡利亚（南门）附近（第 1 处）")
    p.viewport()

    p.step = "map_wording.homonyms"
    p.open("#/map?q=" + quote("米凯拉的十字记号"))
    buttons = page.locator('.map-matches li button[data-kind="place"]').filter(has_text="米凯拉的十字记号")
    expect(buttons.first).to_be_visible()
    more = page.locator(".map-matches > button")
    if more.is_visible():
        more.click()
    expect(buttons).to_have_count(13)
    hints = buttons.locator("small").all_text_contents()
    p.check(len(set(hints)) == 13 and all(hints), "ambiguous_map_labels")
    for index, hint in enumerate(hints):
        p.check(hint in (buttons.nth(index).get_attribute("aria-label") or ""), "missing_map_accessible_hint")
    target = buttons.last.locator("small")
    link = buttons.last.locator("xpath=..").locator("a").get_attribute("href") or ""
    p.check(link.startswith("#/entry/"), "missing_map_place_link")
    if p.width < 960:
        target.tap()
    else:
        target.click()
    card = page.locator(".world-card a:first-of-type")
    expect(card).to_have_attribute("href", link)
    expect(card.locator("small")).to_have_text(hints[-1])
    p.viewport()


def atlas_gestures(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "gestures.overview"
    page = p.page
    p.open("#/map")
    world = page.locator(".world-viewport")
    zoom = page.locator(".world-zoom")
    tools = page.locator(".world-tools")
    page.locator(".world-kind").wait_for()
    p.check(tools.evaluate("e => e.clientHeight <= 44 && e.scrollWidth <= e.clientWidth"), "bulky_controls")
    p.check(page.locator(".world-name").first.evaluate("e => parseFloat(getComputedStyle(e).fontSize) <= 13"),
            "oversize_region")
    world.scroll_into_view_if_needed()
    x, y = world.evaluate("""v => {
      const rect = v.getBoundingClientRect();
      for (let offset = 0; offset < rect.height / 2; offset += 8) {
        const x = Math.floor(rect.left + rect.width/2), y = Math.floor(rect.top + rect.height/2 - offset);
        if (document.elementFromPoint(x, y) === v) return [x,y];
      }
      return [];
    }""")
    p.step = "gestures.direct_zoom"
    if p.width < 960:
        page.touchscreen.tap(x, y)
        page.touchscreen.tap(x, y)
    else:
        page.mouse.dblclick(x, y)
    expect(zoom).to_have_text("2×")
    if p.width >= 960:
        page.mouse.wheel(0, -100)
        expect(zoom).to_have_text("3×")
    else:
        world.press("+")
    p.step = "gestures.markers"
    expect(page.locator(".map-matches h3")).to_contain_text("视野内")
    p.check(tools.evaluate("e => e.clientHeight <= 44 && e.scrollWidth <= e.clientWidth"), "controls_wrap")
    p.check(page.locator(".world-pin").evaluate_all("""pins => pins.length && pins.every(e => {
      const dot = e.querySelector(".world-dot");
      const box = dot.getBoundingClientRect(), v = e.closest('.world-viewport').getBoundingClientRect();
      const group = e.dataset.kind === "group";
      return e.clientWidth >= 40 && e.clientHeight >= 40 && dot.offsetWidth <= (group ? 19 : 8)
        && (!group || (box.left >= v.left && box.top >= v.top && box.right <= v.right && box.bottom <= v.bottom));
    })"""), "marker_size")
    pin = page.locator(".world-pin").first
    if p.width >= 960:
        pin.hover()
        expect(page.locator(".world-pin-name")).to_have_text(pin.get_attribute("aria-label"))
        expect(page.locator(".world-panel")).to_be_hidden()
    p.step = "gestures.keyboard_zoom"
    pin.press("-")
    expect(world).to_be_focused()
    page.locator(".world-label").first.press("+")
    expect(world).to_be_focused()
    expect(pin).to_be_visible()
    p.check(urlsplit(page.url).fragment == "/map" and p.requests["/v1/map/routes"] == 1, "unexpected_navigation")
    p.viewport()


def atlas_expanded(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "atlas_expanded.focus"
    p.open("#/map?q=" + quote("唤灵洞窟"))
    world = page.locator(".world-viewport")
    expand = page.locator(".world-expand")
    show = page.locator(".world-show-pins")
    panel = page.locator(".world-panel")
    expect(panel.locator(".world-card")).to_have_count(2)
    expand.click()
    expect(expand).to_have_attribute("aria-pressed", "true")
    expand.press("Tab")
    for key in ("Shift+Tab", "Tab"):
        p.check(page.evaluate("!!document.activeElement.closest('.world-full')"), "escaped_expanded_map")
        page.keyboard.press(key)
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(expand).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("Escape")
    expect(expand).to_be_focused()
    expect(expand).to_have_attribute("aria-pressed", "false")

    p.step = "atlas_expanded.edge"
    if p.width < 960:
        expand.tap()
    else:
        expand.click()
    expect(expand).to_have_attribute("aria-pressed", "true")
    x, y, w, h = world.evaluate("""v => {
      const r = v.getBoundingClientRect();
      return [r.x + r.width/2, r.y + r.height/2, r.width, r.height];
    }""")
    if p.width < 960:
        session = page.context.new_cdp_session(page)
        for i in range(15):
            session.send("Input.dispatchTouchEvent", {
                "type": "touchStart" if not i else "touchMove",
                "touchPoints": [{"id": 1, "x": x, "y": y + h * .41 * i / 14}],
            })
        session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        session.detach()
    else:
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + w * .38, y, steps=14)
        page.mouse.up()
    show.wait_for()
    expect(show).to_have_text("标记清单")
    pins = world.locator(".world-pin").evaluate_all("pins => pins.reduce((n, pin) => n + Number(pin.dataset.total), 0)")
    p.check(pins >= 2, "missing_cave_pair")
    if p.width < 960:
        show.tap()
    else:
        show.click()
    p.step = "atlas_expanded.list"
    title = page.locator(".map-matches h3")
    expect(title).to_be_focused()
    expect(title).to_contain_text("展开时视野")
    expect(page.locator(".map-matches button[data-kind]")).to_have_count(pins)
    expect(page.locator('.map-matches button[data-kind]').filter(has_text="唤灵洞窟")).to_have_count(2)
    title.locator("button").click()
    expect(title).to_contain_text("匹配标记")
    title.locator("button").click()
    expect(title).to_contain_text("展开时视野")
    expect(page.locator(".map-matches button[data-kind]")).to_have_count(pins)
    link = page.locator(".map-matches li a").first
    target = unquote(link.get_attribute("href").split("/")[-1])
    link.click()
    p.check_detail(target)
    page.go_back()
    expect(link).to_be_focused()
    expect(title).to_contain_text("展开时视野")
    expect(page.locator(".map-matches button[data-kind]")).to_have_count(pins)
    p.viewport()


def atlas_navigation(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "atlas_navigation.motion"
    p.open("#/map")
    world = page.locator(".world-viewport")
    land = page.locator(".world-tiles")
    zoom = page.locator(".world-zoom")
    panel = page.locator(".world-panel")
    page.locator(".world-kind").wait_for()
    world.scroll_into_view_if_needed()
    x, y = world.evaluate("""v => {
      const b = v.getBoundingClientRect();
      const labels = Array.from(v.querySelectorAll('button'), e => e.getBoundingClientRect());
      for (let y = b.top + 55; y < b.bottom - 125; y += 10)
        for (let x = b.left + 70; x < b.right - 70; x += 10)
          if (document.elementFromPoint(x, y) === v && labels.every(r =>
            x < r.left-16 || x > r.right+16 || y < r.top-16 || y > r.bottom+16)) return [x, y];
      return [];
    }""")
    if p.width < 960:
        session = page.context.new_cdp_session(page)

        def touch(action: str, *points: tuple[float, float]) -> None:
            session.send("Input.dispatchTouchEvent", {
                "type": "touch" + action,
                "touchPoints": [{"x": px, "y": py, "id": i} for i, (px, py) in enumerate(points, 1)],
            })

        page.touchscreen.tap(x, y)
        touch("Start", (x, y))
        for step in range(1, 6):
            touch("Move", (x, y + 22 * step))
        touch("End")
        expect(zoom).to_have_text("2×")
        touch("Start", (x - 30, y), (x + 30, y))
        touch("Move", (x - 60, y), (x + 60, y))
        touch("End")
        expect(zoom).to_have_text("4×")
        session.detach()
    else:
        page.mouse.move(x, y)
        for _ in range(12):
            page.mouse.wheel(0, -25)
        expect(zoom).to_have_text("3.4×")
        before = land.get_attribute("data-center")
        page.mouse.down()
        page.mouse.move(x + 60, y + 50, steps=8)
        page.mouse.up()
        p.check(before != land.get_attribute("data-center"), "drag_ignored")
    expect(panel).to_be_hidden()
    p.check(p.requests["/v1/map/routes"] == 1, "motion_triggered_search")

    p.step = "atlas_navigation.linked_list"
    p.open("#/map?region=Limgrave")
    first = page.locator(".map-matches button[data-kind]").first
    first.wait_for()
    center = land.get_attribute("data-center")
    if p.width >= 960:
        first.hover()
    else:
        first.focus()
    expect(page.locator(".world-pin.world-highlight")).to_have_count(1)
    expect(first.locator("small")).to_have_text("宁姆格福")
    name = first.locator("span").evaluate("el => el.firstChild.textContent")
    p.check(bool(name.strip()), "empty_linked_list_name")
    expect(page.locator(".world-pin-name")).to_contain_text(name)
    expect(first).to_have_accessible_name(re.compile(re.escape(name) + r" · 宁姆格福$"))
    expect(panel).to_be_hidden()
    expect(land).to_have_attribute("data-center", center)
    p.viewport()

    p.step = "atlas_navigation.scroll_more"
    listing = page.locator(".map-matches ul")
    expect(listing.locator("li")).to_have_count(12)
    first.focus()
    listing.evaluate("el => el.scrollTop = el.scrollHeight")
    page.wait_for_function("document.querySelectorAll('.map-matches li').length > 12")
    expect(first).to_be_focused()
    link = listing.locator("li").nth(12).locator("a")
    link.scroll_into_view_if_needed()
    top = listing.evaluate("el => el.scrollTop")
    p.check(top > 0, "pin_list_not_scrolled")
    target = unquote(link.get_attribute("href").split("/")[-1])
    link.click()
    p.check_detail(target)
    page.go_back()
    expect(link).to_be_focused()
    p.check(abs(listing.evaluate("el => el.scrollTop") - top) <= 2, "pin_list_scroll_changed")
    expect(land).to_have_attribute("data-center", center)

    p.step = "atlas_navigation.same_spot"
    p.open("#/map?q=" + quote("唤灵洞窟"))
    selected = page.locator('.world-pin[aria-pressed=true]')
    expect(selected).to_have_text("2")
    expect(selected).to_have_accessible_name("2 个标记 · 地点 / 赐福 · 唤灵洞窟")
    expect(panel.locator(".world-card span")).to_have_text(["地点", "赐福"])
    center = land.get_attribute("data-center")
    grace = panel.locator(".world-card").last.locator("a").first
    grace.click()
    p.check_detail("er:place:312200")
    page.go_back()
    expect(land).to_have_attribute("data-center", center)
    expect(grace).to_be_focused()
    expect(selected).to_have_text("2")
    p.step = "atlas_navigation.english"
    p.language("en")
    page.evaluate("document.documentElement.style.fontSize='20px'")
    expect(panel.locator(".world-card span")).to_have_text(["Place", "Site of Grace"])
    for selector in (".world-tools", ".world-panel", ".world-layers"):
        p.check(page.locator(selector).evaluate("e => e.scrollWidth <= e.clientWidth"), "control_overflow")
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
    page.locator(".world-viewport").press("+")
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
    placement = page.get_by_role("link", name="地图定位", exact=True)
    expect(placement).to_have_attribute("title", "在地图上查看")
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
    for district, key in (("湖之利耶尼亚", "6200602"), ("宁姆格福", "6100600"), ("幽影之地", "6805901")):
        row = huts.filter(has_text=district)
        expect(row).to_have_count(1)
        expect(row.locator("small")).to_have_text(district)
        expect(row.locator("..").locator("a")).to_have_attribute("href", entry("er:place:" + key))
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
    expect(page.locator(".world-kind")).to_have_value("off")
    expect(page.locator(".world-total, .world-layer span, .map-matches button[data-kind]")).to_have_count(0)
    p.viewport()


def _center_link(link: Locator) -> float:
    return link.evaluate("""el => {
        el.scrollIntoView({behavior: "instant", block: "center"});
        return el.getBoundingClientRect().top;
    }""")


def _check_link_return(p: Probe, link: Locator, top: float) -> None:
    from playwright.sync_api import expect

    expect(link).to_be_focused()
    p.page.wait_for_function(
        "y => Math.abs(document.activeElement.getBoundingClientRect().top - y) <= 2", arg=top, timeout=5000,
    )
    expect(link).to_be_focused()
    p.viewport()


def shop_offers(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    item = "er:goods:8500"
    unknown = "p10-shop:101879:" + item
    located = "er-ap:7770013:100501:" + item
    original = "p10-shop:100501:" + item
    p.step = "shop_offers.distinct"
    read_map(p, lambda: p.open("#/map?entity_id=" + quote(item, safe="")), 1, 2)
    expect(page.locator(".map-clue")).to_have_count(2)
    for key, price, exclude in ((unknown, "500 卢恩", "咖列"), (located, "300 卢恩", "500 卢恩")):
        row = page.locator(".map-clue").filter(has=page.locator(f'a[data-acquisition-id="{key}"]'))
        row.locator(".map-route-detail > summary").click()
        detail = row.locator(".map-route-detail__body .acquisition-list")
        expect(detail).to_be_visible()
        expect(detail).to_contain_text(price)
        expect(detail).to_contain_text("咖列" if key == located else "商人与出售地点待确认")
        expect(row).not_to_contain_text(exclude)
    p.step = "shop_offers.return"
    link = page.locator(f'.map-clue > a[data-acquisition-id="{located}"]')
    top = _center_link(link)
    link.click()
    p.check_detail(item)
    card = page.locator(".acquisition-card:focus")
    ids = card.evaluate("el => JSON.parse(el.dataset.acquisitionIds)")
    p.check({located, original} <= set(ids) and unknown not in ids, "merged_wrong_offer")
    page.go_back()
    expect(page.locator(".map-route-detail[open] .acquisition-list")).to_have_count(2)
    _check_link_return(p, link, top)
    p.step = "shop_offers.direct_source"
    read_map(p, lambda: p.open("#/map?acquisition_id=" + quote(original, safe="")), 1, 1)
    expect(page.locator(".map-clue > a[data-acquisition-id]")).to_have_attribute("data-acquisition-id", original)
    direct = page.locator(".map-route-detail[open] .acquisition-list")
    expect(direct).to_contain_text("300 卢恩")
    expect(direct).not_to_contain_text("咖列")
    p.viewport()
    p.step = "shop_offers.merchant_count"
    read_map(p, lambda: p.open("#/map?method=merchant"), 393, 539)
    p.viewport()


def grant_methods(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    for item, record, zh, en in (
        ("er:accessory:1032", "7770624:104700", "对话奖励", "Dialogue reward"),
        ("er:weapon:2140000", "7774176:1035500900", "宝箱", "Chest"),
        ("er:goods:8920", "7773702:110410", "NPC 掉落", "NPC drop"),
        ("er:goods:8935", "7773779:119070", "NPC 掉落", "NPC drop"),
    ):
        p.step = "grant_methods.map"
        key = f"er-ap:{record}:{item}"
        p.open("#/map?entity_id=" + quote(item, safe=""))
        link = page.locator(f'.map-clue > a[data-acquisition-id="{key}"]')
        row = page.locator(".map-clue").filter(has=page.locator(f'a[data-acquisition-id="{key}"]'))
        expect(row.locator(":scope > strong")).to_have_text(zh)
        if item == "er:goods:8935":
            expect(page.locator(".map-clue > strong")).to_have_text([zh, zh])
            expect(row.locator(".map-clue__where")).to_contain_text("隐居商人的破屋附近")
        if item == "er:goods:8920":
            expect(page.locator(".world-panel")).to_contain_text("未核实距离")
        row.locator(".map-route-detail > summary").click()
        detail = row.locator(".map-route-detail__body .acquisition-card")
        expect(detail).to_be_visible()
        expect(row.locator(":scope > strong")).to_be_visible()
        expect(row.locator(":scope > strong")).to_have_text(zh)
        expect(row.get_by_text(zh, exact=True)).to_have_count(1)
        p.check(key in detail.evaluate("el => JSON.parse(el.dataset.acquisitionIds)"), "wrong_map_grant_record")
        if item == "er:accessory:1032":
            expect(detail).to_contain_text("区域待确认")
        p.viewport()
        p.step = "grant_methods.source"
        link.click()
        p.check_detail(item)
        card = page.locator(".acquisition-card:focus")
        expect(card.locator("strong").first).to_have_text(zh)
        p.check(key in card.evaluate("el => JSON.parse(el.dataset.acquisitionIds)"), "wrong_grant_record")
        p.step = "grant_methods.language"
        p.language("en")
        current = page.locator(f'.acquisition-card[data-acquisition-ids*="{key}"]')
        expect(current.locator("strong").first).to_have_text(en)
        p.viewport()
        p.language("zh-CN")


def shop_menus(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "shop_menus.sites"
    p.open("#/map?entity_id=" + quote("er:goods:7000", safe=""))
    known = page.locator(".map-clues > li > ul > .map-clue")
    expect(known).to_have_count(2)
    for slot, region, label in (("101950", "盖利德", "龙飨大教堂"), ("101980", "宁姆格福", "龙飨教堂")):
        offer = known.filter(has=page.locator(f'a[data-acquisition-id*=":{slot}:"]'))
        expect(offer).to_contain_text(region)
        expect(offer).to_contain_text(label)
    expect(page.locator(".map-clues")).not_to_contain_text("圆桌厅堂")
    p.viewport()

    p.step = "shop_menus.unconfirmed"
    item = "er:goods:7010"
    p.open("#/map?entity_id=" + quote(item, safe=""))
    expect(known).to_have_count(1)
    expect(known).to_contain_text("龙飨大教堂")
    menus = page.locator(".map-pending-menus")
    expect(menus.locator(":scope > summary")).to_have_text("商人与地点待确认")
    expect(menus.locator(".map-clue")).to_have_count(4)
    expect(menus.locator(".map-clue").first).to_be_hidden()
    p.expand(".map-pending-menus")
    ids = {f"er-ap:7770457:{slot}:{item}" for slot in range(900002, 900033, 10)}
    key = f"er-ap:7770457:900022:{item}"
    link = menus.locator(f'.map-clue > a[data-acquisition-id="{key}"]')
    row = menus.locator(".map-clue").filter(has=page.locator(f'a[data-acquisition-id="{key}"]'))
    expect(row.locator(":scope > strong")).to_have_text("待核菜单")
    row.locator(".map-route-detail > summary").click()
    expect(row.locator(".acquisition-card")).to_contain_text("商人与出售地点待确认")
    p.viewport()

    p.step = "shop_menus.record"
    link.click()
    p.check_detail(item)
    cards = page.locator(".acquisition-card")
    expect(cards).to_have_count(2)
    expect(cards.first).to_contain_text("龙飨大教堂")
    notice = cards.last
    expect(notice).to_be_focused()
    expect(notice).to_contain_text("待核商店菜单")
    expect(notice).to_contain_text("商人与出售地点待确认。")
    p.check(set(notice.evaluate("el => JSON.parse(el.dataset.acquisitionIds)")) == ids, "lost_menu_record")
    expect(notice.locator(".acquisition-price, .acquisition-location-links")).to_have_count(0)
    p.viewport()

    p.step = "shop_menus.return"
    page.go_back()
    expect(link).to_be_visible()
    expect(row.locator(".acquisition-card")).to_contain_text("商人与出售地点待确认")
    p.viewport()
    p.language("en")
    expect(known).to_contain_text("Cathedral of Dragon Communion")
    expect(menus.locator(":scope > summary")).to_have_text("Merchant and location unconfirmed")
    expect(menus.locator(".map-clue")).to_have_count(4)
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
    source = panel.get_by_role("link", name="查看出处")
    record = "er-ap:7773802:10820:er:weapon:3150000"
    expand = page.locator(".world-expand")
    for full in (False, True):
        if full:
            p.step = "map_sources.expanded"
            expand.click()
        expect(expand).to_have_attribute("aria-pressed", str(full).lower())
        origin = page.locator(".world-tiles").get_attribute("data-center")
        expect(source).to_have_attribute("data-acquisition-id", record)
        member = record_target(source.evaluate("a => a.hash"), record, source.get_attribute("data-build"))
        p.check(member == "er:weapon:3150000", "map_mention_wrong_source")
        source.click()
        p.check_detail(member)
        card = page.locator(".acquisition-card:focus")
        ids = card.evaluate("el => JSON.parse(el.dataset.acquisitionIds)")
        p.check(record in ids, "map_mention_wrong_card")
        page.go_back()
        expect(page.locator(".world-tiles")).to_have_attribute("data-center", origin)
        expect(first).to_have_attribute("href", entry("er:place:630051"))
        expect(expand).to_have_attribute("aria-pressed", str(full).lower())
        expect(source).to_be_focused()
        p.viewport()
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
    filters = {"entity_type": "weapon", "scope": "dlc", "method": "pickup"}
    open_map_filters(page)
    toggle = page.locator(".map-filter-more")
    for key, value in filters.items():
        control = page.locator(f'.map-filter select:has(option[value="{value}"])')
        if key == "entity_type":
            control.focus()
        else:
            page.keyboard.press("Tab")
        expect(control).to_be_focused()
        control.select_option(value)
        page.locator(".map-results:not([aria-busy]) .map-clues__item").first.wait_for()
        expect(control).to_be_visible()
        expect(control).to_be_focused()
        if toggle.is_visible():
            expect(toggle).to_have_attribute("aria-expanded", "true")
    p.step = "map_filters.history"
    method = page.locator('.map-filter select[aria-label="获取方式"]')
    page.go_back()
    expect(method).to_have_value("")
    expect(method).to_be_focused()
    page.go_forward()
    expect(method).to_have_value("pickup")
    expect(method).to_be_focused()
    if toggle.is_visible():
        page.keyboard.press("Escape")
        expect(toggle).to_have_attribute("aria-expanded", "false")
        expect(toggle).to_be_focused()
        expect(method).to_be_hidden()
    p.step = "map_filters.results"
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
    with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == f"/v1/entries/{PROVIDER}/provided-items") as source:
        p.open(entry(PROVIDER))
    p.check_detail(PROVIDER)
    area = page.locator(".provided-items")
    links = area.locator(".provided-items__link")
    record = links.nth(12)
    record.wait_for(state="attached")
    items = source.value.json()["items"]
    expected = [[record["acquisition_id"] for record in item["acquisitions"]] for item in items]
    groups = area.locator(".provided-items__list > li")
    expect(area.locator(".provided-items__head strong")).to_have_count(0)
    expect(groups).to_have_count(len(expected))
    actual = groups.evaluate_all("""rows => rows.map(li =>
      Array.from(li.querySelectorAll('.provided-items__link'), a => a.dataset.acquisitionId))""")
    # Equal source and location labels share a row, so order within an item can change.
    p.check(list(map(Counter, actual)) == list(map(Counter, expected)), "wrong_provided_groups")
    ids = [key for group_ids in actual for key in group_ids]
    p.check(len(set(ids)) == len(ids) and all(ids), "duplicate_record")
    p.provided_counts = (len(items), len(ids))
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
    page.wait_for_function("""() => {
        const card = document.querySelector('.acquisition-card:focus')?.getBoundingClientRect();
        const nav = document.querySelector('.detail-directory')?.getBoundingClientRect();
        return card && card.top >= (nav?.bottom || 0) && card.top + 40 < innerHeight;
    }""")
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


def linked_relation(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    edge = "rel:blaidd:serves:ranni"
    p.step = "linked_relation.results"
    search_home(p, "半狼骑士效忠哪位女巫")
    rows = page.locator(".catalog-results li[data-article-id]")
    expect(rows).to_have_count(2)
    editions = set()
    for actor in (RANNI, "er:npc:121600"):
        link = page.locator(f'.catalog-results li[data-article-id="{actor}"] a.result-link')
        href = link.get_attribute("href") or ""
        p.check(reading_target(href, "section-relations") == actor, "wrong_character")
        params = parse_qs(href.partition("?")[2], keep_blank_values=True)
        p.check(params.get("relation") == [edge] and len(params.get("edition", [])) == 1, "wrong_edge")
        editions.add(params["edition"][0])
    p.check(len(editions) == 1 and all(editions), "different_editions")
    page.locator(f'.catalog-results li[data-article-id="{RANNI}"] a.result-link').click()
    p.check_detail(RANNI)
    p.step = "linked_relation.graph"
    target = page.locator(f'.graph-selection--target [data-relation-id="{edge}"]')

    def highlighted() -> None:
        expect(target).to_be_visible()
        expect(page.locator('[data-graph-kind="edge"][aria-pressed="true"]')).to_have_attribute("data-graph-id", edge)
        expect(page.locator("svg [data-star-edge].is-selected")).to_have_count(1)
        p.viewport()

    highlighted()
    expect(target).to_be_in_viewport()
    p.step = "linked_relation.refresh"
    page.reload()
    highlighted()
    expect(target).to_be_in_viewport()
    target.locator(".relation-evidence summary").click()
    expect(target.locator("article.relation-evidence__item").first).to_be_visible()
    p.step = "linked_relation.center"
    page.locator(".graph-selection--target [data-recenter]").click()
    page.locator(".relation-back").click()
    highlighted()
    p.step = "linked_relation.list"
    p.language("en")
    highlighted()
    controls = page.locator(".explorer-controls button")
    controls.last.click()
    card = page.locator('.relation-list-view > .relation-card--target[aria-current="true"]')
    expect(card).to_have_attribute("data-relation-id", edge)
    expect(card).to_be_visible()
    controls.first.click()
    highlighted()
    p.step = "linked_relation.choose"
    chosen = page.locator(f'[data-graph-kind="node"][data-graph-id="{RANNI}"]')
    chosen.click()
    expect(target).to_have_count(0)
    page.reload()
    expect(chosen).to_have_attribute("aria-pressed", "true")
    expect(target).to_have_count(0)
    if p.width < 640:
        expect(page.locator(".back-to-top")).not_to_be_visible()
        page.locator(".detail-directory__top").click()
        page.wait_for_function("window.scrollY === 0")
    p.viewport()


def weak_result_return(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "weak_result_return.page"
    search_home(p, "米凯拉的十字记号 赐福")
    links = page.locator(".weak-results .result-link")
    expect(links).to_have_count(10)
    more = page.locator(".pagination button")
    more.focus()
    more.press("Enter")
    link = links.nth(10)

    def check_selection() -> None:
        expect(links).to_have_count(13)
        expect(link).to_be_focused()
        page.wait_for_function("""() => {
          const a = document.activeElement;
          const hint = a.closest("li")?.querySelector(".catalog-result-hint");
          const header = Math.max(0, document.querySelector(".site-header")?.getBoundingClientRect().bottom ?? 0);
          return hint && [a, hint].every(el => {
            const rect = el.getBoundingClientRect();
            return rect.height > 0 && rect.top >= header - 1 && rect.bottom <= innerHeight + 1;
          });
        }""")
        p.viewport()

    check_selection()
    href = link.get_attribute("href") or ""
    target = unquote(href.removeprefix("#/entry/"))
    p.check(target.startswith("er:place:") and entry(target) == href, "wrong_place_target")
    p.step = "weak_result_return.read"
    link.click()
    p.check_detail(target)
    p.language("en")
    p.step = "weak_result_return.back"
    page.go_back()
    check_selection()
    expect(link).to_have_attribute("href", href)
    expect(link).to_have_text("Miquella's Cross")


def place_variants(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    area, grace_id = "er:place:63000", "er:place:630009"
    castle, landmark = "er:place:10000", "er:place:6120000"
    p.step = "place_variants.direct_grace"
    direct_search(p, "亚坛高原赐福", "亚坛高原", area, member=grace_id, role="当前 · 赐福")
    p.step = "place_variants.search"
    search_home(p, "亚坛高原")
    shortcut = page.locator(f'.catalog-results li[data-article-id="{area}"] .place-variants a')
    expect(shortcut).to_have_attribute("href", entry(grace_id))
    expect(shortcut).to_have_text("赐福 →")
    if shortcut.evaluate("a => a.getBoundingClientRect().height") < 40:
        raise AssertionError("Small place shortcut")
    shortcut.click()
    p.check_detail(grace_id)
    expect(page.locator('nav.place-variants [aria-current="page"]')).to_have_text("当前 · 赐福")
    page.go_back()
    expect(shortcut).to_be_focused()
    p.viewport()
    page.locator(f'.catalog-results li[data-article-id="{area}"] a.result-link').click()
    p.check_detail(area)
    nav = page.locator("nav.place-variants")
    current = nav.locator('[aria-current="page"]')
    other = nav.locator("a")
    expect(current).to_have_text("当前 · 区域")
    expect(other).to_have_attribute("href", entry(grace_id))
    expect(nav).to_be_visible()
    expect(page.locator(".entry-heading .detail-tag--location")).to_have_count(0)
    p.step = "place_variants.grace"
    other.click()
    p.check_detail(grace_id)
    expect(current).to_have_text("当前 · 赐福")
    expect(other).to_have_attribute("href", entry(area))
    nearby = page.locator('.entry-nav-bar a[href^="#/map?grace_id="]')
    expect(nearby).to_be_visible()
    read_map(p, nearby.click, 17, 22)
    p.step = "place_variants.map"
    expect(page.locator(".map-scope strong").first).to_contain_text("亚坛高原")
    p.viewport()
    page.go_back()
    p.check_detail(grace_id)
    expect(nearby).to_be_focused()
    page.go_back()
    p.check_detail(area)
    expect(other).to_be_focused()
    p.step = "place_variants.landmark"
    p.open(entry(castle))
    p.language("en")
    expect(current).to_have_text("Current · Area")
    expect(other).to_have_attribute("href", entry(landmark))
    other.click()
    p.check_detail(landmark)
    expect(current).to_have_text("Current · Landmark")
    expect(other).to_have_attribute("href", entry(castle))
    p.viewport()
    p.step = "place_variants.direct_landmark"
    direct_search(p, "Stormveil Castle Landmark", "Stormveil Castle", castle,
                  member=landmark, role="Current · Landmark")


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


def current_stage(p: Probe, anchor: str) -> Locator:
    from playwright.sync_api import expect

    stage = p.page.locator(".questline-stage--current")
    expect(stage).to_have_attribute("id", anchor)
    expect(stage).to_have_attribute("aria-current", "step")
    expect(stage).to_be_focused()
    expect(stage.locator(":scope > .quest-step__body > .quest-step__content")).to_be_visible()
    return stage


def quest(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "quest.exclusive"
    page = p.page
    p.open(entry(MILLICENT))
    p.check_detail(MILLICENT)
    p.expand("#section-questline")
    decision = page.locator('.questline-stage:has(.quest-branch[data-kind="exclusive"])').first
    source = decision.get_attribute("id")
    p.check(source == MILLICENT_CHOICE, "wrong_decision")
    page.locator(f'.quest-decisions-nav [data-quest-anchor="{source}"]').click()
    current_stage(p, MILLICENT_CHOICE)
    expect(decision.locator(".quest-step__risk .entry-topic-link")).to_have_text("分支对照")
    choices = decision.locator(".questline-list--exclusive")
    expect(choices).to_have_attribute("aria-label", re.compile("二选一"))
    expect(choices.locator(".quest-branch__kind").first).to_have_text("二选一")
    expect(choices.locator(".quest-consequence")).to_have_count(2)
    branches = decision.locator('.quest-branch[data-kind="exclusive"] a[data-quest-anchor]')
    targets = branches.evaluate_all("links => links.map(a => a.dataset.questAnchor)")
    p.check(len(set(targets)) >= 2, "no_distinct_choices")
    for target in dict.fromkeys(targets):
        p.step = "quest.branch_return"
        decision.locator(f'.quest-branch a[data-quest-anchor="{target}"]').first.click()
        current = current_stage(p, target)
        p.viewport()
        current.locator(f'a.quest-origin[data-quest-anchor="{source}"]').click()
        expect(current).to_have_attribute("id", source)
        expect(current).to_be_focused()

    p.step = "quest.reward"
    p.open(entry(ALEXANDER))
    p.check_detail(ALEXANDER)
    p.language("en")
    p.expand("#section-questline")
    # Only mapped items qualify. Mentions in the walkthrough are a separate group.
    block = page.locator(".questline-block").filter(
        has=page.get_by_role("heading", name="Related items", exact=True, include_hidden=True),
    )
    reward = block.locator('a.questline-link[href*="accessory"]').first
    reward.wait_for(state="attached")
    stage = reward.evaluate('a => a.closest(".questline-stage").id')
    expect(reward).to_be_visible()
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
    effects = page.locator(".entry-heading-text .wearable-facts .wearable-conflicts")
    for language, caption in (("zh", "第 8 步"), ("en", "Step 8")):
        p.step = f"quest_reward.{language}.open"
        if language == "en":
            p.language("en")
        expect(source).to_contain_text(caption)
        guide = page.locator(".acquisition-card--guide")
        expect(guide.locator("#section-quest-rewards h2")).to_be_visible()
        expect(guide.locator(f'a[href="{expected}"]')).to_have_count(1)
        route = guide.locator(".quest-rewards__directions")
        expect(route).to_be_visible()
        for action in (("熔岩池", "拱门", "决斗", "拾取") if language == "zh" else ("lava", "arch", "duel", "collect")):
            expect(route).to_contain_text(action)
        expect(guide.locator("a:visible")).to_have_count(1)
        details = guide.locator(".acquisition-details")
        checks = details.locator(".quest-rewards__checks a")
        expect(checks).to_have_count(4)
        expect(checks.first).to_be_hidden()
        details.locator("summary").click()
        expect(checks.last).to_be_visible()
        expect(details.locator(".acquisition-caveat")).to_be_visible()
        details.locator("summary").click()
        expect(checks.first).to_be_hidden()
        expect(guide).not_to_contain_text("实际地点请核对步骤说明")
        # Compare scroll coordinates only after the same blocks above the link
        # have rendered on both visits. Also check the reader's visible position.
        effects.wait_for()
        source.scroll_into_view_if_needed()
        y = page.evaluate("scrollY")
        top = source.evaluate("link => link.getBoundingClientRect().top")
        source.click()
        p.check_detail(ALEXANDER)
        stage = current_stage(p, ALEXANDER_STAGE)
        expect(stage.locator(".quest-step__index")).to_have_text("8")
        stage.locator(f'.quest-step__body a[href="{entry(ALEXANDER_REWARD)}"]').first.wait_for()
        p.step = f"quest_reward.{language}.return"
        page.go_back()
        p.check_detail(ALEXANDER_REWARD)
        effects.wait_for()
        expect(source).to_be_focused()
        page.wait_for_function("y => Math.abs(window.scrollY - y) <= 3", arg=y)
        page.wait_for_function(
            "top => Math.abs(document.activeElement.getBoundingClientRect().top - top) <= 3",
            arg=top,
        )
        p.viewport()


def late_reward(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    # Hold the real response until the reader either moves on or waits for the link.
    page.add_init_script("""const fetchEntry = window.fetch;
        window.fetch = async (...args) => {
            const result = await fetchEntry(...args);
            if (String(args[0]?.url || args[0]).includes('/quest-rewards')) {
                await new Promise(resolve => window.releaseReward = resolve);
            }
            return result;
        };""")
    for move in (False, True):
        p.step = "late_reward.interrupted" if move else "late_reward.direct"
        if move:
            # A short talisman article can fit entirely within a tall desktop viewport.
            page.set_viewport_size({"width": p.width, "height": 640})
        source = "?dataset=eldenring" if move else ""
        p.open(source + entry(ALEXANDER_REWARD) + "?anchor=section-quest-rewards")
        p.check_detail(ALEXANDER_REWARD)
        page.wait_for_function("!!window.releaseReward")
        if move:
            page.wait_for_function("document.documentElement.scrollHeight > innerHeight")
            page.mouse.move(p.width // 2, 210)
            page.mouse.wheel(0, 240)
            page.wait_for_function("scrollY > 0")
        page.evaluate("window.releaseReward()")
        section = page.locator("#section-quest-rewards")
        section.locator(".quest-rewards__step").first.wait_for()
        if move:
            expect(section).not_to_be_focused()
            p.check(page.evaluate("scrollY <= 241"), "late_section_stole_position")
        else:
            expect(section).to_be_focused()
            expect(section.locator("h2")).to_be_in_viewport()
        p.viewport()


def mention_anchor(
    data: dict, order: int, languages: list[str], actor: str = MILLICENT, quest: str = "millicent",
) -> str:
    stage = f"er:quest:{quest}:stage:s{order}"
    if any(item.get("stage_id") == stage for item in data.get("items", [])):
        raise CheckFailed("mention_promoted_to_reward")
    for row in data.get("mentions", []):
        if (row.get("stage_id") == stage and row.get("display_order") == order
                and row.get("relation") == "text_mention" and row.get("evidence_level") == "guide"
                and row.get("mention_fields") == ["next"] and row.get("mention_languages") == languages
                and any(character.get("member_id") == actor for character in row.get("characters", []))):
            return "quest-stage-" + stage
    raise CheckFailed("wrong_item_mention")


def quest_mentions(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    mentions = page.locator(".quest-item-mentions")
    rewards = page.locator(".quest-rewards__step")
    for item, order, languages, actor, quest in (
        ("er:accessory:1250", 7, ["zh", "en"], MILLICENT, "millicent"),
        ("er:goods:10168", 8, ["zh", "en"], MILLICENT, "millicent"),
        ("er:goods:8176", 1, ["zh"], LATENNA, "latenna"),
    ):
        p.step = f"quest_mentions.source_{order}"
        path = f"/v1/entries/{item}/quest-rewards"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
            p.open(entry(item))
        p.check_detail(item)
        data = response.value.json()
        anchor = mention_anchor(data, order, languages, actor, quest)
        href = entry(actor) + "?anchor=" + quote(anchor, safe="")
        link = mentions.locator(f'a.quest-places__step[href="{href}"]')
        link.wait_for()
        label = "中文" if len(languages) == 1 else "中英文"
        expect(mentions.locator(".quest-places__basis")).to_contain_text(f"下一步 · {label} · 攻略提及")
        if item != "er:goods:10168":
            p.check(data.get("total") == 0 and data.get("items") == [], "unexpected_item_reward")
            expect(rewards).to_have_count(0)
        else:
            reward = "quest-stage-er:quest:latenna:stage:s4"
            page.locator(".acquisition-filter select").select_option("quest_reward")
            expect(rewards).to_have_attribute("href", entry(LATENNA) + "?anchor=" + quote(reward, safe=""))
            p.check(data["total"] == 1 and data["items"][0]["evidence_level"] == "reviewed_derivation",
                    "wrong_quest_reward_evidence")
            expect(page.locator(".acquisition-card--quest .quest-rewards__directions")).to_be_visible()
            expect(page.locator(".quest-rewards__basis")).to_contain_text("据线索推测")
        p.viewport()
        p.step = f"quest_mentions.step_{order}"
        link.click()
        p.check_detail(actor)
        stage = current_stage(p, anchor)
        block = stage.locator(".quest-step__body .questline-block")
        reverse = f'a[href="{entry(item)}"]'
        stage.locator(f'[data-quest-field="next_zh"] {reverse}[data-quest-item-mention="{item}"]').first.wait_for()
        expect(block.filter(has=page.get_by_role("heading", name=re.compile("^(奖励|关联物品)$"))).locator(reverse)).to_have_count(0)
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
    def check_weapons() -> None:
        expect(section.locator("h2")).to_have_text("可附魔武器")
        expect(section.locator(".skill-links__head strong")).to_have_count(0)
        links = section.locator("a.skill-links__entry")
        expect(links).to_have_count(len(index["items"]))
        p.check(links.evaluate_all("items => items.map(a => a.hash.split('?')[0])")
                == [entry(item["entity_id"]) for item in index["items"]], "wrong_enchantment_list")

    check_weapons()
    link = section.locator(f'a[data-affinity="heavy"][href^="{entry(member)}?"]')
    href = link.get_attribute("href") or ""
    config = parse_qs(href.partition("?")[2])
    p.check(reading_target(href, "section-weapon") == member and config.get("upgrade") == ["0"]
            and config.get("context") == ["shared"] and config.get("affinity") == ["heavy"], "wrong_grease_target")
    p.viewport()

    workshop = page.locator(WORKSHOP)
    heading = workshop.locator(":scope > summary")
    panel = page.locator(EFFECTS)
    picker = panel.locator("details.coating-picker")
    attack = page.locator("#section-weapon > .mechanic-list .mechanic-group").filter(
        has=page.locator("h4").filter(has_text="攻击力"))
    fire = attack.locator(".detail-stat").filter(has=page.get_by_text("火", exact=True))
    physical = attack.locator(".detail-stat").filter(has=page.get_by_text("物理", exact=True)).locator("dd")
    effects = f"/v1/entries/{member}/weapon-effects"

    def choose(item: str, name: str) -> None:
        picker.locator(":scope > summary").click()
        option = picker.locator(f'button.coating-option[value="{item}"]')
        expect(option).to_have_text(name)
        p.viewport()
        option.click()
        expect(picker).to_have_js_property("open", False)
        expect(picker.locator(":scope > summary")).to_have_text(name)
        expect(picker.locator('button[aria-pressed="true"]')).to_have_attribute("value", item)
        expect(picker.locator(":scope > summary")).to_be_focused()
        expect(heading.locator(".workshop-coating")).to_have_text(name if item else "")

    def preview(data: dict, level: int) -> None:
        p.step = f"enchantment.grease_{level}"
        before = page.url, p.requests[effects], p.requests[f"/v1/entries/{member}/detail"]
        expect(picker).to_have_js_property("open", False)
        expect(picker.locator(":scope > summary")).to_have_text("不附魔")
        expect(fire.locator("dd")).to_have_text("0")
        expect(physical).to_have_text(re.compile(r"^[1-9]\d*$"))
        base = physical.inner_text()
        note = panel.locator(".coating-note")
        pin = workshop.locator(".stat-reference-toggle")
        for item, bonus, seconds in [(FIRE_GREASE, 85, 60), (DRAWSTRING_FIRE, 110, 11)]:
            refs = [ref for ref in data["conditions"]["links"] if ref.get("id") == item]
            p.check(len(refs) == 1 and isinstance(refs[0].get("name"), str) and refs[0].get("coating") == {
                "field": "fire", "amount": bonus, "seconds": seconds, "effect": None,
            }, "wrong_fire_grease")
            choose(item, refs[0]["name"])
            expect(note).to_contain_text(f"火焰 +{bonus}")
            expect(note).to_contain_text(f"{seconds} 秒")
            expect(note.locator("a")).to_have_attribute("href", entry(item) + "?anchor=section-overview")
            expect(attack.locator(".detail-stat.coated dt")).to_have_text("火")
            expect(physical).to_have_text(base)
            if item == DRAWSTRING_FIRE:
                expect(fire.locator(".stat-delta")).to_have_text("+25")
                pin.click()
                expect(pin).to_have_attribute("aria-pressed", "false")
            expect(fire.locator("dd")).to_have_text(str(bonus))
            if item == FIRE_GREASE:
                heading.click()
                expect(workshop).to_have_js_property("open", False)
                expect(picker).to_be_hidden()
                expect(heading.locator(".workshop-coating")).to_be_visible()
                expect(fire.locator("dd")).to_be_visible()
                expect(fire.locator("dd")).to_have_text("85")
                p.viewport()
                p.workshop()
                pin.click()
                expect(pin).to_have_attribute("aria-pressed", "true")
        choose("", "不附魔")
        expect(note.locator("a")).to_have_count(0)
        expect(attack.locator(".coated, .stat-delta")).to_have_count(0)
        expect(fire.locator("dd")).to_have_text("0")
        expect(physical).to_have_text(base)
        p.check(before == (page.url, p.requests[effects], p.requests[f"/v1/entries/{member}/detail"]),
                "coating_changed_configuration")

    def inspect(key: str, level: int, enabled: bool, action: Callable[[], object]) -> None:
        p.step = f"enchantment.{key}_{level}"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == effects
                                  and parse_qs(urlsplit(r.url).query).get("affinity") == [key]
                                  and parse_qs(urlsplit(r.url).query).get("upgrade_level") == [str(level)]) as result:
            action()
        data = result.value.json()
        check_enchantment(data, index, member, key, level, enabled)
        p.check_detail(member)
        panel.wait_for(state="attached")
        expect(panel).to_have_attribute("data-enchant", "allowed" if enabled else "blocked")
        label = "厚重" if key == "heavy" else "火焰"
        expect(panel).to_have_attribute("aria-label", f"{label} +{level}")
        title = "火焰（力气）" if key == "fire" else label
        expect(heading.locator("strong")).to_have_text(f"{title} +{level}")
        p.workshop()
        expect(workshop.locator(AFFINITY)).to_have_value(key)
        expect(workshop.locator(UPGRADE)).to_have_value(str(level))
        expect(picker).to_have_count(int(enabled))
        if enabled:
            preview(data, level)
        else:
            expect(panel.locator(":scope > .muted")).to_have_text("不可附魔")
            expect(panel.locator(f'a[href="{entry(FIRE_GREASE)}?anchor=section-overview"]')).to_have_count(0)
            expect(heading.locator(".workshop-coating")).to_be_empty()
            expect(attack.locator(".coated")).to_have_count(0)
        p.viewport()

    inspect("heavy", 0, True, link.click)
    p.step = "enchantment.return"
    page.go_back()
    p.check_detail(FIRE_GREASE)
    expect(link).to_be_focused()
    expect(affinity).to_have_value("heavy")
    expect(category).to_have_value("5")
    check_weapons()
    p.viewport()
    inspect("fire", 12, False, lambda: p.open(entry(member) + "?context=shared&upgrade=12&affinity=fire"))
    inspect("heavy", 12, True, workshop.locator('.weapon-affinity-selector input[type=radio][value="heavy"]').click)
    p.step = "enchantment.ash_filter"
    ashes = panel.locator(".ash-picker")
    options = ashes.locator(".ash-option")
    expect(options).to_have_count(64)
    ashes.locator("summary").click()
    query = ashes.locator('input[type="search"]')
    query.fill("子斩")
    expect(ashes.locator(".ash-option:visible")).to_have_count(2)
    query.press("Enter")
    expect(ashes).to_have_js_property("open", True)
    expect(query).to_be_focused()
    query.fill("狮子斩")
    expect(ashes.locator(".ash-option:visible")).to_have_count(2)
    query.press("Enter")
    expect(ashes).to_have_js_property("open", False)
    expect(ashes.locator("summary")).to_be_focused()
    expect(heading.locator(".workshop-ash")).to_have_text("狮子斩")
    ashes.locator("summary").click()
    expect(query).to_have_value("")
    ashes.get_by_role("button", name="勇猛狮子斩", exact=True).click()
    expect(heading.locator(".workshop-ash")).to_have_text("勇猛狮子斩")
    ashes.locator("summary").click()
    query.fill("狮子斩")
    ashes.get_by_role("button", name="狮子斩", exact=True).click()
    expect(heading.locator(".workshop-ash")).to_have_text("狮子斩")
    expect(panel.locator(".ash-note a")).to_have_attribute("href", entry("er:gem:10000") + "?anchor=section-overview")
    p.step = "enchantment.ash_and_grease"
    choose(FIRE_GREASE, "火油脂")
    expect(fire.locator("dd")).to_have_text("85")
    heading.click()
    expect(heading.locator(".workshop-ash")).to_be_visible()
    expect(heading.locator(".workshop-coating")).to_have_text("火油脂")
    p.viewport()
    p.workshop()
    ashes.locator("summary").click()
    query.fill("鲜血征收")
    query.press("Enter")
    expect(heading.locator(".workshop-ash")).to_have_text("鲜血征收")
    expect(fire.locator("dd")).to_have_text("85")
    p.step = "enchantment.incompatible"
    workshop.locator('.weapon-affinity-selector input[value="fire"]').click()
    expect(options).to_have_count(37)
    expect(ashes.locator('button[value="er:gem:10800"]')).to_have_count(0)
    expect(heading.locator(".workshop-ash")).to_be_empty()
    expect(heading.locator(".workshop-coating")).to_be_empty()
    expect(attack.locator(".coated")).to_have_count(0)
    expect(panel.locator(":scope > .muted")).to_have_text("不可附魔")
    expect(heading.locator("strong")).to_have_text("火焰（力气） +12")
    workshop.locator('.weapon-affinity-selector input[value="flame_art"]').click()
    expect(heading.locator("strong")).to_have_text("焰术（信仰） +12")
    expect(panel.locator(":scope > .muted")).to_have_text("不可附魔")
    expect(page.locator("#section-skill .skill-candidates-preview")).to_have_count(0)
    expect(page.locator("#section-skill .skill-candidates-disclosure")).to_have_js_property("open", False)
    p.viewport()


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
            expect(group).to_contain_text(re.compile("推测地点|攻略只标出大致区域"))
        p.viewport()
        p.step = f"quest_places.{relation}.open"
        link.click()
        p.check_detail(member)
        stage = current_stage(p, anchor)
        expect(stage.locator(".quest-step__index")).to_have_text(str(order))
        blocks = stage.locator(".quest-step__body .questline-block")
        locations = blocks.filter(has=page.get_by_role(
            "heading", name=re.compile("^(Locations at this step|Guide region)$") if mention else "攻略关联地区", exact=True,
        ))
        reverse = f'a[href="{entry(place)}"]'
        if mention:
            stage.locator(f'[data-quest-field="next_en"] {reverse}').first.wait_for()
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
    p.step = "collections.home_return"
    origin = page.url
    length = page.evaluate("history.length")
    back = page.locator('.topic-home[href="#/home"]').first
    if p.width < 960:
        back.tap()
    else:
        back.click()
    expect(index).to_be_focused()
    p.check(page.evaluate("history.length") == length, "topic_duplicated_home")
    page.go_forward()
    expect(directory).to_have_count(len(expected))
    p.check(page.url == origin, "topic_forward_lost")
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
    p.step = "collections.return_article"
    expect(articles).to_have_count(9)
    p.check("#" + urlsplit(page.url).fragment == base + armaments, "wrong_return_collection")
    p.step = "collections.return_focus"
    expect(moon).to_be_focused()
    p.viewport()
    p.step = "collections.shared"
    bolt = "er:weapon:16090000"
    shared = page.locator(f'.collection-item .topic-article[href="{entry(bolt)}"]')
    expect(shared).to_contain_text("古兰桑克斯的雷电")
    shared.click()
    p.check_detail(bolt)
    links = page.locator('[data-section-kind="overview"] .entry-topic-link[href^="#/topic/collections?"]')
    pick = "&" + urlencode({"pick": bolt})
    memberships = {armaments, lightning, "spears-charge-forth"}
    p.check({slug for slug, members in groups.items() if bolt in members} == memberships,
            "inconsistent_shared_memberships")
    expect(links).to_have_count(len(memberships))
    visible = links.filter(visible=True)
    expect(visible).to_have_count(0)
    p.expand('[data-section-kind="overview"] details.entry-topics')
    expect(visible).to_have_count(len(memberships))
    targets = {base + slug + pick for slug in memberships}
    p.check(set(links.evaluate_all("anchors => anchors.map(a => a.hash)")) == targets, "wrong_shared_topics")
    target = page.locator(f'.entry-topic-link[href="{base + lightning + pick}"]')
    target.click()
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
    caption = "追忆兑换表" if slug == "remembrances" else "人物支线"
    p.check(tile.locator("h3").inner_text() == caption and tile.evaluate("a => a.hash") == "#/topic/" + slug,
            "wrong_topic_tile")
    p.check(not tile.locator("small").count(), "redundant_topic_counts")
    p.viewport()
    trigger = tile
    if slug == "quest-choices":
        tile.click()
        page.locator('.quest-tabs [aria-current="page"]').filter(has_text="全部支线").wait_for()
        page.locator(".quest-directory-stages a").first.wait_for()
        trigger = page.locator('.quest-tabs a[href="#/topic/quest-choices?view=choices"]')
    with page.expect_response(lambda r: urlsplit(r.url).path == f"/v1/topics/{slug}") as response:
        trigger.click()
    data = response.value.json()
    p.topic_counts = topic_counts(data, slug)
    p.topic_build = data["build_id"]
    groups = p.topic_counts[0]
    p.check(urlsplit(page.url).fragment.split("?")[0] == "/topic/" + slug, "wrong_topic")
    page.locator(".topic-branches" if slug == "quest-choices" else ".topic-detail").first.wait_for()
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
    expect(current).to_have_attribute("aria-current", "step")
    current.locator(".quest-step__body").wait_for()
    p.viewport()
    p.step = "quest_choices.return"
    back = page.locator(".entry-back")
    expect(back).to_have_attribute("href", re.compile(r"^#/topic/quest-choices(?:\?|$)"))
    back.click()
    expect(control).to_have_value(kind)
    expect(step).to_be_focused()
    p.viewport()
    p.step = "quest_choices.items"
    tab = page.locator('.quest-tabs a[href*="items=all"]')
    with page.expect_response(lambda r: urlsplit(r.url).path == "/v1/topics/quest-choices/items") as response:
        tab.click()
    records = response.value.json()["items"]
    names = page.locator(".quest-items__names a")
    sources = page.locator(".quest-items__kind")
    page.locator(".quest-items:not([aria-busy]) .quest-items__row").first.wait_for()
    for relation in ("reward", "guide_item"):
        sources.select_option(relation)
        matches = [row for row in records if row["relation"] == relation]
        p.check(bool(matches), "missing_quest_item_relation")
        expect(names).to_have_count(len(matches))
        for row in matches:
            href = entry(row["entity_id"]) + "?anchor=section-quest-rewards"
            expect(names.locator("span").filter(has_text=row["name"]).first).to_be_visible()
            page.locator(f'.quest-items__names a[href="{href}"]').first.wait_for()
    search = page.locator(".quest-items__search")
    search.fill("亚历山大")
    reward = page.locator(f'.quest-items__names a[href="{entry(ALEXANDER_REWARD)}?anchor=section-quest-rewards"]')
    reward.click()
    p.check_detail(ALEXANDER_REWARD)
    expect(page.locator("#section-quest-rewards")).to_be_focused()
    page.go_back()
    expect(reward).to_be_focused()
    expect(search).to_have_value("亚历山大")
    expect(sources).to_have_value("guide_item")
    p.viewport()
    page.go_back()
    expect(tab).to_be_focused()
    expect(control).to_have_value(kind)
    p.step = "quest_choices.language"
    p.language("en")
    expect(control).to_have_value(kind)
    expect(control.locator("option:checked")).to_contain_text(
        "Possible lockout" if kind == "failure" else "Exclusive choice",
    )
    expect(page.locator(".topic-picker option")).to_have_count(expected_groups)
    step.wait_for()
    p.viewport()


def lookup_pairs(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    for pair, names, ids, count, anchor in (
        ("skills", ("狮子斩", "猎犬步法"), ("er:skill:100", "er:skill:801"), 99, "section-skill"),
        ("materials", ("蘑菇", "火星蝶"), ("er:goods:20760", "er:goods:20802"), 3, "section-crafting"),
    ):
        p.step = f"lookup_pairs.{pair}.select"
        p.open("?dataset=eldenring#/home")
        trigger = page.get_by_text("以物查关联", exact=True).first
        trigger.click()
        dialog = page.locator("dialog.icon-lookup-dialog[open]")
        for index, name in enumerate(names):
            if index:
                dialog.locator(".icon-lookup__pair-start").click()
            field = dialog.locator("input[type=search]")
            field.fill(name)
            field.press("Enter")
            option = dialog.locator(".icon-lookup__option").filter(has=page.get_by_text(name, exact=True))
            option.first.locator("button").click()
        p.step = f"lookup_pairs.{pair}.results"
        group = dialog.locator(".icon-lookup__related")
        heading = "两种战技均适用的武器" if pair == "skills" else "共同配方"
        expect(group.locator(":scope > strong")).to_have_text(heading)
        links = group.locator("li > a.icon-lookup__entry")
        expect(links).to_have_count(min(count, 4))
        if pair == "skills":
            group.get_by_role("button", name="查看更多", exact=True).click()
            expect(links).to_have_count(16)
            choice = links.nth(12)
        else:
            expect(links).to_have_count(count)
            choice = links.filter(has_text="火焰壶").first
        choice.scroll_into_view_if_needed()
        before = choice.evaluate("node => node.getBoundingClientRect().y")
        href = choice.evaluate("a => a.hash")
        member = reading_target(href, anchor)
        if pair == "skills":
            params = parse_qs(href.partition("?")[2])
            p.check(params.get("skill") == list(ids) and bool(params.get("edition")), "wrong_skill_pair")
        else:
            p.check(member == "er:goods:300", "wrong_recipe")
        p.step = f"lookup_pairs.{pair}.article"
        choice.click()
        p.check_detail(member)
        section = page.locator("#" + anchor)
        if pair == "skills":
            section = section.locator(".skill-targets")
            expect(section).to_contain_text("一次只能选一种")
        else:
            expect(section).not_to_contain_text(re.compile("审核制作链接|next_cursor|实体 er:"))
        for item in ids:
            destination = entry(item)
            if pair == "materials":
                destination += "?anchor=section-crafting&crafting_direction=outputs"
            section.locator(f'a[href="{destination}"]').first.wait_for()
        if pair == "materials":
            p.step = "lookup_pairs.materials.outputs"
            mushroom = section.locator(f'a.recipe-material[href^="{entry(ids[0])}?"]').first
            mushroom.click()
            p.check_detail(ids[0])
            page.locator(f'#section-crafting a[href^="{entry(member)}?"]').first.wait_for()
            page.go_back()
            p.check_detail(member)
            expect(mushroom).to_be_focused()
        p.step = f"lookup_pairs.{pair}.return"
        page.go_back()
        expect(choice).to_be_focused()
        p.check(choice.evaluate("a => a.hash") == href, "lookup_result_changed")
        p.check(abs(choice.evaluate("node => node.getBoundingClientRect().y") - before) < 5, "lookup_position")
        p.viewport()
        more = group.get_by_role("button", name="查看更多", exact=True)
        while links.count() < count:
            size = links.count()
            more.click()
            expect(links).to_have_count(min(count, size + 12))
        expect(more).to_have_count(0)
        expect(group.locator(":scope > strong")).to_have_text(heading)
        expect(links).to_have_count(count)
        found = links.evaluate_all("items => items.map(a => a.hash.split('?')[0])")
        p.check(len(found) == len(set(found)) == count, "wrong_shared_entries")
        page.keyboard.press("Escape")
        expect(trigger).to_be_focused()


def mechanic_items(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    for source, target in MECHANIC_ITEMS.items():
        p.step = f"mechanic_items.{source}.open"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == f"/v1/entries/{source}/detail") as detail:
            p.open(entry(source))
        p.check_detail(source)
        build = detail.value.json()["build_id"]
        p.check(isinstance(build, str) and bool(build.strip()), "missing_mechanic_build")
        links = page.locator(".entry-heading .mechanic-reading")
        expect(links).to_contain_text("用途与规则")
        link = links.locator(f'a[href^="{entry(target)}?"]')
        link.wait_for()
        href = link.evaluate("a => a.hash")
        p.check(reading_target(href, "section-mechanic") == target, "wrong_mechanic_item")
        p.check(build and parse_qs(href.partition("?")[2], keep_blank_values=True) == {
            "anchor": ["section-mechanic"], "from_entry": [source], "from_build": [build],
        }, "unbound_mechanic_source")
        link.click()
        p.check_detail(target)
        expect(page.locator("#section-mechanic")).to_be_visible()
        p.step = f"mechanic_items.{source}.return"
        expect(links).to_contain_text("相关物品")
        links.locator(f'a[href="{entry(source)}"]').click()
        p.check_detail(source)
        expect(links.locator("button")).to_have_attribute("data-preview-id", target)
        p.check(not any(path.endswith("/crafting") for path in p.requests), "unrelated_crafting_read")


def starting_gear(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    for item, actor in CLASS_ITEMS.items():
        p.step = f"starting_gear.{item}.origin"
        p.open(entry(item))
        p.check_detail(item)
        origin = page.locator(f'.mechanic-reading a[href="{entry(actor)}"]')
        expect(origin).to_have_count(1)
        origin.click()
        p.check_detail(actor)
        p.step = f"starting_gear.{item}.slots"
        slots = page.locator(f'.class-gear-grid a[href="{entry(item)}"]')
        expect(slots).to_have_count(2 if item == "er:weapon:7140000" else 1)
        slots.first.click()
        p.check_detail(item)
        expect(origin).to_be_visible()
    p.language("en")
    expect(page.locator(".mechanic-reading")).to_contain_text("Starting gear for")
    p.check(not any(path.endswith("/crafting") for path in p.requests), "unrelated_crafting_read")


def quest_region(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    for item, npc, stage in (
        ("er:goods:820", "er:npc:133100", "boggart:stage:s3"),
        ("er:goods:10168", "er:npc:122800", "latenna:stage:s4"),
    ):
        p.step = f"quest_region.{item}.clue"
        p.open(entry(item))
        p.check_detail(item)
        if item == "er:goods:10168":
            page.locator(".acquisition-filter select").select_option("quest_reward")
        anchor = "quest-stage-er:quest:" + stage
        href = entry(npc) + "?anchor=" + quote(anchor, safe="")
        card = page.locator(".acquisition-card").filter(has=page.locator(f'a[href="{href}"]'))
        expect(card).to_contain_text("地点待核实")
        expect(card).not_to_contain_text(re.compile("湖之利耶尼亚|Liurnia|任务奖励"))
        p.step = f"quest_region.{item}.stage"
        card.locator(f'a[href="{href}"]').click()
        p.check_detail(npc)
        current = current_stage(p, anchor)
        # These two disputed regions describe an earlier step and must not locate this reward.
        expect(current.get_by_role("heading", name="攻略关联地区", exact=True)).to_have_count(0)
        here = current.locator(".quest-itinerary__stop").filter(
            has=page.locator(".quest-itinerary__direction", has_text="本步"),
        )
        expect(here).to_have_count(1)
        expect(here.locator(f'a[href="{entry("er:place:62000")}"]')).to_have_count(0)
        expect(current.locator(f'.quest-step__content a[href="{entry("er:place:62000")}"]')).to_have_count(0)
        expect(current.locator(".quest-step__next")).to_contain_text("罗德尔外护城河" if item == "er:goods:820" else "离教废屋")
        block = current.locator(".questline-block").filter(
            has=page.get_by_role("heading", name="关联物品", exact=True),
        )
        block.locator(f'a[href="{entry(item)}"]').first.wait_for()
        page.go_back()
        p.check_detail(item)
        expect(card).to_be_visible()
        if item == "er:goods:10168":
            expect(page.locator(".acquisition-filter select")).to_have_value("quest_reward")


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
    rows = page.locator(".catalog-results li[data-article-id]")
    chips = page.locator(".automatic-condition-chips .filter-chip")
    p.step = "intent.named_weight"
    search_home(p, "大壶众武这件护符的共享重量数值是多少")
    expect(rows).to_have_count(1)
    expect(rows).to_have_attribute("data-article-id", "er:accessory:1032")
    expect(rows.locator(".catalog-result-hint")).to_contain_text("重量 1.5")
    expect(chips).to_contain_text("通用")
    p.viewport()
    p.step = "intent.legendary_sword"
    search_home(p, "哪件传奇剑的攻击确实带有火焰属性")
    expect(rows).to_have_count(1)
    expect(rows).to_have_attribute("data-article-id", "er:weapon:2140000")
    expect(chips).to_contain_text("基础火攻击力")
    p.viewport()
    p.step = "intent.undo_sword"
    chips.click()
    expect(rows.nth(1)).to_be_visible()
    expect(chips).to_have_count(0)
    page.go_back()
    expect(chips).to_contain_text("基础火攻击力")
    expect(rows).to_have_count(1)
    expect(rows).to_have_attribute("data-article-id", "er:weapon:2140000")
    p.step = "intent.described_spirit"
    direct_search(p, "哪种骨灰能召唤两只会投掷魔力壶的小恶魔？", "尖牙小恶魔的骨灰", "er:goods:203000")
    p.step = "intent.described_bank"
    direct_search(p, "艾奥尼亚沼泽的南岸是哪处？", "艾奥尼亚沼泽（南岸）", "er:place:640016")
    row = page.locator(".catalog-results li[data-article-id]").first
    for query, expected in (
        ("红琥珀链坠重量", "er:accessory:1000"),
        ("红琥珀链坠+2重量", "er:accessory:1002"),
        ("名刀月隐在哪里买", MOON),
    ):
        p.step = "intent.name." + expected
        search_home(p, query)
        expect(row).to_have_attribute("data-article-id", expected)
        expect(row.locator("a.result-link")).to_have_attribute("href", entry(expected))
        if expected == MOON:
            expect(page.locator(".question-notice")).to_contain_text("暂无可直达的获取记录")
        p.viewport()
    for query, anchor, expected in (
        ("黑刀在哪里", "section-acquisition", BLACK_KNIFE),
        ("名刀月隐在哪里", "section-acquisition", MOON),
        ("菈妮的追随者", "section-relations", None),
        ("菈妮支线", "section-questline", RANNI),
    ):
        p.step = "intent." + anchor
        search_home(p, query)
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
            if article == MOON:
                page.locator(EFFECTS + "[data-enchant=blocked]").wait_for(state="attached")
                page.locator(MATRIX).wait_for(state="attached")
                page.wait_for_function("""() => {
                    const heading = document.querySelector('#section-acquisition h2').getBoundingClientRect();
                    const nav = document.querySelector('.detail-directory').getBoundingClientRect();
                    return heading.top >= nav.bottom && heading.bottom <= innerHeight;
                }""")
                check_late_effects(p)
        elif anchor == "section-questline":
            first = section.locator('.questline-stage[id="quest-stage-er:quest:ranni:stage:s1"]')
            expect(first.locator(".questline-stage__heading")).to_contain_text("菈妮的麾下")
            expect(first.locator(".quest-step__body")).to_be_visible()
            section.locator(".questline-stages .quest-step__next").first.wait_for()
        else:
            section.locator(".relation-type").select_option("serves")
            person = section.locator(f'[data-graph-kind="node"][data-graph-id="{RANNI}"]')
            person.press("Enter")
            section.locator(f'.graph-selection [data-node-id="{RANNI}"]').wait_for()
            section.locator(".graph-selection [data-relation-id]").first.wait_for()
        p.viewport()
    check_search_controls(p)


def check_search_controls(p: Probe) -> None:
    """The document can fit while the library button covers navigation or the input collapses."""
    page = p.page
    p.step = "intent.large_controls"
    p.open("?dataset=eldenring&lang=en#/search?view=catalog")
    field = page.locator(".search-bar .search-query input")
    page.locator(".catalog-results li").first.wait_for()
    page.add_style_tag(content="html { font-size: 21px !important; }")
    p.viewport()
    p.check(field.evaluate("""input => {
        const style = getComputedStyle(input);
        const room = input.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        return room >= 6 * parseFloat(style.fontSize);
    }"""), "collapsed_query")
    p.check(page.evaluate("""() => {
        const boxes = [...document.querySelectorAll(
            '.site-header :is(.brand-mark,.brand-title,.nav-link,.dataset-picker__trigger,' +
            '.lang-toggle,.theme-toggle,.header-menu > summary)'
        )].filter(el => el.offsetWidth).map(el => el.getBoundingClientRect());
        return boxes.every((a, i) => boxes.slice(i + 1).every(b =>
            a.right <= b.left + 1 || b.right <= a.left + 1 ||
            a.bottom <= b.top + 1 || b.bottom <= a.top + 1));
    }"""), "overlapping_navigation")
    field.click()
    p.check(field.evaluate("input => input === document.activeElement"), "query_not_focusable")


def check_late_effects(p: Probe) -> None:
    """Keep the same reading position through reload and late growth of an earlier chapter."""
    page = p.page
    p.step = "intent.restore_acquisition"
    aligned = """() => {
        const pos = history.state?.reading;
        const current = document.querySelector("#section-acquisition");
        return pos?.section === "section-acquisition" && current &&
            Math.abs(current.getBoundingClientRect().top - pos.offset) < 2 && Math.abs(pos.y - scrollY) < 2;
    }"""
    page.locator("#section-acquisition .acquisition-map-link").wait_for()
    page.wait_for_function(aligned)
    heading = page.locator("#section-acquisition h2").first
    top = heading.evaluate("node => node.getBoundingClientRect().top")
    page.add_init_script("""if (location.hash.includes('anchor=section-acquisition')) {
        const original = window.fetch;
        window.fetch = async (...args) => {
            const response = await original(...args);
            if (String(args[0]?.url || args[0]).includes('/weapon-effects?')) {
                await new Promise(resolve => window.releaseEffects = resolve);
            }
            return response;
        };
    }""")
    page.reload(wait_until="domcontentloaded")
    p.step = "intent.delayed_effects"
    page.wait_for_function("!!window.releaseEffects")
    page.locator(MATRIX).wait_for(state="attached")
    # Deliberately exceed the old 1.2 s focus timeout before delivering the real response.
    page.evaluate("() => new Promise(resolve => setTimeout(() => { window.releaseEffects(); resolve(); }, 1500))")
    page.locator(EFFECTS + "[data-enchant=blocked]").wait_for(state="attached")
    page.locator("#section-acquisition .acquisition-map-link").wait_for()
    p.step = "intent.restored_heading"
    page.wait_for_function(aligned)
    page.wait_for_function("""top => {
        const y = document.querySelector('#section-acquisition h2').getBoundingClientRect().top;
        return Math.abs(y - top) <= 3 && history.state?.reading?.section === 'section-acquisition';
    }""", arg=top)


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
        expect(current).to_have_attribute("aria-current", "step")
        current.locator(".quest-step__body > .quest-step__content").wait_for()
        p.viewport()
        p.step = f"quest_steps.return_{order}"
        page.locator(".entry-back").click()
        expect(link).to_have_attribute("href", href)
        expect(link).to_be_focused()
        p.check(urlsplit(page.url).fragment == origin, "search_query_lost")
        p.viewport()


def guide_mentions(p: Probe) -> None:
    from playwright.sync_api import expect

    owner = "reforged-guide"
    source = "er:material:reforged-guide-altus-bloom"
    target = "er:material:reforged-guide-fragrant-amalgam"
    page = p.page
    p.step = "guide_mentions.start"
    p.open("?dataset=" + owner + entry(source))
    p.check_detail(source, owner)
    for language, literal in (("zh", "芳香混合物"), ("en", "Fragrant Amalgam")):
        p.step = "guide_mentions.link_" + language
        if language == "en":
            p.language(language)
        link = page.locator(f'.detail-description a.reading-mention[href="{entry(target)}"]')
        expect(link).to_have_text(literal)
        link.click()
        p.check_detail(target, owner)
        p.step = "guide_mentions.return_" + language
        page.go_back()
        p.check_detail(source, owner)
        expect(link).to_be_focused()
        expect(link).to_be_in_viewport()
        link.click()
        p.check_detail(target, owner)
        p.step = "guide_mentions.reverse_" + language
        incoming = page.locator(f'.reading-mentions ul a[href^="{entry(source)}?"]')
        expect(incoming).to_be_visible()
        incoming.click()
        p.check_detail(source, owner)
        expect(link).to_have_attribute("aria-current", "location")
        expect(link).to_have_text(literal)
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

    def timeline(actor: str) -> list[dict]:
        path = f"/v1/entries/{actor}/detail"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
            p.open(entry(actor))
        p.check_detail(actor)
        p.expand("#section-questline")
        rows = [s["data"] for s in response.value.json()["sections"] if s["kind"] == "questline"]
        p.check(len(rows) == 1 and bool(rows[0]["stages"]), "missing_steps")
        expected = sorted("quest-stage-" + step["stage_id"] for step in rows[0]["stages"])
        visible = page.locator(".questline-stages > .questline-stage")
        p.check(visible.evaluate_all("nodes => nodes.map(n => n.id).sort()") == expected, "missing_stops")
        expect(page.locator(".quest-flow, .questline-directory")).to_have_count(0)
        return rows[0]["stages"]

    p.step = "flow.millicent"
    stages = timeline(MILLICENT)
    source = [step for step in stages if "quest-stage-" + step["stage_id"] == MILLICENT_CHOICE]
    p.check(len(source) == 1, "wrong_decision")
    expected_targets = ["quest-stage-" + e["to_stage_id"] for e in source[0]["transitions"] if e["transition_type"] == "exclusive"]
    flow = page.locator(".quest-reading")
    decision = flow.locator(f'.quest-decisions-nav [data-quest-anchor="{MILLICENT_CHOICE}"]')
    decision.click()
    inspector = current_stage(p, MILLICENT_CHOICE)
    expect(inspector.locator(".quest-step__risk .entry-topic-link")).to_have_text("分支对照")
    choices = inspector.locator('.quest-branch[data-kind="exclusive"]')
    expect(choices).to_have_count(2)
    expect(choices.locator(".quest-consequence")).to_have_count(2)
    routes = choices.locator("a[data-quest-anchor]")
    targets = routes.evaluate_all("items => items.map(a => a.dataset.questAnchor)")
    stops = inspector.locator(".quest-itinerary")
    stops.locator("summary").click()
    expect(stops).to_have_attribute("open", "")
    branches = stops.locator(".quest-itinerary__direction").filter(has_text="分支").locator("a[data-quest-anchor]")
    expect(branches).to_have_count(2)
    actual = branches.evaluate_all("items => items.map(a => a.dataset.questAnchor)")
    p.check(targets == [MILLICENT_CHOICE[:-1] + str(i) for i in (7, 8)] and targets == actual == expected_targets, "choice_mismatch")
    buttons = choices.locator("button.quest-route-pick")
    expect(buttons).to_have_count(2)
    for index, target in enumerate(targets):
        p.step = "flow.follow_choice"
        select = buttons.nth(index)
        expect(select).to_have_text("改选" if index else "选这条")
        select.click()
        expect(select).to_have_attribute("aria-pressed", "true")
        expect(buttons.nth(1 - index)).to_have_attribute("aria-pressed", "false")
        expect(choices.locator("[aria-pressed=true]")).to_have_count(1)
        expect(choices.nth(index)).to_have_attribute("data-route-selected", "")
        expect(page.locator(".quest-resume")).to_have_attribute("data-quest-anchor", target)
        routes.nth(index).click()
        selected = current_stage(p, target)
        expect(selected).to_have_class(re.compile(r"\bquestline-stage--branch\b"))
        expect(selected).to_have_attribute("data-quest-route", "chosen")
        p.check(parse_qs(urlsplit(page.url).fragment.split("?")[-1]).get("anchor") == [target], "wrong_jump")
        selected.locator(f'a.quest-origin[data-quest-anchor="{MILLICENT_CHOICE}"]').click()
        current_stage(p, MILLICENT_CHOICE)
    expect(buttons.last).to_have_text("撤回")
    buttons.last.click()
    expect(choices.locator("[aria-pressed=true]")).to_have_count(0)
    expect(flow.locator(".quest-done input:checked")).to_have_count(0)
    p.viewport()

    p.step = "flow.alexander"
    timeline(ALEXANDER)
    route = flow.locator(".questline-stages > .questline-stage")
    expect(route).to_have_count(9)
    expected = [ALEXANDER_STAGE[:-1] + str(i) for i in (*range(1, 9), 99)]
    p.check(route.evaluate_all("nodes => nodes.map(n => n.id)") == expected, "missing_steps")
    panels = flow.locator(".quest-itinerary")
    expect(panels).to_have_count(8)
    p.check(panels.evaluate_all("nodes => nodes.map(n => n.closest('.questline-stage').id)") == expected[:-1],
            "missing_stops")
    expect(route.last.locator(".quest-step__separate")).to_have_text("补充")
    destination = flow.locator(f'.questline-stage[id="{ALEXANDER_STAGE}"]')
    previous = route.nth(6).locator(".quest-itinerary")
    previous.locator("summary").click()
    previous.locator(f'a[data-quest-anchor="{ALEXANDER_STAGE}"]').click()
    current_stage(p, ALEXANDER_STAGE)
    itinerary = destination.locator("details.quest-itinerary")
    itinerary.locator("summary").click()
    expect(itinerary).to_have_attribute("open", "")
    content = destination.locator(".quest-step__content")
    content.locator(f'a[href="{entry(ALEXANDER_REWARD)}"]').wait_for()
    p.step = "flow.place_return"
    place = itinerary.locator(".quest-itinerary__stop").filter(
        has=page.locator(".quest-itinerary__direction", has_text="本步"),
    ).locator("a.questline-link")
    expect(place).to_have_count(1)
    location = place.evaluate("a => a.hash")
    location_label = destination.locator(f'.quest-step__content a[href="{location}"]').first
    expect(location_label).to_have_text(place.inner_text())
    expect(location_label).to_have_attribute("href", entry("er:place:13000"))
    requested = unquote(location).removeprefix("#/entry/")
    with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == f"/v1/entries/{requested}/detail") as response:
        place.click()
    p.check_detail(response.value.json()["entry"]["entity_id"], requested=requested)
    page.go_back()
    p.check_detail(ALEXANDER)
    expect(itinerary).to_have_js_property("open", True)
    expect(place).to_be_focused()
    expect(destination).to_have_attribute("aria-current", "step")
    itinerary.locator(f'a[data-quest-anchor="{expected[6]}"]').click()
    current_stage(p, expected[6])
    if not previous.evaluate("e => e.open"):
        previous.locator("summary").click()
    previous.locator(f'a[data-quest-anchor="{ALEXANDER_STAGE}"]').click()
    current_stage(p, ALEXANDER_STAGE)
    destination.locator(".quest-resume-here").click()
    page.locator(".quest-resume").click()
    current_stage(p, ALEXANDER_STAGE)
    p.viewport()
    p.step = "flow.language"
    p.language("en")
    p.expand("#section-questline")
    expect(destination.get_by_role("heading", name="Guide region", exact=True)).to_be_visible()
    expect(destination.get_by_role("heading", name="Related items", exact=True)).to_be_visible()
    expect(location_label).to_have_attribute("href", location)
    expect(location_label).to_have_text("Crumbling Farum Azula")
    expect(content.locator(f'a[href="{entry(ALEXANDER_REWARD)}"]')).to_have_text("Shard of Alexander")
    expect(destination.locator(".quest-step__index")).to_have_text("8")
    expect(page.locator(".quest-resume")).to_have_attribute("data-quest-anchor", ALEXANDER_STAGE)
    p.viewport()


def quest_reading(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "quest_reading.view"
    p.open(entry(ALEXANDER))
    p.check_detail(ALEXANDER)
    p.expand("#section-questline")
    target = page.locator(f'.questline-stage[id="{ALEXANDER_STAGE}"]')
    target.locator(".quest-resume-here").click()
    page.locator(".quest-resume").click()
    expect(target).to_be_focused()
    panel = target.locator(".quest-itinerary")
    stops = panel.locator("summary")
    stops.click()
    expect(stops).to_be_focused()
    expect(panel).to_have_js_property("open", True)
    page.locator('.site-nav a[href$="#/saved"]').first.click()
    page.locator(".saved-library").wait_for()
    page.go_back()
    p.check_detail(ALEXANDER)
    expect(stops).to_be_focused()
    expect(panel).to_have_js_property("open", True)
    expect(page.locator(".questline-stage--current")).to_have_attribute("id", ALEXANDER_STAGE)
    expect(target).to_have_attribute("aria-current", "step")
    p.step = "quest_reading.body"
    target.locator(".quest-itinerary a[data-quest-anchor]").first.click()
    previous = current_stage(p, ALEXANDER_STAGE[:-1] + "7")
    previous.locator(".quest-itinerary > summary").click()
    previous.locator(f'.quest-itinerary [data-quest-anchor="{ALEXANDER_STAGE}"]').click()
    current_stage(p, ALEXANDER_STAGE)
    body = page.locator(".questline-stage--current .quest-step__content a.questline-link").first
    body.evaluate('a => a.scrollIntoView({block:"center", behavior:"instant"})')
    link_id = body.get_attribute("id")
    top = body.evaluate("a => a.getBoundingClientRect().top")
    body.click()
    page.locator(".quest-return").click()
    p.step = "quest_reading.return"
    p.check_detail(ALEXANDER)
    expect(body).to_be_focused()
    p.check(body.get_attribute("id") == link_id, "quest_wrong_link")
    p.check(body.evaluate("""(a, top) => {
        const r = a.getBoundingClientRect();
        return Math.abs(r.top - top) <= 2 && a.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
    }""", top), "quest_link_obscured")
    p.viewport()


def check_article_tools(p: Probe, count: int) -> None:
    from playwright.sync_api import expect

    heading = p.page.locator(".entry-heading .entry-actions")
    more = heading.locator("button.entry-more")
    tools = heading.locator(".entry-tools")
    trigger = heading.locator(":scope > .same-name-trigger")
    expect(trigger).to_be_visible()
    expect(trigger).to_have_text("跨库并读")
    expect(more).to_have_text("更多")
    expect(more).to_have_attribute("aria-expanded", "false")
    expect(tools).to_have_js_property("hidden", True)
    more.click()
    expect(more).to_have_attribute("aria-expanded", "true")
    expect(tools).to_have_js_property("hidden", False)
    expect(tools.locator(".compare-toggle")).to_be_visible()
    expect(tools.locator(".entry-share button")).to_be_visible()
    expect(trigger).to_be_visible()
    if count == 3:
        expect(tools.locator(".icon-trigger")).to_be_visible()
    p.check(heading.locator(":scope > .same-name-trigger").count() == 1, "wrong_lookup_count")
    p.check(tools.evaluate("""(node, count) => {
        const items = [...node.querySelectorAll(':scope > button, :scope > .save-control > button')];
        const boxes = items.map(item => item.getBoundingClientRect());
        const first = boxes[0];
        const columns = count;
        return items.length === count && first.width > 0 && first.height >= 36 &&
            Math.abs(first.width * count - node.getBoundingClientRect().width) < 1 &&
            Math.abs(first.left - node.parentElement.getBoundingClientRect().left) < 1 &&
            boxes.every((box, i) => Math.abs(box.width - first.width) < 1 &&
                Math.abs(box.height - first.height) < 1 &&
                Math.abs(box.left - first.left - i % columns * first.width) < 1 &&
                Math.abs(box.top - first.top - Math.floor(i / columns) * first.height) < 1 &&
                !parseFloat(getComputedStyle(items[i]).borderTopWidth));
    }""", count), "misaligned_article_tools")
    p.viewport()
    tools.locator(".entry-share button").press("Escape")
    expect(more).to_have_attribute("aria-expanded", "false")
    expect(tools).to_have_js_property("hidden", True)
    expect(more).to_be_focused()


def world_reading(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    page.add_init_script("""{
        const read = window.fetch;
        window.fetch = async (...args) => {
            const reply = await read(...args);
            const path = decodeURIComponent(new URL(args[0]?.url || args[0], location.href).pathname);
            if (path === window.holdReadingPath) {
                delete window.holdReadingPath;
                await new Promise(resolve => window.resumeReading = resolve);
            }
            return reply;
        };
    }""")
    p.step = "world.more"
    p.open(entry(MOON))
    p.check_detail(MOON)
    origin = page.url
    check_article_tools(p, 3)
    heading = page.locator(".entry-heading .entry-actions")
    more = heading.locator("button.entry-more")
    tools = heading.locator(".entry-tools")
    trigger = heading.locator(":scope > .same-name-trigger")
    p.step = "world.replacement"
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
    if p.width < 960:
        page.go_back()
        expect(dialog).to_have_count(0)
        expect(trigger).to_be_focused()
        p.check(page.url == origin, "back_skipped_article")
        page.go_forward()
        expect(dialog).to_be_visible()
        expect(target.locator(".world-reading__open")).to_be_visible()
    dialog.locator(".same-name-lookup__heading button").click()
    expect(dialog).to_have_count(0)
    page.wait_for_function("!history.state?.lookupFor")
    expect(more).to_have_attribute("aria-expanded", "false")
    expect(tools).to_be_hidden()
    expect(trigger).to_be_focused()
    p.check(page.url == origin, "reading_origin_lost")
    p.check_detail(MOON)
    p.step = "world.follow_header"
    trigger.click()
    target.locator(".world-reading__open").click()
    titles.nth(1).click()
    p.check_detail(REPLACEMENT, GUIDE)
    expect(page.locator(".entry-back")).to_contain_text("返回并读")
    page.evaluate("path => window.holdReadingPath = path", f"/datasets/{GUIDE}/v1/entries/{REPLACEMENT}/detail")
    page.go_back()
    p.check_detail(MOON)
    page.wait_for_function("!!window.resumeReading")
    expect(more).to_have_attribute("aria-expanded", "false")
    expect(tools).to_be_hidden()
    expect(trigger).to_be_focused()
    expect(dialog).to_have_count(0)
    p.check(page.url == origin, "reading_header_origin_lost")
    p.step = "world.reverified"
    page.evaluate("window.resumeReading()")
    expect(dialog).to_be_visible()
    expect(titles.nth(1)).to_be_focused()
    expect(titles.nth(1)).to_be_in_viewport()
    page.go_forward()
    p.check_detail(REPLACEMENT, GUIDE)
    expect(page.locator(".entry-back")).to_contain_text("返回并读")
    page.go_back()
    p.check_detail(MOON)
    expect(titles.nth(1)).to_be_focused()
    expect(titles.nth(1)).to_be_in_viewport()
    dialog.locator(".same-name-lookup__heading button").click()
    expect(dialog).to_have_count(0)
    page.wait_for_function("!history.state?.lookupFor")
    expect(trigger).to_be_focused()
    p.check(page.url == origin, "reading_second_return_lost")


def switch_changes(p: Probe) -> None:
    """Hold or withdraw a real destination's permission or replacement evidence in one tab."""
    from playwright.sync_api import expect

    page = p.page
    page.add_init_script("""const read = window.fetch;
        window.fetch = async (...args) => {
            const result = await read(...args);
            const path = decodeURIComponent(new URL(args[0]?.url || args[0], location.href).pathname);
            if (!path.endsWith('/onimusha-guide/v1/entries/er:weapon:onimusha-guide-buraitou/detail')) return result;
            if (window.switchMode === 'hold') {
                await new Promise(resolve => window.resumeSwitch = resolve);
                return result;
            }
            if (window.switchMode === 'denied') return new Response(null, {status: 403});
            if (window.switchMode === 'withdrawn' || window.switchMode === 'stale') {
                const data = await result.json();
                if (window.switchMode === 'withdrawn') delete data.replacements;
                else for (const link of data.replacements) link.version = 'guide-2000-01-01';
                return Response.json(data);
            }
            return result;
        };""")
    p.open("?dataset=eldenring" + entry(MOON) + "?context=shared&upgrade=9")
    p.check_detail(MOON)
    upgrade = p.workshop().locator(UPGRADE)
    expect(upgrade).to_have_value("9")
    origin = page.url

    def select(target: str) -> None:
        page.locator(".dataset-picker__trigger").click()
        page.locator(".dataset-picker__single select").select_option(target)
        page.locator(".dataset-picker__apply").click()

    p.step = "switch_changes.pending"
    page.evaluate("window.switchMode = 'hold'")
    select(GUIDE)
    candidate = page.locator(".entry-switch__candidate")
    candidate.click()
    page.wait_for_function("!!window.resumeSwitch")
    select("convergence")
    status = page.locator(".entry-switch__status")
    expect(status).to_contain_text("暂无可靠的对应词条")
    page.evaluate("window.resumeSwitch()")
    page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    expect(status).to_contain_text("暂无可靠的对应词条")
    p.check(page.url == origin, "late_switch_moved_reader")
    expect(upgrade).to_have_value("9")
    page.keyboard.press("Escape")
    expect(page.locator(".dataset-picker__trigger")).to_be_focused()
    select(GUIDE)
    for mode in ("denied", "withdrawn", "stale"):
        p.step = "switch_changes." + mode
        page.evaluate("mode => window.switchMode = mode", mode)
        candidate.click()
        expect(status).to_contain_text("暂时无法核对")
        p.check(page.url == origin, "unverified_switch_moved_reader")
        expect(upgrade).to_have_value("9")
        candidate = page.locator(".entry-switch__actions .button--quiet").first
        expect(candidate).to_have_text("重试")
        expect(candidate).to_be_focused()
        p.viewport()
    p.step = "switch_changes.recovered"
    page.evaluate("window.switchMode = null")
    candidate.click()
    p.check_detail(REPLACEMENT, GUIDE)
    page.go_back()
    p.check_detail(MOON)
    expect(upgrade).to_have_value("9")
    p.check(page.url == origin, "switch_retry_history")


def replacement_comparison(p: Probe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "replacement.initial"
    p.open(entry(MOON) + "?context=shared&affinity=standard&upgrade=8")
    p.check_detail(MOON)
    workshop = p.workshop()
    upgrade = workshop.locator(UPGRADE)
    expect(upgrade).to_have_value("8")
    link = page.locator(f'.entry-replacement__compare[href*="{GUIDE}"]')
    expect(link).to_have_attribute("href", re.compile(r"[?&]l_upgrade=8(?:&|$)"))
    p.step = "replacement.change_level"
    upgrade.fill("6")
    upgrade.press("Escape")
    expect(upgrade).to_have_value("8")
    expect(link).to_have_attribute("href", re.compile(r"[?&]l_upgrade=8(?:&|$)"))
    upgrade.press("ArrowUp")
    expect(upgrade).to_have_value("9")
    expect(link).to_have_attribute("href", re.compile(r"[?&]l_upgrade=9(?:&|$)"))
    expect(workshop.locator(":scope > summary strong")).to_have_text("普通 +9")
    expect(link).to_be_hidden()
    page.locator(".entry-actions .entry-more").click()
    expect(link).to_be_visible()
    link.click()
    p.step = "replacement.comparison"
    left = page.locator('.compare-slot-card[data-compare-side="left"]')
    expect(left.locator(".compare-slot-context")).to_contain_text("+9")
    expect(page.locator(".compare-slot-problem")).to_have_count(0)
    slots = parse_qs(urlsplit(page.url).fragment.partition("?")[2])
    expected = {"l": MOON, "l_ds": "eldenring", "l_upgrade": "9", "l_affinity": "standard", "l_context": "shared",
                "r": REPLACEMENT, "r_ds": GUIDE}
    p.check(all(slots.get(key) == [value] for key, value in expected.items()), "wrong_source_configuration")
    p.check(not any(f"r_{field}" in slots for field in ("upgrade", "affinity", "context")), "copied_mod_configuration")
    p.viewport()
    p.step = "replacement.return"
    page.go_back()
    p.check_detail(MOON)
    expect(upgrade).to_have_value("9")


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
    p.step = "peers.return"
    link = page.locator(".weapon-peers__read").filter(has_text="铁陨石刀")
    member = unquote(link.evaluate("el => el.hash")).removeprefix("#/entry/").partition("?")[0]
    top = _center_link(link)
    link.click()
    p.check_detail(member)
    page.go_back()
    p.check_detail(MOON)
    _check_link_return(p, link, top)


def boss(p: Probe) -> None:
    from playwright.sync_api import expect

    p.step = "boss.more"
    page = p.page
    path = f"/v1/entries/{MALENIA}/detail"
    with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as detail:
        p.open(entry(MALENIA))
    p.check_detail(MALENIA)
    records = {
        row["phase"]: row["encounter"] for part in detail.value.json()["sections"]
        if (part.get("data") or {}).get("projection_version") == "p10-enemy-v1"
        for row in part["data"]["stats"]
    }
    check_article_tools(p, 2)
    p.step = "boss.phases"
    control = page.locator(".enemy-control select").first
    current = page.locator(".enemy-current-phase")

    def inspect_phase() -> list[str]:
        title = control.evaluate("s => s.selectedOptions[0].text")
        index = int(control.input_value())
        labels = (("第一阶段 · 米凯拉的锋刃", "第二阶段 · 腐败女神"), ("Phase 1 · Blade of Miquella", "Phase 2 · Goddess of Rot"))
        english = page.locator("html").get_attribute("lang") == "en"
        label = labels[english][index]
        proof = records[("blade_of_miquella", "goddess_of_rot")[index]]
        p.check(title == label, "wrong_phase_option")
        expect(page.locator(".enemy-binding strong")).to_have_text(proof["name_en" if english else "name_zh"])
        expect(current).to_have_text(label)
        expect(page.locator(".enemy-scope")).to_contain_text(label)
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
    expect(current).to_have_text("第一阶段 · 米凯拉的锋刃")
    baseline = phase.evaluate("s => s.selectedOptions[0].text")
    p.check(baseline == current.inner_text(), "wrong_baseline_phase")
    expect(page.locator(".enemy-binding strong")).to_have_text("“米凯拉的锋刃”玛莲妮亚")
    values = stats.all_inner_texts()
    p.check(bool(values), "missing_boss_stats")
    pin.click()
    expect(pin).to_have_attribute("aria-disabled", "true")
    expect(page.locator(".enemy-pin-state")).to_contain_text(baseline)
    p.step = "boss_pin.compare"
    phase.select_option(index=1)
    other = phase.evaluate("s => s.selectedOptions[0].text")
    p.check(other != baseline, "phase_unchanged")
    p.check(other == "第二阶段 · 腐败女神", "wrong_current_phase")
    expect(page.locator(".enemy-comparison__baseline + p")).to_contain_text("“米凯拉的锋刃”玛莲妮亚")
    expect(page.locator(".enemy-comparison__current + p")).to_contain_text("“腐败女神”玛莲妮亚")
    expect(page.locator(".enemy-comparison__baseline")).to_contain_text(baseline)
    expect(page.locator(".enemy-comparison__current")).to_contain_text(other)
    expect(page.locator('tr[data-metric] td[data-side="baseline"]')).to_have_text(values)
    compared = page.locator('tr[data-metric] td[data-side="current"]').all_inner_texts()
    p.check(len(compared) == len(values), "incomplete_current_stats")
    p.viewport()
    p.step = "boss_pin.return"
    phase.focus()
    page.locator(".brand").click()
    page.locator(".wiki-home").wait_for()
    page.go_back()
    expect(phase).to_have_value("1")
    expect(page.locator('tr[data-metric] td[data-side="baseline"]')).to_have_text(values)
    expect(page.locator('tr[data-metric] td[data-side="current"]')).to_have_text(compared)
    p.step = "boss_pin.language"
    p.language("en")
    expect(page.locator("tr[data-metric]")).to_have_count(17)
    p.language("zh-CN")
    expect(page.locator('tr[data-metric] td[data-side="baseline"]')).to_have_text(values)
    expect(page.locator('tr[data-metric] td[data-side="current"]')).to_have_text(compared)
    p.step = "boss_pin.unpin"
    clear.click()
    expect(pin).to_be_focused()
    expect(clear).to_be_hidden()
    expect(phase.locator("option:checked")).to_have_text(other)
    expect(current).to_have_text("第二阶段 · 腐败女神")
    expect(stats).to_have_text(compared)
    p.language("en")
    expect(current).to_be_visible()
    expect(page.locator(".enemy-comparison")).to_have_count(0)
    expect(clear).to_be_hidden()
    p.viewport()


SCENARIOS = {
    "header_alignment": header_alignment,
    "reading_flow": reading_flow, "compare_reading": compare_reading,
    "switch": home_and_switch, "reader": reader, "matrix": matrix, "limits": limits,
    "places": places, "acquisition": acquisition, "star": star, "quest": quest, "boss": boss,
    "convergence": convergence, "provided": provided, "quest_reward": quest_reward, "map_filters": map_filters,
    "remembrances": remembrances, "quest_choices": quest_choices, "collections": collections,
    "intents": search_intents, "mentions": mentions, "guide_mentions": guide_mentions, "quest_flow": quest_flow,
    "world": world_reading, "peers": weapon_peers, "grace": grace,
    "quest_steps": quest_steps, "boss_pin": boss_pin,
    "quest_places": quest_places, "enchantment": enchantment,
    "shield_matrix": shield_matrix, "visible_regions": visible_regions, "quest_mentions": quest_mentions,
    "original_atlas": original_atlas, "atlas_gestures": atlas_gestures, "atlas_navigation": atlas_navigation,
    "map_loot": map_loot, "map_wording": map_wording, "atlas_expanded": atlas_expanded,
    "map_sources": map_sources, "shop_offers": shop_offers,
    "replacement": replacement_comparison, "switch_changes": switch_changes, "late_reward": late_reward,
    "linked_relation": linked_relation, "place_variants": place_variants,
    "lookup_pairs": lookup_pairs, "mechanic_items": mechanic_items, "quest_region": quest_region,
    "starting_gear": starting_gear, "grant_methods": grant_methods, "shop_menus": shop_menus,
    "weak_result_return": weak_result_return, "matrix_reading": matrix_reading, "quest_reading": quest_reading,
    "named_variants": named_variants, "icon_library_selection": icon_library_selection, "saved_reading": saved_reading,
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
