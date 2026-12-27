"""M02 private geometry audit. A projection is never a verified pickup or route."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
import math
from pathlib import Path
import re
import sqlite3
from typing import Literal
import xml.etree.ElementTree as ET

from pydantic import Field

from elden_rag.domain.entry_detail import MapPosition
from elden_rag.domain.p0 import StrictModel
from elden_rag.evaluation.atlas_release import read_object, regular
from elden_rag.evaluation.wiki_evidence import token
from elden_rag.evaluation.wiki_inventory import ROOT, Selection, selections
from elden_rag.ingest.map_projection import project_landmark
from elden_rag.storage import DetailReadOnlyRepository


_MAP = r"^m[0-9]{2}_[0-9]{2}_[0-9]{2}_[0-9]{2}$"
_PARAM = "WorldMapLegacyConvParam.param"
_GRID = ("AreaNo", "GridXNo", "GridZNo")
_OK = {"direct", "one_hop"}


class Checkpoint(StrictModel):
    """A held-out observation, supplied separately from the input or fitted anchors."""

    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    review: Literal["independent_held_out"]
    map_id: str = Field(pattern=_MAP)
    layer: Literal["lands_between", "underground", "realm_of_shadow"]
    floor: int
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    z: float = Field(allow_inf_nan=False)
    pixel_x: float = Field(ge=0, lt=10496)
    pixel_y: float = Field(ge=0, lt=10496)


class Checkpoints(StrictModel):
    use: Literal["private_calibration"]
    frame: Literal["original_l0_10496_v1"]
    dataset: Literal["eldenring"]
    release: str
    detail_build: str
    conversion_sha256: str | None
    observations: list[Checkpoint] = Field(min_length=1)


def _digest(path: Path) -> str:
    with regular(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _conversion_rows(raw: bytes) -> list[dict]:
    if b"<!" in raw:
        raise ValueError("unexpected_xml_declaration")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("invalid_conversion_xml") from exc
    if (root.tag != "param" or root.findtext("filename") != _PARAM or root.findtext("game") != "ER"
            or root.findtext("type") != "WORLD_MAP_LEGACY_CONV_PARAM_ST"):
        raise ValueError("unexpected_conversion_table")
    fields = root.findall("./fields/field")
    defaults = {f.attrib["name"]: f.attrib.get("defaultValue") for f in fields}
    rows = root.findall("./rows/row")
    if not rows or len({r.attrib["id"] for r in rows}) != len(rows) or len(defaults) != len(fields):
        raise ValueError("empty_or_duplicate_conversion")
    result = []
    for row in rows:
        # Witchy XML omits default-valued fields, including the base-point flag.
        data = defaults | row.attrib
        values = {"isBasePoint": int(data["isBasePoint"])}
        for side in ("src", "dst"):
            for field in _GRID:
                value = int(data[side + field])
                if not 0 <= value <= 99:
                    raise ValueError("invalid_grid_index")
                values[side + field] = value
            for axis in "XYZ":
                key = side + "Pos" + axis
                value = float(data[key])
                if not math.isfinite(value):
                    raise ValueError("invalid_anchor")
                values[key] = value
        if values["isBasePoint"] not in (0, 1):
            raise ValueError("invalid_base_flag")
        result.append(values)
    return result


def load_conversions(audit: Path, xml_digest: str, version: str) -> list[dict]:
    """Use only an existing vanilla export paired with the registered original rules."""
    audit = regular(audit.absolute(), directory=True)
    manifest = read_object(regular(audit / "audit-manifest.json"))
    source = read_object(regular(ROOT / "config/p0_sources.json"))["sources"]["local_regulation"]
    base = manifest["baseline"]
    identity = {"game": "eldenring", "dataset": "eldenring", "release": version}
    if (manifest["status"] != "passed" or base["exact_match"] is not True
            or base["target_vanilla_release"] != identity):
        raise ValueError("wrong_vanilla_release")
    registered = regular(ROOT / source["path"], directory=True)
    export = regular(audit / "decoded/vanilla-baseline", directory=True)
    digest = _digest(registered / "regulation.bin")
    checks = [r for r in base["checks"] if r["check_id"] == "regulation_vanilla_backup"]
    if (source["revision"] != "sha256:" + digest or _digest(export / "regulation.bin") != digest
            or len(checks) != 1 or checks[0]["exact_match"] is not True
            or checks[0]["repo_sha256"] != digest or checks[0]["mod_sha256"] != digest):
        raise ValueError("unbound_vanilla_rules")
    table = Path("regulation-bin") / _PARAM
    if _digest(registered / table) != _digest(export / table):
        raise ValueError("wrong_conversion_table")
    raw = regular(export / "regulation-bin" / (_PARAM + ".xml")).read_bytes()
    if sha256(raw).hexdigest() != xml_digest:
        raise ValueError("conversion_xml_mismatch")
    return _conversion_rows(raw)


@dataclass(frozen=True)
class Point:
    map_id: str
    xyz: tuple[float, float, float]
    layer: str | None = None

    @property
    def identity(self) -> str:
        return token(self.map_id, [float(n) if n else 0.0 for n in self.xyz])


class Projection:
    def __init__(self, conversions: list[dict] | None):
        self.supplied = conversions is not None
        self.by_source = defaultdict(list)
        self.fitting_points = set()
        for row in conversions or []:
            source = tuple(row["src" + key] for key in _GRID)
            self.by_source[source].append(row)
            if row["isBasePoint"] and row["dstAreaNo"] in (60, 61):
                map_id = "m%02d_%02d_%02d_00" % source
                self.fitting_points.add(Point(map_id, tuple(row["srcPos" + axis] for axis in "XYZ")).identity)

    def project(self, point: Point) -> tuple[str, dict | None]:
        if not re.fullmatch(_MAP, point.map_id):
            raise ValueError("invalid_map_id")
        area, gx, gz, variant = map(int, point.map_id[1:].split("_"))
        if variant:
            return "unverified_variant", None
        xyz = dict(zip("xyz", point.xyz, strict=True))
        if area in (60, 61):
            result = project_landmark(area, gx, gz, xyz, ())
            return ("direct" if result else "outside_atlas"), result
        if not self.supplied:
            return "conversion_not_supplied", None
        rows = self.by_source.get((area, gx, gz), ())
        anchors = [row for row in rows if row["isBasePoint"] and row["dstAreaNo"] in (60, 61)]
        if not anchors:
            return ("indirect_only" if any(row["isBasePoint"] for row in rows) else "no_anchor"), None
        result = project_landmark(area, gx, gz, xyz, anchors)
        if result:
            return "one_hop", result
        if any(project_landmark(area, gx, gz, xyz, [row]) for row in anchors):
            return "conflicting_anchors", None
        return "outside_atlas", None


def _geography(detail: DetailReadOnlyRepository, version: str) -> Iterator[tuple[str, MapPosition]]:
    rows = detail._connection.execute("""
        SELECT entity_id, visibility, json_extract(section_json, '$.source_refs'),
               json_extract(section_json, '$.data.positions')
        FROM entry_enrichments WHERE build_id=? AND kind='geography' ORDER BY entity_id
    """, (detail.build_id,))
    for member, visibility, sources, positions in rows:
        refs = json.loads(sources or "[]")
        if visibility != "local_only" or not refs or any(
            ref["kind"] != "fact" or (ref["source_id"], ref.get("game_version")) not in {
                ("local_original_game_geography", version), ("vanilla_verified_marker", None),
            } for ref in refs
        ):
            raise ValueError("unverified_geography_source")
        for row in json.loads(positions or "[]"):
            yield member, MapPosition.model_validate(row, strict=True)


def _check_inventory(inventory: Path, selection: Selection, pickups: list[tuple[str, Point]]) -> None:
    inventory = regular(inventory.absolute(), directory=True)
    summary = read_object(regular(inventory / "summary.json"))
    library = summary["datasets"]["eldenring"]
    totals = library["acquisition"]["geography"]["pickup"]
    expected = {
        "positions": len(pickups),
        "maps": len({p.map_id for _, p in pickups}),
        "distinct_map_xyz": len({p.identity for _, p in pickups}),
        "with_layer": sum(p.layer is not None for _, p in pickups),
    }
    if (summary["format"] != "wiki-inventory-v1" or library["detail_build"] != selection.detail
            or library["version"] != selection.publication.identity.release
            or library["detail_sha256"] != selection.publication.detail_sha256
            or any(totals[key] != count for key, count in expected.items())):
        raise ValueError("inventory_mismatch")
    evidence = regular(inventory / "evidence.sqlite3")
    with closing(sqlite3.connect(evidence.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=1")
        ledger = Counter(db.execute("""
            SELECT geography_key, map_id, position_key, layer_recorded
            FROM marker WHERE dataset='eldenring' AND role='pickup'
        """))
    observed = Counter((token("geography", member), p.map_id, p.identity, int(p.layer is not None))
                       for member, p in pickups)
    if ledger != observed:
        raise ValueError("evidence_mismatch")


def geometry(points: Iterable[Point], projection: Projection, context: Iterable[MapPosition] = ()) -> dict:
    """Count every item occurrence separately from unique map-space positions."""
    by_map = defaultdict(list)
    for point in points:
        by_map[point.map_id].append(point)
    # The same grid can contain both underground and surface references.
    # Such references are warnings for review, never layer or accuracy evidence.
    reference_layers = defaultdict(Counter)
    reference_xyz = set()
    for ref in context:
        if ref.role == "reference":
            reference_layers[ref.map_id][ref.map_layer or "unknown"] += 1
            reference_xyz.add(Point(ref.map_id, (ref.x, ref.y, ref.z)).identity)
    maps = {}
    positions = Counter()
    distinct = Counter()
    for map_id, group in sorted(by_map.items()):
        counts = Counter()
        unique = {}
        destination_areas = set()
        overlaps = 0
        for point in group:
            key = point.identity
            overlaps += key in reference_xyz
            if key not in unique:
                status, projected = projection.project(point)
                unique[key] = status
                if projected:
                    destination_areas.add(projected["area"])
            counts[unique[key]] += 1
        positions.update(counts)
        distinct.update(unique.values())
        layers = Counter(p.layer or "unknown" for p in group)
        maps[map_id] = {
            "geometry": next(iter(counts)) if len(counts) == 1 else "mixed",
            "positions": len(group), "distinct_map_xyz": len(unique),
            "positions_by_result": dict(counts), "source_layers": dict(layers),
            "destination_areas": sorted(destination_areas), "floor": "unknown",
            "reference_layers_same_map_id": dict(reference_layers[map_id]),
            "positions_at_reference_xyz": overlaps,
        }
    with_layer = sum(item["positions"] - item["source_layers"].get("unknown", 0) for item in maps.values())
    return {
        "maps": maps,
        "totals": {
            "positions": positions.total(), "maps": len(maps), "distinct_map_xyz": distinct.total(),
            "with_layer": with_layer, "missing_layer": positions.total() - with_layer,
            "missing_floor": positions.total(),
            "positions_at_reference_xyz": sum(item["positions_at_reference_xyz"] for item in maps.values()),
            "maps_with_multi_layer_references": sum(
                len(set(reference_layers[map_id]) - {"unknown"}) > 1 for map_id in maps
            ),
            "maps_by_result": dict(Counter(item["geometry"] for item in maps.values())),
            "positions_by_result": dict(positions), "distinct_by_result": dict(distinct),
            "geometry_candidates": sum(positions[k] for k in _OK),
        },
    }


def held_out_errors(checkpoints: Checkpoints | None, projection: Projection, maps: Iterable[str]) -> dict:
    """Only separately reviewed controls are comparable. Never fit or pool floors."""
    selected = set(maps)
    seen = set()
    evidence = set()
    skipped = Counter()
    errors = defaultdict(list)
    for ref in checkpoints.observations if checkpoints else ():
        point = Point(ref.map_id, (ref.x, ref.y, ref.z), ref.layer)
        key = (point.identity, ref.layer, ref.floor)
        if key in seen or ref.evidence_sha256 in evidence:
            raise ValueError("duplicate_checkpoint")
        seen.add(key)
        evidence.add(ref.evidence_sha256)
        if ref.map_id not in selected:
            raise ValueError("checkpoint_outside_inventory")
        if point.identity in projection.fitting_points:
            skipped["fitting_anchor"] += 1
            continue
        result, projected = projection.project(point)
        if not projected:
            skipped[result] += 1
            continue
        if (ref.layer == "realm_of_shadow") != (projected["area"] == 61):
            skipped["incompatible_layer"] += 1
            continue
        distance = math.hypot(projected["pixel_x"] - ref.pixel_x, projected["pixel_y"] - ref.pixel_y)
        errors[ref.map_id, ref.layer, ref.floor].append(distance)
    return {
        "review": "caller_attested" if checkpoints else "no_independent_controls",
        "submitted": len(seen), "measured": len(seen) - skipped.total(), "skipped": dict(skipped),
        "groups": [
            dict(map_id=map_id, layer=layer, floor=floor, count=len(values), max_px=max(values),
                 rmse_px=math.sqrt(math.fsum(v * v for v in values) / len(values)))
            for (map_id, layer, floor), values in sorted(errors.items())
        ],
    }


def audit(registry: Path, inventory: Path, conversion_audit: Path | None = None,
          conversion_sha256: str | None = None, checkpoints: Path | None = None) -> dict:
    if (conversion_audit is None) != (conversion_sha256 is None):
        raise ValueError("conversion_audit_and_digest_required_together")
    selection = next(item for item in selections(registry) if item.name == "eldenring")
    version = selection.publication.identity.release
    rows = load_conversions(conversion_audit, conversion_sha256, version) if conversion_audit else None
    projection = Projection(rows)
    with DetailReadOnlyRepository.open_current(selection.root / "detail") as detail:
        bound = detail.manifest["rag_baseline"]
        if (detail.public_only or detail.build_id != selection.detail
                or detail.manifest["options"]["detail_game_version"] != version
                or detail.manifest["database_sha256"] != selection.publication.detail_sha256
                or bound["build_id"] != selection.rag or bound["database_sha256"] != selection.publication.rag_sha256):
            raise ValueError("unbound_geography")
        records = list(_geography(detail, version))
    pickups = [(member, Point(p.map_id, (p.x, p.y, p.z), p.map_layer))
               for member, p in records if p.role == "pickup"]
    _check_inventory(inventory, selection, pickups)
    report = geometry((point for _, point in pickups), projection, (p for _, p in records))
    controls = None
    if checkpoints:
        controls = Checkpoints.model_validate(read_object(regular(checkpoints.absolute())), strict=True)
        if (controls.release != version or controls.detail_build != selection.detail
                or controls.conversion_sha256 != conversion_sha256):
            raise ValueError("unbound_checkpoints")
    return {
        "format": "wiki-map-calibration-v1", "use": "private_audit_only",
        "dataset": selection.name, "release": version, "detail_build": selection.detail,
        "detail_sha256": selection.publication.detail_sha256,
        "conversion_input_sha256": conversion_sha256, "conversion_rows": len(rows or []),
        "frame": "original_l0_10496_v1", "route_binding": "not_assessed", "publication": "not_authorized",
        "excluded_roles": dict(Counter(p.role for _, p in records if p.role != "pickup")),
        "held_out": held_out_errors(controls, projection, report["maps"]),
        **report,
    }
