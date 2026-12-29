"""Synthetic map fixtures only. No private registry, images or real player positions."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import os
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app
from elden_rag.retrieval.pagination import filter_hash
from elden_rag.storage.map_points import PointFiles, verified_points


pytestmark = pytest.mark.synthetic_contract
MARKERS = "/v1/map/markers"
ROUTES = "/v1/map/routes"
PICKER = "/v1/datasets?include_unavailable=true"
ITEM, MEMBER, SECOND, PLACE = "er:weapon:1", "er:weapon:2", "er:goods:3", "er:place:1"
DETAIL = "a" * 64
ENV = ("ELDEN_RAG_MAP_POINTS", "ELDEN_RAG_MAP_POINTS_SHA256", "ELDEN_RAG_MAP_REVIEW", "ELDEN_RAG_MAP_REVIEW_SHA256")


def _route(key: str) -> str:
    return filter_hash(("map-routes-v1", "eldenring", "detail", DETAIL, "acquisition", key))


def _bundle():
    context = dict(dataset_id="eldenring", build_id="detail")
    header = dict(**context, game_version="1.17.1", detail_sha256=DETAIL,
                  revision="synthetic-r1", display_allowed=True)
    source = dict(**header, schema_version="map-points-v1", prepared_by="private-editor",
                  authorized_by="private-source-owner", sheets=[])
    review = dict(**header, schema_version="map-point-review-v1", reviewed_by="private-reviewer",
                  authorized_by="private-review-owner", sheets=[])
    for floor, targets in [
        (0, [(ITEM, MEMBER, "a", "pickup"), (SECOND, SECOND, "b", "chest")]),
        (-1, [(ITEM, ITEM, "c", "chest")]),
    ]:
        scope = dict(**context, frame_id="synthetic-frame", map_id="synthetic-sheet",
                     map_layer="underground", floor=floor)
        sheet = dict(space=dict(**scope, width=80, height=50), projection_sha256="d" * 64)
        markers, approvals = [], []
        for eid, member, key, method in targets:
            target = dict(**scope, entity_id=eid, member_id=member, route_id=_route(key),
                          acquisition_id=key, method=method, marker_id="marker-" + key, x=7.5, y=2)
            markers.append(dict(**target, role="target", precision="exact", verification="verified"))
            approvals.append(dict(**target, independent=True, display_allowed=True, decision="approved",
                                  review_id="review-" + key, authorization_id="display-" + key))
        source["sheets"].append(dict(**sheet, markers=markers))
        review["sheets"].append(dict(**deepcopy(sheet), approvals=approvals))
    return source, review


def _encoded(source, review):
    data = json.dumps(source).encode()
    return data, json.dumps(dict(points_sha256=sha256(data).hexdigest()) | review).encode()


def _load(source, review):
    return verified_points(*_encoded(source, review), build_id="detail", detail_sha256=DETAIL)


def _pin(tmp_path, monkeypatch, source, review):
    data, ledger = _encoded(source, review)
    left, right = tmp_path / "private-source.json", tmp_path / "private-check.json"
    left.write_bytes(data)
    right.write_bytes(ledger)
    for key, value in zip(ENV, (str(left), sha256(data).hexdigest(), str(right), sha256(ledger).hexdigest()),
                          strict=True):
        monkeypatch.setenv(key, value)
    return left, right


def test_review_order_is_independent_but_all_targets_are_bound():
    source, review = _bundle()
    review["sheets"][0]["approvals"].reverse()
    review["sheets"].reverse()
    assert [p.marker.marker_id for p in _load(source, review)] == ["marker-a", "marker-b", "marker-c"]


@pytest.mark.parametrize("field,value", [
    ("schema_version", "map-point-review-v2"), ("points_sha256", "b" * 64), ("revision", "other"),
    ("dataset_id", "other"), ("build_id", "old"), ("detail_sha256", "b" * 64), ("game_version", "old"),
    ("reviewed_by", "PRIVATE-EDITOR"), ("reviewed_by", "private-source-owner"),
    ("authorized_by", "PRIVATE-SOURCE-OWNER"), ("authorized_by", "private-editor"),
    ("authorized_by", "unknown"), ("reviewed_by", ""), ("display_allowed", False),
    ("display_allowed", 1), ("display_allowed", "true"), ("revoked", True),
])
def test_wrong_release_or_non_independent_review_rejects_package(field, value):
    source, review = _bundle()
    review[field] = value
    with pytest.raises(ValueError):
        _load(source, review)


@pytest.mark.parametrize("field,value", [
    ("width", 81), ("height", 52), ("floor", 1), ("floor", True), ("map_id", "other"),
    ("map_layer", "lands_between"), ("frame_id", "new"), ("build_id", "stale"),
])
def test_ledger_must_cover_exact_frame_floor_and_extent(field, value):
    source, review = _bundle()
    review["sheets"][0]["space"][field] = value
    with pytest.raises(ValueError):
        _load(source, review)


@pytest.mark.parametrize("field,value", [
    ("verification", "pending"), ("role", "reference"), ("precision", "range"), ("x", "7.5"),
    ("y", True), ("authorization_id", "self"), ("map_image", "private"), ("name", "invented"),
])
def test_source_cannot_supply_review_or_loose_geometry(field, value):
    source, review = _bundle()
    source["sheets"][0]["markers"][1][field] = value
    with pytest.raises(ValueError):
        _load(source, review)


@pytest.mark.parametrize("field,value", [
    ("decision", "revoked"), ("independent", False), ("independent", 1), ("display_allowed", False),
    ("review_id", "unknown"), ("authorization_id", ""), ("route_id", "e" * 64),
    ("member_id", SECOND), ("acquisition_id", "other"), ("method", "chest"), ("x", 9),
])
def test_approval_must_bind_every_acquisition_and_coordinate(field, value):
    source, review = _bundle()
    review["sheets"][0]["approvals"][0][field] = value
    with pytest.raises(ValueError):
        _load(source, review)


@pytest.mark.parametrize("field,value", [
    ("x", -1), ("y", 50), ("x", 80), ("x", float("inf")), ("x", float("nan")),
    ("entity_id", "er:creature:1"), ("member_id", "er:place:1"), ("route_id", "invalid"),
    ("marker_id", "marker-b"), ("method", "merchant"), ("floor", -1), ("frame_id", "other"),
])
def test_shared_bad_input_does_not_pass_by_agreement(field, value):
    source, review = _bundle()
    source["sheets"][0]["markers"][0][field] = value
    review["sheets"][0]["approvals"][0][field] = value
    with pytest.raises(ValueError):
        _load(source, review)


@pytest.mark.parametrize("case", ["extra_approval", "missing_approval", "duplicate_sheet", "duplicate_marker",
                                   "projection", "empty", "missing_sheet", "shared_marker_key"])
def test_incomplete_or_ambiguous_bindings_reject_other_valid_sheets(case):
    source, review = _bundle()
    first, check = source["sheets"][0], review["sheets"][0]
    if case == "extra_approval":
        check["approvals"].append(check["approvals"][0])
    elif case == "missing_approval":
        check["approvals"].pop()
    elif case == "duplicate_sheet":
        source["sheets"].append(first)
        review["sheets"].append(check)
    elif case == "duplicate_marker":
        first["markers"].append(first["markers"][0])
    elif case == "projection":
        check["projection_sha256"] = "c" * 64
    elif case == "empty":
        first["markers"].clear()
        check["approvals"].clear()
    elif case == "missing_sheet":
        review["sheets"].pop()
    else:
        source["sheets"][1]["markers"][0]["marker_id"] = "marker-a"
        review["sheets"][1]["approvals"][0]["marker_id"] = "marker-a"
    with pytest.raises(ValueError):
        _load(source, review)


def test_duplicate_json_key_and_shared_file_fail_closed(tmp_path):
    data, ledger = _encoded(*_bundle())
    duplicate = ledger.replace(b'"width": 80', b'"width": 12, "width": 80', 1)
    with pytest.raises(ValueError, match="duplicate"):
        verified_points(data, duplicate, build_id="detail", detail_sha256=DETAIL)
    file = tmp_path / "synthetic.json"
    file.write_bytes(data)
    with pytest.raises(ValueError):
        PointFiles(file, sha256(data).hexdigest(), file, sha256(ledger).hexdigest()).read()


def _acquisition(key, member, method, region):
    return dict(
        build_id="detail", acquisition_id=key, entity_id=member, acquisition_type=method,
        region=region, location="Near Tower" if region == "North" else "South entrance",
        source_record_id="private-record", source_refs=[dict(
            source_id="local_regulation", game_version="1.17.1", kind="fact",
            license="synthetic", usage_restrictions="local",
        )],
    )


@pytest.fixture
def atlas(tmp_path, monkeypatch):
    for key in (*ENV, "ELDEN_RAG_PUBLIC_BASE_URL", "ELDEN_RAG_DATASETS_CONFIG"):
        monkeypatch.delenv(key, raising=False)
    spec = {"rag": ["rag", "b" * 64], "detail": ["detail", DETAIL]}
    pins = tmp_path / "config/rag/catalog-release.json"
    pins.parent.mkdir(parents=True)
    pins.write_text(json.dumps({"player-v5": {"eldenring": spec}}), encoding="utf-8")
    app = create_app(project_root=tmp_path, detail_enabled=True, facade=KnowledgeFacade(), mcp_enabled=False)
    state = app.state

    def service(layer):
        build, digest = spec[layer]
        repo = SimpleNamespace(build_id=build, manifest={"database_sha256": digest}, public_only=False,
                               is_mod_guide=False, verified_database_identity=(1, 2, 3, 4))
        return SimpleNamespace(repository=repo, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")

    state.search_service = service("rag")
    state.detail_projection_service = service("detail")
    state.detail_diagnostics = {"status": "ready"}
    state.dataset_choices = lambda include: [{"id": "eldenring", "available": True, "capabilities": {}}]
    repo = state.detail_projection_service.repository
    repo.manifest.update(
        rag_baseline=dict(build_id="rag", database_sha256="b" * 64),
        options=dict(detail_game_version="1.17.1",
                     entry_content=dict(version="entry-content-build-v1", enrichments="c" * 64)),
    )
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.repository, catalog.build_id = repo, "detail"
    catalog.article_names = {ITEM: "测试杖", SECOND: "合成材料", PLACE: "高塔"}
    catalog.article_names_en = {ITEM: "Test staff", PLACE: "Tower"}
    catalog.article_types = {ITEM: ["weapon"], SECOND: ["material"], PLACE: ["location"]}
    catalog._canonical_by_member = {ITEM: ITEM, MEMBER: ITEM, SECOND: SECOND, PLACE: PLACE}
    catalog._all_entity_ids = frozenset(catalog.article_names)
    catalog._member_dlc = {ITEM: 0, MEMBER: 1, SECOND: 1}
    catalog.region_labels = {"North": "北方", "South": "南方"}
    rows = [
        _acquisition("a", MEMBER, "pickup", "North"), _acquisition("b", SECOND, "chest", "South"),
        _acquisition("c", ITEM, "chest", "North"), _acquisition("no-point", ITEM, "pickup", "South"),
    ]
    scans, statements = [], []

    def acquisitions():
        scans.append(repo.build_id)
        return iter(rows)

    repo.iter_acquisitions = acquisitions
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        db.executescript("""
            CREATE TABLE entry_enrichments(entity_id,build_id,kind,visibility,section_json);
            CREATE TABLE entities(entity_id,build_id,entity_type,name_zh,name_zh_normalized,name_en_normalized);
            INSERT INTO entities VALUES ('er:place:1','detail','location','高塔','高塔','tower');
        """)
        geography = dict(
            kind="geography", availability="partial",
            source_refs=[dict(source_id="local_original_game_geography", kind="fact",
                              license="synthetic", game_version="1.17.1", usage_restrictions="local")],
            data=dict(links=[dict(entity_id=PLACE, relation="location", note="宝箱；private-description")]),
        )
        db.execute("INSERT INTO entry_enrichments VALUES (?, 'detail', 'geography', 'local_only', ?)",
                   (ITEM, json.dumps(geography)))
        db.execute("PRAGMA query_only=ON")
        db.set_trace_callback(statements.append)
        repo._ro_conn = lambda: db
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 46900)) as client:
            yield SimpleNamespace(client=client, state=state, repo=repo, rows=rows, scans=scans, sql=statements)


def _get(atlas, path=MARKERS, **kwargs):
    response = atlas.client.get(path, **kwargs)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    return response.json()


def _ids(payload):
    return {r["acquisition_id"] for sheet in payload["sheets"] for r in sheet["source"]["routes"]}


def test_verified_subset_uses_real_member_rows_and_shared_projection(atlas, tmp_path, monkeypatch):
    assert _get(atlas) == dict(dataset_id="eldenring", build_id="detail", availability="no_data", sheets=[])
    assert not atlas.sql and not atlas.scans
    _pin(tmp_path, monkeypatch, *_bundle())
    assert _get(atlas, PICKER)["datasets"][0]["capabilities"]["map_markers"] is True
    text = _get(atlas, ROUTES)
    assert text["marker_status"] == "verified_subset"
    assert text["total"] == 5
    data = _get(atlas)
    assert data["availability"] == "available" and _ids(data) == {"a", "b", "c"}
    assert [(s["space"]["floor"], len(s["source"]["markers"])) for s in data["sheets"]] == [(-1, 1), (0, 2)]
    for sheet in data["sheets"]:
        source = sheet["source"]
        assert {m["marker_id"] for m in source["markers"]} == {a["marker_id"] for a in source["approvals"]}
        assert {m["route_id"] for m in source["markers"]} == {r["route_id"] for r in source["routes"]}
        for route in source["routes"]:
            clue, = [row for row in text["items"] if row["route_id"] == route["route_id"]]
            assert route == dict(dataset_id="eldenring", build_id="detail", **{key: clue[key] for key in (
                "entity_id", "member_id", "route_id", "acquisition_id", "method", "source_kind",
                "evidence_scope", "name", "name_en", "entity_type", "scope",
            )})
    assert not any(s in json.dumps(data) for s in (
        "private-", "projection_sha256", "detail_sha256", "source_record_id", "map_image", "local_regulation",
    ))
    assert atlas.scans == ["detail"]
    assert sum("FROM entities" in q for q in atlas.sql) == sum("FROM entry_enrichments" in q for q in atlas.sql) == 1


def test_query_intersects_verified_subset_before_returning_any_sheet(atlas, tmp_path, monkeypatch):
    _pin(tmp_path, monkeypatch, *_bundle())
    for params, expected in [
        ({"loot": "gear", "entity_type": "weapon"}, {"a", "c"}), ({"loot": "common"}, set()),
        ({"entity_id": ITEM}, {"a", "c"}), ({"entity_id": MEMBER}, {"a"}), ({"scope": "dlc"}, {"b"}),
        ({"method": "chest"}, {"b", "c"}), ({"entity_type": "weapon", "region": "北方"}, {"a", "c"}),
        ({"location": "tower", "q": "Staff"}, {"a", "c"}), ({"q": "合成"}, {"b"}),
        ({"route_id": _route("b")}, {"b"}), ({"acquisition_id": "a"}, {"a"}),
        ({"route_id": _route("a"), "acquisition_id": "b"}, set()), ({"place_id": PLACE}, set()),
        ({"method": "merchant"}, set()), ({"region": "South", "entity_id": ITEM}, set()),
    ]:
        data = _get(atlas, params=params)
        assert _ids(data) == expected
        assert data["availability"] == ("available" if expected else "empty")
        assert bool(data["sheets"]) is bool(expected)
        for sheet in data["sheets"]:
            for family in ("markers", "approvals", "routes"):
                assert {x["acquisition_id"] for x in sheet["source"][family]} <= expected
    for params in ({"entity_id": "absent"}, {"place_id": ITEM}):
        assert atlas.client.get(MARKERS, params=params).status_code == 404
    assert atlas.scans == ["detail"]


def test_marker_filters_reject_unknown_pagination_duplicates_and_invalid_values(atlas):
    for params in (
        {"cursor": "x"}, {"limit": 1}, {"projection": "raw"}, {"scope": "all", "method": "none"},
        {"entity_type": "creature"}, {"region": " "}, {"q": "x\n"}, {"location": "x" * 161},
        {"route_id": "A" * 64}, {"acquisition_id": "a/b"}, [("q", "x"), ("q", "y")],
    ):
        assert atlas.client.get(MARKERS, params=params).status_code == 422
    assert not atlas.scans


@pytest.mark.parametrize("missing", ENV)
def test_partial_configuration_keeps_route_reader_independent(atlas, tmp_path, monkeypatch, missing):
    _pin(tmp_path, monkeypatch, *_bundle())
    monkeypatch.delenv(missing)
    capabilities = _get(atlas, PICKER)["datasets"][0]["capabilities"]
    assert capabilities["map_routes"] and not capabilities["map_markers"]
    assert _get(atlas)["availability"] == "no_data" and not atlas.scans
    assert _get(atlas, ROUTES)["marker_status"] == "no_verified_positions"


def test_cache_cannot_mask_equal_size_equal_mtime_rewrite_or_removed_files(atlas, tmp_path, monkeypatch):
    left, right = _pin(tmp_path, monkeypatch, *_bundle())
    assert _get(atlas)["availability"] == "available"
    for path in (left, right):
        before = path.stat()
        original = path.read_bytes()
        path.write_bytes(original.replace(b"7.5", b"7.6"))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert _get(atlas)["availability"] == "no_data"
        path.write_bytes(original)
        assert _get(atlas)["availability"] == "available"
        path.unlink()
        assert not _get(atlas, PICKER)["datasets"][0]["capabilities"]["map_markers"]
        assert _get(atlas)["availability"] == "no_data"
        path.write_bytes(original)
    assert atlas.scans == ["detail"]


@pytest.mark.parametrize("corruption", [
    "method", "member", "article", "acquisition", "missing", "invisible", "unreviewed", "place_link",
    "same_author", "revoked", "revision", "foreign_detail", "mismatched_pin",
])
def test_invalid_unselected_target_disables_entire_package(atlas, tmp_path, monkeypatch, corruption):
    source, review = _bundle()
    marker = source["sheets"][1]["markers"][0]
    approval = review["sheets"][1]["approvals"][0]
    changes = {
        "method": dict(method="pickup"), "member": dict(member_id=MEMBER),
        "article": dict(entity_id=SECOND), "acquisition": dict(acquisition_id="a"),
        "missing": dict(route_id="e" * 64),
    }
    if corruption in changes:
        marker.update(changes[corruption])
        approval.update(changes[corruption])
    elif corruption == "invisible":
        atlas.rows[2]["withdrawn"] = True
    elif corruption == "unreviewed":
        atlas.rows[2]["source_refs"][0]["reviewed"] = False
    elif corruption == "place_link":
        place, = _get(atlas, ROUTES, params={"place_id": PLACE})["items"]
        assert place["source_kind"] == "place_link" and place["method"] == "chest"
        marker["route_id"] = approval["route_id"] = place["route_id"]
    elif corruption == "same_author":
        review["reviewed_by"] = source["prepared_by"]
    elif corruption == "revoked":
        approval["decision"] = "revoked"
    elif corruption == "revision":
        review["revision"] = "stale"
    elif corruption == "foreign_detail":
        review["detail_sha256"] = source["detail_sha256"] = "f" * 64
    _pin(tmp_path, monkeypatch, source, review)
    if corruption == "mismatched_pin":
        monkeypatch.setenv(ENV[3], "f" * 64)
    assert _get(atlas, params={"acquisition_id": "a"}) == dict(
        dataset_id="eldenring", build_id="detail", availability="no_data", sheets=[],
    )
    assert _get(atlas, ROUTES)["marker_status"] == "no_verified_positions"
    assert not _get(atlas, PICKER)["datasets"][0]["capabilities"]["map_markers"]


def test_revocation_or_replaced_catalog_cannot_reuse_a_warm_join(atlas, tmp_path, monkeypatch):
    source, review = _bundle()
    _pin(tmp_path, monkeypatch, source, review)
    assert _get(atlas)["availability"] == "available"
    review["display_allowed"] = False
    _pin(tmp_path, monkeypatch, source, review)
    assert _get(atlas)["availability"] == "no_data"
    _pin(tmp_path, monkeypatch, *_bundle())
    assert _get(atlas)["availability"] == "available"
    atlas.rows[0]["withdrawn"] = True
    atlas.repo.verified_database_identity = (4, 3, 2, 1)
    assert _get(atlas, params={"method": "chest"})["availability"] == "no_data"
    assert len(atlas.scans) == 2


def test_rejected_requests_do_not_open_pins_or_load_acquisitions(atlas, tmp_path, monkeypatch):
    _pin(tmp_path, monkeypatch, *_bundle())
    monkeypatch.setattr(PointFiles, "read", lambda self: pytest.fail("unauthorized read"))
    for headers in (
        {"Host": "outside.example"}, {"Origin": "https://other.example"}, {"X-Forwarded-For": "127.0.0.1"},
        {"Forwarded": "for=127.0.0.1"}, {"Via": "local"}, {"Sec-Fetch-Site": "cross-site"},
    ):
        assert _get(atlas, headers=headers)["availability"] == "no_data"
    with monkeypatch.context() as patch:
        patch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
        assert _get(atlas)["availability"] == "no_data"
    for obj, name, value in (
        (atlas.repo, "public_only", True), (atlas.repo, "is_mod_guide", True),
        (atlas.repo, "verified_database_identity", None), (atlas.state, "dataset_id", "convergence"),
        (atlas.state.search_service.repository, "build_id", "old-rag"),
        (atlas.state.catalog_service, "build_id", "wrong-detail"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(obj, name, value)
            assert _get(atlas)["availability"] == "no_data"
    assert not atlas.scans


def test_many_points_keep_each_real_route_once_per_sheet(atlas, tmp_path, monkeypatch):
    source, review = _bundle()
    for i in range(120):
        for family, manifest in (("markers", source), ("approvals", review)):
            rows = manifest["sheets"][0][family]
            rows.append(dict(rows[0], marker_id=f"additional-{i}", x=i / 2))
    _pin(tmp_path, monkeypatch, source, review)
    sheet, = _get(atlas, params={"entity_id": MEMBER})["sheets"]
    subset = sheet["source"]
    assert len(subset["markers"]) == len(subset["approvals"]) == 121
    assert len(subset["routes"]) == 1 and subset["routes"][0]["member_id"] == MEMBER
    assert atlas.scans == ["detail"]
