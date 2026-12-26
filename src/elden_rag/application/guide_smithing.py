"""Project the reviewed Reforged Hewg price table as one indivisible guide."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re

from ..domain.mod_items import ModItem


_GUIDE = "er:mechanic:reforged-guide-armament-upgrading"
_HEWG = "er:npc:reforged-guide-smithing-master-hewg"
_URL = "https://err.fandom.com/wiki/Armament_Upgrading"
_PAGE = "ERR Wiki · Armament Upgrading · "
_RULES = "Upgrade rules · Smithing Master Hewg · Kalé · Enemy Drops"
_SELLER = "Smithing Master Hewg"
_ANCIENT = "Smithing Master Hewg · Ancient"
_PRICES = "Smithing Stone Prices · Tier "


class _Unverified(ValueError):
    """Incomplete or conflicting evidence disables the whole calculator."""


def _require(condition: bool) -> None:
    if not condition:
        raise _Unverified


@dataclass(frozen=True)
class _Step:
    track: str
    weapon_zh: str
    entity_id: str
    first: int
    last: int
    number: int | None

    @property
    def per_level(self) -> int:
        return 1 if self.number is None else 3

    @property
    def quantity(self) -> int:
        return (self.last - self.first + 1) * self.per_level


def _steps() -> tuple[_Step, ...]:
    rows = []
    for track, weapon, prefix, count, span in (
        ("regular", "普通武器", "", 8, 3),
        ("somber", "失色武器", "somber-", 9, 1),
    ):
        base = f"er:material:reforged-guide-{prefix}"
        for n in range(1, count + 1):
            rows.append(_Step(track, weapon, f"{base}smithing-stone-{n}", (n - 1) * span + 1, n * span, n))
        final = count * span + 1
        rows.append(_Step(track, weapon, base + "ancient-dragon-smithing-stone", final, final, None))
    return tuple(rows)


_STEPS = _steps()
_LOCATORS = {
    _GUIDE: _RULES,
    _HEWG: _SELLER,
    **{s.entity_id: _ANCIENT if s.number is None else f"{_PRICES}{s.number}" for s in _STEPS},
}


def _revision(items: Mapping[str, ModItem]) -> str:
    """Bind each section to its exact role, allowing unrelated references on a card."""
    _require(_LOCATORS.keys() <= items.keys())
    revisions = set()
    for eid, item in items.items():
        if eid not in _LOCATORS:
            for source in item.sources:
                if source.url == _URL:
                    section = source.locator.removeprefix(_PAGE)
                    _require(section not in (_RULES, _SELLER, _ANCIENT) and not section.startswith(_PRICES))
            continue
        sources = [s for s in item.sources if s.url == _URL or s.locator.startswith(_PAGE)]
        _require(len(sources) == 1)
        source = sources[0]
        _require(source.url == _URL and source.locator == _PAGE + _LOCATORS[eid])
        revisions.add(source.revision)
    _require(len(revisions) == 1)
    return revisions.pop()


def _fact(item: ModItem, zh: str, en: str) -> tuple[str, str]:
    matches = [f for f in item.facts if f.label_zh == zh or f.label_en == en]
    _require(len(matches) == 1)
    fact = matches[0]
    _require((fact.label_zh, fact.label_en) == (zh, en))
    return fact.value_zh, fact.value_en


def _price(item: ModItem, step: _Step) -> int:
    quote = _fact(item, "商店购买", "Merchant")
    evidence = [(a.evidence_zh, a.evidence_en) for a in item.acquisition_evidence if a.method == "merchant"]
    _require(evidence == [quote] and item.acquisition_types.count("merchant") == 1)
    match = re.search(r"每块 ([1-9][0-9]{0,8}) 卢恩", quote[0])
    if not match:
        raise _Unverified
    unit = int(match[1])
    _require(unit <= 100_000_000)
    if step.number is None:
        _require(not any(f.label_zh == "强化区间" or f.label_en == "Upgrade range" for f in item.facts))
        _require((item.summary_zh, item.summary_en) == (
            f"将{step.weapon_zh}从 +{step.last - 1} 强化到 +{step.last}，不另收卢恩工费。",
            f"Completes a {step.track} weapon’s final upgrade from +{step.last - 1} to +{step.last} without a rune fee.",
        ))
        _require(quote == (
            f"击败艾尔登之兽后，铁匠修古无限供应，每块 {unit} 卢恩。",
            f"After defeating the Elden Beast, buy unlimited stones from Smithing Master Hewg for {unit} runes each.",
        ))
    else:
        levels = f"+{step.first}" if step.first == step.last else f"+{step.first} → +{step.last}"
        _require(_fact(item, "强化区间", "Upgrade range") == (
            f"{step.weapon_zh} {levels}，每级 3 块，该阶合计 {step.quantity} 块。",
            f"Upgrades a {step.track} weapon through {levels}. Three per level, {step.quantity} for this tier.",
        ))
        total = unit * step.quantity
        _require(quote == (
            f"任意{step.weapon_zh}升至 +{step.last} 后，铁匠修古无限供应。每块 {unit} 卢恩，买齐该阶需 {total} 卢恩。",
            f"Upgrade any {step.track} weapon to +{step.last} for unlimited stock at Smithing Master Hewg. "
            f"Pay {unit} runes each or {total} for the tier.",
        ))
    return unit


def _check_hewg(hewg: ModItem, first: int, ancient: int) -> None:
    _require(_fact(hewg, "解锁示例", "Example") == (
        f"普通武器升至 +3 即可解锁无限购买锻造石【1】，每块 {first} 卢恩。",
        f"A regular weapon at +3 unlocks unlimited Smithing Stone [1] purchases for {first} runes each.",
    ))
    _require(_fact(hewg, "古龙岩", "Ancient stones") == (
        f"击败艾尔登之兽后，古龙岩锻造石和古龙岩失色锻造石均可无限购买，每块 {ancient} 卢恩。",
        "After the Elden Beast, Ancient Dragon Smithing Stones and Somber Ancient Dragon Smithing Stones "
        f"have unlimited stock at {ancient} runes each.",
    ))


def _check_budget(guide: ModItem, regular: int, somber: int) -> None:
    _require((guide.summary_zh, guide.summary_en) == (
        "重铸取消武器强化工费。普通武器每级要 3 块锻造石，同一阶升 3 级共 9 块。"
        "失色武器每级要 3 块对应阶的失色锻造石。最终一级改用古龙岩锻造石。",
        "Reforged removes the rune fee for upgrades. Regular weapons need three stones per level, "
        "or nine per tier. Somber weapons need three per tier. The last upgrade uses an ancient dragon stone.",
    ))
    stock_zh, stock_en = _fact(guide, "无限购买", "Unlimited stock")
    _require(stock_zh.startswith("先用任意一把武器升完该阶，再向铁匠修古购买。"))
    _require(stock_en.startswith("Finish a tier with any weapon to buy its stones from Smithing Master Hewg."))
    _require(_fact(guide, "满级材料预算", "Full purchase cost") == (
        f"全部材料向修古购买时，普通武器 +25 共需 {regular} 卢恩，失色武器 +10 共需 {somber} 卢恩。"
        "两种古龙岩锻造石都要击败艾尔登之兽后才可无限购买。",
        f"Buying every stone costs {regular} runes to reach regular +25 or {somber} for somber +10. "
        "Both ancient dragon stones have unlimited stock after defeating the Elden Beast.",
    ))


def smithing_guide(dataset: str, items: Mapping[str, ModItem]) -> dict | None:
    """Build once at mount. Never expose partial tiers or fall back to other merchants."""
    if dataset != "reforged-guide":
        return None
    try:
        revision = _revision(items)
        prices = {s.entity_id: _price(items[s.entity_id], s) for s in _STEPS}
        ancient = {prices[s.entity_id] for s in _STEPS if s.number is None}
        _require(len(ancient) == 1)
        _check_hewg(items[_HEWG], prices[_STEPS[0].entity_id], ancient.pop())
        tiers = []
        totals = {"regular": 0, "somber": 0}
        for step in _STEPS:
            unit = prices[step.entity_id]
            totals[step.track] += unit * step.quantity
            tiers.append({
                "track": step.track, "entity_id": step.entity_id,
                "first_level": step.first, "last_level": step.last, "per_level": step.per_level,
                "unit_runes": unit, "requires_elden_beast": step.number is None,
            })
        _check_budget(items[_GUIDE], totals["regular"], totals["somber"])
    except _Unverified:
        return None
    return {"revision": revision, "source_url": _URL, "guide_id": _GUIDE, "tiers": tiers}
