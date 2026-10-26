"""Source-bound map labels, without name-only identity or entrance inference."""
from __future__ import annotations

from collections import defaultdict
import math
from typing import Any, Callable, Mapping

from elden_rag.domain.entry_detail import GeographyData, GeographySection, MapPosition
from elden_rag.domain.p0 import SourceRef


def collect_place_bindings(tables: Mapping[str, Any], texts: Mapping[tuple[str, str], Any],
                           display: Callable[[str], str], text_ref: Callable[[Any], SourceRef],
                           param_ref: Callable[[str, str], SourceRef]) -> tuple[dict, set, list]:
    """textType=0 is PlaceName, 1 is NpcName; each text slot has its own type."""
    roles: dict[tuple[str, str], list[dict]] = defaultdict(list)
    bindings: dict[str, list[dict]] = defaultdict(list)
    issues = []
    for table_name in ("BonfireWarpParam", "WorldMapPointParam"):
        for key, row in tables[table_name].rows.items():
            if key == "0":
                continue
            for slot in range(1, 9):
                category = row.values.get(f"textType{slot}")
                text_id = str(row.values.get(f"textId{slot}", -1))
                family = {0: "PlaceName", 1: "NpcName"}.get(category)
                if family and (family, text_id) in texts:
                    roles[(family, text_id)].append({"table": table_name, "row": key, "slot": slot})
            if row.values.get("textType1") != 0:
                continue
            text_id = str(row.values.get("textId1", -1))
            title = texts.get(("PlaceName", text_id))
            if title is None or not display(title.text or ""):
                continue
            coordinates = [row.values.get(field) for field in ("areaNo", "gridXNo", "gridZNo", "posX", "posY", "posZ")]
            if (not all(isinstance(value, (int, float)) and math.isfinite(value) for value in coordinates)
                    or any(not 0 <= value <= 99 or int(value) != value for value in coordinates[:3])):
                issues.append({"kind": "map_position_unresolved", "table": table_name, "row": key})
                continue
            label = "传送地点" if table_name == "BonfireWarpParam" else "地图标记"
            sources = [param_ref(table_name, key), text_ref(title)]
            group_name = None
            if table_name == "BonfireWarpParam":
                group_id = str(row.values.get("bonfireSubCategoryId", -1))
                group = tables["BonfireWarpSubCategoryParam"].rows.get(group_id)
                group_text = texts.get(("GR_MenuText", str(group.values.get("textId", -1)))) if group else None
                if group_text and display(group_text.text or ""):
                    group_name = display(group_text.text)
                    sources.extend((param_ref("BonfireWarpSubCategoryParam", group_id), text_ref(group_text)))
            area, gx, gz, x, y, z = coordinates
            bindings[text_id].append({"label": label, "group_name": group_name, "sources": sources,
                "position": MapPosition(label=f"{label}：{display(title.text)}", map_id=f"m{int(area):02}_{int(gx):02}_{int(gz):02}_00",
                    x=x, y=y, z=z, role="reference", note="游戏标记参考位置；入口、通路和当前可见状态尚未核验。")})
    # These exact words are states, but are excluded only with supporting slot usage.
    state_keys = {key for key, values in roles.items() if all(row["slot"] > 1 for row in values)
                  and display(texts[key].text or "") in {"存活", "已死亡", "已击败"}}
    for key in sorted(state_keys):
        issues.append({"kind": "ui_state_label", "table": key[0], "id": key[1], "uses": roles[key]})
    return dict(bindings), state_keys, issues


def place_enrichments(entities: list, bindings: Mapping[str, list[dict]]) -> list[dict]:
    records = []
    for entity in entities:
        if entity.entity_type != "location":
            continue
        rows = bindings.get(entity.entity_id.rsplit(":", 1)[1], [])
        if not rows:
            continue
        labels = "、".join(sorted({row["label"] for row in rows}))
        groups = sorted({row["group_name"] for row in rows if row["group_name"]})
        note = f"{labels}。" + (f"传送分组：{'、'.join(groups)}。" if groups else "")
        note += "位置来自法魂游戏资料，仅作标记参考；入口、通路及当前可见状态尚未核验。"
        sources = {ref.source_id: ref.model_dump(mode="json", exclude={"path"}) for row in rows for ref in row["sources"]}
        section = GeographySection(availability="partial", context={}, source_refs=tuple(sources.values()),
            data=GeographyData(coverage_note=note, positions=tuple(row["position"] for row in rows)))
        records.append({"entity_id": entity.entity_id, "section": section.model_dump(mode="json")})
    return records
