"""Chinese passages owned by one locally readable biography or mechanic."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping
import json
import re

from elden_rag.application.entry_detail_service import EntryDetailNotFound, EntryDetailService
from elden_rag.application.mechanic_presentation import project_mechanic
from elden_rag.domain.entry_detail import BiographySection, EntryDetailRequest, MechanicSection
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.reading_mentions import chapter_rows


_OTHER_VERSION = re.compile(r"原版|旧版|上一版|前一版|旧攻略|未实装|未采用")
_SKILL_LIST = re.compile(r"战技[：:][^。！？；\n]*[「“]$")


def chapter_target_allowed(label: str, text: str, start: int, literal: str, target_type: str) -> bool:
    # A Mod can give a combo the name of a spell. A quoted skill in an
    # explicitly labelled move list must not link to that spell.
    if (label in {"规则说明", "规则效果"} and target_type != "skill"
            and text.startswith(("」", "”"), start + len(literal))):
        return not _SKILL_LIST.search(text[:start])
    return True


def _biography(
    section: BiographySection, owner: str, reader: EntryDetailService,
) -> Iterator[tuple[str, str]]:
    data = section.data
    if not data:
        return
    for paragraph in data.paragraphs:
        yield "人物介绍", paragraph.strip()
    # The detail page can replace soldier gear with curated character lore.
    # Use the actual selected excerpts whenever that projection can run.
    if any(reader._is_minion_gear_excerpt(item.title, item.text) for item in data.excerpts):
        detail = reader.get_detail(EntryDetailRequest(entity_id=owner, include=("biography",)))
        if (detail.profile != "local-full" or detail.build_id != reader.build_id
                or detail.entry.entity_id != owner or len(detail.sections) != 1):
            return
        current = detail.sections[0]
        if (not isinstance(current, BiographySection) or current.availability not in {"available", "partial"}
                or not current.data or current.source_refs != section.source_refs):
            return
        data = current.data
    for excerpt in data.excerpts:
        yield "游戏原文", excerpt.text.strip()


def _mechanic(section: MechanicSection, dataset: str) -> Iterator[tuple[str, str]]:
    if not section.data or section.data.dataset_id != dataset or section.data.evidence_level == "pending":
        return
    data = project_mechanic(section.data)
    if data.summary:
        yield "机制说明", data.summary.strip()
    for rule in data.rules:
        yield "规则说明", rule.description.strip()
        if rule.effect:
            yield "规则效果", "效果：" + rule.effect.strip()


def chapter_passages(
    repo: DetailReadOnlyRepository, reader: EntryDetailService, dataset: str, owners: Mapping[str, str],
) -> Iterator[tuple[str, str, str]]:
    if (reader.search_service.repository is not repo or reader.build_id != repo.build_id
            or reader.profile != "local-full" or reader.serving_dataset_id != dataset
            or dataset not in {"eldenring", "convergence", "the-hollow-throne"}):
        return
    for key, kind, encoded in chapter_rows(repo):
        if key not in owners:
            continue
        try:
            raw = json.loads(encoded)
            if not isinstance(raw, dict) or raw.get("kind") != kind:
                continue
            if kind == "biography" and owners[key] in {"character", "creature", "boss", "npc"}:
                section = BiographySection.model_validate(raw)
                paragraphs = _biography(section, key, reader)
            elif kind == "mechanic" and owners[key] == "mechanic":
                section = MechanicSection.model_validate(raw)
                paragraphs = _mechanic(section, dataset)
            else:
                continue
            versions = {ref.game_version for ref in section.source_refs if ref.game_version}
            if section.context.game_version:
                versions.add(section.context.game_version)
            if section.availability not in {"available", "partial"} or len(versions) > 1:
                continue
            fields = Counter(paragraphs)
        except (EntryDetailNotFound, ValueError):
            continue
        for (label, text), count in fields.items():
            if (count == 1 and reader._safe_text(text) == text and reader._evidence_language(text) == "zh"
                    and not _OTHER_VERSION.search(text)):
                yield key, label, text
