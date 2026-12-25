"""Show a verified geographic clue independently of unconfirmed acquisition rows."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from elden_rag.application.acquisition_presentation import sanitize_public_location
from elden_rag.domain.entry_detail import (
    AcquisitionData,
    AcquisitionRecord,
    AcquisitionSection,
    EntryIdentity,
    GeographyData,
    GeographySection,
)


_Lookup = Callable[[str], Mapping[str, Any] | None]
_EVENT_NOTE = "场景事件奖励；触发条件参见获取方式"


def _event_location(data: GeographyData, lookup: _Lookup, build_id: str) -> tuple[str, str] | None:
    if len(data.links) != 1 or data.positions:
        return None
    link, = data.links
    if link.relation != "location" or link.note != _EVENT_NOTE:
        return None
    place = lookup(link.entity_id)
    if (not place or place.get("entity_type") != "location" or place.get("entity_id") != link.entity_id
            or place.get("build_id") != build_id or place.get("name_zh") != link.name):
        return None
    en = sanitize_public_location(place.get("name_en"))
    if not en or sanitize_public_location(link.name) != link.name:
        return None
    return (f"场景事件奖励与「{link.name}」有关，触发条件未确认。",
            f"Event reward associated with {en}. Trigger conditions are unconfirmed.")


def _has_pickup_map(data: GeographyData, name: str | None) -> bool:
    if data.links or len(data.map_images) + int(data.map_image is not None) != 1 or len(data.positions) != 2:
        return False
    first, second = data.positions
    return (
        {first.role, second.role} == {"pickup", "reference"}
        and first.label == second.label == name
        and (first.map_id, first.x, first.y, first.z) == (second.map_id, second.x, second.y, second.z)
    )


def _mark_unconfirmed(data: GeographyData) -> GeographyData:
    image = data.map_image or data.map_images[0]
    caption = image.caption.replace("动态条件参见获取方式", "触发条件未确认")
    image = image.model_copy(update={"caption": caption})
    field = {"map_image": image} if data.map_image else {"map_images": (image,)}
    return data.model_copy(update={
        **field,
        "coverage_note": data.coverage_note.replace("动态出现条件参见获取方式", "触发条件未确认"),
    })


def geographic_clue(
    *, dataset: str | None, build_id: str | None, entry: EntryIdentity,
    rows: Sequence[Mapping[str, Any]], geography: GeographySection, lookup: _Lookup | None,
) -> tuple[AcquisitionSection, GeographySection] | None:
    """Only the same base-game entry and build can contribute this partial hint.

    A map association is not a specific occurrence. Never copy a route ID, chance,
    merchant, conditions or repeatability from the filtered row into the clue.
    """
    data = geography.data
    if dataset != "eldenring" or not build_id or not data or len(rows) != 1:
        return None
    row, = rows
    if row.get("entity_id") != entry.entity_id or row.get("build_id") != build_id:
        return None
    refs = row.get("source_refs") or ()
    if not all(isinstance(ref, Mapping) and ref.get("kind") == "fact" for ref in refs):
        return None
    source_ids = {ref.get("source_id") for ref in refs}
    if not {"local_regulation"} <= source_ids <= {"local_regulation", "p10_archipelago_vanilla_tables"}:
        return None
    kind = row.get("acquisition_type")
    sources = {(s.source_id, s.kind) for s in geography.source_refs}
    if (kind in {"unknown", "boss_reward"} and sources == {("local_original_game_geography", "fact")}
            and callable(lookup)):
        location = _event_location(data, lookup, build_id)
        if not location:
            return None
        link = data.links[0].model_copy(update={"note": "场景事件奖励，触发条件未确认。"})
        geography = geography.model_copy(update={"data": data.model_copy(update={"links": (link,)})})
    elif (kind in {"pickup", "chest"} and sources == {("vanilla_verified_marker", "fact")}
          and _has_pickup_map(data, entry.name_zh)):
        geography = geography.model_copy(update={"data": _mark_unconfirmed(data)})
        location = ("本词条地图标出了拾取位置，触发条件未确认。",
                    "The entry map marks the pickup location. Trigger conditions are unconfirmed.")
    else:
        return None
    clue = AcquisitionRecord(acquisition_type="unknown", location_zh=location[0], location=location[1],
                             source_refs=geography.source_refs)
    return AcquisitionSection(availability="partial", context=geography.context, source_refs=geography.source_refs,
                              data=AcquisitionData(records=(clue,))), geography
