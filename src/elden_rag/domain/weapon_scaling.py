"""Verified menu grade tables and intrinsic weapon coefficients for one release."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import math
import re
from typing import Any
import unicodedata

from elden_rag.domain.answer import EvidenceSourceRef


ATTRIBUTES = frozenset({"strength", "dexterity", "intelligence", "faith", "arcane"})
_FIELDS = frozenset({"scaling_grades", "scaling_coefficients", "scaling_source_id",
                     "scaling_revision", "scaling_thresholds"})


class ScalingUnavailable(ValueError):
    """An explicit selection cannot be verified against this detail build."""


@dataclass(frozen=True, slots=True)
class ScalingLayout:
    dataset: str
    source_id: str
    source_version: str
    menu_ref: str
    grades: tuple[str, ...]


# The Convergence mechanic was published with its Mod revision, while its
# equipment carries the matching regulation revision as well.
_LAYOUTS = {
    "1.17.1": ScalingLayout(
        "eldenring", "er:mechanic:vanilla-weapon-scaling", "1.17.1",
        "vanilla:MenuValueTableParam:100..106", tuple("SABCDE-"),
    ),
    "convergence-3.0.2.0/regulation-11711000": ScalingLayout(
        "convergence", "er:mechanic:conv-reinforcement-and-scaling", "convergence-3.0.2.0",
        "convergence:MenuValueTableParam:100..108", ("S++", "S+", *"SABCDE-"),
    ),
    "tht-1.17.1-2026.09.28/regulation-11711000": ScalingLayout(
        "the-hollow-throne", "er:mechanic:tht-scaling-20-tiers",
        "tht-1.17.1-2026.09.28/regulation-11711000",
        "tht:MenuValueTableParam:100..119",
        ("U", *(grade + suffix for grade in "SABCDE" for suffix in ("+", "", "-")), "-"),
    ),
}


def scaling_layout(version: str) -> ScalingLayout:
    layout = _LAYOUTS.get(version)
    if layout is None:
        raise ScalingUnavailable("unsupported_scaling_version")
    return layout


def _raw(coefficient: Any) -> float | None:
    if type(coefficient) not in (int, float):
        return None
    try:
        value = coefficient * 100.0
    except OverflowError:
        return None
    if value < 0 or not math.isfinite(value):
        return None
    # The extractor computes (base * rate) / 100. Undo only binary round-off
    # near an integer (e.g. 1.2599999999999998), never display rounding.
    nearest = round(value)
    return float(nearest) if abs(value - nearest) <= 2 * math.ulp(value) else value


@dataclass(frozen=True, slots=True)
class ScalingTable:
    layout: ScalingLayout
    revision: str
    minima: tuple[int, ...]

    def grade_filter(self, terms: Mapping[str, str]) -> Callable[[Mapping[str, Any]], bool]:
        """Reject definite misses cheaply, preserving unknowns for verification."""
        bands = []
        for attribute, term in terms.items():
            index = self.layout.grades.index(term.removeprefix(">="))
            upper = self.minima[index - 1] if index and not term.startswith(">=") else None
            bands.append((attribute, self.minima[index], upper))

        def possible(row: Mapping[str, Any]) -> bool:
            coefficients = row.get("scaling_coefficients")
            if not isinstance(coefficients, Mapping):
                return True
            for attribute, minimum, upper in bands:
                value = _raw(coefficients.get(attribute))
                if value is not None and (value < minimum or (upper is not None and value >= upper)):
                    return False
            return True

        return possible

    def project(self, coefficients: object, attributes: Sequence[str]) -> dict[str, Any] | None:
        if not isinstance(coefficients, Mapping) or not attributes:
            return None
        grades, thresholds = {}, {}
        for attribute in attributes:
            value = _raw(coefficients.get(attribute))
            if attribute not in ATTRIBUTES or value is None:
                return None
            index = next(i for i, minimum in enumerate(self.minima) if value >= minimum)
            grades[attribute] = self.layout.grades[index]
            thresholds[attribute] = {
                "record_id": str(100 + index), "minimum": self.minima[index],
                "exclusive_upper": self.minima[index - 1] if index else None,
            }
        return {
            "scaling_source_id": self.layout.source_id, "scaling_revision": self.revision,
            "scaling_grades": grades, "scaling_thresholds": thresholds,
            "scaling_coefficients": {attribute: coefficients[attribute] for attribute in attributes},
        }


def _minimum(row: Any, grade: str, index: int, upper: int | None) -> int:
    if not isinstance(row, Mapping) or row.get("value_display") != f"MenuValueTableParam#{100 + index}":
        raise ScalingUnavailable("invalid_scaling_row")
    label = row.get("label")
    if not isinstance(label, str) or unicodedata.normalize("NFKC", label) not in (grade, f"{grade} ({grade})"):
        raise ScalingUnavailable("invalid_scaling_label")
    display = row.get("range_display")
    if grade == "-" and display == "= 0" and upper == 1:
        return 0
    pattern = r">= ([1-9][0-9]{0,8})" if upper is None else rf"([1-9][0-9]{{0,8}}) – {upper - 1}"
    match = re.fullmatch(pattern, display) if isinstance(display, str) else None
    if not match or grade == "-" or (upper is not None and int(match[1]) >= upper):
        raise ScalingUnavailable("invalid_scaling_interval")
    return int(match[1])


def parse_scaling_table(layout: ScalingLayout, section: object, revision: str) -> ScalingTable:
    if not isinstance(section, Mapping):
        raise ScalingUnavailable("invalid_scaling_section")
    data, context, refs = section.get("data"), section.get("context"), section.get("source_refs")
    if (section.get("kind") != "mechanic" or section.get("availability") != "available"
            or not isinstance(context, Mapping) or context.get("game_version") != layout.source_version
            or context.get("context") != "shared" or context.get("affinity") is not None
            or context.get("upgrade_level") is not None or not isinstance(data, Mapping)
            or data.get("dataset_id") != layout.dataset or data.get("mode") != "standard"
            or data.get("evidence_level") != "game_param" or not isinstance(refs, list)):
        raise ScalingUnavailable("unverified_scaling_section")
    menu = [ref for ref in refs if isinstance(ref, Mapping) and isinstance(ref.get("source_id"), str)
            and ":MenuValueTableParam:" in ref["source_id"]]
    if (len(menu) != 1 or menu[0]["source_id"] != layout.menu_ref or menu[0].get("kind") != "fact"
            or menu[0].get("game_version") != layout.source_version
            or menu[0].get("revision") != layout.source_version):
        raise ScalingUnavailable("unverified_scaling_source")
    rows = data.get("thresholds")
    if not isinstance(rows, list) or len(rows) != len(layout.grades):
        raise ScalingUnavailable("incomplete_scaling_table")
    minima: list[int] = []
    for index, grade in enumerate(layout.grades):
        minima.append(_minimum(rows[index], grade, index, minima[-1] if minima else None))
    return ScalingTable(layout, revision, tuple(minima))


def requires_source_rows(selected: Mapping[str, str | int] | None) -> bool:
    return bool(selected and (selected.get("upgrade_level") == "max"
                              or any(key.startswith("scaling.") for key in selected)))


def scaling_terms(selected: Mapping[str, str | int], layout: ScalingLayout) -> dict[str, str]:
    terms = {}
    for key, value in selected.items():
        if key.startswith("scaling."):
            attribute = key.removeprefix("scaling.")
            if (attribute not in ATTRIBUTES or not isinstance(value, str)
                    or value.removeprefix(">=") not in layout.grades[:-1]):
                raise ScalingUnavailable("unsupported_scaling_grade")
            terms[attribute] = value
    return terms


def grades_match(grades: Mapping[str, str], terms: Mapping[str, str], layout: ScalingLayout) -> bool:
    for attribute, target in terms.items():
        grade = grades.get(attribute)
        if grade not in layout.grades:
            return False
        if target.startswith(">="):
            if layout.grades.index(grade) > layout.grades.index(target[2:]):
                return False
        elif grade != target:
            return False
    return True


def _layout_for_row(row: Mapping[str, Any]) -> ScalingLayout | None:
    return next((layout for layout in _LAYOUTS.values() if layout.source_id == row.get("scaling_source_id")), None)


def scaling_pointer(row: Mapping[str, Any]) -> EvidenceSourceRef | None:
    """Only expose a pointer for internally consistent, release-specific bands."""
    layout = _layout_for_row(row)
    grades, coefficients, bands, revision = (row.get(key) for key in (
        "scaling_grades", "scaling_coefficients", "scaling_thresholds", "scaling_revision"))
    if (not layout or not isinstance(grades, Mapping) or not grades or not grades.keys() <= ATTRIBUTES
            or not isinstance(bands, Mapping) or not isinstance(coefficients, Mapping)
            or grades.keys() != coefficients.keys() or grades.keys() != bands.keys()
            or not isinstance(revision, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", revision)):
        return None
    records = set()
    for attribute, grade in grades.items():
        value, band = _raw(coefficients[attribute]), bands[attribute]
        if value is None or grade not in layout.grades[:-1] or not isinstance(band, Mapping):
            return None
        index = layout.grades.index(grade)
        minimum, upper = band.get("minimum"), band.get("exclusive_upper")
        if (band.keys() != {"record_id", "minimum", "exclusive_upper"} or type(minimum) is not int
                or minimum <= 0 or value < minimum or band["record_id"] != str(index + 100)
                or (index == 0 and upper is not None)
                or (index != 0 and (type(upper) is not int or value >= upper))):
            return None
        records.add(band["record_id"])
    return EvidenceSourceRef(kind="fact", source_id=layout.source_id, revision=revision, dataset=layout.dataset,
                             table="MenuValueTableParam", record_ids=tuple(sorted(records)))


def scaling_fact(
    row: Mapping[str, Any], game_version: str, sources: Sequence[EvidenceSourceRef],
) -> dict[str, Any] | None:
    extra = {}
    if "is_max_upgrade" in row:
        level = row.get("upgrade_level")
        if row["is_max_upgrade"] is not True or type(level) is not int or level <= 0:
            return None
        extra["is_max_upgrade"] = True
    if _FIELDS.intersection(row):
        pointer = scaling_pointer(row)
        if (pointer is None or pointer not in sources or _layout_for_row(row) != _LAYOUTS.get(game_version)):
            return None
        extra.update({key: row[key] for key in _FIELDS})
    if extra and not {"EquipParamWeapon", "ReinforceParamWeapon"} <= {ref.table for ref in sources}:
        return None
    return extra


def matches_source_selection(row: Mapping[str, Any], selected: Mapping[str, str | int]) -> bool:
    if selected.get("upgrade_level") == "max" and (
        row.get("is_max_upgrade") is not True or type(row.get("upgrade_level")) is not int
        or row["upgrade_level"] <= 0
    ):
        return False
    if not any(key.startswith("scaling.") for key in selected):
        return True
    layout = _layout_for_row(row)
    if layout is None or scaling_pointer(row) is None:
        return False
    try:
        return grades_match(row["scaling_grades"], scaling_terms(selected, layout), layout)
    except ScalingUnavailable:
        return False
