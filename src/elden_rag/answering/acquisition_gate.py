"""Bind a named item's acquisition and measurements to the same visible result."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
import sqlite3
from typing import Any

from elden_rag.domain.acquisition import disputed_acquisition_field, sanitize_public_location
from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.domain.equipment_evidence import CONFIGURATION_PREFIX
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse, public_source_ref
from elden_rag.retrieval.base import current_record, normalize_query
from elden_rag.retrieval.description_target import OBTAIN_FRAME, OBTAIN_QUESTION, unverified_name
from elden_rag.storage import ReadOnlyRepository, RepositoryVersionError

from .evidence_scope import same_measurement
from .provenance import available_record, same_live_view


_ACTION = re.compile(
    r"(?:要|应该?)?(?:在|去|到|从)?(?:哪里|哪儿|哪|何处|怎么|如何|怎样)"
    r"(?:可以|能|才能)?(?P<verb>购买|买到?|购入|捡到|拾取|捡取|拿|得到)"
)
_QUOTES = '「」『』“”"'
_MEASUREMENTS = {
    **{name: field for field, name in FIELD_LABELS.items()},
    "多重": "weight", "有多重": "weight", "力气需求": "requirements.strength",
    "敏捷需求": "requirements.dexterity",
}
_MEASUREMENTS.update({
    pattern.format(label.removesuffix("需求")): field
    for label, field in _MEASUREMENTS.items() if label.endswith("需求")
    for pattern in ("{}要求", "{}门槛", "要多少{}", "要多少点{}", "需要多少{}", "需要多少点{}")
})
_WAYS = {
    **{verb + noun: "" for verb in ("获得", "获取", "入手") for noun in ("位置", "地点", "方式", "方法")},
    "掉落地点": "enemy_drop", "掉落位置": "enemy_drop", "购买地点": "merchant",
    "拾取地点": "pickup", "在哪里": "", "在哪": "", "在何处": "",
}
_LABELS = "|".join(sorted((*_MEASUREMENTS, *_WAYS), key=len, reverse=True))
_LABEL = rf"(?:{_LABELS}|{OBTAIN_FRAME})(?:是多少|多少)?"
_JOIN = r"(?:以及|[和与及、,])"
_PROPERTIES = re.compile(rf"{_LABEL}(?:{_JOIN}{_LABEL})*$")


@dataclass(frozen=True, slots=True)
class BoundPage:
    page: SearchResponse | None
    require_route: bool = False
    fields: tuple[str, ...] = ()


def _subject(text: str, intent: str | None) -> tuple[str, str | None, tuple[str, ...]] | None:
    if (match := _PROPERTIES.search(text)) and match.start():
        labels = [part.removesuffix("是多少").removesuffix("多少") for part in re.split(_JOIN, match[0])]
        if intent != "acquisition" and len(labels) == 1 and labels[0] in ("在哪里", "在哪", "在何处"):
            return None
        fields = tuple(_MEASUREMENTS[label] for label in labels if label in _MEASUREMENTS)
        methods = {_WAYS.get(label, "") for label in labels if label not in _MEASUREMENTS}
        if len(methods) > 1:
            return "", None, ()
        subject = text[:match.start()].removesuffix(",").removesuffix("的")
        return subject, next(iter(methods), None), fields
    subject, count = OBTAIN_QUESTION.subn("", text)
    if count:
        return subject, "", ()
    if action := _ACTION.search(text):
        verb = action["verb"]
        method = ("merchant" if verb.startswith(("购", "买")) else "pickup"
                  if verb in ("捡到", "拾取", "捡取") else "")
        return text[:action.start()] + text[action.end():], method, ()
    return None


def _owner(
    response: SearchResponse, subject: str, rows: list[ResultView], *, descriptive: bool,
) -> tuple[ResultView, bool] | None:
    subject = subject.strip(_QUOTES)
    if not subject:
        return None
    matches = [row for row in rows if normalize_query(row.display_name).replace(" ", "") == subject]
    if not matches:
        # A recorded alias must cover the complete subject. A title embedded in
        # an otherwise unrecognized phrase cannot select its route.
        ids = {eid for mention in response.query_plan.get("mention_matches") or ()
               if normalize_query(mention.get("normalized_text", "")).replace(" ", "") == subject
               for eid in mention.get("entity_ids", ())}
        matches = [row for row in rows if row.entity_id in ids]
    needs_description = not matches
    if (needs_description and descriptive and response.request.get("allow_local_descriptions", True) is True
            and response.query_conditions.get("description") == response.request.get("query")):
        matches = [row for row in rows if "acquisition.description" in row.matched_fields and any(
            item.entity_id == row.entity_id and item.evidence_type == "chunk" and item.chunk_id
            and item.text and item.source_refs for item in row.evidence
        )]
    return (matches[0], needs_description) if len(matches) == 1 else None


def _valid_route(item: EvidenceView, owner: str, method: str) -> bool:
    fact = item.structured_fact or {}
    place = fact.get("location")
    return bool(
        item.entity_id == owner and item.evidence_type == "acquisition" and item.strength in (None, "direct")
        and not item.chunk_id and not item.text and item.source_refs
        and fact.get("acquisition_id") == item.evidence_id and fact.get("acquisition_type")
        and (not method or fact["acquisition_type"] == method)
        and not str(fact.get("verification_status", "")).startswith(("pending", "unverified"))
        and place and sanitize_public_location(place) == place and "unconfirmed" not in place.casefold()
    )


def _current(reader: Any, build: str) -> bool:
    manifest = getattr(reader, "manifest", None)
    public = getattr(reader, "public_only", None)
    return bool(
        (public is False or (isinstance(reader, ReadOnlyRepository) and reader.verified_public_release))
        and not getattr(reader, "_closed", False)
        and isinstance(manifest, Mapping) and available_record(manifest, public_only=public) and reader.build_id == build
        and manifest.get("active_build_id") == build == manifest.get("build_id", build)
    )


def _live(
    reader: Any, build: str, candidates: list[EvidenceView], descriptions: list[EvidenceView],
) -> list[EvidenceView]:
    if not candidates or not _current(reader, build):
        return []
    public = reader.public_only
    keys = tuple(dict.fromkeys(item.evidence_id for item in (*candidates, *descriptions)
                               if not item.evidence_id.startswith(CONFIGURATION_PREFIX)))
    records = reader.get_evidence_many(keys) if keys else {}
    if not all(same_live_view(reader, item, records.get(item.evidence_id), build) for item in descriptions):
        return []
    approved = []
    for item in candidates:
        if public and (item.evidence_type != "acquisition" or item.publicly_releasable is not True):
            continue
        # The selected coordinates are verified against the paired detail reader after selection.
        if item.evidence_type == "stat" and item.evidence_id.startswith(CONFIGURATION_PREFIX):
            approved.append(item)
            continue
        record = records.get(item.evidence_id)
        key = "stat_id" if item.evidence_type == "stat" else "acquisition_id"
        if (not record or record.get("build_id") != build or record.get("evidence_type") != item.evidence_type
                or not current_record(reader, record, item.entity_id) or record.get("entity_id") != item.entity_id
                or (isinstance(record.get("payload"), Mapping)
                    and not current_record(reader, record["payload"], item.entity_id))
                or record.get("member_id", item.entity_id) != item.entity_id
                or (item.evidence_type == "acquisition" and disputed_acquisition_field(record))
                or (item.game_version is not None and record.get("game_version") != item.game_version)
                or str(record.get("verification_status", "")).startswith(("pending", "unverified"))
                or record.get(key) != item.evidence_id):
            continue
        sources = record.get("source_refs")
        if public:
            sources = [public_source_ref(ref) for ref in sources or ()]
            if not all(ref.get("source_id") for ref in sources):
                continue
        if sources != item.source_refs:
            continue
        fact = item.structured_fact or {}
        if all(k in record and same_measurement(value, record[k]) for k, value in fact.items()):
            approved.append(item)
    return approved if reader.public_only is public and _current(reader, build) else []


def acquisition_page(response: SearchResponse, reader: Any) -> BoundPage:
    """Keep structured list filters separate from questions asking about one named item."""
    text = normalize_query(response.request.get("query", "")).replace(" ", "").removeprefix("请问").rstrip("?。!")
    rows = [row for group in response.groups for row in group.results]
    if any(normalize_query(row.display_name).replace(" ", "") == text for row in rows):
        return BoundPage(response)
    if unverified_name(text):
        return BoundPage(None)
    question = _subject(text, response.query_plan.get("intent"))
    if not question or response.query_conditions.get("route") and re.search(r"哪[些几]|什么|所有", text):
        return BoundPage(response)
    subject, method, fields = question
    try:
        identified = _owner(response, subject, rows, descriptive=not fields)
        if identified is None:
            return BoundPage(None)
        row, needs_description = identified
        if "fuzzy" in row.hit_channels:
            return BoundPage(None)
        candidates = [item for item in row.evidence
                      if method is not None and _valid_route(item, row.entity_id, method)]
        # In-process bounds may be absent from the page. Recheck the same owner's
        # measurements in this batch, then let the condition gate select the proof.
        for item in row.evidence:
            fact = item.structured_fact or {}
            if (item.evidence_type == "stat" and item.entity_id == row.entity_id
                    and item.strength in (None, "direct") and item.source_refs and not item.chunk_id and not item.text
                    and fact.get("stat_id", fact.get("configuration_id")) == item.evidence_id):
                candidates.append(item)
        if reader is not None:
            descriptions = [item for item in row.evidence if item.entity_id == row.entity_id
                            and item.evidence_type == "chunk" and item.chunk_id] if needs_description else []
            candidates = _live(reader, response.build_id, candidates, descriptions)
        kinds = {item.evidence_type for item in candidates}
        if (method is not None and "acquisition" not in kinds) or (fields and "stat" not in kinds):
            return BoundPage(None)
        group = next(g for g in response.groups if any(hit is row for hit in g.results))
        singular = group.model_copy(update={"results": [row.model_copy(update={"evidence": candidates})]})
        page = response.model_copy(update={"groups": [singular], "weak_results": []})
        return BoundPage(page, method is not None, fields)
    except (AttributeError, KeyError, TypeError, ValueError, RepositoryVersionError, OSError, sqlite3.Error):
        return BoundPage(None)
