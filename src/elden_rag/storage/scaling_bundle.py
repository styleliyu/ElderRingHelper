"""Select one immutable scaling projection by its source database digest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.scaling_index import ScalingIndex, ScalingIndexError, open_scaling_index


BUNDLE_FORMAT = "weapon-scaling-indexes-v1"
_MAX_MANIFEST = 64 * 1024
_PIN = re.compile("[a-f0-9]{64}")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ScalingIndexError("duplicate scaling bundle key")
    return value


def _is_digest(value: Any) -> bool:
    return isinstance(value, str) and _PIN.fullmatch(value) is not None


def open_scaling_bundle(
    repository: ReadOnlyRepository, manifest: Path, sha256: str,
) -> ScalingIndex | None:
    if repository.public_only or getattr(repository, "is_mod_guide", False):
        return None
    if not _is_digest(sha256) or manifest.is_symlink() or not manifest.is_file():
        raise ScalingIndexError("invalid scaling manifest or digest")
    try:
        with manifest.open("rb") as handle:
            data = handle.read(_MAX_MANIFEST + 1)
        if len(data) > _MAX_MANIFEST or hashlib.sha256(data).hexdigest() != sha256:
            raise ScalingIndexError("unverified scaling manifest")
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except ScalingIndexError:
        raise
    except (OSError, ValueError, RecursionError) as exc:
        raise ScalingIndexError("unreadable scaling manifest") from exc
    if (not isinstance(obj, dict) or obj.keys() != {"format", "indexes"} or obj["format"] != BUNDLE_FORMAT
            or not isinstance(obj["indexes"], dict) or not obj["indexes"]
            or any(not _is_digest(k) or not _is_digest(v) for k, v in obj["indexes"].items())):
        raise ScalingIndexError("invalid scaling manifest")
    source = repository.manifest.get("database_sha256")
    if not _is_digest(source) or source not in obj["indexes"]:
        raise ScalingIndexError("unregistered detail build")
    return open_scaling_index(repository, manifest.parent / (source + ".sqlite3"), obj["indexes"][source])
