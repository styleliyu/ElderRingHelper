"""Read and cursor isolation for Mod-only text routes with synthetic guide rows."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from elden_rag.application import map_routes as maps
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage.mod_map_routes import ModGuide, _VERSIONS
from elden_rag.storage.overlay import file_identity


pytestmark = pytest.mark.synthetic_contract
_GAME = "convergence"
_OVERLAY = "the-hollow-throne"
_SWORD, _ARMOR = "er:weapon:33", "er:protector:44"


def _mounted(tmp_path, dataset):
    def layer(schema):
        build = f"sample-{schema}"
        path = tmp_path / f"{dataset}-{build}"
        path.write_bytes(build.encode())
        manifest = dict(schema_version=schema, active_build_id=build, database_sha256=str(schema) * 64)
        if dataset == _OVERLAY:
            manifest["overlay_base"] = dict(
                mode="standard", format_version=2, build_id="base", database_sha256="b" * 64,
                release={"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
            )
        return SimpleNamespace(
            public_only=False, _closed=False, is_mod_guide=False, database_path=path, build_id=build,
            manifest=manifest, verified_database_identity=file_identity(path), _overlay_mode=dataset == _OVERLAY,
            _overlay_base_info=dict(manifest.get("overlay_base", {})),
        )

    search, detail = layer(1), layer(2)
    detail.manifest.update(
        rag_baseline=dict(build_id=search.build_id, database_sha256=search.manifest["database_sha256"]),
        options=dict(detail_game_version=_VERSIONS[dataset],
                     player_repair_v2=dict(dataset_id=dataset, sanitize_acquisitions=True)),
    )
    names = {_SWORD: "短剑", _ARMOR: "护腕"}
    catalog = SimpleNamespace(
        build_id=detail.build_id, repository=detail, article_names=names, article_names_en={},
        _member_dlc={_SWORD: 1, _ARMOR: 0}, article_types={_SWORD: ["weapon"], _ARMOR: ["armor"]},
        article_for_member=lambda entity: entity if entity in names else None,
    )
    return SimpleNamespace(dataset=dataset, search=search, detail=detail, catalog=catalog)


def _read(reader, game, *, limit=50, cursor=None, group_by=None, permitted=True, **filters):
    return reader.read(
        game.catalog, game.detail, dataset_id=game.dataset, permitted=permitted,
        query=maps.MapQuery(**filters), places=False, group_by=group_by, search_repo=game.search,
        limit=limit, cursor=cursor,
    )


@pytest.fixture
def reader(monkeypatch):
    def records(_detail, _search, dataset):
        if dataset == _OVERLAY:
            yield ModGuide(_SWORD, "one", "author_guide", "author_guide", "阅读说明", None)
            return
        for member, key, method, hint, location in (
            (_SWORD, "one", "unknown", "石桥", "石桥"),
            (_SWORD, "two", "unknown", "石桥", "石桥"),
            (_ARMOR, "three", "unknown", "石桥", "石桥"),
            (_ARMOR, "four", "unknown", "石桥东", "石桥东"),
            (_ARMOR, "five", "chest", "开启箱子", None),
            ("er:weapon:999", "hidden", "unknown", "盲区", "盲区"),
            (_SWORD, "bad/id", "unknown", "警戒", None),
            (_SWORD, "unsafe", "unknown", "token=never-return", None),
        ):
            yield ModGuide(member, key, method, "in_game_guide", hint, location)

    def vanilla(*_args):
        pytest.fail("a Mod query reached the vanilla route or grace reader")

    monkeypatch.setattr(maps, "mod_guides", records)
    for name in ("_project", "snapshot_identity", "repair_revision", "_region"):
        monkeypatch.setattr(maps, name, vanilla)
    return maps.MapReader()


def test_text_labels_do_not_merge_places_or_borrow_scope_and_group_after_filtering(tmp_path, reader):
    game = _mounted(tmp_path, _GAME)
    page = _read(reader, game)
    assert (page.total, page.article_total, page.scopes) == (5, 2, {"unknown": 5})
    assert [(x.name, x.total, x.article_total) for x in page.text_locations] == [("石桥", 3, 2), ("石桥东", 1, 1)]
    assert not page.regions
    assert all(not (r.grace_refs or r.place_id or r.region or r.source_entity_id) for r in page.items)
    assert _read(reader, game, q="石桥").total == 4
    assert _read(reader, game, q="开", method="chest").total == 1
    assert not _read(reader, game, location="石").items
    assert not _read(reader, game, scope="base").items
    assert not _read(reader, game, region="Altus").items
    result = _read(reader, game, location="石桥", group_by="article", entity_type="weapon")
    assert result.total == 2 and result.article_total == 1 and result.article_route_totals == {_SWORD: 2}
    assert len(result.text_locations) == 1 and result.text_locations[0].total == 2
    item, = result.items
    assert _read(reader, game, route_id=item.route_id, acquisition_id=item.acquisition_id).items == (item,)
    cursor = _read(reader, game, location="石桥", limit=1).next_cursor
    assert cursor
    with pytest.raises(CursorError):
        _read(reader, game, location="石桥 ", cursor=cursor)


def test_same_build_and_acquisition_keys_remain_dataset_bound(tmp_path, reader):
    left, right = _mounted(tmp_path, _GAME), _mounted(tmp_path, _OVERLAY)
    first, = _read(reader, left, acquisition_id="one").items
    cursor = _read(reader, left, limit=1).next_cursor
    assert cursor
    other, = _read(reader, right, acquisition_id="one").items
    assert first.route_id != other.route_id and other.method == "author_guide"
    assert not _read(reader, right, route_id=first.route_id).items
    with pytest.raises(CursorError):
        _read(reader, right, cursor=cursor)
    assert _read(reader, left, acquisition_id="one").items == (first,)
    assert _read(reader, left, permitted=False, group_by="article").article_route_totals == {}


@pytest.mark.parametrize("dataset", [_GAME, _OVERLAY])
def test_cached_guides_stop_at_revocation_wrong_peer_or_replaced_source(tmp_path, reader, dataset, monkeypatch):
    game = _mounted(tmp_path, dataset)
    before = _read(reader, game)
    assert before.items
    for owner, key, value in (
        (game.search, "public_only", True), (game.detail, "is_mod_guide", True),
        (game.search, "_closed", True), (game.detail, "verified_database_identity", None),
        (game, "search", None), (game.catalog, "repository", object()),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(owner, key, value)
            assert _read(reader, game).availability == "no_data"
    manifest = game.detail.manifest
    for owner, key, value in (
        (manifest["options"], "detail_game_version", "1.17.1"), (manifest, "withdrawn", True),
        (manifest["rag_baseline"], "database_sha256", "mismatch"),
        (game.search.manifest, "active_build_id", "unrelated"),
        (game.search.manifest, "overlay_base", {"mode": "alternate"}),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(owner, key, value)
            assert _read(reader, game).availability == "no_data"
    assert _read(reader, game) == before
    game.search.database_path.write_bytes(b"new synthetic database")
    assert _read(reader, game).availability == "no_data"
