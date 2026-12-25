"""Shared identity and source-link rules for independent mod guides."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlsplit


_GUIDE_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*-guide")
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}")
_QUERY_KEYS = {"tab", "file_id", "BH", "v", "category", "t"}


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
