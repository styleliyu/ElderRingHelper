"""Short source notes for guide previews, derived from complete bilingual cards."""
from __future__ import annotations

from datetime import date
import re

from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_ERTE_POSTS = "https://www.nexusmods.com/eldenring/mods/2747?tab=posts"
_REPLY_DATE = re.compile(rf"({_DATE}) 作者回复 · 未标版号")
_PATCH_CLAIM = re.compile(
    r"(?<![0-9.])3[0-9]\.[0-9]+|(?:ERTE|v|version|patch|update|版本|补丁)\s*[0-9]+\.[0-9]+"
    r"|(?:后续|未来|下个|下一)(?:版本|补丁|更新|推测)|将(?:于|在).{0,12}(?:版本|补丁|更新)|预计|计划加入"
    r"|\b(?:next|future|upcoming|later|planned)\s+(?:patch(?:es)?|versions?|releases?|updates?|builds?)\b",
    re.I,
)
_NIGHT_PAGE = re.compile(r"https://www\.nexusmods\.com/eldenring/mods/11844(?:\?tab=(?:description|logs|posts|files))?")
_NIGHT_FILES = "https://www.nexusmods.com/eldenring/mods/11844?tab=files"
_NIGHT_FIELD = re.compile(r"(Weapon|Arts|Goods|Accessory|Protector)(Name|Info|Caption)(_dlc01)?\.fmg #([1-9][0-9]{0,9})")
_CLEVER_FILES = "https://www.nexusmods.com/eldenring/mods/1928?tab=files"
_CLEVER_ENGLISH = "Clever's Moveset Modpack 26.2 · 2026-08-29 · engus"
_CLEVER_SKILL = re.compile(
    r"EquipParamWeapon · ([1-9][0-9]*) · swordArtsParamId ([1-9][0-9]*) · WeaponName \1 · ArtsName and ArtsCaption \2"
)
_CLEVER_DEFAULT = re.compile(
    r"WeaponName(_dlc01|) ([1-9][0-9]*) · EquipParamWeapon \2 · swordArtsParamId ([1-9][0-9]*)"
    r" · ArtsName\1 \3(?: · WeaponCaption\1 \2)?"
)
_CLEVER_FIELDS = re.compile(
    r"(?:Weapon|Arts|Gem|Accessory|Goods)Name(?:_dlc01)? · [1-9][0-9]* · English menu name"
    r"|GemName and GemCaption · [1-9][0-9]*(?: · EquipParamWeapon [1-9][0-9]* · ArtsName [1-9][0-9]*)?"
    r"|EquipParamWeapon and WeaponName · [1-9][0-9]* · ArtsName and ArtsCaption [1-9][0-9]*"
    r"|WeaponName and WeaponCaption · [1-9][0-9]* · ArtsName and ArtsCaption · [1-9][0-9]*"
    r"|AccessoryName, AccessoryInfo and AccessoryCaption · [1-9][0-9]*"
)
_ENGLISH_RECORD = re.compile(r"\bengus\b|\.fmg\b", re.I)
_GRACE_REVISION = re.compile(r"\b(?:(?:Alpha(?: Build)?|Graceborne) [av]?|a)(0\.[0-9]+(?:\.[0-9]+)*)\b")
_STANDALONE = re.compile(r"\bstandalone (v[0-9]+(?:\.[0-9]+)+)\b")
_PACK = re.compile(r"\b(?:Modpack|Pack) ([0-9]+(?:\.[0-9]+)+)\b")

# These package records establish item identity or equipment data only. The
# gameplay text on the same card may describe a different release.
_PACKAGE_REFERENCES = {
    "age-of-night-guide": (11844, {
        "The Age of Night · 1.5.0 · local item identity and icon only",
        "The Age of Night · 1.5.0 · Same-release equipment parameters",
    }),
    "graceborne-guide": (5207, {
        "graceborne-guide 0.2.7.5 · local package",
        "Graceborne · 0.2.7.5 · Same-release equipment parameters",
    }),
    "clever-guide": (1928, {
        "clever-guide 26.2 · local package",
        "Clever’s Moveset Modpack · 26.2 · Same-release equipment parameters",
    }),
}


def _text_sources(dataset: str, item: ModItem) -> tuple[ModItemSource, ...]:
    package = _PACKAGE_REFERENCES.get(dataset)
    if not package:
        return item.sources
    project, auxiliary = package
    url = f"https://www.nexusmods.com/eldenring/mods/{project}?tab=files"
    return tuple(
        source for source in item.sources
        if source.url != url or source.revision not in auxiliary
    )


def _note(zh: str, en: str) -> ModItemFact | None:
    # A cut-off suffix can turn a historical comparison into an apparent current release.
    if len(zh) > 22 or len(en) > 42:
        return None
    return ModItemFact(label_zh="资料依据", label_en="Source", value_zh=zh, value_en=en)


def _versions(text: str, pattern: str, separator: str = " / ") -> list[str]:
    versions = text.split(separator)
    if any(not re.fullmatch(pattern, v) for v in versions):
        return []
    keys = [tuple(map(int, version.split("."))) for version in versions]
    return versions if keys == sorted(set(keys)) else []


def _grace(zh: str, en: str, revisions: set[str]) -> ModItemFact | None:
    if zh != en or not zh.startswith("Alpha "):
        return None
    versions = _versions(zh.removeprefix("Alpha "), r"0\.[12](?:\.[0-9]{1,2}){0,2}")
    cited = {v for revision in revisions for v in _GRACE_REVISION.findall(revision)}
    if not versions or not cited.issubset(versions):
        return None
    text = "Alpha " + "/".join(versions)
    return _note(text, text)


def _night_locators(sources: tuple[ModItemSource, ...]) -> set[str] | None:
    confirmed = set()
    for source in sources:
        parts = source.locator.split(" · ")
        if not _NIGHT_PAGE.fullmatch(source.url) or len(parts) < 3 or parts[0] != "lhydrosa" or not all(parts):
            return None
        version = source.revision.split(" · ")[1]
        named = re.findall(r"(?<![0-9.])[0-9]+(?:\.[0-9]+){2,3}(?![0-9.])", source.locator)
        if any(v != version for v in named):
            return None
        if parts[1] == version:
            confirmed.add(version)
    return confirmed


def _night_english(source: ModItemSource) -> bool:
    prefix = "lhydrosa · 1.5.0 · engus · "
    if source.url != _NIGHT_FILES or not source.locator.startswith(prefix):
        return False
    if source.revision.split(" · ")[1] != "1.5.0":
        return False
    # A text field must identify the same table, DLC and row as its preceding name.
    rows: dict[tuple[str, str | None, str], set[str]] = {}
    current = None
    for field in source.locator[len(prefix):].split(", "):
        part = _NIGHT_FIELD.fullmatch(field)
        if not part:
            return False
        table, column, dlc, row = part.groups()
        key = table, dlc, row
        if column == "Name":
            if key in rows:
                return False
            current = key
            rows[key] = set()
        elif key != current or column in rows[key]:
            return False
        else:
            rows[key].add(column)
    tables = tuple(key[0] for key in rows)
    return all(rows.values()) and (len(rows) == 1 or tables in {("Weapon", "Goods"), ("Goods", "Goods")})


def _night_text_candidate(source: ModItemSource) -> bool:
    if _ENGLISH_RECORD.search(source.locator):
        return True
    # The same file page also hosts the author's changelog. It is not a game text table.
    return (
        source.url == _NIGHT_FILES
        and source.revision.startswith("The Age of Night · 1.5.0 · ")
        and not source.locator.startswith("lhydrosa · 1.5.0 · CHANGELOG-1.5.0.txt · ENGLISH · ")
    )


def _night(zh: str, en: str, revisions: set[str], sources: tuple[ModItemSource, ...]) -> ModItemFact | None:
    prefix = "黑夜时代 "
    if not zh.startswith(prefix):
        return None
    raw, _, suffix = zh[len(prefix):].partition(" · ")
    if suffix not in {"", "中文名暂译"}:
        return None
    expected = "The Age of Night " + raw + (" · Unofficial Chinese name" if suffix else "")
    versions = _versions(raw, r"1\.[0-9]{1,2}\.[0-9]{1,2}(?:\.[0-9]{1,2})?")
    if not versions or en != expected:
        return None
    cited = [revision.split(" · ") for revision in revisions]
    if any(len(r) != 3 or r[0] != "The Age of Night" or not re.fullmatch(_DATE, r[2]) for r in cited):
        return None
    if {r[1] for r in cited} != set(versions) or len({r[2] for r in cited}) != 1:
        return None
    try:
        date.fromisoformat(cited[0][2])
    except ValueError:
        return None
    text = "/".join(versions)
    compact = _note(prefix + text, "The Age of Night " + text)
    native = [s for s in sources if _night_text_candidate(s)]
    if not native and compact:
        return compact
    confirmed = _night_locators(sources)
    if confirmed is None or (not compact and confirmed != set(versions)):
        return None
    if not native:
        return _note(f"资料涵盖 {len(versions)} 个版本", f"{len(versions)} cited versions")
    if len(native) != 1 or not _night_english(native[0]) or versions[-1] != "1.5.0":
        return None
    if len(sources) == 1:
        return _note("黑夜时代 1.5.0 · 包内英文", "The Age of Night 1.5.0 · English pack text")
    if len(versions) == 1:
        return _note("黑夜时代 1.5.0 · 资料与包内英文", "Night 1.5.0 · notes and English pack text")
    older = "/".join(versions[:-1])
    label = f"旧版 {older} · 1.5.0 包内英文" if len(versions) == 2 else f"旧{older}·1.5.0包内英文"
    separated = _note(label, f"{older} notes · 1.5.0 pack text")
    if separated or confirmed != set(versions):
        return separated
    count = len(versions) - 1
    return _note(f"旧版资料 {count} 版·1.5.0包内英文", f"{count} older versions · 1.5.0 pack text")


def _erte_reply(zh: str, en: str, item: ModItem) -> ModItemFact | None:
    match = _REPLY_DATE.fullmatch(zh)
    if not match or en != f"Author reply {match[1]} · patch unspecified":
        return None
    try:
        day = date.fromisoformat(match[1])
    except ValueError:
        return None
    # The author's English month names stay fixed regardless of the user's locale.
    stamp = f"{day.day} {_MONTHS[day.month - 1]} {day.year:04d}"
    revision = f"BelgerMod · {stamp} · no patch number in reply"
    locator = re.compile(rf"Posts / BelgerMod / {stamp} (?:[1-9]|1[0-2]):[0-5][0-9](?:AM|PM) / [^\s/].*")
    for source in item.sources:
        if source.url != _ERTE_POSTS or source.revision != revision or not locator.fullmatch(source.locator):
            return None
        if _PATCH_CLAIM.search(source.locator):
            return None
    if _PATCH_CLAIM.search(item.summary_zh) or _PATCH_CLAIM.search(item.summary_en):
        return None
    if any(_PATCH_CLAIM.search(text) for f in item.facts for text in (f.label_zh, f.label_en, f.value_zh, f.value_en)):
        return None
    return _note(zh, f"Author reply {match[1]} · no patch stated")


def _erte(zh: str, en: str, revisions: set[str]) -> ModItemFact | None:
    if (zh, en) == ("指南未标版号 · 现版待核", "Unversioned guide · current behavior unverified"):
        if len(revisions) == 1 and re.fullmatch(
            "Unversioned ERTE guide · public index read " + _DATE, next(iter(revisions)),
        ):
            return _note(zh, "Unversioned guide · current patch unknown")
        return None
    raw, _, suffix = zh.partition(" · ")
    if suffix != "日志记录，后续未核" or en != raw + " · patch notes, later changes unverified":
        return None
    versions = _versions(raw, r"3[0-9]\.[0-9]{1,2}", " → ")
    if not versions or revisions != {f"ERTE {v} · BelgerMod" for v in versions}:
        return None
    history = "→".join(versions)
    return _note(f"日志 {history}，后续未核", f"{history} notes · later unverified")


def _clever_skill_text(
    zh: str, en: str, item: ModItem, sources: tuple[ModItemSource, ...],
) -> ModItemFact | None:
    title = re.fullmatch(r"整包 26\.2 的英文名称与效果说明。([\u3400-\u9fff]{2,24})为本图鉴译名。", zh)
    if not title or title[1] not in item.summary_zh:
        return None
    if en != "English name and effect from pack 26.2. The Chinese skill name is a guide translation.":
        return None
    labels = [(f.label_zh, f.label_en) for f in item.facts]
    if labels.count(("对应武器", "Weapon")) != 1 or labels.count(("效果", "Effect")) != 1:
        return None
    primary = 0
    comparisons = set()
    for source in sources:
        if _CLEVER_SKILL.fullmatch(source.locator):
            primary += 1
            continue
        comparison = re.fullmatch(r"GemName and GemCaption · [1-9][0-9]* · separate ([a-zA-Z -]+) ash", source.locator)
        if not comparison or comparison[1] in comparisons or not any(
            cn.startswith("与") and cn.endswith("的区别") and name == "Compared with " + comparison[1]
            for cn, name in labels
        ):
            return None
        comparisons.add(comparison[1])
    if len(comparisons) != sum(name.startswith("Compared with ") for _, name in labels):
        return None
    return _note("整包 26.2 · 英文名称与效果", "Pack 26.2 · English name and effect") if primary == 1 else None


def _clever(zh: str, en: str, item: ModItem, sources: tuple[ModItemSource, ...]) -> ModItemFact | None:
    revisions = set()
    package_fields = []
    for source in sources:
        if source.revision == _CLEVER_ENGLISH:
            if source.url != _CLEVER_FILES:
                return None
            package_fields.append(source.locator)
            continue
        if (
            _ENGLISH_RECORD.search(source.revision) or _ENGLISH_RECORD.search(source.locator)
            or source.revision.startswith("Clever's Moveset Modpack 26.2 · 2026-08-29 · ")
            or "local package" in source.revision or "Same-release equipment parameters" in source.revision
        ):
            return None
        revisions.add(source.revision)
    if not revisions:
        return _clever_skill_text(zh, en, item, sources)
    if any(not (_CLEVER_DEFAULT.fullmatch(loc) or _CLEVER_FIELDS.fullmatch(loc)) for loc in package_fields):
        return None
    # Local names cannot replace a missing author citation for the pack roster or for a standalone moveset.
    packs = {v for revision in revisions for v in _PACK.findall(revision)}
    releases = {v for revision in revisions for v in _STANDALONE.findall(revision)}
    if packs != {"26.2"} or len(releases) != 1:
        return None
    version = next(iter(releases))
    if not re.fullmatch(r"v[12]\.[0-9]{1,3}(?:\.[0-9]{1,2})?", version):
        return None
    # The pack confirms inclusion, while the standalone author notes describe the moves.
    moves = {
        (
            f"整包 26.2 {scope}，动作参考作者独立版 {version}",
            f"Pack 26.2 {term}, moves from the author’s standalone {version}",
        )
        for scope, term in (("收录", "roster"), ("开局装备", "gear"))
    }
    moves.add((
        f"整包 26.2 的获取方式，动作参照独立版 {version}。整包按键与适配范围可能有差异。",
        f"Pack 26.2 acquisition, moves based on standalone {version}. Inputs and compatibility can vary.",
    ))
    if (zh, en) in moves:
        return _note(f"整包 26.2 · 动作据单体 {version}", f"Pack 26.2 · moves from standalone {version}")
    if (zh, en) == (
        f"整包 26.2 列出光刃系列，款式、颜色和动作参考作者独立版 {version}",
        f"Pack 26.2 lists the family. Variants, colors and moves follow the author’s standalone {version}.",
    ):
        return _note(f"整包 26.2 · 单体资料 {version}", f"Pack 26.2 · standalone notes {version}")
    return None


def _golden(item: ModItem, revisions: set[str]) -> ModItemFact | None:
    if len(revisions) != 1 or not re.fullmatch(
        "社区 Wiki · 未标版次 · 公开索引 " + _DATE, next(iter(revisions)),
    ):
        return None
    # An undated wiki page can still describe numbered changes to the item.
    pairs = [(item.summary_zh, item.summary_en), *((f.value_zh, f.value_en) for f in item.facts)]
    if any(re.search(r"[0-9]+\.[0-9]+(?:\.[0-9]+| ?(?:及以后|之前|以后))", text) for text, _ in pairs):
        return None
    if any(
        re.search(r"未标版[本次号]|未注明模组版次|未给出模组版次|未编号|未分版", zh)
        and re.search(r"\bundated\b|without specifying a mod release", en)
        for zh, en in pairs
    ):
        return _note("社区资料未标版次", "Unversioned community reference")
    return None


_SOURCE_LABELS = {
    "graceborne-guide": ("版本", "Version"),
    "erte-guide": ("版本", "Version"),
    "age-of-night-guide": ("资料版本", "Source version"),
    "clever-guide": ("适用版本", "Version"),
}


def mod_source_version(dataset: str, item: ModItem) -> ModItemFact | None:
    """Describe the cited material without inferring the player's installed version."""
    if dataset not in _SOURCE_LABELS and dataset != "golden-age-guide":
        return None
    facts = [
        fact for fact in item.facts
        if fact.label_zh in {"版本", "适用版本", "资料版本"} or fact.label_en in {"Version", "Source version"}
    ]
    sources = _text_sources(dataset, item)
    revisions = {s.revision for s in sources}
    if not revisions:
        return None
    if dataset == "golden-age-guide":
        return None if facts else _golden(item, revisions)
    if len(facts) != 1 or (facts[0].label_zh, facts[0].label_en) != _SOURCE_LABELS[dataset]:
        return None
    zh, en = facts[0].value_zh, facts[0].value_en
    if dataset == "age-of-night-guide":
        return _night(zh, en, revisions, sources)
    if dataset == "erte-guide":
        return _erte(zh, en, revisions) or _erte_reply(zh, en, item)
    if dataset == "graceborne-guide":
        return _grace(zh, en, revisions)
    return _clever(zh, en, item, sources)
