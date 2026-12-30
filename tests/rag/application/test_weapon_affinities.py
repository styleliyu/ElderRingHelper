"""Bind matrix facts, conditions and smithing to the same still-visible article."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from elden_rag.application import weapon_matrix as matrices
from elden_rag.application.weapon_affinities import read_affinity_options
from elden_rag.application.weapon_effects import UnknownWeaponEntry, read_weapon_effects
from elden_rag.application.weapon_smithing import read_weapon_smithing
from elden_rag.storage import weapon_effects as effects
from elden_rag.storage.weapon_matrix import AFFINITIES
from elden_rag.storage.weapon_smithing import UpgradeCost, WeaponSmithingReader
from tests.rag.application import test_elemental_weapons as base

pytestmark = pytest.mark.synthetic_contract
mounted = base.mounted
ENTRY = dict(dataset_id="eldenring", entity_id=base.FIRST, permitted=True)


@pytest.fixture
def options(mounted, tmp_path):
    catalog, repo = mounted
    catalog.article_names_en = {}
    repo.skill_bindings = lambda *args, **kwargs: ()
    repo.get_entities_many = lambda keys: {key: repo.entities[key] for key in keys if key in repo.entities}
    base._insert(repo, base.FIRST, [
        base._projected(level=i, affinity=name) for name in AFFINITIES for i in range(26)
    ])
    reader = effects.WeaponEffectReader(tmp_path)
    rows = {
        str(10000 + 100 * i): {
            **dict.fromkeys(effects._BITS, 0), "isEnhance": int(i % 2 == 0),
            "reinforceTypeId": 7000 + 100 * i, "swordArtsParamId": 42,
        } for i in range(len(AFFINITIES))
    }
    for path in reader._files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test")
    stamp = tuple(effects._identity(path) for path in reader._files)
    with patch.object(reader, "_table", return_value=(stamp, rows)):
        yield reader, rows


def test_level_options_bind_each_condition_to_the_same_matrix_fact(mounted, options):
    reader, _ = options
    expected = matrices.read_weapon_matrix(*mounted, **ENTRY)
    with (patch.object(effects, "read_matrix_sources", wraps=effects.read_matrix_sources) as reads,
          patch.object(effects.weapon_correction, "read_correction_tables", side_effect=ValueError) as tables):
        result = read_affinity_options(*mounted, reader, level=12, **ENTRY)
        assert reads.call_count == tables.call_count == 1
    assert result.matrix.rows == tuple(row for row in expected.rows if row.upgrade_level == 12)
    assert len(result.options) == 13
    for i, (row, choice) in enumerate(zip(result.matrix.rows, result.options, strict=True)):
        assert row.member_id == base.FIRST and row.fact_id == choice.fact_id
        assert row.affinity == choice.affinity == AFFINITIES[i]
        assert choice.can_enchant == (i % 2 == 0)


def test_missing_or_unbound_affinity_cannot_reuse_other_level_or_member(mounted, options):
    reader, rows = options
    rows["10100"]["reinforceTypeId"] = 7000
    rows.pop("10200")
    result = read_affinity_options(*mounted, reader, level=12, **ENTRY)
    assert result.matrix.availability == "partial"
    assert result.matrix.affinities == ("standard", *AFFINITIES[3:])
    assert tuple(option.affinity for option in result.options) == result.matrix.affinities
    base._insert(mounted[1], base.FIRST, [base._projected(level=12)])
    result = read_affinity_options(*mounted, reader, level=12, **ENTRY)
    assert result.matrix.affinities == AFFINITIES[3:]


def test_membership_change_during_read_withholds_conditions(mounted, options):
    reader, _ = options
    catalog, _ = mounted
    original = reader.read_level

    def change(*args, **kwargs):
        result = original(*args, **kwargs)
        catalog.member_ids[base.FIRST] = (base.FIRST, base.SECOND)
        return result

    with patch.object(reader, "read_level", side_effect=change), pytest.raises(UnknownWeaponEntry):
        read_affinity_options(*mounted, reader, level=12, **ENTRY)


@pytest.mark.parametrize("change", ["version", "withdrawal", "catalog"])
def test_matrix_and_smithing_recheck_the_mount_before_publishing(mounted, tmp_path, change):
    catalog, repo = mounted
    base._insert(repo, base.FIRST, [base._row()])
    source = matrices.read_matrix_sources(repo, (base.FIRST,))
    reader = WeaponSmithingReader(tmp_path)

    def withdraw():
        if change == "version":
            repo._current_manifest["options"]["detail_game_version"] = "1.16"
        elif change == "withdrawal":
            repo.public_only = True
        else:
            catalog._closed = True

    def fetch(*args, **kwargs):
        withdraw()
        return source

    with patch.object(matrices, "read_matrix_sources", side_effect=fetch):
        result = matrices.read_weapon_matrix(*mounted, **ENTRY)
        assert result.availability == "no_data" and not result.rows
    repo._current_manifest["options"]["detail_game_version"] = base.VERSION
    repo.public_only = catalog._closed = False

    def costs(*args, **kwargs):
        withdraw()
        return ()

    with patch.object(reader, "read", side_effect=costs):
        result = read_weapon_smithing(*mounted, reader, from_level=0, **ENTRY)
        assert result.availability == "no_data" and result.max_level is None


def _add_goods(catalog, repo, key, kind):
    catalog.member_ids[key] = (key,)
    catalog._all_entity_ids.add(key)
    catalog._canonical_by_member[key] = key
    catalog.article_names[key] = key
    catalog.article_types[key] = [kind]
    repo.entities[key] = {**base._entity(key), "entity_type": kind, "game_id": "Goods:" + key.split(":")[-1]}


@pytest.mark.parametrize("change", ["weapon", "media", "name"])
def test_withdrawal_between_affinities_invalidates_already_computed_options(mounted, options, change):
    reader, _ = options
    catalog, repo = mounted
    medium = "er:goods:1400"
    _add_goods(catalog, repo, medium, "consumable")
    original = repo.skill_bindings
    calls = 0

    def change_evidence(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            if change == "weapon":
                repo.entities[base.FIRST]["source_refs"][0]["revoked"] = True
            elif change == "media":
                repo.entities[medium]["display_allowed"] = False
            else:
                catalog.article_names[medium] = "另一版的火油脂"
        return original(*args, **kwargs)

    with patch.object(repo, "skill_bindings", side_effect=change_evidence), pytest.raises(UnknownWeaponEntry):
        read_affinity_options(*mounted, reader, level=12, **ENTRY)
    assert calls >= 2
    repo.entities[base.FIRST]["source_refs"][0].pop("revoked", None)
    repo.entities[medium].pop("display_allowed", None)
    catalog.article_names[medium] = medium
    with patch.object(repo, "get_entities_many", wraps=repo.get_entities_many) as reads:
        result = read_affinity_options(*mounted, reader, level=12, **ENTRY)
    assert len(result.options) == 13 and result.options[0].media == (medium,)
    assert sum(medium in call.args[0] for call in reads.call_args_list) == 1


@pytest.mark.parametrize("change", ["revoke", "kind", "member"])
def test_matrix_closes_over_the_whole_projection(mounted, change):
    catalog, repo = mounted
    base._insert(repo, base.FIRST, [base._row()])
    original = matrices._project_point

    def change_while_rendering(*args, **kwargs):
        result = original(*args, **kwargs)
        if change == "revoke":
            repo._current_manifest["options"]["revoked"] = True
        elif change == "kind":
            catalog.article_types[base.FIRST] = ["shield"]
        else:
            catalog.member_ids[base.FIRST] = (base.SECOND,)
        return result

    with patch.object(matrices, "_project_point", side_effect=change_while_rendering):
        result = matrices.read_weapon_matrix(*mounted, **ENTRY)
    assert result.availability == "no_data" and not result.rows and result.game_version is None


@pytest.mark.parametrize("kind", ["weapon", "shield"])
@pytest.mark.parametrize("fault", ["short", "duplicate", "gap", "name", "count", "valid"])
def test_smithing_uses_only_a_verified_contiguous_interval(mounted, tmp_path, kind, fault):
    catalog, repo = mounted
    catalog.article_types[base.FIRST] = [kind]
    repo.entities[base.FIRST]["entity_type"] = kind
    key = "er:goods:10100"
    _add_goods(catalog, repo, key, "material")
    repo.entities[key]["subcategory"] = "items.reinforcement.somber"
    costs = [UpgradeCost(i, key, 1, i * 100) for i in range(1, 11)]
    if fault == "short":
        costs.pop()
    elif fault == "duplicate":
        costs[8] = costs[7]
    elif fault == "gap":
        costs.pop(7)
    elif fault == "name":
        catalog.article_names[key] = "另一版的锻造石"
    elif fault == "count":
        costs[8] = UpgradeCost(9, key, 0, 900)
    reader = WeaponSmithingReader(tmp_path)
    with patch.object(reader, "read", return_value=tuple(costs)):
        result = read_weapon_smithing(*mounted, reader, from_level=8, to_level=9, **ENTRY)
        if fault != "valid":
            assert result.availability == "no_data" and not result.materials and not result.steps
            return
        assert result.availability == "available" and result.max_level == 10 and result.runes == 900
        assert [step.level for step in result.steps] == [9] and result.materials[0].quantity == 1
        last = read_weapon_smithing(*mounted, reader, from_level=10, **ENTRY)
        assert last.availability == "available" and last.runes == 0 and not last.steps
        past = read_weapon_smithing(*mounted, reader, from_level=10, to_level=12, **ENTRY)
        assert past.availability == "invalid_range" and not past.materials


def test_other_level_cannot_supply_the_same_affinity_effects_or_an_entire_comparison(mounted, options):
    reader, _ = options
    group = reader.read_level(mounted[1], (base.FIRST,), level=0)
    assert group is not None and len(group[1]) == 13
    point = group[1]["standard"]
    with patch.object(reader, "read_level", return_value=group):
        result = read_affinity_options(*mounted, reader, level=12, **ENTRY)
    assert result.matrix.availability == "no_data" and not result.matrix.rows and not result.options
    with patch.object(reader, "read", return_value=point):
        response = read_weapon_effects(*mounted, reader, affinity="standard", level=12, **ENTRY)
    assert response.availability == "no_data" and response.conditions is None
    exact = read_affinity_options(*mounted, reader, level=12, **ENTRY)
    assert len(exact.options) == 13 and exact.matrix.upgrade_levels == (12,)


def test_option_evidence_reads_each_missing_member_once_per_request_and_recovers(mounted, options):
    reader, _ = options
    catalog, repo = mounted
    medium = "er:goods:1400"
    with patch.object(repo, "get_entities_many", wraps=repo.get_entities_many) as reads:
        result = read_affinity_options(*mounted, reader, level=12, **ENTRY)
        assert all(medium not in item.media for item in result.options)
        assert sum(medium in call.args[0] for call in reads.call_args_list) == 1
        _add_goods(catalog, repo, medium, "consumable")
        result = read_affinity_options(*mounted, reader, level=12, **ENTRY)
        assert result.options[0].media == (medium,)
        assert sum(medium in call.args[0] for call in reads.call_args_list) == 2


@pytest.mark.parametrize("fee", [False, True, 0, -25, 100.5, "150", None, 150])
def test_partial_smithing_keeps_the_material_without_summing_an_invalid_fee(mounted, tmp_path, fee):
    catalog, repo = mounted
    key = "er:goods:10100"
    _add_goods(catalog, repo, key, "material")
    repo.entities[key]["subcategory"] = "items.reinforcement.somber"
    costs = tuple(UpgradeCost(i, key, 1, fee if i == 9 else 100) for i in range(1, 11))
    reader = WeaponSmithingReader(tmp_path)
    with patch.object(reader, "read", return_value=costs):
        data = read_weapon_smithing(*mounted, reader, from_level=8, to_level=10, **ENTRY)
        assert data.availability == "available" and data.materials[0].quantity == 2
        assert [s.level for s in data.steps] == [9, 10]
        assert data.steps[0].runes == (150 if fee == 150 else None)
        assert data.steps[1].runes == 100 and data.runes == (250 if fee == 150 else None)
        separate = read_weapon_smithing(*mounted, reader, from_level=9, to_level=10, **ENTRY)
        assert separate.runes == 100 and separate.materials[0].quantity == 1
