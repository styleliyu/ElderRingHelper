"""Synthetic independent packages served through the live catalog and search code."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.dataset import Release
from elden_rag.domain.mod_items import ModItemFact
from elden_rag.evaluation.build.mod_guide import build_guide
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.datasets import _bind_replacements, install_datasets
from elden_rag.interfaces.search_routes import _decorate
from elden_rag.interfaces.seo_urls import mounted_catalogs
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.mod_items import check_mod_sources, read_mod_items
from test_mod_guide import _entry, _save


pytestmark = pytest.mark.synthetic_contract
ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "config" / "rag"
EDITION = "guide-2026-01-01"


def _write(path: Path, value: dict) -> str:
    raw = json.dumps(value, ensure_ascii=False).encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def _icons(folder: Path, eid: str, report: dict) -> str:
    # Opaque transport fixtures. No media decoder or game assets are needed.
    data = {"detail": b"test-detail", "thumb": b"test-thumb"}
    signature = sha256(eid.encode())
    for payload in data.values():
        signature.update(sha256(payload).digest())
    version = "ei-" + signature.hexdigest()[:16]
    image = {}
    for kind, payload in data.items():
        path = folder / version / kind / "00001.webp"
        path.parent.mkdir(parents=True)
        path.write_bytes(payload)
        image["detail" if kind == "detail" else "thumbnail"] = dict(
            url=f"/media/entry-images/{version}/{kind}/00001.webp", width=64, height=64,
        )
    return _write(folder / "manifest.json", dict(
        schema_version=1, asset_version=version, entries={eid: image}, rag_build_id=report["rag_build_id"],
        detail_build_ids=[report["detail_build_id"]],
    ))


def _pack(tmp_path: Path, dataset: str, *, illustrated: bool = False) -> dict:
    private = tmp_path / dataset
    private.mkdir()
    side = "东" if dataset == "east-guide" else "西"
    row = _entry(
        kind="weapon", slug="mace", zh="试验锤", en="Trial Mace", aliases=["钟楼锤", "Bell Mace"],
        summary_zh=f"在{side}岛钟楼的宝箱中获取。", summary_en=f"Open a chest in the {dataset} bell tower.",
        sources=[dict(url=f"https://docs.example.org/{dataset}", revision="r4", locator="Mace / Chest")],
    )
    source = _save(private / "source", [row, _entry()], dataset=dataset)
    package = private / "package"
    report = build_guide(source, package)
    eid = f"er:weapon:{dataset}-mace"
    card = {field: row[field] for field in ("summary_zh", "summary_en", "sources")}
    card["facts"] = [
        dict(label_zh=f"属性{n}", label_en=f"Fact {n}", value_zh=f"内容{n}", value_en=f"Value {n}")
        for n in range(4)
    ]
    if illustrated:
        card["facts"][1:] = [
            dict(label_zh="重量", label_en="Weight", value_zh="12.5", value_en="12.5"),
            dict(label_zh="能力需求", label_en="Requirements", value_zh="力气 27 · 灵巧 13", value_en="Str 27 · Dex 13"),
            dict(label_zh="武器类型", label_en="Armament type", value_zh="锤", value_en="Hammer"),
        ]
        if dataset == "reforged-guide":
            card["facts"].append(dict(label_zh="攻击力 +5", label_en="Attack +5",
                                      value_zh="物理 108 · 雷 51", value_en="Physical 108 · Lightning 51"))
        card["image_url"] = "https://docs.example.org/wiki/File:Mace.png"
        card["acquisition_types"] = ["chest"]
    manifest = dict(
        format="mod-items-v1", dataset=dataset, edition=EDITION,
        rag_build_id=report["rag_build_id"], detail_build_id=report["detail_build_id"],
        items={eid: card}, images_sha256=_icons(private / "icons", eid, report) if illustrated else None,
    )
    path = private / "mod-items.json"
    return dict(
        id=dataset, version=EDITION, label=f"{side}岛",
        publication=json.loads((package / "publication.json").read_bytes()),
        config_path=str(CONFIG / "local-full.toml"), project_root=str(ROOT), data_root=str(package),
        rag_root=str(package / "rag"), detail_root=str(package / "detail"),
        feedback_root=str(private / "feedback"), hybrid_config_path=str(tmp_path / "offline.toml"),
        vector_manifest_path="unused", runtime_manifest_path="unused", require_hybrid=False,
        images_root=str(private / "icons") if illustrated else None,
        rag_build_id=report["rag_build_id"], detail_build_id=report["detail_build_id"],
        mod_items_manifest=str(path), mod_items_sha256=_write(path, manifest),
    )


def _router(tmp_path: Path, entries: list[dict], *, optional: frozenset[str] = frozenset()) -> FastAPI:
    app = FastAPI()
    # The router needs only two verified baseline identifiers. The children
    # themselves open their own actual, freshly built SQLite databases.
    def baseline(layer: str, digest: str) -> SimpleNamespace:
        return SimpleNamespace(repository=SimpleNamespace(
            manifest={"database_sha256": digest}, manifest_path=tmp_path / "base" / layer / "manifest.json",
        ))

    app.state.search_service = baseline("rag", "1" * 64)
    app.state.detail_projection_service = baseline("detail", "2" * 64)
    app.state.feedback_directory = tmp_path / "base-feedback"
    app.state.visual_encoders = None
    base = dict(identity=dict(game="eldenring", dataset="eldenring", release="fixture"),
                scope="snapshot", languages=["zh-CN", "en"], label_en="Base",
                rag_sha256="1" * 64, detail_sha256="2" * 64)
    registry = tmp_path / "registry.json"
    _write(registry, dict(schema_version=2, base=base, datasets=entries))
    (tmp_path / "offline.toml").write_text(
        (CONFIG / "hybrid-serving.toml").read_text(encoding="utf8").replace("enabled = true", "enabled = false", 1),
        encoding="utf8",
    )
    install_datasets(app, registry, create_child=lambda *a, **kw: create_app(*a, **kw, mcp_enabled=False),
                     optional=optional)
    return app


@pytest.fixture(scope="module")
def mounted(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("private-libraries")
    east = _pack(tmp_path, "east-guide", illustrated=True)
    west = _pack(tmp_path, "west-guide")
    broken = dict(west, id="lost-guide", label="遗失岛", data_root="missing-data",
                  rag_root="missing-rag", detail_root="missing-detail", feedback_root="missing-feedback")
    partial = dict(id="partial-guide", label="摘录", publication=west["publication"])
    with pytest.MonkeyPatch.context() as environment:
        environment.delenv("ELDEN_RAG_COMPARISON_ROOT", raising=False)
        app = _router(tmp_path, [east, broken, west, partial], optional=frozenset({"lost-guide", "partial-guide"}))
    with ExitStack() as cleanup:
        for child in app.state.dataset_apps.values():
            for name in ("search_service", "detail_projection_service", "catalog_service"):
                cleanup.callback(getattr(child.state, name).close)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            yield app, client


def test_guide_mention_access_checks_the_bound_cards_and_current_request(mounted, monkeypatch):
    app, client = mounted
    child = app.state.dataset_apps["east-guide"]

    def caps(headers=None):
        rows = client.get("/v1/datasets?include_unavailable=true", headers=headers).json()["datasets"]
        return next(row["capabilities"] for row in rows if row["id"] == "east-guide")

    assert caps().get("guide_mentions") is True
    assert not caps()["entry_links"]
    assert "guide_mentions" not in caps({"Forwarded": "for=127.0.0.1"})
    assert "guide_mentions" not in caps({"Sec-Fetch-Site": "cross-site"})
    with monkeypatch.context() as m:
        m.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://wiki.example")
        assert "guide_mentions" not in caps()
    with monkeypatch.context() as m:
        eid, card = next(iter(child.state.mod_items.items()))
        m.setitem(child.state.mod_items, eid, card.model_copy(update={"summary_en": "Not reviewed"}))
        assert "guide_mentions" not in caps()
    assert caps().get("guide_mentions") is True


def test_optional_failure_visible_only_on_request_and_never_leaks_paths(mounted):
    app, client = mounted
    assert set(app.state.dataset_mount_errors) == {"lost-guide", "partial-guide"}
    default = client.get("/v1/datasets").json()["datasets"]
    assert [d["id"] for d in default] == ["eldenring", "east-guide", "west-guide"]
    assert not any("catalog_summary" in choice for choice in default)
    response = client.get("/v1/datasets?include_unavailable=true")
    base, east, lost, west, partial = response.json()["datasets"]
    assert base["available"] and east["available"] and west["available"]
    assert lost["id"] == "lost-guide" and not lost["available"] and not any(lost["capabilities"].values())
    assert not partial["available"] and "catalog_summary" not in partial
    assert app.state.feedback_directory.parent.name not in response.text and "missing-data" not in response.text
    assert client.post("/datasets/lost-guide/v1/catalog", json={}).status_code == 404
    assert east["mod_collection"] == dict(items=1, illustrated=1, with_facts=1, with_acquisition=1, with_stats=0)
    assert west["mod_collection"]["illustrated"] == 0
    assert west["mod_collection"]["with_acquisition"] == 0
    assert west["mod_collection"]["with_stats"] == 0
    for row, icons in ((east, 1), (west, 0)):
        summary = row["catalog_summary"]
        assert "items" not in summary and summary["illustrated"] == icons
        assert summary["total"] == summary["category_counts"]["all"] == 2
        assert summary["type_counts"]["weapon"] == 1
        actual = client.post(row["api_prefix"] + "/v1/catalog", json={}).json()
        for field in ("facets", "numeric_fields", "mod_diff_applicable", "type_counts", "category_counts"):
            assert summary[field] == actual[field]


def test_external_reads_keep_sourced_bilingual_articles_without_the_unapproved_atlas(mounted, monkeypatch):
    app, client = mounted
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    child = app.state.dataset_apps["east-guide"]
    monkeypatch.setattr(child.state, "public_catalogs", mounted_catalogs(app), raising=False)
    prefix, eid = "/datasets/east-guide", "er:weapon:east-guide-mace"
    detail = f"{prefix}/v1/entries/{eid}/detail"
    local = client.get(detail).json()
    assert local["mod_item"]["facts"]
    thumbnail = local["image"]["thumbnail"]["url"]
    assert client.get(thumbnail).status_code == 200
    headers = {"X-Forwarded-For": "127.0.0.1"}
    assert client.get(thumbnail, headers=headers).status_code == 404
    assert client.get(local["image"]["detail"]["url"], headers=headers).status_code == 404
    external = client.get(detail, headers=headers)
    assert external.status_code == 200 and "no-store" in external.headers["cache-control"]
    payload = external.json()
    assert payload["entry"]["description"] == "在东岛钟楼的宝箱中获取。"
    evidence, = (section for section in payload["sections"] if section["kind"] == "evidence")
    english, = evidence["data"]["items"]
    assert english["text"] == "Open a chest in the east-guide bell tower."
    assert english["owner_entity_id"] == eid and english["language"] == "en"
    assert evidence["source_refs"][0]["url"] == "https://docs.example.org/east-guide"
    assert not payload["image"] and "mod_item" not in payload
    assert "Mace / Chest" not in external.text and "File:Mace" not in external.text
    assert client.get(f"{prefix}/v1/entities/{eid}", headers=headers).status_code == 404
    for path, body in (
        ("entries/summary", {"entity_ids": [eid]}),
        ("catalog", {"query": "Trial Mace"}),
        ("entry-suggestions", {"query": "Trial Mace", "datasets": ["east-guide"]}),
        ("search", {"query": "Trial Mace"}),
        ("search?view=full", {"query": "Trial Mace"}),
        ("search?view=player", {"query": "Trial Mace"}),
    ):
        url = f"{prefix}/v1/{path}"
        response = client.post(url, json=body, headers=headers)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        data = response.json()
        if path.startswith("search"):
            assert "request" not in data and "query_plan" not in data
            rows = [hit for group in data["groups"] for hit in group["results"]]
            assert all(not ({"source_refs", "evidence", "preview"} & hit.keys()) for hit in rows)
        else:
            rows = data["items"]
        assert rows and all("mod_item" not in row and not row.get("image") for row in rows)
        assert "File:Mace" not in response.text and "/media/" not in response.text
    assert client.get(detail).json() == local
    assert client.get(thumbnail).content == b"test-thumb"


@pytest.fixture
def typed_guides(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_COMPARISON_ROOT", raising=False)
    app = _router(tmp_path, [_pack(tmp_path, "reforged-guide", illustrated=True), _pack(tmp_path, "west-guide")])
    with ExitStack() as cleanup:
        for child in app.state.dataset_apps.values():
            for name in ("search_service", "detail_projection_service", "catalog_service"):
                cleanup.callback(getattr(child.state, name).close)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            yield client


def test_guide_stats_match_browse_search_and_detail_without_filling_unknowns(typed_guides):
    client = typed_guides
    prefix = "/datasets/reforged-guide/v1"
    identity = "er:weapon:reforged-guide-mace"
    registered = client.get("/v1/datasets?include_unavailable=true").json()["datasets"]
    assert next(d for d in registered if d["id"] == "reforged-guide")["mod_collection"]["with_stats"] == 1
    summary = client.post(prefix + "/catalog", json={}).json()
    weapon_type, = summary["facets"]["weapon_types"]
    assert weapon_type["count"] == 1 and weapon_type["value"].isdigit()
    stats = client.get(prefix + f"/entries/{identity}/detail").json()["mod_stats"]
    assert stats == {"weight": 12.5, "requirements.strength": 27, "requirements.dexterity": 13}
    assert set(summary["numeric_fields"]["weapon"]) == set(stats)
    selected = {
        "numeric_conditions": [
            dict(field="requirements.strength", operator="between", value=24, upper=27),
            dict(field="weight", operator="eq", value=12.5),
        ],
        "weapon_types": [weapon_type["value"]],
        "acquisition_types": ["chest"],
        "illustrated": True,
    }
    for query in ("", "Trial Mace"):
        result = client.post(prefix + "/catalog", json={**selected, "query": query}).json()
        assert [item["id"] for item in result["items"]] == [identity]
    for condition, count in [
        (selected, 1),
        ({**selected, "weapon_types": ["9999"]}, 0),
        ({"numeric_conditions": [dict(field="requirements.dexterity", operator="lt", value=13)]}, 0),
        ({"numeric_conditions": [dict(field="requirements.arcane", operator="eq", value=0)]}, 0),
    ]:
        assert client.post(prefix + "/catalog", json=condition).json()["total"] == count
        response = client.post(prefix + "/search?view=player", json={"query": "试验锤", "catalog_filters": condition})
        assert response.status_code == 200 and response.json()["total"] == count
        if count == 0:
            assert not response.json()["weak_results"]
    west = "/datasets/west-guide/v1"
    assert client.post(west + "/catalog", json={"numeric_conditions": selected["numeric_conditions"]}).json()["total"] == 0
    assert "mod_stats" not in client.get(west + "/entries/er:weapon:west-guide-mace/detail").json()


def test_guide_level_question_projects_its_recorded_row_and_honors_catalog_filters(typed_guides):
    prefix = "/datasets/reforged-guide/v1/search"
    for query in ("试验锤 +5 物理和雷攻击力", "Trial Mace +5 physical and lightning attack"):
        body = {"query": query, "retain_results": True, "catalog_filters": {"illustrated": True}}
        response = typed_guides.post(prefix, json=body).json()
        assert response["status"] == "ok" and response["total"] == 1
        assert response["request"]["query"] == query.casefold()
        assert response["query_plan"]["original_query"] == query.casefold()
        for result in (response, typed_guides.post(prefix + "?view=player", json=body).json()):
            assert result["ordered_result_ids"] == ["er:weapon:reforged-guide-mace"]
            row, = result["groups"][0]["results"]
            assert row["mod_item"]["matched_fact"]["value_en"] == "Physical 108 · Lightning 51"
            assert not row["matching_configurations"] and result["next_cursor"] is None
        filtered = typed_guides.post(prefix, json={**body, "catalog_filters": {"weapon_types": ["9999"]}})
        assert filtered.json()["total"] == 0
    for body in [
        {"query": "试验锤 +5 火攻击力"},
        {"query": "试验锤 +6 物理攻击力"},
        {"query": "试验锤 +5 物理攻击力", "automatic_conditions": False},
        {"query": "试验锤 +5 物理攻击力", "require_all_terms": True},
        {"query": "试验锤 +5 物理攻击力", "stat_context": "pvp"},
    ]:
        result = typed_guides.post(prefix, json=body).json()
        assert "reviewed_lookup" not in result["query_plan"]["diagnostics"]


def test_replacement_uses_both_names_and_bound_edition_without_sharing_stats(typed_guides):
    client = typed_guides
    app = client.app
    child = app.state.dataset_apps["reforged-guide"]
    eid, original = "er:weapon:reforged-guide-mace", "er:weapon:102"
    path = f"/datasets/reforged-guide/v1/entries/{eid}/detail"
    assert "replacements" not in client.get(path).json()
    base = CatalogService.__new__(CatalogService)
    base.article_names = {original: "旧锤"}
    base.article_names_en = {original: "Old Mace"}
    base.article_types = {original: ["weapon"]}
    base._member_dlc = {original: 0}
    app.state.catalog_service = base
    card = child.state.mod_items[eid]
    slot = ModItemFact(label_zh="原版替换位置", label_en="Replaces in base game",
                       value_zh="旧锤", value_en="Old Mace")
    child.state.mod_items[eid] = card.model_copy(update={"facts": (*card.facts, slot)})
    _bind_replacements(app)
    response = client.get(path).json()
    assert response["replacements"] == [
        dict(dataset="eldenring", entity_id=original, name="旧锤", name_en="Old Mace",
             direction="replaces", version=EDITION),
    ]
    assert response["mod_stats"]["weight"] == 12.5
    back, = app.state.mod_replacements[original]
    assert back.model_dump() == dict(dataset="reforged-guide", entity_id=eid, name="试验锤",
                                     name_en="Trial Mace", direction="replaced_by", version=EDITION)
    base._member_dlc[original] = 1
    _bind_replacements(app)
    assert not app.state.mod_replacements
    assert "replacements" not in client.get(path).json()


def test_guide_acquisition_filter_uses_only_explicitly_reviewed_routes(mounted):
    _, client = mounted
    prefix = "/datasets/east-guide/v1"
    selected = {"acquisition_types": ["chest"]}
    result = client.post(prefix + "/catalog", json=selected).json()
    assert [item["id"] for item in result["items"]] == ["er:weapon:east-guide-mace"]
    assert result["facets"]["acquisition_types"][0]["value"] == "chest"
    assert result["facets"]["acquisition_types"][0]["count"] == 1
    for query in ("试验锤", "Trial Mace"):
        response = client.post(prefix + "/search?view=player", json={"query": query, "catalog_filters": selected})
        assert response.status_code == 200 and response.json()["total"] == 1
        assert response.json()["groups"][0]["results"][0]["entity_id"] == "er:weapon:east-guide-mace"
        other = client.post(prefix + "/search?view=player", json={
            "query": query, "catalog_filters": {"acquisition_types": ["merchant"]},
        })
        assert other.json()["total"] == 0 and not other.json()["weak_results"]
    assert client.post("/datasets/west-guide/v1/catalog", json=selected).json()["total"] == 0


def test_same_name_search_catalog_detail_and_saved_cards_keep_their_dataset(mounted):
    app, client = mounted
    for key, other in (("east-guide", "west-guide"), ("west-guide", "east-guide")):
        eid = f"er:weapon:{key}-mace"
        other_id = f"er:weapon:{other}-mace"
        prefix = f"/datasets/{key}/v1"
        catalog = client.post(prefix + "/catalog", json={"types": ["weapon"]})
        assert catalog.status_code == 200 and catalog.headers["x-elden-dataset"] == key
        card, = catalog.json()["items"]
        assert card["id"] == eid and card["name_en"] == "Trial Mace"
        preview = card["mod_item"]
        assert set(preview) == {"summary_zh", "summary_en", "facts"}
        assert key in preview["summary_en"] and len(preview["facts"]) == 3
        for query, view in (("试验锤", "player"), ("Bell Mace", "player"), ("Trial Mace", "full")):
            result = client.post(prefix + "/search?view=" + view, json={"query": query})
            assert result.status_code == 200
            hit = result.json()["groups"][0]["results"][0]
            assert hit["entity_id"] == eid and hit["mod_item"] == preview
            assert hit["image"] == card.get("image")
            if view == "player":
                assert "docs.example.org" not in result.text and "source_refs" not in result.text
        saved = client.post(prefix + "/entries/summary", json={"entity_ids": [eid, other_id, eid]}).json()
        assert saved["dataset_id"] == key and saved["missing_ids"] == [other_id]
        item, = saved["items"]
        assert item["mod_item"] == preview and item["image"] == card.get("image")
        full = client.get(prefix + f"/entries/{eid}/detail").json()
        assert len(full["mod_item"]["facts"]) == 4
        assert full["mod_item"]["sources"][0]["url"].endswith(key)
        assert full["image"] == card.get("image")
        if key == "east-guide":
            url = full["image"]["detail"]["url"]
            assert url.startswith(f"/datasets/{key}/media/entry-images/")
            assert client.get(url).content == b"test-detail"
            assert client.get(url.replace(key, other)).status_code == 404
        else:
            assert full["image"] is None
        legacy = client.get(prefix + f"/entries/er:mechanic:{key}-moon-tide/detail").json()
        assert "mod_item" not in legacy and legacy["image"] is None
        assert client.get(prefix + f"/entries/{other_id}/detail").status_code == 404
        state = app.state.dataset_apps[key].state
        original = state.search_service.search(SearchRequest("Trial Mace"))
        hit = original.groups[0].results[0]
        assert hit.mod_item is None and hit.image is None
        weak = _decorate(original.model_copy(update={"groups": [], "weak_results": [hit]}),
                         state.catalog_service, state.entry_images, key, full=False, mod_items=state.mod_items)
        assert weak.weak_results[0].mod_item.model_dump(mode="json") == preview
        assert hit.mod_item is None and hit.image is None


def test_one_blocked_catalog_does_not_block_another(mounted, monkeypatch):
    app, client = mounted
    started, release = Event(), Event()

    def unavailable(_query):
        started.set()
        release.wait(timeout=15)
        raise HTTPException(status_code=503, detail="unavailable")

    monkeypatch.setattr(app.state.dataset_apps["east-guide"].state.catalog_service, "browse", unavailable)
    with ThreadPoolExecutor(max_workers=2) as pool:
        slow = pool.submit(client.post, "/datasets/east-guide/v1/catalog", json={})
        try:
            assert started.wait(timeout=5)
            fast = pool.submit(client.post, "/datasets/west-guide/v1/catalog", json={})
            assert fast.result(timeout=5).json()["total"] == 2 and not slow.done()
        finally:
            release.set()
        assert slow.result(timeout=5).status_code == 503


def test_modified_source_locator_and_summary_cannot_be_borrowed(tmp_path):
    entry = _pack(tmp_path, "west-guide")
    eid = "er:weapon:west-guide-mace"
    items = read_mod_items(
        Path(entry["mod_items_manifest"]), digest=entry["mod_items_sha256"], dataset=entry["id"],
        edition=EDITION, rag_build=entry["rag_build_id"], detail_build=entry["detail_build_id"],
        article_ids={eid}, images=None,
    )
    owner = Release.model_validate(entry["publication"]["identity"])
    with DetailReadOnlyRepository.open_current(entry["detail_root"]) as repo:
        check_mod_sources(items, owner, repo)
        item = items[eid]
        for field in ("summary_zh", "summary_en"):
            with pytest.raises(ValueError, match="bilingual"):
                check_mod_sources({eid: item.model_copy(update={field: "foreign"})}, owner, repo)
        for change in ({"locator": "foreign"}, {"revision": "old"}, {"url": "https://other.example.org/"}):
            wrong = item.sources[0].model_copy(update=change)
            with pytest.raises(ValueError, match="reviewed sources"):
                check_mod_sources({eid: item.model_copy(update={"sources": (wrong,)})}, owner, repo)
        with pytest.raises(ValueError, match="reviewed sources"):
            check_mod_sources(items, owner.model_copy(update={"release": "other-edition"}), repo)


def test_required_bad_icon_stops_its_mount_even_if_manifest_unchanged(tmp_path):
    entry = _pack(tmp_path, "east-guide", illustrated=True)
    next(Path(entry["images_root"]).glob("ei-*/detail/*.webp")).write_bytes(b"wrong image")
    with pytest.raises(ValueError, match="mod image content"):
        _router(tmp_path, [entry])
