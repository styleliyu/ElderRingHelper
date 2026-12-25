"""Direct contradictions and optional lexical probes for offline review."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
import re
import unicodedata

from elden_rag.domain.answer import AnswerClaim, Evidence


_AMOUNT = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_NUMBER = re.compile(_AMOUNT)
_LIST_LABEL = re.compile(r"(?m)^[ \t]*\d+[.)][ \t]+")
_COMMON = frozenset("a an the is are was were and or at as for from has have in of on to with".split())
_METADATA = frozenset({"id", "version", "release", "revision", "source_refs", "sources"})
_LITERAL_STAT_KEYS = frozenset({
    "field", "value", "stat_id", "form_id", "configuration_id", "upgrade_level", "context",
    "affinity", "dataset_id", "build_id", "game_version", "data_version", "release",
})


def contradicts_literal_stat(text: str, items: Sequence[Evidence]) -> bool:
    """Only a whole, unqualified assignment to one unitless field is decisive."""
    if len(items) != 1:
        return False
    item = items[0]
    fact = item.structured_fact or {}
    if item.evidence_type != "stat" or item.strength != "direct" or item.text:
        return False
    label, value = fact.get("field"), fact.get("value")
    if not isinstance(label, str) or not label.strip() or not fact.keys() <= _LITERAL_STAT_KEYS:
        return False
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    expected = Decimal(str(value))
    if not expected.is_finite():
        return False
    field = re.escape(label.strip().casefold())
    assignment = rf"{field}(?:\s*[:：=是为]\s*|\s+is\s+)([-+]?[0-9]+(?:\.[0-9]+)?)[.。]?"
    match = re.fullmatch(assignment, text.strip().casefold().replace("−", "-"))
    return match is not None and Decimal(match.group(1)) != expected


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().replace("−", "-")


def _numbers(text: str) -> set[Decimal]:
    return {Decimal(value.replace(",", "")) for value in _NUMBER.findall(_LIST_LABEL.sub("", text))}


def _terms(text: str) -> set[str]:
    words = set(re.findall(r"[a-z]+", text)) - _COMMON
    terms = {word.removesuffix("s") if len(word) > 3 else word for word in words}
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        terms.update(run[i:i + 2] for i in range(len(run) - 1))
    return terms


def _content_key(key: str) -> bool:
    return key not in _METADATA and not key.endswith(("_id", "_ids", "_version", "_versions"))


def _values(value: object) -> Iterable[str]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if _content_key(str(key)):
                yield from _values(child)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for child in value:
            yield from _values(child)
    elif isinstance(value, (str, int, float)):
        yield _normalize(str(value))


def _named_amounts(items: Sequence[Evidence]) -> dict[str, set[Decimal]]:
    amounts: dict[str, set[Decimal]] = defaultdict(set)
    for item in items:
        fact = item.structured_fact or {}
        for key, value in fact.items():
            if not _content_key(key) or isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            label = fact.get("field") if key == "value" else key
            if isinstance(label, str) and label.strip():
                amounts[_normalize(label.strip())].add(Decimal(str(value)))
    return amounts


def _named_values_match(text: str, items: Sequence[Evidence]) -> bool:
    """Keep a named value attached to its own field when several numbers occur."""
    for field, amounts in _named_amounts(items).items():
        pattern = rf"(?<![a-z_]){re.escape(field)}\s*(?:[:=是为]|is\b)?\s*({_AMOUNT})"
        for literal in re.findall(pattern, text):
            if Decimal(literal.replace(",", "")) not in amounts:
                return False
    return True


def claim_text_supported(text: str, items: Sequence[Evidence]) -> bool:
    """Probe all the cited records together, after checking their scope."""
    claim = _normalize(text)
    observed = set()
    terms = set()
    for item in items:
        if item.structured_fact:
            values = _values(item.structured_fact)
            for key in item.structured_fact:
                if _content_key(key):
                    terms.update(_terms(_normalize(key)))
        else:
            values = (_normalize(item.text or ""),)
        for value in values:
            observed.update(_numbers(value))
            terms.update(_terms(value))
    numbers = _numbers(claim)
    if not numbers <= observed or (numbers and not _named_values_match(claim, items)):
        return False
    words = _terms(claim)
    return bool(words & terms) or bool(numbers and (not words or not terms))


def answer_numbers_supported(answer: str, claims: Sequence[AnswerClaim], items: Sequence[Evidence]) -> bool:
    """Detect amounts that appear only in the answer or move to another field."""
    text = _normalize(answer)
    amounts = _numbers(text)
    if not amounts:
        return True
    observed = {value for claim in claims for value in _numbers(_normalize(claim.text))}
    return amounts <= observed and _named_values_match(text, items)
