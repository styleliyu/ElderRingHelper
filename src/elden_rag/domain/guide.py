"""Shared identity and source-link rules for independent mod guides."""
from __future__ import annotations

import re
from typing import Literal, get_args
from urllib.parse import parse_qsl, urlsplit

from .p0 import EntityType


_GUIDE_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*-guide")
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}")
_QUERY_KEYS = {"tab", "file_id", "BH", "v", "category", "t"}
_ENTITY_TYPES = get_args(EntityType)
GuideLinkKind = Literal["default_skill", "fixed_skill", "compatible_ash", "related"]
GUIDE_LINK_KINDS = get_args(GuideLinkKind)
GUIDE_LINK_TEXT_LIMIT = 1500


def guide_link_types(kind: str, source: str, target: str) -> bool:
    if kind == "related":
        return source in _ENTITY_TYPES and target in _ENTITY_TYPES
    if kind not in GUIDE_LINK_KINDS or source not in ("weapon", "shield"):
        return False
    return target == ("ash_of_war" if kind == "compatible_ash" else "skill")


def guide_link_text(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= GUIDE_LINK_TEXT_LIMIT
            and value.strip() == value and not re.search(r"[\x00-\x1f\x7f]", value))


def guide_link_evidence(evidence_zh: str, evidence_en: str, summary_zh: str, summary_en: str) -> bool:
    return (guide_link_text(evidence_zh) and guide_link_text(evidence_en)
            and isinstance(summary_zh, str) and isinstance(summary_en, str)
            and evidence_zh in summary_zh and evidence_en in summary_en)


def guide_id(value: str) -> str:
    if len(value) > 48 or not _GUIDE_ID.fullmatch(value):
        raise ValueError("invalid independent guide id")
    return value


def public_guide_host(host: str) -> bool:
    return bool(_HOST.fullmatch(host)) and not host.endswith((".local", ".internal", ".localhost"))


def public_guide_url(value: str) -> bool:
    if (not value.startswith("https://") or len(value) > 1024
            or re.search(r"[\s\\\x00-\x1f\x7f]", value)):
        return False
    try:
        parsed = urlsplit(value)
        if not parsed.hostname or parsed.netloc != parsed.hostname or not public_guide_host(parsed.hostname):
            return False
        pairs = parse_qsl(parsed.query, strict_parsing=True, keep_blank_values=True, max_num_fields=8)
    except ValueError:
        return False
    return all(key in _QUERY_KEYS and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", item) for key, item in pairs)
