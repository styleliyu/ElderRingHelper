"""Compose the existing public reading surface from a single entry-detail response.

Only the fields already presented by the article renderer are eligible. The
detail projection's provenance is for filtering, never a public JSON payload.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re
from typing import Any

from elden_rag.application.diff_presentation import project_public_dataset_diff_dict
from elden_rag.domain.guide import public_guide_url


_ORDER = (
    "mechanic", "starting_class", "weapon", "armor", "equipment", "spell",
    "acquisition", "skill", "overview", "dataset_diff", "relationship_summary",
)
_VISIBLE = ("available", "partial")
_LOCAL_SOURCES = {
    "local_regulation", "local_game_zh_text", "local_game_en_text", "eldenring-local-game",
    "eldenring-local-game-en", "original_game_dialogue", "original_game_lore", "original_game_character_text",
    "p10_local_original_game", "local_original_game", "local_original_game_geography",
    "p10_archipelago_vanilla_tables", "er_archipelago_locations", "vanilla_verified_marker",
    "detail_recipes", "detail_recipe_edges", "detail_recipe_ammo_candidates",
}
_GAME_SOURCES = {"eldenring", "vanilla", "convergence", "the-hollow-throne", "tht"}


def section_id(kind: str) -> str:
    # Match web/src/entry-detail/directory.ts, including the relationships disclosure.
    key = "relations" if kind == "relationship_summary" else kind
    return "section-" + key.replace("_", "-")


@dataclass(frozen=True, slots=True)
class EntryChapter:
    kind: str
    availability: str
    context: dict[str, Any]
    data: dict[str, Any]

    @property
    def section_id(self) -> str:
        return section_id(self.kind)


@dataclass(frozen=True, slots=True)
class GuideSource:
    url: str
    revision: str | None


@dataclass(frozen=True, slots=True)
class EntryReading:
    chapters: tuple[EntryChapter, ...] = ()
    guide_sources: tuple[GuideSource, ...] = ()

    def data(self, kind: str) -> dict[str, Any]:
        return next((chapter.data for chapter in self.chapters if chapter.kind == kind), {})

    @property
    def description(self) -> str:
        return self.data("overview").get("description", "")

    @property
    def summary(self) -> str:
        return " ".join(self.description.split())


def displayable(value: Any) -> bool:
    """Respect explicit restrictions on a previously projected field or source."""
    if not isinstance(value, dict):
        return False
    if (value.get("visibility", "public_only") not in ("public_only", "public")
            or value.get("display_allowed", True) is not True
            or value.get("publicly_releasable", True) is not True
            or value.get("reviewed", True) is not True
            or value.get("revoked", False) is not False
            or value.get("withdrawn", False) is not False):
        return False
    if "uses" in value:
        uses = value["uses"]
        if value.get("reviewed") is not True or not isinstance(uses, (list, tuple)) or "display" not in uses:
            return False
    # local-full is the existing mounted detail profile. Free-form local-use
    # notices and unknown restrictions cannot be treated as display permission.
    return value.get("usage_restrictions") in (None, "local-full", "public_only", "public")


def entry_displayable(detail: dict[str, Any]) -> bool:
    entry = detail.get("entry")
    return (displayable(detail) and displayable_record(entry) and bool(entry.get("entity_id"))
            and detail.get("status", "found") == "found")


def public_use_restricted(ref: Any) -> bool:
    """Recognize local source families and use notices, independently of citation quality."""
    if not isinstance(ref, dict):
        return False
    source = str(ref.get("source_id") or "").strip()
    family, _, locator = source.partition(":")
    if family in _LOCAL_SOURCES:
        return True
    # Some overlay rows inherit their proprietary license from the build. The
    # short form still identifies the game parameter table without its defaults.
    if family in _GAME_SOURCES and (
        ref.get("usage_restrictions") == "local-full"
        or locator.startswith(("CharaInitParam:", "regulation-bin/", "EquipParamWeapon:",
                               "ReinforceParamWeapon:", "SpEffectParam:"))
    ):
        return True
    notice = " ".join(str(ref.get("license") or "").casefold().split())
    return notice.startswith(("专有游戏", "游戏专有")) or any(
        phrase in notice for phrase in ("仅限本地", "本地只读", "仅供本机", "for local evaluation and display")
    )


def _sourced(value: dict[str, Any]) -> bool:
    refs = value.get("source_refs")
    if not isinstance(refs, list) or not refs:
        return False
    for ref in refs:
        if not displayable(ref):
            return False
        source = ref.get("source_id")
        if not isinstance(source, str) or not source.strip() or source.startswith("build:"):
            return False
        if public_use_restricted(ref):
            return False
    return True


def displayable_record(row: Any) -> bool:
    return (displayable(row) and row.get("availability", "available") in _VISIBLE
            and ("source_refs" not in row or _sourced(row)))


def _rows(values: Any) -> list[dict[str, Any]]:
    if not isinstance(values, list):
        return []
    return [row for row in values if displayable_record(row)]


def _conditions_visible(record: dict[str, Any]) -> bool:
    # Losing a prerequisite must not turn a conditional route into an unconditional one.
    for key in ("requirements", "prerequisites"):
        values = record.get(key)
        for condition in values if isinstance(values, list) else [values]:
            if isinstance(condition, dict) and not displayable_record(condition):
                return False
    return True


def _eligible_sections(detail: dict[str, Any], *, guide: bool) -> dict[str, dict[str, Any]]:
    allowed = ("overview", "evidence") if guide else (*_ORDER, "evidence")
    selected: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    for section in detail.get("sections") or ():
        if not isinstance(section, dict) or section.get("kind") not in allowed:
            continue
        kind = section["kind"]
        if kind == "relationship_summary" and detail["entry"].get("entity_type") == "boss":
            continue
        if kind in seen:
            # A duplicate could contain a withdrawn copy of the same chapter.
            selected.pop(kind, None)
            continue
        seen.add(kind)
        if not displayable(section):
            continue
        if kind == "acquisition" and section.get("availability") == "no_data" and section.get("data") is None:
            selected[kind] = section
        elif (section.get("availability") in _VISIBLE and displayable_record(section.get("data"))
              and _sourced(section)):
            selected[kind] = section
    return selected


def _english_description(
    evidence: dict[str, Any], entry: dict[str, Any], citations: dict[str, set[str]],
) -> str:
    candidates: set[tuple[int, str]] = set()
    guide = bool(citations)
    name = (entry.get("name_en") or "").strip().casefold()
    for item in _rows(evidence["data"].get("items")):
        if (item.get("language") != "en" or item.get("owner_entity_id") != entry.get("entity_id")
                or not item.get("source_refs") or any(ref not in evidence["source_refs"] for ref in item["source_refs"])):
            continue
        if guide and not all(ref.get("revision") in citations.get(ref.get("url"), ()) for ref in item["source_refs"]):
            continue
        kind = item.get("evidence_kind")
        if kind not in ((None, "Mod 玩法指南") if guide else (None, "物品说明", "人物说明")):
            continue
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        head, _, body = text.strip().partition("\n\n")
        if name and body.strip() and head.strip().casefold() in (name, name + " ashes"):
            text = body
        native = (item.get("source_summary") or "").startswith("游戏内英文文本")
        candidates.add((0 if native and not guide else 1, text.strip()))
    if not candidates:
        return ""
    best = min(rank for rank, _ in candidates)
    texts = [text for rank, text in candidates if rank == best]
    return texts[0] if len(texts) == 1 else ""


def _public_revision(revisions: set[str]) -> str | None:
    # An article may cite different revisions of the same page. Never
    # attribute the whole article to the first revision encountered.
    if len(revisions) != 1:
        return None
    revision, = revisions
    if (not re.fullmatch(r"[\w .’'·()+（）–-]{1,96}", revision)
            or ".." in revision or re.search(r"[0-9a-f]{16,}", revision, re.I)):
        return None
    return revision


def guide_display_text(entity_id: str, text: str) -> str:
    """Omit the importer's trailing record number and label its version scope for readers."""
    if entity_id.startswith("er:spirit_ash:reforged-guide-"):
        return re.sub(r" (?:骨灰编号|Spirit ash ID) [0-9]+\.\Z", "", text)
    if ":clever-guide-" in entity_id:
        text = re.sub(r" 同版参数表 (?=\d+(?:\.\d+)+ · 仅限(?:能力需求与)?重量\.(?: |$))", " 核对范围 ", text)
        text = re.sub(
            r" Same-release parameters (?=\d+(?:\.\d+)+ · (?:Weight|Requirements and weight) only\.(?: |$))",
            " Checked fields ", text,
        )
    return text


def _overview(
    sections: dict[str, dict[str, Any]], entry: dict[str, Any], *, guide: bool, lang: str,
) -> tuple[str, tuple[GuideSource, ...]]:
    section = sections.get("overview")
    if not section:
        return "", ()
    citations: dict[str, set[str]] = {}
    if guide:
        for ref in section["source_refs"]:
            url, revision = ref.get("url"), ref.get("revision")
            if isinstance(url, str) and public_guide_url(url) and isinstance(revision, str) and revision.strip():
                citations.setdefault(url, set()).add(revision)
        if not citations:
            return "", ()
    if lang == "en":
        evidence = sections.get("evidence")
        description = _english_description(evidence, entry, citations) if evidence else ""
    else:
        description = section["data"].get("description")
    if not isinstance(description, str) or not description.strip():
        return "", ()
    description = description.strip()
    if guide:
        description = guide_display_text(entry["entity_id"], description)
    return description, tuple(GuideSource(url, _public_revision(revs)) for url, revs in citations.items())


def _comparison(
    data: dict[str, Any], dataset_id: str, lang: str, description: str,
    target_visible: Callable[[str, str], bool] | None,
) -> dict[str, Any]:
    if dataset_id == "eldenring" or data.get("dataset_id") != dataset_id:
        return {}
    items = data.get("diff_items", [])
    rows = _rows(items)
    visible = [
        row for row in rows
        if row.get("field") != "description" or (
            lang == "zh" and description and row.get("mod_value") == description
            and not row.get("vanilla_value")
        )
    ]
    if not visible and (items or (not description and data.get("coverage_kind") in (
        "description", "description_and_parameters",
    ))):
        return {}
    comparison = project_public_dataset_diff_dict({**data, "diff_items": visible})
    # A missing status projects as partial, but only an explicit status can support a citation.
    target = data.get("paired_entity_id")
    if (data.get("paired_dataset_id") == "eldenring" and data.get("status") in ("modified", "unchanged", "partial")
            and isinstance(target, str) and re.fullmatch(r"er:[a-z_]+:[0-9]+", target)
            and target_visible is not None and target_visible("eldenring", target)):
        return comparison
    return {key: value for key, value in comparison.items() if not key.startswith("paired_")}


def compose_entry(
    detail: dict[str, Any], *, dataset_id: str, lang: str, guide: bool,
    target_visible: Callable[[str, str], bool] | None = None,
    all_configurations: bool = False,
) -> EntryReading:
    """Apply visibility and language before producing chapters, previews or counts."""
    entry = detail.get("entry")
    if (not entry_displayable(detail) or guide != (entry.get("subcategory") == "mod_guide")
            or guide != dataset_id.endswith("-guide")):
        return EntryReading()
    sections = _eligible_sections(detail, guide=guide)
    description, sources = _overview(sections, entry, guide=guide, lang=lang)
    chapters = []
    for kind in _ORDER:
        section = sections.get(kind)
        if not section:
            continue
        data = section.get("data") or {}
        if data.get("dataset_id", dataset_id) != dataset_id:
            continue
        if kind == "overview":
            if not description:
                continue
            data = {"description": description}
        elif kind == "dataset_diff":
            data = _comparison(data, dataset_id, lang, description, target_visible)
            if not data:
                continue
        else:
            data = dict(data)
            if "stats" in data and isinstance(data["stats"], list):
                # The public table covers the first configuration only. Do not
                # silently relabel a later configuration when that row is withdrawn.
                data["stats"] = _rows(data["stats"] if all_configurations else data["stats"][:1])
            for key in ("records", "relations", "items", "equipment", "guide_items",
                        "rules", "thresholds", "related_entities"):
                if key in data:
                    rows = _rows(data[key])
                    if target_visible is not None:
                        rows = [
                            row for row in rows
                            if not (target := row.get("target_entity_id") or row.get("entity_id")
                                    or row.get("source_entity_id"))
                            or target_visible(dataset_id, target)
                        ]
                    data[key] = rows
            if kind == "acquisition" and section["availability"] != "no_data":
                data["records"] = [row for row in data.get("records", ()) if _conditions_visible(row)]
                if not data["records"]:
                    continue
        chapters.append(EntryChapter(kind, section["availability"], section.get("context") or {}, data))
    return EntryReading(tuple(chapters), sources)
