"""The local effects endpoint joins the selected parameter, visible entries and default action."""
from __future__ import annotations

from dataclasses import replace
import gc
from types import SimpleNamespace
from urllib.parse import urlencode
from weakref import ref

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.testclient import TestClient
import pytest

from elden_rag.application import weapon_effects
from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_coatings import Coating
from elden_rag.application.weapon_effects import _COMBAT, _GAME_BUILD, _SOURCES, _TUTORIAL
from elden_rag.config import Profile
from elden_rag.interfaces import elemental_weapons as elemental_api
from elden_rag.interfaces import shield_ashes as shield_api
from elden_rag.interfaces import weapon_effects as effects_api
from elden_rag.interfaces.shield_ashes import install_shield_ashes
from elden_rag.interfaces.weapon_effects import install_weapon_effects
from elden_rag.retrieval.pagination import CursorMismatch
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.shield_ashes import ShieldAshReader
from elden_rag.storage.skill_owners import SkillBinding, SkillOwnerHit
from elden_rag.storage.weapon_effects import WeaponEffectPoint, WeaponEffectReader
from elden_rag.storage.weapon_smithing import WeaponSmithingReader


SWORD = "er:weapon:3000000"
AXE = "er:weapon:14500000"
SKILL = "er:skill:106"
ASH, OTHER_ASH = "er:gem:10000", "er:gem:10100"
ART, ART_MEMBER = "er:skill:100", "er:skill:101"
GREASE = "er:goods:1400"
MAGIC = "er:goods:4460"
LIGHTNING = "er:goods:6960"
GRIP = "er:accessory:8040"
THROW = "er:accessory:8110"
KINDS = {
    SWORD: "weapon", AXE: "weapon", SKILL: "skill", GREASE: "consumable", MAGIC: "sorcery",
    LIGHTNING: "incantation", GRIP: "talisman", THROW: "talisman", _COMBAT: "mechanic",
}
GREASES = tuple(f"er:goods:{number}" for number in (
    1400, 1410, 1420, 1430, 1440, 1450, 1460, 1470, 1480, 1490,
    1500, 1510, 1520, 1530, 1540, 1550, 1560, 1590,
    2001400, 2001410, 2001420, 2001430, 2001450, 2001480, 2001600,
    2001500, 2001510, 2001520, 2001530, 2001550,
))
SORCERIES = ("er:goods:4460", "er:goods:4490", "er:goods:4660")
INCANTATIONS = tuple(f"er:goods:{number}" for number in (6250, 6320, 6770, 6960, 6970, 7230))
EXCLUDED = {
    "er:goods:1690": "consumable", "er:goods:4470": "sorcery", "er:goods:6740": "incantation",
    "er:goods:2007010": "incantation", "er:goods:1570": "consumable", "er:goods:2001540": "consumable",
    "er:weapon:50110000": "ammo", "er:weapon:30030000": "shield",
}


def _entity(key, kind=None):
    _, family, number = key.split(":")
    table = {"weapon": "Weapon", "skill": "SwordArts", "goods": "Goods", "accessory": "Accessory", "gem": "Gem"}[family]
    return {
        "entity_id": key, "entity_type": kind or KINDS[key], "game_id": f"{table}:{number}", "build_id": "detail",
        "verification_status": "verified_by_game_id", "description": "synthetic description",
        "source_refs": [
            {"kind": "fact", "source_id": source, "revision": revision, "game_version": _GAME_BUILD,
             "license": "test-only", "usage_restrictions": "local-full"}
            for source, revision in _SOURCES.items()
        ],
    }


def _mechanic():
    return {
        "kind": "mechanic", "availability": "available", "context": {"context": "shared", "game_version": "1.17.1"},
        "source_refs": [{"kind": "fact", "source_id": _TUTORIAL, "revision": "1.17.1", "game_version": "1.17.1",
                         "usage_restrictions": "local-full"}],
        "data": {"dataset_id": "eldenring", "mode": "standard", "evidence_level": "game_text",
                 "rules": [{"title": "Rule", "description": "Example"}] * 5},
    }


@pytest.fixture
def mounted(monkeypatch, tmp_path):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    app = FastAPI()
    state = app.state
    state.dataset_id = "eldenring"
    state.detail_diagnostics = {"status": "ready"}
    state.local_entry_pins = {"eldenring": {"rag": ["rag", "a" * 64], "detail": ["detail", "b" * 64]}}
    state.mechanic = _mechanic()
    state.reads = []
    state.rows = {key: _entity(key) for key in KINDS if key != _COMBAT}
    state.bindings = (SkillBinding(SWORD, SkillOwnerHit("default", SKILL), True),)
    state.ashes = None
    state.candidates = ()
    state.ash_reads = []
    state.point = WeaponEffectPoint(SWORD, "3000000", "sha256:" + "1" * 64, True, False, True,
                                    False, False, 106, True, same_motion=True, upgrade_level=12)

    def repo(build, digest):
        path = tmp_path / build
        path.write_bytes(build.encode())
        return SimpleNamespace(build_id=build, manifest={"active_build_id": build, "database_sha256": digest * 64},
                               database_path=path, verified_database_identity=file_identity(path), public_only=False,
                               _overlay_mode=False, is_mod_guide=False)

    def service(repository):
        return SimpleNamespace(repository=repository, serving_dataset_id="eldenring", profile=Profile.LOCAL_FULL)

    detail = repo("detail", "b")
    detail.manifest.update(options={"detail_game_version": "1.17.1"},
                           rag_baseline={"build_id": "rag", "database_sha256": "a" * 64})
    detail.enrichments_for_entity = lambda key: (state.mechanic,) if key == _COMBAT else ()
    detail.get_entities_many = lambda keys: {key: state.rows[key] for key in keys if key in state.rows}
    def bindings(ids, *, incoming, compatible):
        assert ids == {state.point.member_id} and not incoming
        return state.candidates if compatible else state.bindings

    detail.skill_bindings = bindings
    state.detail_projection_service = service(detail)
    state.search_service = service(repo("rag", "a"))
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.repository, catalog.build_id = detail, detail.build_id
    catalog._canonical_by_member = {key: key for key in KINDS}
    catalog._all_entity_ids = set(KINDS)
    catalog.article_names = {key: "Example" for key in KINDS}
    catalog.article_names_en = {key: "Example EN" for key in KINDS}
    catalog.article_types = {key: [kind] for key, kind in KINDS.items()}
    catalog.member_ids = {key: (key,) for key in KINDS}
    catalog.equipment_hints = {SWORD: {"weapon_type": 5}, AXE: {"weapon_type": 23}}

    def read(self, repository, members, *, affinity, level):
        assert repository is detail
        state.reads.append((members, affinity, level))
        return state.point

    monkeypatch.setattr(WeaponEffectReader, "read", read)

    def compatible_ashes(self, repository, point):
        assert repository is detail
        state.ash_reads.append(point)
        return state.ashes

    monkeypatch.setattr(WeaponEffectReader, "compatible_ashes", compatible_ashes)
    state.reverse_reads = []
    base = replace(state.point, upgrade_level=0)
    state.enchantments = (
        replace(base, member_id=AXE, parameter_id="14500000", right_hand=False),
        replace(base, affinity="heavy", parameter_id="3000100"),
        base,
    )

    def enchantable(self, repository, members):
        assert repository is detail
        state.reverse_reads.append(members)
        if state.enchantments is None:
            return None
        return tuple(p for p in state.enchantments if p.member_id in members)

    monkeypatch.setattr(WeaponEffectReader, "enchantable", enchantable)
    monkeypatch.setattr(WeaponEffectReader, "weapon_revision", "sha256:" + "1" * 64)
    install_weapon_effects(app, tmp_path)
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12765)) as client:
        def fetch(owner=SWORD, query="affinity=standard&upgrade_level=12", **kwargs):
            return client.get(f"/v1/entries/{owner}/weapon-effects?{query}", **kwargs)

        def reverse(owner=GREASE, query="", **kwargs):
            return client.get(f"/v1/entries/{owner}/enchantable-weapons?{query}", **kwargs)

        state.reverse = reverse
        yield fetch, state


def _links(conditions):
    return [link["id"] for link in conditions["links"]]


def _add_article(state, key, kind):
    catalog = state.catalog_service
    state.rows[key] = _entity(key, "weapon" if kind == "ammo" else kind)
    catalog._canonical_by_member[key] = key
    catalog._all_entity_ids.add(key)
    catalog.article_names[key] = "同名"
    catalog.article_types[key] = [kind]
    catalog.member_ids[key] = (key,)


@pytest.fixture
def media(mounted):
    fetch, state = mounted
    for key, kind in {
        **dict.fromkeys(GREASES, "consumable"), **dict.fromkeys(SORCERIES, "sorcery"),
        **dict.fromkeys(INCANTATIONS, "incantation"), **EXCLUDED,
    }.items():
        _add_article(state, key, kind)
    return fetch, state


@pytest.fixture
def with_ashes(mounted):
    fetch, state = mounted
    _add_article(state, ASH, "ash_of_war")
    _add_article(state, OTHER_ASH, "ash_of_war")
    _add_article(state, ART, "skill")
    state.rows[ART_MEMBER] = _entity(ART_MEMBER, "skill")
    state.catalog_service._canonical_by_member[ART_MEMBER] = ART
    state.catalog_service.member_ids[ART] = (ART, ART_MEMBER)
    state.ashes = ((ASH, ART), (OTHER_ASH, ART_MEMBER))
    state.candidates = tuple(SkillBinding(SWORD, SkillOwnerHit("compatible", skill, ash), True)
                             for ash, skill in state.ashes)
    return fetch, state


def test_ashes_preserve_selected_affinity_and_exact_bound_skill_members(with_ashes):
    fetch, state = with_ashes
    repo = state.detail_projection_service.repository
    batches = []
    get = repo.get_entities_many

    def read(keys):
        batches.append(tuple(keys))
        return get(batches[-1])

    repo.get_entities_many = read
    row = fetch().json()["conditions"]
    assert row["ashes"] == [{"id": ASH, "skill_id": ART}, {"id": OTHER_ASH, "skill_id": ART_MEMBER}]
    assert len(batches) <= 2 and any({ASH, OTHER_ASH, ART, ART_MEMBER} <= set(keys) for keys in batches)
    standard = state.point
    state.ashes = ((OTHER_ASH, ART_MEMBER),)
    state.point = replace(standard, affinity="fire", parameter_id="3000400", enhance=False, upgrade_level=25)
    row = fetch(query="affinity=fire&upgrade_level=25").json()["conditions"]
    assert row["ashes"] == [{"id": OTHER_ASH, "skill_id": ART_MEMBER}]
    assert row["skill_id"] == SKILL and not row["can_enchant"]
    assert state.ash_reads == [standard, state.point]


def test_only_a_confirmed_empty_ash_selection_returns_an_empty_list(with_ashes):
    fetch, state = with_ashes
    state.ashes = ()
    assert fetch().json()["conditions"]["ashes"] == []
    state.ashes = None
    assert fetch().json()["conditions"]["ashes"] is None


def _assert_ashes_unavailable(fetch):
    row = fetch().json()["conditions"]
    assert row["ashes"] is None
    assert row["skill_id"] == SKILL and row["can_enchant"]
    assert _links(row) == [GREASE, MAGIC, LIGHTNING, GRIP, _COMBAT]
    assert row["links"][0]["coating"]["field"] == "fire"


@pytest.mark.parametrize("problem", [
    "wrong_affinity", "locked", "inferred", "missing_weapon_source", "merged_weapon", "unlisted_default",
])
def test_ash_reads_require_the_verified_weapon_coordinate_and_replaceable_slot(with_ashes, problem):
    fetch, state = with_ashes
    catalog = state.catalog_service
    if problem == "wrong_affinity":
        state.point = replace(state.point, affinity="heavy", parameter_id="3000100")
        data = fetch().json()
        assert data["availability"] == "no_data" and data["conditions"] is None and not state.ash_reads
        return
    elif problem == "locked":
        state.bindings = (replace(state.bindings[0], replaceable=False),)
    elif problem == "inferred":
        state.bindings = (replace(state.bindings[0], replacement_basis="infusion_enabled"),)
    elif problem == "missing_weapon_source":
        state.rows[SWORD]["source_refs"] = []
    elif problem == "merged_weapon":
        catalog._canonical_by_member[AXE] = SWORD
        catalog.member_ids[SWORD] = (SWORD, AXE)
    else:
        catalog.member_ids[SKILL] = ()
    row = fetch().json()["conditions"]
    assert row["ashes"] is None and not state.ash_reads
    assert row["can_enchant"] and GREASE in _links(row)


@pytest.mark.parametrize("problem", [
    "missing_ash", "wrong_ash_id", "hidden_ash", "merged_ash", "wrong_type", "hidden_skill",
    "stale_member", "duplicate_member", "wrong_skill_id", "withdrawn", "different_build", "wrong_revision",
])
def test_one_unverified_ash_or_skill_invalidates_just_the_candidate_list(with_ashes, problem):
    fetch, state = with_ashes
    catalog = state.catalog_service
    if problem == "missing_ash":
        del state.rows[OTHER_ASH]
    elif problem == "wrong_ash_id":
        state.rows[OTHER_ASH]["game_id"] = "Gem:10000"
    elif problem == "hidden_ash":
        catalog._all_entity_ids.remove(OTHER_ASH)
    elif problem == "merged_ash":
        catalog.member_ids[OTHER_ASH] = (OTHER_ASH, ASH)
    elif problem == "wrong_type":
        catalog.article_types[OTHER_ASH] = ["skill"]
    elif problem == "hidden_skill":
        catalog._all_entity_ids.remove(ART)
    elif problem == "stale_member":
        catalog.member_ids[ART] = (ART,)
    elif problem == "duplicate_member":
        catalog.member_ids[ART] = (ART, ART, ART_MEMBER)
    elif problem == "wrong_skill_id":
        state.rows[ART_MEMBER]["game_id"] = "SwordArts:100"
    elif problem == "withdrawn":
        state.rows[ART_MEMBER]["withdrawn"] = True
    elif problem == "different_build":
        state.rows[OTHER_ASH]["build_id"] = "other"
    else:
        state.rows[OTHER_ASH]["source_refs"][2]["revision"] = "other"
    _assert_ashes_unavailable(fetch)


@pytest.mark.parametrize("problem", [
    "binding_missing", "other_owner", "canonical_instead_of_member", "conflicting_binding", "not_replaceable",
    "default_instead_of_candidate", "inferred", "repeated_ash", "malformed", "active_skill", "wrong_family",
])
def test_ash_pairs_need_unique_exact_compatible_bindings(with_ashes, problem):
    fetch, state = with_ashes
    first, second = state.candidates
    if problem == "binding_missing":
        state.candidates = (first,)
    elif problem == "other_owner":
        state.candidates = (first, replace(second, weapon_id=AXE))
    elif problem == "canonical_instead_of_member":
        state.candidates = (first, replace(second, hit=replace(second.hit, skill_id=ART)))
    elif problem == "conflicting_binding":
        state.candidates += (replace(second, hit=replace(second.hit, skill_id=ART)),)
    elif problem == "not_replaceable":
        state.candidates = (first, replace(second, replaceable=False))
    elif problem == "default_instead_of_candidate":
        state.candidates = (first, replace(second, hit=replace(second.hit, mode="default")))
    elif problem == "inferred":
        state.candidates = (first, replace(second, replacement_basis="infusion_enabled"))
    elif problem == "repeated_ash":
        state.ashes += ((OTHER_ASH, ART_MEMBER),)
    elif problem == "malformed":
        state.ashes += ((None,),)
    elif problem == "active_skill":
        state.ashes = ((ASH, ART), (OTHER_ASH, SKILL))
        state.candidates = (first, replace(second, hit=replace(second.hit, skill_id=SKILL)))
    else:
        state.ashes += ((GREASE, ART),)
    _assert_ashes_unavailable(fetch)


@pytest.mark.parametrize("failure", ["reader", "batch"])
def test_ash_lookup_errors_do_not_break_the_weapon_panel(with_ashes, monkeypatch, failure):
    fetch, state = with_ashes
    repo = state.detail_projection_service.repository
    get = repo.get_entities_many

    def unavailable(*args):
        raise OSError("unavailable")

    def read(keys):
        if ASH in keys:
            raise ValueError("unreadable candidate")
        return get(keys)

    if failure == "reader":
        monkeypatch.setattr(WeaponEffectReader, "compatible_ashes", unavailable)
    else:
        repo.get_entities_many = read
    _assert_ashes_unavailable(fetch)


def test_all_registered_media_share_the_forward_and_reverse_hand_check(media):
    fetch, state = media
    spells = SORCERIES + INCANTATIONS
    assert set(weapon_effects._ENCHANTMENTS) == set(GREASES + spells)
    assert _links(fetch().json()["conditions"]) == [*GREASES, *spells, GRIP, _COMBAT]
    state.point = replace(state.enchantments[0], upgrade_level=12)
    assert _links(fetch(AXE).json()["conditions"]) == [*GREASES, THROW, _COMBAT]
    state.point = replace(state.point, enhance=False)
    assert _links(fetch(AXE).json()["conditions"]) == [THROW, _COMBAT]
    for key in GREASES + spells:
        result = state.reverse(key).json()
        assert result["entity_id"] == key and result["availability"] == "available"
        assert result["hand"] == ("unspecified" if key in GREASES else "right")
        assert {item["entity_id"]: item["affinities"] for item in result["items"]} == {
            SWORD: ["standard", "heavy"], **({AXE: ["standard"]} if key in GREASES else {}),
        }


def test_unregistered_goods_shields_and_ammo_never_open_weapon_parameters(media):
    fetch, state = media
    for key in EXCLUDED:
        assert state.reverse(key).json()["availability"] == "not_applicable"
        assert fetch(key).json()["availability"] == "not_applicable"
    assert not state.reads and not state.reverse_reads
    assert not set(EXCLUDED).intersection(_links(fetch().json()["conditions"]))
    assert state.reverse().json()["availability"] == "available"
    assert state.reverse_reads == [(SWORD, AXE)]


def test_missing_ambiguous_or_unverified_media_only_hide_their_own_links(media):
    fetch, state = media
    missing, ambiguous, wrong, blank = "er:goods:1590", "er:goods:2001550", "er:goods:6970", "er:goods:4490"
    del state.rows[missing]
    state.catalog_service.member_ids[ambiguous] = (ambiguous, "er:goods:2001540")
    state.rows[wrong]["source_refs"][2]["withdrawn"] = True
    state.catalog_service.article_names[blank] = "  "
    rejected = (missing, ambiguous, wrong, blank)
    row = fetch().json()["conditions"]
    assert row["can_enchant"] and row["skill_id"] == SKILL
    assert _links(row) == [key for key in (*GREASES, *SORCERIES, *INCANTATIONS, GRIP, _COMBAT)
                           if key not in rejected]
    for key in rejected:
        assert state.reverse(key).json()["availability"] == "no_data"
    assert not state.reverse_reads
    assert state.reverse("er:goods:2001600").json()["total"] == 2


def test_coating_contract_keeps_fixed_bonuses_separate_from_effects(media):
    fetch, state = media
    links = fetch().json()["conditions"]["links"]
    assert all(set(link) == {"id", "name", "name_en", "coating"} for link in links)
    coatings = {link["id"]: link["coating"] for link in links}
    assert all(set(coatings[key]) == {"field", "amount", "seconds", "effect"}
               for key in GREASES + SORCERIES + INCANTATIONS)
    assert coatings[GREASE] == {"field": "fire", "amount": 85, "seconds": 60, "effect": None}
    assert coatings["er:goods:2001500"] == {"field": "fire", "amount": 135, "seconds": 25, "effect": None}
    dragon = coatings["er:goods:1480"]
    assert dragon["field"] is dragon["amount"] is None and dragon["seconds"] == 60 and dragon["effect"]
    festive = coatings["er:goods:2001600"]
    assert (festive["field"], festive["amount"], festive["seconds"]) == ("holy", 100, 60)
    assert festive["effect"] and coatings[GRIP] is coatings[_COMBAT] is None
    for key in SORCERIES + INCANTATIONS:
        spell = coatings[key]
        assert spell["field"] is spell["amount"] is None and spell["seconds"] > 0 and spell["effect"]
    assert "coating" not in state.reverse("er:goods:2001600").text


def test_only_matching_local_sources_can_supply_coatings_and_missing_values_keep_links(mounted, monkeypatch):
    fetch, state = mounted
    calls = []

    def lookup(key):
        calls.append(key)
        return Coating(seconds=12) if key == MAGIC else None

    def invalidate_regulation(key):
        regulation, = (ref for ref in state.rows[key]["source_refs"] if ref["source_id"] == "local_regulation")
        regulation["revision"] = "sha256:" + "0" * 64

    monkeypatch.setattr(weapon_effects, "coating_for", lookup)
    invalidate_regulation(LIGHTNING)
    row = fetch().json()["conditions"]
    assert _links(row) == [GREASE, MAGIC, GRIP, _COMBAT]
    assert row["links"][1]["coating"] == {"field": None, "amount": None, "seconds": 12, "effect": None}
    assert all(link["coating"] is None for link in row["links"] if link["id"] != MAGIC)
    assert state.reverse(LIGHTNING).json()["availability"] == "no_data"
    assert state.reverse(MAGIC).json()["availability"] == "available"

    invalidate_regulation(SWORD)
    row = fetch().json()["conditions"]
    assert _links(row) == [GREASE, MAGIC, _COMBAT]
    assert all(link["coating"] is None for link in row["links"])
    state.point = replace(state.point, revision="other")
    assert fetch().json()["availability"] == "no_data"
    assert calls == [GREASE, MAGIC]


def test_configured_enchantment_changes_without_losing_a_verified_action(mounted):
    fetch, state = mounted
    response = fetch()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert (data["dataset_id"], data["build_id"], data["entity_id"]) == ("eldenring", "detail", SWORD)
    assert (data["context"], data["game_version"], data["availability"]) == ("shared", "1.17.1", "available")
    row = data["conditions"]
    assert row["member_id"] == SWORD and row["can_enchant"] and row["skill_id"] == SKILL
    assert _links(row) == [GREASE, MAGIC, LIGHTNING, GRIP, _COMBAT]
    assert row["links"][0]["name_en"] == "Example EN"
    assert all(term not in response.text for term in ("synthetic", "parameter_id", "local_regulation", "source_refs"))
    state.point = replace(state.point, affinity="fire", parameter_id="3000400", enhance=False, upgrade_level=25)
    fire = fetch(query="affinity=fire&upgrade_level=25").json()
    assert (fire["affinity"], fire["upgrade_level"]) == ("fire", 25)
    assert fire["conditions"]["can_enchant"] is False and fire["conditions"]["skill_id"] == SKILL
    assert _links(fire["conditions"]) == [GRIP, _COMBAT]
    assert state.reads == [((SWORD,), "standard", 12), ((SWORD,), "fire", 25)]


def test_attack_example_needs_member_motion_and_right_hand_spells_need_right_hand(mounted):
    fetch, state = mounted
    state.point = replace(state.point, member_id=AXE, parameter_id="14500000", right_hand=False)
    row = fetch(AXE).json()["conditions"]
    assert _links(row) == [GREASE, THROW, _COMBAT] and row["skill_id"] is None
    state.point = replace(state.point, same_motion=False, two_hand=False)
    row = fetch(AXE).json()["conditions"]
    assert not row["same_motion"] and _links(row) == [GREASE]
    assert row["links"][0]["coating"]["field"] == "fire"


@pytest.mark.parametrize("problem", [
    "hidden", "type", "game_id", "revision", "opinion", "edition", "withdrawn", "wrong_use", "revoked", "empty",
])
def test_unreadable_or_wrong_source_cannot_become_an_example(mounted, problem):
    fetch, state = mounted
    example = state.rows[MAGIC]
    if problem == "hidden":
        state.catalog_service._all_entity_ids.remove(MAGIC)
    elif problem == "type":
        state.catalog_service.article_types[MAGIC] = ["weapon"]
    elif problem == "game_id":
        example["game_id"] = "Goods:1400"
    elif problem == "revision":
        example["source_refs"][0]["revision"] = "sha256:" + "2" * 64
    elif problem == "opinion":
        example["source_refs"][1]["kind"] = "opinion"
    elif problem == "edition":
        example["build_id"] = "wrong"
    elif problem == "withdrawn":
        example["source_refs"][0]["withdrawn"] = True
    elif problem == "wrong_use":
        example["source_refs"][1]["uses"] = ["audit"]
    elif problem == "revoked":
        example["revoked"] = True
    else:
        example["description"] = "  "
    state.mechanic["source_refs"][0]["game_version"] = "other"
    assert _links(fetch().json()["conditions"]) == [GREASE, LIGHTNING, GRIP]
    reverse = state.reverse(MAGIC)
    if problem == "hidden":
        assert reverse.status_code == 404
    else:
        assert reverse.json()["availability"] == "no_data"
    assert not state.reverse_reads


@pytest.mark.parametrize("problem", ["hidden", "ambiguous", "wrong_skill", "ash", "unverified", "other_member"])
def test_skill_needs_the_exact_visible_default_not_a_candidate(with_ashes, problem):
    fetch, state = with_ashes
    if problem == "hidden":
        state.catalog_service._all_entity_ids.remove(SKILL)
    elif problem == "ambiguous":
        state.bindings *= 2
    elif problem == "wrong_skill":
        state.point = replace(state.point, skill_id=1178)
    elif problem == "ash":
        state.bindings = (SkillBinding(SWORD, SkillOwnerHit("compatible", SKILL, "er:gem:12"), True),)
    elif problem == "unverified":
        state.rows[SKILL]["source_refs"] = []
    else:
        state.bindings = (SkillBinding(AXE, SkillOwnerHit("default", SKILL), True),)
    row = fetch().json()["conditions"]
    assert row["skill_id"] is None and row["can_enchant"] is True
    assert row["ashes"] is None and not state.ash_reads


@pytest.mark.parametrize("problem", [
    "proxy", "public", "foreign", "old", "dataset", "catalog", "profile", "overlay", "guide", "version",
])
def test_unauthorized_reads_never_open_weapon_parameters(mounted, monkeypatch, problem):
    fetch, state = mounted
    headers = {}
    if problem == "proxy":
        headers["X-Forwarded-For"] = "127.0.0.1"
    elif problem == "public":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
    elif problem == "foreign":
        headers["Origin"] = "https://example.invalid"
    elif problem == "old":
        state.local_entry_pins["eldenring"]["detail"][0] = "old"
    elif problem == "dataset":
        state.dataset_id = "convergence"
    elif problem == "catalog":
        state.catalog_service.build_id = "mismatch"
    elif problem == "overlay":
        state.detail_projection_service.repository._overlay_mode = True
    elif problem == "guide":
        state.detail_projection_service.repository.is_mod_guide = True
    elif problem == "version":
        state.detail_projection_service.repository.manifest["options"]["detail_game_version"] = "1.16"
    else:
        state.detail_projection_service.repository.public_only = True
    data = fetch(headers=headers).json()
    assert data["availability"] == "no_data" and data["conditions"] is None
    assert state.reads == state.ash_reads == []
    reverse = state.reverse(headers=headers).json()
    assert reverse["availability"] == "no_data" and reverse["items"] == [] and reverse["total"] == 0
    assert reverse["affinities"] == reverse["weapon_types"] == []
    assert reverse["game_version"] is reverse["source_revision"] is reverse["hand"] is None
    assert not state.reverse_reads


def test_unknown_entries_missing_rows_and_a_different_member_do_not_fall_back(mounted):
    fetch, state = mounted
    assert fetch("er:weapon:1234567").status_code == 404
    assert fetch(SKILL).json()["availability"] == "not_applicable"
    assert state.reads == []
    state.point = replace(state.point, member_id=AXE)
    assert fetch().json()["conditions"] is None
    state.point = None
    assert fetch().json()["availability"] == "no_data"


def test_a_selected_member_keeps_its_own_flags_and_never_borrows_the_article_default(mounted):
    fetch, state = mounted
    state.catalog_service._canonical_by_member[AXE] = SWORD
    state.catalog_service.member_ids[SWORD] = (SWORD, AXE)
    assert fetch(AXE).json()["conditions"] is None
    state.point = replace(state.point, member_id=AXE, parameter_id="14500000", enhance=False)
    row = fetch(AXE).json()["conditions"]
    assert row["member_id"] == AXE and not row["can_enchant"] and row["skill_id"] is None
    assert _links(row) == [THROW, _COMBAT]
    assert fetch(SWORD).json()["conditions"] is None
    assert [members for members, _, _ in state.reads] == [(AXE,), (AXE,), (SWORD, AXE)]


@pytest.mark.parametrize("query", [
    "affinity=standard", "upgrade_level=2", "affinity=invalid&upgrade_level=12",
    "affinity=standard&upgrade_level=-1", "affinity=fire&upgrade_level=26",
    "affinity=fire&upgrade_level=1&affinity=standard", "affinity=fire&upgrade_level=12&context=pvp",
])
def test_invalid_or_ambiguous_configuration_never_opens_the_reader(mounted, query):
    fetch, state = mounted
    assert fetch(query=query).status_code == 422 and not state.reads


def test_enchantable_weapons_page_by_article_before_expanding_affinities(mounted):
    _, state = mounted
    response = state.reverse(query="limit=1")
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert (data["dataset_id"], data["build_id"], data["entity_id"]) == ("eldenring", "detail", GREASE)
    assert (data["context"], data["upgrade_level"], data["game_version"]) == ("shared", 0, "1.17.1")
    assert data["source_revision"] == state.point.revision and data["hand"] == "unspecified"
    assert data["availability"] == "available" and data["total"] == 2
    assert data["affinities"] == ["standard", "heavy"] and data["weapon_types"] == [5, 23]
    assert data["items"] == [{
        "entity_id": SWORD, "member_id": SWORD, "entity_type": "weapon", "name": "Example",
        "name_en": "Example EN", "weapon_type": 5, "affinities": ["standard", "heavy"],
    }]
    assert not any(key in response.text for key in ("synthetic", "parameter_id", "source_refs", "local_regulation"))
    cursor = data["next_cursor"]
    page = state.reverse(query=f"limit=1&cursor={cursor}").json()
    assert page["total"] == 2 and page["next_cursor"] is None
    assert [item["entity_id"] for item in page["items"]] == [AXE]
    assert state.reads == [] and state.reverse_reads == [(SWORD, AXE)] * 2
    for owner, query in ((MAGIC, "limit=1"), (GREASE, "limit=2"), (GREASE, "limit=1&affinity=heavy"),
                         (GREASE, "limit=1&weapon_type=5")):
        with pytest.raises(CursorMismatch):
            state.reverse(owner, f"{query}&cursor={cursor}")


@pytest.mark.parametrize("owner", [GREASE, MAGIC, LIGHTNING])
def test_enchantable_coordinates_have_the_same_medium_and_hand_as_forward_links(mounted, owner):
    fetch, state = mounted
    state.enchantments += (replace(state.point, affinity="fire", parameter_id="3000400", enhance=False,
                                   upgrade_level=0),)
    data = state.reverse(owner).json()
    assert data["hand"] == ("unspecified" if owner == GREASE else "right")
    assert data["total"] == (2 if owner == GREASE else 1)
    assert data["weapon_types"] == ([5, 23] if owner == GREASE else [5])
    actual = {(row["member_id"], a) for row in data["items"] for a in row["affinities"]}
    for point in state.enchantments:
        state.point = point
        links = _links(fetch(point.member_id, f"affinity={point.affinity}&upgrade_level=0").json()["conditions"])
        assert ((point.member_id, point.affinity) in actual) == (owner in links)


def test_affinity_and_type_intersect_without_hiding_other_filter_choices(mounted):
    _, state = mounted
    data = state.reverse(query="affinity=heavy&weapon_type=5").json()
    assert data["total"] == 1 and data["items"][0]["affinities"] == ["heavy"]
    assert data["items"][0]["member_id"] == SWORD
    for query in ("affinity=heavy&weapon_type=23", "affinity=fire", "weapon_type=0"):
        result = state.reverse(query=query).json()
        assert result["availability"] == "empty" and result["items"] == [] and result["total"] == 0
        assert result["affinities"] == ["standard", "heavy"] and result["weapon_types"] == [5, 23]
        assert result["next_cursor"] is None and result["source_revision"] == data["source_revision"]


def test_missing_or_mixed_evidence_cannot_be_reported_as_an_empty_set(mounted):
    _, state = mounted
    assert state.reverse("er:goods:123456").status_code == 404
    assert state.reverse(GRIP).json()["availability"] == "not_applicable"
    assert not state.reverse_reads
    for points in (None, (replace(state.point, revision="other"),), (replace(state.point, affinity="unknown"),)):
        state.enchantments = points
        result = state.reverse().json()
        assert result["availability"] == "no_data" and result["source_revision"] is None
    state.enchantments = ()
    empty = state.reverse().json()
    assert empty["availability"] == "empty" and empty["source_revision"] == state.point.revision


@pytest.mark.parametrize("problem", ["hidden", "mixed", "alias", "not_singleton"])
def test_reverse_only_indexes_reopenable_visible_weapon_members(mounted, problem):
    _, state = mounted
    cat = state.catalog_service
    if problem == "hidden":
        cat._all_entity_ids.remove(SWORD)
    elif problem == "mixed":
        cat.article_types[SWORD] = ["weapon", "shield"]
    elif problem == "alias":
        cat._canonical_by_member[SWORD] = AXE
    else:
        cat.member_ids[SWORD] = (SWORD, "er:weapon:3000001")
    cat.equipment_hints[AXE] = {"weapon_type": True}
    result = state.reverse().json()
    assert state.reverse_reads == [(AXE,)]
    assert result["total"] == 1 and result["items"][0]["entity_id"] == AXE
    assert result["weapon_types"] == [] and result["items"][0]["weapon_type"] is None


@pytest.mark.parametrize("query", [
    "limit=0", "limit=51", "limit=3&limit=4", "limit=03", "weapon_type=-1", "weapon_type=256",
    "weapon_type=5.0", "affinity=other", "affinity=heavy&affinity=heavy", "cursor=", "cursor=a%2Fb",
    "context=pvp", "upgrade_level=25",
])
def test_enchantable_queries_reject_unknown_coordinates_before_indexing(mounted, query):
    _, state = mounted
    assert state.reverse(query=query).status_code == 422 and not state.reverse_reads


@pytest.mark.parametrize("problem", ["duplicate", "revoked"])
def test_reverse_does_not_publish_a_partial_or_duplicated_weapon_list(mounted, problem):
    _, state = mounted
    assert state.reverse().json()["availability"] == "available"
    if problem == "duplicate":
        state.enchantments += (state.enchantments[-1],)
    else:
        state.rows[SWORD]["revoked"] = True
    result = state.reverse().json()
    assert result["availability"] == "no_data" and result["total"] == 0


@pytest.fixture
def elemental_reader(monkeypatch, tmp_path):
    """Call the handler directly. No server, transport, listener or production database."""
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    app = FastAPI()
    state = app.state
    state.dataset_id = "eldenring"
    state.detail_diagnostics = {"status": "ready", "build_id": "detail"}
    state.detail_enabled = True
    state.local_entry_pins = {"eldenring": {"rag": ["rag", "a" * 64], "detail": ["detail", "b" * 64]}}

    def service(build, digest):
        path = tmp_path / build
        path.write_bytes(build.encode())
        repo = SimpleNamespace(
            build_id=build, manifest={"active_build_id": build, "database_sha256": digest * 64},
            verified_database_identity=file_identity(path), database_path=path,
            public_only=False, _overlay_mode=False, _closed=False, is_mod_guide=False,
        )
        return SimpleNamespace(repository=repo, serving_dataset_id="eldenring", profile=Profile.LOCAL_FULL)

    state.search_service = service("rag", "a")
    state.detail_projection_service = service("detail", "b")
    detail = state.detail_projection_service.repository
    detail.manifest.update(options={"detail_game_version": "1.17.1"},
                           rag_baseline={"build_id": "rag", "database_sha256": "a" * 64})
    state.catalog_service = SimpleNamespace(repository=detail, build_id="detail", _closed=False)
    state.calls = 0
    state.on_read = lambda: None

    def read(catalog, repository, **kwargs):
        assert catalog is state.catalog_service and repository is detail and kwargs["permitted"] is True
        state.calls += 1
        state.on_read()
        return elemental_api.ElementalWeapons(build_id="detail", field="fire", level=12, items=())

    monkeypatch.setattr(elemental_api, "_approved", lambda repo: repo is detail)
    monkeypatch.setattr(elemental_api, "read_elemental_weapons", read)
    elemental_api.install_elemental_weapons(app)
    route = next(r for r in app.routes if r.path == "/v1/elemental-weapons")

    def request(*, headers=(), client="127.0.0.1", host=b"localhost"):
        req = Request({"type": "http", "app": app, "path": route.path, "scheme": "http",
                       "query_string": b"field=fire&level=12", "headers": [(b"host", host), *headers],
                       "client": (client, 1000) if client else None})
        response = Response()
        try:
            return route.endpoint(req, response, field="fire", level="12")
        finally:
            assert response.headers["cache-control"] == "private, no-store"

    return state, request


@pytest.mark.parametrize("args", [
    {"headers": [(b"x-forwarded-for", b"127.0.0.1")]}, {"headers": [(b"forwarded", b"for=localhost")]},
    {"headers": [(b"origin", b"https://elsewhere.invalid")]}, {"headers": [(b"sec-fetch-site", b"cross-site")]},
    {"client": "192.0.2.19"}, {"client": None}, {"host": b"remote.invalid"},
])
def test_elemental_requires_local_unforwarded_authority_before_any_read(elemental_reader, args):
    state, request = elemental_reader
    assert request().level == 12
    with pytest.raises(HTTPException) as error:
        request(**args)
    assert error.value.status_code == 404 and state.calls == 1


@pytest.mark.parametrize("during", [False, True], ids=["before", "during"])
@pytest.mark.parametrize("fault", [
    "rag_revoked", "detail_revoked", "rag_options", "detail_options", "rag_public", "detail_public",
    "rag_replaced", "detail_replaced", "overlay", "public_base", "profile", "dataset", "pins", "catalog", "version",
])
def test_elemental_rechecks_both_bound_releases_before_return(elemental_reader, monkeypatch, fault, during):
    state, request = elemental_reader
    search = state.search_service.repository
    detail = state.detail_projection_service.repository
    assert request().build_id == "detail"

    def revoke():
        target = search if fault.startswith("rag_") else detail
        if fault.endswith("_revoked"):
            target.manifest["withdrawn"] = True
        elif fault.endswith("_options"):
            target.manifest.setdefault("options", {})["revoked"] = True
        elif fault.endswith("_public"):
            target.public_only = True
        elif fault.endswith("_replaced"):
            target.database_path.write_bytes(b"changed backing file")
        elif fault == "overlay":
            search._overlay_mode = True
        elif fault == "public_base":
            monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://public.invalid")
        elif fault == "profile":
            state.search_service.profile = None
        elif fault == "dataset":
            state.dataset_id = "other"
        elif fault == "pins":
            state.local_entry_pins.clear()
        elif fault == "catalog":
            state.catalog_service._closed = True
        elif fault == "version":
            detail.manifest["options"]["detail_game_version"] = "1.16"

    if during:
        state.on_read = revoke
    else:
        revoke()
    with pytest.raises(HTTPException) as error:
        request()
    assert error.value.status_code in (404, 503)
    assert state.calls == 1 + int(during)


@pytest.mark.parametrize("fault", ["revoked", "options", "overlay"])
def test_search_layer_withdrawal_denies_both_directions_without_parameter_reads(mounted, fault):
    fetch, state = mounted
    repo = state.search_service.repository
    if fault == "options":
        repo.manifest["options"] = {"withdrawn": True}
    elif fault == "revoked":
        repo.manifest["revoked"] = True
    else:
        repo._overlay_mode = True
    assert fetch().json()["availability"] == state.reverse().json()["availability"] == "no_data"
    assert state.reads == state.ash_reads == state.reverse_reads == []


def test_withdrawal_inside_effects_read_cannot_publish_prior_approval(mounted, monkeypatch):
    fetch, state = mounted
    original = WeaponEffectReader.read

    def read(*args, **kwargs):
        result = original(*args, **kwargs)
        state.search_service.repository.manifest["revoked"] = True
        return result

    monkeypatch.setattr(WeaponEffectReader, "read", read)
    result = fetch()
    assert result.status_code == 503 and "conditions" not in result.json()
    assert len(state.reads) == 1
    assert fetch().json()["availability"] == "no_data" and len(state.reads) == 1


def _mount_weapon_readers(tmp_path):
    app = FastAPI()
    install_weapon_effects(app, tmp_path)
    install_shield_ashes(app, tmp_path)
    endpoints = {r.path.rsplit("/", 1)[-1]: r.endpoint for r in app.routes if r.path.startswith("/v1/entries/")}
    readers = {type(reader): reader for reader in app.state._route_readers.values()}
    assert set(readers) == {WeaponEffectReader, WeaponSmithingReader, ShieldAshReader}
    assert len(app.state._route_readers) == 3 and len(endpoints) == 5
    return app, endpoints, readers


def test_retaining_weapon_endpoints_releases_all_three_readers_and_their_original_locks(tmp_path):
    def installed():
        app, endpoints, readers = _mount_weapon_readers(tmp_path)
        locks = [reader._lock for reader in readers.values()]
        locks.extend(readers[cls]._reverse_lock for cls in (WeaponEffectReader, ShieldAshReader))
        assert len(set(locks)) == 5
        return list(endpoints.values()), [ref(obj) for obj in (app, *readers.values(), *locks)]

    retained = []
    for _ in range(2):
        endpoints, references = installed()
        retained.extend(endpoints)
        gc.collect()
        assert all(weak() is None for weak in references)
    assert len(set(retained)) == 10


def test_each_weapon_route_uses_its_own_bound_reader_and_denies_substitution(elemental_reader, tmp_path, monkeypatch):
    state, _ = elemental_reader
    app, endpoints, readers = _mount_weapon_readers(tmp_path)
    state._route_readers = app.state._route_readers
    app.state = state
    foreign = FastAPI()
    foreign.state = app.state
    for module, key in (
        (effects_api, "read_affinity_options"), (effects_api, "read_weapon_effects"),
        (effects_api, "read_enchantable_weapons"), (effects_api, "read_weapon_smithing"),
        (shield_api, "read_shield_ashes"),
    ):
        monkeypatch.setattr(module, key, lambda catalog, repo, reader, **kwargs: reader)
    shared = {"affinity": "standard", "upgrade_level": 12}
    routes = (
        ("affinity-options", WeaponEffectReader, {"upgrade_level": 12}),
        ("weapon-effects", WeaponEffectReader, shared),
        ("enchantable-weapons", WeaponEffectReader, {"affinity": "standard", "limit": 5,
                                                     "weapon_type": None, "cursor": None}),
        ("smithing", WeaponSmithingReader, {"affinity": "standard", "from_level": 0, "to_level": 12}),
        ("shield-ashes", ShieldAshReader, shared),
    )

    def invoke(owner, name, params):
        query = urlencode({k: v for k, v in params.items() if v is not None}).encode()
        request = Request({"type": "http", "app": owner, "scheme": "http", "path": "/" + name,
                           "query_string": query, "headers": [(b"host", b"localhost")], "client": ("127.0.0.1", 1)})
        return endpoints[name](request, Response(), SWORD, **params)

    for name, cls, params in routes:
        assert invoke(app, name, params) is invoke(app, name, params) is readers[cls]
        with pytest.raises(HTTPException) as error:
            invoke(foreign, name, params)
        assert error.value.status_code == 503 and error.value.headers == {"Cache-Control": "private, no-store"}
    del app.state._route_readers
    for name, _, params in routes:
        with pytest.raises(HTTPException) as error:
            invoke(app, name, params)
        assert error.value.status_code == 503 and error.value.headers == {"Cache-Control": "private, no-store"}


@pytest.mark.parametrize("scope,field,value", [
    ("item", "availability", "no_data"), ("item", "display_allowed", False),
    ("item", "unknown", True), ("item", "name_zh", "来自另一版"),
    ("source", "display_allowed", False), ("source", "availability", "withdrawn"),
    ("source", "unknown", True),
])
def test_denied_or_relabelled_consumable_cannot_supply_either_direction(mounted, scope, field, value):
    fetch, state = mounted
    item = state.rows[GREASE]
    target = item if scope == "item" else item["source_refs"][1]
    target[field] = value
    links = _links(fetch().json()["conditions"])
    assert GREASE not in links and MAGIC in links
    assert state.reverse(GREASE).json()["availability"] == "no_data"
    assert state.reverse_reads == []
    del target[field]
    assert GREASE in _links(fetch().json()["conditions"])
    assert state.reverse(GREASE).json()["total"] == 2


@pytest.mark.parametrize("fault", ["item", "source", "catalog", "identity"])
def test_reverse_withdrawal_during_parameter_lookup_never_publishes_a_page(mounted, monkeypatch, fault):
    _, state = mounted
    before = WeaponEffectReader.enchantable

    def withdraw(*args, **kwargs):
        points = before(*args, **kwargs)
        if fault == "item":
            state.rows[GREASE]["withdrawn"] = True
        elif fault == "source":
            state.rows[GREASE]["source_refs"][0]["revoked"] = True
        elif fault == "catalog":
            state.catalog_service.article_names[GREASE] = "重新登记的同号条目"
        else:
            state.catalog_service.member_ids[SWORD] = (AXE,)
        return points

    original = state.catalog_service.article_names[GREASE]
    with monkeypatch.context() as edit:
        edit.setattr(WeaponEffectReader, "enchantable", withdraw)
        data = state.reverse(GREASE, "limit=1").json()
        assert data["availability"] == "no_data" and data["total"] == 0
        assert not data["items"] and not data["affinities"] and data["next_cursor"] is None
    state.rows[GREASE].pop("withdrawn", None)
    state.rows[GREASE]["source_refs"][0].pop("revoked", None)
    state.catalog_service.article_names[GREASE] = original
    state.catalog_service.member_ids[SWORD] = (SWORD,)
    assert state.reverse(GREASE).json()["total"] == 2


@pytest.mark.parametrize("fault", ["item", "source", "membership", "skill"])
def test_forward_rechecks_link_evidence_after_optional_spell_reads(mounted, monkeypatch, fault):
    fetch, state = mounted

    def withdraw(*_):
        if fault == "item":
            state.rows[GREASE]["revoked"] = True
        elif fault == "source":
            state.rows[GREASE]["source_refs"][0]["withdrawn"] = True
        elif fault == "membership":
            state.catalog_service.member_ids[GREASE] = (GREASE, MAGIC)
        else:
            state.rows[SKILL]["display_allowed"] = False
        return {}

    monkeypatch.setattr(weapon_effects, "read_spell_costs", withdraw)
    row = fetch().json()["conditions"]
    assert row["can_enchant"] and MAGIC in _links(row)
    if fault == "skill":
        assert row["skill_id"] is None and row["ashes"] is None
    else:
        assert GREASE not in _links(row)


@pytest.mark.parametrize("fault", ["weapon", "weapon_ref", "wrong_kind"])
def test_withdrawn_weapon_evidence_cannot_authorize_conditions_or_costs(mounted, fault):
    fetch, state = mounted
    row = state.rows[SWORD]
    if fault == "weapon":
        row["withdrawn"] = True
    elif fault == "weapon_ref":
        row["source_refs"][0]["revoked"] = True
    else:
        row["entity_type"] = "shield"
    assert fetch().json()["conditions"] is None
    assert state.reverse(GREASE).json()["availability"] == "no_data"


@pytest.mark.parametrize("change", ["member", "hand", "affinity", "category", "relabel"])
def test_reverse_cursor_cannot_continue_across_a_changed_verified_population(mounted, change):
    _, state = mounted
    cursor = state.reverse(query="limit=1").json()["next_cursor"]
    assert cursor
    catalog = state.catalog_service
    if change == "member":
        catalog.member_ids[AXE] = ()
    elif change == "hand":
        state.enchantments = tuple(replace(p, enhance=False) if p.member_id == AXE else p for p in state.enchantments)
    elif change == "affinity":
        state.enchantments = tuple(p for p in state.enchantments if p.affinity != "heavy")
    elif change == "category":
        catalog.equipment_hints[AXE]["weapon_type"] = 11
    else:
        catalog.article_names[GREASE] = "同号另一物"
    with pytest.raises(CursorMismatch):
        state.reverse(query=f"limit=1&cursor={cursor}")


@pytest.mark.parametrize("change", ["base", "affinity", "mislabel"])
def test_reverse_refuses_borrowed_parameters_and_names(mounted, change):
    _, state = mounted
    if change == "mislabel":
        state.rows[SWORD]["name_zh"] = "另一把剑"
    else:
        parameter = "14500000" if change == "base" else "3000400"
        state.enchantments = (*state.enchantments[:-1], replace(state.enchantments[-1], parameter_id=parameter))
    result = state.reverse().json()
    assert result["availability"] == "no_data" and not result["items"] and not result["affinities"]


@pytest.mark.parametrize("change", ["active", "ash", "skill", "membership"])
def test_late_withdrawal_removes_the_whole_verified_ash_set_without_extra_reads(with_ashes, monkeypatch, change):
    fetch, state = with_ashes
    repo = state.detail_projection_service.repository
    before = repo.get_entities_many
    batches = []

    def observe(keys):
        batches.append(keys)
        return before(keys)

    def revoke(*_):
        if change == "active":
            state.rows[SKILL]["source_refs"][1]["revoked"] = True
        elif change == "ash":
            state.rows[OTHER_ASH]["display_allowed"] = False
        elif change == "skill":
            state.rows[ART_MEMBER]["source_refs"][0]["withdrawn"] = True
        else:
            state.catalog_service.member_ids[ART] = (ART,)
        return {}

    monkeypatch.setattr(repo, "get_entities_many", observe)
    monkeypatch.setattr(weapon_effects, "read_spell_costs", revoke)
    row = fetch().json()["conditions"]
    assert row["ashes"] is None and row["can_enchant"] and GREASE in _links(row)
    assert row["skill_id"] == (None if change == "active" else SKILL)
    assert sum(OTHER_ASH in batch for batch in batches) == 1


@pytest.mark.parametrize("key,value", [
    ("subcategory", "shield"), ("subcategory", "ammo"), ("subcategory", "arrow"), ("subcategory", "bolt"),
    ("name_zh", "另一版的混种大剑"), ("context", "pvp"),
])
def test_same_id_does_not_override_a_conflicting_weapon_declaration(mounted, key, value):
    fetch, state = mounted
    state.rows[SWORD][key] = value
    assert fetch().json()["availability"] == "no_data"
    assert state.reverse().json()["availability"] == "no_data"
    del state.rows[SWORD][key]
    assert fetch().json()["availability"] == "available"
    assert state.reverse().json()["total"] == 2


@pytest.mark.parametrize("change", ["sibling", "active", "identity", "gone"])
@pytest.mark.parametrize("empty", [False, True])
def test_ash_confirmation_cannot_outlive_the_slot_or_member(with_ashes, change, empty, monkeypatch):
    fetch, state = with_ashes
    catalog = state.catalog_service

    def select(*_):
        if change == "sibling":
            catalog.member_ids[SKILL] = (SKILL, ART_MEMBER)
        elif change == "active":
            catalog.member_ids[SKILL] = ()
        elif change == "identity":
            catalog._canonical_by_member[SKILL] = ART
        else:
            catalog._all_entity_ids.remove(SKILL)
        return () if empty else state.ashes

    monkeypatch.setattr(WeaponEffectReader, "compatible_ashes", select)
    row = fetch().json()["conditions"]
    assert row["ashes"] is None and row["can_enchant"] and GREASE in _links(row)


@pytest.mark.parametrize("level", [1, 12, False, 0.0])
def test_reverse_only_accepts_points_bound_to_the_exact_integer_base_level(mounted, level):
    _, state = mounted
    base = state.enchantments
    state.enchantments = (*base[:-1], replace(base[-1], upgrade_level=level))
    result = state.reverse(query="limit=1").json()
    assert result["availability"] == "no_data" and result["total"] == 0 and result["next_cursor"] is None
    state.enchantments = base
    assert state.reverse(query="limit=1").json()["total"] == 2


@pytest.mark.parametrize("change", [
    {"upgrade_level": 0}, {"upgrade_level": 12.0}, {"parameter_id": "3000400"},
    {"affinity": "fire"}, {"affinity": "fire", "parameter_id": "3000400"},
])
def test_forward_conditions_require_the_exact_requested_parameter_and_level(with_ashes, change):
    fetch, state = with_ashes
    state.point = replace(state.point, **change)
    data = fetch().json()
    assert data["availability"] == "no_data" and data["conditions"] is None and not state.ash_reads


SHIELD, OTHER_SHIELD = "er:weapon:31130000", "er:weapon:31190000"


@pytest.fixture
def shield_choices(with_ashes, tmp_path, monkeypatch):
    _, state = with_ashes
    for key in (SHIELD, OTHER_SHIELD):
        _add_article(state, key, "shield")
    state.point = replace(state.point, member_id=SHIELD, parameter_id="31130000")
    state.candidates = tuple(replace(row, weapon_id=SHIELD) for row in state.candidates)
    repo = state.detail_projection_service.repository
    batch = repo.get_entities_many

    def read_entity(key):
        state.reads.append(key)
        return state.rows.get(key)

    def read_batch(keys):
        state.reads.append(tuple(keys))
        return batch(keys)

    def read_point(self, repository, member, affinity, level):
        assert repository is repo and member == SHIELD
        state.on_point()
        return state.point

    state.on_point = lambda: None
    repo.get_entity = read_entity
    repo.get_entities_many = read_batch
    monkeypatch.setattr(ShieldAshReader, "read_shield", read_point)
    reader = ShieldAshReader(tmp_path)

    def fetch(affinity="standard", level=12, *, permitted=True, dataset="eldenring"):
        return shield_api.read_shield_ashes(
            state.catalog_service, repo, reader, entity_id=SHIELD, affinity=affinity, level=level,
            dataset_id=dataset, permitted=permitted,
        )

    return fetch, state


@pytest.mark.parametrize("change", [
    {"member_id": OTHER_SHIELD, "parameter_id": "31190000"},
    {"affinity": "fire", "parameter_id": "31130400"},
    {"parameter_id": "31130400"}, {"upgrade_level": 0}, {"upgrade_level": 12.0},
    {"revision": "sha256:" + "2" * 64},
])
def test_shield_rejects_substituted_point_before_skill_or_ash_reads(shield_choices, change):
    fetch, state = shield_choices
    original = state.point
    state.point = replace(original, **change)
    state.candidates = tuple(replace(row, weapon_id=state.point.member_id) for row in state.candidates)
    result = fetch()
    assert result.source_revision is result.skill_id is result.ashes is None
    assert state.reads == [SHIELD] and not state.ash_reads
    state.point = original
    state.ashes = ()
    assert fetch().ashes == ()


@pytest.mark.parametrize("when,key,source", [
    ("point", SHIELD, False), ("point", SHIELD, True),
    ("options", SHIELD, False), ("options", SHIELD, True),
    ("options", SKILL, False), ("options", SKILL, True),
    ("options", ASH, True), ("options", ART_MEMBER, False),
])
def test_shield_rechecks_held_records_after_ash_lookup(shield_choices, when, key, source):
    fetch, state = shield_choices
    repo = state.detail_projection_service.repository
    row = state.rows[key]["source_refs"][0] if source else state.rows[key]
    batch = repo.get_entities_many

    def revoke():
        row["withdrawn"] = True

    def read_batch(keys):
        result = batch(keys)
        revoke()
        return result

    if when == "point":
        state.on_point = revoke
    else:
        repo.get_entities_many = read_batch
    denied = fetch()
    assert denied.source_revision is denied.skill_id is denied.ashes is None
    if when == "point":
        assert state.reads == [SHIELD] and not state.ash_reads
    del row["withdrawn"]
    state.on_point = lambda: None
    repo.get_entities_many = batch
    state.reads.clear()
    valid = fetch()
    assert valid.skill_id == SKILL and valid.source_revision == state.point.revision
    assert tuple((item.id, item.skill_id) for item in valid.ashes) == state.ashes
    assert state.reads == [SHIELD, SKILL, (ASH, OTHER_ASH, ART, ART_MEMBER)]


@pytest.mark.parametrize("affinity,level,parameter", [
    ("standard", 0, "31130000"), ("fire", 12, "31130400"), ("occult", 25, "31131200"),
])
def test_shield_keeps_exact_affinity_and_level_at_boundaries(shield_choices, affinity, level, parameter):
    fetch, state = shield_choices
    state.point = replace(state.point, affinity=affinity, upgrade_level=level, parameter_id=parameter)
    result = fetch(affinity, level)
    assert (result.entity_id, result.affinity, result.upgrade_level) == (SHIELD, affinity, level)
    assert result.skill_id == SKILL and len(result.ashes) == 2


@pytest.mark.parametrize("kwargs", [
    {"level": False}, {"level": 12.0}, {"level": -1}, {"level": 26}, {"affinity": "unknown"},
    {"dataset": "shared-edition"}, {"permitted": 1}, {"permitted": False},
])
def test_invalid_shield_requests_do_not_open_local_rows(shield_choices, kwargs):
    fetch, state = shield_choices
    with pytest.raises(weapon_effects.UnknownWeaponEntry):
        fetch(**kwargs)
    assert not state.reads and not state.ash_reads


@pytest.fixture
def shield_route(shield_choices, tmp_path):
    _, state = shield_choices
    app = FastAPI()
    app.state = state
    state.detail_enabled = True
    state.detail_diagnostics["build_id"] = "detail"
    install_shield_ashes(app, tmp_path)
    route = next(r for r in app.routes if r.path.endswith("/shield-ashes"))

    def read(query=b"upgrade_level=12&affinity=standard"):
        request = Request({"type": "http", "app": app, "path": route.path, "scheme": "http",
                           "query_string": query, "headers": [(b"host", b"localhost")], "client": ("127.0.0.1", 1)})
        response = Response()
        try:
            return route.endpoint(request, response, SHIELD, affinity="standard", upgrade_level=12)
        finally:
            assert response.headers["cache-control"] == "private, no-store"

    return read, state


@pytest.mark.parametrize("query", [
    b"affinity=fire&upgrade_level=12", b"affinity=standard&upgrade_level=012",
    b"upgrade_level=12&upgrade_level=12", b"affinity=standard&upgrade_level=12&affinity=standard",
])
def test_shield_route_binds_each_query_axis_once(shield_route, query):
    read, state = shield_route
    with pytest.raises(HTTPException) as error:
        read(query)
    assert error.value.status_code == 422 and not state.reads
    assert read().skill_id == SKILL


@pytest.mark.parametrize("fault", ["search", "detail", "catalog", "version", "overlay", "public", "pins"])
def test_shield_route_denies_release_change_and_retries_from_clean_evidence(shield_route, fault):
    read, state = shield_route
    repo = state.detail_projection_service.repository
    search = state.search_service.repository
    baseline = read()
    assert baseline.skill_id == SKILL
    with pytest.MonkeyPatch.context() as patch:
        def change():
            if fault == "search":
                patch.setitem(search.manifest, "revoked", True)
            elif fault == "detail":
                patch.setitem(repo.manifest, "revoked", True)
            elif fault == "catalog":
                patch.setattr(state.catalog_service, "_closed", True, raising=False)
            elif fault == "version":
                patch.setitem(repo.manifest["options"], "detail_game_version", "1.16")
            elif fault == "overlay":
                patch.setattr(repo, "_overlay_mode", True)
            elif fault == "public":
                patch.setattr(repo, "public_only", True)
            else:
                patch.delitem(state.local_entry_pins, "eldenring")

        patch.setattr(state, "on_point", change)
        for _ in range(2):
            with pytest.raises(HTTPException) as error:
                read()
            assert error.value.status_code in (404, 503)
    assert read() == baseline


@pytest.mark.parametrize("change", ["foreign_name", "renamed", "regroup", "hidden", "retracted", "replacement"])
def test_shield_does_not_publish_drifted_active_skill(shield_choices, change):
    fetch, state = shield_choices
    catalog = state.catalog_service
    repo = state.detail_projection_service.repository
    batch = repo.get_entities_many

    def read(keys):
        result = batch(keys)
        if change == "foreign_name":
            state.rows[SKILL]["name_zh"] = "另一版本的战技"
        elif change == "renamed":
            catalog.article_names[SKILL] = "另一版本的战技"
        elif change == "regroup":
            catalog._canonical_by_member[SKILL] = ART
            catalog.member_ids[ART] = (*catalog.member_ids[ART], SKILL)
        elif change == "hidden":
            catalog._all_entity_ids.remove(SKILL)
        elif change == "retracted":
            state.rows[SKILL]["source_refs"][0]["display_allowed"] = False
        else:
            state.rows[SKILL]["entity_id"] = ART
        return result

    repo.get_entities_many = read
    result = fetch()
    assert result.source_revision is result.skill_id is result.ashes is None


def test_shield_accepts_verified_active_member_under_a_distinct_skill_article(shield_choices):
    fetch, state = shield_choices
    parent = "er:skill:105"
    _add_article(state, parent, "skill")
    state.catalog_service._canonical_by_member[SKILL] = parent
    state.catalog_service.member_ids[parent] = (parent, SKILL)
    state.rows[SKILL]["name_zh"] = "原始技能成员"
    assert fetch().skill_id == SKILL
