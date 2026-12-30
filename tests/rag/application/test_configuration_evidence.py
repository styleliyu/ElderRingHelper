from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.answering import AnswerService, FakeProvider, build_evidence_bundle, evidence_scope
from elden_rag.answering.condition_gate import unmet_condition
from elden_rag.answering.evidence_selector import coerce_evidence
from elden_rag.application import SearchService
from elden_rag.application.configuration_evidence import attach_configuration_evidence
from elden_rag.domain.equipment_evidence import configuration_fact, matches_detail_configuration
from elden_rag.domain.search import ResultGroup, ResultView, SearchResponse
from elden_rag.domain.weapon_scaling import scaling_layout
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.equipment_inheritance import InheritedConfiguration


_OWNER = "demo:weapon:blade"
_ROW = {
    "entity_id": _OWNER, "context": "shared", "affinity": "standard", "upgrade_level": 0,
    "values": {"weight": 2, "requirements": {"strength": 8}, "status_buildup": {},
               "fp_cost": None, "stamina_cost": None},
}
_SOURCE = {
    "source_id": "demo:param", "table": "Weapon", "record_id": "1234", "game_version": "1.0",
    "revision": "sha256:" + "b" * 64, "captured_at": "2025-10-10", "visibility": "local_only",
}


def _search(*rows):
    hit = ResultView(
        group_id="weapon-demo", entity_id=_OWNER, entity_type="weapon", display_name="测试武器", score=1,
        channels=["stat"], matched_fields=[], reasons=[],
        variants=[{"entity_id": owner} for owner in {_OWNER, *(row.get("entity_id") for row in rows)}],
        evidence=[], matching_configurations=list(rows),
    )
    response = SearchResponse(
        build_id="fixture", status="ok", request={"query": "重量"}, query_plan={}, total=1,
        group_totals={"weapon": 1}, groups=[ResultGroup(name="weapon", total=1, results=[hit])],
        weak_total=0, weak_results=[],
    )
    return response, hit


def _repositories(sources=(_SOURCE,)):
    repo = SimpleNamespace(build_id="fixture", public_only=False, manifest={"database_sha256": "a" * 64})
    calls = []
    baseline = {"build_id": repo.build_id, **repo.manifest}

    def lookup(batch):
        calls.append(batch)
        return {owner: tuple(sources for _ in rows) for owner, rows in batch.items()}

    detail = SimpleNamespace(build_id="p5-demo", manifest={"rag_baseline": baseline}, public_only=False,
                             configuration_sources=lookup)
    return repo, detail, calls


def _bound():
    response, hit = _search(_ROW)
    repo, detail, _ = _repositories()
    attach_configuration_evidence(response, repo, detail)
    return response, hit


def test_attachments_are_scoped_to_page_members_and_deduplicated_in_one_read():
    variant = dict(_ROW, entity_id="demo:weapon:other", affinity="cold", upgrade_level=7)
    response, hit = _search(_ROW, variant, _ROW, dict(_ROW, unknown=True), dict(_ROW, stat_id="observed"))
    repo, detail, calls = _repositories((_SOURCE, _SOURCE, dict(_SOURCE, record_id="2345")))
    attach_configuration_evidence(response, repo, detail)
    assert calls == [{_OWNER: [_ROW, _ROW], variant["entity_id"]: [variant]}]
    assert [item.entity_id for item in hit.evidence] == [_OWNER, variant["entity_id"]]
    assert len({item.evidence_id for item in hit.evidence}) == 2
    assert len(hit.source_refs) == 2
    for item in hit.evidence:
        assert item.structured_fact["configuration_id"] == item.evidence_id
        assert item.evidence_id.startswith("equipment:") and item.publicly_releasable is False
        assert "stat_id" not in item.structured_fact
        assert item.source_refs == hit.source_refs
        assert set(item.source_refs[0]) == {"kind", "source_id", "revision", "record_ids", "table"}
    bundle = build_evidence_bundle(response)
    assert bundle.status == "ready"
    assert set(bundle.evidence_ids) == {item.evidence_id for item in hit.evidence}


def test_wire_round_trip_preserves_the_selected_stat_and_its_source():
    response, hit = _bound()
    restored = SearchResponse.model_validate_json(response.model_dump_json())
    bundle = build_evidence_bundle(restored)
    assert bundle.evidence_ids == (hit.evidence[0].evidence_id,)
    item = bundle.evidence[0]
    assert item.build_id == "fixture" and item.game_version == "1.0"
    assert item.structured_fact["weight"] == 2
    assert item.source_refs[0].record_ids == ("1234",)
    assert not matches_detail_configuration(item, [])


def test_unidentified_detail_reader_cannot_supply_evidence_until_its_build_is_bound():
    response, hit = _search(_ROW)
    repo, detail, calls = _repositories()
    del detail.build_id
    attach_configuration_evidence(response, repo, detail)
    assert not hit.evidence and not hit.source_refs and not calls

    detail.build_id = "p5-demo"
    attach_configuration_evidence(response, repo, detail)
    assert calls == [{_OWNER: [_ROW]}]
    assert [item.entity_id for item in hit.evidence] == [_OWNER]


def test_detail_verification_skips_other_coordinates_but_rechecks_every_matching_candidate(monkeypatch):
    response, _ = _bound()
    item, = build_evidence_bundle(response).evidence
    seen = []

    def checked(evidence, rows):
        seen.extend(rows)
        return matches_detail_configuration(evidence, rows)

    monkeypatch.setattr(evidence_scope, "matches_detail_configuration", checked)
    other = [dict(_ROW, upgrade_level=i) for i in range(1, 5)]
    other.extend((dict(_ROW, entity_id="other"), dict(_ROW, context="pvp"), dict(_ROW, affinity="cold")))
    stale = dict(_ROW, values=dict(_ROW["values"], weight=11))
    assert evidence_scope.matches_stat_configuration(item, _OWNER, [*other, stale, _ROW])
    assert seen == [stale, _ROW]
    assert not evidence_scope.matches_stat_configuration(item, _OWNER, [*other, stale])


@pytest.mark.parametrize("change", [
    "switched_rag", "switched_detail", "manifest_digest", "revoked", "withdrawn", "closed",
    "wrong_request", "wrong_plan", "different_layers",
])
def test_detached_response_cannot_acquire_new_provenance_after_a_mount_change(change):
    response, hit = _search(_ROW)
    repo, detail, calls = _repositories()
    repo.manifest["dataset_id"] = "demo"
    response.request["dataset_id"] = "demo"
    if change == "switched_rag":
        repo.manifest["active_build_id"] = "other"
    elif change == "switched_detail":
        detail.manifest["active_build_id"] = "other"
    elif change == "manifest_digest":
        detail.manifest["rag_baseline"]["manifest_sha256"] = "d" * 64
    elif change == "revoked":
        repo.manifest["revoked"] = True
    elif change == "withdrawn":
        detail.manifest["withdrawn"] = True
    elif change == "closed":
        detail._closed = True
    elif change == "wrong_request":
        response.request["dataset_id"] = "other"
    elif change == "wrong_plan":
        response.query_plan["diagnostics"] = {"dataset_id": "other"}
    else:
        detail.manifest["dataset_id"] = "other"
    attach_configuration_evidence(response, repo, detail)
    assert not hit.evidence and not hit.source_refs and not calls


def _inherited():
    origin = InheritedConfiguration(
        _OWNER, "mod", "p5-mod", "mod-2", "shared", "standard", 0,
        "original:weapon:34", "original", "p5-original", "1.0",
    )
    sources = [dict(_SOURCE, _inheritance=origin), dict(_SOURCE, record_id="2", _inheritance=origin)]
    response, hit = _search(_ROW)
    response.request["dataset_id"] = "mod"
    repo, detail, _ = _repositories(sources)
    baseline = {
        "release": {"dataset": "original", "release": "1.0", "game": "demo"},
        "baseline_manifest_sha256": "f" * 64,
    }
    repo.manifest["overlay_base"] = dict(baseline, build_id="p1-original")
    detail.build_id = "p5-mod"
    detail.manifest.update(overlay_base=dict(baseline, build_id="p5-original"), options={"detail_game_version": "mod-2"})
    return response, hit, repo, detail, sources


def test_inherited_fact_keeps_current_owner_and_exposes_the_exact_original_evidence():
    response, hit, repo, detail, _ = _inherited()
    attach_configuration_evidence(response, repo, detail)
    bundle = build_evidence_bundle(SearchResponse.model_validate_json(response.model_dump_json()))
    item, = bundle.evidence
    assert item.entity_id == _OWNER and item.game_version == "mod-2" and item.build_id == response.build_id
    assert item.structured_fact["inherited_from"] == {
        "entity_id": "original:weapon:34", "game_version": "1.0", "dataset": "original", "build_id": "p5-original",
    }
    assert all(ref.dataset == "original" for ref in item.source_refs)
    assert "_inheritance" not in response.model_dump_json()
    for field in ("entity_id", "game_version", "dataset", "build_id"):
        forged = {**item.structured_fact["inherited_from"], field: "altered"}
        fact = dict(item.structured_fact, inherited_from=forged)
        assert not matches_detail_configuration(item.model_copy(update={"structured_fact": fact}),
                                                hit.matching_configurations)


@pytest.mark.parametrize("change", [
    "owner", "target_dataset", "base_version", "target_version", "context", "affinity", "level", "base_entity",
    "base_build", "target_build", "target_digest", "different_baseline", "missing_baseline",
    "forged_row", "forged_ref", "untyped", "mixed",
])
def test_inheritance_requires_trusted_storage_bindings_for_every_source_and_active_mount(change):
    response, hit, repo, detail, sources = _inherited()
    origin = sources[0]["_inheritance"]
    fields = {
        "owner": "other", "base_version": "2.0", "context": "pvp", "affinity": "heavy",
        "base_build": "p5-wrong", "level": 1, "base_entity": "private/path",
    }
    if change in fields:
        for source in sources:
            source["_inheritance"] = replace(origin, **{change: fields[change]})
    elif change == "target_dataset":
        response.query_plan["dataset_id"] = "other"
    elif change == "target_version":
        detail.manifest["options"]["detail_game_version"] = "mod-3"
    elif change == "target_build":
        detail.build_id = "other"
    elif change == "target_digest":
        repo.manifest["overlay_base"]["baseline_manifest_sha256"] = "c" * 64
    elif change == "different_baseline":
        repo.manifest["overlay_base"]["release"] = {"dataset": "other"}
    elif change == "missing_baseline":
        del detail.manifest["overlay_base"]
    elif change == "forged_row":
        hit.matching_configurations = [dict(_ROW, inherited_from=origin.origin())]
    elif change == "forged_ref":
        sources[0]["inherited_from"] = origin.origin()
    elif change == "untyped":
        for source in sources:
            source["_inheritance"] = origin.origin()
    else:
        del sources[0]["_inheritance"]
    attach_configuration_evidence(response, repo, detail)
    assert not hit.evidence and not hit.source_refs


def _graded(*, inherited: bool):
    version = "tht-1.17.1-2026.09.28/regulation-11711000" if inherited else "1.17.1"
    layout = scaling_layout(version)
    response, hit, repo, detail, sources = _inherited()
    for source, table in zip(sources, ("EquipParamWeapon", "ReinforceParamWeapon"), strict=True):
        source.update(table=table, game_version="1.17.1")
        if inherited:
            source["_inheritance"] = replace(
                source["_inheritance"], dataset=layout.dataset, version=version,
                base_dataset="eldenring", base_version="1.17.1",
            )
        else:
            del source["_inheritance"]
    for mount in (detail, repo):
        if inherited:
            mount.manifest["overlay_base"]["release"] = {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"}
        else:
            del mount.manifest["overlay_base"]
    response.request["dataset_id"] = layout.dataset
    detail.manifest["options"]["detail_game_version"] = version
    hit.matching_configurations = [dict(
        _ROW, scaling_grades={"faith": layout.grades[0]}, scaling_coefficients={"faith": 2.5},
        scaling_revision="sha256:" + "d" * 64, scaling_source_id=layout.source_id,
        scaling_thresholds={"faith": {"record_id": "100", "minimum": 250, "exclusive_upper": None}},
    )]
    return response, hit, repo, detail, sources


@pytest.mark.parametrize("inherited", [False, True])
def test_menu_grade_belongs_to_current_dataset_even_when_weapon_and_upgrade_rows_are_inherited(inherited):
    response, hit, repo, detail, _ = _graded(inherited=inherited)
    attach_configuration_evidence(response, repo, detail)
    bundle = build_evidence_bundle(SearchResponse.model_validate_json(response.model_dump_json()))
    item, = bundle.evidence
    weapon, rate, menu = item.source_refs
    assert weapon.dataset == rate.dataset == "eldenring"
    assert menu.dataset == response.request["dataset_id"]
    assert menu.table == "MenuValueTableParam" and menu.record_ids == ("100",)
    assert item.structured_fact["scaling_grades"] == {"faith": "U" if inherited else "S"}
    assert item.structured_fact["scaling_coefficients"] == {"faith": 2.5}
    assert ("inherited_from" in item.structured_fact) is inherited
    row, = hit.matching_configurations
    assert matches_detail_configuration(item, [row])
    for field, value in (
        ("scaling_revision", "sha256:" + "d" * 63 + "0"), ("scaling_coefficients", {"faith": 2.6}),
        ("scaling_thresholds", {"faith": {"record_id": "100", "minimum": 240, "exclusive_upper": None}}),
    ):
        assert not matches_detail_configuration(item, [{**row, field: value}])
    wrong = menu.model_copy(update={"dataset": "wrong"})
    for pointers in ((weapon, rate, wrong), (weapon, rate, menu, wrong), (weapon, menu), (weapon, rate)):
        assert configuration_fact(
            row, build_id=item.build_id, entity_id=item.entity_id, game_version=item.game_version,
            sources=pointers, inherited_from=item.structured_fact.get("inherited_from"),
        ) is None


@pytest.mark.parametrize("change", [
    "release", "scope", "mechanic", "threshold", "coefficient", "missing_table", "max_zero", "missing_rate",
])
def test_unverifiable_or_mixed_scaling_does_not_degrade_to_an_ungraded_stat(change):
    response, hit, repo, detail, sources = _graded(inherited=True)
    row, = hit.matching_configurations
    if change == "release":
        detail.manifest["options"]["detail_game_version"] = "1.17.1"
    elif change == "scope":
        response.query_plan["diagnostics"] = {"dataset_id": "eldenring"}
    elif change == "mechanic":
        row["scaling_source_id"] = scaling_layout("1.17.1").source_id
    elif change == "threshold":
        row["scaling_thresholds"]["faith"]["minimum"] = 251
    elif change == "coefficient":
        row["scaling_coefficients"]["faith"] = True
    elif change == "missing_table":
        del row["scaling_thresholds"]
    elif change == "max_zero":
        row["is_max_upgrade"] = True
    else:
        sources.pop()
    attach_configuration_evidence(response, repo, detail)
    assert not hit.evidence and not hit.source_refs


def test_maximum_marker_is_part_of_the_configuration_id():
    response, hit, repo, detail, _ = _graded(inherited=False)
    row, = hit.matching_configurations
    row.update(upgrade_level=5, is_max_upgrade=True)
    attach_configuration_evidence(response, repo, detail)
    item, = build_evidence_bundle(response).evidence
    assert item.structured_fact["is_max_upgrade"] is True
    del row["is_max_upgrade"]
    assert not matches_detail_configuration(item, [row])


@pytest.mark.parametrize("change", [
    {"entity_id": "other"}, {"context": "pve"}, {"affinity": "cold"}, {"upgrade_level": 1},
    {"upgrade_level": False}, {"unknown": True}, {"stat_id": "x"}, {"game_version": "2.0"},
    {"values": dict(_ROW["values"], weight=1)}, {"values": dict(_ROW["values"], requirements={})},
    {"values": dict(_ROW["values"], invented=1)}, {"values": dict(_ROW["values"], weight=True)},
])
def test_wrong_or_stale_display_configuration_is_not_a_citation(change):
    response, hit = _bound()
    hit.matching_configurations = [dict(_ROW, **change)]
    bundle = build_evidence_bundle(response)
    assert bundle.status == "no_evidence"
    assert bundle.diagnostics["audit"][0]["reason"] == "configuration_mismatch"


@pytest.mark.parametrize("field", [
    "build_id", "game_version", "entity_id", "evidence_id", "source_refs", "structured_fact",
    "publicly_releasable", "entity_ids", "text", "strength",
])
def test_changing_citation_context_invalidates_the_binding(field):
    response, hit = _bound()
    item = coerce_evidence(hit.evidence[0], build_id=response.build_id)
    changes = {
        "source_refs": (item.source_refs[0].model_copy(update={"record_ids": ("5678",)}),),
        "structured_fact": dict(item.structured_fact, unrelated=1),
        "publicly_releasable": True, "entity_ids": (_OWNER, "other"), "strength": "inference",
    }
    altered = item.model_copy(update={field: changes.get(field, "other")})
    assert not matches_detail_configuration(altered, hit.matching_configurations)


@pytest.mark.parametrize("reason", [
    "missing", "public_detail", "public_rag", "build", "digest", "empty", "unknown", "existing_stat",
])
def test_unpaired_public_and_unneeded_results_skip_source_io(reason):
    repo, detail, calls = _repositories()
    row = dict(_ROW)
    if reason == "unknown":
        row["unknown"] = True
    if reason == "existing_stat":
        row["stat_id"] = "observed"
    response, hit = _search(*([] if reason == "empty" else [row]))
    if reason == "missing":
        detail.manifest = {}
    if reason == "public_detail":
        detail.public_only = True
    if reason == "public_rag":
        repo.public_only = True
    if reason == "build":
        response.build_id = "different"
    if reason == "digest":
        repo.manifest["database_sha256"] = "c" * 64
    attach_configuration_evidence(response, repo, detail)
    assert not hit.evidence and not hit.source_refs and not calls


@pytest.mark.parametrize("sources", [
    (), (_SOURCE, dict(_SOURCE, game_version="2.0")), (dict(_SOURCE, revision="bad"),),
    (dict(_SOURCE, table="folder/file"),), (dict(_SOURCE, source_id=r"C:\private"),),
    (dict(_SOURCE, record_id=".."),), (dict(_SOURCE, game_version=""),),
])
def test_missing_conflicting_and_unpublishable_pointers_are_omitted(sources):
    response, hit = _search(_ROW)
    repo, detail, _ = _repositories(sources)
    attach_configuration_evidence(response, repo, detail)
    assert not hit.evidence and not hit.source_refs


def test_incomplete_batch_response_cannot_shift_a_citation_to_the_other_row():
    response, hit = _search(_ROW, dict(_ROW, upgrade_level=1))
    repo, detail, _ = _repositories()
    detail.configuration_sources = lambda batch: {_OWNER: ((_SOURCE,),)}
    attach_configuration_evidence(response, repo, detail)
    assert not hit.evidence and not hit.source_refs


def test_stat_condition_requires_evidence_of_the_requested_upgrade():
    response, _ = _bound()
    response.query_conditions = {"equipment": {"upgrade_level": 0}, "branches": [
        [{"field": "weight", "operator": "lt", "value": 5}],
    ]}
    bundle = build_evidence_bundle(response)
    assert bundle.is_generatable and unmet_condition(response, bundle) is None
    response.query_conditions["equipment"]["upgrade_level"] = 1
    assert unmet_condition(response, bundle) == "missing_configuration_evidence"


@pytest.mark.parametrize(("selection", "allowed"), [
    ({"excluded_affinity": "heavy"}, True),
    ({"excluded_affinities": "heavy,cold", "excluded_upgrade_levels": "0,1,3"}, True),
    ({"excluded_upgrade_level": 1, "affinity": "standard", "scaling.faith": ">=A"}, True),
    ({"excluded_affinity": "standard"}, False),
    ({"excluded_affinities": "heavy,standard"}, False),
    ({"excluded_upgrade_level": 2}, False),
    ({"excluded_upgrade_levels": "1,2,3"}, False),
    ({"excluded_upgrade_levels": "1,01"}, False),
    ({"excluded_upgrade_level": False}, False),
    ({"excluded_affinities": "heavy,missing"}, False),
    ({"excluded_affinity": "heavy", "excluded_affinities": "keen,cold"}, False),
    ({"excluded_upgrade_level": 1, "affinity": "heavy"}, False),
    ({"excluded_upgrade_level": 1, "upgrade_level": "max"}, False),
])
def test_answer_rechecks_exclusions_against_the_same_real_coordinates(selection, allowed):
    response, hit, repo, detail, _ = _graded(inherited=False)
    hit.matching_configurations[0]["upgrade_level"] = 2
    response.query_conditions = {"equipment": selection, "branches": [
        [{"field": "weight", "operator": "lt", "value": 3}],
    ]}
    attach_configuration_evidence(response, repo, detail)
    result = AnswerService(FakeProvider()).answer_from_search_response(response)
    assert result.status == ("ok" if allowed else "insufficient_evidence")
    assert result.generation_diagnostics["provider_invoked"] is allowed
    if allowed:
        assert result.claims[0].evidence_ids == (hit.evidence[0].evidence_id,)


def test_exclusion_cannot_borrow_a_mod_config_or_split_the_numeric_bound_between_tiers():
    response, hit, repo, detail, _ = _graded(inherited=True)
    response.query_conditions = {"equipment": {"excluded_upgrade_level": 2}}
    attach_configuration_evidence(response, repo, detail)
    assert unmet_condition(response, build_evidence_bundle(response)) == "missing_configuration_evidence"
    response, hit, repo, detail, _ = _graded(inherited=False)
    first, = hit.matching_configurations
    hit.matching_configurations.append(dict(first, upgrade_level=2, values=dict(first["values"], weight=6)))
    response.query_conditions = {"equipment": {"excluded_upgrade_level": 0}, "branches": [
        [{"field": "weight", "operator": "lt", "value": 3}],
    ]}
    attach_configuration_evidence(response, repo, detail)
    assert len(hit.evidence) == 2
    assert unmet_condition(response, build_evidence_bundle(response)) == "missing_configuration_evidence"


def test_vanilla_exclusions_cannot_be_replayed_under_a_foreign_dataset():
    response, _, repo, detail, _ = _graded(inherited=False)
    response.query_conditions = {"equipment": {"excluded_affinity": "heavy"}}
    attach_configuration_evidence(response, repo, detail)
    bundle = build_evidence_bundle(response)
    assert bundle.is_generatable and unmet_condition(response, bundle) is None
    response.request["dataset_id"] = "convergence"
    assert unmet_condition(response, bundle) == "missing_configuration_evidence"


def test_member_mismatch_cannot_attach_a_different_results_evidence():
    response, hit = _search(_ROW)
    hit.entity_id = "demo:weapon:other"
    hit.variants = [{"entity_id": hit.entity_id}]
    repo, detail, calls = _repositories()
    attach_configuration_evidence(response, repo, detail)
    assert not calls and not hit.evidence


_RELEASE = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"


@pytest.fixture
def local_manifest(tmp_path):
    # These cases attach a separate, local-only configuration reader.
    manifest = json.loads(_RELEASE.read_text(encoding="utf-8"))
    shutil.copyfile(_RELEASE.parent / manifest["database_path"], tmp_path / manifest["database_path"])
    target = tmp_path / "current-manifest.json"
    target.write_text(json.dumps({**manifest, "public_only": False}), encoding="utf-8")
    return target


def test_more_results_loads_only_current_page_sources_even_after_view_switch(local_manifest):
    owners = frozenset(("demo:weapon:ember-blade", "demo:shield:tide-shield"))
    _, detail, calls = _repositories()
    detail.build_id = "demo"
    detail.get_entities_many = lambda ids: {}

    def equipment(*, entity_ids, **kwargs):
        return {eid: (dict(_ROW, entity_id=eid, branches=[0]),) for eid in owners & entity_ids}, owners

    detail.matching_equipment_configurations = equipment
    with ReadOnlyRepository.open_manifest(local_manifest) as repo:
        detail.manifest["rag_baseline"] = {"build_id": repo.build_id, "database_sha256": repo.manifest["database_sha256"]}
        service = SearchService(repo, quest_projection_repository=detail)
        request = SearchRequest("重量小于5", limit_per_group=1, retain_results=True)
        first = service.search(request)
        assert first.next_cursor and first.total == 2
        assert len(calls) == 1 and list(calls[0]) == first.ordered_result_ids
        assert any(item.evidence_id.startswith("equipment:") for item in first.groups[0].results[0].evidence)
        compact = service.search(replace(request, cursor=first.next_cursor, include_configuration_sources=False))
        assert len(calls) == 1
        assert not any(item.evidence_id.startswith("equipment:") for item in compact.groups[0].results[0].evidence)
        second = service.search(replace(request, cursor=first.next_cursor))
        assert len(calls) == 2 and list(calls[1]) == second.ordered_result_ids == compact.ordered_result_ids
        assert set(calls[1]).isdisjoint(calls[0])
        cited = [item.entity_id for item in second.groups[0].results[0].evidence if item.evidence_id.startswith("equipment:")]
        assert cited == list(calls[1])


_BLADE = "demo:weapon:ember-blade"
_SIBLING = "demo:weapon:ember-blood"
_SHIELD = "demo:shield:tide-shield"


def _family_service(repo, monkeypatch, *, invalid=None):
    _, detail, calls = _repositories()
    detail.build_id = "demo"
    detail.get_entities_many = lambda ids: {}
    detail.manifest["rag_baseline"] = {"build_id": repo.build_id, "database_sha256": repo.manifest["database_sha256"]}
    owners = frozenset((_BLADE, _SIBLING, _SHIELD))

    def equipment(*, entity_ids, **kwargs):
        return {
            # The record's lookup key is authoritative, never a free-standing value in the body.
            eid: (dict(_ROW, entity_id="wrong", affinity="blood" if eid == _SIBLING else "standard", branches=[0]),)
            for eid in owners & entity_ids
        }, owners

    detail.matching_equipment_configurations = equipment
    service = SearchService(repo, quest_projection_repository=detail)
    index = service.retrievers["structured"]
    current = dict(index._entities[_BLADE], identity_primary=True, identity_id="same-family")
    sibling = dict(current, entity_id=_SIBLING, identity_primary=False, form_id="affinity:blood", name_zh="血焰短刃")
    monkeypatch.setattr(index, "_entities", {**index._entities, _BLADE: current, _SIBLING: sibling})
    original = repo.get_entities_many

    def read(ids):
        ids = tuple(ids)
        values = original(ids)
        if _BLADE in ids:
            values[_BLADE] = current
        if _SIBLING in ids and invalid != "absent":
            values[_SIBLING] = dict(sibling, **(invalid or {}))
        return values

    monkeypatch.setattr(repo, "get_entities_many", read)
    return service, calls


def test_public_snapshot_cannot_supply_local_configuration_evidence(monkeypatch):
    with ReadOnlyRepository.open_manifest(_RELEASE) as repo:
        service, calls = _family_service(repo, monkeypatch)
        result = service.search(SearchRequest("重量小于5"))
        assert not calls
        assert not any(hit.matching_configurations for group in result.groups for hit in group.results)


def test_verified_sibling_evidence_survives_retention_and_only_uses_visible_owners(monkeypatch, local_manifest):
    with ReadOnlyRepository.open_manifest(local_manifest) as repo:
        service, calls = _family_service(repo, monkeypatch)
        request = SearchRequest("重量小于5", limit_per_group=1, retain_results=True)
        first = service.search(request)
        assert first.total == 2 and first.next_cursor
        second = service.search(replace(request, cursor=first.next_cursor))
        assert len(calls) == 2 and not second.next_cursor
        pages = [page.groups[0].results[0] for page in (first, second)]
        assert {row.entity_id for row in pages} == {_BLADE, _SHIELD}
        for hit, batch in zip(pages, calls, strict=True):
            expected = [_BLADE, _SIBLING] if hit.entity_id == _BLADE else [_SHIELD]
            assert [v["entity_id"] for v in hit.variants] == expected
            assert [c["entity_id"] for c in hit.matching_configurations] == expected
            assert [ev.entity_id for ev in hit.evidence if ev.evidence_id.startswith("equipment:")] == expected
            assert list(batch) == expected
        single = service.search(replace(request, allowed_entity_ids=frozenset({_BLADE})))
        hit = single.groups[0].results[0]
        assert [c["entity_id"] for c in hit.matching_configurations] == [_BLADE]
        assert set(calls[-1]) == {_BLADE}


@pytest.mark.parametrize("invalid", [
    "absent", {"identity_id": None}, {"identity_id": "another"}, {"entity_type": "shield"}, {"fold_key": "separate"},
])
def test_stale_member_metadata_cannot_authorize_another_configuration(monkeypatch, invalid, local_manifest):
    with ReadOnlyRepository.open_manifest(local_manifest) as repo:
        service, calls = _family_service(repo, monkeypatch, invalid=invalid)
        result = service.search(SearchRequest("重量小于5"))
        assert result.total == 2 and calls and all(_SIBLING not in batch for batch in calls)
        for group in result.groups:
            for hit in group.results:
                assert {v["entity_id"] for v in hit.variants} == {hit.entity_id}
                assert {c["entity_id"] for c in hit.matching_configurations} == {hit.entity_id}
