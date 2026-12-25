"""Build human-readable version labels and the corresponding public structured data."""
from __future__ import annotations

from typing import Any

from elden_rag.interfaces.seo_urls import PublicCatalog, _catalog_path, _dataset_label


def catalog_version(edition: PublicCatalog, lang: str) -> str:
    en = lang == "en"
    parts: list[str] = []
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
    label = _dataset_label(edition.dataset_id, lang)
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
