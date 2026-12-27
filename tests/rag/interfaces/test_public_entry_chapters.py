"""Exercise the complete HTML and its derivative metadata after withdrawing a fact."""
from __future__ import annotations

from copy import deepcopy
from html import unescape
import json
import re
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.application.entry_chapters import compose_entry
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.interfaces.seo_pages import _render_entry_html, install_seo_routes
from elden_rag.interfaces.seo_urls import PublicCatalog, mounted_catalogs


_ID = "er:weapon:42"
_MOD = "convergence"
_CATALOGS = (PublicCatalog("eldenring"), PublicCatalog(_MOD))
_ZH = "仅供此条的中文说明。"
_EN = "This blade's English description."
_STALE = "WITHDRAWN-DESCRIPTION"


def _section(kind, **data):
    return {
        "kind": kind, "availability": "available", "context": {"context": "shared"},
        "source_refs": [{"source_id": "review-" + kind}], "data": data,
    }


def _detail():
    overview = _section("overview", description=_ZH)
    evidence = _section("evidence", items=[{
        "evidence_id": "en-proof", "evidence_type": "chunk", "evidence_kind": "物品说明",
        "owner_entity_id": _ID, "language": "en", "text": "Test Blade\n\n" + _EN,
        "source_refs": [{"source_id": "review-evidence"}],
    }])
    return EntryDetail.model_validate({
        "profile": "local-full", "build_id": "private-build",
        "entry": {"entity_id": _ID, "entity_type": "weapon", "subcategory": "sword", "detail_kind": "weapon",
                  "name_zh": "测试剑", "name_en": "Test Blade", "description": _STALE},
        "sections": [overview, evidence], "links": {"self": "/example", "legacy_entity": "/legacy"},
    }).model_dump(mode="json")


def _page(detail, lang="zh", catalogs=_CATALOGS):
    return _render_entry_html(
        detail_dict=detail, dataset_id=_MOD, lang=lang, catalogs=catalogs, base_url="https://example.test",
    )


def _metadata(page):
    schema = page.split('<script type="application/ld+json">')[1].split("</script>")[0]
    article = json.loads(schema)["@graph"][0]
    descriptions = re.findall(r'<meta (?:name|property)="(?:og:|twitter:)?description" content="([^"]*)"', page)
    assert len(descriptions) == 3
    assert {unescape(text) for text in descriptions} == {article["description"]}
    return article


@pytest.mark.parametrize("lang,expected,other", [("zh", _ZH, _EN), ("en", _EN, _ZH)])
def test_only_the_current_sourced_description_reaches_body_and_all_metadata(lang, expected, other):
    detail = _detail()
    before = deepcopy(detail)
    reading = compose_entry(detail, dataset_id=_MOD, lang=lang, guide=False)
    assert [chapter.section_id for chapter in reading.chapters] == ["section-overview"]
    assert reading.description == reading.summary == expected
    page = _page(detail, lang)
    assert page.count('id="section-overview"') == 1
    assert expected in unescape(page.split("<main")[1]) and expected in _metadata(page)["description"]
    assert all(text not in unescape(page) for text in (other, _STALE, "review-overview", "private-build"))
    assert detail == before


@pytest.mark.parametrize("change", [
    {"availability": None}, {"availability": "no_data"}, {"availability": "restricted_by_profile"},
    {"visibility": "local_only"}, {"data": None}, {"withdrawn": True},
    {"source_refs": []}, {"source_refs": [{}]}, {"source_refs": [{"source_id": "build:private"}]},
    {"source_refs": [{"source_id": "local_regulation"}]},
    {"source_refs": [{"source_id": "er_archipelago_locations"}]},
    {"source_refs": [{"source_id": "proof", "revoked": True}]},
    {"source_refs": [{"source_id": "proof", "usage_restrictions": "仅限用户个人学习和本地 RAG。"}]},
    {"source_refs": [{"source_id": "proof", "usage_restrictions": "local-only"}]},
    {"source_refs": [{"source_id": "proof", "visibility": "local_only"}]},
    {"source_refs": [{"source_id": "proof", "reviewed": False, "uses": ["display"]}]},
    {"source_refs": [{"source_id": "proof", "reviewed": True, "uses": ["local"]}]},
])
def test_unavailable_overview_cannot_fall_back_to_identity_or_foreign_chapters(change):
    detail = _detail()
    detail["sections"][0].update(change)
    detail["sections"].append(_section("biography", summary="BIOGRAPHY-LEAK"))
    for lang in ("zh", "en"):
        page = _page(detail, lang)
        assert not compose_entry(detail, dataset_id=_MOD, lang=lang, guide=False).summary
        assert all(text not in unescape(page) for text in (_ZH, _EN, _STALE, "BIOGRAPHY-LEAK", "section-overview"))
        _metadata(page)


@pytest.mark.parametrize("change", [
    {"language": "unknown"}, {"owner_entity_id": None}, {"owner_entity_id": "er:weapon:99"},
    {"visibility": "local_only"}, {"source_refs": []}, {"source_refs": [{"source_id": "other"}]},
    {"evidence_kind": "获取记录"}, {"evidence_kind": "对话片段"},
])
def test_english_evidence_must_describe_the_current_entry_and_own_the_source(change):
    detail = _detail()
    detail["sections"][1]["data"]["items"][0].update(change)
    page = _page(detail, "en")
    assert all(text not in unescape(page) for text in (_EN, _ZH, _STALE, "section-overview"))
    assert _ZH in _metadata(_page(detail))["description"]


def _diff():
    return _section(
        "dataset_diff", dataset_id=_MOD, status="modified", paired_dataset_id="eldenring",
        paired_entity_id="er:weapon:77777", paired_name_zh="对应剑", paired_name_en="Paired Blade",
        diff_items=[
            {"field": "weight", "vanilla_value": 3, "mod_value": 4},
            {"field": "attackBasePhysics", "vanilla_value": 81234, "mod_value": 91234, "visibility": "local_only"},
            {"field": "description", "vanilla_value": "old text", "mod_value": _STALE},
        ],
    )


def test_diff_body_counts_and_links_share_the_same_filtered_rows_and_mounted_targets():
    detail = _detail()
    detail["sections"].append(_diff())
    page = _page(detail)
    assert "与原版差异对照 · 1 项改动" in page and "含 1 项跨版本差异对照" in _metadata(page)["description"]
    assert "对应剑" in page and "77777" in page
    assert "91234" not in page and "81234" not in page and _STALE not in page
    unmounted = _page(detail, catalogs=(PublicCatalog(_MOD),))
    assert "77777" not in unmounted and "对应剑" not in unmounted
    for change in ("restricted", "foreign", "rows"):
        diff = _diff()
        if change == "restricted":
            diff["availability"] = "restricted"
        elif change == "foreign":
            diff["data"]["dataset_id"] = "the-hollow-throne"
        else:
            diff["data"]["diff_items"][0]["withdrawn"] = True
        detail["sections"][-1] = diff
        assert _page(detail) == _page(_detail())


def test_stat_chapter_keeps_exact_shared_values_and_never_switches_configuration_after_withdrawal():
    detail = _detail()
    stats = _section("weapon", stats=[
        {"projection_version": "p10-equipment-v1", "attack_power": {"physical": 0, "fire": None},
         "damage_types": {"physical": 87543}, "scaling_coefficients": {"faith": 0.0145, "strength": 1.23},
         "scaling": {"faith": 9.876}, "not_applicable_fields": ["scaling_coefficients.strength"]},
        {"weight": 56789, "upgrade_level": 25},
    ])
    detail["sections"].extend([_diff(), stats, _section("skill", records=[]), _section("weapon_matrix", text="LOCAL")])
    page = _page(detail)
    assert page.index('id="section-weapon"') < page.index('id="section-overview"') < page.index('id="section-dataset-diff"')
    assert "<td>0.0145</td>" in page and "<td>0</td>" in page
    assert all(value not in page for value in ("LOCAL", "87543", "9.876", "1.23", "section-skill", "56789"))
    detail["sections"].reverse()
    assert _page(detail) == page
    stats["data"]["stats"][0]["withdrawn"] = True
    assert 'id="section-weapon"' not in _page(detail) and "56789" not in _page(detail)


def test_removed_condition_hides_its_route_and_never_changes_another_chapter_or_creates_a_jump():
    detail = _detail()
    route = _section("acquisition", records=[{
        "acquisition_type": "merchant", "region": "Test Mountain", "location": "Demo Hamlet",
        "requirements": [{"summary_en": "Ask the merchant", "summary_zh": "先询问商人"}],
    }])
    detail["sections"].extend([route, _section("skill", records=[
        {"entity_id": "er:skill:42", "name_zh": "示例", "name_en": "Example skill", "description": "仅有中文战技"},
        {"entity_id": "er:skill:43", "name_en": "Hidden skill", "source_refs": [{"source_id": "private",
          "visibility": "local_only"}]},
    ])])
    page = _page(detail, "en")
    assert "Ask the merchant" in page and "Demo Hamlet" in page and "Example skill" in page
    assert "Hidden skill" not in page and "仅有中文战技" not in page
    assert page.count("?lang=en#section-acquisition") == 1
    route["data"]["records"][0]["requirements"][0]["visibility"] = "local_only"
    after = _page(detail, "en")
    assert "section-acquisition" not in after and "Demo Hamlet" not in after and "Ask the merchant" not in after
    assert "Example skill" in after and _EN in _metadata(after)["description"]


def test_repeated_or_empty_overview_does_not_restore_identity_text_or_an_old_chapter():
    detail = _detail()
    detail["sections"].append(dict(detail["sections"][0], availability="restricted"))
    for lang in ("zh", "en"):
        assert "section-overview" not in _page(detail, lang)
    detail["sections"].pop()
    detail["sections"][0]["data"]["description"] = None
    assert _STALE not in _page(detail) and "section-overview" not in _page(detail)


def test_in_process_route_revalidates_and_removes_a_withdrawn_entry_and_unbound_image():
    detail = _detail()
    detail["image"] = {"detail": {"url": "/unregistered.webp"}}
    app = FastAPI()
    app.state.knowledge_facade = SimpleNamespace(
        get_entry_detail=lambda request: SimpleNamespace(model_dump=lambda **kwargs: deepcopy(detail)),
    )
    install_seo_routes(app, dataset_id=_MOD)
    with TestClient(app) as client:
        first = client.get("/entries/" + _ID)
        assert first.status_code == 200 and "must-revalidate" in first.headers["cache-control"]
        assert _ZH in first.text and "unregistered.webp" not in first.text
        detail["entry"]["availability"] = "restricted"
        withdrawn = client.get("/entries/" + _ID)
        assert withdrawn.status_code == 404 and "noindex" in withdrawn.text
        assert "测试剑" not in withdrawn.text and _ZH not in withdrawn.text


def _catalog_site(rows, *, total=None, detail=True):
    site = FastAPI()
    site.state.catalog_service = SimpleNamespace(
        build_id="demo", member_ids={row["id"]: (row["id"],) for row in rows},
        article_names_en={row["id"]: row["name"] for row in rows},
        browse=lambda query: {"items": rows, "total": len(rows) if total is None else total},
    )
    reads = []

    def read(request):
        reads.append(request.entity_id)
        result = _detail()
        result["entry"]["entity_id"] = request.entity_id
        return SimpleNamespace(model_dump=lambda **kwargs: result)

    site.state.knowledge_facade = SimpleNamespace(get_entry_detail=read) if detail else None
    install_seo_routes(site, dataset_id="eldenring")
    site.state.public_catalogs = mounted_catalogs(site)
    return site, reads


@pytest.mark.parametrize("withdrawal", [
    {"withdrawn": True}, {"visibility": "local_only"}, {"availability": "restricted"},
    {"publicly_releasable": False}, {"source_refs": [{"source_id": "private", "revoked": True}]},
])
def test_restricted_directory_rows_never_survive_in_links_labels_or_structured_counts(withdrawal):
    rows = [{"id": _ID, "type": "weapon", "name": "Visible blade"},
            {"id": "er:weapon:81275", "type": "weapon", "name": _STALE, **withdrawal}]
    site, reads = _catalog_site(rows)
    with TestClient(site) as client:
        for suffix in ("", "?lang=en"):
            page = client.get("/entries/" + suffix)
            assert "must-revalidate" in page.headers["cache-control"]
            assert "Visible blade" in page.text and _STALE not in page.text and "81275" not in page.text
            assert '"numberOfItems":1' in page.text
        site.state.catalog_service.browse = lambda query: {"items": rows, "total": 81275}
        partial = client.get("/entries/").text
        assert _STALE not in partial and "81275" not in partial and '"numberOfItems"' not in partial
        assert not reads


def test_live_catalog_removal_invalidates_cached_sitemap_directory_and_direct_entry_without_reading_details():
    rows = [{"id": _ID, "type": "weapon", "name": "Visible blade"}]
    site, reads = _catalog_site(rows)
    path = "/entries/er%3Aweapon%3A42"
    with TestClient(site) as client:
        assert path in client.get("/sitemap.xml").text
        assert path in client.get("/entries/").text
        assert client.get(path).status_code == 200
        site.state.catalog_service.member_ids.clear()
        assert path not in client.get("/sitemap.xml").text
        directory = client.get("/entries/").text
        assert path not in directory and "Visible blade" not in directory and '"numberOfItems":0' in directory
        withdrawn = client.get(path)
        assert withdrawn.status_code == 404 and "noindex" in withdrawn.text and _ZH not in withdrawn.text
        assert reads == [_ID]


def test_directory_without_detail_keeps_visible_names_but_creates_no_unreachable_url():
    site, reads = _catalog_site([{"id": _ID, "type": "weapon", "name": "Visible blade"}], detail=False)
    with TestClient(site) as client:
        directory = client.get("/entries/").text
        assert "Visible blade" in directory and '"numberOfItems":1' in directory
        assert "er%3Aweapon%3A42" not in directory and "er%3Aweapon%3A42" not in client.get("/sitemap.xml").text
        assert not reads


def test_same_and_other_catalog_targets_are_rechecked_even_if_a_registration_object_is_reused():
    base, _ = _catalog_site([{"id": "er:weapon:77777", "type": "weapon", "name": "Paired Blade"}])
    mod, _ = _catalog_site([{"id": _ID, "type": "weapon", "name": "Current"},
                            {"id": "er:skill:32", "type": "skill", "name": "Other skill"}])
    base.state.dataset_apps = {_MOD: mod}
    catalogs = mounted_catalogs(base)
    detail = _detail()
    detail["sections"].extend([_diff(), _section("skill", records=[
        {"entity_id": "er:skill:32", "name_zh": "关联技能", "description": "技能原文"},
    ])])
    page = _page(detail, catalogs=catalogs)
    assert "77777" in page and "技能原文" in page
    base.state.catalog_service.member_ids.clear()
    mod.state.catalog_service.member_ids.pop("er:skill:32")
    page = _page(detail, catalogs=catalogs)
    assert "77777" not in page and "对应剑" not in page and "section-skill" not in page
    assert "技能原文" not in page and _ZH in page
