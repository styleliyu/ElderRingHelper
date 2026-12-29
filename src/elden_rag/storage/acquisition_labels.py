"""Optional Chinese wording for existing vanilla clues. A label cannot establish a location."""
from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
import re
from typing import Any

from elden_rag.domain.acquisition import _LANDMARK_BUILDS, _landmark_fingerprint, sanitize_public_location
from elden_rag.storage.map_points import _file


LABELS = Path(__file__).resolve().parents[3] / "data/sources/wiki-local-map/vanilla-1.17.1-zh.json"
_SHA = "15163428c35229d3592ea2cef600421b6d52991f2fc4591cae98d1e494161233"
_PROFILE = {
    "schema": 1, "dataset": "eldenring", "version": "1.17.1",
    "visibility": "local_only", "source": "er_archipelago_locations",
}
LocationLabels = dict[str, tuple[str, str]]


def read_location_labels() -> LocationLabels:
    try:
        document = json.loads(_file(LABELS, _SHA))
        groups = document.pop("labels")
        if document != _PROFILE or not isinstance(groups, list):
            return {}
        labels: LocationLabels = {}
        for group in groups:
            text = group["zh"]
            if (not isinstance(text, str) or not 1 <= len(text) <= 160 or not text.isprintable()
                    or not re.search(r"[\u3400-\u9fff]", text) or sanitize_public_location(text) != text):
                return {}
            for key, stamp in group["records"].items():
                if key in labels or not key.startswith("er-ap:") or not re.fullmatch("[a-f0-9]{64}", stamp):
                    return {}
                labels[key] = stamp, text
        return labels
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        return {}


def labels_for_methods(methods: Mapping[str, tuple[dict, dict]]) -> LocationLabels:
    """Carry a location-only translation across a verified change of grant method."""
    labels = read_location_labels()
    for key in labels.keys() & methods.keys():
        original, corrected = methods[key]
        if (original.get("acquisition_type") == "pickup" and corrected.get("acquisition_type") == "enemy_drop"
                and original.get("acquisition_id") == key and localized_clue(labels, original)
                and corrected == {**original, "acquisition_type": "enemy_drop", "source_refs": corrected["source_refs"]}):
            labels[key] = _landmark_fingerprint(corrected), labels[key][1]
    return labels


def localized_clue(labels: LocationLabels, row: Mapping[str, Any]) -> str | None:
    """Bind wording to the complete source row, including method and evidence revisions."""
    key, original = row.get("acquisition_id"), row.get("location")
    if (not isinstance(key, str) or key not in labels or not isinstance(original, str) or not original
            or row.get("build_id") not in _LANDMARK_BUILDS
            or row.get("member_id", row.get("entity_id")) != row.get("entity_id")):
        return None
    stamp, text = labels[key]
    try:
        if _landmark_fingerprint(row) != stamp:
            return None
    except (KeyError, TypeError, ValueError):
        return None
    # AP can put the unconfirmed-region suffix before or after an occurrence number.
    if match := re.search(r" \(([1-9][0-9]*)\)(?: \(region unconfirmed\))?$", original, re.IGNORECASE):
        text += f"（第 {match[1]} 处）"
    if "(region unconfirmed)" in original.casefold():
        text += "（区域待确认）"
    return text
