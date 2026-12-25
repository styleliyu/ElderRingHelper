"""Read stable Convergence and Simplified Chinese release metadata without fetching assets."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any


_REPOSITORY = "The-Convergence-Team/ConvergenceER-Public"
_TRANSLATION = "soarqin/ConvergenceER_CN"
_API = f"https://api.github.com/repos/{_REPOSITORY}"
_CONTENTS = _API + "/contents/DownloaderContent/"
HEAD_URL = _API + "/commits/main"
VERSION_URL = _CONTENTS + "version.txt?ref={ref}"
MANIFEST_URL = _CONTENTS + "manifest_v2.json?ref={ref}"
TRANSLATION_URL = f"https://api.github.com/repos/{_TRANSLATION}/releases/latest"

_SOURCES = {
    "regulation": "mod/regulation.bin",
    "engus_item": "mod/msg/engus/item_dlc02.msgbnd.dcx",
    "engus_menu": "mod/msg/engus/menu_dlc02.msgbnd.dcx",
    "zhocn_item": "mod/msg/zhocn/item_dlc02.msgbnd.dcx",
    "zhocn_menu": "mod/msg/zhocn/menu_dlc02.msgbnd.dcx",
}
_REF = r"[0-9a-f]{40}"
_VERSION = r"(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){3}"
_DIGEST = r"[0-9a-f]{64}"
_Fetch = Callable[[str], bytes]


def is_convergence_url(url: str) -> bool:
    """Accept only public metadata requests for this source."""
    return url in (HEAD_URL, TRANSLATION_URL) or any(
        re.fullmatch(re.escape(template.removesuffix("{ref}")) + _REF, url)
        for template in (VERSION_URL, MANIFEST_URL)
    )


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid metadata")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    _require(len(pairs) == len(result))
    return result


def _object(raw: bytes) -> dict[str, Any]:
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _require(isinstance(value, dict))
    return value


def _positive(number: int) -> int:
    _require(type(number) is int and 0 < number < 2**63)
    return number


def _timestamp(value: str) -> str:
    _require(bool(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value)))
    datetime.fromisoformat(value)
    return value


def _head(fetch: _Fetch) -> tuple[str, str]:
    head = _object(fetch(HEAD_URL))
    ref = head["sha"]
    _require(bool(re.fullmatch(_REF, ref)))
    _require(head["html_url"] == f"https://github.com/{_REPOSITORY}/commit/{ref}")
    return ref, _timestamp(head["commit"]["committer"]["date"])


def _contents(fetch: _Fetch, template: str, ref: str) -> bytes:
    path = template.removeprefix(_API + "/contents/").partition("?")[0]
    blob = _object(fetch(template.format(ref=ref)))
    _require(blob["type"] == "file" and blob["path"] == path and blob["encoding"] == "base64")
    _require(blob["html_url"] == f"https://github.com/{_REPOSITORY}/blob/{ref}/{path}")
    data = base64.b64decode(blob["content"].replace("\n", "").replace("\r", ""), validate=True)
    _require(len(data) == _positive(blob["size"]))
    # The Contents API identifies the decoded Git blob, including its header.
    header = f"blob {len(data)}\0".encode("ascii")
    _require(hashlib.sha1(header + data, usedforsecurity=False).hexdigest() == blob["sha"])
    return data


def _manifest(data: bytes) -> dict[str, Any]:
    manifest = _object(data)
    _require(bool(re.fullmatch(_REF, manifest["commitHash"])))
    files = manifest["files"]
    _require(isinstance(files, dict) and len({key.casefold() for key in files}) == len(files))
    for path, entry in files.items():
        _require("\\" not in path and ":" not in path and not {"", ".", ".."}.intersection(path.split("/")))
        _positive(entry["size"])
        _require(bool(re.fullmatch(_DIGEST, entry["sha256"])))
    return {
        "content_commit_sha": manifest["commitHash"],
        "manifest_sha256": hashlib.sha256(data).hexdigest(),
        "file_count": len(files),
        "sources": {key: {"size": files[path]["size"], "sha256": files[path]["sha256"]}
                    for key, path in _SOURCES.items()},
    }


def _translation(fetch: _Fetch) -> dict[str, Any]:
    release = _object(fetch(TRANSLATION_URL))
    _require(release["draft"] is False and release["prerelease"] is False)
    tag = release["tag_name"]
    match = re.fullmatch(rf"v({_VERSION})_zhoCN-([0-9]{{8}})", tag)
    if not match:
        raise ValueError("invalid release tag")
    date.fromisoformat(match[2])
    _require(release["html_url"] == f"https://github.com/{_TRANSLATION}/releases/tag/{tag}")
    assets = release["assets"]
    _require(isinstance(assets, list))
    asset, = [item for item in assets if item["name"] == f"ConvergenceER_{tag}.zip"]
    _require(asset["state"] == "uploaded" and bool(re.fullmatch("sha256:" + _DIGEST, asset["digest"])))
    return {
        "version": match[1],
        "tag": tag,
        "published_at": _timestamp(release["published_at"]),
        "asset_id": _positive(asset["id"]),
        "size": _positive(asset["size"]),
        "sha256": asset["digest"].removeprefix("sha256:"),
    }


def inspect_convergence(fetch: Callable[[str], bytes]) -> dict[str, Any]:
    """Verify a coherent main-branch snapshot and a separately published translation."""
    stage = "main commit"
    try:
        ref, updated = _head(fetch)
        stage = "stable version"
        version = _contents(fetch, VERSION_URL, ref).decode("ascii").removesuffix("\n").removesuffix("\r")
        _require(bool(re.fullmatch(_VERSION, version)))
        stage = "file manifest"
        manifest = _manifest(_contents(fetch, MANIFEST_URL, ref))
        stage = "Chinese translation"
        translation = _translation(fetch)
        stage = "main commit stability"
        _require(_head(fetch) == (ref, updated))
    except Exception:
        # Fetch errors may contain URLs, local file names or untrusted response data.
        raise ValueError(f"Convergence metadata check failed at {stage}") from None
    return {
        "version": version,
        "commit_sha": ref,
        "committed_at": updated,
        **manifest,
        "translation": translation,
    }
