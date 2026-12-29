"""正式名与相邻类型必须由同一库的同一条记录支持。"""
from types import SimpleNamespace

import pytest

from elden_rag.application.search_planning import _plan_query
from elden_rag.retrieval.base import SearchRequest, StructuredFilters, normalize_query
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner


@pytest.fixture
def library():
    rows = {
        eid: dict(entity_id=eid, entity_type=kind, name_zh=title, game_id="Demo:" + eid,
                  build_id="current", verification_status="verified_by_game_id", is_dlc=dlc)
        for eid, kind, title, dlc in (
            ("prayer", "incantation", "晨雾", False),
            ("mist", "skill", "晨雾", False),
            ("magic", "sorcery", "晨羽飞刃", False),
            ("art", "skill", "晨羽飞刃", False),
            ("ash", "ash_of_war", "战灰：晨羽飞刃", False),
            ("first", "weapon", "晨羽飞刃", False),
            ("second", "weapon", "晨羽飞刃", True),
            ("shield", "shield", "晨光圆盾", False),
            ("bash", "skill", "盾牌冲锋", False),
            ("class", "weapon", "双头剑", False),
        )
    }
    repo = SimpleNamespace(
        build_id="current", public_only=False,
        find_entities_by_name=lambda title: [
            row for row in rows.values() if normalize_query(row["name_zh"]) == normalize_query(title)
        ],
    )
    owners = {eid: dict(row) for eid, row in rows.items()}
    structured = SimpleNamespace(repository=repo, entity_metadata=lambda eid: owners.get(eid, {}))
    planner = QueryPlanner(mention_resolver=MentionResolver(entities=rows))

    def query(text, **options):
        return _plan_query(SearchRequest(text, **options), planner, None, None, None, structured)

    return SimpleNamespace(query=query, repo=repo, rows=rows, owners=owners, planner=planner)


@pytest.mark.parametrize(("text", "kind", "title", "ids"), [
    ("晨雾祷告", "incantation", "晨雾", {"prayer"}),
    ("战技晨雾", "skill", "晨雾", {"mist"}),
    ("战技晨羽飞刃", "skill", "晨羽飞刃", {"art"}),
    ("晨羽飞刃魔法", "sorcery", "晨羽飞刃", {"magic"}),
    ("晨羽飞刃战灰", "ash_of_war", "战灰：晨羽飞刃", {"ash"}),
    ("盾牌冲锋战技", "skill", "盾牌冲锋", {"bash"}),
    ("盾牌晨光圆盾", "shield", "晨光圆盾", {"shield"}),
    ("武器：晨羽飞刃", "weapon", "晨羽飞刃", {"first", "second"}),
])
def test_title_and_type_select_only_verified_homonyms(library, text, kind, title, ids):
    plan = library.query(text)
    assert plan.original_query == normalize_query(text)
    assert plan.request.allowed_entity_ids == ids
    assert plan.request.entity_types == (kind,)
    question = plan.diagnostics["query_conditions"]["question"]
    assert question["kind"] == "subject" and question["subjects"] == [title]


def test_title_never_widens_a_manual_scope(library):
    selected = frozenset({"first", "magic"})
    assert library.query("晨羽飞刃武器", allowed_entity_ids=selected).request.allowed_entity_ids == {"first"}
    assert library.query("晨羽飞刃武器", content_scope="dlc").request.allowed_entity_ids == {"second"}
    excluded = library.query("晨羽飞刃武器", allowed_entity_ids=selected, content_scope="dlc")
    assert excluded.request.allowed_entity_ids == set()
    assert library.query("晨羽飞刃武器", allowed_entity_ids=frozenset()).request.allowed_entity_ids == set()


def test_wrong_equipment_kind_clarifies_without_other_weapons_or_shields(library):
    plan = library.query("武器晨光圆盾")
    assert not plan.channels and plan.diagnostics["question_stopped"]
    assert "盾牌" in plan.diagnostics["query_conditions"]["issues"][0]
    assert not library.query("武器晨光圆盾", ignored_conditions=("question",)).diagnostics.get("question_stopped")


@pytest.mark.parametrize("invalid", [
    {"build_id": "previous"}, {"verification_status": "pending"}, {"withdrawn": True}, {"uses": ["internal"]},
])
def test_unconfirmed_homonym_does_not_add_or_replace_an_owner(library, invalid):
    library.rows["first"].update(invalid)
    assert library.query("晨羽飞刃武器").request.allowed_entity_ids == {"second"}
    library.rows["second"].update(invalid)
    assert library.query("晨羽飞刃武器").diagnostics["question_stopped"]


@pytest.mark.parametrize("changed", [
    {"build_id": "previous"}, {"game_id": "Demo:other"}, {"entity_type": "skill"},
    {"name_zh": "晚霞飞刃"}, {"is_dlc": True},
])
def test_mismatched_index_cannot_confirm_the_same_row(library, changed):
    library.owners["magic"].update(changed)
    assert library.query("晨羽飞刃魔法").diagnostics["question_stopped"]


@pytest.mark.parametrize("options", [
    {"ignored_conditions": ("question",)}, {"ignored_conditions": ("type",)}, {"automatic_conditions": False},
    {"allow_local_descriptions": False}, {"entity_types": ("skill",)}, {"manual_weapon_types": (14,)},
    {"filters": StructuredFilters(theme="fire")}, {"semantic_queries": ("晨羽",)}, {"require_all_terms": True},
])
def test_retries_and_manual_filters_do_not_consult_local_titles(library, options):
    library.repo.find_entities_by_name = lambda _: pytest.fail("不应改写手动条件或搜索原文的请求")
    plan = library.query("晨羽飞刃武器", **options)
    assert plan.request.allowed_entity_ids is None


def test_public_and_guide_search_never_probe_game_titles(library):
    library.repo.find_entities_by_name = lambda _: pytest.fail("不应访问本机正式名")
    library.repo.public_only = True
    assert library.query("晨羽飞刃魔法").request.allowed_entity_ids is None
    library.repo.public_only = False
    library.planner.guide_text = True
    assert library.query("晨羽飞刃魔法").request.allowed_entity_ids is None


def test_alias_or_skill_is_not_evidence_for_an_ash_of_war(library):
    library.repo.find_entities_by_name = lambda _: [library.rows["ash"], library.rows["mist"]]
    assert library.query("晨雾战灰").request.allowed_entity_ids is None


@pytest.mark.parametrize("text", ["晨羽飞刃", "战灰：晨羽飞刃", "盾牌冲锋", "双头剑武器", "厚重双头剑+25"])
def test_bare_titles_and_weapon_classes_keep_their_original_plan(library, text):
    library.repo.find_entities_by_name = lambda _: pytest.fail("不应按类型拆开正式名或武器类别")
    plan = library.query(text)
    assert plan.request.allowed_entity_ids is None
    if text == "厚重双头剑+25":
        assert plan.diagnostics["query_conditions"]["equipment"] == {"upgrade_level": 25, "affinity": "heavy"}
