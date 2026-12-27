"""Pinned local inputs for the offline pickup audit. No asset export or registry writes."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
from pathlib import Path

from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_routes import _item
from elden_rag.domain.entry_detail import MapPosition
from elden_rag.evaluation.atlas_release import regular
from elden_rag.evaluation.map_calibration import Point, Projection, load_conversions
from elden_rag.evaluation.wiki_inventory import ROOT, selections
from elden_rag.ingest.player_acquisition import file_hash
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.landmark_acquisitions import _LOCAL, _LOTS, _MANIFEST, _acquisitions
from elden_rag.storage.local_repairs import LocalRepairPair, use_repairs
from elden_rag.storage.map_grace_snapshot import _registered, _slots, _table, snapshot_identity
from elden_rag.storage.map_routes import _BUILD, _VERSION, route_acquisitions
from elden_rag.storage.provider_audit import pinned_manifest
from elden_rag.storage.world_graces import _CONVERSION_XML, _CONVERSION_XML_SHA, _PARAMS, _rows
from elden_rag.storage.world_landmarks import _local, _sources
from scripts.audit_wiki_providers import snapshot


@dataclass(frozen=True)
class Control:
    kind: str
    row_id: str
    point: Point
    place: str
    mask: str
    xml_disabled: bool
    flat_disabled: bool
    bonfire: str | None


@dataclass(frozen=True)
class Evidence:
    projection: Projection
    pickups: list[tuple[str, MapPosition]]
    treasures: list[dict]
    lots: dict[str, dict]
    event_lots: set[str]
    instances: dict[str, list[str]]
    controls: list[Control]
    flag_positions: dict[str, list[Point]]
    flag_slots: dict[tuple[str, str, str], str]
    acquisitions: dict[str, dict]
    bindings: dict[tuple[int, str, str, str], str]
    registered: set[str]


def _checked_files(manifest: dict) -> tuple[dict, dict]:
    options = manifest["options"]
    regulation = _PARAMS.parent / "regulation.bin"
    source, = [r for r in manifest["enemy_input_manifest"]["files"] if r["role"] == "regulation"]
    if ROOT / source["path"] != regulation or file_hash(regular(regulation)) != source["sha256"]:
        raise ValueError("wrong local regulation")
    inputs = {Path(k): v for k, v in options["ui_completion"]["inputs"].items()}
    if file_hash(regular(_MANIFEST)) != inputs[_MANIFEST.relative_to(ROOT)]:
        raise ValueError("wrong local projection")
    names = ("treasures", "grace-instances", "event-awards")
    game, hashes = snapshot(_LOCAL, (*names, "asset-manifest", "parse-errors"), source["sha256"])
    expected = {Path(k): v for k, v in options["location_enemy_completion"]["sources"].items()}
    if game != _BUILD or any(
        hashes[name] != expected[(_LOCAL / (name + ".jsonl")).relative_to(ROOT)] for name in names
    ):
        raise ValueError("different game edition")
    rows = {}
    for name in hashes:
        with (_LOCAL / (name + ".jsonl")).open(encoding="utf-8") as stream:
            rows[name] = [json.loads(line) for line in stream]
    assets = {r["path"]: r["sha256"] for r in rows["asset-manifest"]}
    if (len(assets) != len(rows["asset-manifest"]) or rows["parse-errors"] or any(not rows[k] for k in names)
            or any(assets[r["asset_path"]] != r["asset_sha256"] for k in names for r in rows[k])):
        raise ValueError("incomplete native data")
    tables = manifest["structured_input_manifest"]["table_hashes"]
    params = {k: _rows(_PARAMS / f"{k}.param.xml", tables[k], k)
              for k in ("BonfireWarpParam", "WorldMapPointParam")}
    params["ItemLotParam_map"] = _rows(_LOTS, expected[_LOTS.relative_to(ROOT)], "ItemLotParam_map")
    return rows, params


def _controls(repo: DetailReadOnlyRepository, tables: dict, hashes: dict) -> Iterator[Control]:
    seen = set()
    for kind, rid, key, payload, refs, visibility in repo._ro_conn().execute("""
        SELECT entity_kind,authoritative_id,entity_key,payload_json,source_refs_json,visibility
        FROM structured_entities WHERE build_id=? AND entity_kind IN ('grace','map_point')
        ORDER BY entity_kind,authoritative_id
    """, (repo.build_id,)):
        grace = kind == "grace"
        table = "BonfireWarpParam" if grace else "WorldMapPointParam"
        raw, data = tables[table][rid], json.loads(payload)
        ref, = json.loads(refs)
        expected = dict(source_id="local_regulation", game_version=_VERSION, record_id=rid,
                        table=table, revision="sha256:" + hashes[table], visibility="local_only")
        grid = tuple(int(raw[k]) for k in ("areaNo", "gridXNo", "gridZNo"))
        xyz = tuple(float(raw["pos" + k]) for k in "XYZ")
        valid_ids = (data["text_id"] == int(raw["textId1"]) and
                     data["bonfire_entity_id"] == int(raw["bonfireEntityId"])) if grace else (
            data["text_ids"] == [int(raw[k]) for k in ("textId1", "textId3") if int(raw[k]) >= 0]
        )
        if (visibility != "local_only" or key in seen or key != f"er:{kind}:{rid}" or not valid_ids
                or not _local(ref, repo.build_id) or any(ref[k] != v for k, v in expected.items())
                or grid != (data["area_no"], data["grid_x"], data["grid_z"])
                or xyz != tuple(data["position"][k] for k in "xyz")
                or data["event_flag_id"] != int(raw["eventflagId" if grace else "eventFlagId"])
                or type(data["disabled"]) is not bool or raw["disableParam_NT"] not in ("0", "1")):
            raise ValueError("unbound location control")
        seen.add(key)
        yield Control(kind, rid, Point("m%02d_%02d_%02d_00" % grid, xyz), "er:place:" + raw["textId1"],
                      "".join(raw[f"dispMask0{i}"] for i in range(3)), raw["disableParam_NT"] == "1",
                      data["disabled"], raw.get("bonfireEntityId") if grace else None)


def _pickups(catalog: CatalogService) -> Iterator[tuple[str, MapPosition]]:
    repo = catalog.repository
    # Keep crops in SQLite. The geography section can contain both references and pickups.
    for member, vis, compact in repo._ro_conn().execute("""
        SELECT entity_id, visibility, json_remove(section_json,'$.data.map_images','$.data.map_image','$.data.links')
        FROM entry_enrichments WHERE build_id=? AND kind='geography' AND EXISTS (
            SELECT 1 FROM json_each(section_json,'$.data.positions') WHERE json_extract(value,'$.role')='pickup'
        ) ORDER BY entity_id
    """, (repo.build_id,)):
        item, section = _item(catalog, member), json.loads(compact)
        if (vis != "local_only" or not item or member not in catalog.member_ids[item["entity_id"]]
                or section["kind"] != "geography" or section["availability"] not in ("partial", "available")
                or not all(_local(v, repo.build_id) for v in (section, section.get("context", {}), section["data"]))
                or not _sources(section["source_refs"], repo.build_id, member)):
            raise ValueError("unbound pickup owner")
        for raw in section["data"]["positions"]:
            if raw["role"] == "pickup":
                if not _local(raw, repo.build_id):
                    raise ValueError("invalid pickup source")
                yield member, MapPosition.model_validate(raw, strict=True)


def _evidence(catalog: CatalogService, manifest: dict) -> Evidence:
    repo = catalog.repository
    registered = _registered(repo._ro_conn(), repo.build_id)
    if not registered:
        raise ValueError("missing local registrations")
    rows, params = _checked_files(manifest)
    projection = Projection(load_conversions(_CONVERSION_XML.parents[3], _CONVERSION_XML_SHA, _VERSION))
    controls = list(_controls(repo, params, manifest["structured_input_manifest"]["table_hashes"]))
    instances = defaultdict(list)
    for row in rows["grace-instances"]:
        instances[str(row["entity_id"])].append(row["map_id"])
    positions = defaultdict(list)
    for row in _table("item_grace_coords.tsv"):
        if row["kind"] == "item":
            positions[row["key"]].append(Point(row["map_id"], tuple(float(row[k]) for k in "xyz")))
    # Reuse the existing single positive slot and source identity verifier without consuming any item pin.
    bindings = {(i, slot.lot, slot.slot, slot.member): aid
                for slot, aid in _acquisitions(repo, registered).items() for i in slot.lines}
    acquisitions = {}
    for row in route_acquisitions(repo):
        if row["acquisition_id"] in acquisitions:
            raise ValueError("duplicate acquisition")
        acquisitions[row["acquisition_id"]] = row
    return Evidence(projection, list(_pickups(catalog)), rows["treasures"], params["ItemLotParam_map"],
                    {str(r["lot"]) for r in rows["event-awards"]}, instances, controls,
                    positions, _slots(), acquisitions, bindings, registered)


@contextmanager
def inputs(registry: Path) -> Iterator[tuple[CatalogService, Evidence]]:
    selection, = [s for s in selections(registry) if s.name == "eldenring"]
    pins = {k: [getattr(selection, k), getattr(selection.publication, k + "_sha256")] for k in ("detail", "rag")}
    with (closing(DetailReadOnlyRepository.open_current(selection.root / "detail")) as detail,
          closing(ReadOnlyRepository.open_current(selection.root / "rag")) as rag):
        manifest = pinned_manifest(detail, rag, pins)
        pair = LocalRepairPair(rag, detail)
        identity = snapshot_identity(detail)
        if not identity or not pair.still_mounted() or pair.for_repository(detail) is None:
            raise ValueError("unverified local pair")
        with use_repairs((rag, pair), (detail, pair)), closing(CatalogService(detail)) as catalog:
            yield catalog, _evidence(catalog, manifest)
            if not pair.still_mounted() or snapshot_identity(detail) != identity:
                raise ValueError("local inputs changed")
