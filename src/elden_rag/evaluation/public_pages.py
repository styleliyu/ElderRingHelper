"""Compare a running release's public documents with an independently chosen catalog."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote, urlsplit
from xml.etree.ElementTree import ParseError

from elden_rag.evaluation.public_discovery import (
    Edition, PublicPageError, Read, discovery, require, sitemaps,
)
from elden_rag.evaluation.public_html import check_article, check_directory

# The original public pages use longer titles than the UI selector.
_LABELS = {
    "eldenring": ("游戏原版", "Base Game"),
    "convergence": ("法魂 Mod（The Convergence）", "The Convergence Mod"),
    "the-hollow-throne": ("重回巅峰 Mod（The Hollow Throne）", "The Hollow Throne Mod"),
}


def _editions(registry: dict, expected: dict[str, dict]) -> list[Edition]:
    rows = {row["id"]: row for row in registry["datasets"]}
    require(registry["default"] == "eldenring" and len(rows) == len(registry["datasets"])
            and set(rows) == set(expected) and set(_LABELS) <= set(rows), "dataset_set")
    result = []
    for key, spec in expected.items():
        row = rows[key]
        identity = row["release"]
        require(row["available"] is True and row["capabilities"]["catalog"] and row["capabilities"]["detail"]
                and identity["dataset"] == key and identity["game"] == "eldenring"
                and identity["release"] and "zh-CN" in row["languages"], "dataset_identity", key)
        if key in _LABELS:
            labels = _LABELS[key]
            guide = None
        else:
            pub = spec["publication"]
            labels = spec["label"], pub["label_en"]
            guide = spec["entity_id"]
            require(key.endswith("-guide") and identity == pub["identity"]
                    and row["languages"] == pub["languages"] == ["zh-CN", "en"]
                    and row["scope"] == pub["scope"] == "excerpt" and not row.get("baseline")
                    and (row["label"], row["label_en"]) == labels, "guide_identity", key)
        edition = Edition(key, identity["release"], labels, spec["total"], spec["detail"][0], guide)
        require(row["api_prefix"] == edition.prefix, "dataset_prefix", key)
        result.append(edition)
    return result


def _catalog(read: Read, edition: Edition) -> dict[str, tuple[str, str]]:
    catalog = {}
    for offset in range(0, edition.total, 100):
        page = json.loads(read(edition.prefix + "/v1/catalog", {"offset": offset, "limit": 100}))
        require(page["build_id"] == edition.detail_build and page["total"] == edition.total
                and page["limit"] == 100 and page["offset"] == offset
                and len(page["items"]) == min(100, edition.total - offset), "catalog_page", edition.key)
        for item in page["items"]:
            key = item["id"]
            require(re.fullmatch(r"[a-zA-Z0-9:_.~-]{1,384}", key) and ".." not in key
                    and key not in catalog and item["name"], "catalog_key", edition.key)
            if edition.guide_entry:
                require(key.split(":", 2)[-1].startswith(edition.key + "-") and item.get("name_en"),
                        "guide_owner", edition.key)
            catalog[key] = item["name"], item.get("name_en") or item["name"]
    require(catalog and len(catalog) == edition.total and
            (not edition.guide_entry or edition.guide_entry in catalog), "catalog_count", edition.key)
    return catalog


def _check(
    read: Read, expected: dict[str, dict], base: str, all_guides: bool,
) -> dict[str, Any]:
    registry = json.loads(read("/v1/datasets"))
    editions = _editions(registry, {k: v for k, v in expected.items() if k != "baseline"})
    discovery(read, base, editions)
    catalogs = {e.key: _catalog(read, e) for e in editions}
    counts = sitemaps(read, base, editions, catalogs)
    results = {}
    for edition in editions:
        catalog = catalogs[edition.key]
        for en in (False, True):
            check_directory(read, base, editions, edition, catalog, en)
        sample = [edition.guide_entry or next(iter(catalog))]
        keys = list(catalog) if edition.guide_entry and all_guides else sample
        citations = 0
        for key in keys:
            detail_path = f"{edition.prefix}/v1/entries/{quote(key, safe='')}/detail"
            detail = json.loads(read(detail_path))
            require(detail["build_id"] == edition.detail_build and detail["entry"]["entity_id"] == key,
                    "detail_binding", edition.key)
            if edition.guide_entry:
                entry = detail["entry"]
                require((entry["name_zh"], entry["name_en"]) == catalog[key], "guide_name", edition.key)
            for en in (False, True):
                citations += check_article(read, base, editions, edition, detail, en)
        results[edition.key] = {
            "entries": len(catalog), "directory_pages": 2, "article_pages": 2 * len(keys), "citations": citations,
        }
    require(json.loads(read("/v1/datasets")) == registry, "dataset_change")
    return {"passed": True, "datasets": results, **counts}


def check_public_pages(
    read: Read, expected: dict[str, dict], *, public_base_url: str, all_guides: bool = False,
) -> dict[str, Any]:
    """The advertised origin is only compared to page contents. Read receives local paths."""
    base = public_base_url.rstrip("/")
    try:
        url = urlsplit(base)
        require(url.hostname and url.username is None and url.password is None and not url.query and not url.fragment
                and (url.scheme == "https" or (url.scheme == "http" and url.hostname == "127.0.0.1"))
                and not re.search(r"[\s\\]|(?:^|/)\.\.?(?:/|$)", base), "public_base_url")
        return _check(read, expected, base, all_guides)
    except PublicPageError:
        raise
    except (KeyError, ValueError, IndexError, TypeError, AttributeError, ParseError, StopIteration) as error:
        raise PublicPageError("malformed_public_response") from error
