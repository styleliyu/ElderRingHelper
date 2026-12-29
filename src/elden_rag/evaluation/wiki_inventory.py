"""Read-only B01/M01 audit of the selected local-atlas registry, with no release decision."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from hashlib import file_digest
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, get_args

from elden_rag.application.catalog import CatalogService
from elden_rag.application.mod_item_regions import reviewed_region
from elden_rag.domain.dataset import Publication
from elden_rag.domain.mod_items import ModItem
from elden_rag.domain.p0 import EntityType
from elden_rag.evaluation import atlas_release as atlas
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.evaluation.wiki_evidence import SourceIndex, create_ledger, policies, token, trace_records
from elden_rag.evaluation.wiki_routes import ITEM_TYPES, Routes, create_routes
from elden_rag.ingest.mod_guide import load_guide
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.mod_items import check_mod_sources, read_mod_items


ROOT = Path(__file__).resolve().parents[3]
CATALOG_TYPES = {*get_args(EntityType), "ammo", "other_npc"}


def _sha(path: Path) -> str:
    with atlas.regular(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class Selection:
    name: str
    root: Path
    publication: Publication
    rag: str
    detail: str
    image_root: Path | None
    mapping: Path | None = None
    items_sha: str | None = None


def _path(row: dict, field: str, expected: Path) -> None:
    if Path(row[field]) != expected:
        raise ValueError("unexpected_registry_path")


def _validate_guide(name: str, row: dict, pub: Publication) -> Selection:
    folder = atlas.regular(Path(row["mod_items_manifest"])).parent
    root = folder / "package"
    if (folder.name != name or pub.identity.dataset != name or pub.identity.release != atlas.CURRENT_ATLAS[name][0]
            or pub.identity.release != row["version"] or pub.scope != "excerpt" or pub.baseline
            or pub.languages != ("zh-CN", "en") or row.get("image_mapping_manifest")):
        raise ValueError("wrong_guide")
    original = atlas.read_object(atlas.regular(folder / "registration.json"))
    if any(row[key] != original[key] for key in ("id", "version", "publication", "rag_build_id",
                                                  "detail_build_id", "mod_items_sha256")):
        raise ValueError("registration_mismatch")
    _path(row, "data_root", root)
    _path(row, "mod_items_manifest", folder / "mod-items.json")
    images = None
    if row.get("images_root"):
        images = folder / "images"
        _path(row, "images_root", images)
    if (folder / "images").exists() != bool(images):
        raise ValueError("unbound_guide_images")
    for layer, prefix in (("rag", "p1"), ("detail", "p5")):
        build = row[f"{layer}_build_id"]
        if not re.fullmatch(prefix + "-[0-9a-f]{16}", build):
            raise ValueError("invalid_build")
    return Selection(name, root, pub, row["rag_build_id"], row["detail_build_id"], images,
                     items_sha=row["mod_items_sha256"])


def selections(registry: Path) -> list[Selection]:
    registration = atlas.read_object(atlas.regular(registry.absolute()))
    entries = registration["datasets"]
    rows = {row["id"]: row for row in entries}
    if (registration["schema_version"] != 2 or len(entries) != len(rows)
            or rows.keys() != atlas.CURRENT_ATLAS.keys() - {"eldenring"}):
        raise ValueError("not_current_atlas")
    tree = atlas.regular(Path(rows["convergence"]["rag_root"]), directory=True).parents[1]
    images = atlas.regular(Path(rows["convergence"]["images_root"]), directory=True).parent
    spec = expectations("player-v5")
    result = []
    for layer in ("rag", "detail"):
        build, digest = spec["baseline"][layer]
        directory = tree / "baseline" / layer
        atlas.check_game_layer(directory, spec["baseline"][layer], None)
        if _sha(directory / build / "knowledge.sqlite3") != digest:
            raise ValueError("baseline_changed")
    for name in atlas.CURRENT_ATLAS:
        row = rows.get(name)
        raw = row["publication"] if row else registration["base"]
        pub = Publication.model_validate(raw)
        if name.endswith("-guide"):
            selected = _validate_guide(name, row, pub)
        else:
            atlas.check_game_identity(name, raw, row.get("version") if row else None)
            game = spec[name]
            if (pub.rag_sha256, pub.detail_sha256) != (game["rag"][1], game["detail"][1]):
                raise ValueError("wrong_game_digest")
            mapping = None
            if row:
                mapping = images / f"{name}.json"
                _path(row, "image_mapping_manifest", mapping)
                _path(row, "images_root", images / name)
                if (_sha(mapping) != game["aliases_sha256"] or row.get("mod_items_manifest")
                        or row.get("mod_items_sha256")):
                    raise ValueError("wrong_game_media")
            selected = Selection(name, tree / name, pub, game["rag"][0], game["detail"][0], images / name, mapping)
        for layer in ("rag", "detail"):
            directory = selected.root / layer
            build = getattr(selected, layer)
            expected = getattr(pub, layer + "_sha256")
            if row:
                _path(row, layer + "_root", directory)
                if row[layer + "_build_id"] != build:
                    raise ValueError("build_mismatch")
            baseline = None
            if name == "the-hollow-throne":
                baseline = tree / "baseline" / layer / spec["baseline"][layer][0] / "knowledge.sqlite3"
            atlas.check_game_layer(directory, [build, expected], baseline)
            if _sha(directory / build / "knowledge.sqlite3") != expected:
                raise ValueError("snapshot_changed")
        result.append(selected)
    return result


def _image_store(selection: Selection, base: EntryImageStore | None) -> EntryImageStore | None:
    if not selection.image_root:
        return None
    root = atlas.regular(selection.image_root, directory=True)
    atlas.regular(root / "manifest.json")
    store = EntryImageStore(
        root, dataset_id=selection.name, rag_build_id=selection.rag,
        api_prefix="" if selection.name == "eldenring" else f"/datasets/{selection.name}",
        mapping_manifest_path=selection.mapping,
        source_stores={"eldenring": base} if selection.mapping and base else None,
    )
    if selection.detail not in store.native_build_ids or (selection.mapping and (
            selection.detail not in store.mapping_build_ids
            or store.mapping_meta["target_release"] != selection.publication.identity.release)):
        raise ValueError("image_binding")
    return store


def _images(index: SourceIndex, store: EntryImageStore | None, base: EntryImageStore | None,
            catalog: CatalogService, mapping: Path | None) -> dict:
    if not store:
        return {"illustrated": 0, "mapped": 0, "rights": "not_applicable"}
    illustrated = mapped = 0
    aliases = atlas.read_object(mapping)["entries"] if mapping else {}
    for eid in catalog.article_names:
        if store.get(eid, build_id=catalog.build_id) is None:
            continue
        illustrated += 1
        key = token("image", eid)
        origin = store
        if eid not in store.images:
            mapped += 1
            index.trace("image_mapping", key, [eid],
                        [dict(source_id=index.dataset, revision=store.mapping_sha256)], kind="image_mapping")
            # A mapping can also select a variant from the target game's own image store.
            if aliases[eid]["source_dataset"] == "eldenring":
                if not base:
                    raise ValueError("missing_image_source")
                origin = base
        index.trace("rendered_image", key, [eid],
                    [dict(source_id=origin.dataset_id, revision=origin.manifest_sha256)],
                    kind="guide_image" if index.dataset.endswith("-guide") else "game_image")
    return dict(illustrated=illustrated, mapped=mapped, rights="independent_review_not_evaluated",
                manifest_sha256=store.manifest_sha256, mapping_sha256=store.mapping_sha256)


def _guide_source(directory: Path, name: str, version: str, cards: dict[str, ModItem]) -> dict:
    source = directory / "source"
    if not source.exists():
        return {"purpose": None, "declared_uses": None, "reviewed": None, "reason": "source_not_staged"}
    guide = load_guide(atlas.regular(source, directory=True))
    manifest = guide.manifest
    rows = {f"er:{entry.kind}:{name}-{entry.slug}": entry for entry in guide.rows}
    if (manifest.dataset != name or manifest.edition != version or rows.keys() != cards.keys()):
        raise ValueError("wrong_source_manifest")
    for eid, item in cards.items():
        allowed = {(s.url, s.revision, s.locator) for s in rows[eid].sources}
        if not all((s.url, s.revision, s.locator) in allowed for s in item.sources):
            raise ValueError("unbound_card_reference")
    return dict(purpose=manifest.purpose, declared_uses=list(manifest.uses), reviewed=manifest.reviewed,
                captured_at=manifest.captured_at.isoformat(), manifest_sha256=guide.digest)


def verified_guide_cards(
    selection: Selection, detail: DetailReadOnlyRepository, images: EntryImageStore | None, articles: dict,
) -> tuple[dict[str, ModItem], dict]:
    """Verify the same card, image and source bindings for inventory and reading audits."""
    owner = selection.publication.identity
    if not selection.items_sha:
        raise ValueError("missing_guide_digest")
    cards = read_mod_items(
        atlas.regular(selection.root.parent / "mod-items.json"), digest=selection.items_sha, dataset=selection.name,
        edition=owner.release, rag_build=selection.rag, detail_build=selection.detail,
        article_ids=articles, images=images,
    )
    if cards.keys() != articles.keys():
        raise ValueError("incomplete_cards")
    check_mod_sources(cards, owner, detail)
    return cards, _guide_source(selection.root.parent, owner.dataset, owner.release, cards)


def _cards(selection: Selection, detail: DetailReadOnlyRepository, images: EntryImageStore | None,
           routes: Routes) -> dict:
    owner = selection.publication.identity
    cards, declaration = verified_guide_cards(selection, detail, images, routes.articles)
    sources = {}
    for eid, card in cards.items():
        refs = [dict(url=s.url, revision=s.revision) for s in card.sources]
        sources[eid] = refs
        routes.index.trace("guide_card", token("guide_card", eid), [eid], refs)
        if card.image_url:
            routes.index.trace("image_attribution", token("image", eid), [eid], [dict(url=card.image_url)],
                               kind="guide_image")
        evidence = {row.method: row for row in card.acquisition_evidence}
        for method in card.acquisition_types:
            proof = evidence.get(method)
            region = reviewed_region(owner.dataset, method, proof.evidence_zh, proof.evidence_en) if proof else None
            routes.guide_method(eid, method, region, proof is not None, refs)
    for link in detail.guide_links():
        routes.index.trace("guide_link", token("link", link.kind, link.source_id, link.target_id, link.evidence_id),
                           [link.source_id, link.target_id], sources.get(link.evidence_id, []))
    return dict(cards=len(cards), with_method=sum(bool(c.acquisition_types) for c in cards.values()),
                paired_methods=sum(len(c.acquisition_evidence) for c in cards.values()),
                facts=sum(len(c.facts) for c in cards.values()), source_manifest=declaration,
                mod_items_sha256=selection.items_sha)


def _routes(detail: DetailReadOnlyRepository, routes: Routes) -> dict:
    db = detail._connection
    overlay = {}
    decisions = {}
    if detail._overlay_mode:
        decisions = {(row[0], row[1]): (row[2], row[3]) for row in db.execute(
            "SELECT entity_id,mod_acquisition_id,decision,base_acquisition_id FROM ov_acquisition_decisions"
        )}
        base = detail._overlay_base_info
        overlay = dict(baseline_build=base["build_id"], baseline_sha256=base["database_sha256"],
                       removed_rows=db.execute("SELECT count(*) FROM ov_acquisitions_removed").fetchone()[0],
                       decisions=dict(Counter(decision if decision in {"local_only", "partial_override", "unresolved"}
                                              else "unknown" for decision, _ in decisions.values())))
    for member, kind, raw, visibility in db.execute(
        "SELECT entity_id,kind,section_json,visibility FROM entry_enrichments WHERE build_id=?", (detail.build_id,)
    ):
        section = json.loads(raw)
        if kind == "geography":
            routes.geography(member, section, visibility)
        else:
            routes.index.trace("enrichment", token("section", member, kind), [member],
                               section.get("source_refs") or [], visibility)
    for row in detail.iter_acquisitions():
        decision, base_id = decisions.get((row["entity_id"], row["acquisition_id"]), (None, None))
        routes.acquisition(row, decision, base_id)
    return overlay


def _dataset(selection: Selection, db: sqlite3.Connection, rules: dict, images: EntryImageStore | None,
             base: EntryImageStore | None) -> tuple[dict, dict | None]:
    name = selection.name
    projection = selection.root / "detail" / selection.detail / "catalog.sqlite3"
    catalog_digest = _sha(projection)
    with ReadOnlyRepository.open_current(selection.root / "rag") as rag, (
        DetailReadOnlyRepository.open_current(selection.root / "detail")
    ) as detail, closing(CatalogService(detail, use_prepared=True)) as catalog:
        bound = detail.manifest["rag_baseline"]
        if (not catalog.prepared or detail.public_only or rag.public_only
                or (rag.build_id, detail.build_id) != (selection.rag, selection.detail)
                or bound.get("build_id") != selection.rag
                or bound.get("database_sha256") != selection.publication.rag_sha256):
            raise ValueError("unverified_catalog")
        members = dict(catalog.db.execute("SELECT id,canonical_id FROM member"))
        if set(members.values()) != catalog.article_names.keys() or any(
            not re.fullmatch(r"er:[a-z_]+:[A-Za-z0-9._:-]{1,160}", key) for key in (*members, *members.values())
        ):
            raise ValueError("invalid_catalog_membership")
        index = SourceIndex(db, name, members, rules)
        routes = Routes(index, catalog.db)
        if (routes.articles.keys() != catalog.article_names.keys()
                or any(a.kind not in CATALOG_TYPES for a in routes.articles.values())):
            raise ValueError("invalid_article_inventory")
        trace_records(index, detail, rag)
        overlay = _routes(detail, routes)
        guide = _cards(selection, detail, images, routes) if selection.items_sha else None
        media = _images(index, images, base, catalog, selection.mapping)
        expected_version, expected_total, expected_images = atlas.CURRENT_ATLAS[name]
        declaration = guide["source_manifest"] if guide else {}
        db.execute("INSERT INTO library VALUES (?,?,?,?,?,?)", (
            name, expected_version, selection.rag, selection.detail, declaration.get("purpose"),
            ",".join(sorted(declaration.get("declared_uses") or [])) or None,
        ))
        numeric = dict(catalog.db.execute("""
            SELECT e.type, count(DISTINCT e.id) FROM entity e JOIN numeric_row n ON n.entity_id=e.id GROUP BY e.type
        """))
        capabilities = dict(
            scope="observed_local_rows", numeric_articles=numeric, retrieval_chunks=index.totals["rag_chunk"],
            detail_records=index.totals["detail_records"], weapon_skill_links=index.totals["weapon_skill_relations"],
            quest_stages=index.totals["quest_stages"], geography_sections=index.totals["geography"],
            collection_cards=index.totals["guide_card"], guide_links=index.totals["guide_link"],
            public_fields="not_authorized_by_inventory",
        )
        result = dict(
            kind="guide" if guide else "game", version=expected_version, scope=selection.publication.scope,
            rag_build=selection.rag, detail_build=selection.detail,
            rag_sha256=selection.publication.rag_sha256, detail_sha256=selection.publication.detail_sha256,
            catalog_sha256=catalog_digest, overlay=overlay or None, articles=len(routes.articles),
            members=len(members), media=media, guide=guide,
            inventory_matches_counts=(len(routes.articles), media["illustrated"]) == (expected_total, expected_images),
            capabilities=capabilities, sources=index.summary(), acquisition=routes.summary(),
        )
        return result, routes.first_batch() if name == "eldenring" else None


def inventory(registry: Path, db: sqlite3.Connection) -> tuple[dict[str, Any], dict]:
    """Write a new private ledger and return bounded metadata, never a publication pass."""
    selected = selections(registry)
    rules = policies(ROOT / "config")
    create_ledger(db)
    create_routes(db)
    libraries = {}
    first = {}
    base = None
    for selection in selected:
        store = _image_store(selection, base)
        if selection.name == "eldenring":
            base = store
        data, batch = _dataset(selection, db, rules, store, base)
        libraries[selection.name] = data
        if batch:
            first = {**batch, "version": data["version"], "detail_build": selection.detail}
    db.execute("CREATE INDEX lookup_source ON dependency(source_key,dataset,product)")
    db.execute("CREATE INDEX lookup_article ON dependency(dataset,article_id)")
    db.execute("CREATE INDEX lookup_route ON route(dataset,article_id)")
    summary = dict(
        format="wiki-inventory-v1", scope="local_read_only", authorization="not_assessed",
        catalog_version="player-v5", datasets=libraries, source_policy_snapshot=rules,
        totals={kind: dict(libraries=len(group), articles=sum(d["articles"] for d in group),
                           illustrated=sum(d["media"]["illustrated"] for d in group))
                for kind in ("game", "guide") if (group := [d for d in libraries.values() if d["kind"] == kind])},
        definitions=dict(
            item_types=sorted(ITEM_TYPES), article_identity="dataset + version + canonical member",
            route_identity="dataset + version + token(acquisition, acquisition_id) or token(guide_method, id, method)",
            local_token="first 32 hex of SHA-256 of compact sorted UTF-8 JSON argument array",
            source_identity="origin_key + source revision, with an exact reference_key on each dependency",
            withdrawal="SELECT * FROM withdrawal_impact WHERE source_key = ?",
            position_identity="map_id + exact xyz, ignoring role only for within-article coincidence",
            precision_scope="pickup and chest methods on in-scope articles, excluding catalog-only clues",
            limitations=[
                "Local reference presence and review declarations do not approve public use or redistribution.",
                "Card and section references are contextual. A reference cannot prove a field, point or route.",
                "Withdrawal lists direct records and linked articles. Cache, export and indirect impact are unknown.",
                "Markers lack a verified route, layer and calibrated coordinate frame. No point is released.",
                "Catalog clues are not additional routes. A missing row does not imply unobtainability.",
            ],
        ),
    )
    return summary, first
