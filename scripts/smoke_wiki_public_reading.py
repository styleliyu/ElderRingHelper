"""Check one loopback public Wiki reader. The default port is 8957.

    uv run --no-project --offline --with playwright python -B scripts/smoke_wiki_public_reading.py

Use --case to repeat one path, for example guide_reading or mechanic_items.
No service startup, shared browser, installation, feedback or report files.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING
from urllib.parse import quote, unquote, urlencode, urlsplit

if __package__:
    from . import smoke_wiki_browser as smoke
else:
    import smoke_wiki_browser as smoke

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Locator, Route


PORT = 8957
PORTS = (PORT, 8971, 8972, 8973)
READING = "/v1/reading/collections"
ARMAMENTS = "#/topic/collections?set=legendary-armaments"
MARAIS = "er:weapon:3150000"
ALABASTER = "er:weapon:3070000"
BLOODHOUND = "er:weapon:8030000"
SWORD_OF_NIGHT = "er:weapon:9500000"
GRAFTED = "er:weapon:4100000"
HILDE = "er:goods:2203000"
QUEELIGN = "er:npc:141300"
QUEELIGN_ASHES = "er:goods:2218000"
BLAIDD = "er:npc:121600"
DRAGONCLAW = "er:goods:7060"
FACETS = {
    "acquisition_types": ("boss_reward", "首领奖励", "Boss Reward"),
    "regions": ("Caelid", "盖利德", "Caelid"),
}
NAMES = {
    smoke.MOON: ("名刀月隐", "Moonveil"),
    smoke.RANNI: ("魔女菈妮", "Ranni the Witch"),
    BLAIDD: ("“半狼”布莱泽", "Blaidd the Half-Wolf"),
}
INTERNAL_TEXT = re.compile(
    r"证据|命中通道|匹配字段|检索分数|查询计划|调试|诊断|向量|索引|候选池|"
    r"\b(?:er|rel|acq)(?::|%3a)[a-z0-9]|[a-z][a-z0-9]*_[a-z0-9_]+|/(?:v1|datasets)/|"
    r"\b(?:evidence|diagnostics?|score|build|traceback|sqlite|bm25|fts5?|embedding|rerank|"
    r"source refs?|hit channels?|matched fields?|query plan|local-full)\b",
    re.IGNORECASE,
)


def allowed(url: str, method: str, port: int = PORT) -> bool:
    if port not in PORTS or not smoke.allowed(url, method, port):
        return False
    address = urlsplit(url)
    path = unquote(address.path)
    if method == "POST":
        if path == "/v1/search":
            return address.query == "view=player"
        return path in {"/v1/catalog", "/v1/entries/summary", "/v1/entry-suggestions"}
    if ".." in path.split("/") or "\\" in path:
        return False
    return (path.startswith(("/ui/", "/media/entry-images/"))
            or path in {"/v1/datasets", "/v1/health", "/v1/diagnostics", READING}
            or re.fullmatch(r"/v1/entries/er:weapon:[0-9]+/(?:detail|crafting)", path) is not None)


class PublicProbe(smoke.Probe):
    pending_reads: frozenset[str] = frozenset()
    guide_prefix: str = ""

    def select_guide(self, dataset: str, article: str) -> None:
        self.check((dataset, article) in GUIDE_SAMPLES, "unexpected_guide")
        self.guide_prefix = f"http://127.0.0.1:{self.port}/datasets/{dataset}/v1/"
        self.pending_reads = frozenset({self.guide_prefix + "entries/" + quote(article, safe="") + "/detail"})

    def select_character(self, article: str) -> None:
        self.check(article in (smoke.RANNI, BLAIDD), "unexpected_character")
        self._select_detail(article)

    def select_hilde(self) -> None:
        self._select_detail(HILDE)

    def select_dragonclaw(self) -> None:
        self._select_detail(DRAGONCLAW)

    def select_mechanic_item(self, article: str) -> None:
        self.check(any(article in pairs or article in pairs.values() for pairs in (
            smoke.MECHANIC_ITEMS, smoke.CLASS_ITEMS,
        )), "unexpected_mechanic")
        self._select_detail(article)

    def _select_detail(self, article: str) -> None:
        base = f"http://127.0.0.1:{self.port}/v1/entries/{quote(article, safe='')}"
        self.pending_reads = frozenset({base + "/detail"})

    def intercept(self, route: Route) -> None:
        request = route.request
        if request.method == "GET" and request.url in self.pending_reads:
            self.pending_reads -= {request.url}
        elif self.guide_prefix and (request.method, request.url) in {
            ("GET", self.guide_prefix + "diagnostics"), ("GET", self.guide_prefix + "health"),
            ("POST", self.guide_prefix + "entries/summary"),
        }:
            pass
        elif not allowed(request.url, request.method, self.port):
            self.errors["blocked"] += 1
            route.abort()
            return
        super().intercept(route)

    def home(self) -> None:
        self.step = "public.registry"
        with self.page.expect_response(lambda r: urlsplit(r.url).path == "/v1/datasets") as response:
            self.open()
        data = response.value.json()
        rows = data.get("datasets", [])
        available = {row["id"]: row for row in rows if row.get("available") is True}
        self.check(data.get("default") == "eldenring" and len(available) == 10, "wrong_registry")
        caps = available.get("eldenring", {}).get("capabilities", {})
        self.check(caps.get("reading_collections") is True and caps.get("wiki_topics") is False,
                   "not_public_reading")
        self.step = "public.home"
        self.page.locator('.wiki-home__line a[href*="#/topic/collections"]').wait_for()
        self.check(self.requests[READING] > 0, "missing_public_collections")
        self.viewport()


def public_articles(data: dict, required: str) -> set[str]:
    """Check the player projection, including secondary hits, before following any results."""
    if data.get("status") != "ok" or {"query_plan", "diagnostics", "request"} & data.keys():
        raise smoke.CheckFailed("wrong_player_projection")
    strong = [row for group in data["groups"] for row in group["results"]]
    if not any((row.get("article_entity_id") or row["entity_id"]) == required for row in strong):
        raise smoke.CheckFailed("missing_public_result")
    articles = set()
    for row in [*strong, *data["weak_results"]]:
        if any(row.get(key) for key in ("intent_section", "intent_relation", "intent_quest_stage")):
            raise smoke.CheckFailed("unsupported_chapter")
        if {"evidence", "source_refs", "preview", "matched_fields", "structured_fact", "score"} & row.keys():
            raise smoke.CheckFailed("private_result_fields")
        articles.add(row.get("article_entity_id") or row["entity_id"])
    return articles


def check_result_cards(cards: list[dict], articles: set[str], text: str) -> None:
    if len(cards) != len(articles) or {card["id"] for card in cards} != articles:
        raise smoke.CheckFailed("wrong_public_cards")
    for card in cards:
        if card["links"] != [smoke.entry(card["id"])]:
            raise smoke.CheckFailed("not_plain_article")
        if card["extra"]:
            raise smoke.CheckFailed("unexpected_result_content")
    if INTERNAL_TEXT.search(text):
        raise smoke.CheckFailed("private_result_text")


def check_results(p: PublicProbe, query: str, articles: set[str], english: bool) -> None:
    from playwright.sync_api import expect

    page = p.page
    results = page.locator(".search-results")
    expect(page.locator('.search-workspace input[name="query"]')).to_have_value(query)
    expect(results.locator(".results-header h2")).to_have_text("Search Results" if english else "搜索结果")
    rows = results.locator(".catalog-results > li")
    expect(rows).to_have_count(len(articles))
    expect(results.locator(
        ".result-intent-section, .result-evidence, .evidence-list, .result-preview, .catalog-result-context, "
        ".catalog-result-hint, .catalog-summary, .catalog-facts, [data-relation-id], [data-acquisition-id], "
        "a[href*='anchor='], a[href*='relation='], a[href*='record=']"
    )).to_have_count(0)
    cards = rows.evaluate_all("""rows => rows.map(row => {
        const copy = row.cloneNode(true);
        copy.querySelectorAll('.result-link, .result-name-en, .catalog-result-type, .catalog-controls, .entry-thumbnail')
            .forEach(el => el.remove());
        return {id: row.dataset.articleId, extra: Boolean(copy.textContent.trim()),
                links: [...row.querySelectorAll('a')].map(a => a.getAttribute('href'))};
    })""")
    labels = results.evaluate("""root => [...root.querySelectorAll('[aria-label],[title],[alt]')]
        .flatMap(el => [el.getAttribute('aria-label'), el.title, el.alt]).filter(Boolean)""")
    check_result_cards(cards, articles, "\n".join([results.inner_text(), *labels]))
    p.viewport()


def read_result(p: PublicProbe, article: str, english: bool) -> None:
    from playwright.sync_api import expect

    page = p.page
    name = NAMES[article][english]
    link = page.locator(f'.catalog-results li[data-article-id="{article}"] a.result-link')
    expect(link).to_have_text(name)
    expect(link).to_have_attribute("href", smoke.entry(article))
    link.evaluate('a => a.scrollIntoView({block: "center", behavior: "instant"})')
    origin, scroll = page.url, page.evaluate("window.scrollY")
    if article != smoke.MOON:
        p.select_character(article)
    try:
        path = f"/v1/entries/{article}/detail"
        with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
            link.click()
        detail = response.value.json()
        p.check(detail["status"] == "found" and detail["entry"]["entity_id"] == article, "wrong_public_detail")
        p.check(not any(
            section["kind"] in {"acquisition", "relationship_summary", "evidence"}
            and section["availability"] in {"available", "partial"} and section.get("data")
            for section in detail["sections"]
        ), "expected_name_only_detail")
        expect(page.locator(".entry-heading h1")).to_have_text(name)
        p.check_detail(article)
        p.check("#" + urlsplit(page.url).fragment == smoke.entry(article), "unexpected_detail_anchor")
        expect(page.locator(
            "#section-acquisition, #section-relations, #section-evidence, .acquisition-card, "
            "[data-widget=relations], [data-section-kind=evidence], [data-section-kind=acquisition], "
            "[data-section-kind=relationship_summary]"
        )).to_have_count(0)
        back = page.locator(".entry-back")
        expect(back).to_have_attribute("href", "#" + urlsplit(origin).fragment)
        p.step += ".back"
        if english:
            page.go_back()
        else:
            back.click()
        expect(link).to_be_focused()
        expect(link).to_have_text(name)
        p.check(page.url == origin, "lost_public_search")
        page.wait_for_function("y => Math.abs(window.scrollY - y) <= 2", arg=scroll)
    finally:
        p.pending_reads = frozenset()


def question(p: PublicProbe, query: str, required: str) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "question.submit"
    form = page.locator(".wiki-home__query")
    form.locator('input[name="query"]').fill(query)
    with page.expect_response(lambda r: urlsplit(r.url).path == "/v1/search") as search:
        form.locator('button[type="submit"]').click()
    response = search.value
    p.check(urlsplit(response.url).query == "view=player" and response.request.post_data_json.get("query") == query,
            "wrong_player_request")
    articles = public_articles(response.json(), required)
    targets = [required]
    if required == smoke.RANNI and BLAIDD in articles:
        targets.append(BLAIDD)
    for lang in ("zh-CN", "en"):
        p.step = "question.results." + lang
        english = lang == "en"
        if english:
            p.language(lang)
        check_results(p, query, articles, english)
        if required == smoke.MOON:
            expect(page.locator(".question-notice")).to_contain_text(
                "No direct acquisition links" if english else "暂无可直达的获取记录",
            )
        for target in targets:
            p.step = "question." + lang + "." + NAMES[target][1].split()[0].lower()
            read_result(p, target, english)
            check_results(p, query, articles, english)


def acquisition(p: PublicProbe) -> None:
    from playwright.sync_api import expect

    p.step = "question.weight"
    field = p.page.locator(".wiki-home input[name=query]")
    field.fill("大壶众武这件护符的共享重量数值是多少")
    with p.page.expect_response(lambda r: urlsplit(r.url).path == "/v1/search") as search:
        field.press("Enter")
    data = search.value.json()
    public_articles(data, "er:accessory:1032")
    strong = [row for group in data["groups"] for row in group["results"]]
    p.check(not any(row.get("equipment_hint") for row in [*strong, *data["weak_results"]]), "private_weight")
    result = p.page.locator('.catalog-results li[data-article-id="er:accessory:1032"]')
    expect(result.locator("a.result-link")).to_have_text("大壶众武护符")
    expect(result).not_to_contain_text("重量 1.5")
    p.viewport()
    p.page.go_back()
    question(p, "名刀月隐在哪里买", smoke.MOON)


def relationship(p: PublicProbe) -> None:
    question(p, "半狼骑士效忠哪位女巫", smoke.RANNI)


def withdrawn_filters(p: PublicProbe) -> None:
    from playwright.sync_api import expect

    page = p.page
    for mode, path in (({"mode": "name"}, "/v1/catalog"), ({"all": "1"}, "/v1/search")):
        p.step = "withdrawn_filters." + path.rsplit("/", 1)[1]
        params = {"q": "龙爪", **mode, "acquisition_types": "merchant", "regions": "Roundtable Hold"}
        with page.expect_response(lambda r: urlsplit(r.url).path == path) as response:
            p.open("?dataset=eldenring#/search?" + urlencode(params))
        data = response.value.json()
        p.check(data["total"] == 0 and not data.get("weak_results") and not data.get("ordered_result_ids"),
                "withdrawn_region_matched")
        clear = page.get_by_role("button", name="清除筛选重试", exact=True)
        expect(clear).to_be_visible()
        origin = page.url
        expect(page.locator('input[name="regions"][value="Roundtable Hold"]')).to_be_checked()
        expect(page.locator('input[name="acquisition_types"][value="merchant"]')).to_be_checked()
        p.viewport()
        p.step = "withdrawn_filters.clear"
        clear.click()
        target = page.locator('a.result-link[href="' + smoke.entry(DRAGONCLAW) + '"]')
        expect(target).to_have_text("龙爪")
        p.check("regions=" not in page.url and "acquisition_types=" not in page.url, "stale_filters")
        p.viewport()
        if "mode" in mode:
            p.step = "withdrawn_filters.article"
            p.select_dragonclaw()
            target.click()
            p.check_detail(DRAGONCLAW)
            tags = page.locator(".entry-catalog .catalog-tags")
            expect(tags.locator('a[href*="acquisition_types=merchant"]')).to_be_visible()
            expect(tags.locator('a[href*="regions="]')).to_have_count(0)
            p.viewport()
            page.go_back()
            expect(target).to_be_visible()
        p.step = "withdrawn_filters.return"
        page.go_back()
        expect(clear).to_be_visible()
        expect(target).to_have_count(0)
        p.check(page.url == origin, "lost_filters")
        p.viewport()


def filters(p: PublicProbe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "moonveil.search"
    form = page.locator(".wiki-home__query")
    form.locator('input[name="query"]').fill("名刀月隐")
    with page.expect_request(lambda r: urlsplit(r.url).path == "/v1/search") as search:
        form.locator('button[type="submit"]').click()
    p.check(search.value.post_data_json.get("query") == "名刀月隐", "wrong_search_query")
    result = page.locator(".catalog-results a.result-link").first
    expect(result).to_have_text("名刀月隐")
    expect(result).to_have_attribute("href", smoke.entry(smoke.MOON))
    p.viewport()
    with page.expect_response(
        lambda r: unquote(urlsplit(r.url).path) == f"/v1/entries/{smoke.MOON}/detail"
    ) as detail:
        result.click()
    expect(page.locator(".entry-heading h1")).to_have_text("名刀月隐")
    p.check_detail(smoke.MOON)
    p.step = "moonveil.public_navigation"
    links = detail.value.json()["catalog_navigation"]["filters"]
    expected = [("types", "weapon"), *((key, value) for key, (value, _, _) in FACETS.items())]
    p.check([(link["facet"], link["value"]) for link in links] == expected, "wrong_public_filters")
    origin = page.url
    tags = page.locator(".entry-catalog .catalog-tags")
    private = tags.locator('a[href*="weapon_types="], a[href*="effects="]')
    expect(private).to_have_count(0)
    expect(tags.locator('a[href="#/search?type=weapon"]')).to_have_text("武器")
    expect(tags.locator("a")).to_have_count(1 + len(FACETS))
    for facet, (value, zh, _) in FACETS.items():
        p.step = "moonveil." + facet
        href = "#/search?type=weapon&" + urlencode({facet: value})
        tag = tags.locator(f'a[href="{href}"]')
        expect(tag).to_have_text(zh)
        with page.expect_request(lambda r: urlsplit(r.url).path == "/v1/catalog") as request:
            tag.click()
        body = request.value.post_data_json
        active = {k: v for k, v in body.items() if k not in {"scope", "limit", "offset"} and v}
        p.check(active == {"types": ["weapon"], facet: [value]}, "mixed_catalog_filters")
        result.wait_for()
        expect(page.locator(f'input[name="{facet}"][value="{value}"]')).to_be_checked()
        p.check("#" + urlsplit(page.url).fragment == href, "wrong_filter_route")
        p.viewport()
        page.go_back()
        expect(page.locator(".entry-heading h1")).to_have_text("名刀月隐")
        p.check(page.url == origin, "lost_moonveil")
        p.viewport()
    p.step = "moonveil.english"
    p.language("en")
    expect(page.locator(".entry-heading h1")).to_have_text("Moonveil")
    expect(private).to_have_count(0)
    expect(tags.locator("a")).to_have_count(len(expected))
    for facet, (value, _, en) in FACETS.items():
        expect(tags.locator(f'a[href="#/search?type=weapon&{facet}={value}"]')).to_have_text(en)
    p.check_detail(smoke.MOON)


def passage_selector(slug: str, source: str) -> str:
    href = "#/topic/collections?" + urlencode({"set": slug, "pick": source})
    return f'.catalog-reading a.entry-topic-link[href="{href}"]'


def check_sibling_rows(
    entries: list[str], source: str, expected: list[tuple[str, str, str]], actual: list[list[str]],
) -> None:
    targets = [eid for eid in entries if eid != source]
    if (entries.count(source) != 1 or len(set(entries)) != len(entries)
            or not targets or targets != [eid for eid, _, _ in expected]):
        raise smoke.CheckFailed("wrong_topic_chapter")
    rows = [[smoke.entry(eid), kind, f"{kind} {name}", eid] for eid, kind, name in expected]
    if actual != rows:
        raise smoke.CheckFailed("wrong_topic_siblings")


def topic_siblings(
    p: PublicProbe, collection: dict, source: str, lang: str, expected: list[tuple[str, str, str]],
) -> Locator:
    from playwright.sync_api import expect

    chapters = [chapter for chapter in collection["chapters"] if source in chapter["entries"]]
    p.check(len(chapters) == 1, "missing_or_duplicate_chapter")
    chapter = chapters[0]
    topic = passage_selector(collection["slug"], source)
    title = collection["title_en"] if lang == "en" else collection["title"]
    expect(p.page.locator(topic)).to_contain_text(title)
    if p.page.locator(topic).evaluate("link => !!link.closest('details.more-topics')"):
        p.expand(".catalog-reading > details.more-topics")
    expect(p.page.locator(topic)).to_be_visible()
    expect(p.page.locator(topic + " + p")).to_have_text(chapter["blurb_en"] if lang == "en" else chapter["blurb"])
    group = p.page.locator(topic + " + p + .topic-siblings")
    expect(group.locator(":scope > small")).to_have_text("In this section" if lang == "en" else "同节阅读")
    links = group.locator("a")
    expect(links).to_have_count(len(expected))
    expect(group.locator("button[data-preview-id]")).to_have_count(len(expected))
    for index, (eid, kind, name) in enumerate(expected):
        expect(links.nth(index)).to_be_visible()
        expect(links.nth(index).locator("small")).to_be_visible()
        preview = group.locator(f'button[data-preview-id="{eid}"]')
        expect(preview).to_be_visible()
        expect(preview).to_have_attribute("aria-label", ("Preview " if lang == "en" else "预览") + f"{kind} {name}")
    rows = links.evaluate_all("""links => links.map(a => [
        a.getAttribute('href'), a.querySelector('small')?.innerText, a.textContent,
        a.parentElement.querySelector('button[data-preview-id]')?.dataset.previewId
    ])""")
    check_sibling_rows(chapter["entries"], source, expected, rows)
    p.viewport()
    return group


def namesake_siblings(p: PublicProbe, collection: dict, katanas: dict) -> None:
    from playwright.sync_api import expect

    for lang, hilde, name, ash, kind, grace, occultation in (
        ("en", "Fire Knight Hilde", "Fire Knight Queelign", "Spirit Ash", "Consumable",
         "Iris of Grace", "Iris of Occultation"),
        ("zh-CN", "“火焰骑士”希德", "“火焰骑士”昆兰", "骨灰", "消耗品", "赐福覆眼膜", "黑暗覆眼膜"),
    ):
        p.step = "topics.hilde." + lang
        p.select_hilde()
        try:
            if lang == "en":
                p.open(smoke.entry(HILDE))
            else:
                p.language(lang)
            expect(p.page.locator(".entry-heading h1")).to_have_text(hilde)
            p.check_detail(HILDE)
            topic_siblings(p, collection, HILDE, lang, [
                (QUEELIGN_ASHES, ash, name), ("er:goods:2002120", kind, grace), ("er:goods:2002130", kind, occultation),
            ])
        finally:
            p.pending_reads = frozenset()

    # Queelign and his ashes now occupy different chapters. Jolán still has both links in one.
    for lang in ("zh-CN", "en"):
        p.step = "topics.jolan." + lang
        en = lang == "en"
        if en:
            p.language(lang)
        else:
            p.open(smoke.entry(SWORD_OF_NIGHT))
        expect(p.page.locator(".entry-heading h1")).to_have_text("Sword of Night" if en else "黑夜刀")
        p.check_detail(SWORD_OF_NIGHT)
        name = "Swordhand of Night Jolán" if en else "“黑夜剑士”约兰"
        kind = "Consumable" if en else "消耗品"
        topic_siblings(p, katanas, SWORD_OF_NIGHT, lang, [
            ("er:skill:5260", "Skill" if en else "战技", "Witching Hour Slash" if en else "夜暗斩击"),
            ("er:npc:140900", "Character" if en else "人物", name),
            ("er:place:690006", "Location" if en else "地点", "Cathedral of Manus Metyr" if en else "玛努斯·美特大教堂"),
            ("er:goods:2002130", kind, "Iris of Occultation" if en else "黑暗覆眼膜"),
            ("er:goods:2002120", kind, "Iris of Grace" if en else "赐福覆眼膜"),
            ("er:goods:2219000", "Spirit Ash" if en else "骨灰", name),
        ])


def topics(p: PublicProbe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "topics.directory"
    page.locator('.wiki-home__line a[href*="#/topic/collections"]').click()
    tile = page.locator(f'.collection-group a[href="{ARMAMENTS}"]')
    expect(tile.locator("h3")).to_have_text("传说武器")
    expect(page.locator('.collection-group a:not([href^="#/topic/collections?set="])')).to_have_count(0)
    p.viewport()
    with page.expect_response(lambda r: urlsplit(r.url).path == READING) as response:
        tile.click()
    collections = response.value.json()["items"]
    armaments = next((item for item in collections if item["slug"] == "legendary-armaments"), None)
    if not armaments:
        raise smoke.CheckFailed("missing_armaments")
    members = [eid for chapter in armaments["chapters"] for eid in chapter["entries"]]
    p.check(MARAIS in members and len(set(members)) == len(members), "invalid_armament_members")
    articles = page.locator(".collection-item .topic-article")
    sword = page.locator(f'.collection-item .topic-article[href="{smoke.entry(MARAIS)}"]')
    for lang, title, name in (("zh-CN", "传说武器", "玛雷家行刑剑"),
                              ("en", "Legendary Armaments", "Marais Executioner's Sword")):
        p.step = "topics.armaments." + lang
        if lang == "en":
            p.language(lang)
        expect(page.locator(".topic-title h1")).to_have_text(title)
        expect(articles).to_have_count(len(members))
        p.check(articles.evaluate_all("links => links.map(a => a.dataset.topicKey)") == members, "wrong_members")
        expect(page.locator(".collection-item [data-acquisition-id]")).to_have_count(0)
        expect(sword).to_contain_text(name)
        chapter = page.locator(".collection-chapter").filter(has=sword).locator("p").inner_text()
        p.check(bool(chapter.strip()), "missing_chapter")
        p.viewport()
        sword.evaluate('el => el.scrollIntoView({block: "center", behavior: "instant"})')
        origin, scroll = page.url, page.evaluate("window.scrollY")
        p.step = "topics.marais." + lang
        sword.click()
        expect(page.locator(".entry-heading h1")).to_have_text(name)
        expect(page.locator(".entry-back")).to_have_attribute("href", ARMAMENTS)
        passage = passage_selector("legendary-armaments", MARAIS)
        expect(page.locator(passage)).to_contain_text(title)
        expect(page.locator(passage + " + p")).to_have_text(chapter)
        p.check_detail(MARAIS)
        grafted = "Grafted Blade Greatsword" if lang == "en" else "剑骸大剑"
        siblings = topic_siblings(p, armaments, MARAIS, lang, [
            (GRAFTED, "Weapon" if lang == "en" else "武器", grafted),
        ])
        p.step = "topics.preview." + lang
        trigger = siblings.locator(f'button[data-preview-id="{GRAFTED}"]')
        preview_return(p, trigger, MARAIS, smoke.entry(GRAFTED), grafted)
        link = siblings.locator(f'a[href="{smoke.entry(GRAFTED)}"]')
        marais_round_trip(p, link, GRAFTED, grafted, lang, "topics.grafted")
        expect(page.locator(".entry-back")).to_have_attribute("href", ARMAMENTS)
        p.step = "topics.back." + lang
        page.go_back()
        expect(sword).to_be_focused()
        expect(sword).to_contain_text(name)
        expect(articles).to_have_count(len(members))
        page.wait_for_function("y => Math.abs(window.scrollY - y) <= 2", arg=scroll)
        p.check(page.url == origin, "lost_collection")
        p.viewport()
    knights = next((item for item in collections if item["slug"] == "messmer-fire-knights"), None)
    if not knights:
        raise smoke.CheckFailed("missing_fire_knights")
    katanas = next((item for item in collections if item["slug"] == "katanas"), None)
    if not katanas:
        raise smoke.CheckFailed("missing_katanas")
    namesake_siblings(p, knights, katanas)


def preview_return(p: PublicProbe, trigger: Locator, source: str, href: str, name: str) -> None:
    from playwright.sync_api import expect

    page = p.page
    origin = page.url
    trigger.click()
    panel = page.locator(".wiki-reader--sheet" if p.width < 960 else ".wiki-reader--side")
    expect(panel.locator(".wiki-reader__body header h2")).to_have_text(name)
    expect(panel.locator("[data-promote]")).to_have_attribute("href", href)
    p.check(panel.evaluate("el => el.scrollWidth <= el.clientWidth"), "preview_overflow")
    p.check(page.url == origin, "preview_navigated")
    p.viewport()
    p.step += ".close"
    page.keyboard.press("Escape")
    expect(page.locator(".wiki-reader")).to_have_count(0)
    if p.width < 960:
        page.wait_for_function("() => !history.state?.previewFor")
    expect(trigger).to_be_focused()
    p.check(page.url == origin, "preview_lost_origin")
    p.check_detail(source)


def check_bottom_preview(p: PublicProbe) -> None:
    p.step = "peers.short_screen"
    page = p.page
    original = page.viewport_size
    if not original:
        raise smoke.CheckFailed("missing_viewport")
    try:
        page.set_viewport_size({"width": p.width, "height": 568})
        trigger = page.locator(".catalog-peers button[data-preview-id]").last
        hit = trigger.evaluate("""async button => {
            const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
            await frame();
            await frame();
            const bottom = button.getBoundingClientRect().bottom;
            scrollBy({top: bottom - innerHeight + 10, behavior: 'instant'});
            await frame();
            await frame();
            const box = button.getBoundingClientRect();
            const target = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
            return Math.abs(innerHeight - box.bottom - 10) <= 2 && button.contains(target);
        }""")
        p.check(hit, "covered_preview")
        p.viewport()
    finally:
        page.set_viewport_size(original)


def preview(p: PublicProbe) -> None:
    page = p.page
    p.step = "peers.open"
    p.open(smoke.entry(smoke.MOON))
    p.check_detail(smoke.MOON)
    trigger = page.locator(".catalog-peers [data-preview-id]").first
    target = trigger.get_attribute("data-preview-id") or ""
    p.check(bool(target) and target != smoke.MOON, "invalid_peer")
    href = smoke.entry(target)
    name = page.locator(f'.catalog-peers a[href="{href}"]').inner_text()
    preview_return(p, trigger, smoke.MOON, href, name)
    peer_return(p)
    if p.width == 320:
        check_bottom_preview(p)


def check_peer_source(detail: dict, target: str = ALABASTER) -> None:
    """This fixture has catalogue neighbours but no source for a reverse lookup."""
    if detail["status"] != "found" or detail["entry"]["entity_id"] != MARAIS:
        raise smoke.CheckFailed("wrong_peer_source")
    if (detail["links"].get("crafting") or detail.get("remembrance_rewards") or any(
        section["kind"] in {"acquisition", "drops"} and section.get("data")
        and section["availability"] in {"available", "partial"} for section in detail["sections"]
    )):
        raise smoke.CheckFailed("unexpected_reverse_source")
    peers = detail["catalog_navigation"]["peers"]
    if sum(peer["id"] == target for peer in peers) != 1:
        raise smoke.CheckFailed("missing_or_duplicate_peer")


def marais_round_trip(
    p: PublicProbe, link: Locator, article: str, title: str, lang: str, step: str,
) -> None:
    from playwright.sync_api import expect

    page = p.page
    passage = passage_selector("legendary-armaments", MARAIS)
    sibling = page.locator(passage + f' + p + .topic-siblings a[href="{smoke.entry(GRAFTED)}"]')
    p.step = step + "." + lang
    expect(sibling).to_be_visible()
    # The language switch restores the earlier scroll position after laying out the new chapter.
    origin = page.url
    scroll = link.evaluate("""async a => {
        const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
        await frame();
        await frame();
        a.scrollIntoView({block: "center", behavior: "instant"});
        await frame();
        await frame();
        return window.scrollY;
    }""")
    link.click()
    expect(page.locator(".entry-heading h1")).to_have_text(title)
    p.check_detail(article)
    p.check("#" + urlsplit(page.url).fragment == smoke.entry(article), "wrong_entry_target")
    back = page.locator(".entry-back")
    expect(back).to_have_text("← Back to previous entry" if lang == "en" else "← 返回上一词条")
    expect(back).to_have_attribute("href", "#" + urlsplit(origin).fragment)
    p.step = step + ".return." + lang
    back.click()
    expect(link).to_be_focused()
    expect(page.locator(passage)).to_be_visible()
    expect(sibling).to_be_visible()
    page.wait_for_function("""y => {
        const maxY = document.documentElement.scrollHeight - window.innerHeight;
        return Math.abs(window.scrollY - Math.max(0, Math.min(y, maxY))) <= 2;
    }""", arg=scroll)
    expect(link).to_be_in_viewport(ratio=1)
    p.check(page.url == origin, "lost_peer_source")
    p.check_detail(MARAIS)


def peer_return(p: PublicProbe) -> None:
    from playwright.sync_api import expect

    page = p.page
    p.step = "peers.marais"
    with page.expect_response(lambda r: unquote(urlsplit(r.url).path) == f"/v1/entries/{MARAIS}/detail") as response:
        p.open(smoke.entry(MARAIS))
    check_peer_source(response.value.json(), BLOODHOUND)
    peer = page.locator(f'.catalog-peers a[href="{smoke.entry(BLOODHOUND)}"]')
    for lang, source, target in (
        ("zh-CN", "玛雷家行刑剑", "猎犬长牙"),
        ("en", "Marais Executioner's Sword", "Bloodhound's Fang"),
    ):
        p.step = "peers.marais." + lang
        if lang == "en":
            p.language(lang)
        expect(page.locator(".entry-heading h1")).to_have_text(source)
        p.check_detail(MARAIS)
        expect(page.locator(passage_selector("legendary-armaments", MARAIS))).to_be_visible()
        # The library registry resolves before both entry actions are mounted.
        expect(page.locator(".entry-actions .same-name-trigger")).to_be_visible()
        expect(page.locator(".entry-nav-bar .icon-entry-lookup")).to_have_count(0)
        expect(peer).to_have_text(target)
        marais_round_trip(p, peer, BLOODHOUND, target, lang, "peers.bloodhound")


def mechanic_items(p: PublicProbe) -> None:
    from playwright.sync_api import expect

    p.language("en")
    for pairs in (smoke.MECHANIC_ITEMS, smoke.CLASS_ITEMS):
        for article in (*pairs.keys(), *pairs.values()):
            p.step = f"public.mechanic_items.{article}"
            p.select_mechanic_item(article)
            path = f"/v1/entries/{article}/detail"
            with p.page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
                p.open(smoke.entry(article))
            detail = response.value.json()
            p.check(not ({"mechanic_links", "starting_gear_links"} & detail.keys()), "local_links_in_public")
            p.check(not detail["entry"].get("description") and not any(
                section["kind"] in {"mechanic", "starting_class", "overview"} and section.get("data")
                for section in detail["sections"]
            ), "private_chapter_in_public")
            p.check_detail(article)
            expect(p.page.locator(".mechanic-reading, .class-gear-grid")).to_have_count(0)
            expect(p.page.locator(".entry-catalog .detail-tag").first).to_be_visible()


GUIDE_SAMPLES = (
    ("reforged-guide", "er:weapon:reforged-guide-immortal-coil"),
    ("age-of-night-guide", "er:weapon:age-of-night-guide-chainblade-of-the-three-headed-beast"),
)


def check_guide_targets(detail: dict, lang: str, actual: list[list[str]]) -> None:
    expected = [[smoke.entry(link["entity_id"]), link["name_" + lang]] for link in detail["guide_links"]]
    if not actual or sorted(actual) != sorted(expected):
        raise smoke.CheckFailed("wrong_guide_reverse_link")


def guide_reading(p: PublicProbe) -> None:
    from playwright.sync_api import expect

    for dataset, article in GUIDE_SAMPLES:
        p.step = "public.guide_reading." + dataset
        p.select_guide(dataset, article)
        path = f"/datasets/{dataset}/v1/entries/{article}/detail"
        with p.page.expect_response(lambda r: unquote(urlsplit(r.url).path) == path) as response:
            p.open("?dataset=" + dataset + smoke.entry(article))
        detail = response.value.json()
        p.check_detail(article, dataset)
        p.check(not detail.get("mod_item") and not detail.get("image"), "private_card_or_artwork")
        if dataset == "reforged-guide":
            for lang in ("zh", "en"):
                p.step = "public.guide_reading.fields_" + lang
                if lang == "en":
                    p.select_guide(dataset, article)
                    p.language(lang)
                intro = p.page.locator(".guide-profile > p.detail-description").first
                expect(intro).to_have_attribute("lang", "zh-CN" if lang == "zh" else "en")
                rows = detail["guide_layout"][lang]["rows"]
                p.check(len(rows) >= 10, "expected_guide_fields")
                fields = p.page.locator(".guide-profile .mod-facts")
                expect(fields.get_by_text("3.0", exact=True)).to_be_visible()
                expect(fields.locator('a[href*="reforged-guide-"]').first).to_be_visible()
                p.step = "public.guide_reading.reverse_" + lang
                button = p.page.locator(".entry-nav-bar .icon-entry-lookup")
                button.click()
                dialog = p.page.locator("dialog.icon-lookup-dialog[open]")
                links = dialog.locator(".icon-lookup__related li > a.icon-lookup__entry")
                expect(links.first).to_be_visible()
                actual = links.evaluate_all("links => links.map(a => [a.getAttribute('href'), a.textContent])")
                check_guide_targets(detail, lang, actual)
                p.page.keyboard.press("Escape")
                expect(dialog).to_have_count(0)
                expect(button).to_be_focused()
                p.viewport()
        else:
            p.check(not detail["entry"].get("description") and not detail.get("guide_layout")
                    and not detail.get("guide_links"), "restricted_guide_content")
            expect(p.page.locator(".entry-catalog .detail-tag").first).to_be_visible()
            expect(p.page.locator(".catalog-peers a").first).to_be_visible()
            expect(p.page.locator(".guide-profile, .icon-entry-lookup")).to_have_count(0)
            p.viewport()


SCENARIOS = {
    "filters": filters, "withdrawn_filters": withdrawn_filters, "topics": topics, "preview": preview,
    "acquisition": acquisition, "relationship": relationship,
    "mechanic_items": mechanic_items, "guide_reading": guide_reading,
}


def run_case(browser: Browser, width: int, name: str, timeout: int, *, port: int = PORT) -> dict:
    from playwright.sync_api import Error

    mobile = width < 960
    context = browser.new_context(
        viewport={"width": width, "height": 844 if mobile else 960}, locale="zh-CN",
        is_mobile=mobile, has_touch=mobile, service_workers="block",
    )
    context.set_default_timeout(timeout)
    p = PublicProbe(context.new_page(), port, width, network_error=Error)
    context.route("**/*", p.intercept)
    context.route_web_socket("**/*", lambda _: p.errors.update(["blocked_socket"]))
    p.page.on("pageerror", lambda _: p.errors.update(["page_error"]))
    result = {"width": width, "case": name}
    try:
        p.home()
        SCENARIOS[name](p)
    except (AssertionError, Error, ValueError, LookupError, TypeError, AttributeError) as exc:
        result["failure"] = str(exc) if isinstance(exc, smoke.CheckFailed) else type(exc).__name__
    finally:
        p.page.close()
        context.unroute_all(behavior="wait")
        context.close()
    result.update(ok=not p.errors and "failure" not in result, errors=dict(p.errors),
                  public_reads=p.requests[READING], language_switches=p.language_switches)
    if not result["ok"]:
        result["step"] = p.step
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", action="append", choices=SCENARIOS)
    parser.add_argument("--port", type=int, choices=PORTS, default=PORT)
    parser.add_argument("--width", type=int, action="append", help="Repeatable, defaults to 320, 390 and 1440")
    parser.add_argument("--timeout", type=int, default=10, help="Seconds per UI action")
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args(argv)
    widths = args.width or [320, 390, 1440]
    if not 1 <= args.timeout <= 120 or not all(320 <= width <= 4096 for width in widths):
        parser.error("expected timeout 1..120 and widths 320..4096")
    shell = Path(os.environ.get("LOCALAPPDATA", ".")) / "ms-playwright/chromium_headless_shell-1223"
    chromium = args.chromium or shell / "chrome-headless-shell-win64/chrome-headless-shell.exe"
    if not chromium.is_file():
        parser.error("provide a preinstalled headless shell with --chromium")
    try:
        from playwright.sync_api import Error, expect, sync_playwright
    except ImportError:
        parser.error("provide Playwright using uv run --no-project --offline --with playwright")
    timeout = args.timeout * 1000
    expect.set_options(timeout=timeout)
    cases = []
    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(
                headless=True, executable_path=chromium,
                args=["--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
            )
            try:
                for width in widths:
                    for name in args.case or SCENARIOS:
                        case = run_case(browser, width, name, timeout, port=args.port)
                        cases.append(case)
                        print(json.dumps(case), flush=True)
            finally:
                browser.close()
    except Error:
        parser.error("browser unavailable or interrupted")
    passed = sum(case["ok"] for case in cases)
    print(f"{passed}/{len(cases)} public reading scenarios passed")
    return int(passed != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
