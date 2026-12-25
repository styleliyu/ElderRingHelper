"""Direct contradictions and optional lexical probes for offline review."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
import re
import unicodedata

from elden_rag.domain.answer import AnswerClaim, Evidence
from elden_rag.domain.equipment import FIELD_LABELS


_AMOUNT = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_NUMBER = re.compile(_AMOUNT)
_LIST_LABEL = re.compile(r"(?m)^[ \t]*\d+[.)][ \t]+")
_COMMON = frozenset("a an the is are was were and or at as for from has have in of on to with".split())
_METADATA = frozenset({"id", "version", "release", "revision", "source_refs", "sources"})
_STAT_CONTEXT = frozenset({
    "stat_id", "form_id", "configuration_id", "upgrade_level", "context",
    "affinity", "dataset_id", "build_id", "game_version", "data_version", "release",
})
_FIELD_LABELS = {
    key: tuple(dict.fromkeys((key, key.replace("_", " "), label)))
    for key, label in FIELD_LABELS.items() if "." not in key
}
_FIELD_KEYS = {name: key for key, names in _FIELD_LABELS.items() for name in names}
_SINGLE_VALUE_KEYS = _STAT_CONTEXT | {"field", "value"}
_PROJECTED_KEYS = _STAT_CONTEXT | frozenset(_FIELD_LABELS) | {
    "damage_types", "requirements", "scaling", "status_buildup",
}
_ASSIGNMENT = re.compile(r"(.+?)(?:[:：=是为]|\bis\b)\s*([-+]?[0-9]+(?:\.[0-9]+)?)[.。]?")


def _field_names(label: str) -> tuple[str, ...]:
    name = label.strip().casefold()
    return _FIELD_LABELS.get(_FIELD_KEYS.get(name, name), (name,))


def contradicts_literal_stat(text: str, items: Sequence[Evidence]) -> bool:
    """Only a whole, unqualified assignment to one unitless field is decisive."""
    if len(items) != 1:
        return False
    item = items[0]
    fact = item.structured_fact or {}
    if item.evidence_type != "stat" or item.strength != "direct" or item.text:
        return False
    match = _ASSIGNMENT.fullmatch(text.strip().casefold().replace("−", "-"))
    if not match:
        return False
    name = match.group(1).strip()
    if fact.keys() <= _PROJECTED_KEYS and name in _FIELD_KEYS:
        value = fact.get(_FIELD_KEYS[name])
    elif fact.keys() <= _SINGLE_VALUE_KEYS:
        label = fact.get("field")
        if not isinstance(label, str) or not label.strip() or name not in _field_names(label):
            return False
        value = fact.get("value")
    else:
        return False
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    expected = Decimal(str(value))
    if not expected.is_finite():
        return False
    return Decimal(match.group(2)) != expected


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
                for name in _field_names(label):
                    amounts[_normalize(name)].add(Decimal(str(value)))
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
            for key in (*item.structured_fact, item.structured_fact.get("field")):
                if isinstance(key, str) and _content_key(key):
                    for name in _field_names(key):
                        terms.update(_terms(_normalize(name)))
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
