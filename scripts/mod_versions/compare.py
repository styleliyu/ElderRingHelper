"""Compare a local release registry with reviewed public versions. No automatic upgrades."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
import json
from pathlib import Path
import re
import tomllib
from typing import Any

from elden_rag.domain.dataset import Publication

from .convergence import inspect_convergence
from .hollow_throne import inspect_guide


PINS = Path(__file__).resolve().parents[2] / "config" / "rag" / "mod-versions.toml"
LIVE = {"convergence": inspect_convergence, "the-hollow-throne": inspect_guide}
_NUMBER = r"(?:0|[1-9][0-9]{0,3})"
_GAME = rf"{_NUMBER}(?:\.{_NUMBER}){{2}}"
_MOD = rf"{_GAME}\.{_NUMBER}"
_EDITION = {
    "eldenring": re.compile(rf"(?P<version>{_GAME})"),
    "convergence": re.compile(rf"convergence-(?P<version>{_MOD})(?:/regulation-(?P<regulation>\d{{8}}))?"),
    "the-hollow-throne": re.compile(
        rf"tht-(?P<version>{_GAME})(?:-(?P<date>[0-9]{{4}}\.[0-9]{{1,2}}\.[0-9]{{1,2}}))?"
        r"(?:/regulation-(?P<regulation>\d{8}))?"
    ),
    "reforged": re.compile(rf"(?:reforged-)?(?P<version>{_MOD})"),
}


def _unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
    values = dict(items)
    if len(values) != len(items):
        raise ValueError("duplicate registry key")
    return values


def registry_versions(path: Path) -> dict[str, str]:
    """Use only explicit publication identities. Never infer releases from paths or aliases."""
    try:
        registry = json.loads(path.read_bytes(), object_pairs_hook=_unique)
        if (not isinstance(registry, dict) or registry.get("schema_version") != 2
                or not isinstance(registry.get("datasets"), list)):
            raise ValueError
        base = Publication.model_validate(registry["base"])
        if base.identity.dataset != "eldenring":
            raise ValueError
        result = {"eldenring": base.identity.release}
        for entry in registry["datasets"]:
            publication = Publication.model_validate(entry["publication"])
            dataset = publication.identity.dataset
            if dataset != entry["id"] or dataset in result:
                raise ValueError
            if publication.baseline and publication.baseline != base.identity:
                raise ValueError
            result[dataset] = publication.identity.release
        return result
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("expected a unique v2 registry with consistent publication and baseline identities") from None


def _label(key: str, release: str) -> dict[str, str] | None:
    match = _EDITION[key].fullmatch(release)
    if not match:
        return None
    fields = {k: v for k, v in match.groupdict().items() if v}
    if "date" in fields:
        try:
            fields["edition_date"] = date(*map(int, fields.pop("date").split("."))).isoformat()
        except ValueError:
            return None
    if "regulation" in fields:
        # A raw regulation code is not a dotted app version.
        fields["regulation_id"] = fields.pop("regulation")
    return fields


def _compare(local: dict[str, str], target: dict[str, Any]) -> str:
    installed = tuple(map(int, local["version"].split(".")))
    reviewed = tuple(map(int, target["version"].split(".")))
    if installed != reviewed:
        return "upstream_newer" if installed < reviewed else "registry_newer"
    if "edition_date" in target:
        if "edition_date" not in local:
            return "edition_unknown"
        if local["edition_date"] != target["edition_date"]:
            return "upstream_newer" if local["edition_date"] < target["edition_date"] else "registry_newer"
    return "version_label_matches"


def _observe(key: str, previous: dict[str, Any], fetch: Callable[[str], bytes]) -> dict[str, Any]:
    current = LIVE[key](fetch)
    if key == "the-hollow-throne":
        return {**previous, **current}
    translation = current["translation"]
    files = {name: item["sha256"] for name, item in current["sources"].items()}
    return {
        "channel": previous["channel"],
        "version": current["version"],
        "source": "https://github.com/The-Convergence-Team/ConvergenceER-Public/commit/" + current["commit_sha"],
        "manifest_sha256": current["manifest_sha256"],
        "file_count": current["file_count"],
        "files": files,
        "translation": translation["version"],
        "translation_source": "https://github.com/soarqin/ConvergenceER_CN/releases/tag/" + translation["tag"],
        "translation_sha256": translation["sha256"],
    }


def _changes(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    # Metadata-only commits and dates are distinct from changes to source files.
    changed = [name for name in ("version", "edition_date", "manifest_sha256", "translation", "translation_sha256")
               if before.get(name) != after.get(name)]
    changed.extend(f"files.{name}" for name, digest in before.get("files", {}).items()
                   if after["files"].get(name) != digest)
    return changed


def version_report(
    registry: Path, *, online: Iterable[str] = (), fetch: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    selected = set(online)
    if selected - LIVE.keys() or selected and fetch is None:
        raise ValueError("invalid live channel selection")
    local = registry_versions(registry)
    pins = tomllib.loads(PINS.read_text(encoding="utf-8"))
    if pins.pop("schema_version") != 1 or pins.keys() - {"reviewed_on"} != _EDITION.keys():
        raise ValueError("reviewed reference file is incomplete")
    checked = pins.pop("reviewed_on").isoformat()
    records = {}
    failures = []
    for key, reviewed in pins.items():
        if "edition_date" in reviewed:
            reviewed["edition_date"] = reviewed["edition_date"].isoformat()
        current = reviewed
        origin = "reviewed"
        changes: list[str] = []
        if key in selected:
            try:
                current = _observe(key, reviewed, fetch)
            except ValueError:
                failures.append(key)
                origin = "live_check_failed"
            else:
                origin = "live"
                changes = _changes(reviewed, current)
        version = _label(key, local[key]) if key in local else None
        state = "unrecognized_label" if key in local else "unregistered"
        if version:
            state = _compare(version, current)
        row = {
            "registry": version, "comparison": state, "source_status": origin,
            "reference": current, "changes_since_review": changes if origin == "live" else None,
        }
        if key == "convergence":
            row["translation_label_matches"] = current["translation"] == current["version"]
        if key == "reforged":
            base = _label("eldenring", local["eldenring"])
            row["base_app_label_matches"] = bool(base and base["version"] == current["app"])
        records[key] = row
    return {
        "schema_version": 1, "reviewed_on": checked, "live_failures": failures,
        "datasets": records, "untracked_registrations": len(local.keys() - _EDITION.keys()),
    }


def needs_review(report: dict[str, Any]) -> bool:
    if report["live_failures"] or report["untracked_registrations"]:
        return True
    for record in report["datasets"].values():
        if record["changes_since_review"]:
            return True
        if record["comparison"] == "unregistered":
            continue
        if (record["comparison"] != "version_label_matches" or record.get("translation_label_matches") is False
                or record.get("base_app_label_matches") is False):
            return True
    return False
