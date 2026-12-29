"""Evidence-based location name sanitization and disambiguation across all datasets.

All disambiguation labels are derived strictly from verified structured signals:
1. Explicit ``geography.links`` with ``relation == "region"``
2. Verified ``BonfireWarpSubCategoryParam`` teleport group in ``geography.coverage_note``
3. Verified map IDs (``m10``..``m28``) and FromSoftware place entity_id region prefixes
4. Verified ``m60``/``m61`` world coordinates (nearest verified grace or relative compass direction)
5. Verified entry granularity (5-digit area, 6-digit grace, 7-digit landmark, 8-digit 1067xxxx zone)

Never fabricates place names and never relies on meaningless serial counters such as
``交界地·第N处`` or duplicate English parentheticals such as ``废弃教堂（Church Ruins）``.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
import json
import math
import re
from typing import Any

_SERIAL_SUFFIX_RE = re.compile(
    r"（(?:交界地|幽影之地|地下区域|宁姆格福|湖之利耶尼亚|亚坛高原|盖利德|巨人山顶|化圣雪原)·第\d+处）$"
)
_TELEPORT_GROUP_RE = re.compile(r"传送分组：([^。]+)")

# Known region names used as legacy hand-appended suffixes on duplicate vanilla locations.
_LEGACY_REGION_PAREN_NAMES: frozenset[str] = frozenset({
    "宁姆格福",
    "啜泣半岛",
    "湖之利耶尼亚",
    "亚坛高原",
    "格密尔火山",
    "盖利德",
    "桂奥尔龙墓",
    "巨人山顶",
    "化圣雪原",
    "幽影之地",
    "墓地平原",
    "幽影亚坛",
    "谷底森林",
    "青蓝海岸",
    "地下区域",
})

# Verified map prefix (mXX_YY) -> (zh, en)
_MAP_PREFIX_REGIONS: dict[str, tuple[str, str]] = {
    "m10_00": ("史东薇尔城", "Stormveil Castle"),
    "m11_00": ("王城罗德尔", "Leyndell, Royal Capital"),
    "m11_05": ("灰城罗德尔", "Leyndell, Ashen Capital"),
    "m11_10": ("圆桌厅堂", "Roundtable Hold"),
    "m12_01": ("安瑟尔河", "Ainsel River"),
    "m12_02": ("希芙拉河", "Siofra River"),
    "m12_03": ("深根底层", "Deeproot Depths"),
    "m12_04": ("“永恒之城”诺克隆恩", "Nokron, Eternal City"),
    "m12_05": ("蒙格温王朝", "Mohgwyn Palace"),
    "m12_07": ("希芙拉河", "Siofra River"),
    "m13_00": ("逐渐崩毁的法姆·亚兹拉", "Crumbling Farum Azula"),
    "m14_00": ("魔法学院雷亚卢卡利亚", "Academy of Raya Lucaria"),
    "m15_00": ("米凯拉的圣树", "Miquella's Haligtree"),
    "m16_00": ("火山官邸", "Volcano Manor"),
    "m18_00": ("漂流墓地", "Stranded Graveyard"),
    "m19_00": ("石舞台", "Stone Platform"),
    "m20_00": ("“塔之镇”贝瑞特", "Belurat, Tower Settlement"),
    "m20_01": ("艾尼尔·伊利姆", "Enir-Ilim"),
    "m21_00": ("幽影城", "Shadow Keep"),
    "m21_01": ("幽影城·物种保藏库", "Shadow Keep, Specimen Storehouse"),
    "m22_00": ("石棺大洞", "Stone Coffin Fissure"),
    "m28_00": ("米德拉府邸", "Midra's Manse"),
}

# Verified 4-digit and 3-digit entity_id prefixes -> (zh, en)
_ID_PREFIX4_REGIONS: dict[str, tuple[str, str]] = {
    "1100": ("王城罗德尔", "Leyndell, Royal Capital"),
    "1105": ("灰城罗德尔", "Leyndell, Ashen Capital"),
    "1201": ("安瑟尔河", "Ainsel River"),
    "1202": ("希芙拉河", "Siofra River"),
    "1203": ("深根底层", "Deeproot Depths"),
    "1204": ("“永恒之城”诺克隆恩", "Nokron, Eternal City"),
    "1205": ("蒙格温王朝", "Mohgwyn Palace"),
    "1207": ("希芙拉河", "Siofra River"),
    "2000": ("“塔之镇”贝瑞特", "Belurat, Tower Settlement"),
    "2001": ("艾尼尔·伊利姆", "Enir-Ilim"),
    "2100": ("幽影城", "Shadow Keep"),
    "2101": ("幽影城·物种保藏库", "Shadow Keep, Specimen Storehouse"),
    "2200": ("石棺大洞", "Stone Coffin Fissure"),
    "2800": ("米德拉府邸", "Midra's Manse"),
}

_ID_PREFIX3_REGIONS: dict[str, tuple[str, str]] = {
    "100": ("史东薇尔城", "Stormveil Castle"),
    "111": ("圆桌厅堂", "Roundtable Hold"),
    "130": ("逐渐崩毁的法姆·亚兹拉", "Crumbling Farum Azula"),
    "140": ("魔法学院雷亚卢卡利亚", "Academy of Raya Lucaria"),
    "150": ("米凯拉的圣树", "Miquella's Haligtree"),
    "160": ("火山官邸", "Volcano Manor"),
    "180": ("漂流墓地", "Stranded Graveyard"),
    "190": ("石舞台", "Stone Platform"),
    "300": ("宁姆格福·地下墓地", "Limgrave Catacombs"),
    "301": ("交界地·地下墓地", "Catacombs"),
    "302": ("交界地·地下墓地", "Catacombs"),
    "310": ("交界地·洞窟", "Cave"),
    "311": ("交界地·洞窟", "Cave"),
    "312": ("交界地·洞窟", "Cave"),
    "320": ("交界地·坑道", "Tunnel"),
    "341": ("地下区域", "Underground"),
    "350": ("交界地·地下墓地", "Catacombs"),
    "400": ("幽影之地·地下墓地", "Shadow Realm Catacombs"),
    "410": ("幽影之地·洞窟", "Shadow Realm Cave"),
    "420": ("幽影之地·锻造遗迹", "Ruined Forge"),
    "430": ("幽影之地·牢狱", "Shadow Realm Gaol"),
    "610": ("宁姆格福", "Limgrave"),
    "611": ("啜泣半岛", "Weeping Peninsula"),
    "620": ("湖之利耶尼亚", "Liurnia of the Lakes"),
    "630": ("亚坛高原", "Altus Plateau"),
    "631": ("格密尔火山", "Mt. Gelmir"),
    "640": ("盖利德", "Caelid"),
    "641": ("桂奥尔龙墓", "Greyoll's Dragonbarrow"),
    "650": ("巨人山顶", "Mountaintops of the Giants"),
    "651": ("化圣雪原", "Consecrated Snowfield"),
    "660": ("安瑟尔河", "Ainsel River"),
    "661": ("安瑟尔河主流", "Ainsel River Main"),
    "662": ("希芙拉河", "Siofra River"),
    "680": ("墓地平原", "Gravesite Plain"),
    "681": ("墓地平原·通柱坡", "Gravesite Plain (Pillar Path)"),
    "682": ("恩希斯城", "Castle Ensis"),
    "683": ("青蓝海岸", "Cerulean Coast"),
    "684": ("卡罗隐藏墓地", "Charo's Hidden Grave"),
    "685": ("尖刺山", "Jagged Peak"),
    "686": ("谷底森林", "Abyssal Woods"),
    "687": ("石棺大洞", "Stone Coffin Fissure"),
    "688": ("“塔之镇”贝瑞特", "Belurat, Tower Settlement"),
    "689": ("艾尼尔·伊利姆", "Enir-Ilim"),
    "690": ("幽影亚坛", "Scadu Altus"),
    "692": ("望影露台", "Scaduview"),
    "693": ("隐匿之地", "Hinterland"),
    "694": ("劳弗古遗迹", "Ancient Ruins of Rauh"),
    "699": ("幽影城·物种保藏库", "Shadow Keep, Specimen Storehouse"),
}

_MP_ZONE_PREFIX_REGIONS: dict[str, tuple[str, str]] = {
    "106701": ("宁姆格福／啜泣半岛", "Limgrave / Weeping Peninsula"),
    "106702": ("湖之利耶尼亚", "Liurnia of the Lakes"),
    "106703": ("亚坛高原／王城罗德尔", "Altus Plateau / Leyndell"),
    "106704": ("盖利德／龙墓", "Caelid / Dragonbarrow"),
    "106705": ("巨人山顶／化圣雪原", "Mountaintops / Consecrated Snowfield"),
    "106706": ("地下区域", "Underground"),
    "106707": ("灰城罗德尔／法姆·亚兹拉", "Ashen Capital / Farum Azula"),
    "106708": ("幽影之地南区", "Southern Realm of Shadow"),
    "106709": ("幽影之地北区", "Northern Realm of Shadow"),
}

_REGION_ZH_TO_EN: dict[str, str] = {
    zh: en
    for mapping in (_MAP_PREFIX_REGIONS, _ID_PREFIX4_REGIONS, _ID_PREFIX3_REGIONS, _MP_ZONE_PREFIX_REGIONS)
    for zh, en in mapping.values()
}
_REGION_ZH_TO_EN.update({
    "王城外围": "Capital Outskirts",
    "风暴山丘": "Stormhill",
    "禁域": "Forbidden Lands",
    "火焰大锅": "Flame Peak",
    "劳弗古遗迹下方": "Rauh Base",
    "塔之镇贝瑞特": "Belurat, Tower Settlement",
    "法姆·亚兹拉": "Crumbling Farum Azula",
})

_OVERWORLD_MAP_RE = re.compile(r"^(m6[01])_(\d{2})_(\d{2})_\d{2}$")


def clean_location_name(
    name_zh: str | None,
    name_en: str | None = None,
    *,
    strip_legacy_region_paren: bool = True,
) -> str | None:
    """Remove meaningless serial suffixes and duplicated English parentheticals."""
    if not name_zh:
        return name_zh
    cleaned = name_zh.strip()
    cleaned = _SERIAL_SUFFIX_RE.sub("", cleaned).strip()
    if name_en:
        en_clean = name_en.strip()
        for open_p, close_p in (("（", "）"), ("(", ")")):
            suffix = f"{open_p}{en_clean}{close_p}"
            if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
                cleaned = cleaned[:-len(suffix)].strip()
    if strip_legacy_region_paren and cleaned.endswith("）") and "（" in cleaned:
        idx = cleaned.rfind("（")
        inside = cleaned[idx + 1:-1]
        base = cleaned[:idx].strip()
        if base and inside in _LEGACY_REGION_PAREN_NAMES:
            cleaned = base
    return cleaned or name_zh


def _place_numeric_id(entity_id: str) -> str | None:
    if not entity_id.startswith("er:place:"):
        return None
    tail = entity_id.rsplit(":", 1)[-1]
    return tail if tail.isdigit() else None


def _place_granularity(
    entity_id: str,
    geo: Mapping[str, Any] | None,
) -> tuple[str, str] | None:
    """Return verified granularity label (zh, en) from PlaceName ID convention & geography.

    Prefer PlaceName numeric ID structure first because geography positions may be shared
    across merged place records (e.g. a 5-digit area, 6-digit Site of Grace, 7-digit
    WorldMapPoint landmark, and 8-digit 1067xxxx multiplayer zone sharing one name).
    """
    num = _place_numeric_id(entity_id)
    if num is not None:
        nlen = len(num)
        if nlen == 5:
            return ("区域", "Area")
        if nlen == 6:
            return ("赐福", "Site of Grace")
        if nlen == 7:
            return ("地图地标", "Landmark")
        if nlen == 8 and num.startswith("1067"):
            return ("区域分区", "Area Zone")
    if geo:
        note = str(geo.get("coverage_note") or "")
        positions = geo.get("positions") or ()
        roles = {str(p.get("role") or "") for p in positions if isinstance(p, Mapping)}
        labels = [str(p.get("label") or "") for p in positions if isinstance(p, Mapping)]
        if "grace" in roles or any(lbl.startswith("传送地点：") for lbl in labels) or note.startswith("传送地点。"):
            return ("赐福", "Site of Grace")
        if any(lbl.startswith("地图标记：") for lbl in labels) or note.startswith("地图标记。"):
            return ("地图地标", "Landmark")
    return None


_SPECIFIC_ID_OVERRIDE_PREFIXES: dict[str, tuple[str, str]] = {
    "1105": ("灰城罗德尔", "Leyndell, Ashen Capital"),
    "1067073": ("灰城罗德尔", "Leyndell, Ashen Capital"),
    "661": ("安瑟尔河主流", "Ainsel River Main"),
}


def _resolve_region_from_geo_and_id(
    entity_id: str,
    geo: Mapping[str, Any] | None,
    entities_by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[str | None, str | None]:
    """Resolve (region_zh, region_en) strictly from verified region links, teleport groups, map IDs, or ID prefixes."""
    num = _place_numeric_id(entity_id)
    if num:
        for prefix, pair in _SPECIFIC_ID_OVERRIDE_PREFIXES.items():
            if num.startswith(prefix):
                return pair

    if geo:
        # Priority 1: explicit region link
        for link in geo.get("links") or ():
            if not isinstance(link, Mapping) or link.get("relation") != "region":
                continue
            target_id = str(link.get("entity_id") or "")
            target_ent = entities_by_id.get(target_id)
            zh = clean_location_name(
                str((target_ent or {}).get("name_zh") or link.get("name") or "").strip() or None,
                str((target_ent or {}).get("name_en") or "").strip() or None,
            )
            en = str((target_ent or {}).get("name_en") or "").strip() or (
                _REGION_ZH_TO_EN.get(zh) if zh else None
            )
            if zh:
                return zh, en or zh

        # Priority 2: BonfireWarpSubCategoryParam teleport group in coverage_note
        note = str(geo.get("coverage_note") or "")
        match = _TELEPORT_GROUP_RE.search(note)
        if match:
            group_zh = match.group(1).split("、", 1)[0].strip()
            if group_zh:
                return group_zh, _REGION_ZH_TO_EN.get(group_zh, group_zh)

        # Priority 3a: legacy dungeon map_id (m10..m28) from positions
        for pos in geo.get("positions") or ():
            if not isinstance(pos, Mapping):
                continue
            map_id = str(pos.get("map_id") or "")
            prefix6 = map_id[:6]
            if prefix6 in _MAP_PREFIX_REGIONS:
                return _MAP_PREFIX_REGIONS[prefix6]

    # Elder's Hovel has a map marker, but WorldMapPointParam 68494200 and
    # the 681 prefix disagree on its region. Only stronger evidence can assign it.
    if entity_id == "er:place:6815901":
        return None, None

    # Priority 3b: verified entity_id region prefix
    if num:
        if len(num) == 8 and num[:6] in _MP_ZONE_PREFIX_REGIONS:
            return _MP_ZONE_PREFIX_REGIONS[num[:6]]
        if len(num) >= 6 and num[:4] in _ID_PREFIX4_REGIONS:
            return _ID_PREFIX4_REGIONS[num[:4]]
        if len(num) >= 6 and num[:3] in _ID_PREFIX3_REGIONS:
            return _ID_PREFIX3_REGIONS[num[:3]]
        # 5-digit legacy dungeon/region fallback (e.g. 10000 -> 100, 61000 -> 610)
        if len(num) == 5:
            if num[:4] in _ID_PREFIX4_REGIONS:
                return _ID_PREFIX4_REGIONS[num[:4]]
            if num[:3] in _ID_PREFIX3_REGIONS:
                return _ID_PREFIX3_REGIONS[num[:3]]
    return None, None


def _extract_world_coord(geo: Mapping[str, Any] | None) -> tuple[str, float, float] | None:
    """Convert overworld m60/m61 tile position into continuous (layer, world_x, world_z)."""
    if not geo:
        return None
    for pos in geo.get("positions") or ():
        if not isinstance(pos, Mapping):
            continue
        map_id = str(pos.get("map_id") or "")
        m = _OVERWORLD_MAP_RE.match(map_id)
        if not m:
            continue
        x = pos.get("x")
        z = pos.get("z")
        if not isinstance(x, (int, float)) or not isinstance(z, (int, float)):
            continue
        if not (math.isfinite(x) and math.isfinite(z)):
            continue
        layer = m.group(1)
        gx = int(m.group(2))
        gz = int(m.group(3))
        # Each overworld tile spans 256m; gx increases eastward, gz increases northward.
        return layer, gx * 256.0 + float(x), gz * 256.0 + float(z)
    return None


def _compass_direction(dx: float, dz: float) -> tuple[str, str]:
    """Convert (dx east+, dz north+) vector into an 8-point compass direction (zh, en)."""
    angle = math.degrees(math.atan2(dz, dx))  # -180..180; 0=East, 90=North
    sectors = (
        (-22.5, 22.5, "东侧", "East"),
        (22.5, 67.5, "东北", "Northeast"),
        (67.5, 112.5, "北侧", "North"),
        (112.5, 157.5, "西北", "Northwest"),
        (-67.5, -22.5, "东南", "Southeast"),
        (-112.5, -67.5, "南侧", "South"),
        (-157.5, -112.5, "西南", "Southwest"),
    )
    for lo, hi, zh, en in sectors:
        if lo <= angle < hi:
            return zh, en
    return "西侧", "West"


def build_location_disambiguation(
    entities: Sequence[Mapping[str, Any]],
    geography_by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Compute sanitized location names and evidence-backed disambiguation hints.

    Returns:
      - ``clean_names``: ``entity_id -> cleaned_zh_name`` (for location entries whose raw name changed)
      - ``hints``: ``entity_id -> {"zh": ..., "en": ...}`` for disambiguated location entries
    """
    entities_by_id = {str(e["entity_id"]): e for e in entities}
    locations = [e for e in entities if e.get("entity_type") == "location"]
    if not locations:
        return {}, {}

    clean_names: dict[str, str] = {}
    base_name_by_id: dict[str, str] = {}
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)

    # First pass: sanitize names and collect all overworld Sites of Grace for nearest-grace reference
    graces_by_layer: dict[str, list[tuple[str, str, str, float, float]]] = defaultdict(list)
    coords_by_id: dict[str, tuple[str, float, float]] = {}

    for ent in locations:
        eid = str(ent["entity_id"])
        raw_zh = str(ent.get("name_zh") or "").strip() or None
        raw_en = str(ent.get("name_en") or "").strip() or None
        cleaned = clean_location_name(raw_zh, raw_en)
        if cleaned and raw_zh and cleaned != raw_zh:
            clean_names[eid] = cleaned
        key_name = cleaned or raw_zh or raw_en or eid
        base_name_by_id[eid] = key_name
        groups[key_name].append(ent)

        geo = geography_by_id.get(eid)
        coord = _extract_world_coord(geo)
        if coord is not None:
            coords_by_id[eid] = coord
            gran = _place_granularity(eid, geo)
            if gran is not None and gran[0] == "赐福":
                graces_by_layer[coord[0]].append((
                    eid,
                    cleaned or raw_zh or raw_en or eid,
                    raw_en or cleaned or raw_zh or eid,
                    coord[1],
                    coord[2],
                ))

    def _nearest_distinct_grace(
        eid: str,
        own_base_name: str,
        max_dist: float = 550.0,
    ) -> tuple[str, str] | None:
        coord = coords_by_id.get(eid)
        if coord is None:
            return None
        layer, wx, wz = coord
        best_dist = max_dist
        best: tuple[str, str] | None = None
        for g_eid, g_zh, g_en, gx, gz in graces_by_layer.get(layer, ()):
            if g_eid == eid or g_zh == own_base_name:
                continue
            dist = math.hypot(wx - gx, wz - gz)
            if dist < best_dist:
                best_dist = dist
                best = (g_zh, g_en)
        return best

    hints: dict[str, dict[str, str]] = {}

    for base_name, members in groups.items():
        if len(members) == 1:
            # For singletons that still have a verified region distinct from their own name,
            # record a clean region hint for detail-page context only when helpful (e.g. legacy cleaned).
            ent = members[0]
            eid = str(ent["entity_id"])
            reg_zh, reg_en = _resolve_region_from_geo_and_id(eid, geography_by_id.get(eid), entities_by_id)
            if reg_zh and reg_zh != base_name:
                hints[eid] = {"zh": reg_zh, "en": reg_en or reg_zh}
            continue

        # Multi-member duplicate name group: build structured evidence for every member
        info: dict[str, dict[str, Any]] = {}
        for ent in members:
            eid = str(ent["entity_id"])
            geo = geography_by_id.get(eid)
            reg_zh, reg_en = _resolve_region_from_geo_and_id(eid, geo, entities_by_id)
            gran = _place_granularity(eid, geo)
            info[eid] = {
                "ent": ent,
                "reg_zh": reg_zh,
                "reg_en": reg_en or reg_zh,
                "gran_zh": gran[0] if gran else None,
                "gran_en": gran[1] if gran else None,
                "en": str(ent.get("name_en") or "").strip() or None,
                "coord": coords_by_id.get(eid),
            }

        # Check which members share identical region (or region + granularity)
        reg_counts: dict[str | None, int] = defaultdict(int)
        for item in info.values():
            reg_counts[item["reg_zh"]] += 1

        # First draft: region (+ granularity when multiple members share the same region)
        draft: dict[str, tuple[list[str], list[str]]] = {}
        for eid, item in info.items():
            parts_zh: list[str] = []
            parts_en: list[str] = []
            reg_zh = item["reg_zh"]
            reg_en = item["reg_en"]
            if reg_zh and reg_zh != base_name:
                parts_zh.append(reg_zh)
                parts_en.append(reg_en or reg_zh)
            need_gran = reg_counts[reg_zh] > 1 or not parts_zh
            if need_gran and item["gran_zh"]:
                parts_zh.append(item["gran_zh"])
                parts_en.append(item["gran_en"])
            draft[eid] = (parts_zh, parts_en)

        # Resolve remaining collisions inside the same (region, granularity) bucket
        buckets: dict[str, list[str]] = defaultdict(list)
        for eid, (p_zh, _) in draft.items():
            buckets[" · ".join(p_zh)].append(eid)

        for collision_ids in buckets.values():
            if len(collision_ids) <= 1:
                continue

            # 1) Try nearest verified Site of Grace if it disambiguates members cleanly
            nearest_map: dict[str, tuple[str, str] | None] = {
                eid: _nearest_distinct_grace(eid, base_name)
                for eid in collision_ids
            }
            # 2) Compute relative compass direction among colliding members with coordinates
            coord_members = [eid for eid in collision_ids if info[eid]["coord"] is not None]
            layer_groups: dict[str, list[str]] = defaultdict(list)
            for eid in coord_members:
                layer_groups[info[eid]["coord"][0]].append(eid)

            compass_map: dict[str, tuple[str, str]] = {}
            for layer, l_ids in layer_groups.items():
                if len(l_ids) >= 2:
                    mean_x = sum(info[eid]["coord"][1] for eid in l_ids) / len(l_ids)
                    mean_z = sum(info[eid]["coord"][2] for eid in l_ids) / len(l_ids)
                    for eid in l_ids:
                        _, wx, wz = info[eid]["coord"]
                        dx, dz = wx - mean_x, wz - mean_z
                        if abs(dx) > 1.0 or abs(dz) > 1.0:
                            compass_map[eid] = _compass_direction(dx, dz)

            # Check if distinct English names distinguish this bucket (e.g. Church Ruins vs Abandoned Church)
            en_vals = [info[eid]["en"] for eid in collision_ids]
            distinct_en = all(en_vals) and len(set(en_vals)) == len(collision_ids)

            # Apply nearest grace (when non-colliding) or compass direction
            nearest_zh_counts: dict[str, int] = defaultdict(int)
            for val in nearest_map.values():
                if val:
                    nearest_zh_counts[val[0]] += 1

            for eid in collision_ids:
                p_zh, p_en = draft[eid]
                ng = nearest_map.get(eid)
                comp = compass_map.get(eid)
                if ng and nearest_zh_counts[ng[0]] == 1:
                    p_zh.append(f"近「{ng[0]}」")
                    p_en.append(f"Near {ng[1]}")
                elif comp is not None:
                    p_zh.append(comp[0])
                    p_en.append(comp[1])
                elif distinct_en and info[eid]["en"]:
                    # English name already differs and renders as secondary label; keep clean region/granularity
                    pass

        for eid, (p_zh, p_en) in draft.items():
            zh_str = " · ".join(dict.fromkeys(p for p in p_zh if p))
            en_str = " · ".join(dict.fromkeys(p for p in p_en if p))
            if zh_str or en_str:
                hints[eid] = {"zh": zh_str or en_str, "en": en_str or zh_str}

    return clean_names, hints


def load_repository_geography_map(repository: Any) -> dict[str, dict[str, Any]]:
    """Read location geography enrichments (links, positions, coverage_note) from repository.

    For overlay repositories (e.g. The Hollow Throne), falls back read-only to the attached
    verified Vanilla baseline geography when the overlay itself carries no geography record
    for a matching location ID.
    """
    conn = getattr(repository, "_connection", None)
    build_id = getattr(repository, "build_id", None)
    if conn is None or not build_id or getattr(repository, "public_only", False):
        return {}

    result: dict[str, dict[str, Any]] = {}
    table_exists = getattr(repository, "_table_exists", None)
    if callable(table_exists) and table_exists("entry_enrichments"):
        for eid, sec_json in conn.execute(
            "SELECT entity_id, section_json FROM entry_enrichments "
            "WHERE build_id=? AND visibility='local_only' AND kind='geography' "
            "AND entity_id LIKE 'er:place:%'",
            (build_id,),
        ):
            try:
                data = json.loads(sec_json).get("data")
            except Exception:
                continue
            if isinstance(data, dict):
                result[str(eid)] = data

    # Read-only baseline fallback for overlay repositories whose locations omit local geography rows.
    if getattr(repository, "_overlay_mode", False):
        base_info = getattr(repository, "_overlay_base_info", None) or {}
        base_bid = base_info.get("build_id")
        if base_bid:
            try:
                for eid, sec_json in conn.execute(
                    "SELECT b.entity_id, b.section_json "
                    "FROM base.entry_enrichments AS b "
                    "JOIN entities AS e ON e.build_id=? AND e.entity_id=b.entity_id "
                    "WHERE b.build_id=? AND b.visibility='local_only' AND b.kind='geography' "
                    "AND b.entity_id LIKE 'er:place:%'",
                    (build_id, base_bid),
                ):
                    eid_s = str(eid)
                    if eid_s in result:
                        continue
                    try:
                        data = json.loads(sec_json).get("data")
                    except Exception:
                        continue
                    if isinstance(data, dict):
                        result[eid_s] = data
            except Exception:
                pass
    return result
