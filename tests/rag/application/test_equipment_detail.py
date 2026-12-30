"""Source representation and ownership regressions for local projections."""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import pytest

from elden_rag.application.equipment_detail import EquipmentReads
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION


WEAPON = "er:weapon:1000000"
THT = "the-hollow-throne"


def entry(dataset, mode="direct"):
    def source(table, key):
        source_id = "local_regulation" if dataset == "convergence" else f"{THT}:{table}:{key}"
        return {"source_id": source_id, "table": table, "record_id": key,
                "game_version": "v1", "revision": "sha256:" + "a" * 64}

    member = "1000100" if mode == "multiple" else "1000000"
    rate = "6012" if mode == "multiple" else "12"
    refs = [source("EquipParamWeapon", member), source("ReinforceParamWeapon", rate)]
    base = {"references": {"reinforce_type_id": 0}}
    head = deepcopy(refs)
    if dataset == THT:
        base = {"reinforce_type_id": 0}
        parent = source("EquipParamWeapon", "1000000")
        parent["record_ids"] = [parent.pop("record_id")]
        head = [dict(parent, dataset=THT, kind="fact")]
        if mode == "inherited":
            refs = deepcopy(head)
    row = {"affinity": "heavy" if mode == "multiple" else None, "upgrade_level": 12, "weight": 4,
           "source_refs": refs, "attack_power": {"physical": 200.0, "magic": None},
           "scaling_coefficients": {"strength": -0.02}}
    return {"game_version": "v1", "entity_id": WEAPON, "detail_kind": "weapon", "base": base,
            "context": "shared", "source_refs": head,
            "computed": {"inputs": {"parameter_configuration": "1000000"},
                         "equipment": {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": [row]}}}


def projected(record, dataset):
    repo = SimpleNamespace(detail_records_for_entity=lambda _: [record])
    reads = EquipmentReads(repo, dataset_id=dataset, affinity_label=lambda value: value)
    return reads.projected(WEAPON, "weapon")


@pytest.mark.parametrize("kind", ["weapon", "shield"])
@pytest.mark.parametrize("case", [
    "separate", "merged", "withdrawn", "denied", "edition", "revoked_ref", "level",
    "duplicate", "unknown", "invalid_label", "invalid_row", "wrong_parent", "wrong_primary_form",
])
def test_primary_projection_cannot_recover_rejected_affinities_from_siblings(kind, case):
    sibling = "er:weapon:1000100"
    root = "3000000" if case == "wrong_parent" else "1000000"
    identity = f"er:identity:entry:mod:weapon:{root}"
    standard = "affinity:heavy" if case == "wrong_primary_form" else "affinity:standard"
    article = {"entity_id": WEAPON, "entity_type": kind, "identity_id": identity,
               "form_id": standard, "identity_primary": True}
    members = {WEAPON: article, sibling: dict(article, entity_id=sibling, form_id="affinity:heavy",
                                              identity_primary=False)}
    heavy = {"affinity": "heavy", "upgrade_level": 12, "attack_power": {"physical": 252}}
    rows = [dict(heavy, affinity="standard", attack_power={"physical": 203})]
    if case not in ("separate", "wrong_parent", "wrong_primary_form"):
        rows.append(heavy)
        if case == "withdrawn":
            heavy["withdrawn"] = True
        elif case == "denied":
            heavy["display_allowed"] = False
        elif case == "edition":
            heavy["game_version"] = "other"
        elif case == "revoked_ref":
            heavy["source_refs"] = [{"revoked": True}]
        elif case == "level":
            heavy["upgrade_level"] = True
        elif case == "duplicate":
            rows.append(deepcopy(heavy))
        elif case == "unknown":
            heavy["affinity"] = "unknown"
        elif case == "invalid_label":
            heavy["affinity"] = []
        elif case == "invalid_row":
            rows[-1] = None

    def data(owner, points):
        return [{"context": "shared", "detail_kind": kind, "game_version": "v1", "entity_id": owner,
                 "computed": {"equipment": {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": points}}}]

    calls = []

    def children(keys):
        calls.append(tuple(keys))
        return {sibling: data(sibling, [{"upgrade_level": 12, "attack_power": {"physical": 211}}])}

    repo = SimpleNamespace(detail_records_for_entity=lambda _: data(WEAPON, rows),
                           detail_records_for_entities=children, identity_member_ids=lambda _: tuple(members),
                           get_entities_many=lambda _: members)
    service = EntryDetailService(SimpleNamespace(repository=repo))
    reads = EquipmentReads(repo, dataset_id="mod", affinity_label=service._affinity_label_zh)
    result = service._equipment_stats(WEAPON, [], reads, article)
    expected = {"separate": [203, 211], "merged": [203, 252]}.get(case, [203])
    assert [point["attack_power"]["physical"] for point in result] == expected
    assert calls == ([(sibling,)] if case == "separate" else [])


@pytest.mark.parametrize("dataset,mode", [
    ("convergence", "direct"), (THT, "direct"), (THT, "multiple"), (THT, "inherited"),
])
def test_accepted_parameters_retain_signed_mod_scaling_and_all_sources(dataset, mode):
    record = entry(dataset, mode)
    row, = projected(record, dataset)
    assert row["scaling"] == {"strength": -0.02}
    assert row["source_refs"] == record["computed"]["equipment"]["rows"][0]["source_refs"]
    assert row["affinity"] == ("heavy" if mode == "multiple" else None)


@pytest.mark.parametrize("dataset", ["convergence", THT])
@pytest.mark.parametrize("mutation", [
    "removed", "incomplete", "repeated", "wrong_table", "wrong_revision", "wrong_source", "wrong_level",
    "missing_origin", "foreign_configuration", "invalid_inputs", "wrong_kind", "withdrawn", "wrong_member",
    "wrong_shape", "not_finite", "invalid_requirement", "missing_level", "bad_field",
])
def test_unbound_parameters_never_restore_legacy_measurements(dataset, mutation):
    record = entry(dataset)
    inputs = record["computed"]["inputs"]
    row, = record["computed"]["equipment"]["rows"]
    refs = row["source_refs"]
    if mutation == "removed":
        del row["source_refs"]
    elif mutation == "incomplete":
        refs.pop()
    elif mutation == "repeated":
        refs.append(deepcopy(refs[0]))
    elif mutation == "wrong_table":
        refs[1]["table"] = "SpEffectParam"
    elif mutation == "wrong_revision":
        refs[0]["revision"] = "sha256:" + "b" * 64
    elif mutation == "wrong_source":
        refs[1]["source_id"] = "independent"
    elif mutation == "wrong_level":
        refs[1]["record_id"] = "13"
    elif mutation == "missing_origin":
        record["base"] = {}
    elif mutation == "foreign_configuration":
        inputs["parameter_configuration"] = "1000200"
    elif mutation == "invalid_inputs":
        inputs["unknown"] = True
    elif mutation == "wrong_kind":
        inputs["equipment_type"] = "shield"
    elif mutation == "withdrawn":
        record["source_refs"][0]["revoked"] = True
    elif mutation == "wrong_member":
        refs[0]["record_id"] = "1000300"
    elif mutation == "wrong_shape":
        row["requirements"] = 7
    elif mutation == "not_finite":
        row["guard_absorption"] = {"magic": float("nan")}
    elif mutation == "invalid_requirement":
        row["requirements"] = {"strength": -1}
    elif mutation == "missing_level":
        del row["upgrade_level"]
    elif mutation == "bad_field":
        row["not_applicable_fields"] = ["attack_power"]
    assert projected(record, dataset) == []


@pytest.mark.parametrize("mutation", ["outer", "inner", "dataset", "edition", "source"])
def test_inherited_source_must_match_the_owning_article(mutation):
    record = entry(THT, "inherited")
    head, = record["source_refs"]
    row, = record["computed"]["equipment"]["rows"]
    if mutation == "outer":
        head["record_ids"] = ["1000100"]
    elif mutation == "inner":
        row["source_refs"][0]["record_ids"] = ["1000100"]
    elif mutation == "dataset":
        head["dataset"] = "convergence"
    elif mutation == "edition":
        head["revision"] = "sha256:" + "f" * 64
    elif mutation == "source":
        head["source_id"] = "local_regulation"
    assert projected(record, THT) == []


def test_complete_overlay_cannot_lend_a_valid_pointer_to_another_affinity():
    record = entry(THT, "multiple")
    row, = record["computed"]["equipment"]["rows"]
    row["affinity"] = "keen"
    assert projected(record, THT) == []


@pytest.mark.parametrize("dataset", ["convergence", THT])
@pytest.mark.parametrize("fault", [
    "withdrawn_base", "input_uses", "source_level", "source_context", "source_member", "source_form",
])
def test_projection_requires_local_inputs_and_same_member_and_coordinate(dataset, fault):
    record = entry(dataset)
    inputs = record["computed"]["inputs"]
    row, = record["computed"]["equipment"]["rows"]
    source = row["source_refs"][1]
    source.update(upgrade_level=12, context="shared", member_id=WEAPON)
    assert len(projected(record, dataset)) == 1
    if fault == "withdrawn_base":
        record["base"]["withdrawn"] = True
    elif fault == "input_uses":
        inputs["source_refs"] = [{"source_id": "local_regulation", "uses": ["public"]}]
    elif fault == "source_level":
        source["upgrade_level"] = 10
    elif fault == "source_context":
        source["context"] = "pvp"
    elif fault == "source_member":
        source["member_id"] = "er:weapon:1000100"
    else:
        source["affinity"] = "heavy"
    assert projected(record, dataset) == []


@pytest.mark.parametrize("dataset", ["convergence", THT])
@pytest.mark.parametrize("mutation", [
    "no_inputs", "no_configuration", "input_revision", "input_withdrawal",
    "wrong_dataset", "nested_omission", "contradictory_omission", "invalid_source", "oversize",
])
def test_explicit_parameter_record_never_downgrades_to_an_unbound_projection(dataset, mutation):
    record = entry(dataset)
    computed = record["computed"]
    row, = computed["equipment"]["rows"]
    if mutation == "no_inputs":
        del computed["inputs"]
        del row["source_refs"]
    elif mutation == "no_configuration":
        computed["inputs"].clear()
        del row["source_refs"]
    elif mutation == "input_revision":
        computed["inputs"]["source_refs"] = [{"game_version": "other"}]
    elif mutation == "input_withdrawal":
        computed["inputs"]["source_refs"] = [{"withdrawn": True}]
    elif mutation == "wrong_dataset":
        row["source_refs"][0]["dataset"] = "another"
    elif mutation == "nested_omission":
        row["not_applicable_fields"] = ["attack_power.physical"]
    elif mutation == "contradictory_omission":
        row["not_applicable_fields"] = ["scaling_coefficients.strength"]
    elif mutation == "invalid_source":
        row["source_refs"][1]["record_ids"] = ["13"]
    elif mutation == "oversize":
        row["attack_power"]["physical"] = 10**350
    assert projected(record, dataset) == []


@pytest.mark.parametrize("change", [
    "wrong_series", "noncanonical", "wrong_revision", "borrow_standard", "valid",
])
def test_overlay_verifies_each_affinity_against_its_own_unmodified_level(change):
    record = entry(THT, "multiple")
    rows = record["computed"]["equipment"]["rows"]
    row, = rows
    original = deepcopy(row)
    original["upgrade_level"] = 0
    original["source_refs"][1].update(record_id="6000", source_id=f"{THT}:ReinforceParamWeapon:6000")
    rows.append(original)
    standard = entry(THT, "direct")["computed"]["equipment"]["rows"][0]
    standard["affinity"] = "standard"
    rows.append(standard)
    if change == "borrow_standard":
        row["source_refs"] = deepcopy(standard["source_refs"])
    elif change == "wrong_revision":
        row["source_refs"][1]["revision"] = "sha256:" + "c" * 64
    elif change != "valid":
        rate = "6112" if change == "wrong_series" else "06012"
        row["source_refs"][1].update(record_id=rate, source_id=f"{THT}:ReinforceParamWeapon:{rate}")
    values = [(point["affinity"], point["upgrade_level"]) for point in projected(record, THT)]
    assert values == ([("heavy", 12)] if change == "valid" else []) + [("heavy", 0), ("standard", 12)]


def test_older_sparse_measurement_has_no_level_evidence():
    row = {"affinity": None, "attack_power": {"physical": 21}}
    record = {"game_version": "v1", "context": "shared", "computed": {"equipment": {
        "schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": [row],
    }}}
    item, = projected(record, "legacy")
    assert item["damage_types"] == {"physical": 21} and "upgrade_level" not in item


def test_version_and_context_binding_survives_a_reader_returning_additional_rows():
    calls = []

    def many(keys, **filters):
        calls.append((tuple(keys), filters))
        return {key: [
            entry(THT), entry(THT) | {"game_version": "old"}, entry(THT) | {"context": "pvp"},
        ] for key in keys}

    def single(key, **filters):
        return many([key], **filters)[key]

    repo = SimpleNamespace(detail_records_for_entities=many, detail_records_for_entity=single)
    for batch in (True, False):
        reads = EquipmentReads(repo, dataset_id=THT, affinity_label=lambda value: value,
                               game_version="v1", context="shared")
        if batch:
            reads.load_variants([WEAPON])
        record, = reads.records(WEAPON)
        assert record["context"] == "shared" and record["game_version"] == "v1"
        assert len(reads.projected(WEAPON, "weapon")) == 1
        reads.load_variants([WEAPON])
    assert calls == [((WEAPON,), {"context": "shared", "game_version": "v1"})] * 2


@pytest.mark.parametrize("dataset", ["convergence", THT])
@pytest.mark.parametrize("fault", ["different_config", "different_dataset", "foreign_record", "unbound"])
def test_infusion_and_attack_require_the_same_parameter_binding(dataset, fault):
    record = entry(dataset)
    values = record["computed"]["inputs"]
    values["infusion_enabled"] = False
    original = deepcopy(record)
    if fault == "different_config":
        values["parameter_configuration"] = "1000900"
    elif fault == "different_dataset":
        record["source_refs"][0]["dataset_id"] = "another"
    elif fault == "foreign_record":
        record["source_refs"][0]["record_ids"] = ["1000900"]
    else:
        record["source_refs"][0]["source_id"] = "unbound"
    for source, expected in [(record, None), (original, False)]:
        repo = SimpleNamespace(detail_records_for_entity=lambda _: [source])
        reader = EquipmentReads(repo, dataset_id=dataset, affinity_label=lambda value: value)
        assert reader.infusion_enabled(WEAPON, "weapon") is expected
        assert len(reader.projected(WEAPON, "weapon")) == int(expected is not None)
