"""Canonical URLs and localized names shared by public pages and discovery routes."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import os
import re
from urllib.parse import quote

from fastapi import FastAPI, Request

from .entry_access import DatasetBinding


_SITE_NAME = "交界地手记 · 艾尔登法环资料库"
_SITE_NAME_EN = "Lands Between Compendium · Elden Ring Knowledge Base"
_DATASET_LABELS = {
    "eldenring": "游戏原版",
    "convergence": "法魂 Mod（The Convergence）",
    "the-hollow-throne": "重回巅峰 Mod（The Hollow Throne）",
    "reforged": "法环重铸 Mod（ELDEN RING Reforged）",
}
_DATASET_LABELS_EN = {
    "eldenring": "Base Game",
    "convergence": "The Convergence Mod",
    "the-hollow-throne": "The Hollow Throne Mod",
    "reforged": "ELDEN RING Reforged",
}


def _public_base_url(request: Request) -> str:
    configured = os.environ.get("ELDEN_RAG_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if configured:
        return configured
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    if proto not in {"http", "https"}:
        proto = request.url.scheme
    host = request.url.netloc
    return f"{proto}://{host}".rstrip("/")


def _dataset_label(dataset_id: str, lang: str = "zh") -> str:
    if lang == "en":
        return _DATASET_LABELS_EN.get(dataset_id, dataset_id)
    return _DATASET_LABELS.get(dataset_id, dataset_id)


def _with_lang(path: str, lang: str) -> str:
    if lang != "en":
        return path
    sep = "&" if "?" in path else "?"
    return f"{path}{sep}lang=en"


def _entry_path(dataset_id: str, entity_id: str, lang: str = "zh") -> str:
    encoded = quote(entity_id, safe="")
    base = f"{_catalog_path(dataset_id)}{encoded}"
    return _with_lang(base, lang)


def _catalog_path(dataset_id: str, lang: str = "zh") -> str:
    base = "/entries/" if dataset_id == "eldenring" else f"/datasets/{dataset_id}/entries/"
    return _with_lang(base, lang)


def _spa_entry_url(dataset_id: str, entity_id: str, lang: str = "zh") -> str:
    return f"{_spa_home_url(dataset_id, lang)}#/entry/{quote(entity_id, safe='')}"


def _spa_home_url(dataset_id: str, lang: str = "zh") -> str:
    params = []
    if dataset_id != "eldenring":
        params.append(f"dataset={quote(dataset_id, safe='')}")
    if lang == "en":
        params.append("lang=en")
    query = f"?{'&'.join(params)}" if params else ""
    return f"/ui/{query}"


@dataclass(frozen=True, slots=True)
class PublicCatalog:
    dataset_id: str
    release: str | None = None
    scope: str | None = None
    baseline: str | None = None
    label_zh: str | None = None
    label_en: str | None = None
    entry_visible: Callable[[str], bool] | None = field(default=None, compare=False, repr=False)
    binding: DatasetBinding | None = field(default=None, compare=False, repr=False)

    @property
    def is_guide(self) -> bool:
        return self.scope == "excerpt" and self.dataset_id.endswith("-guide")

    def label(self, lang: str) -> str:
        localized = self.label_en if lang == "en" else self.label_zh
        return localized or _dataset_label(self.dataset_id, lang)

    def can_link(self, entity_id: str) -> bool:
        if self.binding is not None and (
            not self.binding.catalog_available()
            or getattr(self.binding.app.state, "knowledge_facade", None) is None
            or listed_article(self.binding.app.state.catalog_service, entity_id) is None
        ):
            return False
        return self.entry_visible is None or self.entry_visible(entity_id)


def listed_article(catalog: object, entity_id: str) -> str | None:
    """Use the live catalogue's canonical membership without loading entry details."""
    if getattr(catalog, "_closed", False) is True:
        return None
    return article_membership(catalog, entity_id)


def article_membership(catalog: object, entity_id: str) -> str | None:
    """Resolve a member in a materialized catalogue. The caller owns its lifetime check."""
    if not catalog or not isinstance(entity_id, str) or not entity_id:
        return None
    resolve = getattr(catalog, "article_for_member", None)
    article = resolve(entity_id) if callable(resolve) else entity_id
    if not article:
        return None
    members = getattr(catalog, "member_ids", None)
    if isinstance(members, Mapping):
        group = members.get(article)
        if not group or article not in group or entity_id not in group:
            return None
    return article


def current_catalogs(app: FastAPI, *, dataset_id: str | None = None) -> tuple[PublicCatalog, ...]:
    """Keep the original edition objects used by chapter and guide permission checks."""
    catalogs = getattr(app.state, "public_catalogs", None)
    if catalogs is None:
        return tuple(item for item in mounted_catalogs(app) if dataset_id is None or item.dataset_id == dataset_id)
    return tuple(
        item for item in catalogs if (dataset_id is None or item.dataset_id == dataset_id)
        and (item.binding is None or item.binding.catalog_available())
    )


def _public_guide_label(label: str | None) -> str | None:
    if not label or ".." in label or re.search(r"[a-f0-9]{16,}", label, re.I):
        return None
    return label if re.fullmatch(r"[\w .’'·×()（）–-]{1,120}", label) else None


def _public_release(release: str) -> str | None:
    # Public release labels are version codes. Private file names and paths stay in manifests.
    if re.fullmatch(r"(?:[a-z]+[0-9]*-)?[a-f0-9]{16,}", release, flags=re.I) or ".." in release:
        return None
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,95}(?:/regulation-[0-9]{1,12})?", release):
        return release
    return None


def mounted_catalogs(app: FastAPI) -> tuple[PublicCatalog, ...]:
    """Share only the visible versions of the catalog services that opened successfully."""
    publications = getattr(app.state, "dataset_publications", {})
    mounts = {"eldenring": app, **getattr(app.state, "dataset_apps", {})}
    visible = []
    for key, child in mounts.items():
        binding = DatasetBinding.capture(app, key, child)
        if not binding.catalog_available():
            continue
        publication = publications.get(key)
        if publication is None or publication.identity.dataset != key:
            visible.append(PublicCatalog(key, binding=binding))
            continue
        baseline = publication.baseline
        guide = publication.scope == "excerpt" and key.endswith("-guide")
        visible.append(PublicCatalog(
            key, _public_release(publication.identity.release), publication.scope,
            _public_release(baseline.release) if baseline else None,
            _public_guide_label(getattr(child.state, "guide_label", None)) if guide else None,
            _public_guide_label(publication.label_en) if guide else None,
            binding=binding,
        ))
    return tuple(visible)
