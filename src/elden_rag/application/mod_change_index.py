"""Browse changes backed by the current Mod's own readable article sections."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Literal, get_args

from pydantic import ValidationError

from elden_rag.application.catalog import CatalogService
from elden_rag.application.diff_presentation import project_public_dataset_diff_section, resolve_diff_spec
from elden_rag.application.entry_chapters import displayable
from elden_rag.domain.entry_detail import DatasetDiffItem, DatasetDiffSection
from elden_rag.domain.p0 import StrictModel
from elden_rag.retrieval.base import normalize_query


ChangeKind = Literal[
    "all", "added", "modified", "skill", "scaling", "requirement", "attack", "defense",
    "cost", "passive", "description",
]
_ORDER = get_args(ChangeKind)
MOD_DATASETS = frozenset({"convergence", "the-hollow-throne"})
ORIGINAL_ID = r"^er:(?:accessory|class|gem|goods|npc|place|protector|skill|weapon):[0-9]{1,12}$"


class ModChangeExample(StrictModel):
    label: str
    before: str
    after: str


class ModChangeItem(StrictModel):
    entity_id: str
    name_zh: str
    original_id: str | None
    original_name: str | None
    entity_type: str
    status: Literal["added", "modified"]
    kinds: tuple[ChangeKind, ...]
    labels: tuple[str, ...]
    has_fields: bool
    examples: tuple[ModChangeExample, ...]


class ModChangePage(StrictModel):
    dataset_id: str
    build_id: str
    entity_type: str
    entity_types: tuple[str, ...]
    entity_type_counts: dict[str, int]
    kind: ChangeKind
    kinds: tuple[ChangeKind, ...]
    kind_counts: dict[ChangeKind, int]
    q: str
    original_id: str | None
    total: int
    offset: int
    limit: int
    items: tuple[ModChangeItem, ...]
    next_offset: int | None


def _field_kind(item: DatasetDiffItem) -> str | None:
    if item.field in ("default_skill", "isSpecialSwordArt"):
        return "skill"
    if item.field.startswith("scaling."):
        return "scaling"
    if item.field in ("passive_effect", "effects"):
        return "passive"
    if item.field == "description":
        return "description"
    if item.category in ("requirement", "attack", "defense", "cost"):
        return item.category
    return None


def _local_section(records: tuple[dict, ...], owner: str, version: str) -> DatasetDiffSection | None:
    matches = [record for record in records if record.get("kind") == "dataset_diff"]
    if len(matches) != 1 or not displayable(matches[0]):
        return None
    try:
        section = DatasetDiffSection.model_validate(matches[0])
    except ValidationError:
        return None
    data = section.data
    if (section.availability not in ("available", "partial") or data is None
            or data.dataset_id != owner or data.paired_dataset_id != "eldenring"
            or data.status not in ("added", "modified")
            or (data.status == "added" and data.paired_entity_id is not None)):
        return None
    # Convergence cites the Mod release separately from the regulation revision.
    edition = version.partition("/regulation-")[0] if owner == "convergence" else version
    allowed = {edition}
    if owner == "convergence":
        allowed.update(("eldenring-local", f"eldenring-local vs {edition}"))
    versions = {ref.game_version for ref in section.source_refs}
    if (not edition or section.context.game_version not in (None, edition)
            or edition not in versions or not versions <= allowed
            or any(ref.kind != "fact" or ref.usage_restrictions != "local-full" for ref in section.source_refs)):
        return None
    return section


def _has_comparison(section: DatasetDiffSection, member: str, version: str) -> bool:
    """Only quote a comparison cited on this article. It grants no cross-library pairing."""
    data = section.data
    if (not data or data.status != "modified" or data.paired_dataset_id != "eldenring"
            or not re.fullmatch(ORIGINAL_ID, data.paired_entity_id or "")):
        return False
    edition = version.partition("/regulation-")[0] if data.dataset_id == "convergence" else version
    owner = f"dataset-diff:{data.dataset_id}:"
    citations = [(ref.source_id, ref.game_version) for ref in section.source_refs if ref.source_id.startswith(owner)]
    if citations != [(owner + member, edition)]:
        return False
    # Convergence has a separate base citation. The Hollow Throne records both values in one source.
    baseline = [(ref.source_id, ref.game_version) for ref in section.source_refs
                if ref.source_id.startswith("dataset-diff:eldenring:")]
    if data.dataset_id == "the-hollow-throne":
        return not baseline
    return baseline == [(f"dataset-diff:eldenring:{data.paired_entity_id}", "eldenring-local")]


def _original_name(name: str | None) -> str | None:
    if (not name or len(name) > 96 or name != name.strip() or not re.search(r"[\u4e00-\u9fff]", name)
            or not re.fullmatch(r"(?:[\u4e00-\u9fff0-9０-９（）“”：·【】，！＋？]|（[a-zA-Z ]+）)+", name)):
        return None
    return name


def _example(item: DatasetDiffItem) -> tuple[str, str] | None:
    spec = resolve_diff_spec(item.field)
    if not spec or spec.label_zh != item.label or spec.unit != item.unit:
        return None
    values = []
    for value in (item.vanilla_value, item.mod_value):
        if (spec.value_kind in ("number", "percent", "scaling_coeff") and type(value) in (int, float)
                and abs(value) < 2**53):
            values.append(f"{value}{item.unit or ''}")
        elif (spec.value_kind in ("bool", "bool_inverted", "gem_mount", "affinity_id",
                                  "skill_id", "passive_text", "effects_value")
              and isinstance(value, str) and re.fullmatch(r"[\u4e00-\u9fff][\u4e00-\u9fff0-9·：、（）+%％.-]{0,23}", value)):
            values.append(value)
        else:
            return None
    if values[0] == values[1]:
        return None
    return values[0], values[1]


@dataclass(frozen=True, slots=True)
class _Field:
    group: str | None
    label: str
    values: tuple[str, str] | None = None


@dataclass(frozen=True, slots=True)
class _Change:
    entity_id: str
    name: str
    original_id: str | None
    original_name: str | None
    search_names: tuple[str, ...]
    entity_type: str
    status: Literal["added", "modified"]
    kinds: tuple[ChangeKind, ...]
    fields: tuple[_Field, ...]
    has_fields: bool

    def item(self, kind: ChangeKind) -> ModChangeItem:
        show_all = kind in ("all", "modified") or (kind == "skill" and self.entity_type == "skill")
        selected = [field for field in self.fields if show_all or field.group == kind]
        labels = Counter(field.label for field in selected)
        examples = []
        for field in selected:
            if field.values and labels[field.label] == 1:
                before, after = field.values
                examples.append(ModChangeExample(label=field.label, before=before, after=after))
                if len(examples) == 2:
                    break
        return ModChangeItem(
            entity_id=self.entity_id, name_zh=self.name, entity_type=self.entity_type,
            original_id=self.original_id, original_name=self.original_name,
            status=self.status, kinds=self.kinds, labels=tuple(labels)[:3], has_fields=self.has_fields,
            examples=tuple(examples),
        )


class ModChangeIndex:
    def __init__(self, catalog: CatalogService, dataset_id: str) -> None:
        repo = catalog.repository
        if (dataset_id not in MOD_DATASETS or repo.public_only or repo.is_mod_guide
                or catalog.build_id != repo.build_id):
            raise ValueError("unavailable comparison reader")
        self.dataset_id = dataset_id
        self.build_id = repo.build_id
        version = repo.manifest["options"]["detail_game_version"]
        candidates = {
            eid: status for eid, status in repo.iter_catalog_mod_diff() if status in ("added", "modified")
        }
        changes = []
        available = {"all"}
        # A folded catalogue facet can describe a sibling. Only the article's own
        # section can supply a link, its status and the fields visible at that link.
        for row in catalog._sorted_rows:
            eid = row["id"]
            if (eid not in candidates or catalog.article_for_member(eid) != eid
                    or not displayable(row) or not row["name"] or row["name"] == eid):
                continue
            section = _local_section(repo.enrichments_for_entity(eid), dataset_id, version)
            if section is None:
                continue
            projected = project_public_dataset_diff_section(
                section, entity_lookup=repo.get_entity, enrichments=repo.enrichments_for_entity,
            )
            data = projected.data
            if data is None or data.status != candidates[eid]:
                continue
            cited = _has_comparison(projected, eid, version)
            original = _original_name(data.paired_name_zh) if cited else None
            search_names = tuple(normalize_query(name) for name in dict.fromkeys((row["name"], original)) if name)
            fields = []
            for item in data.diff_items:
                label = item.label
                if item.field == "passive_effect" and item.delta in ("新增说明", "移除说明"):
                    label = item.delta
                fields.append(_Field(_field_kind(item), label, _example(item) if cited else None))
            if data.coverage_kind in ("description", "description_and_parameters"):
                fields = [_Field("description", "说明文本")]
            kinds = {data.status}
            if row["type"] == "skill":
                kinds.add("skill")
            kinds.update(field.group for field in fields if field.group)
            changes.append(_Change(
                entity_id=eid, name=row["name"], original_id=data.paired_entity_id if original else None,
                original_name=original, search_names=search_names, entity_type=row["type"], status=data.status,
                kinds=tuple(k for k in _ORDER if k in kinds), fields=tuple(fields), has_fields=bool(data.diff_items),
            ))
            available.update(kinds)
        if not changes:
            raise ValueError("no readable Mod changes")
        self._changes = tuple(changes)
        self.kinds = tuple(k for k in _ORDER if k in available)
        self.entity_types = tuple(sorted({change.entity_type for change in changes}))

    def page(
        self, kind: ChangeKind, q: str, offset: int, limit: int, entity_type: str = "all",
        original_id: str | None = None,
    ) -> ModChangePage:
        if (kind not in _ORDER or not 0 <= offset <= 100_000 or not 1 <= limit <= 40
                or (entity_type != "all" and entity_type not in self.entity_types)
                or (original_id is not None and not re.fullmatch(ORIGINAL_ID, original_id))
                or len(q) > 64 or (q and not q.isprintable())):
            raise ValueError("invalid change page")
        query = normalize_query(q)
        kind_counts = dict.fromkeys(self.kinds, 0)
        type_counts = dict.fromkeys(("all", *self.entity_types), 0)
        end = offset + limit
        total = 0
        items = []
        # Each selector shows what choosing that value would return under the other filters.
        for change in self._changes:
            if original_id is not None and original_id != change.original_id:
                continue
            if query and not any(query in name for name in change.search_names):
                continue
            by_type = entity_type == "all" or change.entity_type == entity_type
            by_kind = kind == "all" or kind in change.kinds
            if by_type:
                kind_counts["all"] += 1
                for key in change.kinds:
                    kind_counts[key] += 1
            if by_kind:
                type_counts["all"] += 1
                type_counts[change.entity_type] += 1
            if by_type and by_kind:
                if offset <= total < end:
                    items.append(change.item(kind))
                total += 1
        return ModChangePage(
            dataset_id=self.dataset_id, build_id=self.build_id, kinds=self.kinds,
            kind=kind, kind_counts=kind_counts, entity_type=entity_type, entity_types=self.entity_types,
            entity_type_counts=type_counts, q=q, original_id=original_id, total=total, offset=offset, limit=limit,
            items=tuple(items), next_offset=end if end < total else None,
        )
