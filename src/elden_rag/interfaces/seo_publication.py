"""Build human-readable version labels and the corresponding public structured data."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from elden_rag.domain.guide import public_guide_url
from elden_rag.interfaces.seo_urls import PublicCatalog, _catalog_path


def catalog_version(edition: PublicCatalog, lang: str) -> str:
    en = lang == "en"
    parts: list[str] = []
    if edition.is_guide:
        parts.append("Independent guide, selected topics" if en else "独立玩法指南，部分收录")
        if edition.release:
            parts.append(("Guide edition " if en else "指南版本 ") + edition.release)
        return " · ".join(parts)
    if edition.dataset_id == "the-hollow-throne":
        parts.append("Standard mode" if en else "标准模式")
    if edition.release:
        parts.append(("Indexed release " if en else "收录版本 ") + edition.release)
    if edition.baseline:
        parts.append(("Base game " if en else "原版基线 ") + edition.baseline)
    if edition.scope == "excerpt":
        parts.append("Selected entries" if en else "部分收录")
    return " · ".join(parts)


def catalog_node(edition: PublicCatalog, base_url: str, lang: str) -> dict[str, Any]:
    url = base_url + _catalog_path(edition.dataset_id, lang)
    label = edition.label(lang)
    return {
        "@type": "CollectionPage", "@id": url, "url": url,
        "name": f"{label} Directory" if lang == "en" else f"{label}词条目录",
        "inLanguage": "en" if lang == "en" else "zh-CN",
        **({"version": edition.release} if edition.release else {}),
    }


def directory_schema(
    edition: PublicCatalog, *, base_url: str, lang: str, canonical: str, title: str,
    description: str, entries: list[tuple[str, str]], offset: int, total: int,
) -> dict[str, Any]:
    catalog = catalog_node(edition, base_url, lang)
    items = [
        {"@type": "ListItem", "position": offset + index, "name": label, "url": base_url + path}
        for index, (label, path) in enumerate(entries, start=1)
    ]
    return {
        "@context": "https://schema.org",
        **catalog, "@id": canonical, "url": canonical, "name": title, "description": description,
        **({"isPartOf": catalog} if canonical != catalog["url"] else {}),
        "mainEntity": {"@type": "ItemList", "numberOfItems": total, "itemListElement": items},
    }


def guide_citations(sections: list[Any]) -> list[dict[str, str]]:
    """Publish the same reviewed overview links in HTML and structured data."""
    citations: dict[str, dict[str, str]] = {}
    for section in sections:
        if not isinstance(section, dict) or section.get("kind") != "overview":
            continue
        for ref in section.get("source_refs") or ():
            if not isinstance(ref, dict):
                continue
            url = ref.get("url")
            if not isinstance(url, str) or not public_guide_url(url) or url in citations:
                continue
            citation = {"@type": "CreativeWork", "url": url, "name": urlsplit(url).netloc}
            revision = ref.get("revision")
            if (isinstance(revision, str) and re.fullmatch(r"[\w .’'·()+（）–-]{1,96}", revision)
                    and ".." not in revision and not re.search(r"[0-9a-f]{16,}", revision, re.I)):
                citation["version"] = revision
            citations[url] = citation
    return list(citations.values())
