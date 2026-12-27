"""Natural numeric conditions against a mounted, offline reviewed guide."""
from __future__ import annotations

from contextlib import ExitStack
import json

from fastapi.testclient import TestClient
import pytest

from elden_rag.evaluation.build.mod_guide import build_guide
from test_mod_guide import _entry, _save
from test_mod_items_api import CONFIG, EDITION, ROOT, _router, _write

pytestmark = pytest.mark.synthetic_contract
DATASET = "reforged-guide"
PREFIX = f"/datasets/{DATASET}/v1"


def _fact(label, english, value, translation=None):
    return dict(label_zh=label, label_en=english, value_zh=str(value),
                value_en=str(translation if translation is not None else value))


@pytest.fixture(scope="module")
def atlas(tmp_path_factory):
    base = tmp_path_factory.mktemp("guide-numeric")
    rows, cards = [], {}

    def add(kind, slug, zh, en, weight=None, strength=None, *, types=(), fp=None, slot=()):
        row = _entry(kind=kind, slug=slug, zh=zh, en=en, aliases=[])
        rows.append(row)
        facts = []
        if weight is not None:
            facts.append(_fact("重量", "Weight", weight))
        if strength is not None:
            facts.append(_fact("能力需求", "Requirements", f"力气 {strength}", f"Str {strength}"))
        if types:
            facts.append(_fact("武器类型", "Armament type", *types))
        if fp is not None:
            facts.append(_fact("消耗 FP", "FP cost", fp))
        if slot:
            facts.append(_fact("装备部位", "Slot", *slot))
        if slug == "unknown":
            facts.append(_fact("重量", "Weight", 0, 1))
        cards[f"er:{kind}:{DATASET}-{slug}"] = dict(
            summary_zh=row["summary_zh"], summary_en=row["summary_en"], sources=row["sources"], facts=facts,
        )

    blade, mace = ("直剑", "Straight Sword"), ("锤", "Hammer")
    add("weapon", "tide", "水纹直剑", "Ripple Blade", 4.5, 20, types=blade)
    add("weapon", "fire", "熔岩直剑", "Magma Blade", 6, 10, types=blade)
    add("weapon", "stone", "黑曜锤", "Obsidian Hammer", 2, 27, types=mace)
    add("weapon", "mist", "雾纹直剑", "Mist Blade", 2.5, types=blade)
    add("weapon", "shell", "空壳锤", "Hollow Hammer", strength=18, types=mace)
    add("talisman", "feather", "轻羽护符", "Feather Charm", 0.8)
    add("talisman", "sand", "青砂护符", "Sand Charm", 5)
    add("talisman", "unknown", "古老护符", "Ancient Charm")
    add("incantation", "mend", "修补祷告", "Mend", fp=4)
    add("incantation", "heal", "圣泉祷告", "Sacred Spring", fp=9)
    add("armor", "veil", "星纱面罩", "Star Veil", 0, slot=("头部", "Head"))
    add("armor", "gloves", "帆布手套", "Sail Gloves", 1, slot=("手部", "Arms"))
    source = _save(base / "source", rows, dataset=DATASET)
    package = base / "package"
    report = build_guide(source, package)
    manifest = base / "mod-items.json"
    digest = _write(manifest, dict(
        format="mod-items-v1", dataset=DATASET, edition=EDITION, images_sha256=None, items=cards,
        rag_build_id=report["rag_build_id"], detail_build_id=report["detail_build_id"],
    ))
    entry = dict(
        id=DATASET, version=EDITION, label="试验岛", publication=json.loads((package / "publication.json").read_bytes()),
        config_path=str(CONFIG / "local-full.toml"), project_root=str(ROOT), data_root=str(package),
        rag_root=str(package / "rag"), detail_root=str(package / "detail"),
        feedback_root=str(base / "feedback"), hybrid_config_path=str(base / "offline.toml"),
        vector_manifest_path="unused", runtime_manifest_path="unused", require_hybrid=False,
        rag_build_id=report["rag_build_id"], detail_build_id=report["detail_build_id"],
        mod_items_manifest=str(manifest), mod_items_sha256=digest,
    )
    with pytest.MonkeyPatch.context() as environment:
        environment.delenv("ELDEN_RAG_COMPARISON_ROOT", raising=False)
        app = _router(base, [entry])
    with ExitStack() as stack:
        child = app.state.dataset_apps[DATASET]
        for name in ("search_service", "detail_projection_service", "catalog_service"):
            stack.callback(getattr(child.state, name).close)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            yield client


def _query(client, query, *, view="full", **options):
    response = client.post(PREFIX + "/search", params={"view": view},
                           json=dict(query=query, include_facets=False, **options))
    assert response.status_code == 200, response.text[:350]
    return response.json()


def _slugs(data):
    return {row["entity_id"].split(DATASET + "-")[-1] for group in data["groups"] for row in group["results"]}


@pytest.mark.parametrize(("query", "expected"), [
    ("重量低于 5 的护符", {"feather"}),
    ("力气需求不超过 20 的武器", {"tide", "fire", "shell"}),
    ("力气二十以下的武器", {"tide", "fire", "shell"}),
    ("力量需求不超过二十且重量低于五的武器", {"tide"}),
    ("重量低于5或力气需求不超过10的武器", {"tide", "fire", "stone", "mist"}),
    ("重量低于5的直剑", {"tide", "mist"}),
    ("重量等于0的护符", set()),
    ("重量等于0的防具", {"veil"}),
    ("重量低于2的头盔", {"veil"}),
    ("重量介于2到5的武器", {"tide", "stone", "mist"}),
    ("消耗FP低于5的祷告", {"mend"}),
    ("talismans weighing less than 5", {"feather"}),
    ("weapons with strength requirement at most 20", {"tide", "fire", "shell"}),
])
def test_numeric_branches_use_one_known_card_with_no_game_configuration(atlas, query, expected):
    data = _query(atlas, query)
    assert not data["query_conditions"]["issues"], data["query_conditions"]
    assert _slugs(data) == expected, (query, data["status"], data["query_conditions"], _slugs(data))
    assert data["total"] == len(expected)
    assert not data["weak_results"]
    for group in data["groups"]:
        for item in group["results"]:
            assert not item.get("matching_configurations")


def test_guide_numeric_filters_intersect_the_selected_catalog_and_retain_cursor_scope(atlas):
    query = "重量低于 5 的武器"
    filters = dict(numeric_conditions=[dict(field="requirements.strength", operator="lt", value=25)])
    assert _slugs(_query(atlas, query, catalog_filters=filters)) == {"tide"}
    assert _slugs(_query(atlas, query, catalog_filters=dict(weapon_types=["21"]))) == {"stone"}
    assert not _slugs(_query(atlas, query, entity_types=["talisman"]))
    assert _slugs(_query(atlas, "重量低于 5", entity_types=["talisman"])) == {"feather"}
    assert not _slugs(_query(atlas, query, catalog_filters=dict(illustrated=True)))
    assert _slugs(_query(atlas, query, require_all_terms=True)) == {"stone", "mist", "tide"}
    page = _query(atlas, query, view="player", limit_per_group=1, retain_results=True)
    seen = set()
    for _ in range(3):
        assert len(_slugs(page)) == 1 and not _slugs(page) & seen
        seen.update(_slugs(page))
        if not page.get("next_cursor"):
            break
        page = _query(atlas, query, view="player", cursor=page["next_cursor"], limit_per_group=1, retain_results=True)
    assert seen == {"stone", "mist", "tide"}


@pytest.mark.parametrize("strict", [True, False])
def test_facets_respect_the_automatic_condition_when_manual_selection_is_relaxed(atlas, strict):
    response = atlas.post(PREFIX + "/search?view=player", json={
        "query": "重量低于5的武器", "catalog_filters": {"weapon_types": ["21"]}, "include_facets": True,
        "require_all_terms": strict,
    })
    data = response.json()
    assert _slugs(data) == {"stone"}
    assert data["facet_scope"] == "strong_matches"
    assert {row["value"]: row["count"] for row in data["facets"]["weapon_types"]} == {"3": 2, "21": 1}


@pytest.mark.parametrize(("query", "expected"), [
    ("水纹直剑 重量小于5", {"tide"}),
    ("熔岩直剑 重量小于5", set()),
    ("重量小于5 Ripple Blade", {"tide"}),
])
def test_a_named_subject_is_not_replaced_by_unrelated_numeric_matches(atlas, query, expected):
    data = _query(atlas, query)
    assert _slugs(data) == expected, data["query_conditions"]


@pytest.mark.parametrize(("query", "expected"), [
    ("重量小于7 熔岩", {"fire"}), ("重量小于5 熔岩", set()),
    ("重量低于7的熔岩武器", {"fire"}), ("重量低于5的水纹武器", {"tide"}),
    ("weight less than 5 Ripple", {"tide"}),
])
def test_remaining_keywords_search_the_verified_range_without_matching_the_operator_in_prose(atlas, query, expected):
    for strict in (False, True):
        data = _query(atlas, query, require_all_terms=strict)
        assert _slugs(data) == expected, (data["query_conditions"], _slugs(data))
        assert data["query_conditions"]["branches"]
        assert data["request"]["query"] == query.casefold()


@pytest.mark.parametrize("query", [
    "力气需求不超过20的护符", "重量小于5或灵巧需求大于1的武器", "重量低于5的+5武器",
    "重量小于5且攻击力大于20的武器", "重量低于5的祷告", "只看本体重量低于5的武器",
    "重量低于5的护符 +1", "武器 物理攻击力大于20", "DLC-only weapons weighing less than 5",
])
def test_an_unverifiable_branch_cannot_silently_widen_the_other_branch(atlas, query):
    data = _query(atlas, query)
    assert data["query_conditions"]["issues"]
    assert not data["groups"] and not data["weak_results"]


def test_ignored_and_disabled_conditions_do_not_apply_or_override_explicit_filters(atlas):
    query = "重量低于5的护符"
    condition = next(c for c in _query(atlas, query)["query_conditions"]["applied"]
                     if c["id"].startswith("condition:"))
    for mode in (dict(ignored_conditions=[condition["id"]]), dict(automatic_conditions=False)):
        result = _query(atlas, query, **mode)
        assert not result["query_conditions"]["branches"]
    manual = dict(numeric_conditions=[dict(field="weight", operator="lt", value=5)])
    assert not _slugs(_query(atlas, "熔岩直剑", automatic_conditions=False, catalog_filters=manual))
    assert not _query(atlas, "版本 26.2 的武器")["query_conditions"]["branches"]
