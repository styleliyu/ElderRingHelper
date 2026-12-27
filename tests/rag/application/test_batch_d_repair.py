"""Batch D tests: canonical NPC classification, zero-error dynamic facets, thread-local concurrency, and search facets."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.search_service import ResultGroup, ResultView, SearchResponse
from elden_rag.interfaces.api import create_app


class _RichCatalogRepo:
    build_id = "p5-batch-d"
    public_only = False

    def __init__(self, tmp_path=None) -> None:
        if tmp_path is not None:
            self.database_path = tmp_path / "detail.sqlite3"
            self.manifest = {"database_sha256": "batch-d-sha"}

    def iter_entities(self):
        return iter([
            {"entity_id": "w1", "name_zh": "尸山血海", "entity_type": "weapon", "is_dlc": False},
            {"entity_id": "w2", "name_zh": "霜血刀", "entity_type": "weapon", "is_dlc": True},
            {"entity_id": "w3", "name_zh": "纯直剑", "entity_type": "weapon", "is_dlc": False},
            # Multi-type primary entry (character + boss)
            {"entity_id": "c1", "name_zh": "玛莲妮亚", "entity_type": "character", "identity_id": "malenia", "identity_primary": True, "is_dlc": False},
            {"entity_id": "b1", "name_zh": "玛莲妮亚", "entity_type": "boss", "identity_id": "malenia", "identity_primary": False, "is_dlc": False},
            # Unverified NPC (no review/faction/drop) -> must map to other_npc (NOT boss!)
            {"entity_id": "npc1", "name_zh": "无名流民", "entity_type": "npc", "subcategory": "npc", "is_dlc": False},
            # Reviewed boss NPC -> boss
            {"entity_id": "npc2", "name_zh": "审核首领", "entity_type": "npc", "subcategory": "npc", "is_dlc": False},
            # Faction NPC -> character
            {"entity_id": "npc3", "name_zh": "卡利亚学者", "entity_type": "npc", "subcategory": "npc", "is_dlc": False},
            # Subcategory creature NPC -> creature
            {"entity_id": "npc4", "name_zh": "荒原狼", "entity_type": "npc", "subcategory": "creature", "is_dlc": False},
        ])

    def character_directory_reviews(self):
        return {
            "npc2": {"classification": "boss"},
        }

    def iter_character_factions(self):
        yield {"entity_id": "c1", "faction_id": "haligtree", "label": "圣树"}
        yield {"entity_id": "npc3", "faction_id": "carian", "label": "卡利亚王室"}

    def iter_acquisitions(self):
        # w1: Limgrave via merchant, Caelid via chest
        yield {"entity_id": "w1", "region": "Limgrave", "acquisition_type": "merchant"}
        yield {"entity_id": "w1", "region": "Caelid", "acquisition_type": "chest"}
        # w2: Caelid via merchant
        yield {"entity_id": "w2", "region": "Caelid", "acquisition_type": "merchant"}
        # w3: Limgrave via enemy_drop
        yield {"entity_id": "w3", "region": "Limgrave", "acquisition_type": "enemy_drop"}

    def iter_detail_records(self):
        rows = [
            ("w1", 13, {"bleed": 50}, 6.5),
            ("w2", 13, {"bleed": 40, "frost": 60}, 7.0),
            ("w3", 3, {}, 3.5),
        ]
        for eid, wtype, effects, weight in rows:
            yield {
                "entity_id": eid,
                "detail_kind": "weapon",
                "context": "shared",
                "base": {"categories": {"weapon_type": wtype}, "weight": weight},
                "computed": {
                    "equipment": {
                        "rows": [
                            {"affinity": "standard", "upgrade_level": 0, "status_buildup": effects, "weight": weight},
                        ]
                    }
                },
            }

    def iter_catalog_mod_diff(self):
        yield ("w1", "modified")
        yield ("w2", "added")
        yield ("w3", "unchanged")


def test_canonical_npc_classification_and_legacy_npc_link_compatibility() -> None:
    svc = CatalogService(_RichCatalogRepo(), use_prepared=False)
    try:
        full = svc.browse(CatalogQuery())
        by_id = {it["id"]: it for it in full["items"]}

        # Unverified NPC becomes other_npc, never guessed as boss
        assert by_id["npc1"]["type"] == "other_npc"
        assert by_id["npc1"]["types"] == ["other_npc"]
        assert by_id["npc2"]["type"] == "boss"
        assert by_id["npc3"]["type"] == "character"
        assert by_id["npc4"]["type"] == "creature"
        # Multi-type primary entry keeps both boss and character
        assert by_id["c1"]["types"] == ["boss", "character"]

        # Types facet counts from facet table (not scalar entity.type): boss has both c1 and npc2 = 2
        type_counts = {o["value"]: o["count"] for o in full["facets"]["types"]}
        assert type_counts["boss"] == 2
        assert type_counts["character"] == 2
        assert type_counts["other_npc"] == 1
        assert type_counts["creature"] == 1

        # Legacy ?type=npc link still matches all original raw_type='npc' rows
        legacy_npc = svc.browse(CatalogQuery(types=["npc"]))
        assert {it["id"] for it in legacy_npc["items"]} == {"npc1", "npc2", "npc3", "npc4"}
    finally:
        svc.close()


def test_dynamic_facet_counts_match_independent_filtered_totals_with_zero_error() -> None:
    svc = CatalogService(_RichCatalogRepo(), use_prepared=False)
    try:
        # 1. Single & multi-select OR + same-route acquisition constraint
        # Select acquisition_types=['merchant']: w1(Limgrave) and w2(Caelid) match; w3(Limgrave enemy_drop) MUST NOT count in Limgrave!
        q_merch = CatalogQuery(types=["weapon"], acquisition_types=["merchant"])
        res_merch = svc.browse(q_merch)
        assert res_merch["total"] == 2
        reg_counts = {o["value"]: o["count"] for o in res_merch["facets"]["regions"]}
        assert reg_counts == {"Caelid": 1, "Limgrave": 1}
        for reg_val, cnt in reg_counts.items():
            indep = svc.browse(q_merch.model_copy(update={"regions": [reg_val]}))["total"]
            assert cnt == indep

        # 2. Same-route reverse check: select regions=['Caelid'] -> merchant=1 (w2), chest=1 (w1), enemy_drop hidden (0)
        q_caelid = CatalogQuery(types=["weapon"], regions=["Caelid"])
        res_caelid = svc.browse(q_caelid)
        method_counts = {o["value"]: o["count"] for o in res_caelid["facets"]["acquisition_types"]}
        assert method_counts == {"chest": 1, "merchant": 1}
        assert "enemy_drop" not in method_counts

        # 3. Effects ALL vs ANY
        q_eff_any = CatalogQuery(types=["weapon"], effects=["frost"], effect_match="any")
        res_any = svc.browse(q_eff_any)
        assert {o["value"]: o["count"] for o in res_any["facets"]["effects"]} == {"bleed": 2, "frost": 1}

        q_eff_all = CatalogQuery(types=["weapon"], effects=["bleed"], effect_match="all")
        res_all = svc.browse(q_eff_all)
        eff_all_counts = {o["value"]: o["count"] for o in res_all["facets"]["effects"]}
        assert eff_all_counts == {"bleed": 2, "frost": 1}
        for eff_val, cnt in eff_all_counts.items():
            indep = svc.browse(q_eff_all.model_copy(update={"effects": list(dict.fromkeys(["bleed", eff_val]))}))["total"]
            assert cnt == indep

        # 4. Selected zero-count option remains visible with count=0 for revocation; unselected zero hidden
        q_zero = CatalogQuery(types=["weapon"], scope="dlc", weapon_types=["3"])
        res_zero = svc.browse(q_zero)
        assert res_zero["total"] == 0
        wt_map = {o["value"]: o["count"] for o in res_zero["facets"]["weapon_types"]}
        assert wt_map["3"] == 0  # selected zero kept
        assert wt_map["13"] == 1  # sibling weapon_type available under scope=dlc

        # 5. Numeric condition dynamically shrinks facet counts
        q_num = CatalogQuery(types=["weapon"], numeric_conditions=[{"field": "weight", "operator": "lt", "value": 5}])
        res_num = svc.browse(q_num)
        assert res_num["total"] == 1
        assert {o["value"]: o["count"] for o in res_num["facets"]["weapon_types"]} == {"3": 1}
        assert res_num["facets"]["effects"] == []

        # 6. Cross-category union (weapon + character) with weapon effect filter
        q_cross = CatalogQuery(types=["weapon", "character"], effects=["frost"])
        res_cross = svc.browse(q_cross)
        assert res_cross["total"] == 3  # w2 + c1 + npc3
        # Types facet strips types: weapon=1 (frost), character=2 (unaffected by weapon effect)
        cross_types = {o["value"]: o["count"] for o in res_cross["facets"]["types"]}
        assert cross_types["weapon"] == 1
        assert cross_types["character"] == 2
    finally:
        svc.close()


def test_prepared_catalog_thread_local_concurrent_reads(tmp_path) -> None:
    repo = _RichCatalogRepo(tmp_path)
    builder = CatalogService(repo, use_prepared=False)
    builder.write_projection()
    builder.close()

    svc = CatalogService(repo, use_prepared=True)
    assert svc.prepared is True
    try:
        queries = [
            CatalogQuery(),
            CatalogQuery(types=["weapon"], regions=["Caelid"]),
            CatalogQuery(types=["weapon"], acquisition_types=["merchant"]),
            CatalogQuery(types=["weapon"], effects=["bleed"], effect_match="all"),
        ]

        def worker(idx: int) -> int:
            q = queries[idx % len(queries)]
            return svc.browse(q)["total"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(worker, range(80)))
        expected = [svc.browse(queries[i % len(queries)])["total"] for i in range(80)]
        assert results == expected
    finally:
        svc.close()


def test_search_dynamic_facets_exclude_weak_support_relaxed_refilter_cursor_skip_and_unavailable() -> None:
    cat_svc = CatalogService(_RichCatalogRepo(), use_prepared=False)
    calls: list[Any] = []

    def _make_resp(strong_ids: list[str], weak_ids: list[str], *, cursor: str | None = None) -> SearchResponse:
        resp = SearchResponse(
            build_id="p1-test",
            status="ok" if strong_ids else "no_results",
            request={"query": "血"},
            query_plan={},
            total=len(strong_ids),
            group_totals={"weapon": len(strong_ids)} if strong_ids else {},
            groups=[
                ResultGroup(
                    name="weapon",
                    total=len(strong_ids),
                    results=[
                        ResultView(
                            group_id=eid,
                            entity_id=eid,
                            entity_type="weapon",
                            display_name=eid,
                            score=1.0,
                            channels=["exact"],
                            matched_fields=["name_zh"],
                            reasons=[],
                            variants=[],
                            evidence=[],
                        )
                        for eid in strong_ids
                    ],
                )
            ] if strong_ids else [],
            weak_total=len(weak_ids),
            weak_results=[
                ResultView(
                    group_id=eid,
                    entity_id=eid,
                    entity_type="weapon",
                    display_name=eid,
                    score=0.2,
                    channels=["fuzzy"],
                    matched_fields=["name_zh"],
                    reasons=[],
                    variants=[],
                    evidence=[],
                )
                for eid in weak_ids
            ],
            next_cursor=cursor,
        )
        resp._strong_entity_ids = frozenset(strong_ids)
        return resp

    def fake_search(req: Any) -> SearchResponse:
        calls.append(req)
        # Strong hits for query "血" are w1 (base) and w2 (dlc); w3 is ONLY a weak suggestion!
        all_strong = ["w1", "w2"]
        if req.allowed_entity_ids is not None:
            strong = [eid for eid in all_strong if eid in req.allowed_entity_ids]
        else:
            strong = all_strong
        return _make_resp(strong, ["w3"], cursor="cur-next")

    facade = SimpleNamespace(
        search=fake_search,
        search_service=SimpleNamespace(repository=SimpleNamespace(build_id="p1-test")),
        answer_runtime=None,
        build_id="p1-test",
        profile="local-full",
    )
    app = create_app(
        facade=facade,
        ui_enabled=False,
        ui_default_entry=False,
        detail_enabled=False,
        mcp_enabled=False,
    )
    assert app.state.catalog_service is None
    client_unavail = TestClient(app)
    r_unavail = client_unavail.post("/v1/search", json={"query": "血"})
    assert r_unavail.status_code == 200
    assert r_unavail.json()["facet_scope"] == "unavailable"
    assert r_unavail.json()["facets"] is None
    app.state.catalog_service = cat_svc
    restored = client_unavail.post("/v1/search", json={"query": "血"})
    assert restored.status_code == 200 and restored.json()["facet_scope"] == "strong_matches"
    app.state.catalog_service = None
    assert client_unavail.post("/v1/search", json={"query": "血"}).json()["facets"] is None

    # Now wire via SearchService-like object carrying a ReadOnlyRepository subclass or mock repository
    from elden_rag.storage.repository import ReadOnlyRepository

    class _MockReadOnlyRepo(_RichCatalogRepo, ReadOnlyRepository):
        iter_catalog_entities = _RichCatalogRepo.iter_entities
        iter_retrieval_acquisitions = _RichCatalogRepo.iter_acquisitions
        iter_catalog_weapons = _RichCatalogRepo.iter_detail_records
        iter_alias_records = None
        iter_catalog_descriptions = None
        iter_catalog_geography = None
        iter_catalog_armor_slots = None
        iter_stats = None
        enrichments_for_entity = None
        aliases_for_entity = lambda self, eid: ()
        get_entity = lambda self, eid: None

        @property
        def manifest(self):
            return {"database_sha256": "x"}

        def entity_types_for_ids(self, entity_ids):
            return ("weapon",)

    mock_repo = _MockReadOnlyRepo()
    mock_svc = SimpleNamespace(repository=mock_repo, vector_retriever=None, profile="local-full")
    facade2 = SimpleNamespace(
        search=fake_search,
        search_service=mock_svc,
        answer_runtime=None,
        build_id="p1-test",
        profile="local-full",
    )
    app2 = create_app(
        service=mock_svc,
        facade=facade2,
        ui_enabled=False,
        ui_default_entry=False,
        detail_enabled=False,
        mcp_enabled=False,
    )
    client = TestClient(app2, base_url="http://127.0.0.1", client=("127.0.0.1", 3210))

    # 1. First page without filter: w1 & w2 counted; weak suggestion w3 (weapon_type=3) MUST be excluded!
    r1 = client.post("/v1/search", json={"query": "血"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["facet_scope"] == "strong_matches"
    assert {o["value"]: o["count"] for o in d1["facets"]["weapon_types"]} == {"13": 2}
    assert "mod_diff" not in d1["facets"]  # vanilla isolation preserved

    # 2. Filtered search (regions=['Limgrave'] -> only w1 strong): relaxed re-query keeps Caelid=2 (w1+w2) & Limgrave=1 (w1)!
    r2 = client.post("/v1/search", json={"query": "血", "catalog_filters": {"regions": ["Limgrave"]}})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["facet_scope"] == "strong_matches"
    assert {o["value"]: o["count"] for o in d2["facets"]["regions"]} == {"Caelid": 2, "Limgrave": 1}
    localized = client.post("/v1/search", json={"query": "血", "catalog_filters": {"regions": ["宁姆格福"]}})
    assert localized.status_code == 200
    assert localized.json()["request"]["catalog_filters"] == {"regions": ["Limgrave"]}
    assert localized.json()["groups"] == d2["groups"]
    assert localized.json()["facets"] == d2["facets"]
    for endpoint in ("/v1/catalog", "/v1/visual-search", "/v1/icon-search"):
        if endpoint == "/v1/visual-search":
            app2.state.visual_search = SimpleNamespace(search=lambda query, allowed, limit: sorted(allowed))
            payload = {"query": "金色"}
        elif endpoint == "/v1/icon-search":
            app2.state.icon_search = SimpleNamespace(
                search=lambda entity_id, allowed, limit, **kwargs: sorted(allowed),
            )
            payload = {"entity_id": "w1"}
        else:
            payload = {}
        en = client.post(endpoint, json={**payload, "regions": ["Limgrave"]})
        zh = client.post(endpoint, json={**payload, "regions": ["宁姆格福"]})
        assert en.status_code == zh.status_code == 200
        assert en.json() == zh.json()
        assert client.post(endpoint, json={**payload, "regions": ["unknown-region"]}).status_code == 422
    assert client.post("/v1/search", json={"query": "血", "catalog_filters": {"regions": ["未知地区"]}}).status_code == 422

    # 3. Subsequent page (with cursor): include_facets defaults to False -> facets=None, facet_scope=None
    r3 = client.post("/v1/search", json={"query": "血", "cursor": "cur-next"})
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["facets"] is None
    assert d3["facet_scope"] is None

    app2.state.catalog_service.close()
    cat_svc.close()
