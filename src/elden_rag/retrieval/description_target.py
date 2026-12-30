"""Recognize an acquisition question around a description without removing its subject."""
from __future__ import annotations

import re

from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.route_frames import ACQUISITION, DIRECTIONS, METHOD, off_topic, unsupported_prerequisite


OBTAIN_FRAME = (
    r"(?:应该?|要)?(?:(?:去|在|到|从)?(?:哪[里儿]?|何处|什么地方|什么地点)|怎么|怎样|如何)"
    r"(?:才能|可以|能够?|可)?(?:拿到|获得|获取|取得|入手|找到|寻找)"
)
OBTAIN_QUESTION = re.compile(rf"^(?:{OBTAIN_FRAME}),?|,?(?:{OBTAIN_FRAME})$")
_SHORT_QUESTION = re.compile(
    r",?(?:在(?:哪[里儿]?|何处)拿?|(?:怎么|如何|怎样)(?:拿|得到)|的?(?:获取|获得)(?:位置|地点|方式|方法))$"
)
_COMPOUND = re.compile(
    r"不|未|非|没有|无法|无需|别|排除|除了|除外|以外|之外|和|与|及|跟|或|还是|分别|还有|"
    r"材料|素材|配方|制作|锻造石|所需|需要|前置|质变|仅限|只要|至少|至多|大于|小于|高于|低于"
)
_EFFECT_CONTEXT = re.compile(
    r"(?:想要?|能|可以|能够)?(?:更?大幅|小幅|暂时|持续)?"
    r"(?:提升|提高|增加|增强|强化|加快|延长|减少|减轻|降低|缩短|抵抗|免疫|防止)"
    r"[^的,]{2,}(?:的|,)[^在从,]{3,}"
)


def unverified_name(query: str) -> bool:
    """An explicit hypothetical or missing name is not a description of a different item."""
    return bool(re.fullmatch(
        r"(?:请问|搜索|查找|查询)?\s*(?:不存在|虚构|杜撰|编造|找不到|未收录|没有收录)的\s*\S.+",
        normalize_query(query).strip(),
    ))


def effect_with_context(subject: str) -> bool:
    """An effect clause followed by a separate clue about the unnamed object."""
    return _EFFECT_CONTEXT.fullmatch(subject) is not None


def obtain_subject(query: str) -> str:
    """Keep one unconstrained description for both planning and evidence verification."""
    text = normalize_query(query).replace(" ", "").removeprefix("请问").rstrip("?。")
    subject, count = OBTAIN_QUESTION.subn("", text)
    if not count:
        subject, count = _SHORT_QUESTION.subn("", text)
    if count != 1 or not re.fullmatch(r"[\u3400-\u9fff]+(?:,[\u3400-\u9fff]+)?", subject):
        return ""
    if (_COMPOUND.search(subject) or ACQUISITION.search(subject) or DIRECTIONS.search(subject)
            or METHOD.search(subject) or off_topic(subject) or unsupported_prerequisite(subject)):
        return ""
    return subject
