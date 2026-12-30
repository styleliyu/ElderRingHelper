from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.entry_images import EntryImage, ImageResource
from elden_rag.interfaces.entry_suggestions import install_entry_suggestions


ROUTE = "/v1/entry-suggestions"


def _row(eid, zh, en=None, kind="weapon", **fields):
    return dict(entity_id=eid, name_zh=zh, name_en=en, entity_type=kind, is_dlc=False, **fields)


@pytest.fixture
def dataset():
    opened = []

    def create(key, rows, *, anchors=None, install=True, public_only=True):
        repository = SimpleNamespace(
            build_id=f"build-{key}", public_only=public_only, iter_entities=lambda: iter(rows),
            iter_acquisitions=lambda: iter(()),
        )
        catalog = CatalogService(repository, use_prepared=False)
        opened.append(catalog)
        app = FastAPI()
        app.state.dataset_id = key
        app.state.dataset_apps = {}
        app.state.catalog_service = catalog
        if anchors is not None:
            structured = SimpleNamespace(_anchor_values={
                eid: tuple((text, "unused-compact-key") for text in texts)
                for eid, texts in anchors.items()
            })
            app.state.search_service = SimpleNamespace(
                serving_dataset_id=key, retrievers={"structured": structured},
            )
        if install:
            install_entry_suggestions(app)
        return app

    yield create
    for catalog in opened:
        catalog.close()


def _request(client, query, datasets=("eldenring",), **options):
    response = client.post(ROUTE, json={"query": query, "datasets": list(datasets), **options})
    assert response.status_code == 200, response.text
    return response.json()


def test_primary_alias_prefix_and_substring_order_with_distinct_dataset_identity(dataset):
    base = dataset("eldenring", [
        _row("shared", "雷斩刀", "Raizan"),
        _row("alias", "落雷"),
        _row("prefix", "雷斩刀终阶", "Raizan MAX"),
        _row("substring", "古刀", "Old Raizan"),
    ], anchors={"alias": ["Raizan", "雷斩刀"], "shared": ["Raizan+2", "雷斩刀", "Raizan"]})
    mod = dataset("oni-guide", [_row("shared", "雷斩刀", "Raizan")], install=False)
    base.state.dataset_apps["oni-guide"] = mod
    with TestClient(base) as client:
        result = _request(client, " ＲＡＩＺＡＮ ", ["oni-guide", "missing", "eldenring", "oni-guide"])
        assert result["unavailable"] == ["missing"]
        assert [(i["dataset"], i["id"]) for i in result["items"]] == [
            ("oni-guide", "shared"), ("eldenring", "shared"), ("eldenring", "alias"),
            ("eldenring", "prefix"), ("eldenring", "substring"),
        ]
        assert _request(client, "雷斩刀", ["oni-guide"])["items"] == result["items"][:1]
        assert _request(client, "雷 斩刀", limit=1)["items"] == result["items"][1:2]
        assert _request(client, "raizan＋2")["items"] == result["items"][1:2]
        assert _request(client, "Raizan 2")["items"] == []


def test_round_robin_within_tier_preserves_relevance_and_global_limit(dataset):
    root = dataset("eldenring", [_row(f"r{i}", f"剑{i}") for i in range(15)])
    child = dataset("other", [_row("one", "剑"), _row("two", "剑身"), _row("middle", "古剑")])
    root.state.dataset_apps["other"] = child
    with TestClient(root) as client:
        result = _request(client, "剑", ["eldenring", "other"])
        assert len(result["items"]) == 8
        assert [item["id"] for item in result["items"][:4]] == ["one", "r0", "two", "r1"]
        assert "middle" not in {item["id"] for item in result["items"]}
        assert _request(client, "剑", ["eldenring", "other"], limit=2)["items"] == result["items"][:2]
        assert all(item["id"].startswith("r") for item in _request(client, "剑")["items"])


def test_member_alias_resolves_to_one_canonical_primary_row_and_no_source_fields(dataset):
    root = dataset("eldenring", [
        _row("boss", "黑骑士", kind="boss", identity_id="same", description="private-file"),
        _row("primary", "尤基", "Yūki", kind="character", identity_id="same", identity_primary=True),
    ], anchors={"boss": ["Demon's Rider", "Rider"], "outside": ["Demon's Rider"]})
    root.state.catalog_service.article_disambiguation["primary"] = {
        "zh": "东门", "en": "East Gate", "raw": "internal-only",
    }
    expected = [{
        "dataset": "eldenring", "id": "primary", "name": "尤基", "name_en": "Yūki",
        "type": "character", "hint": "东门", "hint_en": "East Gate",
    }]
    with TestClient(root) as client:
        for text in ("Demon’s rider", "Yuki", "Ｙｕｋｉ", "RIDER"):
            assert _request(client, text)["items"] == expected
        for text in ("private-file", "East Gate", "unused-compact-key"):
            assert _request(client, text)["items"] == []


@pytest.mark.parametrize("warm_local", [False, True])
def test_names_only_guide_excludes_aliases_and_hints_across_mounted_and_direct_reads(
    dataset, monkeypatch, warm_local,
):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    root = dataset("eldenring", [_row("base", "古刀")], anchors={"base": ["Shadow"]})
    key = "restricted-guide"
    child = dataset(key, [_row("blade", "长刀", "Long Blade"), _row("bow", "弓", "Bow")],
                    anchors={"blade": ["Shadow"], "bow": ["Long"]}, public_only=False)
    root.state.dataset_apps[key] = child
    child.state.catalog_service.public_names_only = True
    child.state.catalog_service.article_disambiguation["blade"] = {"zh": "东门", "en": "East Gate"}
    expected = {"id": "blade", "dataset": key, "type": "weapon", "name": "长刀", "name_en": "Long Blade"}
    with (TestClient(root) as public, TestClient(child) as direct,
          TestClient(child, base_url="http://localhost", client=("127.0.0.1", 4001)) as local):
        if warm_local:
            assert _request(local, "Shadow", [key])["items"] == [{**expected, "hint": "东门", "hint_en": "East Gate"}]
        for client in (public, direct):
            for alias in ("Shadow", "shad", "adow"):
                assert _request(client, alias, [key]) == {"items": [], "unavailable": []}
            for title in ("长刀", "LONG BLADE", "Long", "Blade"):
                assert _request(client, title, [key], limit=1)["items"] == [expected]
        assert [i["id"] for i in _request(public, "Shadow", [key, "eldenring"])["items"]] == ["base"]
        assert _request(local, "Shadow", [key])["items"] == [{**expected, "hint": "东门", "hint_en": "East Gate"}]
        assert _request(public, "Shadow", [key])["items"] == []


def test_images_use_the_owning_catalog_build_and_missing_artwork_is_optional(dataset):
    image = EntryImage(**{
        field: ImageResource(url=f"/datasets/mod/media/entry-images/ei-0123456789abcdef/{kind}/00001.webp",
                             width=320, height=320)
        for field, kind in [("thumbnail", "thumb"), ("detail", "detail")]
    })
    calls = []

    def get(eid, *, build_id):
        calls.append((eid, build_id))
        if eid == "other":
            raise OSError("private store path")
        return image

    root = dataset("eldenring", [_row("same", "风")])
    child = dataset("mod", [_row("same", "风"), _row("other", "风雷")])
    root.state.dataset_apps["mod"] = child
    child.state.entry_images = SimpleNamespace(get=get)
    with TestClient(root) as client:
        result = _request(client, "风", ["eldenring", "mod"])
        assert result["unavailable"] == []
        assert "image" not in result["items"][0]
        assert result["items"][1]["image"] == image.model_dump(mode="json")
        assert result["items"][2] == {"dataset": "mod", "name": "风雷", "name_en": None,
                                      "type": "weapon", "id": "other"}
        assert calls == [("same", "build-mod"), ("other", "build-mod")]


def test_late_mount_child_isolation_empty_catalog_and_unavailable_datasets(dataset):
    root = dataset("eldenring", [])
    mod = dataset("mod", [_row("blade", "弯刀")])
    absent = dataset("absent", [])
    absent.state.catalog_service = None
    broken = dataset("broken", [])
    broken.state.catalog_service.close()
    with TestClient(root) as client, TestClient(mod) as direct:
        assert _request(client, "刀", ["mod"]) == {"items": [], "unavailable": ["mod"]}
        root.state.dataset_apps.update(mod=mod, absent=absent, broken=broken, wrong=mod)
        result = _request(client, "刀", ["absent", "mod", "eldenring", "missing", "wrong", "broken"])
        assert result["unavailable"] == ["absent", "missing", "wrong", "broken"]
        assert [r["id"] for r in result["items"]] == ["blade"]
        cache = mod.state.entry_suggestions.index
        assert _request(direct, "刀", ["mod", "eldenring"]) == {
            "items": result["items"], "unavailable": ["eldenring"],
        }
        assert mod.state.entry_suggestions.index is cache
        root.state.catalog_service = None
        assert _request(client, "刀", ["eldenring", "mod"]) == {
            "items": result["items"], "unavailable": ["eldenring"],
        }


def test_index_is_built_once_without_hydrating_retrieval_or_browsing(dataset):
    class Deferred:
        @property
        def retrievers(self):
            pytest.fail("Suggestions must not initialize retrieval")

    class Rows:
        reads = 0

        def __iter__(self):
            self.reads += 1
            return iter([{"id": "one", "name": "打刀", "type": "weapon"}])

    root = dataset("eldenring", [_row("one", "打刀", "Uchigatana")])
    catalog = root.state.catalog_service
    catalog.browse = lambda *args: pytest.fail("no catalog searches")
    root.state.search_service = Deferred()
    unselected = dataset("discarded", [_row("other", "打刀")])
    root.state.dataset_apps["discarded"] = unselected
    rows = catalog._sorted_rows = Rows()
    with TestClient(root) as client:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda text: _request(client, text), ["打", "刀", "Uchi", "tana"]))
        assert all([r["id"] for r in result["items"]] == ["one"] for result in results)
        assert rows.reads == 1
        assert not hasattr(unselected.state, "entry_suggestions")
        root.state.catalog_service = dataset("eldenring", [_row("new", "打刀")]).state.catalog_service
        assert _request(client, "刀")["items"][0]["id"] == "new"


def test_unbound_aliases_and_failing_child_do_not_leak_across_datasets(dataset):
    class BrokenRows:
        def __iter__(self):
            raise OSError("D:/private/database")

    root = FastAPI()
    install_entry_suggestions(root)
    child = dataset("bound", [_row("a", "长牙")], anchors={"a": ["假名"]})
    child.state.search_service.serving_dataset_id = "elsewhere"
    broken = dataset("broken", [])
    broken.state.catalog_service._sorted_rows = BrokenRows()
    with TestClient(root) as client:
        assert _request(client, "长牙") == {"items": [], "unavailable": ["eldenring"]}
        root.state.dataset_apps = {"bound": child, "broken": broken}
        assert _request(client, "假名", ["bound"]) == {"items": [], "unavailable": []}
        assert _request(client, "长牙", ["broken", "bound", "broken"]) == {
            "items": [{"id": "a", "name": "长牙", "name_en": None, "dataset": "bound", "type": "weapon"}],
            "unavailable": ["broken"],
        }


@pytest.mark.parametrize("fields", [
    {}, {"query": "剑"}, {"datasets": ["eldenring"]},
    {"query": "", "datasets": ["eldenring"]}, {"query": "　 \n", "datasets": ["eldenring"]},
    {"query": "+---", "datasets": ["eldenring"]}, {"query": "剑" * 201, "datasets": ["eldenring"]},
    {"query": "剑", "datasets": []}, {"query": "剑", "datasets": ["a"] * 13},
    {"query": "剑", "datasets": ["../unmounted"]}, {"query": "剑", "datasets": ["bad/key"]},
    {"query": "剑", "datasets": ["a" * 49]}, {"query": "剑", "datasets": [False]},
    *({"query": "剑", "datasets": ["eldenring"], "limit": x} for x in (0, 25, True, "8")),
    {"query": "剑", "datasets": ["eldenring"], "path": "/tmp"},
])
def test_invalid_request_never_touches_the_catalog(fields):
    app = FastAPI()
    install_entry_suggestions(app)
    with TestClient(app) as client:
        assert client.post(ROUTE, json=fields).status_code == 422
    assert not hasattr(app.state, "entry_suggestions")
