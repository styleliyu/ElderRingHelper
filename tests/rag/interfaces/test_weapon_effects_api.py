"""The local effects endpoint joins the selected parameter, visible entries and default action."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import _COMBAT, _GAME_BUILD, _SOURCES, _TUTORIAL
from elden_rag.config import Profile
from elden_rag.interfaces.weapon_effects import install_weapon_effects
from elden_rag.retrieval.pagination import CursorMismatch
from elden_rag.storage.skill_owners import SkillBinding, SkillOwnerHit
from elden_rag.storage.weapon_effects import WeaponEffectPoint, WeaponEffectReader


SWORD = "er:weapon:3000000"
AXE = "er:weapon:14500000"
SKILL = "er:skill:106"
GREASE = "er:goods:1400"
MAGIC = "er:goods:4460"
LIGHTNING = "er:goods:6960"
GRIP = "er:accessory:8040"
THROW = "er:accessory:8110"
KINDS = {
    SWORD: "weapon", AXE: "weapon", SKILL: "skill", GREASE: "consumable", MAGIC: "sorcery",
    LIGHTNING: "incantation", GRIP: "talisman", THROW: "talisman", _COMBAT: "mechanic",
}


def _entity(key):
    _, family, number = key.split(":")
    table = {"weapon": "Weapon", "skill": "SwordArts", "goods": "Goods", "accessory": "Accessory"}[family]
    return {
        "entity_id": key, "entity_type": KINDS[key], "game_id": f"{table}:{number}", "build_id": "detail",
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
    state.point = WeaponEffectPoint(SWORD, "3000000", "sha256:" + "1" * 64, True, False, True,
                                    False, False, 106, True, same_motion=True)

    def repo(build, digest):
        return SimpleNamespace(build_id=build, manifest={"database_sha256": digest * 64},
                               verified_database_identity=(1, 2, 3, 4), public_only=False,
                               _overlay_mode=False, is_mod_guide=False)

    def service(repository):
        return SimpleNamespace(repository=repository, serving_dataset_id="eldenring", profile=Profile.LOCAL_FULL)

    detail = repo("detail", "b")
    detail.manifest.update(options={"detail_game_version": "1.17.1"},
                           rag_baseline={"build_id": "rag", "database_sha256": "a" * 64})
    detail.enrichments_for_entity = lambda key: (state.mechanic,) if key == _COMBAT else ()
    detail.get_entities_many = lambda keys: {key: state.rows[key] for key in keys if key in state.rows}
    detail.skill_bindings = lambda ids, **kwargs: state.bindings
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
    state.reverse_reads = []
    state.enchantments = (
        replace(state.point, member_id=AXE, parameter_id="14500000", right_hand=False),
        replace(state.point, affinity="heavy", parameter_id="3000100"),
        state.point,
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
    state.point = replace(state.point, parameter_id="3000400", enhance=False)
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
def test_skill_needs_the_exact_visible_default_not_a_candidate(mounted, problem):
    fetch, state = mounted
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


@pytest.mark.parametrize("problem", ["proxy", "public", "foreign", "old", "dataset", "catalog", "profile"])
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
    else:
        state.detail_projection_service.repository.public_only = True
    data = fetch(headers=headers).json()
    assert data["availability"] == "no_data" and data["conditions"] is None
    assert state.reads == []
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
    state.enchantments += (replace(state.point, affinity="fire", parameter_id="3000400", enhance=False),)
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
