"""Synthetic, paired mounts for the legendary armament condition."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import re
from types import SimpleNamespace

import pytest

from elden_rag.application import SearchService, topic_legendaries
from elden_rag.application.legendary_lookup import legendary_target
from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_timing import SearchTiming
from elden_rag.application.topic_collection_model import Chapter, Collection
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.pagination import CursorMismatch
from elden_rag.retrieval.planner import QueryPlanner
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import RepositoryVersionError


_SWORD = "请问哪些传说中的剑自带火焰伤害？"
_ALL = "自带火属性的传奇武器有哪些"
_RULE = "legendary_armament_base_fire"
_TYPES = {"blade": 3, "short": 1, "twin": 14, "katana": 13, "heavy": 94, "hammer": 23, "cold": 5, "other": 3}


def _source(name):
    return dict(source_id=name, kind="fact", game_version=DETAIL_GAME_VERSION, revision="sha256:" + "f" * 64,
                license="local", usage_restrictions="local")


class Mount:
    """The projection and the current evidence rows can disagree after withdrawal."""

    public_only = False

    def __init__(self, version):
        self.build_id = "search-" + version
        self.manifest = dict(active_build_id=self.build_id, dataset_id="eldenring",
                             database_sha256=version * 64, manifest_sha256="e" * 64)
        self.entities, self.stats, self.tags = {}, {}, {}
        for index, eid in enumerate(_TYPES, start=1):
            self.entities[eid] = dict(
                build_id=self.build_id, entity_id=eid, game_id=f"Weapon:{index}", entity_type="weapon",
                name_zh=f"合成品{index}", name_en=f"Sample {index}", is_dlc=0, description="传说中的武器",
                verification_status="verified_by_game_id", source_refs=[_source("local_game_zh_text")],
            )
            self.stats[eid] = [dict(
                build_id=self.build_id, entity_id=eid, stat_id="stat-" + eid, context="shared", affinity=None,
                upgrade_level=0, damage_types={} if eid == "cold" else {"fire": 12}, weight=index,
                status_buildup={"bleed": 1 if eid == "short" else 0}, source_refs=[_source("local_regulation")],
            )]
            tag = dict(entity_id=eid, theme="fire", subtype="fire", relation="actual_fire_damage",
                       basis="structured_mechanism", evidence="attackBaseFire=12", source_refs=[_source("local_regulation")])
            self.tags[eid] = [] if eid == "cold" else [dict(
                **tag, fact_type="theme_tag", build_id=self.build_id, fact_id="tag-" + eid, include_in_build=1,
                payload=dict(**deepcopy(tag), tag_id="tag-" + eid, include_in_build=True),
            )]
        options = dict(detail_game_version=DETAIL_GAME_VERSION,
                       entry_content=dict(version="entry-content-build-v1", enrichments="d" * 64))
        baseline = dict(build_id=self.build_id, database_sha256=version * 64, manifest_sha256="e" * 64)
        self.detail = SimpleNamespace(
            build_id="detail-" + version, public_only=False, enrichments_for_entity=lambda eid: (),
            manifest=dict(options=options, rag_baseline=baseline, active_build_id="detail-" + version),
            eligible_weapon_types=lambda kinds: frozenset(e for e, kind in _TYPES.items() if kind in kinds),
            entities={eid: dict(deepcopy(row), build_id="detail-" + version) for eid, row in self.entities.items()},
        )
        self.detail.get_entities_many = lambda ids: {e: self.detail.entities[e] for e in ids if e in self.detail.entities}
        self.structured = StructuredRetriever(self, use_prepared=False)

    def iter_entities(self):
        return deepcopy(self.entities).values()

    def iter_facts(self):
        return [deepcopy(tag) for rows in self.tags.values() for tag in rows]

    def iter_stats(self):
        return [deepcopy(stat) for rows in self.stats.values() for stat in rows]

    def iter_alias_records(self):
        return ()

    iter_acquisitions = iter_alias_records

    def get_entities_many(self, ids):
        return {e: self.entities[e] for e in ids if e in self.entities}

    def stats_for_entities(self, ids):
        return {e: self.stats[e] for e in ids}

    def facts_for_entities(self, ids):
        return {e: self.tags[e] for e in ids}

    def ask(self, text=_SWORD, *, full=True, **kw):
        kw.setdefault("allow_original_topics", True)
        return prepare_query(
            SearchRequest(text, **kw), planner=QueryPlanner(), retrievers={"structured": self.structured},
            detail=self.detail, player_results_enabled=True, timing=SearchTiming(False), allow_full_text=full,
        )


@pytest.fixture
def mount(monkeypatch):
    chapter = Chapter("章", "Part", "简介", "Intro", tuple(e for e in _TYPES if e != "other"))
    card = Collection("legendary-armaments", "卷", "Book", "导读", "Lead", (chapter,), len(chapter.entries))
    monkeypatch.setattr(topic_legendaries, "LEGENDARIES", (card,))
    return Mount("a")


def _assert_english(value):
    assert value and not re.search(r"[\u3400-\u9fff]", value)


def _unsupported(result):
    assert result.stopped == "conditions" and not result.plan.channels
    assert result.conditions["question"]["kind"] == "unsupported"
    assert result.conditions["notices"] and _RULE not in result.plan.matched_rules
    _assert_english(result.conditions["notices_en"][-1])


def test_only_collectible_sword_types_with_direct_base_fire(mount):
    result = mount.ask()
    assert not result.stopped and result.plan.channels == ("structured",)
    assert result.conditions["weapon_types"] == [1, 3, 5, 7, 9, 11, 14, 15, 16, 91, 92, 93]
    assert result.plan.request.allowed_entity_ids == {"blade", "short", "twin"}
    hits = mount.structured.retrieve(result.plan.request)
    assert {hit.entity_id for hit in hits} == {"blade", "short", "twin"}
    assert all("tag-" + hit.entity_id in hit.evidence_ids for hit in hits)
    label, = result.conditions["applied"]
    assert label["id"] == "question" and "剑类" in label["label"] and "基础火攻击力" in label["label"]
    assert all(s in label["label_en"].lower() for s in ("base game", "sword", "fire"))
    assert all(s in result.conditions["interpretation"] for s in ("12", "短剑", "双头剑", "大刀"))
    english = result.conditions["interpretation_en"]
    assert all(s in english for s in ("12", "daggers", "twinblades", "katanas", "great katanas"))
    _assert_english(label["label_en"])
    _assert_english(english)


@pytest.mark.parametrize(("text", "expected"), [
    (_ALL, {"blade", "short", "twin", "katana", "heavy", "hammer"}),
    ("哪一把传奇直剑的普通攻击带有火属性？", {"blade"}),
    ("哪些传说中的双头剑天生自带火伤", {"twin"}),
    ("有基础火攻击力的传说大锤", {"hammer"}),
    ("传说中的直剑基础攻击有火属性", {"blade"}),
    ("传说武器，有哪几件自带火属性？", {"blade", "short", "twin", "katana", "heavy", "hammer"}),
    ("请问， 自带基础火焰伤害的传奇剑有哪几把？", {"blade", "short", "twin"}),
    ("传说武器中，哪些自带火焰属性伤害？", {"blade", "short", "twin", "katana", "heavy", "hammer"}),
    ("哪件传奇刀的攻击确实带有火焰属性", {"katana"}),
    ("自带火伤的传奇大刀", {"heavy"}),
    ("自带火伤的传奇大剑", set()),
])
def test_natural_forms_and_exact_category(mount, text, expected):
    result = mount.ask(text)
    assert result.plan.request.allowed_entity_ids == expected
    assert bool(result.stopped) == (not expected)
    assert not result.conditions.get("issues")
    _assert_english(result.conditions["applied"][0]["label_en"])


@pytest.mark.parametrize("text", [
    "哪种传说武器与火有关", "哪些传奇剑有火属性", "会造成火焰伤害的传说剑", "传奇剑不自带火属性",
    "传说剑是否自带火伤", "战技自带火伤的传奇剑", "附魔后自带火伤的传说武器", "防御自带火属性的传奇剑",
    "自带火属性的传说战技", "传说剑自带火属性或雷属性", "自带火伤的传说剑怎么获得", "自带火伤的普通武器",
])
def test_does_not_infer_a_base_stat_or_collection_from_ambiguous_text(mount, text):
    mount.get_entities_many = lambda ids: pytest.fail("unexpected topic lookup")
    assert _RULE not in mount.ask(text).plan.matched_rules


@pytest.mark.parametrize("choices", [
    dict(manual_weapon_types=(23,)), dict(manual_weapon_types=(13, 94)), dict(manual_armor_slots=("head",)),
    dict(entity_types=("shield",)), dict(entity_types=("talisman",)), dict(manual_weapon_types=(23,), content_scope="dlc"),
])
def test_disjoint_selections_prompt_without_widening(mount, choices):
    result = mount.ask(**choices)
    assert result.stopped == "conditions" and not result.plan.channels
    assert result.conditions["question"]["kind"] == "clarify"
    _assert_english(result.conditions["issues_en"][-1])


def test_ambiguous_categories_require_clarification_even_if_one_is_selected(mount):
    result = mount.ask("自带火属性的传说直剑与大锤", manual_weapon_types=(23,))
    assert result.stopped and not result.plan.channels
    assert result.conditions["question"]["kind"] == "clarify"
    _assert_english(result.conditions["issues_en"][-1])


def test_caller_ids_and_manual_unions_only_narrow(mount):
    opts = dict(entity_types=("weapon", "talisman"), manual_weapon_types=(3, 23),
                allowed_entity_ids=frozenset({"blade", "other", "hammer"}), catalog_regions=("region",),
                filters=StructuredFilters(theme="fire", relation="actual_fire_damage"))
    assert mount.ask(**opts).plan.request.allowed_entity_ids == {"blade"}
    assert mount.ask(_ALL, **opts).plan.request.allowed_entity_ids == {"blade", "hammer"}
    assert mount.ask(_ALL, manual_weapon_types=(23,)).plan.request.allowed_entity_ids == {"hammer"}
    empty = mount.ask(allowed_entity_ids=frozenset())
    assert empty.stopped and empty.plan.request.allowed_entity_ids == frozenset()
    dlc = mount.ask(content_scope="dlc")
    assert dlc.stopped and dlc.plan.request.allowed_entity_ids == frozenset()
    assert "DLC" in dlc.conditions["notices"][-1]
    _assert_english(dlc.conditions["notices_en"][-1])


def test_type_scope_is_resolved_once_before_checking_fire_but_all_identities_are_required(mount):
    calls = []
    select = mount.detail.eligible_weapon_types

    def select_types(codes):
        calls.append(codes)
        return select(codes)

    mount.detail.eligible_weapon_types = select_types
    mount.stats["hammer"][0]["source_refs"][0]["revoked"] = True
    chosen = mount.ask(manual_weapon_types=(3, 23))
    assert calls == [[3]] and not chosen.stopped and chosen.plan.request.allowed_entity_ids == {"blade"}
    assert mount.ask().plan.request.allowed_entity_ids == {"blade", "short", "twin"}
    _unsupported(mount.ask(_ALL))
    del mount.detail.entities["hammer"]
    _unsupported(mount.ask())


@pytest.mark.parametrize("closed", [False, True])
def test_an_unavailable_type_reader_never_claims_an_applied_legendary_filter(mount, closed):
    def unavailable(_):
        if closed:
            raise RepositoryVersionError("test reader closed")
        return None

    mount.detail.eligible_weapon_types = unavailable
    result = mount.ask()
    _unsupported(result)
    assert not any(item["id"] == "question" for item in result.conditions["applied"])
    assert not mount.ask(_ALL).stopped


@pytest.mark.parametrize("description", ["并非传说中的武器。", "不属于「传说中的武器」。"])
def test_matching_descriptions_cannot_confirm_an_explicitly_denied_collection(mount, description):
    for reader in (mount, mount.detail):
        reader.entities["blade"]["description"] = description
    _unsupported(mount.ask())


def test_manual_weight_and_status_filters_still_require_a_matching_configuration(mount):
    weight = NumericPredicate("weight", "lt", 3)
    bleed = NumericPredicate("status_buildup.bleed", "gt", 0)
    assert mount.ask(numeric_conditions=(weight,)).plan.request.allowed_entity_ids == {"blade", "short"}
    both = mount.ask(numeric_conditions=(weight,), condition_branches=((bleed,),))
    assert both.plan.request.allowed_entity_ids == {"short"}
    assert set(both.configurations.rows) == {"short"}
    empty = mount.ask(manual_weapon_types=(3,), condition_branches=((bleed,),))
    assert empty.stopped == "configurations" and not empty.plan.request.allowed_entity_ids


def test_explicit_fire_subtype_and_scalar_range_survive_the_topic_filter(mount):
    result = mount.ask(filters=StructuredFilters(subtype="fire", stat_field="weight", stat_min=2, stat_max=2))
    assert not result.stopped and result.plan.request.allowed_entity_ids == {"short"}
    assert result.plan.filters == StructuredFilters(
        theme="fire", subtype="fire", relation="actual_fire_damage", stat_field="weight", stat_min=2, stat_max=2,
    )


@pytest.mark.parametrize("opts", [
    dict(ignored_conditions=("question",)), dict(automatic_conditions=False), dict(require_all_terms=True),
    dict(allow_original_topics=False), dict(allow_local_descriptions=False), dict(full=False),
    dict(semantic_queries=("alternative",)),
])
def test_undo_and_restricted_views_do_not_read_the_topic(mount, opts):
    mount.get_entities_many = lambda ids: pytest.fail("unexpected topic lookup")
    result = mount.ask(manual_weapon_types=(23,), allowed_entity_ids=frozenset({"hammer"}), **opts)
    assert _RULE not in result.plan.matched_rules and not result.plan.diagnostics.get("question_stopped")
    assert result.plan.request.allowed_entity_ids == {"hammer"}


def test_unbound_request_cannot_infer_the_original_game_topic():
    request = SearchRequest(_SWORD)
    assert not request.allow_original_topics
    assert legendary_target(request) is None
    assert legendary_target(replace(request, allow_original_topics=True)) is not None


def test_undo_retries_the_original_text_without_the_inferred_category(mount):
    selected = dict(manual_weapon_types=(23,), allowed_entity_ids=frozenset({"hammer"}))
    conflict = mount.ask(**selected)
    assert conflict.conditions["question"]["kind"] == "clarify"
    retry = mount.ask(ignored_conditions=("question",), **selected)
    assert not retry.stopped and not retry.conditions.get("question")
    assert retry.plan.request.manual_weapon_types == (23,)
    assert retry.plan.request.allowed_entity_ids == {"hammer"}
    assert conflict.plan.original_query == retry.plan.original_query


@pytest.mark.parametrize("opts", [
    dict(stat_context="pvp"), dict(filters=StructuredFilters(theme="fire", relation="fire_defense")),
    dict(catalog_regions=("region",)), dict(catalog_acquisition_types=("drop",)),
])
def test_unresolved_or_incompatible_manual_filters_stop(mount, opts):
    _unsupported(mount.ask(**opts))


def test_reader_and_edition_switches_never_reuse_a_previous_result(mount):
    assert _RULE in mount.ask().plan.matched_rules
    other = Mount("b")
    other.detail.manifest["options"]["detail_game_version"] = "older"
    _unsupported(other.ask())
    other.detail.manifest["options"]["detail_game_version"] = DETAIL_GAME_VERSION
    other.detail.manifest["rag_baseline"]["database_sha256"] = mount.manifest["database_sha256"]
    _unsupported(other.ask())
    other.detail.manifest["rag_baseline"]["database_sha256"] = other.manifest["database_sha256"]
    other.tags["blade"][0]["withdrawn"] = True
    _unsupported(other.ask())
    assert _RULE in mount.ask().plan.matched_rules
    mount.detail = other.detail
    _unsupported(mount.ask())
    mount.detail = None
    _unsupported(mount.ask())


@pytest.mark.parametrize("change", ["public", "guide", "overlay", "other_dataset"])
def test_non_original_readers_do_not_access_editorial_sources(mount, change):
    if change == "public":
        mount.public_only = True
    elif change == "guide":
        mount.is_mod_guide = True
    elif change == "overlay":
        mount.detail.manifest["overlay_base"] = {}
    else:
        mount.manifest["dataset_id"] = "mod"
    mount.get_entities_many = lambda ids: pytest.fail("unexpected topic lookup")
    assert _RULE not in mount.ask().plan.matched_rules


def test_missing_or_duplicated_editorial_members_do_not_prove_the_collection(mount, monkeypatch):
    card, = topic_legendaries.LEGENDARIES
    chapter, = card.chapters
    duplicate = replace(chapter, entries=("twin", *chapter.entries[1:]))
    for cards in (None, (), (card, card), (replace(card, chapters=(duplicate,)),), (replace(card, target=1),)):
        monkeypatch.setattr(topic_legendaries, "LEGENDARIES", cards)
        _unsupported(mount.ask())


def test_positive_base_without_an_indexed_tag_is_not_a_verified_empty_result(mount):
    mount.tags["blade"].clear()
    mount.structured = StructuredRetriever(mount, use_prepared=False)
    _unsupported(mount.ask(allowed_entity_ids=frozenset({"blade"})))
    cold = mount.ask(allowed_entity_ids=frozenset({"cold"}))
    assert cold.stopped == "conditions" and _RULE in cold.plan.matched_rules
    assert cold.plan.request.allowed_entity_ids == frozenset()


@pytest.mark.parametrize("changed", [{}, {"relation": "actual_fire_damage "}, {"theme": "elements"}])
def test_rejects_every_extra_matching_projection_even_under_an_alias(mount, changed):
    extra = deepcopy(mount.tags["blade"][0])
    extra.update(changed, fact_id="tag-withdrawn")
    extra["payload"].update(changed, tag_id="tag-withdrawn")
    for row in (extra, extra["payload"]):
        row["source_refs"][0]["withdrawn"] = True
    mount.tags["blade"].append(extra)
    mount.structured = StructuredRetriever(mount, use_prepared=False, evidence_limit=1)
    _unsupported(mount.ask())
    other = mount.ask(allowed_entity_ids={"short"})
    assert not other.stopped and other.plan.request.allowed_entity_ids == {"short"}
    extra["relation"] = extra["payload"]["relation"] = "fire_spell"
    mount.structured = StructuredRetriever(mount, use_prepared=False)
    assert not mount.ask().stopped


@pytest.mark.parametrize("change_id", [True, False])
def test_live_fire_tag_must_agree_with_the_projection_before_it_can_be_cited(mount, change_id):
    old = mount.tags["blade"][0]
    current = deepcopy(old)
    if change_id:
        old.update(include_in_build=0, withdrawn=True)
        old["payload"].update(include_in_build=False, withdrawn=True)
        current["fact_id"] = current["payload"]["tag_id"] = "tag-current"
        mount.tags["blade"].append(current)
    else:
        mount.stats["blade"][0]["damage_types"]["fire"] = 33
        current["evidence"] = current["payload"]["evidence"] = "attackBaseFire=33"
        mount.tags["blade"] = [current]
    _unsupported(mount.ask())

    # The compact retrieval projection does not carry the full source or payload.
    keys = ("fact_id", "entity_id", "fact_type", "theme", "subtype", "relation",
            "basis", "evidence", "include_in_build")
    mount.iter_retrieval_facts = lambda: ({k: row[k] for k in keys} for row in mount.iter_facts())
    mount.structured = StructuredRetriever(mount, use_prepared=False)
    result = mount.ask(allowed_entity_ids={"blade"})
    assert not result.stopped
    hit, = mount.structured.retrieve(result.plan.request)
    assert hit.entity_id == "blade" and hit.evidence_ids == (current["fact_id"],)


@pytest.mark.parametrize("mode", ["missing_member", "missing_stats", "duplicate_base", "malformed_stats",
                                  "missing_source", "unbound", "stale_projection", "invalid_matcher"])
def test_missing_reader_evidence_stops_without_a_keyword_fallback(mount, mode):
    if mode == "missing_member":
        del mount.detail.entities["cold"]
    elif mode == "missing_stats":
        mount.stats["blade"] = None
    elif mode == "duplicate_base":
        mount.stats["blade"] *= 2
    elif mode == "malformed_stats":
        mount.stats_for_entities = lambda ids: []
    elif mode == "missing_source":
        mount.facts_for_entities = None
    elif mode == "unbound":
        del mount.detail.manifest["rag_baseline"]
    elif mode == "stale_projection":
        mount.structured.eligible_theme_entities = lambda req, filters: frozenset({"other"})
    else:
        mount.detail.eligible_weapon_types = None
    _unsupported(mount.ask())


@pytest.mark.parametrize(("layer", "changes"), [
    ("rag", {"description": None}), ("detail", {"game_id": "Weapon:900"}),
    ("detail", {"description": "修改过的传说中的武器说明"}),
    ("detail", {"is_dlc": 1}), ("detail", {"availability": "partial"}),
    ("text", {"revoked": True}), ("text", {"revision": None}), ("text", {"uses": ["public"]}),
    ("text", {"revision": "a" * 64}), ("text", {"game_version": "unknown"}),
    ("stat", {"damage_types": {"fire": True}}), ("stat", {"damage_types": {"fire": 0}}),
    ("stat", {"context": "pvp"}), ("stat", {"affinity": "fire"}), ("stat", {"upgrade_level": 1}),
    ("stat", {"damage_types": []}), ("stat", {"damage_types": {}}), ("stat", {"withdrawn": True}),
    ("tag", {"withdrawn": True}), ("tag", {"include_in_build": 0}), ("tag", {"evidence": "attackBaseFire=99"}),
    ("tag", {"entity_id": "twin"}), ("tag", {"payload": []}), ("tag", {"subtype": "unrelated"}),
    ("payload", {"tag_id": "another"}), ("payload", {"source_refs": [None]}), ("payload", {"include_in_build": False}),
    ("regulation", {"license": ""}), ("regulation", {"revision": "b" * 64}), ("regulation", {"reviewed": False}),
    ("content", {"enrichments": None}), ("content", {"withdrawn": True}), ("baseline", {"revoked": True}),
])
def test_invalid_live_evidence_never_falls_back_to_a_cached_theme_hit(mount, layer, changes):
    tag = mount.tags["blade"][0]
    rows = dict(rag=mount.entities["blade"], detail=mount.detail.entities["blade"],
                text=mount.entities["blade"]["source_refs"][0], stat=mount.stats["blade"][0],
                tag=tag, payload=tag["payload"], regulation=tag["source_refs"][0],
                content=mount.detail.manifest["options"]["entry_content"], baseline=mount.detail.manifest["rag_baseline"])
    rows[layer].update(changes)
    _unsupported(mount.ask())


def _paged(mount):
    mount.get_entity = mount.entities.get
    mount.find_alias_matches = lambda *args, **kwargs: ()
    mount.chunks_for_entities = lambda *args, **kwargs: {}
    mount.non_primary_form_entities = lambda: ()
    evidence = {
        row["fact_id"]: dict(row, evidence_id=row["fact_id"], evidence_type="fact")
        for row in mount.iter_facts()
    }
    mount.get_evidence_many = lambda ids: {key: evidence[key] for key in ids if key in evidence}
    service = SearchService(mount, defer_retrieval=True, quest_projection_repository=mount.detail)
    service.serving_dataset_id = "eldenring"
    service.planner = QueryPlanner()
    service.retrievers = {"structured": mount.structured}
    request = SearchRequest(
        _SWORD, limit_per_group=1, retain_results=True, include_configuration_sources=False, allow_original_topics=True,
    )
    result = service.search(request)
    assert result.total == 3 and result.next_cursor and _RULE in result.query_plan["matched_rules"]
    return service, replace(request, cursor=result.next_cursor), result


@pytest.mark.parametrize("change", ["tag", "member", "scope", "permission"])
def test_retained_page_requires_current_topic_and_membership(mount, change):
    service, request, first = _paged(mount)
    second = service.search(request)
    assert second.total == first.total and first.ordered_result_ids != second.ordered_result_ids
    if change == "tag":
        mount.tags["twin"][0]["source_refs"][0]["revoked"] = True
    elif change == "member":
        mount.detail.entities["short"]["description"] = "撤回"
    elif change == "scope":
        mount.detail.eligible_weapon_types = lambda kinds: frozenset({"blade", "short"})
    else:
        request = replace(request, allow_original_topics=False)
    with pytest.raises(CursorMismatch):
        service.search(request)
