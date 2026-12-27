"""Crawlable discovery documents for the public catalogues mounted on one app."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import gzip
from html import escape
from io import BytesIO
import re
from threading import Lock
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response, StreamingResponse

from elden_rag.application.catalog import CatalogService
from elden_rag.interfaces.seo_urls import (
    PublicCatalog,
    _SITE_NAME,
    _SITE_NAME_EN,
    _catalog_path,
    _entry_path,
    _public_base_url,
    _spa_home_url,
    _with_lang,
    listed_article,
    mounted_catalogs,
)


_MAX_URLS = 50_000
_MAX_SITEMAPS = 50_000
_MAX_BYTES = 52_428_800
_MAX_CACHED_BYTES = 2 * 1024 * 1024
_XML = "application/xml; charset=utf-8"
_CACHE = {"Cache-Control": "public, no-cache, must-revalidate"}
_UI_ROOT = _spa_home_url("eldenring")
_DECLARATION = b'<?xml version="1.0" encoding="UTF-8"?>\n'
_NAMESPACE = b'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
_START = _DECLARATION + b"<urlset " + _NAMESPACE + b' xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
_END = b"</urlset>\n"
_INDEX = _DECLARATION + b"<sitemapindex " + _NAMESPACE + b">\n"
_INDEX_END = b"</sitemapindex>\n"
_SHARD = re.compile(r"([a-z][a-z0-9-]{0,47})(?:\.([1-9][0-9]{0,4}))?")


def _pair(zh: bytes, en: bytes) -> bytes:
    alternates = (
        b'<xhtml:link rel="alternate" hreflang="zh-CN" href="' + zh + b'"/>'
        b'<xhtml:link rel="alternate" hreflang="en" href="' + en + b'"/>'
    )
    return b"".join(b"<url><loc>" + url + b"</loc>" + alternates + b"</url>\n" for url in (zh, en))


@dataclass(frozen=True, slots=True)
class _Inventory:
    paths: tuple[str, ...]
    longest: int

    @classmethod
    def collect(cls, key: str, catalog: CatalogService, *, ui: bool, detail: bool) -> _Inventory:
        paths = [_UI_ROOT] if ui and key == "eldenring" else []
        paths.append(_catalog_path(key))
        if detail:
            # Only canonical catalogue keys have public pages. The member
            # lists also contain related and duplicate source records.
            paths.extend(_entry_path(key, eid) for eid in sorted(catalog.member_ids)
                         if listed_article(catalog, eid) == eid)
        return cls(tuple(paths), max(map(len, paths)))

    def capacity(self, base: bytes) -> int:
        # Each locale appears as one loc and in both link sets. Reserving a
        # pair for the single canonical UI page is a conservative upper bound.
        suffix = len(b"?lang=en")
        cost = len(_pair(b"", b"")) + 6 * (len(base) + self.longest) + 3 * suffix
        pairs = min(_MAX_URLS // 2, (_MAX_BYTES - len(_START) - len(_END)) // cost)
        if pairs < 1 or len(base) + self.longest + suffix >= 2048:
            raise HTTPException(503, "catalogue URLs exceed sitemap limits")
        return pairs


def _gzip_shard(base: bytes, paths: tuple[str, ...]) -> bytes:
    output = BytesIO()
    with gzip.GzipFile(fileobj=output, mode="wb", compresslevel=3, mtime=0) as stream:
        stream.write(_START)
        for path in paths:
            zh = base + escape(path).encode("ascii")
            if path == _UI_ROOT:
                stream.write(b"<url><loc>" + zh + b"</loc></url>\n")
                continue
            en = base + escape(_with_lang(path, "en")).encode("ascii")
            stream.write(_pair(zh, en))
        stream.write(_END)
    return output.getvalue()


def _uncompressed(data: bytes) -> Iterator[bytes]:
    with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
        while chunk := stream.read(64 * 1024):
            yield chunk


def _accepts_gzip(request: Request) -> bool:
    for option in request.headers.get("accept-encoding", "").lower().split(","):
        coding, _, params = option.strip().partition(";")
        if coding.strip() == "gzip":
            if not params:
                return True
            try:
                return float(params.partition("=")[2]) > 0
            except ValueError:
                return False
    return False


def _index(base: bytes, counts: dict[str, int]) -> Response:
    if sum(counts.values()) > _MAX_SITEMAPS:
        raise HTTPException(503, "too many sitemap files")
    xml = BytesIO()
    xml.write(_INDEX)
    for key, count in counts.items():
        for part in range(1, count + 1):
            path = f"/sitemap-{key}.{part}.xml" if count > 1 else f"/sitemap-{key}.xml"
            xml.write(b"<sitemap><loc>" + base + path.encode("ascii") + b"</loc></sitemap>\n")
            if xml.tell() + len(_INDEX_END) > _MAX_BYTES:
                raise HTTPException(503, "sitemap index exceeds size limit")
    xml.write(_INDEX_END)
    return Response(xml.getvalue(), media_type=_XML, headers=_CACHE)


class _Sitemaps:
    """Bound one app's cache to its current immutable catalogues and one origin."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.signature: tuple = ()
        self.inventory: dict[str, _Inventory] = {}
        self.base = b""
        self.shards: OrderedDict[tuple[str, int], bytes] = OrderedDict()
        self.size = 0

    def _refresh(self, app: FastAPI, base: bytes) -> None:
        mounts = {"eldenring": app, **getattr(app.state, "dataset_apps", {})}
        ui = bool(getattr(app.state, "ui_available", False))
        sources = {}
        for public in mounted_catalogs(app):
            state = mounts[public.dataset_id].state
            sources[public.dataset_id] = state.catalog_service, getattr(state, "knowledge_facade", None) is not None
        signature = (ui, tuple(
            (key, id(catalog), id(catalog.member_ids), catalog.build_id, detail,
             len(catalog.member_ids) if isinstance(catalog.member_ids, Mapping) else None)
            for key, (catalog, detail) in sources.items()
        ))
        if self.signature == signature and self.base == base:
            return
        if self.signature != signature:
            self.inventory = {
                key: _Inventory.collect(key, catalog, ui=ui, detail=detail)
                for key, (catalog, detail) in sources.items()
            }
            self.signature = signature
        self.base = base
        self.shards.clear()
        self.size = 0

    def _encoded(self, key: str, part: int, capacity: int) -> bytes:
        cache_key = (key, part)
        if cache_key in self.shards:
            self.shards.move_to_end(cache_key)
            return self.shards[cache_key]
        start = (part - 1) * capacity
        data = _gzip_shard(self.base, self.inventory[key].paths[start:start + capacity])
        if len(data) <= _MAX_CACHED_BYTES:
            while self.size + len(data) > _MAX_CACHED_BYTES:
                self.size -= len(self.shards.popitem(last=False)[1])
            self.shards[cache_key] = data
            self.size += len(data)
        return data

    def serve(self, request: Request, target: str | None = None) -> Response:
        key, part = "eldenring", None
        if target is not None:
            match = _SHARD.fullmatch(target)
            if not match:
                raise HTTPException(404, "sitemap not found")
            key, part = match.groups()
        base = escape(_public_base_url(request)).encode("utf-8")
        with self.lock:
            self._refresh(request.app, base)
            if target is not None and key not in self.inventory:
                if key == "eldenring" or key in getattr(request.app.state, "dataset_apps", {}):
                    raise HTTPException(503, "catalogue not ready")
                raise HTTPException(404, "sitemap not found")
            if not self.inventory:
                raise HTTPException(503, "catalogue not ready")
            counts = {}
            for name, inventory in self.inventory.items():
                if target is None or name == key:
                    capacity = inventory.capacity(base)
                    counts[name] = (len(inventory.paths) + capacity - 1) // capacity
            if part is None and counts != {key: 1}:
                return _index(base, counts)
            if part and (counts[key] == 1 or int(part) > counts[key]):
                raise HTTPException(404, "sitemap not found")
            data = self._encoded(key, int(part or 1), self.inventory[key].capacity(base))
        headers = {**_CACHE, "Vary": "Accept-Encoding"}
        if _accepts_gzip(request):
            return Response(data, media_type=_XML, headers={**headers, "Content-Encoding": "gzip"})
        return StreamingResponse(_uncompressed(data), media_type=_XML, headers=headers)


def _catalog_link(base: str, public: PublicCatalog) -> str:
    key = public.dataset_id
    links = " · ".join(
        f"[{public.label(lang)}]({base}{_catalog_path(key, lang)})" for lang in ("zh", "en")
    )
    info = ["标准模式 / Standard mode"] if key == "the-hollow-throne" else []
    if public.is_guide:
        info.append("独立玩法摘录 / Independent gameplay guide")
    if public.release:
        info.append(public.release)
    if public.scope:
        info.append(public.scope)
    if public.baseline:
        info.append(f"基准版本 / baseline {public.baseline}")
    return f"- {links}" + (f" ({' · '.join(info)})" if info else "")


def _llms(request: Request) -> str:
    base = _public_base_url(request)
    catalogs = mounted_catalogs(request.app)
    lines = [
        f"# {_SITE_NAME} / {_SITE_NAME_EN}", "",
        "> 按版本查阅游戏与模组的词条。 / Browse Elden Ring and mod entries by version.", "",
        "引用目录链接的中英文词条页，并注明资料库和版本。数值还需核对适用环境、质变和强化等级。",
        "Cite the linked entry page, dataset and version. Check stat context, affinity and upgrade level.",
        "各库只反映登记版本。未收录不代表不存在。",
        "Each dataset covers its listed version. Missing data does not prove absence.", "",
        "## 词条目录 / Entry directories", "",
    ]
    lines.extend(_catalog_link(base, catalog) for catalog in catalogs)
    if not catalogs:
        lines.append("暂无可用目录。 / No catalogue is currently available.")
    lines.extend(["", "## 公开入口 / Public access", "", f"- [资料库与版本 / Datasets and versions]({base}/v1/datasets)"])
    if catalogs:
        lines.append(f"- [站点地图 / Sitemap]({base}/sitemap.xml)")
    if getattr(request.app.state, "ui_available", False):
        lines.append(f"- [交互检索 / Interactive search]({base}{_UI_ROOT})")
    if getattr(request.app.state, "mcp_http_enabled", False):
        lines.append(f"- [只读 MCP / Read-only MCP]({base}/mcp)")
    if getattr(request.app.state, "search_service", None) is not None:
        lines.extend(["", "检索按所选库和条件查找候选词条，请核对词条来源。",
                      "Search finds candidates within the selected dataset and filters. Verify the cited sources."])
    lines.extend(["", "MCP 仅在启用时提供只读查询，不能修改游戏或存档。",
                  "Where enabled, MCP only reads reference data. It cannot change the game or a save file."])
    return "\n".join(lines) + "\n"


def install_discovery_routes(app: FastAPI) -> None:
    """Register discovery once on the root app, ahead of optional dataset mounts."""
    sitemaps = _Sitemaps()

    @app.get("/sitemap.xml", include_in_schema=False)
    def root_sitemap(request: Request) -> Response:
        return sitemaps.serve(request)

    @app.get("/sitemap-{target}.xml", include_in_schema=False)
    def dataset_sitemap(target: str, request: Request) -> Response:
        return sitemaps.serve(request, target)

    @app.get("/llms.txt", include_in_schema=False)
    def llms(request: Request) -> PlainTextResponse:
        return PlainTextResponse(_llms(request), headers=_CACHE)

    @app.get("/robots.txt", include_in_schema=False)
    def robots(request: Request) -> PlainTextResponse:
        lines = ["User-agent: *", "Allow: /"]
        base = _public_base_url(request)
        root = urlsplit(base).path
        prefixes = [root, *(f"{root}/datasets/{key}" for key in getattr(request.app.state, "dataset_apps", {}))]
        for prefix in prefixes:
            lines.extend(f"Disallow: {prefix}/v1/{path}" for path in ("feedback", "entry-feedback", "settings", "answer"))
        lines.extend(["", f"Sitemap: {base}/sitemap.xml", ""])
        return PlainTextResponse("\n".join(lines), headers=_CACHE)
