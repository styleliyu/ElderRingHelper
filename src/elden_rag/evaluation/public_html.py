"""Read visible HTML and JSON-LD without a browser or any secondary URL requests."""

from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser
import json
from urllib.parse import urlsplit

from elden_rag.domain.guide import public_guide_url
from elden_rag.evaluation.public_discovery import Edition, LANGUAGES, Read, public_text, require


def _flat(text: str) -> str:
    return " ".join(text.split())


class _Page(HTMLParser):
    def __init__(self, raw: bytes) -> None:
        super().__init__()
        self.active: set[str] = set()
        self.links: dict[str, str] = {}
        self.meta: dict[str, str] = {}
        self.header: list[str] = []
        self.anchors: list[str] = []
        self.rels: dict[str, str] = {}
        self.lang = ""
        self.text = {key: [] for key in ("main", "h1", "title", "script")}
        self.feed(public_text(raw))
        self.close()
        self.main = _flat(" ".join(self.text["main"]))
        self.heading = _flat("".join(self.text["h1"]))
        self.title = _flat("".join(self.text["title"]))
        self.schema = json.loads("".join(self.text["script"]))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = {k: v or "" for k, v in attrs}
        if tag in self.text or tag == "header":
            self.active.add(tag)
        if tag == "html":
            self.lang = fields["lang"]
        elif tag == "script":
            require(fields.get("type") == "application/ld+json", "unexpected_script")
        elif tag == "meta":
            name = fields.get("property") or fields.get("name")
            if name:
                require(name not in self.meta, "duplicate_meta")
                self.meta[name] = fields["content"]
        elif tag == "link":
            key = fields["hreflang"] if fields["rel"] == "alternate" else fields["rel"]
            require(key not in self.links, "duplicate_link")
            self.links[key] = fields["href"]
        elif tag == "a":
            link = fields["href"]
            if "header" in self.active:
                self.header.append(link)
            if "main" in self.active:
                self.anchors.append(link)
                self.rels[link] = fields.get("rel", "")

    def handle_endtag(self, tag: str) -> None:
        self.active.discard(tag)

    def handle_data(self, data: str) -> None:
        for tag in self.active:
            if tag in self.text:
                self.text[tag].append(data)


def _document(
    read: Read, base: str, editions: list[Edition], edition: Edition, key: str, en: bool,
) -> _Page:
    page = _Page(read(edition.page(key, en)))
    urls = [base + edition.page(key, language) for language in (False, True)]
    label = edition.labels[en]
    require(page.lang == LANGUAGES[en] and page.links["canonical"] == page.meta["og:url"] == urls[en]
            and all(page.links.get(code) == urls[i] for i, code in enumerate(LANGUAGES)),
            "canonical_or_hreflang", edition.key)
    require(page.meta["robots"] == "index, follow" and page.heading and page.heading in page.title
            and page.title == _flat(page.meta["og:title"]) and label in page.main and label in page.title
            and edition.release in page.main and page.schema["@context"] == "https://schema.org",
            "page_identity", edition.key)
    navigation = [edition.home(en)] * 2 + [e.page(en=en) for e in editions] + [urls[not en]]
    require(Counter(page.header) == Counter(navigation), "navigation", edition.key)
    return page


def check_directory(
    read: Read, base: str, editions: list[Edition], edition: Edition, catalog: dict, en: bool,
) -> None:
    page = _document(read, base, editions, edition, "", en)
    data = page.schema
    listing = data["mainEntity"]
    items = listing["itemListElement"]
    keys = list(catalog)[:100]
    require(data["@type"] == "CollectionPage" and data["url"] == data["@id"] == page.links["canonical"]
            and data["version"] == edition.release and data["inLanguage"] == page.lang
            and listing["@type"] == "ItemList" and listing["numberOfItems"] == edition.total
            and len(items) == len(keys), "directory", edition.key)
    links = Counter(page.anchors)
    for index, (key, item) in enumerate(zip(keys, items, strict=True), start=1):
        path = edition.page(key, en)
        name = catalog[key][en]
        require(item["@type"] == "ListItem" and item["position"] == index and item["name"] == name
                and item["url"] == base + path and links[path] == 1 and _flat(name) in page.main,
                "directory_item", edition.key)


def _guide(page: _Page, key: str, detail: dict, article: dict, en: bool) -> int:
    entry = detail["entry"]
    sections = {part["kind"]: part for part in detail["sections"]}
    body = entry["description"]
    if en:
        texts = {
            row["text"].strip().removeprefix(entry["name_en"] + "\n\n")
            for row in sections["evidence"]["data"]["items"]
            if row.get("owner_entity_id") == entry["entity_id"] and row.get("language") == "en"
        }
        require(len(texts) == 1, "guide_translation", key)
        body = texts.pop()
    require(entry["subcategory"] == "mod_guide" and _flat(body) and _flat(body) in page.main,
            "guide_body", key)
    refs: dict[str, str] = {}
    for ref in sections["overview"]["source_refs"]:
        url, revision = ref["url"], ref["revision"]
        require(public_guide_url(url) and revision and refs.setdefault(url, revision) == revision,
                "guide_reference", key)
    sources = [url for url in page.anchors if not url.startswith("/") or url.startswith("//")]
    require(refs and Counter(sources) == Counter(refs.keys()), "guide_source_links", key)
    citations = article.get("citation", [])
    require(Counter(ref["url"] for ref in citations) == Counter(sources), "guide_citations", key)
    for citation in citations:
        url = citation["url"]
        host = urlsplit(url).hostname
        require(citation["@type"] == "CreativeWork" and citation["name"] == host
                and citation.get("version") == refs[url] and refs[url] in page.main
                and host in page.main and "noreferrer" in page.rels[url].split(), "guide_revision", key)
    return len(citations)


def check_article(
    read: Read, base: str, editions: list[Edition], edition: Edition, detail: dict, en: bool,
) -> int:
    entry = detail["entry"]
    page = _document(read, base, editions, edition, entry["entity_id"], en)
    canonical = page.links["canonical"]
    name = entry.get("name_en") if en else entry.get("name_zh")
    name = name or entry.get("name_zh") or entry.get("name_en") or entry["entity_id"]
    nodes = {node["@type"]: node for node in page.schema["@graph"]}
    article = nodes["Article"]
    parent = article["isPartOf"]
    directory = base + edition.page(en=en)
    require(page.heading == _flat(name) and article["headline"].startswith(name)
            and article["mainEntityOfPage"] == article["url"] == canonical
            and article["@id"] == canonical + "#article" and parent["@type"] == "CollectionPage"
            and parent["url"] == directory and parent["inLanguage"] == article["inLanguage"] == page.lang
            and parent["version"] == article["version"] == edition.release, "article", edition.key)
    crumbs = nodes["BreadcrumbList"]["itemListElement"]
    require([c["position"] for c in crumbs] == [1, 2, 3] and crumbs[-1]["name"] == name
            and [c["item"] for c in crumbs] == [base + edition.home(en), directory, canonical],
            "breadcrumbs", edition.key)
    return _guide(page, edition.key, detail, article, en) if edition.guide_entry else 0
