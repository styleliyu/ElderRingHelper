"""Project legacy mechanism declarations to player text without changing source evidence."""
from __future__ import annotations

import re

from elden_rag.domain.entry_detail import MechanicData, MechanicRuleItem, MechanicThresholdRow

_REFERENCE = re.compile(
    r"(?:[A-Za-z_]+#\d+|\ber:[a-z_]+:|[A-Za-z]+Param[A-Za-z]*|GR_MenuText|"
    r"\w+\.(?:fmg|dcx)\b|EMEVD|TalkESD|TAE 帧表|资料库|审计|事件脚本|可执行逻辑|未由参数表)"
)
_SOURCE_NOTE = re.compile(r"^(?:表\s*\d|正文第\d+页)")
_PARENTHESIS = re.compile(r"（([^（）]*)）")
_REFERENCE_RANGE = re.compile(r"MenuValueTableParam\s+\d+\.\.\d+\s*")


def _aside(match: re.Match[str]) -> str:
    content = match[1].split("，见 ")[0]
    if _SOURCE_NOTE.match(content) or _REFERENCE.search(content):
        return ""
    return f"（{content}）"


def player_mechanic_text(value: str | None) -> str | None:
    if not value:
        return None
    text = _PARENTHESIS.sub(_aside, value)
    text = re.sub(r"作者在表\s*\d+\s*特别说明", "作者说明", text)
    text = _REFERENCE_RANGE.sub("", text).replace("由 分为", "分为").replace("在 将", "将")
    text = re.sub(r"表\s*\d+\s*(?:所列|中|的)", "", text)
    text = re.sub(r"通过 \w+\.fmg ", "", text)
    text = text.replace("CalcCorrectGraph 曲线", "成长曲线").replace("Diff 对照", "差异对照")
    text = text.replace("c0000.anibnd.dcx", "角色动作文件").replace("，未混入本词条", "")
    text = text.replace("ceil(", "向上取整(").replace("底层补正", "补正").replace("底层伤害", "伤害")
    text = re.sub(r"[,，]对应底层 [^。；]+", "", text)
    if _SOURCE_NOTE.match(text):
        return None
    # Omit an unsupported clause as a unit, never turn a conditional claim into a fact.
    clauses = re.split(r"(?<=[。；])", text)
    result = "".join(part for part in clauses if not _REFERENCE.search(part)).strip()
    return result.removesuffix("；") or None


def _rule(rule: MechanicRuleItem) -> MechanicRuleItem | None:
    title = player_mechanic_text(rule.title)
    description = player_mechanic_text(rule.description)
    trigger = player_mechanic_text(rule.trigger)
    exceptions = tuple(player_mechanic_text(text) for text in rule.exceptions)
    if not title or not description or (rule.trigger and not trigger) or not all(exceptions):
        return None
    return MechanicRuleItem(
        title=title, description=description,
        trigger=trigger, effect=player_mechanic_text(rule.effect), exceptions=exceptions,
    )


def _threshold(row: MechanicThresholdRow) -> MechanicThresholdRow | None:
    label = player_mechanic_text(row.label)
    interval = player_mechanic_text(row.range_display)
    if not label or not interval:
        return None
    return MechanicThresholdRow(
        label=label, range_display=interval,
        value_display=player_mechanic_text(row.value_display),
        note=player_mechanic_text(row.note),
    )


def project_mechanic(data: MechanicData) -> MechanicData:
    def lines(values: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(text for value in values if (text := player_mechanic_text(value)))

    return data.model_copy(update={
        "coverage_note": None,
        "summary": player_mechanic_text(data.summary),
        "applies_to": lines(data.applies_to),
        "rules": tuple(item for row in data.rules if (item := _rule(row))),
        "thresholds": tuple(item for row in data.thresholds if (item := _threshold(row))),
        "limitations": lines(data.limitations),
        "global_impacts": lines(data.global_impacts),
        "vanilla_comparison": player_mechanic_text(data.vanilla_comparison),
    })
