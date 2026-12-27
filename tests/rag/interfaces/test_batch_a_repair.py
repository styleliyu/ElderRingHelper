"""Batch A regression tests: vanilla mod_diff isolation, SSR parity, and technical placeholder filtering."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.application.search_service import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository


def _stub_catalog() -> CatalogService:
    entities = [
        {
            "entity_id": "er:weapon:1000000",
            "entity_type": "weapon",
            "subcategory": "straight_sword",
            "name_zh": "长剑",
            "name_en": "Longsword",
            "is_dlc": False,
            "description": "标准直剑。",
        },
        {
            "entity_id": "er:weapon:2000000",
            "entity_type": "weapon",
            "subcategory": "katana",
            "name_zh": "打刀",
            "name_en": "Uchigatana",
            "is_dlc": False,
            "description": "锋利武士刀。",
        },
    ]
    repo = SimpleNamespace(
        build_id="p5-test-batch-a",
        public_only=False,
        iter_entities=lambda: iter(entities),
        iter_acquisitions=lambda: iter(()),
        enrichments_for_entity=lambda eid: [],
        iter_catalog_mod_diff=lambda: iter(
            [("er:weapon:1000000", "modified"), ("er:weapon:2000000", "unchanged")]
        ),
    )
    return CatalogService(repo, use_prepared=False)


def _detail_stub_service(acquisitions: list[dict[str, Any]], *, dataset_id: str = "the-hollow-throne") -> Any:
    entity = {
        "entity_id": "er:weapon:3120000",
        "entity_type": "weapon",
        "subcategory": "greatsword",
        "name_zh": "风暴王剑",
        "name_en": "Storm King Sword",
        "is_dlc": False,
        "description": "测试武器。",
    }

    class _StubRepo:
        build_id = "p5-batch-a-detail"
        public_only = False

        def get_entity(self, eid: str) -> dict[str, Any] | None:
            return entity if eid == entity["entity_id"] else None

        def iter_aliases(self, eid: str) -> list[dict[str, Any]]:
            return []

        def aliases_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def facts_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def stats_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def acquisitions_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return acquisitions if eid == entity["entity_id"] else []

        def relations_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def enrichments_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def detail_records_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def skill_bindings_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def weapon_skill_relations_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def drops_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def recipes_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def chunks_for_entity(self, eid: str, **kwargs: Any) -> list[dict[str, Any]]:
            return []

    repo = _StubRepo()
    svc = SimpleNamespace(
        repository=repo,
        profile=SimpleNamespace(value="local-full"),
        serving_dataset_id=dataset_id,
        quest_enabled=False,
        get_entity=lambda eid: SimpleNamespace(
            model_dump=lambda mode="python": {
                "build_id": repo.build_id,
                "status": "found" if eid == entity["entity_id"] else "unknown_entity",
                "entity": entity if eid == entity["entity_id"] else None,
                "aliases": [],
                "facts": [],
                "stats": [],
                "acquisitions": acquisitions if eid == entity["entity_id"] else [],
                "evidence": [],
                "relations": [],
                "related_entities": [],
            }
        ),
    )
    return svc


def test_vanilla_catalog_search_and_ssr_isolate_mod_diff() -> None:
    cat = _stub_catalog()
    search_calls: list[Any] = []

    class _FakeFacade:
        build_id = "p1-test-batch-a"
        profile = "local-full"
        search_service = None
        answer_runtime = None

        def search(self, request: Any) -> Any:
            search_calls.append(request)
            from elden_rag.application.search_service import SearchResponse

            return SearchResponse(
                build_id=self.build_id,
                status="ok",
                request={"query": request.query},
                query_plan={},
                total=0,
                group_totals={},
                groups=[],
                weak_total=0,
                weak_results=[],
            )

    app = create_app(facade=_FakeFacade(), dataset_id="eldenring", mcp_enabled=False, ui_enabled=False)
    app.state.catalog_service = cat
    # Re-bind routes? create_app captures local catalog_service variable, so test with real app via ReadOnlyRepository below,
    # and also verify SSR route which reads app.state.catalog_service directly.
    from elden_rag.interfaces.seo_pages import install_seo_routes

    install_seo_routes(app, dataset_id="eldenring")
    with TestClient(app) as client:
        ssr_all = client.get("/entries/")
        ssr_filtered = client.get("/entries/?mod_diff=modified")
        assert ssr_all.status_code == 200
        assert ssr_filtered.status_code == 200
        assert "长剑" in ssr_filtered.text
        assert "打刀" in ssr_filtered.text
        assert "mod_diff=" not in ssr_filtered.text
        # SSR list badge must show localized type "武器" rather than falling back to "词条"
        assert '<span class="badge">武器</span>' in ssr_all.text
    cat.close()


def test_tht_ssr_catalog_includes_mod_diff_shortcut() -> None:
    cat = _stub_catalog()
    app = create_app(dataset_id="the-hollow-throne", mcp_enabled=False, ui_enabled=False)
    app.state.catalog_service = cat
    from elden_rag.interfaces.seo_pages import install_seo_routes

    install_seo_routes(app, dataset_id="the-hollow-throne")
    with TestClient(app) as client:
        resp = client.get("/entries/")
        assert resp.status_code == 200
        assert "mod_diff=changed" in resp.text
        assert '<span class="badge">武器</span>' in resp.text
    cat.close()


def test_vanilla_api_catalog_and_search_strip_mod_diff_using_prepared_v029() -> None:
    vanilla_rag = Path("artifacts/rag/v029/pair/eldenring/rag")
    vanilla_det = Path("artifacts/rag/v029/pair/eldenring/detail")
    if not (vanilla_rag / "current-manifest.json").is_file() or not (vanilla_det / "current-manifest.json").is_file():
        return

    # Batch D upgraded catalog projection to v2; legacy v1 prepared catalog must safely rebuild in memory instead of reusing stale schema.
    from elden_rag.application.catalog import CatalogQuery, _PROJECTION_VERSION

    assert _PROJECTION_VERSION >= 2
    tht_det = Path("artifacts/rag/v031-overlay-r2/release-ov1/detail")
    if (tht_det / "current-manifest.json").is_file():
        with DetailReadOnlyRepository.open_current(tht_det) as tht_det_repo:
            tht_cat = CatalogService(tht_det_repo, use_prepared=True)
            assert tht_cat.browse(CatalogQuery(limit=1))["total"] > 0
            tht_cat.close()

    with (
        ReadOnlyRepository.open_current(vanilla_rag) as rag_repo,
        DetailReadOnlyRepository.open_current(vanilla_det) as det_repo,
    ):
        svc = SearchService(rag_repo)
        det_svc = SearchService(det_repo, defer_retrieval=True)
        facade = KnowledgeFacade(
            svc,
            entry_detail_service=EntryDetailService(det_svc),
        )
        app = create_app(
            svc,
            output_root=vanilla_rag,
            detail_output_root=vanilla_det,
            config_path=Path("config/rag/local-full.toml"),
            project_root=Path("."),
            dataset_id="eldenring",
            mcp_enabled=False,
            ui_enabled=False,
            ui_default_entry=False,
        )
        try:
            assert app.state.catalog_service is not None
            with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
                cat_all = client.post("/v1/catalog", json={"limit": 5}).json()
                cat_mod = client.post("/v1/catalog", json={"mod_diff": "modified", "limit": 5}).json()
                assert cat_mod["total"] == cat_all["total"] == 3951
                assert "mod_diff" not in cat_all["facets"]
                assert "mod_diff" not in cat_mod["facets"]
                assert all("mod_diff" not in item for item in cat_all["items"])
                assert all("mod_diff" not in item for item in cat_mod["items"])

                search_all = client.post("/v1/search", json={"query": "名刀月隐"}).json()
                search_mod = client.post(
                    "/v1/search",
                    json={"query": "名刀月隐", "catalog_filters": {"mod_diff": "added"}},
                ).json()
                assert search_mod["total"] == search_all["total"]
                assert search_mod["total"] > 0
                assert "mod_diff" not in (search_mod["request"].get("catalog_filters") or {})
                for group in search_mod["groups"]:
                    for row in group["results"]:
                        assert row.get("mod_diff") is None

                # Vanilla detail still preserves reverse comparison section
                detail = client.get("/v1/entries/er:weapon:9020000/detail").json()
                assert detail["status"] == "found"
        finally:
            if app.state.catalog_service is not None:
                app.state.catalog_service.close()
            if app.state.detail_projection_service is not None:
                app.state.detail_projection_service.close()
            facade.search_service.close()


def test_public_acquisition_projection_filters_technical_placeholders_and_keeps_crafting() -> None:
    acquisitions = [
        {
            "acquisition_id": "tht:map_lot:20370:1",
            "acquisition_type": "map_lot",
            "region": None,
            "location": None,
            "requirements": [
                {
                    "evidence_id": "ItemLotParam_map:20370:slot1",
                    "output_quantity": 1,
                    "summary_zh": "地图掉落表 ItemLotParam_map#20370 槽位 1（数量 1）",
                }
            ],
            "prerequisites": None,
            "source_refs": [],
        },
        {
            "acquisition_id": "tht:shop:101925",
            "acquisition_type": "merchant",
            "region": None,
            "location": None,
            "requirements": [
                {
                    "currency": "runes",
                    "evidence_id": "ShopLineupParam:101925:value",
                    "output_quantity": 1,
                    "quantity": 3000,
                    "summary_zh": "标价 3000 (runes)",
                }
            ],
            "prerequisites": [
                {
                    "evidence_id": "ShopLineupParam:101925:eventFlag_forRelease",
                    "summary_zh": "解锁事件旗标 65820",
                }
            ],
            "source_refs": [],
        },
        {
            "acquisition_id": "tht:craft:9001",
            "acquisition_type": "crafting",
            "region": None,
            "location": None,
            "requirements": [{"summary_zh": "需罗亚果实 ×2"}],
            "prerequisites": None,
            "source_refs": [],
        },
    ]
    detail_svc = EntryDetailService(_detail_stub_service(acquisitions))
    from elden_rag.domain.entry_detail import EntryDetailRequest

    resp = detail_svc.get_entry_detail(EntryDetailRequest(entity_id="er:weapon:3120000"))
    acq_sec = next(s for s in resp.sections if s.kind == "acquisition")
    dumped = json.dumps(acq_sec.model_dump(mode="json"), ensure_ascii=False)
    assert "ItemLotParam_map" not in dumped
    assert "解锁事件旗标" not in dumped
    assert "ShopLineupParam" not in dumped
    # Merchant readable price and location-less crafting recipe must both remain;
    # unactionable map_lot without location/actor/condition is omitted from public records
    records = acq_sec.data.model_dump(mode="json")["records"]
    types = [r["acquisition_type"] for r in records]
    assert "merchant" in types
    assert "crafting" in types
    assert "map_lot" not in types
    assert "3000 卢恩" in dumped

    # SSR rendering must also filter technical placeholders, keep readable prices, and omit unknown place placeholders
    from elden_rag.interfaces.seo_pages import _render_acquisition_section

    ssr_zh = _render_acquisition_section(acq_sec.data.model_dump(mode="json"), lang="zh")
    ssr_en = _render_acquisition_section(acq_sec.data.model_dump(mode="json"), lang="en")
    assert "ItemLotParam_map" not in ssr_zh
    assert "解锁事件旗标" not in ssr_zh
    assert "3000 卢恩" in ssr_zh
    assert "地点待核实" not in ssr_zh
    assert "罗亚果实" in ssr_zh
    assert "Location pending verification" not in ssr_en
    assert "3000 Runes" in ssr_en
