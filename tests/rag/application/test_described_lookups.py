"""Synthetic member-level contracts for compound questions, independent of the evaluation sets."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from types import SimpleNamespace

import pytest

from elden_rag.application.described_lookup import bound_geography, local_original
from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_timing import SearchTiming
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.retrieval.base import SearchRequest, content_scope_allows, normalize_query
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner


_WING = "能召唤２只银翼海鸟的灵魂。\n动作敏捷，会丢掷冰晶瓶。\n这两只海鸟的感情很好。"
_BIRDS = (
    "Summons two silver seabird spirits.\nUse to summon two silver seabird spirits.\n"
    "These spirits are agile and hurl ice flasks.\nThe two seabirds fly together."
)
_ASK = "哪种骨灰可以召来两只敏捷的海鸟并让它们投掷冰晶瓶？"
_EN_ASK = "Which spirit ashes summon two agile seabirds that throw ice flasks?"


class Catalogue:
    public_only = False
    is_mod_guide = False
    build_id = "synthetic"

    def __init__(self):
        self.repository = self
        self.manifest = {"database_sha256": "a" * 64, "dataset_id": "eldenring"}
        self.entities = {}
        self.chunks = {}
        self.calls = Counter()
        self.region_links = []
        self.detail = SimpleNamespace(
            public_only=False, manifest={
                "rag_baseline": {"build_id": self.build_id, "database_sha256": self.manifest["database_sha256"]},
                "options": {"detail_game_version": DETAIL_GAME_VERSION},
            }, enrichments_for_entity=self.geography,
        )

    def add(self, key, zh, en, description="", english="", *, kind="spirit_ash", dlc=False):
        number = str(len(self.entities) + 1)
        family = {"location": "Place", "ash_of_war": "Gem"}.get(kind, "Goods")
        self.entities[key] = {
            "entity_id": key, "build_id": self.build_id, "entity_type": kind, "game_id": family + ":" + number,
            "name_zh": zh, "name_en": en, "description": description, "is_dlc": dlc,
            "verification_status": "verified_by_game_id",
            "source_refs": [{"source_id": "local_game_en_text", "kind": "fact", "revision": "a" * 64}],
        }
        self.chunks[key] = []
        for lang, title, body in [("zh-CN", zh, description), ("en", en, english)]:
            if not body and (kind != "location" or lang == "en"):
                continue
            self.chunks[key].append({
                "build_id": self.build_id, "title": title, "entity_ids": [key], "language": lang,
                "content_type": "location" if kind == "location" else "item_description",
                "chunk_id": key + lang, "evidence_id": key + lang, "evidence_kind": "original_text",
                "evidence_strength": "direct", "text": (title + "\n\n" + body).strip(),
                "sources": [{
                    "dataset": "eldenring-local-game-en" if lang == "en" else "elden-ring-msg",
                    "table": "PlaceName.fmg" if kind == "location" else
                             f"{family}Name.fmg+{family}Info.fmg+{family}Caption.fmg",
                    "record_ids": [number], "revision": "b" * 40,
                }],
            })

    def eligible_entity_ids(self, request):
        return frozenset(
            key for key, row in self.entities.items() if row["entity_type"] in request.entity_types
            and (request.allowed_entity_ids is None or key in request.allowed_entity_ids)
            and content_scope_allows(row["is_dlc"], request.content_scope)
        )

    def entity_metadata(self, key):
        return self.entities[key]

    def get_entities_many(self, ids):
        self.calls["entities"] += 1
        return {key: self.entities[key] for key in ids}

    def chunks_for_evidence(self, ids, *, content_types):
        self.calls["chunks"] += 1
        return {key: [c for c in self.chunks[key] if c["content_type"] in content_types] for key in ids}

    def geography(self, eid):
        self.calls["geography"] += 1
        assert eid == "region"
        return [{
            "kind": "geography", "availability": "partial", "data": {"links": self.region_links},
            "source_refs": [{"source_id": "local_original_game_geography", "game_version": DETAIL_GAME_VERSION,
                             "kind": "fact"}],
        }]

    def ask(self, query, **kwargs):
        planner = QueryPlanner(mention_resolver=MentionResolver(entities=self.entities), guide_text=self.is_mod_guide)
        return prepare_query(
            SearchRequest(query=query, **kwargs), planner=planner, detail=self.detail,
            retrievers={"structured": self}, player_results_enabled=True, timing=SearchTiming(False),
        )


@pytest.fixture
def ashes():
    rows = Catalogue()
    rows.add("seabirds", "银翼海鸟的骨灰", "Silver Seabird Ashes", _WING, _BIRDS)
    rows.add("flask", "冰晶瓶", "Ice Flask", kind="consumable")
    rows.add("other", "飞翼卫士的骨灰", "Winged Guard Ashes",
             "能召唤二名飞翼卫士的灵魂。\n装备长矛，能从空中丢掷黑油罐。",
             "Use to summon the spirits of two winged guards. "
             "Equipped with spears, they attack from the sky by lobbing oil jars.")
    rows.add("troop", "铜盔枪兵的骨灰", "Bronze Lancer Ashes",
             "能召唤５名铜盔枪兵的灵魂。", "Summons five bronze lancer spirits.")
    return rows


def assert_target(result, query, kind, *keys):
    assert result.stopped is None
    assert result.plan.original_query == normalize_query(query)
    assert result.plan.diagnostics["described_subject"] == kind
    assert not result.plan.diagnostics.get("focused_question")
    assert result.plan.request.allowed_entity_ids == frozenset(keys)
    assert result.plan.request.entity_types == (kind,)


def assert_stopped(result):
    assert result.stopped == "conditions"
    assert not result.plan.diagnostics.get("described_subject")
    assert not result.plan.diagnostics.get("focused_question")
    assert result.conditions.get("issues") or (
        result.conditions["notices"] and result.conditions["notices_en"] and not result.plan.channels
    )


@pytest.mark.parametrize(("query", "target"), [
    (_ASK, "seabirds"),
    ("哪种骨灰能召唤一对扔冰晶瓶的海鸟？", "seabirds"),
    ("哪个骨灰能召唤会投掷冰晶瓶的海鸟？", "seabirds"),
    ("会投掷冰晶瓶的海鸟是哪种骨灰？", "seabirds"),
    ("会投掷冰晶瓶的一对海鸟是哪种骨灰？", "seabirds"),
    ("Which spirit ashes summon a pair of seabirds that hurl ice flasks?", "seabirds"),
    ("Which ashes summon seabirds that throw ice flasks?", "seabirds"),
    ("召唤2只会扔出冰晶瓶的海鸟的骨灰叫什么？", "seabirds"),
    ("能唤出五名铜盔枪兵的骨灰是什么？", "troop"),
    ("哪种骨灰能召唤二只银翼海鸟？", "seabirds"),
    ("有能召来两只银翼海鸟的骨灰吗？", "seabirds"),
    ("会从空中投掷黑油罐的两名飞翼卫士是哪种骨灰？", "other"),
    (_EN_ASK, "seabirds"),
    ("Which ashes summon two seabirds and have them throw ice flasks?", "seabirds"),
    ("Which ashes summon two seabirds hurling ice flasks?", "seabirds"),
    ("What spirit ash summons two silver seabird spirits?", "seabirds"),
    ("Which ashes summon five bronze lancers?", "troop"),
    ("Spirit ashes that summon 2 winged guards that lob oil jars from the skies", "other"),
])
@pytest.mark.parametrize("types", [(), ("spirit_ash",)])
def test_counted_summons_target_the_ashes_even_when_the_projectile_is_named(ashes, query, target, types):
    result = ashes.ask(query, entity_types=types, limit=1, retain_results=True)
    assert_target(result, query, "spirit_ash", target)
    assert result.plan.request.limit == 1 and result.plan.request.retain_results
    assert ashes.calls == {"entities": 1, "chunks": 1}


@pytest.mark.parametrize("query", [
    "能召来三只银翼海鸟的骨灰叫什么？", "召唤两名铜盔枪兵的骨灰",
    "哪种骨灰能召唤一对扔黑油罐的海鸟？", "哪种骨灰能召唤三头扔冰晶瓶的海鸟？",
    "能召来一对铜盔枪兵的骨灰", "哪种骨灰能召唤会投掷冰晶瓶的飞翼卫士？",
    "Which ashes summon seabirds that throw oil jars?", "Which ashes summon a pair of bronze lancers?",
    "哪种骨灰召唤两只海鸟并投掷黑油罐？", "哪种骨灰能召唤两只海鸟并投掷冰晶瓶碎片？",
    "哪种骨灰召来两只海鸟并让敌人投掷冰晶瓶？", "召来两只鸟并投掷冰晶瓶的骨灰",
    "哪种骨灰会召唤两个卫士？", "哪种骨灰会召唤两名敏捷飞翼卫士？",
    "哪种骨灰召来两只海鸟从空中投掷冰晶瓶？", "不会投掷冰晶瓶的两只银翼海鸟是哪种骨灰？",
    "Which spirit ashes summon three silver seabirds?", "Which ashes summon two guards?",
    "Which ashes summon two seabirds that do not throw ice flasks?",
    "Which spirit ashes summon two seabirds that hurl oil jars?",
    "Which ashes summon two winged guards that throw oil jars from the ground?",
    "Which ashes summon two seabirds that throw ice?", "Which ashes summon two bronze lancers?",
])
def test_wrong_or_incomplete_counted_descriptions_do_not_fall_back_to_mentions(ashes, query):
    assert_stopped(ashes.ask(query))


@pytest.mark.parametrize("changes", [
    {"entity_ids": ["other"]}, {"owner_entity_id": "other"}, {"build_id": "different"},
    {"title": "错名"}, {"evidence_kind": "derived"}, {"evidence_strength": "weak"},
    {"withdrawn": True}, {"content_type": "acquisition"}, {"sources": []},
    {"text": "能召唤２只银翼海鸟的灵魂。敌人在远处出现。动作敏捷，会丢掷冰晶瓶。这两只海鸟的感情很好。"},
    {"text": _WING.replace("会丢掷", "不会丢掷")}, {"text": _WING.replace("动作敏捷", "敌人动作敏捷")},
    {"text": _WING.replace("这两只海鸟", "这些海鸟")}, {"text": _WING.replace("能召唤２只", "装备２只")},
])
def test_a_direct_named_source_must_bind_the_count_subject_and_action(ashes, changes):
    ashes.chunks["seabirds"][0].update(changes)
    assert_stopped(ashes.ask(_ASK))


@pytest.mark.parametrize("changes", [
    {"record_ids": ["999"]}, {"revision": ""}, {"table": "GoodsName.fmg"},
    {"dataset": "external"}, {"uses": ["public"]}, {"revoked": True},
])
def test_unverified_record_or_source_is_not_evidence(ashes, changes):
    ashes.chunks["seabirds"][0]["sources"][0].update(changes)
    assert_stopped(ashes.ask(_ASK))


@pytest.mark.parametrize("action", [
    "These spirits are not agile and hurl ice flasks.",
    "Opponents are agile and hurl ice flasks.",
    "Nearby opponents can be seen. They are agile and hurl ice flasks.",
    "Use to summon two windmill spirits. These spirits are agile and hurl ice flasks.",
])
def test_the_actor_cannot_change_after_the_counted_english_subject(ashes, action):
    ashes.chunks["seabirds"][1]["text"] = _BIRDS.replace("These spirits are agile and hurl ice flasks.", action)
    assert_stopped(ashes.ask(_EN_ASK))


def test_conflicting_upgrade_counts_veto_both_languages(ashes):
    base = ashes.chunks["seabirds"][0]
    ashes.chunks["seabirds"].append({**base, "title": base["title"] + "＋５", "text": _WING.replace("２", "３")})
    for query in (_ASK, _EN_ASK, "召唤三只银翼海鸟的骨灰", "哪个骨灰能召唤会投掷冰晶瓶的海鸟？"):
        assert_stopped(ashes.ask(query))


def test_ambiguous_members_and_other_scopes_do_not_inherit_a_match(ashes):
    ashes.add("twin", "另一群海鸟的骨灰", "Other Seabird Ashes", _WING, _BIRDS, dlc=True)
    assert_stopped(ashes.ask("哪个骨灰能召唤会投掷冰晶瓶的海鸟？"))
    assert_stopped(ashes.ask(_ASK))
    assert_target(ashes.ask(_ASK, content_scope="base"), _ASK, "spirit_ash", "seabirds")
    assert_target(ashes.ask(_ASK, allowed_entity_ids={"twin"}), _ASK, "spirit_ash", "twin")
    assert_stopped(ashes.ask(_ASK, allowed_entity_ids={"flask"}))
    assert_stopped(ashes.ask(_ASK, entity_types=("consumable",)))


@pytest.mark.parametrize("query", [
    "冰晶瓶在哪里获得？", "冰晶瓶怎么制作？", "银翼海鸟的骨灰", "Silver Seabird Ashes",
    "骨灰 投掷壶", "冰晶瓶和海鸟的骨灰",
    "Which ashes cost two FP to summon?",
    "召来两只海鸟的骨灰相关任务", "银翼海鸟的骨灰在哪里获取？", "Where do I get Silver Seabird Ashes?",
])
def test_unrelated_or_exact_requests_keep_the_existing_route(ashes, query):
    plan = ashes.ask(query).plan
    assert not plan.diagnostics.get("described_subject")
    assert not plan.diagnostics.get("question_stopped")
    assert not ashes.calls


@pytest.mark.parametrize("option", ["public", "guide", "overlay", "other", "ignored", "manual", "literal"])
def test_does_not_opt_other_readers_or_explicit_constraints_in(ashes, option):
    ashes.public_only = option == "public"
    ashes.is_mod_guide = option == "guide"
    if option == "overlay":
        ashes.manifest["overlay_base"] = "base"
    if option == "other":
        ashes.manifest["dataset_id"] = "different"
    kwargs = {
        "ignored": {"ignored_conditions": ("question",)}, "manual": {"automatic_conditions": False},
        "literal": {"require_all_terms": True},
    }.get(option, {})
    assert not ashes.ask(_ASK, **kwargs).plan.diagnostics.get("described_subject")
    assert not ashes.calls


@pytest.fixture
def named_ashes(ashes):
    ashes.add("coral", "珊瑚海鸟的骨灰", "Coral Seabird Ashes",
              "能召唤珊瑚海鸟的灵魂。\n这只海鸟会跟随船只。",
              "Summons coral seabird spirit.\nUse to summon the spirit of a coral seabird.")
    ashes.add("captain", "“海港卫士”维尔·罗", "Captain Véron",
              "能召唤“海港卫士”维尔·罗的灵魂。", "Summons spirit of Captain Véron.")
    ashes.add("duo", "钟与铃的傀儡", "Bell & Chime Puppets",
              "能召唤钟与铃的灵魂。", "Summons bell & chime spirits.")
    ashes.add("fleet", "先锋队的骨灰", "Vanguard Ashes",
              "能召唤３位银甲哨兵的灵魂。",
              "Summons three silver watchman spirits.\nUse to summon the spirits of three silver watchmen.")
    return ashes


@pytest.mark.parametrize(("query", "target"), [
    ("哪种骨灰能召唤珊瑚海鸟", "coral"), ("可以召来珊瑚海鸟的骨灰叫什么？", "coral"),
    ("哪些骨灰能召唤珊瑚海鸟？", "coral"), ("有能召唤珊瑚海鸟的骨灰吗？", "coral"),
    ("是哪种骨灰可召出银翼海鸟？", "seabirds"), ("能召唤银翼海鸟的骨灰有哪些？", "seabirds"),
    ("哪一个骨灰能召唤出银翼海鸟的灵魂？", "seabirds"), ("能召唤银甲哨兵的是哪种骨灰？", "fleet"),
    ("什么骨灰可以召唤“海港卫士”维尔·罗？", "captain"), ("哪个骨灰召唤海港卫士维尔·罗", "captain"),
    ("哪种骨灰会唤出钟与铃？", "duo"), ("Which spirit ashes summon a coral seabird?", "coral"),
    ("What spirit ash summons the spirit of a coral seabird?", "coral"),
    ("Which ashes summon silver seabirds?", "seabirds"), ("Which ashes summon silver watchmen?", "fleet"),
    ("Which spirit ashes summon silver watchman spirits?", "fleet"),
    ("Which ashes summon Captain Véron?", "captain"), ("Which ashes summon Bell & Chime?", "duo"),
    ("Which ashes summon Bell and Chime?", "duo"),
])
@pytest.mark.parametrize("types", [(), ("spirit_ash",)])
def test_full_object_name_needs_no_count_and_does_not_have_to_be_the_title(named_ashes, query, target, types):
    result = named_ashes.ask(query, entity_types=types, limit=1, retain_results=True)
    assert_target(result, query, "spirit_ash", target)
    assert result.plan.request.limit == 1 and result.plan.request.retain_results
    assert named_ashes.calls == {"entities": 1, "chunks": 1}


@pytest.mark.parametrize("query", [
    "哪种骨灰能召唤海鸟", "哪些骨灰能召唤海鸟", "哪种骨灰能召唤鸟", "哪种骨灰能召唤维尔·罗",
    "哪种骨灰能召唤海港卫士", "哪种骨灰能召唤银翼海鸟和珊瑚海鸟",
    "哪种骨灰能召唤钟", "哪种骨灰能召唤先锋队", "哪种骨灰不能召唤珊瑚海鸟",
    "哪种骨灰能召唤珊瑚海鸟或者银翼海鸟", "哪种骨灰能召唤一只珊瑚海鸟", "哪种骨灰能召唤敏捷的珊瑚海鸟",
    "哪种骨灰能召唤会投掷冰晶瓶的珊瑚海鸟", "Which ashes summon seabirds?", "Which ashes summon a silver seabird?",
    "Which ashes summon Bell?", "Which ashes summon Véron?", "Which ashes summon silver guards?",
    "Which ashes cannot summon a coral seabird?", "Which spirit ashes summon coral seabirds or guards?",
    "Which ashes summon one coral seabird?", "Which ashes summon a nimble coral seabird?",
])
def test_short_names_negation_and_unproven_modifiers_cannot_fall_back_to_words(named_ashes, query):
    assert_stopped(named_ashes.ask(query))


def test_full_name_requires_one_in_scope_member_and_does_not_infer_a_count(ashes):
    query = "哪种骨灰能召唤银翼海鸟"
    chunk = ashes.chunks["seabirds"][0]
    ashes.chunks["seabirds"].append({**chunk, "title": chunk["title"] + "＋６", "text": _WING.replace("２", "４")})
    assert_target(ashes.ask(query), query, "spirit_ash", "seabirds")
    assert_stopped(ashes.ask("哪种骨灰能召唤两只银翼海鸟"))
    assert_stopped(ashes.ask("Which ashes summon two silver seabirds?"))
    ashes.add("twin", "另一群鸟的骨灰", "Other Birds", _WING, _BIRDS, dlc=True)
    for text in (query, "Which ashes summon silver seabirds?"):
        assert_stopped(ashes.ask(text))
        assert_target(ashes.ask(text, content_scope="base"), text, "spirit_ash", "seabirds")
        assert_target(ashes.ask(text, allowed_entity_ids={"twin"}), text, "spirit_ash", "twin")
        assert_stopped(ashes.ask(text, entity_types=("consumable",)))


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("invalid", [
    {"title": "wrong"}, {"build_id": "other"}, {"owner_entity_id": "other"}, {"entity_ids": ["flask"]},
    {"withdrawn": True}, {"evidence_strength": "weak"}, {"game_version": "other"}, {"is_dlc": True},
    {"sequence_count": 2}, {"sequence_index": 1},
    {"sources": []}, {"content_type": "acquisition"}, {"language": "other"}, {"text": "Other\n\n" + _WING},
])
def test_only_the_named_members_own_same_language_text_can_prove_the_object(ashes, language, invalid):
    zh = language == "zh"
    ashes.chunks["seabirds"][0 if zh else 1].update(invalid)
    assert_stopped(ashes.ask("哪种骨灰能召唤银翼海鸟" if zh else "Which ashes summon silver seabirds?"))


@pytest.mark.parametrize("edit", [
    {"dataset": "eldenring-api"}, {"record_ids": ["999"]}, {"revision": "unknown"},
    {"table": "GoodsName.fmg+GoodsInfo.fmg"}, {"revoked": True}, {"game_version": "other"},
])
def test_named_object_does_not_rely_on_the_title_or_an_unavailable_caption(ashes, edit):
    ashes.chunks["seabirds"][1]["sources"][0].update(edit)
    assert_stopped(ashes.ask("Which ashes summon silver seabirds?"))


@pytest.mark.parametrize(("index", "body", "query"), [
    (0, "敌人能召唤珊瑚海鸟的灵魂。", "哪种骨灰能召唤珊瑚海鸟"),
    (0, "能召唤珊瑚海鸟的灵魂？", "哪种骨灰能召唤珊瑚海鸟"),
    (0, "能召唤珊瑚海鸟的灵魂。不能召唤珊瑚海鸟的灵魂。", "哪种骨灰能召唤珊瑚海鸟"),
    (1, "Enemies summon a coral seabird.", "Which ashes summon a coral seabird?"),
    (1, "Summons coral seabird spirit?", "Which ashes summon a coral seabird?"),
    (1, "Summons coral seabird spirit. Cannot summon a coral seabird.", "Which ashes summon a coral seabird?"),
    (1, "Summons coral seabird spirit. An old tale. A different spell. Use to summon an owl.",
     "Which ashes summon an owl?"),
])
def test_denials_or_narrative_mentions_do_not_name_a_summon(named_ashes, index, body, query):
    native = named_ashes.chunks["coral"][index]
    native["text"] = native["title"] + "\n\n" + body
    assert_stopped(named_ashes.ask(query))


@pytest.mark.parametrize("mode", ["valid", "bad_link", "bad_owner", "overflow"])
def test_english_name_scan_is_bounded_and_scoped(named_ashes, mode):
    def search(terms, *, entity_types, allowed_entity_ids, limit, content_scope):
        named_ashes.calls["fts"] += 1
        assert terms == '"summons" OR "summon"'
        assert entity_types == ("spirit_ash",) and content_scope == "base"
        assert allowed_entity_ids == frozenset({"seabirds", "coral"})
        hit = dict(named_ashes.chunks["coral"][1], matched_entity_type="spirit_ash",
                   matched_entity_id="seabirds" if mode == "bad_owner" else "coral",
                   matched_link_method="exact_name" if mode == "bad_link" else "explicit_entry_owner")
        return [hit] * (limit if mode == "overflow" else 1)

    named_ashes.search_chunks_fts = search
    query = "Which spirit ashes summon a coral seabird?"
    result = named_ashes.ask(query, content_scope="base", allowed_entity_ids={"seabirds", "coral", "flask"})
    if mode == "valid":
        assert_target(result, query, "spirit_ash", "coral")
    else:
        assert_stopped(result)
    assert named_ashes.calls == {"entities": 1, "fts": 1}


@pytest.mark.parametrize("options", [
    {"allow_local_descriptions": False}, {"ignored_conditions": ("question",)}, {"automatic_conditions": False},
    {"require_all_terms": True}, {"filters": {"theme": "海鸟"}},
])
def test_only_automatic_local_requests_can_use_named_summon_proof(named_ashes, options):
    named_ashes.eligible_theme_entities = lambda request, filters: frozenset({"seabirds"})
    for query in ("哪种骨灰能召唤珊瑚海鸟", "Which spirit ashes summon a coral seabird?"):
        plan = named_ashes.ask(query, **options).plan
        assert not plan.diagnostics.get("described_subject")
        if "filters" in options:
            assert plan.request.allowed_entity_ids == frozenset({"seabirds"})
    assert not named_ashes.calls


@pytest.mark.parametrize("query", [
    "召唤珊瑚海鸟的骨灰升级需要什么", "哪个骨灰召唤珊瑚海鸟的支线任务",
    "召唤骨灰", "珊瑚海鸟的骨灰", "Which ashes summon a coral seabird after upgrading?",
])
def test_other_named_questions_do_not_request_a_summon_object(named_ashes, query):
    plan = named_ashes.ask(query).plan
    assert not plan.diagnostics.get("described_subject")
    assert not plan.diagnostics.get("question_stopped")
    assert not named_ashes.calls


@pytest.mark.parametrize(("query", "key"), [
    ("召唤两只银翼海鸟的骨灰在哪里获取？", "seabirds"),
    ("能召来两只银翼海鸟的骨灰怎么入手？", "seabirds"),
    ("能召唤一对海鸟的骨灰在哪儿获取", "seabirds"),
    ("能召唤两只海鸟的骨灰在哪拿？", "seabirds"),
    ("能召唤两只海鸟的骨灰在哪里找？", "seabirds"),
    ("能召唤两只海鸟的骨灰在哪里买？", "seabirds"),
    ("请问在哪里获得能召唤两只海鸟的骨灰？", "seabirds"),
    ("能召唤会投掷冰晶瓶的海鸟的骨灰怎么拿到？", "seabirds"),
    ("能召唤珊瑚海鸟的骨灰在哪里买", "coral"),
    ("Where can I get ashes that summon a coral seabird?", "coral"),
    ("Where can I get a spirit ash that summons a coral seabird?", "coral"),
    ("Where can I get ashes to summon two seabirds?", "seabirds"),
    ("Where can I buy the spirit ashes that summon two seabirds?", "seabirds"),
    ("Where do I obtain the spirit ashes that summon a pair of seabirds?", "seabirds"),
    ("How can I get Silver Seabird Ashes that summon two silver seabirds?", "seabirds"),
    ("Where can I find the ashes that summon seabirds that throw ice flasks?", "seabirds"),
])
def test_acquisition_keeps_the_proven_summon_without_an_unverified_route(named_ashes, query, key):
    result = named_ashes.ask(query)
    assert_target(result, query, "spirit_ash", key)
    assert result.plan.intent_name == "exact_entity" and result.routes is None
    assert not result.conditions.get("route")
    assert not any(item["id"] == "route:method" for item in result.conditions.get("applied", ()))
    assert "未核实" in result.conditions["notices"][0]
    assert "could not verify" in result.conditions["notices_en"][0]


@pytest.mark.parametrize("query", [
    "能召唤三只银翼海鸟的骨灰在哪儿获取？", "能召唤三只银翼海鸟的骨灰在哪儿获取",
    "能召唤两只珊瑚海鸟的骨灰怎么购买？", "哪里获得召唤海鸟的骨灰？",
    "能召唤两只投掷黑油罐的海鸟的骨灰怎么获得？", "不能召唤两只银翼海鸟的骨灰在哪里获取？",
    "能召唤三只银翼海鸟的骨灰能在哪里获取？", "能召唤三只银翼海鸟的骨灰在哪儿掉落？",
    "能召唤两只海鸟的骨灰在白港哪里取得？", "哪个商人卖能召唤三只海鸟的骨灰？",
    "Where can I get the Silver Seabird Ashes that summon three seabirds?",
    "Where do I find the Bronze Lancer Ashes that summon two seabirds?",
    "Where can I get the spirit ashes that summon two coral seabirds?",
    "Where can I buy ashes that summon two seabirds throwing oil jars?",
    "Where can I get the Silver Seabird Ashes that do not summon two seabirds?",
    "Where do I obtain ashes that summon seabirds?",
])
def test_acquisition_never_drops_the_count_action_or_explicit_item(named_ashes, query):
    for types in ((), ("spirit_ash",)):
        assert_stopped(named_ashes.ask(query, entity_types=types))


def test_source_question_respects_scope_filters_and_manual_search(ashes):
    query = "能召唤两只银翼海鸟的骨灰在哪里获取？"
    ashes.eligible_theme_entities = lambda request, filters: frozenset({"other"})
    for options in ({"automatic_conditions": False}, {"ignored_conditions": ("question",)},
                    {"require_all_terms": True}, {"filters": {"theme": "卫士"}}, {"allow_local_descriptions": False}):
        result = ashes.ask(query, **options)
        assert not result.plan.diagnostics.get("described_subject")
        if "filters" in options:
            assert result.plan.request.allowed_entity_ids == {"other"}
        if "allow_local_descriptions" in options:
            assert_stopped(result)
    assert not ashes.calls
    assert_stopped(ashes.ask(query, entity_types=("ash_of_war",)))
    assert_stopped(ashes.ask(query, content_scope="dlc"))
    assert_stopped(ashes.ask(query, allowed_entity_ids={"other"}))


@pytest.fixture
def mounted_ashes(ashes):
    detail = ashes.detail
    detail.build_id = "detail"
    detail.entities = {key: {**row, "build_id": detail.build_id} for key, row in ashes.entities.items()}
    detail.chunks = deepcopy(ashes.chunks)
    for chunks in detail.chunks.values():
        for row in chunks:
            row["build_id"] = detail.build_id
    detail.get_entities_many = lambda ids: {key: detail.entities[key] for key in ids}
    detail.chunks_for_evidence = lambda ids, **kw: {key: detail.chunks[key] for key in ids}
    for reader in (ashes, detail):
        reader.routes = [{
            "build_id": reader.build_id, "entity_id": "seabirds", "source_record_id": "11",
            "local_param_row_id": "22", "acquisition_id": "er-ap:11:22:seabirds", "acquisition_type": "pickup",
            "region": "Harbor", "location": "Harbor :: Silver Seabird Ashes - near the pier",
            "verification_status": "verified_item_id_with_derived_region",
            "source_refs": [
                {"source_id": source, "kind": "fact", "revision": revision, "game_version": DETAIL_GAME_VERSION,
                 "license": "local", "usage_restrictions": "local"}
                for source, revision in (("local_regulation", "sha256:" + "a" * 64),
                                         ("er_archipelago_locations", "b" * 40))
            ],
        }]
        reader.acquisitions_for_entities = lambda ids, repo=reader: {"seabirds": repo.routes}
    return ashes


@pytest.mark.parametrize("query", [
    "能召唤两只银翼海鸟的骨灰在哪里获得？", "能召唤银翼海鸟的骨灰在哪儿获取？",
    "Where can I get the ashes that summon two seabirds?",
    "Where can I pick up Silver Seabird Ashes that summon two silver seabirds?",
])
def test_direct_acquisition_is_limited_to_the_single_verified_member_and_route(mounted_ashes, query):
    for reader in (mounted_ashes, mounted_ashes.detail):
        reader.routes.append({**reader.routes[0], "acquisition_id": "pending", "verification_status": "pending_region"})
    result = mounted_ashes.ask(query)
    assert_target(result, query, "spirit_ash", "seabirds")
    assert result.plan.intent_name == "acquisition" and result.plan.channels == ("exact", "structured")
    assert result.routes.by_owner == {"seabirds": ("er-ap:11:22:seabirds",)}
    assert result.routes.all_acquisitions == {"pending", "er-ap:11:22:seabirds"}


def test_pickup_cannot_answer_a_purchase_or_varying_quantity(mounted_ashes):
    for query in ("能召唤两只银翼海鸟的骨灰在哪里购买？", "Where can I buy ashes that summon two seabirds?"):
        result = mounted_ashes.ask(query)
        assert_target(result, query, "spirit_ash", "seabirds")
        assert not result.routes and not result.conditions.get("route")
        assert "未核实" in result.conditions["notices"][0]
    base = mounted_ashes.chunks["seabirds"][0]
    mounted_ashes.chunks["seabirds"].append({**base, "title": base["title"] + "+6", "text": _WING.replace("２", "３")})
    assert_stopped(mounted_ashes.ask("能召唤两只银翼海鸟的骨灰在哪获取？"))
    assert_stopped(mounted_ashes.ask("Where do I get ashes that summon two seabirds?"))


def test_reclassified_route_with_extra_sources_does_not_inherit_the_original_jump(mounted_ashes):
    query = "能召唤两只银翼海鸟的骨灰在哪里获得？"
    assert mounted_ashes.ask(query).routes
    for reader in (mounted_ashes, mounted_ashes.detail):
        record = reader.routes[0]
        record["acquisition_type"] = "chest"
        record["source_refs"].append({**record["source_refs"][1], "source_id": "p10_archipelago_vanilla_tables"})
    result = mounted_ashes.ask(query)
    assert_target(result, query, "spirit_ash", "seabirds")
    assert not result.routes and result.plan.intent_name == "exact_entity" and result.conditions["notices"]


@pytest.mark.parametrize("failure", [
    "different_build", "different_item", "no_text", "other_text", "different_route", "pending", "removed",
    "no_source", "price", "missing_record",
])
def test_unproven_acquisition_still_opens_only_the_verified_entry(mounted_ashes, failure):
    detail = mounted_ashes.detail
    if failure == "different_build":
        detail.manifest["rag_baseline"]["database_sha256"] = "b" * 64
    elif failure == "different_item":
        detail.entities["seabirds"]["game_id"] = "Goods:999"
    elif failure == "no_text":
        detail.chunks["seabirds"] = []
    elif failure == "other_text":
        detail.chunks["seabirds"][0]["text"] = _WING.replace("２", "３")
    elif failure == "different_route":
        detail.routes[0]["location"] += " on the island"
    elif failure == "missing_record":
        detail.routes.clear()
    else:
        for reader in (mounted_ashes, detail):
            reader.routes[0].update({
                "pending": {"verification_status": "pending_region"}, "removed": {"withdrawn": True},
                "no_source": {"source_refs": []}, "price": {"requirements": [{"quantity": 200}]},
            }[failure])
    query = "能召唤两只银翼海鸟的骨灰在哪里获得？"
    result = mounted_ashes.ask(query)
    assert_target(result, query, "spirit_ash", "seabirds")
    assert result.plan.intent_name == "exact_entity" and not result.routes
    assert result.conditions["notices"] and result.conditions["notices_en"]


@pytest.fixture
def war_ashes(named_ashes):
    named_ashes.add("tide", "战灰：唤起海潮", "Ash of War: Tidal Surge",
                    "挥动武器，在身边唤起海潮。", "Swing the blade to summon a tidal surge.", kind="ash_of_war")
    named_ashes.add("flash", "战灰：寒光", "Ash of War: Cold Light",
                    "召唤霜雾。", "Summon frost mist.", kind="ash_of_war")
    named_ashes.add("pierce", "战灰：重击", "Ash of War: Impact",
                    "击打地面。", "Strike the ground with force.", kind="ash_of_war")
    return named_ashes


@pytest.mark.parametrize("query", [
    "Which Ash of War summons two seabirds?", "Which Ashes of War summon two seabirds?",
    "哪种战灰能召唤珊瑚海鸟", "Which Ashes of War summon a coral seabird?",
    "哪种战灰能召唤两个海鸟？", "能召唤两只海鸟的战灰", "哪种战灰能召唤两只海潮鹰？",
    "哪种战灰能召唤海潮鹰？", "Which Ash of War summons two tidal surges?",
    "能召唤两只海鸟的战灰怎么获得？", "Where do I get an Ash of War that summons two seabirds?",
    "Which Ash of War summons an imp?",
])
def test_war_summons_do_not_switch_to_spirits_or_drop_a_modifier(war_ashes, query):
    for types in ((), ("ash_of_war",), ("spirit_ash",)):
        assert_stopped(war_ashes.ask(query, entity_types=types))


@pytest.mark.parametrize(("query", "key"), [
    ("召唤海潮的战灰", "tide"), ("哪种战灰能召唤海潮？", "tide"),
    ("Which Ash of War summons a tidal surge?", "tide"),
    ("哪种战灰能召唤霜雾?", "flash"), ("Which Ashes of War summon frost mist?", "flash"),
])
def test_war_effects_stay_in_the_selected_class_and_scope(war_ashes, query, key):
    result = war_ashes.ask(query)
    assert result.stopped is None and not result.plan.diagnostics.get("described_subject")
    assert result.plan.request.entity_types == ("ash_of_war",)
    assert result.plan.request.allowed_entity_ids == {key}
    assert_stopped(war_ashes.ask(query, allowed_entity_ids={"seabirds"}))
    assert_stopped(war_ashes.ask(query, entity_types=("spirit_ash",)))


@pytest.mark.parametrize("query", [
    "能召唤一股海潮的战灰", "召唤海潮的战灰在哪里获得？",
    "Where can I get the Ash of War that summons a tidal surge?",
])
def test_war_title_does_not_imply_a_count_or_location(war_ashes, query):
    result = war_ashes.ask(query)
    assert result.plan.request.allowed_entity_ids == {"tide"}
    assert result.plan.intent_name != "acquisition" and not result.routes
    assert result.conditions["notices"] and result.conditions["notices_en"]


@pytest.mark.parametrize("edit", [
    {"build_id": "elsewhere"}, {"withdrawn": True}, {"entity_ids": ["seabirds"]},
    {"text": "不能召唤霜雾。"}, {"text": "召唤霜雾巨人。"}, {"sources": []},
])
def test_war_effect_outside_the_title_requires_its_own_affirmative_text(war_ashes, edit):
    war_ashes.chunks["flash"][0].update(edit)
    assert_stopped(war_ashes.ask("哪种战灰能召唤霜雾？"))


def test_war_lookup_preserves_explicit_constraints_without_rewriting_other_libraries(war_ashes):
    query = "哪种战灰能召唤霜雾？"
    for options in ({"automatic_conditions": False}, {"ignored_conditions": ("question",)}, {"require_all_terms": True}):
        result = war_ashes.ask(query, allowed_entity_ids={"tide"}, **options)
        assert result.plan.request.allowed_entity_ids == {"tide"}
        assert result.plan.request.entity_types == ("ash_of_war",)
    war_ashes.manifest["dataset_id"] = "different"
    assert not war_ashes.ask(query).plan.diagnostics.get("question_stopped")
    assert not war_ashes.calls


def test_summoned_follower_does_not_replace_real_character_relationships(ashes):
    ashes.add("attendant", "随从的骨灰", "Page Ashes", "能召唤随从的灵魂。", "Summons page spirit.")
    ashes.add("lord", "银港领主", "Harbor Lord", kind="character")

    def aliases(text, **kwargs):
        return [{"entity_id": "lord"}] if text in ("银港领主", "harbor lord") else []

    ashes.find_alias_matches = aliases
    query = "哪种骨灰能召唤随从"
    result = ashes.ask(query)
    assert_target(result, query, "spirit_ash", "attendant")
    assert not result.plan.relationship_enabled
    for text in ("银港领主的随从有谁？", "Who are the followers of Harbor Lord?"):
        plan = ashes.ask(text).plan
        assert plan.relationship_enabled
        assert plan.diagnostics["relation_scope"] == {"role": "followers", "subject_ids": ("lord",)}
        assert not plan.diagnostics.get("described_subject")
    assert not ashes.ask("银港领主").plan.diagnostics.get("described_subject")


@pytest.fixture
def places():
    rows = Catalogue()
    for key, zh, en in (
        ("region", "星辉高地", "Starlit Heights"), ("lake", "辰光湖", "Dawn Lake"),
        ("east", "辰光湖（东岸）", "Eastern Dawn Lake Shore"), ("north", "辰光湖（北岸）", "Northern Dawn Lake Shore"),
        ("south", "辰光湖南方", "Dawn Lake South"), ("shore", "辰光湖（湖边）", "Dawn Lake Shore"),
        ("swamp", "蓝岩沼泽", "Blue Rock Swamp"), ("inner", "蓝岩沼泽（深处）", "Inner Blue Rock Swamp"),
        ("bank", "蓝岩沼泽（南岸）", "Southern Blue Rock Swamp Bank"),
        ("depths", "月影墓（深处）", "Moon Tomb Depths"), ("center", "蓝岩沼泽中心地", "Heart of Blue Rock Swamp"),
        ("stream", "风铃河（下游）", "Windchime River Downstream"), ("well", "风铃河井底", "Windchime River Well Depths"),
        ("gate", "风铃河内门", "Inner Windchime River Gate"), ("river", "风铃河（岸边）", "Windchime River Bank"),
    ):
        rows.add(key, zh, en, kind="location")
    rows.region_links = [{"relation": "contains", "entity_id": "east", "name": "辰光湖（东岸）"}]
    return rows


@pytest.mark.parametrize(("query", "target"), [
    ("辰光湖东侧的湖岸叫什么？", "east"), ("辰光湖的北岸在地图上叫什么？", "north"),
    ("辰光湖的湖边是哪一处？", "shore"), ("辰光湖的南方", "south"),
    ("蓝岩沼泽南端的水岸在资料中对应哪里？", "bank"), ("蓝岩沼泽内部最深处的区域名称是什么？", "inner"),
    ("月影墓最深处的地名是什么？", "depths"), ("风铃河的下游叫什么？", "stream"),
    ("风铃河的岸边是哪一处？", "river"), ("What is the east shore of Dawn Lake called?", "east"),
    ("northern shore of Lake Dawn", "north"),
    ("Which location is on the south bank of the Swamp of Blue Rock?", "bank"),
    ("What is the inner area of the Blue Rock Swamp called?", "inner"), ("depths of the Moon Tomb", "depths"),
    ("What is downstream on the Windchime River?", "stream"), ("the bank of Windchime River", "river"),
])
@pytest.mark.parametrize("types", [(), ("location",)])
def test_exact_named_feature_and_position_replace_the_parent_mention(places, query, target, types):
    assert_target(places.ask(query, entity_types=types), query, "location", target)
    assert places.calls == {"entities": 1, "chunks": 1}


@pytest.mark.parametrize("query", [
    "辰光湖的南岸是哪处？", "辰光湖的东北岸在哪？", "辰光湖北侧的河岸叫什么？",
    "辰光湖东边的教堂叫什么？", "辰光湖南方的水边", "辰光湖的有毒东岸位于哪里？",
    "星辉高地有毒湖东岸", "星辉高地的腐败沼泽南岸在哪？", "泥泞沼泽南端的水岸",
    "星辉高地的有毒沼泽南岸对应的赐福", "辰光湖东岸的赐福是哪处？",
    "蓝岩沼泽东岸是哪处？", "风铃河深处对应哪里？", "风铃河的上游在地图上叫什么？",
    "Which site is on the western shore of Dawn Lake?", "the northeast shore of Lake Dawn",
    "not the northern shore of Dawn Lake", "the north bank of Blue Rock Swamp",
    "depths of Windchime River", "upstream on Windchime River", "the eastern river bank of Dawn Lake",
])
def test_unproven_terrain_direction_and_position_are_not_guessed(places, query):
    assert_stopped(places.ask(query, entity_types=("location",)))


def test_a_partial_geography_section_proves_only_its_exact_direct_link(places):
    query = "星辉高地的湖东岸是哪处？"
    assert_target(places.ask(query), query, "location", "east")
    assert places.calls == {"entities": 1, "chunks": 1, "geography": 1}
    assert_stopped(places.ask("星辉高地的湖北岸是哪处？"))
    places.region_links[0]["relation"] = "nearby"
    assert_stopped(places.ask(query))
    places.region_links[0].update(relation="contains", name="辰光湖（北岸）")
    assert_stopped(places.ask(query))


@pytest.mark.parametrize("field", ["build_id", "database_sha256", "detail_game_version"])
def test_geography_must_be_bound_to_the_selected_build(places, field):
    key = "options" if field == "detail_game_version" else "rag_baseline"
    places.detail.manifest[key][field] = "mismatch"
    assert_stopped(places.ask("星辉高地的湖东岸"))
    assert not places.calls["geography"]


def test_same_title_needs_a_shared_identity_or_a_unique_in_scope_member(places):
    query = "月影墓的深处叫什么？"
    places.add("second", "月影墓（深处）", "Moon Tomb Depths", kind="location")
    assert_stopped(places.ask(query))
    assert_target(places.ask(query, allowed_entity_ids={"second"}), query, "location", "second")
    for key in ("second", "depths"):
        places.entities[key]["identity_id"] = "same-place"
    assert_target(places.ask(query), query, "location", "second", "depths")
    assert_stopped(places.ask(query, content_scope="dlc"))
    assert_stopped(places.ask(query, allowed_entity_ids=frozenset()))


def test_location_name_needs_its_own_record_and_english_source(places):
    places.entities["east"]["source_refs"] = []
    assert_stopped(places.ask("eastern shore of Dawn Lake"))
    places.chunks["east"][0]["sources"][0]["record_ids"] = ["999"]
    assert_stopped(places.ask("辰光湖的东岸"))


def test_waterbody_type_may_be_explicit_only_in_the_paired_chinese_title(places):
    places.entities["inner"]["name_en"] = "Inner Blue Rock"
    query = "What is the inner area of the Swamp of Blue Rock called?"
    assert_target(places.ask(query), query, "location", "inner")
    assert_stopped(places.ask("depths of Blue Rock Lake"))


@pytest.mark.parametrize("query", [
    "辰光湖（东岸）", "Northern Dawn Lake Shore", "蓝岩沼泽", "风铃河的岸边可以捡到什么？",
    "Where do I get a flask on the eastern shore of Dawn Lake?", "哪里获取冰晶瓶，在辰光湖北岸？",
    "那把剑的位置在蓝岩沼泽深处",
])
def test_exact_names_and_questions_about_other_targets_keep_their_plan(places, query):
    assert not places.ask(query).plan.diagnostics.get("described_subject")
    assert not places.calls


_SWAMP = "星辉高地的腐败沼泽南岸是哪处？"
_SOURCE = "The rot seeps from the Swamp of Blue Rock."


@pytest.fixture
def waters(places):
    places.entities["swamp"]["name_en"] = "Swamp of Blue Rock"
    places.region_links.append({"relation": "contains", "name": "蓝岩沼泽（南岸）", "entity_id": "bank"})
    places.add("sample", "矿石样本", "Ore Sample", english=_SOURCE, kind="material")
    detail = places.detail
    detail.build_id = "synthetic-detail"
    detail.entity_edits, detail.evidence_edits = {}, {}

    def fts(terms, *, limit, entity_types, content_scope, allowed_entity_ids):
        places.calls["fts"] += 1
        assert terms in ('"rot" AND "swamp"', '"rot" AND "lake"', '"rot" AND "river"')
        assert 1 < limit <= 40
        return [
            {"matched_entity_id": key, "matched_entity_type": row["entity_type"],
             "matched_link_method": "explicit_entry_owner", **chunk}
            for key, row in places.entities.items() if row["entity_type"] in entity_types
            and (allowed_entity_ids is None or key in allowed_entity_ids)
            and content_scope_allows(row["is_dlc"], content_scope) for chunk in places.chunks[key]
        ][:limit]

    def entities(ids):
        places.calls["detail_entities"] += 1
        return {key: {**places.entities[key], "build_id": detail.build_id, **detail.entity_edits.get(key, {})}
                for key in ids}

    def evidence(ids):
        places.calls["detail_evidence"] += 1
        return {
            chunk["evidence_id"]: {**chunk, "build_id": detail.build_id, **detail.evidence_edits.get(key, {})}
            for key, chunks in places.chunks.items() for chunk in chunks if chunk["evidence_id"] in ids
        }

    places.search_chunks_fts = fts
    detail.get_entities_many, detail.get_evidence_many = entities, evidence
    return places


@pytest.mark.parametrize("query", [
    _SWAMP, "星辉高地腐败沼泽南端的水岸", "腐败湖沼的南侧水边对应哪一处？", "腐败沼泽南方的水岸",
    "Which location is on the southern bank of the rot swamp in Starlit Heights?",
    "south shore of the rot swamp",
])
@pytest.mark.parametrize("types", [(), ("location",)])
def test_named_qualifier_resolves_only_the_shore_and_batches_its_sources(waters, query, types):
    waters.add("second", "矿石碎片", "Ore Shard", english="Rot permeates the Swamp of Blue Rock.", kind="item")
    result = waters.ask(query, entity_types=types, limit=1, retain_results=True)
    assert_target(result, query, "location", "bank")
    assert result.plan.request.limit == 1 and result.plan.request.retain_results
    assert waters.calls == Counter({
        "entities": 2, "chunks": 1, "detail_entities": 1, "detail_evidence": 1, "fts": 1,
        "geography": int("星辉高地" in query or "Starlit Heights" in query),
    })


@pytest.mark.parametrize(("query", "text", "target"), [
    ("腐败湖东岸", "Dawn Lake is filled with rot.", "east"),
    ("腐败湖的北侧水岸", "The rot bubbles up from Dawn Lake, and spreads across the valley.", "north"),
    ("the northern shore of the scarlet rot lake", "Scarlet rot taints Dawn Lake.", "north"),
    ("猩红腐败沼泽南岸", "The scarlet rot flows from the Swamp of Blue Rock.", "bank"),
])
def test_other_names_directions_and_predicates(waters, query, text, target):
    waters.chunks["sample"][0]["text"] = "Ore Sample\n\n" + text
    assert_target(waters.ask(query), query, "location", target)


@pytest.mark.parametrize("query", [
    "星辉高地的有毒湖沼南侧", "星辉高地 泥泞湖沼南方", "星辉高地的腐败湖沼南部",
    "星辉高地腐败湖沼南北两侧", "星辉高地有毒湖沼西侧在什么地方",
    "星辉高地的泥泞沼地北端", "星辉高地有毒湖泊南侧", "星辉高地腐败湿地东北方",
    "星辉高地腐败湖沼南侧还是北侧", "星辉高地不腐败的沼泽南岸", "泥泞的腐败沼泽南岸",
    "腐败湖沼的南侧湖岸", "腐败沼泽的东岸", "腐败沼泽的南岸赐福", "腐败湖沼的南岸还是北岸",
    "腐败沼泽南岸发生战斗的地点叫什么？", "失落高地腐败湖沼南岸", "猩红腐败沼泽南岸",
    "the southern side of a muddy swamp in Starlit Heights", "the south bank of a toxic swamp",
    "the south bank of the rot swamp in Fallen Heights", "the southern shore of the Swamp of Rot",
    "the southern shore of the scarlet rot swamp", "not the southern shore of the rot swamp",
])
def test_unproven_water_qualifiers_do_not_fall_back_to_loose_words(waters, query):
    assert_stopped(waters.ask(query))


@pytest.mark.parametrize("ending", ["在哪儿", "在什么地方", "位于哪儿", "在何处", "的位置在哪里", "是在哪儿"])
def test_location_question_endings_keep_all_bank_conditions(waters, ending):
    for subject in ("蓝岩沼泽南岸", "星辉高地的腐败沼泽南岸"):
        query = subject + ending + "？"
        assert_target(waters.ask(query), query, "location", "bank")
    for subject in ("蓝岩沼泽北岸", "星辉高地的有毒沼泽南岸", "星辉高地的泥泞湖沼南侧"):
        assert_stopped(waters.ask(subject + ending + "？"))


@pytest.mark.parametrize("wrapper", [
    "Where is the {}?", "Where's the {}?", "Where is the {} located?",
    "Where on the map is the {}?", "Where can I find the {}?", "What is the location of the {}?",
])
def test_english_location_wrappers_keep_the_bank_as_the_subject(waters, wrapper):
    for subject in ("south shore of Blue Rock Swamp", "southern bank of the rot swamp in Starlit Heights"):
        query = wrapper.format(subject)
        assert_target(waters.ask(query), query, "location", "bank")
    for subject in ("north shore of Blue Rock Swamp", "south bank of the toxic swamp in Starlit Heights",
                    "southern river bank of Blue Rock Swamp"):
        assert_stopped(waters.ask(wrapper.format(subject)))


@pytest.mark.parametrize("query", [
    "星辉高地在哪儿？", "那把剑的位置在蓝岩沼泽南岸", "蓝岩沼泽南岸的材料在哪儿取得？",
    "Where is Blue Rock Swamp?", "Where can I find an ore sample on the south shore of Blue Rock Swamp?",
    "Where is the weapon on the north bank of Blue Rock Swamp?",
])
def test_where_does_not_turn_unrelated_subjects_into_positions(waters, query):
    plan = waters.ask(query).plan
    assert not plan.diagnostics.get("described_subject")
    assert not waters.calls["fts"]


@pytest.mark.parametrize("query", ["星辉高地", "星辉高地 泥泞湖沼", "有毒湖沼", "rot swamp", "muddy marsh"])
def test_ordinary_keywords_keep_their_plan(waters, query):
    assert not waters.ask(query).plan.diagnostics.get("question_stopped")
    assert not waters.calls


@pytest.mark.parametrize("option", [
    {"automatic_conditions": False}, {"ignored_conditions": ("question",)}, {"require_all_terms": True},
    {"allow_local_descriptions": False},
])
def test_cancelling_conditions_keeps_manual_lookup(waters, option):
    for query in (_SWAMP, "星辉高地的有毒湖沼南侧"):
        plan = waters.ask(query, **option).plan
        assert not plan.diagnostics.get("question_stopped")
        assert not plan.diagnostics.get("described_subject")
    assert not waters.calls


@pytest.mark.parametrize("statement", [
    "Rot collects here. The Swamp of Blue Rock is nearby.",
    "Rot seeps from the Swamp of Blue.", "Rot seeps from Blue Rock Swamp.",
    "Rot seeps from the Swamp of Blue Rock Heights.", "Rot flows into the Swamp of Blue Rock.",
    "Rot seeps from the hills north of the Swamp of Blue Rock.",
    "The Swamp of Blue Rock is unaffected by rot.", "Rot never flows from the Swamp of Blue Rock.",
    "Could rot flow from the Swamp of Blue Rock?", "Rot seeps from the Swamp of Blue Rock?",
    "The villagers think that rot seeps from the Swamp of Blue Rock.",
    "It is a lie that\nrot seeps from the Swamp of Blue Rock.",
    "Rot seeps from the Swamp of Blue Rock, and not from the marsh.",
    "The rot seeps from the Swamp of Blue Rock, and this is false.",
    "The rot seeps from the Swamp of Blue Rock, and the River of Windchime.",
    "Rot seeps from the Swamp of Blue Rock. There is no rot in the Swamp of Blue Rock.",
    "Poison bubbles up from the Swamp of Blue Rock. This item causes rot.",
])
def test_qualifier_requires_a_direct_affirmative_statement_about_the_complete_name(waters, statement):
    waters.chunks["sample"][0]["text"] = "Ore Sample\n\n" + statement
    assert_stopped(waters.ask(_SWAMP))


def test_an_independent_native_contradiction_vetoes_a_positive_match(waters):
    waters.add("denial", "旧样本", "Old Sample", kind="consumable",
               english="The Swamp of Blue Rock is free of rot.")
    assert_stopped(waters.ask(_SWAMP))
    assert waters.calls["fts"] == waters.calls["detail_evidence"] == 1


def test_an_item_effect_cannot_supply_a_stronger_water_qualifier(waters):
    waters.chunks["sample"][0]["text"] = "Ore Sample\n\nCauses scarlet rot.\n\n" + _SOURCE
    assert_target(waters.ask(_SWAMP), _SWAMP, "location", "bank")
    assert_stopped(waters.ask("猩红腐败沼泽南岸"))
    assert_stopped(waters.ask("the southern shore of the scarlet rot swamp"))


@pytest.mark.parametrize("edits", [
    {"matched_entity_id": None}, {"matched_entity_id": "swamp"}, {"matched_link_method": "exact_name"},
    {"entity_ids": ["sample", "swamp"]}, {"owner_entity_id": "bank"}, {"build_id": "another"},
    {"evidence_kind": "derived"}, {"evidence_strength": "weak"}, {"language": "zh-CN"},
    {"content_type": "acquisition"}, {"game_version": "other"}, {"title": "Wrong"},
    {"text": "Wrong\n\n" + _SOURCE}, {"withdrawn": True}, {"sources": []}, {"reviewed": False},
])
def test_foreign_or_unowned_fts_text_cannot_prove_a_qualifier(waters, edits):
    waters.chunks["sample"][0].update(edits)
    assert_stopped(waters.ask(_SWAMP))


@pytest.mark.parametrize("edits", [
    {"dataset": "eldenring-api"}, {"dataset": "elden-ring-msg"}, {"table": "GoodsName.fmg+GoodsInfo.fmg"},
    {"revision": ""}, {"record_ids": ["999"]}, {"revoked": True}, {"game_version": "other"},
])
def test_native_description_must_carry_its_own_record_and_revision(waters, edits):
    waters.chunks["sample"][0]["sources"][0].update(edits)
    assert_stopped(waters.ask(_SWAMP))


@pytest.mark.parametrize(("key", "other_table"), [
    ("sample", "PlaceName.fmg"), ("swamp", "GoodsCaption.fmg"), ("bank", "WeaponName.fmg"),
])
def test_a_matching_record_number_cannot_authorize_another_namespace(waters, key, other_table):
    source = waters.chunks[key][0]["sources"][0]
    source["table"] += "+" + other_table
    assert_stopped(waters.ask(_SWAMP))


@pytest.mark.parametrize("edits", [
    {"build_id": "different"}, {"evidence_id": "different"}, {"chunk_id": "different"},
    {"data_version": "different"}, {"content_hash": "different"}, {"rule_version": "different"},
    {"text": "Ore Sample\n\nSome other text."}, {"entity_ids": ["other"]}, {"revoked": True},
    {"evidence_kind": "acquisition"}, {"evidence_strength": "derived"}, {"sources": []},
])
def test_bound_detail_must_confirm_the_same_proof(waters, edits):
    waters.detail.evidence_edits["sample"] = edits
    assert_stopped(waters.ask(_SWAMP))


@pytest.mark.parametrize("key", ["region", "swamp", "bank", "sample"])
def test_each_role_requires_the_same_verified_member_across_builds(waters, key):
    waters.detail.entity_edits[key] = {"game_id": "Place:999"}
    assert_stopped(waters.ask(_SWAMP))
    waters.detail.entity_edits[key] = {"verification_status": "unverified"}
    assert_stopped(waters.ask(_SWAMP))


@pytest.mark.parametrize(("key", "edits"), [
    ("swamp", {"name_en": "Blue Rock River"}), ("bank", {"name_en": "Northern Blue Rock Swamp Bank"}),
    ("bank", {"name_en": "Southern Blue Wood Swamp Bank"}), ("swamp", {"source_refs": []}),
    ("region", {"verification_status": "unverified"}), ("sample", {"entity_type": "location"}),
])
def test_mismatched_bilingual_titles_or_unregistered_roles_abstain(waters, key, edits):
    waters.entities[key].update(edits)
    assert_stopped(waters.ask(_SWAMP))


@pytest.mark.parametrize("key", ["swamp", "bank", "region"])
def test_qualifiers_cannot_disambiguate_distinct_same_name_places(waters, key):
    row = waters.entities[key]
    waters.add("twin", row["name_zh"], row["name_en"], kind="location")
    if key == "bank":
        waters.region_links.append({"relation": "contains", "entity_id": "twin", "name": row["name_zh"]})
    assert_stopped(waters.ask(_SWAMP))
    waters.entities["twin"]["identity_id"] = row["identity_id"] = "shared"
    row["identity_primary"] = True
    targets = ["bank", "twin"] if key == "bank" else ["bank"]
    assert_target(waters.ask(_SWAMP), _SWAMP, "location", *targets)


def test_a_second_waterbody_with_the_same_official_english_name_is_ambiguous(waters):
    waters.add("other", "霜岩沼泽", "Swamp of Blue Rock", kind="location")
    assert_stopped(waters.ask(_SWAMP))


def test_a_registered_water_name_cannot_be_reinterpreted_to_point_at_a_different_parent(waters):
    waters.add("other", "腐败湖", "Lake of Rot", kind="location")
    waters.chunks["sample"][0]["text"] = "Ore Sample\n\nDawn Lake is filled with rot."
    for query in ("腐败湖东岸", "星辉高地的腐败湖东岸", "east shore of the rot lake", "east shore of the Lake of Rot"):
        assert_stopped(waters.ask(query))
    assert not waters.calls["fts"]


@pytest.fixture
def same_water(waters):
    parent = waters.entities["swamp"]
    waters.add("sibling", parent["name_zh"], parent["name_en"], kind="location")
    parent.update(identity_id="water", identity_primary=True)
    waters.entities["sibling"].update(identity_id="water", identity_primary=False)
    return waters


def test_parent_is_the_primary_only_and_does_not_inherit_a_siblings_conflicting_source(same_water):
    same_water.chunks["sibling"][0]["is_dlc"] = True
    for query in (_SWAMP, "腐败湖沼南方的水边", "south shore of the rot swamp"):
        assert_target(same_water.ask(query), query, "location", "bank")
    same_water.chunks["sibling"][0]["is_dlc"] = False
    same_water.chunks["swamp"][0]["is_dlc"] = True
    assert_stopped(same_water.ask(_SWAMP))
    same_water.chunks["swamp"].clear()
    assert_stopped(same_water.ask(_SWAMP))


@pytest.mark.parametrize(("key", "changes"), [
    ("swamp", {"identity_primary": False}), ("sibling", {"identity_primary": True}),
    ("sibling", {"is_dlc": True}), ("sibling", {"name_en": "Blue Stream Swamp"}),
    ("sibling", {"identity_id": "different"}),
])
def test_a_primary_cannot_resolve_conflicts_between_named_parents(same_water, key, changes):
    same_water.entities[key].update(changes)
    assert_stopped(same_water.ask(_SWAMP))
    assert not same_water.calls["fts"]


def test_a_sibling_alone_in_scope_cannot_replace_the_primary(same_water):
    restricted = {"bank", "region", "sibling", "sample"}
    assert_stopped(same_water.ask(_SWAMP, allowed_entity_ids=restricted))
    assert not same_water.calls["fts"]
    assert_target(same_water.ask(_SWAMP, allowed_entity_ids=restricted | {"swamp"}), _SWAMP, "location", "bank")
    same_water.detail.entity_edits["swamp"] = {"identity_primary": False}
    assert_stopped(same_water.ask(_SWAMP))


@pytest.mark.parametrize("edits", [
    {"relation": "nearby"}, {"name": "蓝岩沼泽"}, {"entity_id": "swamp"}, {"withdrawn": True},
])
def test_explicit_region_needs_a_current_direct_link_to_the_shore(waters, edits):
    waters.region_links[-1].update(edits)
    assert_stopped(waters.ask(_SWAMP))
    assert not waters.calls["fts"]


@pytest.mark.parametrize("setting", [
    "public_only", "is_mod_guide", "_closed", "_overlay_mode", "dataset", "profile", "overlay",
])
@pytest.mark.parametrize("reader", ["index", "detail"])
def test_geo_binding_excludes_other_readers(waters, reader, setting):
    repo = waters if reader == "index" else waters.detail
    assert local_original(repo)
    assert bound_geography(waters, waters.detail)
    if setting in {"dataset", "profile", "overlay"}:
        repo.manifest[{"dataset": "dataset_id", "profile": "profile", "overlay": "overlay_base"}[setting]] = "other"
    else:
        setattr(repo, setting, True)
    assert not local_original(repo)
    assert not bound_geography(waters, waters.detail)
    assert not waters.ask("腐败湖沼南岸").plan.diagnostics.get("described_subject")
    assert not waters.calls["fts"]


@pytest.mark.parametrize("field", ["database_sha256", "build_id", "manifest_sha256", "detail_game_version"])
def test_unpaired_index_cannot_qualify_even_without_a_region(waters, field):
    where = "options" if field == "detail_game_version" else "rag_baseline"
    waters.detail.manifest[where][field] = "other"
    assert not bound_geography(waters, waters.detail)
    assert_stopped(waters.ask("腐败湖沼南岸"))
    assert not waters.calls["fts"]


def test_overflow_cannot_hide_a_contradiction_and_scope_is_not_widened(waters):
    assert_stopped(waters.ask(_SWAMP, allowed_entity_ids={"bank"}))
    assert_stopped(waters.ask(_SWAMP, entity_types=("material",)))
    assert_stopped(waters.ask(_SWAMP, content_scope="dlc"))
    assert not waters.calls["fts"]
    assert_stopped(waters.ask(_SWAMP, allowed_entity_ids={"region", "swamp", "bank"}))
    waters.entities["sample"]["is_dlc"] = True
    assert_stopped(waters.ask(_SWAMP, content_scope="base"))
    waters.chunks["sample"] *= 50
    assert_stopped(waters.ask(_SWAMP))
    assert not waters.calls["detail_evidence"]
