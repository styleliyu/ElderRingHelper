"""Recompute local pickup coverage and existing navigation in memory, without issuing pins.

    uv run --offline --no-sync python -m scripts.audit_wiki_pickup_projection --registry REGISTRY

By default only aggregate counts go to stdout. --review adds local object keys and
diagnostics for each occurrence, never coordinates, titles, raw sources or crops.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
import json
from pathlib import Path
import re
import sqlite3
import sys
from unicodedata import normalize
from xml.etree.ElementTree import ParseError

from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_routes import MapQuery, MapReader, MapRoute
from elden_rag.application.named_references import _PREPOSITION, _attested, _item_edge, _unique_target, _visible_item
from elden_rag.application.world_landmarks import WorldGracePinReader, WorldLandmark, WorldLandmarkReader
from elden_rag.domain.entry_detail import MapPosition
from elden_rag.evaluation.map_calibration import Point
from elden_rag.evaluation.wiki_evidence import token
from elden_rag.ingest.player_acquisition import ITEM_LOT_TYPES
from scripts._wiki_pickup_sources import Control, Evidence, inputs


LAYERS = {"lands_between": "M00", "underground": "M01", "realm_of_shadow": "M10"}


def _normal(s: str | None) -> str:
    return " ".join(normalize("NFKC", s or "").casefold().split())


def _members(lot: dict) -> Iterator[tuple[str, str]]:
    for i in range(1, 9):
        kind = ITEM_LOT_TYPES.get(int(lot[f"lotItemCategory{i:02}"]))
        if kind and all(int(lot[f"lotItem{key}{i:02}"]) > 0 for key in ("Id", "BasePoint", "Num")):
            yield str(i), f"er:{kind}:" + lot[f"lotItemId{i:02}"]


def _page(control: Control, area: int) -> str | None:
    # Display masks describe their own records. Even a unanimous map has no implied pickup floor.
    source, grid = map(int, control.point.map_id[1:].split("_")[:2])
    if area == 61 and control.mask == "001":
        return "M10"
    if area == 60 and source != 12 and control.mask == "100":
        return "M00"
    if area == 60 and source == 12 and grid in (1, 2, 3, 4, 5, 7) and control.mask == "010":
        return "M01"
    return None


def _signal(controls: Iterable[Control], area: int | None) -> str:
    if area is None:
        return "no_projection"
    values = {_page(c, area) for c in controls}
    if not values:
        return "none"
    return next(iter(values)) if len(values) == 1 and None not in values else "inconsistent"


def _one(values: list) -> str:
    return "unique" if len(values) == 1 else "multiple" if values else "none"


def _landing(pixel: dict) -> str:
    return token(pixel["area"], pixel["pixel_x"], pixel["pixel_y"], pixel["y"])


def _ordinal(row: dict) -> int | None:
    if not row["acquisition_id"].startswith("p10-local:"):
        return None
    family, sep, line = row["source_record_id"].partition(":")
    if family != "treasures.jsonl" or not sep or not line.isdecimal() or int(line) <= 0:
        raise ValueError("invalid treasure ordinal")
    return int(line)


def _source_lines(rows: Iterable[dict], treasures: list[dict]) -> dict:
    # The root lot in the source key may precede the actual child lot. Neither is a line number.
    offsets, children = Counter(), Counter()
    total = 0
    for row in rows:
        if row["acquisition_type"] not in ("pickup", "chest") or (n := _ordinal(row)) is None:
            continue
        root = row["acquisition_id"].split(":")[2]
        total += 1
        children[int(row["local_param_row_id"]) - int(root)] += 1
        for delta in (-1, 0, 1):
            if 1 <= n + delta <= len(treasures) and str(treasures[n + delta - 1]["lot"]) == root:
                offsets[delta] += 1
    return dict(local_rows=total, root_matches={str(k): offsets[k] for k in (-1, 0, 1)},
                param_minus_root={str(k): v for k, v in children.items()})


def _label_check(location: str | None, name: str | None) -> tuple[str, int | None]:
    """Diagnostic only. A suffix is not a lookup key, and no suffix is ever shifted."""
    if not location or not name:
        return "missing", None
    prefix = _PREPOSITION.fullmatch(location)
    text = prefix[1] if prefix else location.removeprefix("treasure · ")
    if text == name:
        return "literal", None
    ordinal = re.fullmatch(re.escape(name) + r" \(([1-9][0-9]{0,5})\)", text)
    if ordinal:
        return "numbered", int(ordinal[1])
    return "different", None


class Audit:
    def __init__(self, catalog: CatalogService, evidence: Evidence):
        self.catalog = catalog
        self.data = evidence
        self.reader = MapReader()
        self.landmarks = WorldLandmarkReader()
        self.graces = WorldGracePinReader()
        self.pins = self._read(self.landmarks, MapQuery())
        self.covered = {p.entity_id for p in self.pins if p.kind == "item_reference"}
        self.places = defaultdict(list)
        for pin in self.pins:
            if pin.kind == "place":
                self.places[pin.entity_id].append(pin)

        self.names, self.labels = {}, defaultdict(set)
        for entity in catalog.repository.iter_catalog_entities():
            key = entity["entity_id"]
            self.names[key] = {_normal(entity[k]) for k in ("name_en", "name_zh") if entity[k]}
            if entity["entity_type"] == "location":
                for label in self.names[key]:
                    self.labels[label].add(key)
        self.controls, self.warps = defaultdict(list), defaultdict(list)
        self.control_landings = set()
        for c in evidence.controls:
            self.controls[c.point.map_id].append(c)
            _, pixel = evidence.projection.project(c.point)
            if pixel:
                self.control_landings.add(_landing(pixel))
            for map_id in evidence.instances.get(c.bonfire, ()):
                self.warps[map_id].append(c)

        self.sites, self.lot_use = defaultdict(list), Counter()
        for i, row in enumerate(evidence.treasures, 1):
            lot = str(row["lot"])
            self.lot_use[lot] += 1
            if lot in evidence.lots and row["position"]:
                key = Point(row["map_id"], tuple(row["position"][k] for k in "xyz"))
                for slot, eid in _members(evidence.lots[lot]):
                    self.sites[key].append((i, lot, slot, eid))
        self.pickup_keys = {(m, Point(p.map_id, (p.x, p.y, p.z))) for m, p in evidence.pickups}
        self.links, self.route_index = defaultdict(list), defaultdict(list)
        self.routes = {}
        for r in self.reader._candidates(catalog, catalog.repository, {}):
            if r.source_kind == "place_link" and r.evidence_scope == "article" and r.place_id:
                self.links[r.entity_id, r.place_id].append(r)
            if (r.source_kind == "acquisition" and r.evidence_scope == "member" and r.member_id
                    and r.acquisition_id and r.method in ("pickup", "chest")):
                raw = evidence.acquisitions[r.acquisition_id]
                if (raw["entity_id"] != r.member_id or raw["acquisition_type"] != r.method
                        or catalog.article_for_member(r.member_id) != r.entity_id):
                    raise ValueError("route identity drift")
                self.route_index[r.member_id, raw["local_param_row_id"], raw["source_flag_id"]].append(r)
                self.routes[r.route_id] = r

    def _read(self, reader, query: MapQuery) -> tuple:
        return reader.read(self.catalog, self.catalog.repository, self.reader, query=query).items

    def _route(self, row: dict, key: Point) -> MapRoute | None:
        member = row["member"]
        slots = [s for s in self.sites[key] if s[3] == member]
        row["native"] = _one(slots)
        row["native_keys"] = slots
        if not slots:
            siblings = [s for s in self.sites[key] if (s[3], key) in self.pickup_keys
                        and self.catalog.article_for_member(s[3]) == row["article"]]
            row.update(sibling_copy=bool(siblings), sibling_keys=siblings)
        if len(slots) != 1:
            return None
        line, lot, slot, _ = slots[0]
        obj = self.data.treasures[line - 1]
        flag = self.data.lots[lot]["getItemFlagId"]
        matches = self.route_index[member, lot, flag] if int(flag) > 0 else []
        coords = self.data.flag_positions.get(flag, [])
        row["flag_site"] = "same" if coords == [key] else "different" if len(coords) == 1 else _one(coords)
        row["routes"] = _one(matches)
        row["route_keys"] = [(r.route_id, r.acquisition_id, r.method) for r in matches]
        row["ordinal_deltas"] = [
            n - line for r in matches if (n := _ordinal(self.data.acquisitions[r.acquisition_id]))
        ]
        if any(row["ordinal_deltas"]):
            row["line_differences"] = [
                [k for k in ("map_id", "lot", "asset_sha256", "position", "part", "in_chest")
                 if obj[k] != self.data.treasures[line + delta - 1][k]]
                if 0 < line + delta <= len(self.data.treasures) else ["missing"]
                for delta in row["ordinal_deltas"] if delta
            ]
        method = {0: "pickup", 1: "chest"}.get(obj["in_chest"])
        failed = [name for name, ok in (
            ("non_unique_route", len(matches) == 1),
            ("flag_site", coords == [key]),
            ("flag_slot", self.data.flag_slots.get((flag, lot, member)) == slot),
            ("event_or_reuse", self.lot_use[lot] == 1 and lot not in self.data.event_lots),
            ("disabled_or_unknown", obj["start_disabled"] == 0 and method is not None),
            ("line_disagreement", not any(row["ordinal_deltas"])),
        ) if not ok]
        if len(matches) == 1:
            route = matches[0]
            if self.data.bindings.get(slots[0]) != route.acquisition_id:
                failed.append("source_binding")
            if method != route.method:
                failed.append("method_disagreement")
        row["route_blockers"] = failed
        if failed:
            return None
        row.update(acquisition_id=matches[0].acquisition_id, method=matches[0].method)
        return matches[0]

    def _place(self, row: dict, point: MapPosition, route: MapRoute | None) -> WorldLandmark | None:
        label = _normal(point.label)
        raw = self.labels.get(label, set())
        owners = {self.catalog.article_for_member(k) for k in raw}
        warps = self.warps[point.map_id]
        named = [c for c in warps if c.place in raw]
        row.update(label_kind="item" if label in self.names[row["member"]] else "place" if raw else "unresolved",
                   raw_names=len(raw), raw_place_ids=sorted(raw), label_owners=len(owners),
                   scene_owners=len({self.catalog.article_for_member(c.place) for c in warps}),
                   warp_map_disagreement=bool(named) and all(c.point.map_id != point.map_id for c in named))
        if (row["label_kind"] != "place" or None in owners or len(owners) != 1
                or point.map_id.startswith(("m60_", "m61_")) or len(warps) != 1 or len(named) != 1
                or row["warp_map_disagreement"] or not row["page_signal"]):
            return None
        place, = owners
        if not raw.issubset(self.catalog.member_ids.get(place, ())):
            return None
        controls = [c for c in self.controls[point.map_id] if c.kind == "map_point"
                    and not c.xml_disabled and not c.flat_disabled]
        pins = self.places[place]
        links = self.links[row["article"], place]
        row.update(scene_place=place, place_links=_one(links), link_methods=sorted(r.method for r in links),
                   map_points=_one(controls), place_pins=_one(pins),
                   named_map_point=any(c.place in raw for c in controls))
        if len(controls) != 1 or len(pins) != 1:
            return None
        control, pin = controls[0], pins[0]
        _, projected = self.data.projection.project(control.point)
        if (control.place not in raw or not projected or pin.layer != row["page"]
                or _page(control, projected["area"]) != pin.layer
                or abs(pin.x - projected["pixel_x"]) > 1e-6 or abs(pin.y - projected["pixel_y"]) > 1e-6):
            return None
        row.update(control_place=place, map_point_row=control.row_id, warp_row=named[0].row_id)
        if len(row.get("route_keys", [])) == 1:
            candidate = self.routes[row["route_keys"][0][0]]
            row["label_match"], row["number"] = _label_check(candidate.location, pin.name_en)
        if (not route or len(links) != 1 or links[0].method != route.method or not route.region
                or links[0].region != route.region or pin.region != route.region
                or route.place_id not in (None, place)):
            return None
        raw_route = self.data.acquisitions[route.acquisition_id]
        if (not _attested(self.catalog.repository, route, raw_route, self.data.registered)
                or not _visible_item(self.catalog, route) or not _item_edge(self.catalog, links[0], pin)
                or not _unique_target(self.catalog, pin, "id", place, links[0].region_id)):
            row["unverified_ownership"] = True
            return None
        row.update(place_id=place, place_link=links[0].route_id, route_id=route.route_id)
        return pin

    def _overlap(self, row: dict, pin: WorldLandmark | None) -> None:
        # Measure the visible results, including the actual page and pin, not just matching strings.
        graces = self._read(self.graces, MapQuery(acquisition_id=row["acquisition_id"]))
        related = [g for g in graces if g.layer == row["page"] and g.entity_id in row["raw_place_ids"]
                   and self.catalog.article_for_member(g.entity_id) == row.get("scene_place")]
        row["scene_grace"] = bool(related)
        if not pin:
            return

        def same(p) -> bool:
            return (p.layer, p.x, p.y) == (pin.layer, pin.x, pin.y)

        for field in ("entity_id", "acquisition_id", "route_id"):
            query = MapQuery(**{field: row["article"] if field == "entity_id" else row[field]})
            row["via_" + field] = any(p.kind == "place" and p.entity_id == pin.entity_id and same(p)
                                      for p in self._read(self.landmarks, query))
        row["via_grace"] = any(same(p) for p in related)

    def inspect(self, member: str, point: MapPosition) -> dict:
        key = Point(point.map_id, (point.x, point.y, point.z))
        status, pixel = self.data.projection.project(key)
        area = pixel["area"] if pixel else None
        controls = self.controls[point.map_id]
        article = self.catalog.article_for_member(member)
        family = point.map_id[:3] if point.map_id[:3] in ("m60", "m61") else "other"
        row = dict(member=member, article=article, covered=article in self.covered, site=key.identity,
                   map_id=point.map_id, family=family, layer_supplied=point.map_layer is not None,
                   geometry=status, destination=area, landing=_landing(pixel) if pixel else None,
                   canvas=token(area, pixel["pixel_x"], pixel["pixel_y"]) if pixel else None,
                   outside_cell=family != "other" and max(abs(point.x), abs(point.z)) > 128,
                   raw_control_match=any(c.point == key for c in controls),
                   declared_page=_signal(controls, area),
                   page=_signal((c for c in controls if not c.xml_disabled and not c.flat_disabled), area))
        row["projected_control_match"] = row["landing"] in self.control_landings
        masked = row["page"] in LAYERS.values()
        row["layer_disagreement"] = bool(point.map_layer and masked and LAYERS[point.map_layer] != row["page"])
        row["page_signal"] = masked and row["page"] == row["declared_page"] and not row["layer_disagreement"]
        route = self._route(row, key)
        pin = self._place(row, point, route)
        if route and row["page_signal"] and not row["covered"]:
            self._overlap(row, pin)
        return row

    def run(self, review: bool = False) -> dict:
        rows = [self.inspect(m, p) for m, p in self.data.pickups]
        if not rows or not self.places or not self.covered:
            raise ValueError("incomplete map projection")
        uncovered = [r for r in rows if not r["covered"]]
        candidates = [r for r in uncovered if r.get("place_id")]
        controls = self.data.controls
        result = dict(
            dataset_id="eldenring", version=self.catalog.repository.manifest["options"]["detail_game_version"],
            status="review_only", runtime_eligible=False,
            landmarks=dict(places=sum(map(len, self.places.values())), item_articles=len(self.covered),
                           item_references=sum(p.kind == "item_reference" for p in self.pins),
                           graces=len(self._read(self.graces, MapQuery()))),
            controls=dict(kinds=Counter(c.kind for c in controls), disabled_disagreements=Counter(
                c.kind for c in controls if c.xml_disabled != c.flat_disabled
            )),
            source_lines=_source_lines(self.catalog.repository.iter_acquisitions(), self.data.treasures),
            all=_summary(rows), uncovered=_summary(uncovered),
            covered=_counts([r for r in rows if r["covered"]]),
            navigation=_navigation(candidates), name_checks=_name_checks(uncovered),
            uncovered_page_signals=_signals([r for r in uncovered if "scene_grace" in r]),
        )
        if review:
            result["review"] = rows
            pickup_maps = {r["map_id"] for r in rows}
            result["map_controls"] = {
                key: [dict(kind=c.kind, row=c.row_id, mask=c.mask, xml_disabled=c.xml_disabled,
                           flat_disabled=c.flat_disabled, place_member=c.place if c.place in self.names else None)
                      for c in records]
                for key, records in self.controls.items() if records and key in pickup_maps
            }
        return result


def _counts(rows: list[dict]) -> dict:
    return dict(rows=len(rows), maps=len({r["map_id"] for r in rows}), sites=len({r["site"] for r in rows}),
                member_sites=len({(r["member"], r["site"]) for r in rows}),
                members=len({r["member"] for r in rows}), articles=len({r["article"] for r in rows}),
                acquisitions=len({r["acquisition_id"] for r in rows if r.get("acquisition_id")}),
                canvas_points=len({r["canvas"] for r in rows if r["canvas"]}),
                landings=len({r["landing"] for r in rows if r["landing"]}))


def _summary(rows: list[dict]) -> dict:
    def counts(field: str) -> Counter:
        return Counter(r[field] for r in rows if field in r)

    projected = [r for r in rows if r["landing"]]
    bound = [r for r in projected if r.get("acquisition_id")]
    contextual = [r for r in bound if r["page_signal"]]
    site_members = defaultdict(set)
    by_group = defaultdict(list)
    for row in rows:
        site_members[row["site"]].add(row["member"])
        group = row["geometry"]
        if row["destination"]:
            group += "_m" + str(row["destination"])
            if row["map_id"].startswith("m12_"):
                group += "_from_m12"
        by_group[group].append(row)
    return dict(
        **_counts(rows),
        source={f: _counts([r for r in rows if r["family"] == f]) for f in ("m60", "m61", "other")},
        geometry={k: _counts(v) for k, v in by_group.items()}, projected=_counts(projected),
        native=counts("native"), flag_site=counts("flag_site"), routes=counts("routes"),
        route_blockers=Counter(b for r in rows for b in r.get("route_blockers", ())),
        ordinal_deltas=Counter(str(d) for r in rows for d in r.get("ordinal_deltas", ())),
        labels=counts("label_kind"), source_map_mismatches=Counter(
            r["map_id"][:3] for r in rows if r["warp_map_disagreement"]),
        same_name_multiple_members=sum(r["raw_names"] > 1 for r in rows),
        same_name_multiple_articles=sum(r["label_owners"] > 1 for r in rows),
        multiple_scene_owners=sum(bool(r["raw_names"]) and r["scene_owners"] > 1 for r in rows),
        sibling_copies=sum(r.get("sibling_copy", False) for r in rows),
        shared_sites=sum(len(group) > 1 for group in site_members.values()),
        declared_pages=counts("declared_page"), consistent_pages=counts("page"),
        with_page_signal=_counts(contextual),
        for_review={page: _counts([r for r in contextual if r["page"] == page]) for page in LAYERS.values()},
        projected_and_bound=_counts(bound), with_place_control=_counts([r for r in rows if r.get("control_place")]),
        **{k: sum(r[k] for r in rows) for k in ("layer_supplied", "layer_disagreement", "outside_cell",
                                               "raw_control_match", "projected_control_match")},
    )


def _signals(rows: list[dict]) -> dict:
    reasons = Counter()
    for row in rows:
        if row.get("place_id"):
            reasons["unique_place"] += 1
        elif row.get("control_place") and row["place_links"] == "multiple":
            reasons["multiple_place_links"] += 1
        elif row.get("map_points") == "unique" and not row["named_map_point"]:
            reasons["missing_matching_map_label"] += 1
        else:
            reasons["other"] += 1
    return dict(**_counts(rows), outcomes=reasons, existing_scene_grace=sum(r["scene_grace"] for r in rows))


def _name_checks(rows: list[dict]) -> dict:
    groups = defaultdict(list)
    for r in rows:
        if r.get("number"):
            groups[r["article"], r["control_place"]].append(r)
    withheld = [r for group in groups.values() for r in group if not r.get("place_id")]
    return dict(candidate_labels=Counter(r["label_match"] for r in rows if r.get("place_id")),
                candidate_groups=sum(any(r.get("place_id") for r in g) for g in groups.values()),
                numbered_groups=len(groups), numbered_rows=sum(map(len, groups.values())),
                withheld=len(withheld),
                withheld_reasons=Counter(k for r in withheld for k in r.get("route_blockers", ())),
                ownership_rejected=sum(bool(r.get("unverified_ownership")) for r in rows))


def _navigation(rows: list[dict]) -> dict:
    def totals(group: list[dict]) -> dict:
        return dict(**_counts(group), places=len({r["place_id"] for r in group}),
                    article_places=len({(r["article"], r["place_id"]) for r in group}))

    return dict(candidates=totals(rows),
                existing={key: totals([r for r in rows if r["via_" + key]])
                          for key in ("entity_id", "acquisition_id", "route_id", "grace")},
                missing_article=totals([r for r in rows if not r["via_entity_id"]]),
                missing_acquisition=totals([r for r in rows if not r["via_acquisition_id"]]),
                missing_including_graces=totals([r for r in rows if not (r["via_acquisition_id"] or r["via_grace"])]))


def audit(registry: Path, *, review: bool = False) -> dict:
    with inputs(registry) as (catalog, data):
        return Audit(catalog, data).run(review)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--review", action="store_true", help="include private row IDs and diagnostics on stdout")
    args = parser.parse_args(argv)
    try:
        result = audit(args.registry, review=args.review)
    except (ValueError, OSError, LookupError, TypeError, AttributeError,
            RuntimeError, sqlite3.Error, ParseError) as exc:
        print(f"pickup audit unavailable ({type(exc).__name__})", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
