"""Local-only, read-time repair of vanilla acquisition collisions and methods.

The stored er-ap row identifies a product and an approximate area. The P10
award independently identifies its recipient and slot. Neither names a boss.
Unmodified rows remain available to offline audits and other datasets.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from copy import deepcopy
import csv
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from elden_rag.storage.acquisition_labels import LocationLabels, labels_for_methods
from elden_rag.storage.local_repairs import _RepairInputs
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
_SHOPS = "d237017688b8915a7c6ddd091eda4b0b52b1c68b9953d0b72c2156a05ecd8c17"
_MERCHANTS = "68ef2cf3fae64de712467affcb7fe72ce8d5ebf3440f58d5957ab5b675174256"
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
# Audited against shop_open_ranges and merchant_shops at b8173e6. Each digest
# covers every acquisition of the affected item plus both records of the
# same-flag control offer, ordered by acquisition ID, excluding only build_id.
# The two incantations have independent cathedral offers. The 500-rune kit belongs
# to a different menu from the 300-rune kit. Keep all bare P10 evidence.
_SHOP_REVIEWS = (
    ("er:goods:7001", "7770456", ("900001", "900011", "900021", "900031"), "100901:er:goods:8000",
     "c9b79debb87764c78d3625a881c99bec4e8cc1fdd9051c385549f3ba1d9d57e3"),
    ("er:goods:7020", "7770458", ("900003", "900013", "900023", "900033"), "100903:er:goods:920",
     "b53b7225b19c7dd65ca756c44c669c95085e509047d9769f5b6bc6d806b7deff"),
    ("er:goods:8500", "7770013", ("101879",), "100501:er:goods:8500",
     "462a2aa838d6861ebf765125d2a096ec5f4727692dbb3e19ab4e9db0b40a664d"),
)
# The six stock flags select complete product histories, including the bare
# P10 rows and independent offers. A flag alone cannot locate a menu.
_COMMUNION_FLAGS = ("190000", "190020", "190040", "290500", "290750", "290760")
_COMMUNION_HISTORY = "8290f6a248507d115881534227a70d382bce95e466e30a3ed82505f68cf09b87"
_COMMUNION_SITES = {
    "601016000": ("m60_48_36", "Cathedral of Dragon Communion", "Caelid"),
    "601006000": ("m60_41_35", "Church of Dragon Communion", "Limgrave"),
}
_MENU_TABLES = {
    "shop_rows.tsv": "307b7703b5e7e372d0335d4a63a1e62480d97b10cdf984d6d63190161a3dc641",
    "shop_open_ranges.tsv": "64adea5273afe5c1a5dd07cb9028f1b8c6c26a671b888bdb43338884565404d9",
    "merchant_shops.tsv": "7e1684d42f6355aa10ed662bf20eec80ec65eccb33f1d552d6c8dd37299502c1",
}
_Row = dict[str, Any]


@dataclass(frozen=True, slots=True)
class AcquisitionRepairs:
    replacements: dict[str, _Row]
    excluded: frozenset[str]
    by_id: dict[str, _Row]
    by_entity: dict[str, tuple[_Row, ...]]
    _originals: dict[str, _Row]
    removed_merchant_regions: frozenset[tuple[str, str]] = frozenset()
    method_updates: dict[str, _Row] = field(default_factory=dict)
    merchant_updates: dict[str, _Row] = field(default_factory=dict)
    menu_sellers: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    withheld_pickups: dict[str, tuple[str, str]] = field(default_factory=dict)
    withheld_merchant_places: frozenset[str] = frozenset()
    location_labels: LocationLabels = field(default_factory=dict)
    npc_events: dict[str, _Row] = field(default_factory=dict)

    def seller_for_label(self, row: Mapping[str, Any]) -> str | None:
        """Disambiguate an existing vendor name without adding a location or a price."""
        slot = row.get("local_param_row_id")
        offer = self.menu_sellers.get(slot) if isinstance(slot, str) else None
        if not offer or row.get("acquisition_type") != "merchant":
            return None
        member, flag, name = offer
        if (row.get("entity_id") != member or row.get("source_flag_id") != flag
                or row.get("acquisition_id") != f"er-ap:{row.get('source_record_id')}:{slot}:{member}"):
            return None
        place = row.get("location")
        if isinstance(place, str) and place.rsplit(" - ", 1)[-1] == "from " + name:
            return name
        return None

    def original(self, row: _Row) -> _Row:
        """Keep the original evidence available for independent checks."""
        key = row.get("acquisition_id")
        if self.method_updates.get(key) == row or self.merchant_updates.get(key) == row:
            return deepcopy(self._originals[key])
        return row

    def project(self, row: _Row) -> _Row:
        """Preserve the columns of both the decoded and narrow retrieval views."""
        key = row.get("acquisition_id")
        if key in self.withheld_pickups and row.get("acquisition_type") == "pickup":
            # "unknown" is itself searchable. Withdrawing a claim must not create a new match.
            return {**row, "acquisition_type": None}
        if key in self.withheld_merchant_places:
            return {**row, **{field: None for field in ("region", "region_zh", "location", "location_zh") if field in row}}
        original = self._originals.get(key)
        if not original or not row.get("entity_id") or not row.items() <= original.items():
            return row
        updated = self.method_updates.get(key) or self.merchant_updates.get(key) or self.replacements[key]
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


# The child pickup cites the disputed AP itself. Its independently anchored
# chest and the other family's valid parent/child pair must survive.
_WITHDRAW_PICKUPS = (
    "er-ap:7900245:1039530050:er:goods:4660",
    "er-ap:7773538:2049430500:er:goods:2003310",
    "p10-event:pickup:2049430500:2049430501:1:er:goods:10106",
)
_REVIEWED_PICKUPS = (*_WITHDRAW_PICKUPS, "er-ap:7772748:1039530050:er:goods:4660",
                     "p10-event:pickup:1039530050:1039530051:1:er:goods:4670")
_PICKUP_ROWS = "571718afaba6a5448c149e04aa1ab7227e80535f9df71513dac2f5b6c469436e"
_PICKUP_FILTERS = "fe26aee0f4d73856e2174fed7f3fe320766c41d880a4779245d268be173f1d2e"


def _pickup_rows(reader: ReadOnlyRepository, filters_only: bool) -> list[dict]:
    columns = ("acquisition_id,entity_id,region,acquisition_type,local_param_row_id,source_flag_id,source_record_id"
               if filters_only else "*")
    placeholders = ",".join("?" for _ in _REVIEWED_PICKUPS)
    rows = reader._ro_conn().execute(
        f"""
            SELECT {columns} FROM main.acquisitions WHERE build_id=? AND acquisition_id IN ({placeholders})
            ORDER BY acquisition_id
        """, (reader.build_id, *_REVIEWED_PICKUPS),
    )
    return [{k: row[k] for k in row.keys() if k != "build_id"} for row in rows]


def _withdrawn_pickups(
    repo: ReadOnlyRepository, other: ReadOnlyRepository, *, filters_only: bool, inputs: _RepairInputs | None = None,
) -> dict[str, tuple[str, str]]:
    """Both callers have checked _pair. The public path compares only IDs and existing filter values."""
    try:
        inputs = inputs or _RepairInputs()
        rows = inputs.read(_pickup_rows, filters_only, reader=repo)
        if (_digest(rows) != (_PICKUP_FILTERS if filters_only else _PICKUP_ROWS)
                or rows != inputs.read(_pickup_rows, filters_only, reader=other)):
            return {}
        return {r["acquisition_id"]: (r["entity_id"], r["region"] or "") for r in rows
                if r["acquisition_id"] in _WITHDRAW_PICKUPS}
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, sqlite3.Error):
        return {}


def _exchange_rows(reader: ReadOnlyRepository) -> tuple[sqlite3.Row, ...]:
    return tuple(reader._ro_conn().execute(
        """
            SELECT * FROM main.acquisitions WHERE build_id=? AND acquisition_type='remembrance_exchange'
        """, (reader.build_id,),
    ))


def _unavailable_exchanges(
    repo: ReadOnlyRepository, other: ReadOnlyRepository, inputs: _RepairInputs | None = None,
) -> frozenset[str]:
    inputs = inputs or _RepairInputs()
    # Do not consult excluded_acquisition_ids here. That property would ask
    # the active request for the same plan while it is still being built.
    def reviewed(reader: ReadOnlyRepository) -> set[str]:
        offers = getattr(reader, "exchange_offers", None)
        if not offers or not offers.excluded:
            return set()
        result = set()
        for raw in inputs.read(_exchange_rows, reader=reader):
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
        FROM main.sources WHERE build_id=? AND kind='fact' AND dataset IS NULL AND source_key IN (?,?,?,?,?,?)
    """, (build, _REGULATION, _LOCATION, _REWARD, _SLOTS, _SHOPS, _MERCHANTS)):
        ref = dict(row)
        key = ref.pop("source_key")
        if key == _digest(ref) and _local_record(ref):
            registered.add(key)
    return registered


def _shop_group(repo: ReadOnlyRepository, member: str, record: str, control: str) -> list[_Row]:
    rows = []
    for raw in repo._ro_conn().execute("""
        SELECT * FROM main.acquisitions WHERE build_id=? AND (entity_id=? OR acquisition_id IN (?,?))
        ORDER BY acquisition_id
    """, (repo.build_id, member, f"er-ap:{record}:{control}", f"p10-shop:{control}")):
        row = repo._decode_row("acquisitions", raw)
        row.pop("build_id")
        rows.append(row)
    return rows


def _misplaced_shops(
    repo: ReadOnlyRepository, other: ReadOnlyRepository, names: dict[str, str],
    *, inputs: _RepairInputs | None = None,
) -> tuple[set[str], frozenset[tuple[str, str]]]:
    inputs = inputs or _RepairInputs()
    hidden: set[str] = set()
    missing: set[tuple[str, str]] = set()
    required = {_REGULATION, _LOCATION, _SHOPS}
    if not all(required <= inputs.read(_registered, r._ro_conn(), r.build_id) for r in (repo, other)):
        return hidden, frozenset()
    for member, record, slots, control, expected in _SHOP_REVIEWS:
        if member not in names or control.partition(":")[2] not in names:
            continue
        rows = inputs.read(_shop_group, member, record, control, reader=repo)
        if (_digest(rows) != expected
                or _digest(inputs.read(_shop_group, member, record, control, reader=other)) != expected
                or not all(acquisition_evidence(row) for row in rows)):
            continue
        rejected = {f"er-ap:{record}:{slot}:{member}" for slot in slots}
        # All three retain a separate merchant offer. Only remove a region
        # when the last merchant row supporting that item there disappeared.
        offers = {r["acquisition_id"]: r["region"] for r in rows
                  if r["entity_id"] == member and r["acquisition_type"] == "merchant" and r["region"]}
        retained = {region for key, region in offers.items() if key not in rejected}
        if not retained or not rejected <= offers.keys():
            continue
        hidden.update(rejected)
        missing.update((member, region) for region in set(offers.values()) - retained)
    return hidden, frozenset(missing)


def _awards(repo: ReadOnlyRepository, registered: frozenset[str] | None = None) -> dict[str, _Row]:
    """Only decode the two registered forms of empty P10 award and er-ap clues."""
    db = repo._ro_conn()
    if registered is None:
        registered = frozenset(_registered(db, repo.build_id))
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


def _geography_sections(detail: ReadOnlyRepository, name: str) -> tuple[str, ...]:
    # Restrict the indexed name first. Reversing this join parses the full
    # geography projection for every candidate merely to test json_valid.
    return tuple(raw for raw, in detail._ro_conn().execute("""
        SELECT json_remove(g.section_json,'$.data.positions','$.data.map_image','$.data.map_images')
        FROM main.entities e CROSS JOIN main.entry_enrichments g
          ON e.build_id=g.build_id AND e.entity_id=g.entity_id
        WHERE e.build_id=? AND e.entity_type='location' AND e.name_en_normalized=? AND e.name_en=?
          AND g.kind='geography' AND g.visibility='local_only' AND json_valid(g.section_json)
    """, (detail.build_id, name.casefold(), name)))


def _parent_name(detail: ReadOnlyRepository, entity_id: str, name: str) -> str | None:
    parent = detail._ro_conn().execute(
        """
                SELECT name_en FROM main.entities
                WHERE build_id=? AND entity_id=? AND entity_type='location' AND name_zh=?
            """, (detail.build_id, entity_id, name),
    ).fetchone()
    return parent[0] if parent else None


def _reference(
    detail: ReadOnlyRepository, region: str, reference: str, *, inputs: _RepairInputs | None = None,
) -> str | None:
    """Keep only literal location names with a geography edge to the stated region."""
    prefix, _, name = reference.partition(" ")
    if prefix not in {"around", "near", "in", "at"} or not name:
        return None
    inputs = inputs or _RepairInputs()
    for raw in inputs.read(_geography_sections, name, reader=detail):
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
            label = inputs.read(_parent_name, link.get("entity_id"), link.get("name"), reader=detail)
            if label and region in (label, label.removesuffix(" Plateau"), label.removesuffix(" Plain"),
                                    label.rpartition(", ")[2]):
                return reference
    return None


def merchant_inputs() -> tuple[Path, ...]:
    from elden_rag.storage.map_grace_snapshot import _DIR, _ROOT

    return tuple(_ROOT / _DIR / name for name in _MENU_TABLES)


def _menu_table(path: Path) -> list[dict[str, str]]:
    from elden_rag.storage.map_points import _file

    raw = _file(path, _MENU_TABLES[path.name]).decode("utf-8")
    lines = (line for line in raw.splitlines() if line and not line.startswith("#"))
    return list(csv.DictReader(lines, delimiter="\t", strict=True))


def _communion_history(repo: ReadOnlyRepository, members: tuple[str, ...]) -> list[_Row]:
    rows = []
    params = ",".join("?" for _ in members)
    for raw in repo._ro_conn().execute(f"""
        SELECT * FROM main.acquisitions WHERE build_id=? AND entity_id IN ({params})
    """, (repo.build_id, *members)):
        row = repo._decode_row("acquisitions", raw)
        row.pop("build_id")
        rows.append(row)
    return sorted(rows, key=lambda row: row["acquisition_id"])


@dataclass(slots=True)
class _MenuReview:
    updates: dict[str, tuple[_Row, _Row]] = field(default_factory=dict)
    removed: set[tuple[str, str]] = field(default_factory=set)
    sellers: dict[str, tuple[str, str, str]] = field(default_factory=dict)


def _communion_updates(
    repo: ReadOnlyRepository, other: ReadOnlyRepository, detail: ReadOnlyRepository, names: dict[str, str],
    *, inputs: _RepairInputs | None = None,
) -> _MenuReview:
    inputs = inputs or _RepairInputs()
    required = {_REGULATION, _LOCATION, _SHOPS, _MERCHANTS}
    if not all(required <= inputs.read(_registered, r._ro_conn(), r.build_id) for r in (repo, other)):
        return _MenuReview()
    try:
        stock, ranges, sellers = (inputs.read(_menu_table, path) for path in merchant_inputs())
    except (OSError, ValueError, RuntimeError, csv.Error):
        return _MenuReview()
    slots = {s["row_id"]: s for s in stock if s["stock_flag"] in _COMMUNION_FLAGS}
    members = tuple({"er:goods:" + s["equip_id"] for s in slots.values() if s["equip_type"] == "3"})
    rows = inputs.read(_communion_history, members, reader=repo)
    if (_digest(rows) != _COMMUNION_HISTORY
            or _digest(inputs.read(_communion_history, members, reader=other)) != _COMMUNION_HISTORY
            or not all(acquisition_evidence(row) for row in rows)):
        return _MenuReview()
    vendors = defaultdict(list)
    for seller in sellers:
        vendors[seller["row_id"]].append(seller)
    # Existing direct offers can share an English name with a differently translated landmark.
    review = _MenuReview()
    dragon_talks = {m["talk_ids"] for m in ranges if m["opener"] == "OpenDragonCommunionShop"}
    for offer in stock:
        slot = offer["row_id"]
        if offer["equip_type"] != "3" or len(vendors.get(slot, ())) != 1:
            continue
        vendor = vendors[slot][0]
        if "t" + vendor["talk_id"] not in dragon_talks:
            continue
        member = "er:goods:" + offer["equip_id"]
        menus = [m for m in ranges if int(m["begin"]) <= int(slot) <= int(m["end"])]
        if (len(menus) == 1 and menus[0]["opener"] == "OpenDragonCommunionShop"
                and menus[0]["talk_ids"] == "t" + vendor["talk_id"]
                and names.get(member) == offer["item_name"]
                and names.get("er:npc:" + vendor["npc_name_id"]) == vendor["merchant_name"]):
            review.sellers[slot] = (member, offer["stock_flag"], vendor["merchant_name"])
    both_sites = all(inputs.read(_reference, region, "at " + name, reader=detail)
                     for _, name, region in _COMMUNION_SITES.values())
    for row in rows:
        if row["source_flag_id"] not in _COMMUNION_FLAGS:
            continue
        slot, member = row["local_param_row_id"], row["entity_id"]
        offer = slots.get(slot)
        if (not offer or offer["stock_flag"] != row["source_flag_id"] or offer["equip_type"] != "3"
                or member != "er:goods:" + offer["equip_id"] or names.get(member) != offer["item_name"]):
            return _MenuReview()
        menus = [m for m in ranges if int(m["begin"]) <= int(slot) <= int(m["end"])]
        original = {**row, "build_id": repo.build_id}
        if not menus and not vendors[slot] and not offer["region"] and offer["region_source"] == "block_unknown":
            # The AP hub is a fallback. Keep each menu and its cost identity, without a geographic claim.
            updated = {**original, "region": None, "location": None}
        elif len(menus) == len(vendors[slot]) == 1:
            vendor = vendors[slot][0]
            site = _COMMUNION_SITES.get(vendor["talk_id"])
            if not site or slot not in review.sellers or (vendor["map_id"], vendor["merchant_name"]) != site[:2]:
                return _MenuReview()
            if not both_sites:
                continue
            updated = {
                **original, "region": site[2], "location": "from " + vendor["merchant_name"],
                "verification_status": "verified_item_id_with_derived_region",
            }
        else:
            return _MenuReview()
        review.updates[row["acquisition_id"]] = original, updated
    review.removed = {(old["entity_id"], old["region"]) for old, _ in review.updates.values()}
    review.removed.difference_update((r["entity_id"], r["region"]) for r in rows if r["acquisition_id"] not in review.updates)
    return review


def _verified_names(reader: ReadOnlyRepository) -> dict[str, str]:
    return dict(reader._ro_conn().execute(
        """
            SELECT entity_id,name_en FROM main.entities WHERE build_id=? AND name_en IS NOT NULL
            AND identity_id IS NULL AND form_id IS NULL AND verification_status='verified_by_game_id'
        """, (reader.build_id,),
    ))


def _other_acquisitions(reader: ReadOnlyRepository, member: str, award: str) -> tuple[str, ...]:
    return tuple(key for key, in reader._ro_conn().execute(
        """
            SELECT acquisition_id FROM main.acquisitions WHERE build_id=? AND entity_id=? AND acquisition_id<>?
        """, (reader.build_id, member, award),
    ))


def _matches(
    repo: ReadOnlyRepository, other: ReadOnlyRepository, detail: ReadOnlyRepository, inputs: _RepairInputs,
) -> AcquisitionRepairs | None:
    from elden_rag.storage.acquisition_methods import verified_methods

    def read_awards(reader: ReadOnlyRepository) -> dict[str, _Row]:
        sources = frozenset(inputs.read(_registered, reader._ro_conn(), reader.build_id))
        return inputs.read(_awards, sources, reader=reader)

    unavailable = _unavailable_exchanges(repo, other, inputs)
    peer = read_awards(other)
    awards = {}
    for key, row in read_awards(repo).items():
        if key in peer and row == {**peer[key], "build_id": repo.build_id}:
            awards[key] = row
    own_names = inputs.read(_verified_names, reader=repo)
    peer_names = inputs.read(_verified_names, reader=other)
    names = {k: v for k, v in own_names.items() if peer_names.get(k) == v}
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
        if any(extra not in unavailable for reader in (repo, other)
               for extra in inputs.read(_other_acquisitions, member, target["acquisition_id"], reader=reader)):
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
            "location": _reference(detail, old["region"], reference, inputs=inputs),
            "source_tags": [*old["source_tags"], f"ItemLotParam_map:{lot}:{slot}"],
        }
        replacements[key] = by_id[new_id] = new
        by_entity[member] = (new,)
    shops, removed_regions = _misplaced_shops(repo, other, names, inputs=inputs)
    menu = _communion_updates(repo, other, detail, names, inputs=inputs)
    merchants = menu.updates
    methods, npc_events = verified_methods(repo, other, inputs=inputs)
    withdrawn = _withdrawn_pickups(repo, other, filters_only=False, inputs=inputs)
    if not replacements and not shops and not methods and not merchants and not withdrawn:
        return None
    originals = {key: awards[key] for key in replacements}
    originals.update({key: raw for key, (raw, _) in methods.items()})
    originals.update({key: raw for key, (raw, _) in merchants.items()})
    return AcquisitionRepairs(replacements, frozenset(replacements).union(shops, withdrawn), by_id, by_entity,
                              originals, removed_regions | menu.removed, {key: new for key, (_, new) in methods.items()},
                              {key: new for key, (_, new) in merchants.items()}, menu.sellers,
                              withheld_pickups=withdrawn, location_labels=labels_for_methods(methods),
                              npc_events=npc_events)


def acquisition_repairs(
    repo: ReadOnlyRepository, counterpart: ReadOnlyRepository, *, inputs: _RepairInputs | None = None,
) -> AcquisitionRepairs | None:
    """Return corrections for this side only, after checking both live local mounts."""
    try:
        rag, detail = (repo, counterpart) if repo.build_id == _RAG[0] else (counterpart, repo)
        if _pair(rag, detail):
            return _matches(repo, counterpart, detail, inputs or _RepairInputs())
    except (AttributeError, IndexError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return None
    return None
