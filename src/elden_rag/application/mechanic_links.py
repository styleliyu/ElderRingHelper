"""Local-only catalogue links witnessed by reviewed Chinese mechanic chapters."""
from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from typing import Any

from elden_rag.application.entry_chapters import displayable, entry_displayable
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetailRequest
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.overlay import canonical_json, file_identity, sha256_text


_VERSION = "1.17.1"
_RAG = ("p1-d2fe4baf7e0b5b1e", "3f5f2275d8f6d828d9befcd9fbf70f7e3b8fc036ddb27e557c6806a27bbd1a74")
_DETAIL = ("p5-41657e2e69d7897f", "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed")
_IDENTITY = ("entity_id", "entity_type", "game_id", "name_zh", "name_en", "is_dlc", "verification_status")


@dataclass(frozen=True, slots=True)
class _Pair:
    item: str
    mechanic: str
    digest: str


# Each digest binds both identities, both local chapter sources and the Chinese
# text. A changed rule needs review even if it still names the item.
_PAIRS = (
    _Pair("er:goods:2010000", "er:mechanic:vanilla-scadutree-blessing",
          "c297f7a3ac6362a002ad42d52b73abedbda4063482604efb54b196db088849fd"),
    _Pair("er:goods:2010100", "er:mechanic:vanilla-revered-spirit-ash",
          "774e97bfdc1bad46ce30ebb59074735b4588a9e79bc5dd127186e39795710251"),
    _Pair("er:goods:8185", "er:mechanic:vanilla-remembrance-and-reinforcement",
          "53022ac6979b73c22b23894175401a09cc8cbb7d9a534c7a338a36ac99b8615b"),
    _Pair("er:goods:8500", "er:mechanic:vanilla-crafting-and-containers",
          "0f73674be3e7a6a47023d4cc15994327498dac0cf0fa16caa104ba969503e41d"),
    _Pair("er:goods:8158", "er:mechanic:vanilla-spirit-summoning",
          "5bca0ef081de2d47a82b95e61b4e3eba906ed6137d6f93b7699fe77ba6b4b7c7"),
    _Pair("er:goods:190", "er:mechanic:vanilla-great-runes",
          "0f9389eaed68f4b2df766ded7b70589e66caa1e105b990325e5b59201bbb2844"),
)
_BY_ID = {eid: pair for pair in _PAIRS for eid in (pair.item, pair.mechanic)}
MECHANIC_LINK_IDS = frozenset(_BY_ID)


def _snapshot(state: Any) -> tuple | None:
    catalog, facade = state.catalog_service, state.knowledge_facade
    search, detail = state.search_service, state.detail_projection_service
    site, = (c for c in state.public_catalogs if c.dataset_id == "eldenring")
    if (state.dataset_id != "eldenring" or state.detail_enabled is not True
            or state.detail_diagnostics.get("status") != "ready" or not callable(facade.get_entry_detail)
            or state.detail_diagnostics.get("build_id", catalog.build_id) != catalog.build_id
            or getattr(catalog, "_closed", False) or catalog.repository is not detail.repository
            or catalog.build_id != _DETAIL[0]):
        return None
    for service, pin in ((search, _RAG), (detail, _DETAIL)):
        repo = service.repository
        manifest = repo.manifest
        if (service.profile is not Profile.LOCAL_FULL or service.serving_dataset_id != "eldenring"
                or repo.public_only is not False or repo.is_mod_guide is not False or getattr(repo, "_closed", False)
                or getattr(repo, "_overlay_mode", False) or manifest.get("overlay_base") is not None
                or not displayable(manifest) or not _local_record(manifest)
                or manifest["active_build_id"] != repo.build_id or (repo.build_id, manifest["database_sha256"]) != pin
                or repo.verified_database_identity != file_identity(repo.database_path)):
            return None
    options, baseline = detail.repository.manifest["options"], detail.repository.manifest["rag_baseline"]
    if (not all(displayable(row) and _local_record(row) for row in (options, baseline))
            or options.get("detail_game_version") != _VERSION
            or (baseline["build_id"], baseline["database_sha256"]) != _RAG):
        return None
    if site.release != _VERSION and (state.dataset_publications or site.release is not None):
        return None
    if state.dataset_publications:
        pub = state.dataset_publications["eldenring"]
        if (pub.identity.dataset != "eldenring" or pub.identity.release != _VERSION
                or pub.rag_sha256 != _RAG[1] or pub.detail_sha256 != _DETAIL[1]):
            return None
    return catalog, site, facade, detail.repository, search.repository


def _listed(catalog: Any, site: Any, eid: str, row: dict[str, Any]) -> bool:
    if (not displayable(row) or row.get("availability", "available") != "available"
            or row["entity_id"] != eid or row["build_id"] != catalog.build_id
            or catalog.article_for_member(eid) != eid or eid not in catalog.member_ids[eid]
            or catalog.article_names[eid] != row["name_zh"] or catalog.article_names_en[eid] != row["name_en"]
            or not site.can_link(eid)):
        return False
    # Only catalogue names are eligible. Item text has its own use notices and
    # supplies no evidence for a link. Honour withdrawals of the identity.
    refs = row["source_refs"]
    return bool(refs) and all(
        ref.get("source_id") and ref.get("dataset") in (None, "eldenring")
        and ref.get("usage_restrictions") not in ("local", "local_only", "local-only", "private")
        and displayable({k: v for k, v in ref.items() if k != "usage_restrictions"}) for ref in refs
    )


def _matches(detail: dict[str, Any], row: dict[str, Any], version: str) -> bool:
    entry = detail["entry"]
    return (detail["schema_version"] == "entry-detail-v1" and detail["profile"] == Profile.LOCAL_FULL.value
            and detail["build_id"] == _DETAIL[0] and detail["data_version"] == version
            and detail["status"] == "found" and entry_displayable(detail) and entry["availability"] == "available"
            and entry["detail_kind"] == row["entity_type"] and entry["subcategory"] == row["subcategory"]
            and all(entry[key] == row[key] for key in _IDENTITY))


def _available(row: Any) -> bool:
    return displayable(row) and _local_record(row) and row.get("availability", "available") == "available"


def _tutorial_source(ref: dict[str, Any]) -> bool:
    return (ref.get("kind") == "fact"
            and ref["source_id"].startswith(("vanilla:TutorialBody:", "vanilla:TutorialBody_dlc01:"))
            and ref.get("game_version") == ref.get("revision") == _VERSION
            and ref.get("license") == "专有游戏与 Mod 内容（本地只读声明）"
            and ref.get("usage_restrictions") == Profile.LOCAL_FULL.value
            and _available(ref))


def _chapter(detail: dict[str, Any], kind: str) -> dict[str, Any] | None:
    sections = [s for s in detail["sections"] if s["kind"] == kind]
    if len(sections) != 1:
        return None
    section = sections[0]
    context, data = section.get("context"), section.get("data")
    if (section.get("availability") != "available" or not _available(section)
            or not _available(context) or context.get("game_version") != _VERSION
            or context.get("context") != "shared" or not _available(data) or "source_refs" in data):
        return None
    return section


def _witness(detail: dict[str, Any], item: dict[str, Any], rule: dict[str, Any]) -> str | None:
    overview, mechanic = _chapter(detail, "overview"), _chapter(detail, "mechanic")
    if not overview or not mechanic or rule.get("subcategory") == "mod_guide":
        return None
    source, = rule["source_refs"]
    ref, = overview["source_refs"]
    proof, = mechanic["source_refs"]
    # Capture dates and URLs differ between the two projections. Both complete
    # references are pinned below, and the entity must attest the overview.
    expected = {**ref, "dataset": "eldenring", "path": ref["url"], "file": ref["url"],
                "table": "game_text", "record_ids": [], "repository_url": None}
    if (source != expected or not _tutorial_source(ref) or not _tutorial_source(proof)
            or ref["source_id"] != proof["source_id"]):
        return None
    description, data = overview["data"]["description"], mechanic["data"]
    if (data.get("dataset_id") != "eldenring" or data.get("mode") != "standard"
            or data.get("evidence_level") != "game_text" or not isinstance(description, str)
            or description != rule.get("description") or description != detail["entry"].get("description")
            or description != data.get("summary")
            or item["name_zh"] not in description or not all(_available(row) for row in data["rules"])
            or not any(item["name_zh"] in row["description"] for row in data["rules"])):
        return None
    identities = [[row[key] for key in _IDENTITY] for row in (item, rule)]
    witness = [identities, overview["source_refs"], mechanic["source_refs"], description, data]
    return sha256_text(canonical_json(witness))


def mechanic_links(
    state: Any, raw: dict[str, Any], *, requested_id: str | None = None, local_access: bool = False,
) -> tuple[dict[str, str], ...]:
    """Only a caller that verified local access may request these links."""
    if local_access is not True:
        return ()
    try:
        eid = raw["entry"]["entity_id"]
        pair = _BY_ID.get(eid)
        if pair is None or (requested_id is not None and requested_id != eid) or state.dataset_id != "eldenring":
            return ()
        snapshot = _snapshot(state)
        if snapshot is None:
            return ()
        catalog, site, facade, repo, _ = snapshot
        version = "sha256:" + repo.manifest["manifest_sha256"]
        ids = (pair.item, pair.mechanic)
        rows = repo.get_entities_many(ids)
        if not all(_listed(catalog, site, key, rows[key]) for key in ids) or not _matches(raw, rows[eid], version):
            return ()
        mechanic = raw
        if eid == pair.item:
            request = EntryDetailRequest(entity_id=pair.mechanic, include=("overview", "mechanic"))
            mechanic = facade.get_entry_detail(request).model_dump(mode="json")
            if not _matches(mechanic, rows[pair.mechanic], version):
                return ()
        if (_witness(mechanic, rows[pair.item], rows[pair.mechanic]) != pair.digest
                or not all(_listed(catalog, site, key, rows[key]) for key in ids)):
            return ()
        current = _snapshot(state)
        if current is None or any(now is not before for now, before in zip(current, snapshot, strict=True)):
            return ()
        target = pair.mechanic if eid == pair.item else pair.item
        return ({"entity_id": target, "entity_type": rows[target]["entity_type"],
                 "name_zh": catalog.article_names[target], "name_en": catalog.article_names_en[target],
                 "rule_language": "zh"},)
    except (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return ()
