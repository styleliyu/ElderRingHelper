"""Local-only, read-time repair of same-flag vanilla reward collisions.

The stored er-ap row identifies a product and an approximate area. The P10
award independently identifies its recipient and slot. Neither names a boss.
Unmodified rows remain available to offline audits and other datasets.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from elden_rag.storage.map_routes import _geography_sources, _local_record, acquisition_evidence
from elden_rag.storage.overlay import canonical_json, file_identity, sha256_text

if TYPE_CHECKING:
    from elden_rag.storage.repository import ReadOnlyRepository


_RAG = ("p1-d2fe4baf7e0b5b1e", "3f5f2275d8f6d828d9befcd9fbf70f7e3b8fc036ddb27e557c6806a27bbd1a74")
_DETAIL = ("p5-41657e2e69d7897f", "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed")
_MAP_LOTS = "65b51392ec892ba10980aa7c78f1d9a28120b89e56973626a093a2405870904b"
# These source keys bind the entire registered fact, including its permitted
# use, revision and original version. No dump or source path is needed.
_REGULATION = "def49fe2519e9b1dd7e95ed65b8a8ff5d4ae44182df7e1c2639aeed16b7d4bc5"
_LOCATION = "3fd38b9e995a9dfe453dfb8717fb2103cf83075f259dd3afec0ca6342b629772"
_REWARD = "77391c7b32ab0b50297759b9517716d11a65d863b0e41e8c47fc96b2d4a806a5"
_SLOTS = "b41d5d4d9dc8c65b3bca72ed87eb0a4c77d9bdc4cf320f3b6788b17c80ad795d"
_GEOGRAPHY = "f7949bfa234972c37cc456fc05eb57264aa9c64eb84290d77dcc25ba42d99e93"
# Decoded, build-independent exchange row with no registered shop opening.
# The same row must also be excluded by both readers' remembrance checks.
_NO_OPENING = "308690cce9074361a2846980d457fdb5d647c25b0dad9fdec862881f52423510"
# SHA256 of [old acquisition ID, P10 acquisition ID, reward flag, region].
# Only these pairs passed the registered item catalogue, positive map slot
# and multi-product cleaning checks. An English title alone is insufficient.
_BINDINGS = frozenset({
    "104facbabaa98643f533ed3c7dddaeb54b04f75b976396c8638aa252da2d92fc",
    "f06b7d1ea6450b2dfa0626e2d432a562de13be5d9c4b25fe94bfb54846cba528",
    "f28055bc7437a54e447445790adf11aff264a114f4a83200efbed40aa07e6fe9",
    "1bb4dc67b6f2e12dc276f6f9c19be348370b3adc7b07d96d9468646965fadc57",
    "a983f04f23caa03eb0761155b9357e1825ab3d3bb797b78b965e22cd6a8e040e",
    "fe0ee6e40ca8e35af1ef7a029ba132a8f17952a48fa2f0806db0da2ae0658d08",
    "b0e56acecf571ae160398205230e0cfaa58342b1be66d5124ecc343dd67e9c8b",
    "3cf790336fb1b5f18c56cd6770e5da5134af8d8ee0e769be1bb0f40cf23f6533",
    "5070d399e4e9b9acc92b26e88bc083a6ba9a66a59bd236b85c31d13a6db55d96",
    "6f42867944ad02e036e1bdd827139e497e799554525c27cdd8034e59c01d88f1",
})
_EMPTY = ("source_entity_id", "requirements", "prerequisites", "earliest_stage", "is_repeatable")
_Row = dict[str, Any]


@dataclass(frozen=True, slots=True)
class AcquisitionRepairs:
    replacements: dict[str, _Row]
    excluded: frozenset[str]
    by_id: dict[str, _Row]
    by_entity: dict[str, tuple[_Row, ...]]
    _originals: dict[str, _Row]

    def project(self, row: _Row) -> _Row:
        """Preserve the columns of both the decoded and narrow retrieval views."""
        key = row.get("acquisition_id")
        original = self._originals.get(key)
        if not original or not row.get("entity_id") or not row.items() <= original.items():
            return row
        updated = self.replacements[key]
        return {field: deepcopy(updated[field]) for field in row}


def _pinned(repo: ReadOnlyRepository, expected: tuple[str, str], schema: int) -> bool:
    manifest = repo.manifest
    if (repo._closed or repo.public_only or repo.is_mod_guide or repo._overlay_mode
            or manifest.get("overlay_base") is not None or manifest.get("public_only", False) is not False
            or manifest.get("profile", "local-full") != "local-full"
            or manifest["schema_version"] != schema or not _local_record(manifest)
            or (repo.build_id, manifest["database_sha256"]) != expected
            or not repo.verified_database_identity
            or file_identity(repo.database_path) != repo.verified_database_identity):
        return False
    db = repo._ro_conn()
    main, = (path for _, name, path in db.execute("PRAGMA database_list") if name == "main")
    return bool(main and file_identity(Path(main)) == repo.verified_database_identity
                and db.execute("PRAGMA query_only").fetchone()[0] == 1
                and db.execute("""
                    SELECT 1 FROM main.build_manifest WHERE build_id=? AND schema_version=? AND manifest_sha256=?
                """, (repo.build_id, schema, manifest["manifest_sha256"])).fetchone())


def _pair(rag: ReadOnlyRepository, detail: ReadOnlyRepository) -> bool:
    if not _pinned(rag, _RAG, 1) or not _pinned(detail, _DETAIL, 2):
        return False
    manifest = detail.manifest
    baseline, options = manifest["rag_baseline"], manifest["options"]
    return (
        (baseline["build_id"], baseline["database_sha256"]) == _RAG
        and baseline["manifest_sha256"] == rag.manifest["manifest_sha256"]
        and options["detail_game_version"] == "1.17.1"
        and options["player_repair_v2"]["dataset_id"] == "eldenring"
        and _MAP_LOTS in options["location_enemy_completion"]["sources"].values()
        and all(_local_record(row) for row in
                (options, baseline, options["player_repair_v2"], options["location_enemy_completion"]))
    )


def _digest(ref: object) -> str:
    return sha256_text(canonical_json(ref))


def _unavailable_exchanges(repo: ReadOnlyRepository, other: ReadOnlyRepository) -> frozenset[str]:
    # Do not consult excluded_acquisition_ids here. That property would ask
    # the active request for the same plan while it is still being built.
    def reviewed(reader: ReadOnlyRepository) -> set[str]:
        offers = getattr(reader, "exchange_offers", None)
        if not offers or not offers.excluded:
            return set()
        result = set()
        for raw in reader._ro_conn().execute("""
            SELECT * FROM main.acquisitions WHERE build_id=? AND acquisition_type='remembrance_exchange'
        """, (reader.build_id,)):
            if raw["acquisition_id"] not in offers.excluded:
                continue
            row = reader._decode_row("acquisitions", raw)
            row.pop("build_id")
            if _digest(row) == _NO_OPENING:
                result.add(row["acquisition_id"])
        return result

    return frozenset(reviewed(repo) & reviewed(other))


def _registered(db: sqlite3.Connection, build: str) -> set[str]:
    registered = set()
    for row in db.execute("""
        SELECT source_key,source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM main.sources WHERE build_id=? AND kind='fact' AND dataset IS NULL AND source_key IN (?,?,?,?)
    """, (build, _REGULATION, _LOCATION, _REWARD, _SLOTS)):
        ref = dict(row)
        key = ref.pop("source_key")
        if key == _digest(ref) and _local_record(ref):
            registered.add(key)
    return registered


def _awards(repo: ReadOnlyRepository) -> dict[str, _Row]:
    """Only decode the two registered forms of empty P10 award and er-ap clues."""
    db = repo._ro_conn()
    registered = _registered(db, repo.build_id)
    valid = {}
    for raw in db.execute("""
        SELECT * FROM main.acquisitions WHERE build_id=? AND acquisition_type='boss_reward'
          AND (acquisition_id LIKE 'er-ap:%' OR acquisition_id LIKE 'p10-boss-reward:%'
               OR acquisition_id LIKE 'p10-event:boss_reward:%')
    """, (repo.build_id,)):
        row = repo._decode_row("acquisitions", raw)
        if (not acquisition_evidence(row) or any(row[k] is not None for k in _EMPTY)
                or not all(re.fullmatch(r"[1-9][0-9]*", row[k] or "")
                           for k in ("source_flag_id", "local_param_row_id"))):
            continue
        key = row["acquisition_id"]
        expected = {_REGULATION, _LOCATION} if key.startswith("er-ap:") else {_REGULATION, _REWARD}
        if key.startswith("p10-event:"):
            expected.add(_SLOTS)
        refs = row["source_refs"]
        if len(refs) == len(expected) and expected <= registered and {_digest(ref) for ref in refs} == expected:
            valid[key] = row
    return valid


def _slot(row: _Row, awards: dict[str, _Row]) -> int | None:
    key, lot, flag = row["acquisition_id"], row["local_param_row_id"], row["source_flag_id"]
    member, origin = row["entity_id"], row["source_record_id"]
    if row["region"] is not None or row["location"] is not None or row["verification_status"] != "pending_region":
        return None
    if key.startswith("p10-boss-reward:") and origin == f"BOSS_REWARD_LOT:{flag}":
        prefix = f"p10-boss-reward:{lot}:"
    elif key.startswith("p10-event:boss_reward:") and origin in awards and origin.startswith("p10-boss-reward:"):
        parent = awards[origin]
        root = parent["local_param_row_id"]
        if parent["source_flag_id"] != flag or int(root) >= int(lot) or not _slot(parent, awards):
            return None
        prefix = f"p10-event:boss_reward:{root}:{lot}:"
    else:
        return None
    slot, _, suffix = key.removeprefix(prefix).partition(":")
    if key.startswith(prefix) and len(slot) == 1 and slot in "12345678" and suffix == member:
        return int(slot)
    return None


def _product(row: _Row) -> tuple[str, str] | None:
    region, location = row["region"], row["location"]
    record, lot, member = row["source_record_id"], row["local_param_row_id"], row["entity_id"]
    tags = row["source_tags"]
    if (not region or not location or not location.startswith(region + " :: ")
            or row["verification_status"] != "verified_item_id_with_derived_region"
            or not isinstance(tags, list) or "Boss" not in tags or not all(isinstance(tag, str) for tag in tags)
            or not re.fullmatch(r"[1-9][0-9]*", record)
            or row["acquisition_id"] != f"er-ap:{record}:{lot}:{member}"):
        return None
    product, _, reference = location.removeprefix(region + " :: ").partition(" - ")
    return product, reference


def _reference(detail: ReadOnlyRepository, region: str, reference: str) -> str | None:
    """Keep only literal location names with a geography edge to the stated region."""
    prefix, _, name = reference.partition(" ")
    if prefix not in {"around", "near", "in", "at"} or not name:
        return None
    db = detail._ro_conn()
    # Restrict the indexed name first. Reversing this join parses the full
    # geography projection for every candidate merely to test json_valid.
    for raw, in db.execute("""
        SELECT json_remove(g.section_json,'$.data.positions','$.data.map_image','$.data.map_images')
        FROM main.entities e CROSS JOIN main.entry_enrichments g
          ON e.build_id=g.build_id AND e.entity_id=g.entity_id
        WHERE e.build_id=? AND e.entity_type='location' AND e.name_en_normalized=? AND e.name_en=?
          AND g.kind='geography' AND g.visibility='local_only' AND json_valid(g.section_json)
    """, (detail.build_id, name.casefold(), name)):
        section = json.loads(raw)
        if (not isinstance(section, dict) or section.get("kind") != "geography"
                or section.get("availability") not in ("available", "partial") or not _local_record(section)):
            continue
        context, refs, data = section.get("context"), section.get("source_refs"), section.get("data")
        if (not isinstance(context, dict) or not _local_record(context) or not _geography_sources(refs)
                or any(_digest(ref) != _GEOGRAPHY for ref in refs) or not isinstance(data, dict)
                or not _local_record(data) or not isinstance(links := data.get("links"), list)):
            continue
        for link in links:
            if not isinstance(link, dict) or link.get("relation") != "region" or not _local_record(link):
                continue
            parent = db.execute("""
                SELECT name_en FROM main.entities
                WHERE build_id=? AND entity_id=? AND entity_type='location' AND name_zh=?
            """, (detail.build_id, link.get("entity_id"), link.get("name"))).fetchone()
            if parent and parent[0]:
                label = parent[0]
                if region in (label, label.removesuffix(" Plateau"), label.removesuffix(" Plain"),
                              label.rpartition(", ")[2]):
                    return reference
    return None


def _matches(repo: ReadOnlyRepository, other: ReadOnlyRepository, detail: ReadOnlyRepository) -> AcquisitionRepairs | None:
    unavailable = _unavailable_exchanges(repo, other)
    peer = _awards(other)
    awards = {}
    for key, row in _awards(repo).items():
        if key in peer and row == {**peer[key], "build_id": repo.build_id}:
            awards[key] = row
    names = {}
    for reader in (repo, other):
        found = dict(reader._ro_conn().execute("""
            SELECT entity_id,name_en FROM main.entities WHERE build_id=? AND name_en IS NOT NULL
            AND identity_id IS NULL AND form_id IS NULL AND verification_status='verified_by_game_id'
        """, (reader.build_id,)))
        names = found if reader is repo else {k: v for k, v in names.items() if found.get(k) == v}
    targets = defaultdict(list)
    products = {}
    for key, row in awards.items():
        if row["entity_id"] not in names:
            continue
        if slot := _slot(row, awards):
            targets[row["source_flag_id"], names[row["entity_id"]]].append((row, slot))
        elif key.startswith("er-ap:") and (parts := _product(row)):
            products[key] = parts
    replacements, by_id, by_entity = {}, {}, {}
    for key, (product, reference) in products.items():
        old = awards[key]
        matches = targets[old["source_flag_id"], product]
        if len(matches) != 1 or product == names[old["entity_id"]]:
            continue
        target, slot = matches[0]
        if _digest([key, target["acquisition_id"], old["source_flag_id"], old["region"]]) not in _BINDINGS:
            continue
        member, lot = target["entity_id"], target["local_param_row_id"]
        if any(extra not in unavailable for reader in (repo, other) for extra, in reader._ro_conn().execute("""
            SELECT acquisition_id FROM main.acquisitions WHERE build_id=? AND entity_id=? AND acquisition_id<>?
        """, (reader.build_id, member, target["acquisition_id"]))):
            continue
        # The original recipient must still have its own named reward on the
        # same lot. A shared flag alone is never enough to reassign a result.
        if not any(name == names[old["entity_id"]] and all(awards[sibling][k] == old[k] for k in (
                "entity_id", "source_flag_id", "local_param_row_id", "region"))
                for sibling, (name, _) in products.items()):
            continue
        new_id = f"er-ap:{old['source_record_id']}:{lot}:{member}"
        if new_id in awards or member in by_entity or int(lot) >= int(old["local_param_row_id"]):
            return None
        new = {
            **old, "acquisition_id": new_id, "entity_id": member, "local_param_row_id": lot,
            "location": _reference(detail, old["region"], reference),
            "source_tags": [*old["source_tags"], f"ItemLotParam_map:{lot}:{slot}"],
        }
        replacements[key] = by_id[new_id] = new
        by_entity[member] = (new,)
    if not replacements:
        return None
    return AcquisitionRepairs(replacements, frozenset(replacements), by_id, by_entity,
                              {key: awards[key] for key in replacements})


def acquisition_repairs(repo: ReadOnlyRepository, counterpart: ReadOnlyRepository) -> AcquisitionRepairs | None:
    """Return corrections for this side only, after checking both live local mounts."""
    try:
        rag, detail = (repo, counterpart) if repo.build_id == _RAG[0] else (counterpart, repo)
        if _pair(rag, detail):
            return _matches(repo, counterpart, detail)
    except (AttributeError, IndexError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return None
    return None
