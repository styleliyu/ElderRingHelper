"""Scope checks for spelling suggestions, explicit anchors and direct evidence."""

import pytest

from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.exact import ExactRetriever
from elden_rag.retrieval.fuzzy import FuzzyAliasIndex
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.name_terms import current_alias


class Aliases:
    build_id = "active"
    public_only = False

    def __init__(self):
        self.manifest = {"active_build_id": self.build_id}
        self.entity = {"entity_id": "a", "entity_type": "weapon", "name_zh": "青霜长刀", "is_dlc": 0,
                       "build_id": self.build_id, "source_refs": [{"source_id": "text"}]}
        self.alias = {"entity_id": "a", "alias": "青霜长刀", "alias_type": "name_zh",
                      "entity_type": "weapon", "is_dlc": 0}
        self.chunks = ()
        self.lookups = []

    def iter_alias_records(self):
        yield self.alias

    def find_alias_matches(self, query, **kwargs):
        return [{**self.alias, "entity": self.entity}] if query == self.alias["alias"] else []

    def get_entity(self, key):
        return self.entity

    def get_entities_many(self, keys):
        self.lookups.append(tuple(keys))
        return {key: self.entity for key in keys}

    def chunks_for_entity(self, key, **kwargs):
        return self.chunks


@pytest.mark.parametrize("suffix", ["（幽影之地·第1处）", "（啜泣半岛）", "（Crossing）"])
def test_local_place_title_matches_the_same_display_name_in_mentions_and_exact_search(suffix):
    repo = Aliases()
    eid, name = "er:place:6800800", "星光的渡口"
    repo.entity.update(entity_id=eid, entity_type="location", name_zh=name + suffix, name_en="Crossing")
    repo.alias.update(entity_id=eid, alias=name, entity_type="location")
    compact = {key: repo.entity[key] for key in ("entity_id", "name_zh", "name_en")}
    repo.find_alias_mentions = lambda text: [{"entity_id": eid, "alias": name, "alias_type": "name_zh", "entity": compact}]
    repo.non_primary_form_entities = lambda: ()
    assert MentionResolver(repo).resolve(name).entity_anchor_ids == (eid,)
    assert ExactRetriever(repo).retrieve(name, allow_fuzzy=False)


@pytest.mark.parametrize(("entity", "posting"), [
    ({"name_zh": "星光的渡口（井底）"}, {}),
    ({"name_zh": "星光的渡口（未知区域·第1处）"}, {}),
    ({"name_zh": "另一座渡口（幽影之地·第1处）"}, {}),
    ({"name_zh": "星光的渡口（Crossing）", "name_en": "Another"}, {}),
    ({"entity_type": "weapon"}, {}),
    ({"entity_id": "er:weapon:1"}, {"entity_id": "er:weapon:1"}),
    ({"build_id": "old"}, {}),
    ({}, {"withdrawn": True}),
    ({}, {"member_id": "other"}),
    ({}, {"alias": "星光"}),
    ({}, {"alias_type": "name_en"}),
])
def test_place_display_alias_must_not_hide_a_changed_name_or_invalid_owner(entity, posting):
    repo = Aliases()
    eid = "er:place:6800800"
    row = {**repo.entity, "entity_id": eid, "entity_type": "location", "name_zh": "星光的渡口（幽影之地·第1处）",
           "name_en": "Crossing", **entity}
    match = {"entity_id": eid, "alias": "星光的渡口", "alias_type": "name_zh", "entity": row, **posting}
    assert not current_alias(repo, match)


@pytest.mark.parametrize("change", [
    {"withdrawn": True}, {"sources": [{"reviewed": False}]}, {"sources": [{"owner_entity_id": "other"}]},
    {"build_id": "previous"}, {"member_id": "other"},
])
def test_split_names_and_region_require_the_live_posting_before_extracting_a_title(change):
    repo = Aliases()
    repo.find_alias_mentions = lambda text: []
    repo.non_primary_form_entities = lambda: ()
    repo.find_name_contains = lambda text, **kwargs: [{**repo.alias, "entity": repo.entity}] if text == "青霜" else []
    resolver = MentionResolver(repo)
    exact = ExactRetriever(repo)
    region = SearchRequest("宁姆格福 青霜 长刀")
    assert resolver.regional_title(region).ids == {"a"}
    assert exact.retrieve("青霜 长刀", allow_fuzzy=False)
    repo.alias.update(change)
    assert resolver.regional_title(region) is None
    assert not exact.retrieve("青霜 长刀", allow_fuzzy=False)


@pytest.mark.parametrize("fault", ["name", "type", "scope"])
def test_exact_and_mention_official_titles_must_still_describe_the_resolved_member(fault):
    repo = Aliases()
    repo.find_alias_mentions = lambda text: [{**repo.alias, "entity": repo.entity}]
    repo.non_primary_form_entities = lambda: ()
    resolver = MentionResolver(repo)
    exact = ExactRetriever(repo)
    assert resolver.resolve("青霜长刀在哪里").entity_anchor_ids == ("a",)
    assert exact.retrieve("青霜长刀", allow_fuzzy=False)
    repo.entity.update({"name": {"name_zh": "飞雾长枪"}, "type": {"entity_type": "armor"},
                        "scope": {"is_dlc": 1}}[fault])
    assert not resolver.resolve("青霜长刀在哪里").entity_anchor_ids
    assert not exact.retrieve("青霜长刀", allow_fuzzy=False)


@pytest.mark.parametrize("kind", ["fuzzy", "by_id", "region", "single"])
def test_withdrawal_during_lookups_cannot_leave_an_anchor_or_suggestion(kind):
    repo = Aliases()
    repo.find_alias_mentions = lambda text: []
    repo.non_primary_form_entities = lambda: ()
    resolver = MentionResolver(repo)

    def revoked(value):
        repo.manifest["revoked"] = True
        return value

    repo.get_entities_many = lambda keys: revoked({"a": repo.entity})
    if kind == "fuzzy":
        index = FuzzyAliasIndex(repo, ExactRetriever(repo).fuzzy_config)
        assert not index.find(SearchRequest("青箱长刀"))
    elif kind == "by_id":
        assert not resolver.entities_for_ids(("a",))
    elif kind == "region":
        repo.find_name_contains = lambda text, **kwargs: revoked([{**repo.alias, "entity": repo.entity}])
        assert not resolver.regional_title(SearchRequest("宁姆格福 青霜 长刀"))
    else:
        repo.entity["name_zh"] = "霜"
        repo.find_entities_by_alias = lambda value: revoked([repo.entity])
        assert not resolver.whole_name("霜")
    assert repo.manifest["revoked"] is True


@pytest.mark.parametrize("kind", ["exact", "fuzzy", "anchor"])
@pytest.mark.parametrize("change", ["member", "owner", "withdrawn", "source", "build", "manifest", "closed"])
def test_spelling_and_anchors_require_a_current_member(kind, change):
    repo = Aliases()
    exact = ExactRetriever(repo)
    request = SearchRequest({"exact": "青霜长刀", "fuzzy": "青箱长刀", "anchor": "长刀的资料"}[kind],
                            allowed_entity_ids=frozenset({"a"}), content_scope="base")
    args = {"anchor_entity_ids": ("a",)} if kind == "anchor" else {}
    assert [r.entity_id for r in exact.retrieve(request, **args)] == ["a"]
    if change == "manifest":
        repo.manifest["revoked"] = True
    elif change == "closed":
        repo._closed = True
    elif change == "source":
        repo.entity["source_refs"][0]["withdrawn"] = True
    else:
        repo.entity.update({"member": {"member_id": "b"}, "owner": {"entity_id": "b"},
                            "withdrawn": {"withdrawn": True}, "build": {"build_id": "foreign"}}[change])
    assert not exact.retrieve(request, **args)
    assert all(ids in [(), ("a",)] for ids in repo.lookups)


@pytest.mark.parametrize("change", [{"name_zh": "青影长枪"}, {"entity_type": "armor"}, {"is_dlc": 1}])
def test_cached_official_spelling_must_belong_to_the_current_article(change):
    repo = Aliases()
    exact = ExactRetriever(repo)
    assert exact.retrieve("青箱长刀")
    repo.entity.update(change)
    assert not exact.retrieve("青箱长刀")


@pytest.mark.parametrize("query", ["青霜长刀", "青箱长刀"])
def test_revoked_alias_not_in_exact_or_spelling_index(query):
    repo = Aliases()
    repo.alias["revoked"] = True
    assert not ExactRetriever(repo).retrieve(query)


@pytest.mark.parametrize("change", [
    {"revoked": True}, {"sources": [{"withdrawn": True}]}, {"build_id": "other"},
    {"sources": [{"uses": ["display"]}]}, {"member_id": "b"}, {"evidence_id": ""},
    {"sources": [{"owner_entity_id": "b"}]},
])
def test_dead_or_foreign_proof_does_not_consume_the_only_evidence_slot(change):
    repo = Aliases()
    proof = {"evidence_id": "a0", "entity_ids": ["a"], "text": "青霜长刀", "title": "青霜长刀",
             "build_id": "active", "sources": [{"source_id": "one", "uses": ["local"]}]}
    repo.chunks = ({**proof, **change}, {**proof, "evidence_id": "z1"})
    result = ExactRetriever(repo, evidence_limit=1).retrieve("青霜长刀")
    assert result[0].evidence_ids == ("z1",)


@pytest.mark.parametrize("kind", ["character_profile", "item_description"])
def test_named_title_without_a_repeated_heading_still_requires_one_own_verified_body(kind):
    repo = Aliases()
    entity_type = "character" if kind == "character_profile" else "weapon"
    repo.entity.update(entity_type=entity_type, description="来自北方，拥有寒气。")
    owned = {"title": "青霜长刀", "entity_ids": ["a"], "text": repo.entity["description"],
             "evidence_id": "owned", "build_id": "active", "content_type": kind,
             "sources": [{"source_id": "r", "table": "biography" if kind == "character_profile" else "items"}]}
    foreign = [dict(owned, **mutation, evidence_id=f"foreign-{i}") for i, mutation in enumerate((
        {"title": "青霜长刀的主人"}, {"entity_ids": ["b", "a"]}, {"entity_ids": ["b"]},
        {"text": "另一位旅人的故事。"}, {"sources": []}, {"sources": [{"withdrawn": True}]},
    ))]
    exact = ExactRetriever(repo)
    assert exact._evidence_ids("a", repo.entity, chunks=tuple([*foreign, owned])) == ("owned",)
    assert not exact._evidence_ids("a", repo.entity, chunks=(owned,), allow_local_descriptions=False)
    repo.public_only = True
    assert not exact._evidence_ids("a", repo.entity, chunks=(owned,))


@pytest.mark.parametrize("change", ["different_owner", "different_build", "withdrawn", "source", "alias", "reader"])
def test_repository_anchors_are_scoped_before_names_are_removed_from_the_query(change):
    repo = Aliases()
    repo.find_alias_mentions = lambda query: [{**repo.alias, "entity": repo.entity}]
    repo.non_primary_form_entities = lambda: ()
    resolver = MentionResolver(repo)
    assert resolver.resolve("青霜长刀在哪里").entity_anchor_ids == ("a",)
    if change == "alias":
        repo.alias["withdrawn"] = True
    elif change == "reader":
        repo.manifest["revoked"] = True
    else:
        repo.entity.update({
            "different_owner": {"entity_id": "b"}, "different_build": {"build_id": "foreign"},
            "withdrawn": {"revoked": True}, "source": {"source_refs": [{"withdrawn": True}]},
        }[change])
    assert not resolver.resolve("青霜长刀在哪里").entity_anchor_ids
    if change != "alias":
        assert not resolver.entities_for_ids(("a",))


def test_derived_form_cannot_persist_after_same_build_withdrawal():
    repo = Aliases()
    repo.entity.update(name_zh="骑士青霜", identity_id="blue", form_id="knight", identity_primary=False)
    repo.find_alias_mentions = lambda query: ()
    repo.non_primary_form_entities = lambda: (repo.entity,)
    resolver = MentionResolver(repo)
    assert resolver.resolve("名字是青霜的形态").form_anchor_ids == ("a",)
    repo.entity["source_refs"][0]["withdrawn"] = True
    assert not resolver.resolve("名字是青霜的形态").mentions
    repo.entity["source_refs"][0]["withdrawn"] = False
    assert resolver.resolve("名字是青霜的形态").form_anchor_ids == ("a",)
