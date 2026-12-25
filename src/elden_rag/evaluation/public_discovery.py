"""Independent checks of the public discovery documents and every sitemap URL."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from io import BytesIO
import re
from typing import Iterator, Protocol
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree as ET

_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_ALT = "{http://www.w3.org/1999/xhtml}link"
LANGUAGES = ("zh-CN", "en")


class Read(Protocol):
    def __call__(self, path: str, body: dict | None = None) -> bytes: ...


class PublicPageError(ValueError):
    """Only stable failure codes and trusted dataset IDs belong in public reports."""


def require(ok: object, code: str, dataset: str = "") -> None:
    if not ok:
        raise PublicPageError(f"{dataset}/{code}" if dataset else code)


@dataclass(frozen=True)
class Edition:
    key: str
    release: str
    labels: tuple[str, str]
    total: int
    detail_build: str
    guide_entry: str | None = None

    @property
    def prefix(self) -> str:
        return "" if self.key == "eldenring" else "/datasets/" + self.key

    def page(self, entry: str = "", en: bool = False) -> str:
        return self.prefix + "/entries/" + quote(entry, safe="") + ("?lang=en" if en else "")

    def home(self, en: bool) -> str:
        params = [f"dataset={self.key}"] if self.prefix else []
        if en:
            params.append("lang=en")
        return "/ui/" + ("?" + "&".join(params) if params else "")


def public_text(raw: bytes) -> str:
    text = raw.decode("utf-8")
    require(not re.search(
        r"\b[A-Z]:[\\/][^\\/\s<>]+[\\/]|file:/{1,3}|/(?:home|tmp|Users|var)/"
        r"|Traceback \(most recent call last\)|\.sqlite3\b|ELDEN_RAG_|current-manifest\.json"
        r"|registry\.json|\bp[1-9]-[0-9a-f]{16}\b|\b[0-9a-f]{64}\b",
        text, re.IGNORECASE,
    ), "private_metadata")
    return text


def discovery(read: Read, base: str, editions: list[Edition]) -> None:
    llms = public_text(read("/llms.txt"))
    links = re.findall(r"\]\(([^)]+)\)", llms)
    expected = [base + path for path in ("/ui/", "/v1/datasets", "/sitemap.xml")]
    if base + "/mcp" in links:
        expected.append(base + "/mcp")
    directives = ["User-agent: *", "Allow: /", "Sitemap: " + base + "/sitemap.xml"]
    root = urlsplit(base).path
    for edition in editions:
        urls = [base + edition.page(en=en) for en in (False, True)]
        lines = [line for line in llms.splitlines() if f"({urls[0]})" in line]
        release = re.escape(edition.release)
        require(len(lines) == 1 and re.search(rf"(?:\s|\(){release}(?:\s|\)|$)", lines[0]),
                "llms_release", edition.key)
        for label, url in zip(edition.labels, urls, strict=True):
            require(f"[{label}]({url})" in lines[0], "llms_label", edition.key)
        expected.extend(urls)
        directives.extend(
            f"Disallow: {root}{edition.prefix}/v1/{route}"
            for route in ("feedback", "entry-feedback", "settings", "answer")
        )
    require(Counter(links) == Counter(expected), "llms_links")
    robots = public_text(read("/robots.txt"))
    require(Counter(filter(None, robots.splitlines())) == Counter(directives), "robots")


def _rows(raw: bytes, container: str, tag: str) -> Iterator[tuple[str, ET.Element]]:
    require(0 < len(raw) <= 52_428_800 and b"<!" not in raw and b"\0" not in raw, "xml_format")
    raw.decode("utf-8")
    stream = ET.iterparse(BytesIO(raw), events=("start", "end"))
    _, root = next(stream)
    require(root.tag == _NS + container, "xml_root")
    depth = count = 0
    for event, node in stream:
        if event == "start":
            depth += 1
            continue
        if depth == 1:
            count += 1
            url = node.findtext(_NS + "loc") or ""
            require(node.tag == _NS + tag and len(node.findall(_NS + "loc")) == 1
                    and 0 < len(url) < 2048 and count <= 50_000, "xml_row")
            yield url, node
            root.clear()
        depth -= 1
    require(count, "empty_xml")


def _shards(read: Read, base: str, editions: list[Edition]) -> dict[str, list[str]]:
    parts: dict[str, set[int]] = {edition.key: set() for edition in editions}
    pattern = r"/sitemap-([a-z][a-z0-9-]{0,47})(?:\.([1-9][0-9]{0,4}))?\.xml"
    for loc, row in _rows(read("/sitemap.xml"), "sitemapindex", "sitemap"):
        match = re.fullmatch(pattern, loc.removeprefix(base))
        if not loc.startswith(base) or not match or match[1] not in parts or len(row) != 1:
            raise PublicPageError("shard_location")
        key, number = match[1], int(match[2] or 0)
        require(number not in parts[key], "duplicate_shard", key)
        parts[key].add(number)
    paths = {}
    for key, numbers in parts.items():
        require(numbers == {0} or (len(numbers) > 1 and numbers == set(range(1, len(numbers) + 1))),
                "shard_sequence", key)
        # Regenerate local request paths. A URL read from a document is never a request target.
        paths[key] = [f"/sitemap-{key}.{n}.xml" if n else f"/sitemap-{key}.xml" for n in sorted(numbers)]
    return paths


def sitemaps(read: Read, base: str, editions: list[Edition], catalogs: dict[str, dict]) -> dict[str, int]:
    paths = _shards(read, base, editions)
    count = 0
    for edition in editions:
        key = edition.key
        remaining = {base + edition.page(item, en) for item in ("", *catalogs[key]) for en in (False, True)}
        if key == "eldenring":
            remaining.add(base + "/ui/")
        for path in paths[key]:
            pairs: set[str] = set()
            for loc, row in _rows(read(path), "urlset", "url"):
                require(loc in remaining, "unexpected_url", key)
                remaining.remove(loc)
                count += 1
                if loc == base + "/ui/":
                    require(len(row) == 1, "ui_alternates")
                    continue
                zh = loc.removesuffix("?lang=en")
                en = zh + "?lang=en"
                links = row.findall(_ALT)
                require(len(row) == 3 and len(links) == 2 and all(x.get("rel") == "alternate" for x in links)
                        and {x.get("hreflang"): x.get("href") for x in links} == {"zh-CN": zh, "en": en},
                        "sitemap_hreflang", key)
                pairs.symmetric_difference_update((zh,))
            require(not pairs, "split_language_pair", key)
        require(not remaining, "missing_url", key)
    return {"sitemap_urls": count, "sitemap_shards": sum(map(len, paths.values()))}
