from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, get_args

import pytest

from elden_rag.application.entry_detail_service import (
    EntryDetailNotFound,
    EntryDetailService,
)
from elden_rag.application import (
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
    SearchService,
)
from elden_rag.domain.entry_detail import (
    DetailContext,
    DetailSectionKind,
    EvidenceItem,
    EvidenceRelatedEntity,
    EntryDetailRequest,
    WeaponSection,
)


def test_each_selectable_section_has_a_typed_not_applicable_result():
    service = EntryDetailService(_response("item"))
    assert set(get_args(DetailSectionKind)) == service._VALID_SECTION_KINDS
    for kind in get_args(DetailSectionKind):
        section = service._not_applicable_section(kind, DetailContext())
        assert section.kind == kind and section.data is None
        assert section.availability == "not_applicable"


@pytest.mark.parametrize("public", [True, False])
def test_explicit_enemy_and_quest_sections_on_unrelated_items_do_not_break_the_detail(public):
    fake = _response("item", public_only=public)
    fake.quest_enabled = True
    detail = EntryDetailService(fake).get_detail(
        EntryDetailRequest(entity_id="er:fixture:1", include=("enemy", "questline", "drops"))
    )
    assert [(s.kind, s.availability) for s in detail.sections] == [
        ("enemy", "not_applicable"), ("questline", "not_applicable"), ("drops", "not_applicable"),
    ]


def test_narrow_enemy_request_does_not_hydrate_unrelated_chapters():
    fake = _response("creature")
    service = EntryDetailService(fake)
    fake.repository.drops_for_creature = lambda _: pytest.fail("unexpected drop read")
    fake.repository.enrichments_for_entity = lambda _: pytest.fail("unexpected biography read")
    fake.repository.entities_for_chunk = lambda *a, **k: pytest.fail("unexpected evidence read")
    req = EntryDetailRequest(entity_id="er:fixture:1", include=("enemy",))
    section, = service.get_detail(req).sections
    assert section.kind == "enemy" and section.availability == "no_data"


def test_evidence_batches_even_repeated_and_unknown_owners_without_borrowing_an_alias():
    fake = _response("item")
    ids = ["101", "102", "101", "103", "102", "103"]
    original = fake.get_entity("er:fixture:1")
    original.evidence = [
        {"evidence_id": str(i), "evidence_type": "chunk", "text": f"独立片段{i}",
         "source_refs": [{"source_id": "local-source", "table": "GoodsName", "record_ids": [key]}]}
        for i, key in enumerate(ids)
    ]
    fake.get_entity = lambda _: original
    entity = {"entity_id": "er:goods:101", "entity_type": "item", "name_zh": "来源"}
    fake.repository.get_entity = lambda key: entity if key == "er:goods:101" else None
    request = EntryDetailRequest(entity_id="er:fixture:1", include=("evidence",))
    expected = EntryDetailService(fake).get_detail(request)
    batches = []

    def many(keys):
        batches.append(tuple(keys))
        return {key: entity for key in batches[-1] if key == entity["entity_id"]}

    fake.repository.get_entity = lambda _: pytest.fail("one lookup per evidence row")
    fake.repository.get_entities_many = many
    result = EntryDetailService(fake).get_detail(request)
    assert result == expected
    assert {row.owner_entity_id for row in result.sections[0].data.items} == {None, "er:goods:101"}
    assert set(batches[0]) == {"er:goods:101", "er:goods:102", "er:goods:103"}
    assert len(batches) <= 2 and len({key for batch in batches for key in batch}) == sum(map(len, batches))


@pytest.mark.parametrize("change", [{"entity_id": "er:goods:102"}, {"entity_id": None}, {"build_id": "other"}])
def test_batch_projection_discards_mismatched_rows_and_unrequested_owners(change):
    fake = _response("item")
    key = "er:goods:101"
    other = "er:goods:102"
    row = {"entity_id": key, "name_zh": "来源", "build_id": fake.build_id}
    fake.repository.get_entities_many = lambda keys: {key: row | change, other: row | {"entity_id": other}}
    fake.repository.get_entity = lambda _: pytest.fail("untrusted ID should not be looked up again")
    assert EntryDetailService(fake)._entity_rows(fake.repository, [key]) == {}


def _mod_weapon_pair():
    primary, variant = "er:weapon:7", "er:weapon:8"
    fake = _response("weapon", entity_id=primary)
    read = fake.get_entity
    base = read(primary).entity | {
        "identity_id": "er:identity:entry:mod:weapon:7", "identity_primary": True,
        "form_id": "affinity:standard", "build_id": fake.build_id,
    }
    members = {primary: base, variant: base | {
        "entity_id": variant, "form_id": "affinity:heavy", "identity_primary": False,
    }}
    calls = []

    def source(key):
        result = read(key)
        result.entity = members[key].copy()
        return result

    def ids(key):
        calls.append(("ids", key))
        return tuple(members)

    def many(keys):
        calls.append(("many", tuple(keys)))
        return {key: members[key].copy() for key in keys if key in members}

    fake.get_entity = source
    fake.repository.identity_member_ids = ids
    fake.repository.get_entities_many = many
    fake.repository.detail_records_for_entity = lambda _: ()
    return fake, primary, variant, calls


def test_mod_affinity_redirect_reads_one_complete_group_per_request():
    fake, primary, variant, calls = _mod_weapon_pair()
    service = EntryDetailService(fake)
    for number in (1, 2):
        result = service.get_detail(EntryDetailRequest(entity_id=variant, include=("weapon",)))
        assert result.entry.entity_id == primary
        assert [item.entity_id for item in result.weapon_affinities.variants] == [primary, variant]
        assert calls == [("ids", variant), ("many", (primary, variant))] * number


@pytest.mark.parametrize("fault", [
    {"identity_primary": True}, {"identity_primary": "0"}, {"entity_id": "er:weapon:99"},
    {"build_id": "stale"}, {"identity_id": "er:identity:entry:other:weapon:7"},
    {"entity_type": "shield"}, {"form_id": "affinity:standard"}, {"form_id": None},
    {"form_id": "affinity:普通"}, {"form_id": "affinity: standard "},
])
def test_invalid_mod_member_cannot_supply_an_affinity_or_a_redirect(fault):
    fake, primary, variant, _ = _mod_weapon_pair()
    read = fake.repository.get_entities_many

    def wrong(keys):
        rows = read(keys)
        if variant in rows:
            rows[variant].update(fault)
        return rows

    fake.repository.get_entities_many = wrong
    service = EntryDetailService(fake)
    for requested in (primary, variant):
        result = service.get_detail(requested)
        assert result.entry.entity_id == requested
        assert result.weapon_affinities is None


@pytest.mark.parametrize("bad_id", ["er:weapon:fake", "er:weapon:²", "er:weapon:" + "9" * 4500],
                         ids=["letters", "unicode", "oversized"])
def test_bad_member_number_cannot_crash_the_article(bad_id):
    fake, primary, variant, _ = _mod_weapon_pair()
    fake.repository.identity_member_ids = lambda _: (primary, bad_id)
    fake.repository.get_entities_many = lambda _: {
        primary: fake.get_entity(primary).entity, bad_id: fake.get_entity(variant).entity | {"entity_id": bad_id},
    }
    result = EntryDetailService(fake).get_detail(primary)
    assert result.entry.entity_id == primary and result.weapon_affinities is None


@pytest.mark.parametrize("change", [
    {"entity_id": "er:weapon:99"}, {"identity_primary": False}, {"build_id": "old"}, {"identity_id": "other"},
])
def test_affinity_redirect_revalidates_the_fetched_primary(change):
    fake, primary, variant, _ = _mod_weapon_pair()
    read = fake.get_entity

    def changed(key):
        result = read(key)
        if key == primary:
            result.entity.update(change)
        return result

    fake.get_entity = changed
    result = EntryDetailService(fake).get_detail(variant)
    assert result.entry.entity_id == variant
    assert result.weapon_affinities is None


@pytest.mark.parametrize(("values", "expected"), [
    ([True, True], True), ([False, True], False), ([True, False], False), ([1], False), ([], False),
])
def test_skill_replacement_and_affinities_share_unambiguous_mechanical_evidence(values, expected):
    fake, primary, _, _ = _mod_weapon_pair()
    fake.repository.detail_records_for_entity = lambda _: [
        {"computed": {"inputs": {"infusion_enabled": value}}} for value in values
    ]
    fake.repository.skills_for_weapon = lambda _: [{
        "skill_entity_id": "er:skill:200", "name_zh": "试验", "is_replaceable": False,
        "compatibility_category": "current_parameter_configuration",
    }]
    result = EntryDetailService(fake).get_detail(EntryDetailRequest(entity_id=primary, include=("skill",)))
    assert result.sections[0].data.active_slot.is_replaceable is expected
    assert (result.weapon_affinities.note is None) is expected


@pytest.mark.parametrize(("scope", "change"), [
    ("record", {"detail_kind": "shield"}), ("record", {"context": "invalid"}),
    ("computed", {"detail_kind": "armor"}), ("computed", {"withdrawn": True}),
    ("computed", {"member_id": "er:weapon:8"}), ("computed", {"unknown": True}),
    ("inputs", {"entity_id": "er:weapon:8"}), ("inputs", {"context": "pve"}),
    ("inputs", {"game_version": "old"}), ("inputs", {"build_id": "foreign"}),
    ("inputs", {"withdrawn": True}), ("inputs", {"visibility": "public_only"}),
    ("inputs", {"reviewed": False}), ("inputs", {"source_refs": [{"revoked": True}]}),
    ("inputs", {"source_refs": [{"table": "EquipParamWeapon", "record_id": "8"}]}),
])
@pytest.mark.parametrize("enabled", [True, False])
def test_unverified_infusion_cannot_establish_availability_or_skill_replacement(scope, change, enabled):
    fake, primary, _, _ = _mod_weapon_pair()
    inputs = {"infusion_enabled": enabled}
    computed = {"inputs": inputs}
    record = {"entity_id": primary, "detail_kind": "weapon", "game_version": "v1",
              "context": "shared", "computed": computed}
    {"record": record, "computed": computed, "inputs": inputs}[scope].update(change)
    fake.repository.detail_records_for_entity = lambda _: [record]
    fake.repository.skills_for_weapon = lambda _: [{
        "skill_entity_id": "er:skill:200", "name_zh": "试验", "is_replaceable": False,
        "compatibility_category": "current_parameter_configuration",
    }]
    result = EntryDetailService(fake).get_detail(EntryDetailRequest(entity_id=primary, include=("skill",)))
    assert result.sections[0].data.active_slot.is_replaceable is False
    assert "尚未确认" in (result.weapon_affinities.note or "")


@pytest.mark.parametrize(("scope", "change"), [
    ("member", {"revoked": True}), ("record", {"entity_id": "er:weapon:9"}),
    ("record", {"build_id": "different"}), ("record", {"detail_kind": "shield"}),
    ("record", {"game_version": "old"}), ("record", {"affinity": "keen"}),
    ("record", {"upgrade_level": 2}), ("record", {"visibility": "public_only"}),
    ("record", {"withdrawn": True}), ("computed", {"member_id": "er:weapon:9"}),
    ("projection", {"context": "pvp"}), ("row", {"entity_id": "er:weapon:9"}),
    ("row", {"member_id": "er:weapon:9"}), ("row", {"context": "pve"}),
    ("row", {"game_version": "other"}), ("row", {"build_id": "old"}),
    ("row", {"upgrade_level": 12.75}), ("row", {"upgrade_level": "12"}),
    ("row", {"affinity": "keen"}), ("row", {"unknown": True}), ("row", {"revoked": True}),
    ("member", {"display_allowed": False}), ("member", {"public_only": True}),
    ("member", {"game_version": "old"}), ("record", {"source_refs": [{"withdrawn": True}]}),
    ("record", {"source_refs": [{"game_version": "old"}]}),
    ("row", {"display_allowed": False}), ("row", {"availability": "no_data"}),
    ("row", {"equipment_type": "shield"}), ("row", {"not_applicable_fields": ["upgrade_level"]}),
    ("row", {"attack_power": {"physical": True}}), ("row", {"attack_power": {"physical": "300"}}),
    ("row", {"attack_power": {"physical": -10}}), ("row", {"attack_power": {"fire": float("inf")}}),
    ("row", {"weight": True}), ("row", {"weight": -1}),
    ("ref", {"record_id": "9"}), ("ref", {"game_version": "other"}), ("ref", {"withdrawn": True}),
    ("ref", {"public_only": True}), ("ref", {"display_allowed": False}), ("ref", {"unknown": True}),
    ("ref", {"revision": "other"}),
    ("duplicate", {"weight": 300}), ("duplicate", {"affinity": "厚重"}), ("valid", {}),
])
def test_concrete_affinity_checks_each_coordinate_before_using_its_measurement(scope, change):
    fake, primary, variant, _ = _mod_weapon_pair()
    fake.repository.manifest["options"] = {"detail_game_version": "v1"}
    ref = {"table": "EquipParamWeapon", "record_id": "8", "game_version": "v1"}
    point = {"upgrade_level": 12, "affinity": None, "weight": 7, "source_refs": [ref]}
    projection = {"schema_version": "p10-equipment-v1", "rows": [point]}
    computed = {"equipment": projection}
    record = {"entity_id": variant, "detail_kind": "weapon", "game_version": "v1",
              "context": "shared", "computed": computed}
    if scope == "member":
        read = fake.repository.get_entities_many

        def amended(keys):
            members = read(keys)
            members[variant].update(change)
            return members

        fake.repository.get_entities_many = amended
    elif scope == "duplicate":
        projection["rows"].append(point | change)
    elif scope != "valid":
        {"record": record, "computed": computed, "projection": projection, "row": point, "ref": ref}[scope].update(change)
    fake.repository.detail_records_for_entity = lambda key: [{
        "entity_id": primary, "game_version": "v1", "context": "shared",
        "computed": {"equipment": {"schema_version": "p10-equipment-v1", "rows": [
            {"upgrade_level": 12, "affinity": None, "weight": 3},
        ]}},
    }]
    fake.repository.detail_records_for_entities = lambda ids: {variant: (record,)}
    service = EntryDetailService(fake)

    def selected(affinity):
        result = service.get_detail(EntryDetailRequest(
            entity_id=primary, include=("weapon",), affinity=affinity, upgrade_level=12, context="shared",
        ))
        return result.sections[0]

    section = selected("heavy")
    if scope == "valid":
        assert [s.weight for s in section.data.stats] == [7]
    else:
        assert section.availability == "no_data" and section.data is None
    assert [s.weight for s in selected(None).data.stats] == [3]


@pytest.mark.parametrize(("levels", "primary", "changed"), [
    ((0, 1), 0, {}), ((0, 2), 0, {}), ((1, 2), 0, {}), ((0, 1), 1, {}),
    ((0, 1), 0, {"withdrawn": True}), ((0, 1), 0, {"build_id": "stale"}),
    ((0, 1), 0, {"entity_id": "er:goods:9"}), ((0, 1), 0, {"upgrade_level": True}),
])
def test_reinforcement_requires_a_complete_chain_bound_to_the_base(levels, primary, changed):
    keys = ("er:goods:7", "er:goods:8")
    fake = _response("spirit_ash", entity_id=keys[0])
    response = fake.get_entity(keys[0])
    members = {key: response.entity | {
        "entity_id": key, "identity_id": "er:identity:entry:mod:goods:7",
        "identity_primary": index == primary, "form_id": f"reinforcement:{levels[index]}",
    } for index, key in enumerate(keys)}
    stats = {key: [{"entity_id": key, "upgrade_level": levels[index],
                    "source_refs": response.entity["source_refs"]}] for index, key in enumerate(keys)}
    stats[keys[1]][0].update(changed)
    response.entity = members[keys[0]]
    fake.get_entity = lambda _: response
    fake.repository.identity_member_ids = lambda _: keys
    fake.repository.get_entities_many = lambda ids: {k: members[k] for k in ids if k in members}
    fake.repository.stats_for_entities = lambda _: stats
    result = EntryDetailService(fake).get_detail(keys[0])
    if not changed and levels == (0, 1) and primary == 0:
        assert [item.entity_id for item in result.reinforcement.variants] == list(keys)
    else:
        assert result.reinforcement is None
    assert result.entry.entity_id == keys[0]


@pytest.mark.parametrize(("scope", "changed"), [
    ("member", {"name_zh": "另一件"}), ("member", {"entity_type": "shield"}),
    ("member", {"build_id": "stale"}), ("member", {"game_id": "Weapon:7"}),
    ("member", {"source_refs": [{"revoked": True}]}), ("member", {"withdrawn": True}),
    ("stat", {"entity_id": "er:weapon:9"}), ("stat", {"build_id": "stale"}),
    ("stat", {"context": "pvp"}), ("stat", {"revoked": True}), ("valid", {}),
])
def test_same_name_comparisons_only_use_own_shared_parameters(scope, changed):
    first, second = "er:weapon:7", "er:weapon:8"
    fake = _response("weapon", entity_id=first)
    response = fake.get_entity(first)
    response.entity.update(game_id="Weapon:7", source_refs=[{"source_id": "convergence:weapons"}])
    members = {first: response.entity, second: response.entity | {"entity_id": second, "game_id": "Weapon:8"}}
    stats = {key: [{"entity_id": key, "weight": weight, "context": "shared"}]
             for key, weight in ((first, 2), (second, 5))}
    if scope == "member":
        members[second].update(changed)
    if scope == "stat":
        stats[second][0].update(changed)
    fake.get_entity = lambda _: response
    fake.repository.same_named_entity_ids = lambda _: (first, second)
    fake.repository.get_entities_many = lambda ids: {k: members[k] for k in ids if k in members}
    fake.repository.stats_for_entities = lambda _: stats
    result = EntryDetailService(fake).get_detail(first)
    weights = {p.entity_id: p.hint.weight for p in result.same_name_configurations}
    if scope == "valid":
        assert weights == {first: 2, second: 5}
    else:
        assert weights.get(second) is None


def test_mod_weapon_detail_reads_each_mechanical_record_once_and_rechecks_next_request():
    key, second = "er:weapon:7", "er:weapon:8"
    fake = _response("weapon", entity_id=key)
    response = fake.get_entity(key)
    primary = response.entity
    primary.update(identity_id="er:identity:entry:mod:weapon:7", identity_primary=True)
    primary["source_refs"][0]["source_id"] = "tht:weapons"
    variant = primary | {"entity_id": second, "identity_primary": False, "form_id": "affinity:heavy"}
    members = {key: primary, second: variant}
    fake.get_entity = lambda _: response
    fake.repository.identity_member_ids = lambda _: tuple(members)
    fake.repository.same_named_entity_ids = lambda _: tuple(members)
    fake.repository.get_entities_many = lambda ids: {k: members[k] for k in ids}
    fake.repository.stats_for_entities = lambda ids: {k: () for k in ids}
    reads = []
    enabled = False

    def records(eid):
        reads.append(eid)
        return [{"entity_id": eid, "computed": {"inputs": {"infusion_enabled": enabled}},
                 "base": {"categories": {"weapon_type": 2 if eid == key else 5}}}]

    fake.repository.detail_records_for_entity = records
    service = EntryDetailService(fake)
    before = service.get_detail(key)
    assert [p.hint.weapon_type for p in before.same_name_configurations] == [2, 5]
    assert before.weapon_affinities.note
    assert reads == [key, second]
    enabled = True
    after = service.get_detail(key)
    assert after.weapon_affinities.note != before.weapon_affinities.note
    assert reads == [key, second] * 2


@pytest.mark.parametrize("computed", [
    [None], [{"inputs": None}], [{"inputs": {}}], [{"inputs": {"infusion_enabled": 1}}],
    [{"inputs": {"infusion_enabled": b}} for b in (True, False)],
])
def test_mod_affinity_requires_an_unambiguous_boolean_to_announce_availability(computed):
    fake = _response("weapon", entity_id="er:weapon:7")
    primary = fake.get_entity("er:weapon:7").entity | {
        "identity_id": "er:identity:entry:mod:weapon:7", "identity_primary": True,
    }
    variant = primary | {"entity_id": "er:weapon:8", "identity_primary": False, "form_id": "affinity:heavy"}
    members = {value["entity_id"]: value for value in (primary, variant)}
    fake.repository.identity_member_ids = lambda _: tuple(members)
    fake.repository.get_entities_many = lambda _: members
    fake.repository.detail_records_for_entity = lambda _: [{"computed": value} for value in computed]
    data = EntryDetailService(fake)._weapon_affinities(primary)
    assert data and data.note and "尚未确认" in data.note
    assert tuple(v.entity_id for v in data.variants) == tuple(members)


@pytest.mark.parametrize("public", [False, True])
def test_optional_enrichment_is_local_only_and_legacy_safe(public):
    service = _response("character", profile="local-full", public_only=public)
    calls = []
    def reader(entity_id):
        calls.append(entity_id)
        return [{"kind": "biography", "availability": "available", "context": {},
                 "source_refs": [{"source_id": "review"}],
                 "data": {"paragraphs": ["有来源的人物介绍"], "attribution": "社区资料核对"}}]
    service.repository.enrichments_for_entity = reader
    result = EntryDetailService(service).get_detail("er:fixture:1")
    assert any(section.kind == "biography" for section in result.sections) is (not public)
    assert bool(calls) is (not public)


def test_dialogue_choices_belong_to_guide_stage_and_orphan_archive_is_hidden(monkeypatch):
    from elden_rag.domain.entry_detail import QuestlineSection
    service = _response("character")
    service.quest_enabled = True
    evidence = {"evidence_id": "guide:1", "field_path": "dialogue", "level": "guide", "source_refs": [{"source_id": "guide"}]}
    section = {"kind": "dialogue_archive", "availability": "partial", "context": {}, "source_refs": [{"source_id": "game"}],
               "data": {"coverage_note": "internal", "conversations": [{"dialogue_link_id": "speech:1", "document_id": "text:1", "speaker_attribution": "script", "lines": [{"document_id": "text:1", "text": "无场景原文"}]}],
                        "menu_options": [{"label": "接受", "label_document_id": "menu:1", "guide_stage_id": "stage:1", "effect": "进入后续阶段", "evidence_status": "guide", "field_evidence": [evidence]},
                                         {"label": "未知选项", "effect": "未核对", "evidence_status": "unknown"}]}}
    service.repository.enrichments_for_entity = lambda _: [section]
    monkeypatch.setattr(EntryDetailService, "_questline_section", lambda *args: QuestlineSection.model_validate({
        "availability": "partial", "context": {}, "source_refs": [{"source_id": "guide"}], "data": {"quest_id": "quest:1", "scope": "base_game", "stages": [
            {"stage_id": "stage:1", "display_order": 1, "script_verification_status": "unverified"},
            {"stage_id": "stage:2", "display_order": 2, "script_verification_status": "unverified"}]}}))
    result = EntryDetailService(service).get_detail("er:fixture:1")
    assert not any(s.kind == 'dialogue_archive' for s in result.sections)
    quest = next(s for s in result.sections if s.kind == 'questline')
    assert quest.data.stages[0].dialogue_links[0].choices[0].label == '接受'
    assert not quest.data.stages[1].dialogue_links


def test_evidence_dedup_preserves_cross_source_and_numeric_contexts() -> None:
    from elden_rag.domain.entry_detail import DetailSourceRef

    base = EvidenceItem(
        evidence_id="first", evidence_type="chunk", text="测试词条\n同文",
        evidence_kind="物品说明", language="zh",
        source_refs=(DetailSourceRef(source_id="one"),),
        related_entities=(EvidenceRelatedEntity(
            entity_id="er:weapon:1", name_zh="测试词条", role="当前词条",
        ),),
        upgrade_level=2,
    )
    cross_source = base.model_copy(update={"evidence_id": "second", "source_refs": (DetailSourceRef(source_id="two"),)})
    upgraded = base.model_copy(update={"evidence_id": "third", "upgrade_level": 10})
    version = base.model_copy(update={"evidence_id": "fourth", "game_version": "new"})
    result = EntryDetailService._deduplicate_evidence_items((base, base, cross_source, upgraded, version))
    assert len(result) == 4
    assert {item.evidence_id for item in result} == {"first", "second", "third", "fourth"}


def test_display_prose_merge_retains_sources_and_different_bodies_and_dialogue():
    from elden_rag.domain.entry_detail import DetailSourceRef
    first = EvidenceItem(evidence_id='a', evidence_type='chunk', text='约西\n相同说明。', language='zh',
        evidence_kind='物品说明', upgrade_level=0, source_refs=(DetailSourceRef(source_id='a'),),
        related_entities=(EvidenceRelatedEntity(entity_id='er:goods:0', name_zh='约西', role='当前词条'),))
    second = first.model_copy(update={'evidence_id': 'b', 'text': '约西+1\n相同说明。', 'upgrade_level': 1,
        'source_refs': (DetailSourceRef(source_id='b'),),
        'related_entities': (EvidenceRelatedEntity(entity_id='er:goods:1', name_zh='约西+1', role='证据所属词条'),)})
    different = first.model_copy(update={'evidence_id': 'c', 'text': '约西\n购买后才显示的秘密。'})
    dialogue = first.model_copy(update={'evidence_id': 'd', 'complete_text': True})
    result = EntryDetailService._merge_display_evidence((first, second, different, dialogue), {'er:goods:0': 'identity', 'er:goods:1': 'identity'})
    assert len(result) == 3
    assert {source.source_id for source in result[0].source_refs} == {'a', 'b'}
    assert result[0].merged_evidence_count == 2
    assert result[0].upgrade_level is None
    assert {'强化 +0', '强化 +1'} <= set(result[0].variant_labels)


@pytest.mark.parametrize('entity_type', ['weapon', 'armor', 'spirit_ash', 'item', 'talisman'])
def test_display_dedup_is_shared_by_all_item_types_and_keeps_language_and_identity(entity_type):
    from elden_rag.domain.entry_detail import DetailSourceRef
    def item(eid, language, source):
        return EvidenceItem(evidence_id=source, evidence_type='chunk', text='Same prose 20.', language=language,
            evidence_kind='物品说明', source_refs=(DetailSourceRef(source_id=source),),
            related_entities=(EvidenceRelatedEntity(entity_id=eid, entity_type=entity_type, name_zh='同名', role='当前词条'),))
    values = (item('er:goods:1', 'en', 'a'), item('er:goods:1', 'en', 'b'),
              item('er:goods:2', 'en', 'c'), item('er:goods:1', 'zh', 'd'))
    merged = EntryDetailService._merge_display_evidence(values, {})
    assert len(merged) == 3
    assert merged[0].merged_evidence_count == 2
    assert len(merged[0].source_refs) == 2
    different = values[0].model_copy(update={'evidence_id': 'e', 'text': 'Same prose 21.'})
    assert len(EntryDetailService._merge_display_evidence((*values, different), {})) == 4


def _response(
    entity_type: str,
    *,
    entity_id: str = "er:fixture:1",
    subcategory: str | None = None,
    profile: str = "local-full",
    public_only: bool = False,
    stats: list[dict[str, Any]] | None = None,
    acquisition_region: str | None = None,
    acquisition_location: str | None = None,
    place_names: dict[str, str] | None = None,
) -> Any:
    entity = {
        "entity_id": entity_id,
        "game_id": "Fixture:1",
        "entity_type": entity_type,
        "subcategory": subcategory or entity_type,
        "name_zh": "测试词条",
        "name_en": "Fixture Entry",
        "identity_id": None,
        "form_id": None,
        "identity_primary": False,
        "is_dlc": False,
        "description": None,
        "verification_status": "verified_by_game_id",
        "source_refs": [
            {
                "source_id": "local-source",
                "path": "D:/private/source.json",
                "record_ids": ["private-row"],
                "revision": "v1",
                "game_version": "1.17.1",
            }
        ],
    }
    return SimpleNamespace(
        build_id="fixture-build",
        profile=profile,
        repository=SimpleNamespace(
            public_only=public_only,
            manifest={
                "manifest_sha256": "a" * 64,
                "release_id": "fixture-release",
            },
            find_entities_by_name=lambda name, limit=50: (
                [
                    {
                        "entity_type": "location",
                        "name_en": name,
                        "name_zh": (place_names or {})[name],
                    }
                ]
                if name in (place_names or {})
                else []
            ),
        ),
        get_entity=lambda requested_id: SimpleNamespace(
            build_id="fixture-build",
            status="found",
            entity={**entity, "entity_id": requested_id},
            aliases=[{"alias": "Fixture"}],
            facts=[
                {
                    "fact_id": "fact:fixture",
                    "fact_type": "theme_tag",
                    "include_in_build": False,
                }
            ],
            stats=stats or [],
            acquisitions=[
                {
                    "acquisition_id": "acq:fixture",
                    "acquisition_type": "pickup",
                    "region": acquisition_region,
                    "location": acquisition_location,
                    "is_repeatable": False,
                    "requirements": {},
                    "source_refs": entity["source_refs"],
                }
            ],
            evidence=[
                {
                    "evidence_id": "evidence:fixture",
                    "evidence_type": "chunk",
                    "text": "fixture evidence",
                    "source_refs": entity["source_refs"],
                }
            ],
            relations=[],
            related_entities=[],
        ),
    )


@pytest.mark.parametrize(
    ("entity_type", "expected_kind", "expected_section"),
    [
        ("weapon", "weapon", "weapon"),
        ("armor", "armor", "armor"),
        ("sorcery", "sorcery", "spell"),
        ("character", "character", "relationship_summary"),
        ("material", "material", "material"),
        ("location", "location", "location"),
        ("item", "item", "evidence"),
        ("unrecognised_type", "unknown", "generic"),
    ],
)
def test_existing_entity_projection_routes_to_typed_sections(
    entity_type: str,
    expected_kind: str,
    expected_section: str,
) -> None:
    fake = _response(entity_type)
    detail = EntryDetailService(fake).get_detail("er:fixture:1")

    assert detail.entry.detail_kind == expected_kind
    assert expected_section in {section.kind for section in detail.sections}
    assert detail.sections[0].kind == "overview"
    assert detail.build_id == "fixture-build"
    assert detail.data_version == "sha256:" + "a" * 64


@pytest.mark.parametrize(("build", "members", "linked"), [
    ("fixture-build", frozenset({"er:fixture:1"}), True),
    ("fixture-build", frozenset({"er:fixture:2"}), False),
    ("fixture-build", frozenset(), False),
    ("fixture-build", None, True),
    ("old-build", frozenset(), True),
])
def test_crafting_link_requires_a_known_empty_result_to_be_omitted(build, members, linked):
    fake = _response("material")
    fake.repository.build_id = build
    fake.repository.crafting_members = members
    fake.api_prefix = "/datasets/fixture"
    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    path = "/datasets/fixture/v1/entries/er%3Afixture%3A1"
    assert detail.links.crafting == (path + "/crafting" if linked else None)
    assert detail.links.relations == path + "/relations"


def test_existing_numeric_and_boolean_values_are_not_treated_as_missing() -> None:
    fake = _response(
        "weapon",
        acquisition_region="Limgrave",
        stats=[
            {
                "game_version": "1.17.1",
                "context": "shared",
                "damage_types": {"physical": 0},
                "requirements": {"strength": 0},
                "weight": 0,
                "upgrade_level": 0,
                "source_refs": [{"source_id": "numeric-source", "revision": "v1"}],
            }
        ],
    )
    detail = EntryDetailService(fake).get_detail(
        EntryDetailRequest(entity_id="er:fixture:1")
    )
    section = next(item for item in detail.sections if item.kind == "weapon")
    assert isinstance(section, WeaponSection)
    assert section.availability == "available"
    assert section.data is not None
    stat = section.data.stats[0]
    assert stat.damage_types == {"physical": 0}
    assert stat.requirements == {"strength": 0}
    assert stat.weight == 0.0
    assert stat.upgrade_level == 0

    acquisition = next(item for item in detail.sections if item.kind == "acquisition")
    assert acquisition.data is not None
    assert acquisition.data.records[0].is_repeatable is False
    assert acquisition.data.records[0].requirements == {}


def test_weapon_capabilities_and_player_contexts_come_from_available_rows() -> None:
    fake = _response(
        "weapon",
        stats=[
            {
                "game_version": "1.17.1",
                "context": "shared",
                "upgrade_level": 0,
                "affinity": "standard",
                "damage_types": {"physical": 100},
                "weight": 10,
                "source_refs": [{"source_id": "shared"}],
            },
            {
                "game_version": "1.17.1",
                "context": "pve",
                "upgrade_level": 0,
                "affinity": "standard",
                "damage_types": {"physical": 120},
                "source_refs": [{"source_id": "pve"}],
            },
            {
                "game_version": "1.17.1",
                "context": "pvp",
                "upgrade_level": 0,
                "affinity": "keen",
                "damage_types": {"physical": 90},
                "source_refs": [{"source_id": "pvp"}],
            },
        ],
    )

    detail = EntryDetailService(fake).get_detail(
        EntryDetailRequest(entity_id="er:fixture:1", context="pve")
    )
    weapon = next(section for section in detail.sections if section.kind == "weapon")
    assert weapon.data is not None
    assert weapon.data.supports_affinity is True
    assert weapon.data.available_affinities == ("standard", "keen")
    assert weapon.data.available_contexts == ("shared", "pve", "pvp")
    assert len(weapon.data.stats) == 1
    assert weapon.data.stats[0].damage_types == {"physical": 120}
    assert weapon.data.stats[0].weight == 10


def test_acquisition_projects_chinese_first_with_original_location_preserved() -> None:
    fake = _response(
        "weapon",
        acquisition_region="Liurnia",
        acquisition_location=(
            "Liurnia :: Dark Moon Greatsword - near Cathedral of Manus Celes"
        ),
        place_names={"Cathedral of Manus Celes": "玛努斯·瑟利斯大教堂"},
    )

    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    section = next(item for item in detail.sections if item.kind == "acquisition")
    assert section.data is not None
    acquisition = section.data.records[0]
    assert acquisition.region_zh == "湖之利耶尼亚"
    assert acquisition.location_zh == "玛努斯·瑟利斯大教堂附近"
    assert acquisition.location == (
        "Liurnia :: Dark Moon Greatsword - near Cathedral of Manus Celes"
    )


def test_acquisition_preserves_list_requirements_and_per_record_provenance() -> None:
    service = EntryDetailService(_response("weapon"))
    section = service._acquisition_section(EntryDetailRequest(entity_id="er:weapon:1"), [
        {"acquisition_id": "first", "acquisition_type": "quest_reward",
         "requirements": ["完成前置任务", {"summary_zh": "尚未进入终局", "path": "D:/private"}],
         "prerequisites": ["先取得信物"], "game_version": "1.17.1",
         "source_refs": [{"source_id": "one", "game_version": "1.17.1", "path": "D:/private"}]},
        {"acquisition_id": "second", "acquisition_type": "merchant",
         "region": "Roundtable Hold",
         "requirements": None, "prerequisites": [],
         "source_refs": [{"source_id": "two", "game_version": "1.16"}]},
    ])
    assert section.data is not None
    first, second = section.data.records
    assert first.requirements == ("完成前置任务", {"summary_zh": "尚未进入终局"})
    assert first.prerequisites == ("先取得信物",)
    assert first.game_version == "1.17.1"
    assert [source.source_id for source in first.source_refs] == ["one"]
    assert [source.source_id for source in second.source_refs] == ["two"]
    assert second.game_version is None
    assert second.requirements is None
    assert second.prerequisites == ()
    assert "D:/private" not in section.model_dump_json()


def test_acquisition_public_record_provenance_uses_release_only() -> None:
    service = EntryDetailService(_response("weapon", profile="local-full", public_only=True))
    item = service._acquisition({"acquisition_type": "pickup", "source_refs": [
        {"source_id": "private-source", "revision": "private-revision"},
    ]})
    assert [source.source_id for source in item.source_refs] == ["release:fixture-release"]
    assert "private-source" not in item.model_dump_json()
    assert "private-revision" not in item.model_dump_json()


def test_acquisition_label_cache_respects_reader_scope_and_transient_errors():
    fake = _response("weapon")
    details = EntryDetailService(fake)
    calls = []

    def find(name, limit):
        calls.append(name)
        if len(calls) == 1:
            raise ValueError("temporary lookup failure")
        if fake.repository.public_only:
            return []
        return [{"entity_type": "location", "name_zh": "外城"}]

    fake.repository.find_entities_by_name = find
    assert details._lookup_name_zh("Outer Town") is None
    assert details._lookup_name_zh("Outer Town") == "外城"
    assert details._lookup_name_zh("Outer Town") == "外城"
    assert len(calls) == 2
    fake.repository.public_only = True
    assert details._lookup_name_zh("Outer Town") is None
    fake.repository = _response("weapon", place_names={"Outer Town": "别城"}).repository
    assert details._lookup_name_zh("Outer Town") == "别城"


def test_geography_cache_rechecks_visibility_and_bound_reader(monkeypatch):
    from elden_rag.application import entry_detail_service as module

    fake = _response("weapon")
    fake.repository.iter_entities = lambda: iter(["old"])
    monkeypatch.setattr(module, "load_repository_geography_map", lambda _: {})
    monkeypatch.setattr(module, "build_location_disambiguation", lambda rows, _: ({"1": rows[0]}, {}))
    details = EntryDetailService(fake)
    assert details._location_disambiguation() == ({"1": "old"}, {})
    fake.repository.public_only = True
    assert details._location_disambiguation() == ({}, {})
    fake.repository = _response("weapon").repository
    fake.repository.iter_entities = lambda: iter(["new"])
    assert details._location_disambiguation() == ({"1": "new"}, {})


@pytest.mark.parametrize("second_name", ["同名地点", None])
def test_acquisition_ambiguous_location_keeps_original_instead_of_picking_first(second_name: str | None) -> None:
    fake = _response("weapon")
    fake.repository.find_entities_by_name = lambda name, limit=50: (
        {"entity_id": "er:location:1", "entity_type": "location", "name_zh": "同名地点"},
        {"entity_id": "er:location:2", "entity_type": "location", "name_zh": second_name},
    )
    item = EntryDetailService(fake)._acquisition({
        "acquisition_type": "pickup", "location": "Liurnia :: Item - near Same Name",
    })
    assert item.location_zh is None
    assert item.location == "Liurnia :: Item - near Same Name"


def test_aliases_exclude_formal_names_and_normalized_duplicates() -> None:
    values = EntryDetailService._aliases(
        {
            "aliases": [
                {"alias": "测试词条"},
                {"alias": "Fixture Entry"},
                {"alias": "月之剑"},
                {"alias": "月 之 剑"},
            ]
        },
        {
            "name_zh": "测试词条",
            "name_en": "Fixture Entry",
            "aliases": ["fixture-entry", "别称"],
        },
    )

    assert values == ("别称", "月之剑")


def test_linked_evidence_preserves_missing_chunks_and_individual_fallback() -> None:
    fake = _response("weapon")
    service = EntryDetailService(fake)
    rows = [{"chunk_id": "first"}, {}, {"chunk_id": "empty"}, {"chunk_id": "first"}]
    linked = ({"entity_id": "related"},)
    calls = []

    def batch(keys, *, limit):
        assert list(keys) == ["first", "empty", "first"] and limit == 12
        return {"first": linked, "empty": ()}

    def single(key, *, limit):
        calls.append(key)
        assert limit == 12
        if key == "empty":
            raise ValueError("unavailable")
        return linked

    fake.repository.entities_for_chunk = single
    fake.repository.entities_for_chunks = batch
    assert list(service._linked_evidence_rows(rows)) == [linked, (), (), linked]
    assert not calls

    def unavailable(keys, *, limit):
        raise ValueError("unavailable")

    fake.repository.entities_for_chunks = unavailable
    assert list(service._linked_evidence_rows(rows)) == [linked, (), (), linked]
    assert calls == ["first", "empty"]


def test_evidence_validates_each_row_once_before_display_reordering(monkeypatch) -> None:
    from elden_rag.domain.entry_detail import EntryIdentity

    fake = _response("weapon")
    service = EntryDetailService(fake)
    request = EntryDetailRequest(entity_id="er:fixture:1")
    entry = EntryIdentity(entity_id=request.entity_id, entity_type="weapon", subcategory="weapon",
                          detail_kind="weapon", name_en="Fixture Entry", name_zh="测试词条")
    rows = [
        {"evidence_id": key, "evidence_type": "chunk", "text": text,
         "source_refs": [{"source_id": "shared", "usage_restrictions": key}]}
        for key, text in (("a", "Fixture Entry\nSame prose."), ("b", "测试词条\n同文"),
                          ("c", "Fixture Entry\nSame prose."))
    ]
    read = service._source_refs
    calls = []

    def tracked(row):
        calls.append(row["evidence_id"])
        return read(row)

    monkeypatch.setattr(service, "_source_refs", tracked)
    section = service._evidence_section(request, rows, entry, response_build_id=fake.build_id)
    assert [ref.usage_restrictions for ref in section.source_refs] == ["a", "b", "c"]
    assert section.data is not None
    assert [item.merged_evidence_count for item in section.data.items] == [1, 2]
    assert [ref.usage_restrictions for item in section.data.items for ref in item.source_refs] == ["b", "a", "c"]
    assert calls == ["a", "b", "c"]

    fake.repository.public_only = True
    calls.clear()
    public = service._evidence_section(request, rows, entry, response_build_id=fake.build_id)
    assert not calls
    assert [ref.source_id for ref in public.source_refs] == ["release:fixture-release"]
    assert public.data is not None and all(not item.source_refs for item in public.data.items)


def test_evidence_explains_owner_language_source_and_navigation() -> None:
    fake = _response("weapon")
    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    section = next(item for item in detail.sections if item.kind == "evidence")
    assert section.data is not None
    item = section.data.items[0]

    assert item.title == "所属词条待确认 · 游戏内文本（英文）"
    assert item.language == "en"
    assert item.evidence_kind == "游戏内文本"
    assert item.source_summary == "英文文本资料 · 记录 private-row"
    assert item.context_excerpt == "fixture evidence"
    assert item.related_entities[0].entity_id == "er:fixture:1"


def test_evidence_resolves_variant_owner_deduplicates_text_and_explains_source() -> None:
    fake = _response("weapon", entity_id="er:weapon:greatsword")
    fake.repository.entities_for_chunk = lambda chunk_id, limit=12: (
        {
            "entity_id": "er:weapon:gargoyle-greatsword",
            "entity_type": "weapon",
            "name_zh": "石像鬼大剑",
            "name_en": "Gargoyle's Greatsword",
        },
    )
    original_get = fake.get_entity

    def get_entity(entity_id: str) -> Any:
        response = original_get(entity_id)
        sources = [
            {
                "source_id": "game-text",
                "dataset": "elden-ring-msg",
                "table": "WeaponName.fmg+WeaponCaption.fmg",
                "file": "zhocn/item.msgbnd.dcx.json",
                "record_ids": ["3190200"],
            }
        ]
        response.evidence = [
            {
                "evidence_id": "evidence:keen",
                "chunk_id": "chunk:keen",
                "evidence_type": "chunk",
                "text": "锋利石像鬼大剑\n\n同一段武器说明。",
                "source_refs": sources,
            },
            {
                "evidence_id": "evidence:lightning",
                "chunk_id": "chunk:lightning",
                "evidence_type": "chunk",
                "text": "雷电石像鬼大剑\n\n同一段武器说明。",
                "source_refs": sources,
            },
        ]
        return response

    fake.get_entity = get_entity
    detail = EntryDetailService(fake).get_detail("er:weapon:greatsword")
    section = next(item for item in detail.sections if item.kind == "evidence")
    assert section.data is not None
    assert len(section.data.items) == 1
    item = section.data.items[0]
    assert item.title == "石像鬼大剑 · 物品说明（简体中文）"
    assert item.related_entities[0].entity_id == "er:weapon:gargoyle-greatsword"
    assert item.related_entities[0].role == "证据所属词条"
    assert item.variant_labels == ("锋利", "雷电")
    assert item.merged_evidence_count == 2
    assert item.source_summary == "游戏内简体中文文本 · 武器名称与说明 · 记录 3190200"


def test_dialogue_evidence_marks_complete_text_and_record_count() -> None:
    fake = _response("character", entity_id="er:npc:ranni")
    original_get = fake.get_entity

    def get_entity(entity_id: str) -> Any:
        response = original_get(entity_id)
        response.evidence = [
            {
                "evidence_id": "evidence:dialogue",
                "chunk_id": "chunk:dialogue",
                "evidence_type": "chunk",
                "text": "第一句。\n第二句。\n第三句。",
                "source_refs": [
                    {
                        "source_id": "talk",
                        "dataset": "elden-ring-msg",
                        "table": "TalkMsg.fmg",
                        "file": "zhocn/menu.msgbnd.dcx.json",
                        "record_ids": ["100", "110", "120"],
                    }
                ],
            }
        ]
        return response

    fake.get_entity = get_entity
    detail = EntryDetailService(fake).get_detail("er:npc:ranni")
    section = next(item for item in detail.sections if item.kind == "evidence")
    assert section.data is not None
    item = section.data.items[0]
    assert item.complete_text is True
    assert item.evidence_kind == "对话片段"
    assert item.text == "第一句。\n第二句。\n第三句。"
    assert item.source_summary == "游戏内简体中文对话 · 角色台词 · 3 条连续记录"


def test_public_profile_restricts_mechanics_without_local_fields() -> None:
    fake = _response(
        "weapon",
        profile="local-full",
        public_only=True,
        stats=[
            {
                "game_version": "1.17.1",
                "context": "shared",
                "damage_types": {"physical": 99},
                "source_refs": [{"source_id": "local-param", "path": "D:/private"}],
            }
        ],
    )
    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    weapon = next(item for item in detail.sections if item.kind == "weapon")
    assert weapon.availability == "restricted_by_profile"
    assert weapon.data is None
    wire = json.dumps(detail.model_dump(mode="json"), ensure_ascii=False).casefold()
    assert "private" not in wire
    assert "path" not in wire
    assert "record_id" not in wire


def test_weapon_skill_detail_separates_one_active_slot_from_candidates() -> None:
    fake = _response("weapon", entity_id="er:weapon:1000000")
    source_refs = [{"source_id": "local-regulation", "revision": "fixture"}]
    fake.repository.skills_for_weapon = lambda entity_id: (
        {
            "skill_entity_id": "er:skill:800",
            "name_zh": "碎步",
            "subcategory": "shared",
            "binding_kind": "built_in",
            "is_primary": True,
            "slot_role": "default_active",
            "is_default": True,
            "is_replaceable": True,
            "compatibility_category": "dagger",
            "resolution_status": "resolved",
            "source_refs": source_refs,
        },
        {
            "skill_entity_id": "er:skill:100",
            "name_zh": "狮子斩",
            "subcategory": "shared",
            "binding_kind": "ash_compatible",
            "is_primary": False,
            "slot_role": "compatible_candidate",
            "is_default": False,
            "is_replaceable": True,
            "compatibility_category": "dagger",
            "resolution_status": "resolved",
            "source_refs": source_refs,
        },
    )
    fake.repository.skill_references = lambda *args, **kwargs: ()
    detail = EntryDetailService(fake).get_detail("er:weapon:1000000")
    section = next(item for item in detail.sections if item.kind == "skill")
    assert section.data is not None
    assert [item.entity_id for item in section.data.records] == ["er:skill:800"]
    slot = section.data.active_slot
    assert slot is not None
    assert slot.capacity == 1
    assert slot.active_skill == slot.default_skill
    assert slot.active_skill is not None
    assert slot.active_skill.entity_id == "er:skill:800"
    assert [item.entity_id for item in slot.compatible_candidates] == ["er:skill:100"]
    assert slot.compatible_candidates[0].is_primary is False


def test_unresolved_weapon_skill_category_does_not_invent_candidates() -> None:
    fake = _response("weapon", entity_id="er:weapon:unknown-category")
    fake.repository.skills_for_weapon = lambda entity_id: (
        {
            "skill_entity_id": "er:skill:9999",
            "name_zh": "待确认战技",
            "subcategory": "unresolved",
            "binding_kind": "unresolved",
            "is_primary": True,
            "slot_role": "default_active",
            "is_default": True,
            "is_replaceable": False,
            "compatibility_category": None,
            "resolution_status": "unresolved",
            "source_refs": [{"source_id": "local-regulation", "revision": "fixture"}],
        },
    )
    fake.repository.skill_references = lambda *args, **kwargs: ()

    detail = EntryDetailService(fake).get_detail("er:weapon:unknown-category")
    section = next(item for item in detail.sections if item.kind == "skill")
    assert section.data is not None
    assert section.data.active_slot is not None
    assert section.data.active_slot.state == "unresolved"
    assert section.data.active_slot.compatible_candidates == ()


def test_unknown_entity_raises_a_specific_composition_error() -> None:
    fake = _response("weapon")
    fake.get_entity = lambda requested_id: SimpleNamespace(
        build_id="fixture-build",
        status="unknown_entity",
        entity=None,
    )
    with pytest.raises(EntryDetailNotFound):
        EntryDetailService(fake).get_detail("er:missing:1")


def test_drop_relations_are_bidirectional_and_empty_sections_are_omitted() -> None:
    source_refs = [
        {
            "source_id": "local-regulation",
            "revision": "fixture",
            "game_version": "1.17.1",
        }
    ]
    creature = _response(
        "creature", entity_id="er:npc:10", subcategory="creature"
    )
    creature.repository.drops_for_creature = lambda entity_id: (
        {
            "item_entity_id": "er:weapon:20",
            "entity_type": "weapon",
            "name_zh": "测试武器",
            "name_en": "Test Weapon",
            "source_refs": source_refs,
        },
    )
    creature.repository.creatures_for_drop = lambda entity_id: ()
    detail = EntryDetailService(creature).get_detail("er:npc:10")
    section = next(item for item in detail.sections if item.kind == "drops")
    assert section.data is not None
    assert section.data.direction == "creature_to_items"
    assert section.data.entities[0].entity_id == "er:weapon:20"

    empty_item = _response("weapon", entity_id="er:weapon:30")
    empty_item.repository.creatures_for_drop = lambda entity_id: ()
    assert "drops" not in {
        item.kind
        for item in EntryDetailService(empty_item).get_detail("er:weapon:30").sections
    }


def test_unknown_subcategory_uses_the_generic_section() -> None:
    detail = EntryDetailService(
        _response("weapon", subcategory="mystery")
    ).get_detail("er:fixture:1")

    assert detail.entry.detail_kind == "unknown"
    assert [section.kind for section in detail.sections] == [
        "overview",
        "generic",
        "evidence",
    ]


def test_facade_exposes_typed_detail_and_maps_unknown_entries() -> None:
    from pathlib import Path

    from elden_rag.storage import ReadOnlyRepository

    root = Path(__file__).resolve().parents[3]
    repository = ReadOnlyRepository.open_current(root / "artifacts" / "rag")
    try:
        facade = KnowledgeFacade(SearchService(repository))
        detail = facade.get_entry_detail("er:weapon:9060000")
        assert detail.entry.name_en == "Moonveil"
        assert detail.sections[0].kind == "overview"

        with pytest.raises(KnowledgeFacadeError) as caught:
            facade.get_entry_detail("er:missing:1")
        assert caught.value.code is FacadeErrorCode.NOT_FOUND
    finally:
        repository.close()


def test_equipment_detail_uses_selected_variant_and_keeps_safe_sources() -> None:
    fake = _response("weapon", stats=[{"weight": 999}])
    rows = [
        {"upgrade_level": level, "affinity": affinity, "weight": 1,
         "attack_power": {"physical": value, "magic": 0},
         "scaling_coefficients": {"strength": 0.5},
         "source_refs": [{"source_id": "params", "revision": "sha256:" + "a" * 64,
                          "table": "EquipParamWeapon", "record_id": "private-row"}]}
        for level, affinity, value in [(0, "standard", 10), (25, "standard", 20), (25, "heavy", 30)]
    ]
    fake.repository.detail_records_for_entity = lambda entity_id: [{
        "game_version": "1.17.1", "context": "shared",
        "computed": {"equipment": {"schema_version": "p10-equipment-v1", "rows": rows}},
    }]
    service = EntryDetailService(fake)
    default = next(s for s in service.get_detail("er:fixture:1").sections if s.kind == "weapon")
    assert len(default.data.stats) == 1
    assert default.data.stats[0].attack_power["physical"] == 10
    assert default.data.available_upgrade_levels == (0, 25)
    assert set(default.data.available_affinities) == {"standard", "heavy"}
    assert default.data.supports_affinity is True
    detail = service.get_detail(EntryDetailRequest(entity_id="er:fixture:1", upgrade_level=25, affinity="heavy", context="pve"))
    selected = next(s for s in detail.sections if s.kind == "weapon")
    assert selected.data.stats[0].attack_power["physical"] == 30
    assert selected.data.stats[0].damage_types["physical"] == 30
    assert selected.data.stats[0].context == "shared"
    assert selected.data.stats[0].source_refs[0].source_id == "params"
    wire = selected.model_dump_json()
    assert "private-row" not in wire
    assert "EquipParamWeapon" not in wire
    for request in [
        EntryDetailRequest(entity_id="er:fixture:1", upgrade_level=10),
        EntryDetailRequest(entity_id="er:fixture:1", affinity="occult"),
        EntryDetailRequest(entity_id="er:fixture:1", game_version="1.17.1", upgrade_level=99),
    ]:
        missing = next(s for s in service.get_detail(request).sections if s.kind == "weapon")
        assert missing.availability == "no_data"
        assert missing.data is None
    fake.repository.detail_records_for_entity = lambda entity_id: [{
        "game_version": "1.17.1", "context": "shared",
        "computed": {"equipment": {"schema_version": "p10-equipment-v1", "rows": rows[:1]}},
    }]
    unique = next(s for s in service.get_detail("er:fixture:1").sections if s.kind == "weapon")
    assert unique.data.supports_affinity is False
    fake.repository.detail_records_for_entity = lambda entity_id: [{
        "game_version": "1.17.1", "context": "shared",
        "computed": {"equipment": {"schema_version": "p10-equipment-v1", "rows": []}},
    }]
    empty = next(s for s in service.get_detail("er:fixture:1").sections if s.kind == "weapon")
    assert empty.availability == "no_data"
    assert empty.data is None


def test_public_detail_never_reads_private_equipment_projection() -> None:
    fake = _response("weapon", profile="local-full", public_only=True)
    def forbidden(entity_id):
        raise AssertionError("public profile must not read local mechanics")
    fake.repository.detail_records_for_entity = forbidden
    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    section = next(s for s in detail.sections if s.kind == "weapon")
    assert section.availability == "restricted_by_profile"
    assert section.data is None


def test_unknown_equipment_projection_version_is_rejected() -> None:
    fake = _response("weapon")
    fake.repository.detail_records_for_entity = lambda entity_id: [{
        "computed": {"equipment": {"schema_version": "p10-equipment-v99", "rows": []}},
    }]
    with pytest.raises(ValueError, match="unsupported equipment"):
        EntryDetailService(fake).get_detail("er:fixture:1")


def _enemy_response(**kwargs: Any) -> Any:
    from elden_rag.ingest.enemies import project_enemy
    fake = _response("boss", **kwargs)
    sources = [{"source_id": "local_regulation", "game_version": "1.17.1", "path": "D:/private/enemy.xml", "record_id": "123"}]
    stat = project_enemy({"hp": 0, "superArmorDurability": 80, "resist_poison": 999},
        {"regions": []}, sources, variant_id="npc:123", phase="boss_phase_1")
    fake.repository.detail_records_for_entity = lambda entity_id: [{
        "game_version": "1.17.1", "context": "pve", "source_refs": sources,
        "computed": {"enemy": {"schema_version": "p10-enemy-v1", "rows": [stat]}},
    }]
    return fake


def test_enemy_detail_preserves_base_scope_zero_and_safe_provenance() -> None:
    result = EntryDetailService(_enemy_response()).get_detail("er:fixture:1")
    section = next(s for s in result.sections if s.kind == "enemy")
    assert section.availability == "partial"
    assert section.context.context == "pve"
    assert section.data.stats[0].hp == 0
    assert section.data.stats[0].cycle is None
    assert section.data.stats[0].resistances["poison"].state == "known"
    assert "private" not in section.model_dump_json()
    assert "record_id" not in section.model_dump_json()


@pytest.mark.parametrize("selectors,expected", [({"game_version": "unknown"}, "unsupported_version"), ({"context": "pvp"}, "no_data"), ({"upgrade_level": 1}, "no_data")])
def test_enemy_detail_rejects_unavailable_conditions(selectors: dict, expected: str) -> None:
    result = EntryDetailService(_enemy_response()).get_detail(EntryDetailRequest(entity_id="er:fixture:1", **selectors))
    section = next(s for s in result.sections if s.kind == "enemy")
    assert section.availability == expected and section.data is None


def test_public_enemy_detail_does_not_read_local_parameters() -> None:
    fake = _enemy_response(profile="local-full", public_only=True)
    def forbidden(entity_id: str):
        raise AssertionError("public profile accessed local enemy data")
    fake.repository.detail_records_for_entity = forbidden
    section = next(s for s in EntryDetailService(fake).get_detail("er:fixture:1").sections if s.kind == "enemy")
    assert section.availability == "restricted_by_profile"


def test_enemy_projection_version_is_strict_and_old_build_remains_readable() -> None:
    fake = _response("creature")
    section = next(s for s in EntryDetailService(fake).get_detail("er:fixture:1").sections if s.kind == "enemy")
    assert section.availability == "no_data"
    fake.repository.detail_records_for_entity = lambda entity_id: [{"computed": {"enemy": {"schema_version": "future", "rows": []}}}]
    with pytest.raises(ValueError, match="unsupported enemy"):
        EntryDetailService(fake).get_detail("er:fixture:1")
    # Existing sections can still be consumed independently.
    result = EntryDetailService(fake).get_detail(EntryDetailRequest(entity_id="er:fixture:1", include=("overview", "evidence")))
    assert [s.kind for s in result.sections] == ["overview", "evidence"]
