"""Display names shared by local place lookup and article disambiguation."""
from __future__ import annotations

import re


_SERIAL_SUFFIX_RE = re.compile(
    r"（(?:交界地|幽影之地|地下区域|宁姆格福|湖之利耶尼亚|亚坛高原|盖利德|巨人山顶|化圣雪原)·第\d+处）$"
)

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
