"""Synthetic local Mod articles through the installed endpoint, with no socket or external data."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Request, Response
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.mod_equipment import read_mod_equipment
from elden_rag.config import Profile
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.interfaces.entry_access import DatasetBinding
from elden_rag.interfaces.mod_equipment import install_mod_equipment
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.skill_owners import SkillBinding, SkillOwnerHit

pytestmark = pytest.mark.synthetic_contract

CONV = "convergence"
THT = "the-hollow-throne"
VERSIONS = {CONV: "convergence-3.0.2.0/regulation-11711000", THT: "tht-1.17.1-2026.09.28/regulation-11711000"}
PRIMARY, HEAVY = "er:weapon:3000000", "er:weapon:3000100"
ACTIVE, OTHER, ASH = "er:skill:106", "er:skill:100", "er:gem:1100"


def _source(dataset, table, number):
    return {
        "table": table, "game_version": VERSIONS[dataset], "record_id": str(number),
        "source_id": "local_regulation" if dataset == CONV else f"{dataset}:{table}:{number}",
        "revision": "sha256:" + ("1" if table == "EquipParamWeapon" else "2") * 64, "visibility": "local_only",
    }


def _record(dataset, key, level=12):
    tag = key.rsplit(":", 1)[1]
    base = 0 if key == PRIMARY else 6000
    weapon = _source(dataset, "EquipParamWeapon", tag)
    rate = _source(dataset, "ReinforceParamWeapon", base + level)
    point = {
        "upgrade_level": level, "affinity": "standard" if key == PRIMARY else "heavy",
        "attack_power": {"physical": 203 if key == PRIMARY else 211, "fire": 0},
        "requirements": {"strength": 11}, "scaling_coefficients": {"strength": -0.15},
        "guard_boost": 46, "source_refs": [weapon, rate],
    }
    if dataset == THT:
        head = {**weapon, "record_ids": [tag], "dataset": THT, "kind": "fact"}
        del head["record_id"]
        refs = [head]
    else:
        refs = deepcopy(point["source_refs"])
    return {
        "build_id": "detail", "entity_id": key, "detail_kind": "weapon", "context": "shared",
        "visibility": "local_only", "game_version": VERSIONS[dataset], "source_refs": refs,
        "base": {"reinforce_type_id": base} if dataset == THT else {"references": {"reinforce_type_id": base}},
        "computed": {"inputs": {"parameter_configuration": tag},
                     "equipment": {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": [point]}},
    }


@pytest.fixture(params=(CONV, THT))
def mounted(request, tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    dataset = request.param
    app = FastAPI()
    state = app.state
    state.dataset_id = dataset
    state.detail_enabled = True
    state.detail_diagnostics = {"status": "ready", "build_id": "detail"}
    state.local_entry_pins = {
        dataset: {"rag": ["rag", "a" * 64], "detail": ["detail", "b" * 64]},
        "baseline": {"rag": ["base-rag", "c" * 64], "detail": ["base-detail", "d" * 64]},
    }

    def service(layer, schema):
        path = tmp_path / layer
        path.write_bytes(layer.encode())
        base = dict(build_id="base-" + layer, database_sha256=state.local_entry_pins["baseline"][layer][1],
                    mode="standard", format_version=2,
                    release={"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"})
        manifest = dict(active_build_id=layer, database_sha256=state.local_entry_pins[dataset][layer][1],
                        schema_version=schema, options=dict(detail_game_version=VERSIONS[dataset],
                        player_repair_v2=dict(dataset_id=dataset, sanitize_acquisitions=True)))
        if dataset == THT:
            manifest["overlay_base"] = base
        repo = SimpleNamespace(manifest=manifest, build_id=layer, verified_database_identity=file_identity(path),
                               database_path=path, public_only=False, is_mod_guide=False, _closed=False,
                               _overlay_mode=dataset == THT, _overlay_base_info=base if dataset == THT else None)
        return SimpleNamespace(profile=Profile.LOCAL_FULL, serving_dataset_id=dataset, repository=repo)

    state.search_service = service("rag", 1)
    state.detail_projection_service = service("detail", 2)
    repo = state.detail_projection_service.repository
    repo.manifest["rag_baseline"] = {"build_id": "rag", "database_sha256": "a" * 64}
    ids = (PRIMARY, HEAVY)
    entries = {}
    for key, kind in ((PRIMARY, "weapon"), (HEAVY, "weapon"), (ACTIVE, "skill"), (OTHER, "skill"), (ASH, "ash_of_war")):
        family = {"weapon": "Weapon", "skill": "Arts", "ash_of_war": "Gem"}[kind]
        entry = dict(entity_id=key, entity_type=kind, game_id=family + ":" + key.rsplit(":", 1)[1],
                     build_id="detail", name_zh="同名", source_refs=[{"kind": "fact", "source_id": "test"}])
        if key in ids:
            entry.update(identity_id=f"er:identity:entry:{dataset}:weapon:3000000", identity_primary=key == PRIMARY,
                         form_id="affinity:standard" if key == PRIMARY else "affinity:heavy")
        entries[key] = entry
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.repository = repo
    catalog.build_id = "detail"
    catalog._closed = False
    catalog._all_entity_ids = set(entries)
    catalog._canonical_by_member = {k: PRIMARY if k in ids else k for k in entries}
    catalog.article_names = {k: v["name_zh"] for k, v in entries.items() if k != HEAVY}
    catalog.article_types = {k: [entries[k]["entity_type"]] for k in catalog.article_names}
    catalog.member_ids = {k: ids if k == PRIMARY else (k,) for k in catalog.article_names}
    records = {k: [_record(dataset, k)] for k in ids}
    test = SimpleNamespace(
        app=app, dataset=dataset, repo=repo, catalog=catalog, entries=entries, records=records, reads=[],
        defaults=(SkillBinding(HEAVY, SkillOwnerHit("default", ACTIVE), True),),
        options=(SkillBinding(HEAVY, SkillOwnerHit("compatible", OTHER, ASH), True),),
        hook=lambda: None,
    )

    def many(keys):
        test.reads.append(("entities", tuple(keys)))
        return {k: entries[k] for k in keys if k in entries}

    def batch(keys, **kwargs):
        assert kwargs == {"game_version": VERSIONS[dataset], "context": "shared"}
        test.reads.append(("records", tuple(keys)))
        return {k: records[k] for k in keys if k in records}

    def skills(keys, *, incoming, compatible):
        assert not incoming
        test.hook()
        return tuple(b for b in (test.options if compatible else test.defaults) if b.weapon_id in keys)

    repo.identity_member_ids = lambda key: ids
    repo.get_entities_many = many
    repo.detail_records_for_entities = batch
    repo.skill_bindings = skills
    install_mod_equipment(app)
    route = next(r for r in app.routes if r.path.endswith("/mod-equipment"))

    def read(*, query=b"", headers=(), key=PRIMARY):
        req = Request({"type": "http", "scheme": "http", "app": app, "path": route.path, "query_string": query,
                       "client": ("127.0.0.1", 1), "headers": [(b"host", b"localhost"), *headers]})
        response = Response()
        result = route.endpoint(req, response, key)
        assert response.headers["cache-control"] == "private, no-store"
        return result

    test.read = read
    return test


def _rows(mount, key=HEAVY):
    return mount.records[key][0]["computed"]["equipment"]["rows"]


def test_distinct_members_preserve_their_own_slot_and_same_level(mounted):
    data = mounted.read()
    assert data.dataset_id == mounted.dataset and data.game_version == VERSIONS[mounted.dataset]
    assert [(r.affinity, r.upgrade_level, r.slot_member) for r in data.rows] == [
        ("standard", 12, PRIMARY), ("heavy", 12, HEAVY),
    ]
    assert [r.attack_power["physical"] for r in data.rows] == [203, 211]
    assert data.rows[1].scaling_coefficients["strength"] == -0.15
    assert set(data.slots) == {HEAVY}
    assert data.slots[HEAVY].default.entity_id == ACTIVE
    assert data.slots[HEAVY].alternatives[0].ash.entity_id == ASH
    assert [ids for kind, ids in mounted.reads if kind == "records"] == [(PRIMARY, HEAVY)]


@pytest.mark.parametrize("fault", [
    "wrong_rate", "missing_rate", "wrong_revision", "source_revoked", "withdrawn_record_source",
    "foreign_member", "wrong_scope", "unknown", "wrong_context", "wrong_version", "denied_input",
])
def test_bad_sibling_evidence_isolated_from_the_recorded_primary(mounted, fault):
    record = mounted.records[HEAVY][0]
    row = _rows(mounted)[0]
    refs = row["source_refs"]
    if fault == "wrong_rate":
        refs[1] = _source(mounted.dataset, "ReinforceParamWeapon", "6013")
    elif fault == "missing_rate":
        refs.pop()
    elif fault == "wrong_revision":
        refs[0]["revision"] = "sha256:" + "f" * 64
    elif fault == "source_revoked":
        refs[0]["revoked"] = True
    elif fault == "withdrawn_record_source":
        record["source_refs"][0]["withdrawn"] = True
    elif fault == "foreign_member":
        row["member_id"] = PRIMARY
    elif fault == "wrong_scope":
        record["upgrade_level"] = 10
    elif fault == "unknown":
        row["unknown"] = True
    elif fault == "wrong_context":
        row["context"] = "pvp"
    elif fault == "wrong_version":
        row["game_version"] = "1.17.1"
    else:
        record["computed"]["inputs"]["display_allowed"] = False
    data = mounted.read()
    assert [r.affinity for r in data.rows] == ["standard"] and not data.slots
    mounted.records[HEAVY] = [_record(mounted.dataset, HEAVY)]
    assert len(mounted.read().rows) == 2


def _denied(mount, *codes, **kwargs):
    with pytest.raises(HTTPException) as error:
        mount.read(**kwargs)
    assert error.value.status_code in codes
    assert (error.value.headers or {}).get("Cache-Control") == "private, no-store"


@pytest.mark.parametrize("fault", [
    "public", "parent_public", "proxy", "published", "profile", "wrong_pin", "wrong_version",
    "disabled", "missing_projection", "foreign_dataset", "revoked_search", "denied_release",
])
def test_private_only_before_any_article_read(mounted, fault, monkeypatch):
    state = mounted.app.state
    headers = ()
    if fault == "public":
        mounted.repo.public_only = True
    elif fault == "parent_public":
        state.search_service.repository.public_only = True
    elif fault == "proxy":
        headers = ((b"forwarded", b"for=127.0.0.1"),)
    elif fault == "published":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
    elif fault == "profile":
        state.search_service.profile = "other"
    elif fault == "wrong_pin":
        state.local_entry_pins[mounted.dataset]["detail"][1] = "f" * 64
    elif fault == "wrong_version":
        mounted.repo.manifest["options"]["detail_game_version"] = "1.17.1"
    elif fault == "disabled":
        state.detail_enabled = False
    elif fault == "missing_projection":
        state.detail_projection_service = None
    elif fault == "foreign_dataset":
        state.dataset_id = "eldenring"
    elif fault == "revoked_search":
        state.search_service.repository.manifest["revoked"] = True
    else:
        mounted.repo.manifest["options"]["display_allowed"] = False
    _denied(mounted, 404, 503, headers=headers)
    assert not mounted.reads


def test_query_invalid_article_and_alias_do_not_read_data(mounted):
    _denied(mounted, 422, query=b"context=shared")
    _denied(mounted, 422, key=" ")
    _denied(mounted, 404, key=HEAVY)
    assert not mounted.reads


@pytest.mark.parametrize("fault", [
    "catalog", "search", "detail", "reader", "binding", "pair", "pin_changed_with_manifest",
    "detail_public", "search_closed", "service_closed", "file_changed", "read_error",
])
def test_recheck_mount_after_slot_lookup_and_allow_fresh_request(mounted, fault, monkeypatch):
    state = mounted.app.state
    detail = state.detail_projection_service
    rag = state.search_service
    first = mounted.read().model_dump()
    with monkeypatch.context() as patch:
        def change():
            mounted.hook = lambda: None
            if fault == "catalog":
                patch.setattr(mounted.catalog, "_closed", True)
            elif fault == "search":
                patch.setattr(state, "search_service", SimpleNamespace(**vars(rag)))
            elif fault == "detail":
                patch.setattr(state, "detail_projection_service", SimpleNamespace(**vars(detail)))
            elif fault == "reader":
                patch.setattr(rag, "repository", SimpleNamespace(**vars(rag.repository)))
            elif fault == "binding":
                patch.setattr(state, "dataset_id", "eldenring")
            elif fault == "pair":
                patch.setitem(mounted.repo.manifest["rag_baseline"], "revoked", True)
            elif fault == "pin_changed_with_manifest":
                patch.setitem(state.local_entry_pins[mounted.dataset], "detail", ["detail", "f" * 64])
                patch.setitem(mounted.repo.manifest, "database_sha256", "f" * 64)
            elif fault == "detail_public":
                patch.setattr(mounted.repo, "public_only", True)
            elif fault == "search_closed":
                patch.setattr(rag.repository, "_closed", True)
            elif fault == "service_closed":
                patch.setattr(detail, "_closed", True, raising=False)
            elif fault == "file_changed":
                patch.setattr(rag.repository, "verified_database_identity", file_identity(mounted.repo.database_path))
            else:
                raise OSError("must not reveal private reader information")

        mounted.hook = change
        _denied(mounted, 503)
    assert mounted.read().model_dump() == first


@pytest.mark.parametrize("fault", ["catalog", "manifest", "base", "options", "pair", "public"])
def test_application_rejects_late_withdrawal_even_without_transport(mounted, fault):
    def change():
        if fault == "catalog":
            mounted.catalog._closed = True
        elif fault == "manifest":
            mounted.repo.manifest["display_allowed"] = False
        elif fault == "base":
            mounted.repo.manifest.get("overlay_base", mounted.repo.manifest)["revoked"] = True
        elif fault == "options":
            mounted.repo.manifest["options"]["withdrawn"] = True
        elif fault == "pair":
            mounted.repo.manifest["rag_baseline"]["withdrawn"] = True
        else:
            mounted.repo.public_only = True

    mounted.hook = change
    assert read_mod_equipment(mounted.catalog, mounted.dataset, PRIMARY) is None


@pytest.mark.parametrize("fault", [
    "identity", "duplicate", "same_label", "missing", "wrong_game_key", "wrong_entity", "wrong_family",
    "withdrawn", "foreign_source", "foreign_article", "wrong_primary", "wrong_build",
])
def test_same_name_cannot_substitute_for_member_identity(mounted, fault):
    child = mounted.entries[HEAVY]
    if fault == "identity":
        for key in (PRIMARY, HEAVY):
            mounted.entries[key]["identity_id"] = f"er:identity:entry:{mounted.dataset}:weapon:4000000"
    elif fault == "duplicate":
        mounted.repo.identity_member_ids = lambda key: (PRIMARY, HEAVY, HEAVY)
    elif fault == "same_label":
        child["form_id"] = "affinity:普通"
    elif fault == "missing":
        del mounted.entries[HEAVY]
    elif fault == "wrong_game_key":
        child["game_id"] = "Weapon:3000000"
    elif fault == "wrong_entity":
        child["entity_id"] = PRIMARY
    elif fault == "wrong_family":
        child["game_id"] = "Gem:3000100"
    elif fault == "withdrawn":
        child["source_refs"][0]["withdrawn"] = True
    elif fault == "foreign_source":
        child["source_refs"][0]["dataset"] = "eldenring"
    elif fault == "foreign_article":
        mounted.catalog._canonical_by_member[HEAVY] = ACTIVE
    elif fault == "wrong_primary":
        mounted.entries[PRIMARY]["identity_primary"] = "0"
    else:
        child["build_id"] = "old"
    assert read_mod_equipment(mounted.catalog, mounted.dataset, PRIMARY) is None
    assert all(kind != "records" for kind, keys in mounted.reads)


@pytest.mark.parametrize("fault", [
    "default_denied", "default_wrong_game", "default_duplicate", "default_mode", "wrong_member",
    "fixed", "display_only", "duplicate_ash", "option_mode", "option_public", "skill_denied",
    "ash_source_revoked", "ash_wrong_game", "wrong_basis", "wrong_kind", "unlisted",
])
def test_slot_proof_is_independent_of_available_measurements(mounted, fault):
    active, = mounted.defaults
    option, = mounted.options
    if fault == "default_denied":
        mounted.entries[ACTIVE]["display_allowed"] = False
    elif fault == "default_wrong_game":
        mounted.entries[ACTIVE]["game_id"] = "Arts:100"
    elif fault == "default_duplicate":
        mounted.defaults += (replace(active, hit=SkillOwnerHit("default", OTHER)),)
    elif fault == "default_mode":
        mounted.defaults = (replace(active, hit=option.hit),)
    elif fault == "wrong_member":
        mounted.defaults = (replace(active, weapon_id="er:weapon:7"),)
    elif fault == "fixed":
        mounted.defaults = (replace(active, replaceable=False),)
    elif fault == "display_only":
        mounted.defaults = (replace(active, replacement_basis="infusion_enabled"),)
    elif fault == "duplicate_ash":
        mounted.options += (replace(option, hit=SkillOwnerHit("compatible", ACTIVE, ASH)),)
    elif fault == "option_mode":
        mounted.options = (replace(option, hit=SkillOwnerHit("default", OTHER, ASH)),)
    elif fault == "option_public":
        mounted.entries[ASH]["public_only"] = True
    elif fault == "skill_denied":
        mounted.entries[OTHER]["source_refs"][0]["uses"] = ["public"]
    elif fault == "ash_source_revoked":
        mounted.entries[ASH]["source_refs"][0]["revoked"] = True
    elif fault == "ash_wrong_game":
        mounted.entries[ASH]["game_id"] = "Gem:1101"
    elif fault == "wrong_basis":
        mounted.options = (replace(option, replacement_basis="infusion_enabled"),)
    elif fault == "wrong_kind":
        mounted.entries[ASH]["entity_type"] = "skill"
    else:
        mounted.catalog._canonical_by_member.pop(ASH)
    data = mounted.read()
    assert len(data.rows) == 2
    if fault.startswith("default") or fault == "wrong_member":
        assert not data.slots
    else:
        assert data.slots[HEAVY].default.entity_id == ACTIVE
        assert not data.slots[HEAVY].alternatives


@pytest.mark.parametrize("fault", [
    "base", "uses", "ref_member", "ref_context", "ref_level", "ref_kind", "ref_build",
    "ref_affinity", "rate_disagrees", "foreign_input", "foreign_row", "foreign_record",
    "late_record", "late_source", "late_input", "late_member", "unknown_parameter",
])
def test_explicit_evidence_denials_never_move_to_another_coordinate(mounted, fault):
    record = mounted.records[HEAVY][0]
    inputs = record["computed"]["inputs"]
    row = _rows(mounted)[0]
    weapon, rate = row["source_refs"]
    if fault == "base":
        record["base"]["withdrawn"] = True
    elif fault == "uses":
        inputs["source_refs"] = [{"source_id": "test", "uses": ["public"]}]
    elif fault == "ref_member":
        weapon["member_id"] = PRIMARY
    elif fault == "ref_context":
        rate["context"] = "pvp"
    elif fault == "ref_level":
        rate["upgrade_level"] = 10
    elif fault == "ref_kind":
        rate["equipment_type"] = "shield"
    elif fault == "ref_build":
        weapon["build_id"] = "other"
    elif fault == "ref_affinity":
        weapon["affinity"] = "fire"
    elif fault == "rate_disagrees":
        rate["record_ids"] = ["6011"]
    elif fault == "foreign_input":
        inputs["source_refs"] = [{"source_id": "wrong", "dataset": "eldenring"}]
    elif fault == "foreign_row":
        row["dataset"] = "eldenring"
    elif fault == "foreign_record":
        record["source_refs"][0]["uses"] = ["public"]
    elif fault == "late_record":
        mounted.hook = lambda: record.update(visibility="unknown")
    elif fault == "late_source":
        mounted.hook = lambda: weapon.update(revoked=True)
    elif fault == "late_input":
        mounted.hook = lambda: inputs.update(uses=["public"])
    elif fault == "late_member":
        mounted.hook = lambda: row.update(member_id=PRIMARY)
    else:
        del inputs["parameter_configuration"]
    data = mounted.read()
    assert [(r.affinity, r.upgrade_level) for r in data.rows] == [("standard", 12)]
    assert not data.slots


@pytest.mark.parametrize("fault", [
    "negative", "boolean", "infinite", "huge", "nan", "text", "wrong_shape", "missing",
    "duplicate", "not_applicable", "wrong_axis_type", "null_level", "negative_level",
])
def test_damaged_point_never_manufactures_zero_or_an_empty_level(mounted, fault):
    row = _rows(mounted)[0]
    if fault == "missing":
        for field in ("attack_power", "requirements", "guard_boost", "scaling_coefficients"):
            row.pop(field)
    elif fault == "duplicate":
        _rows(mounted).append(deepcopy(row))
    elif fault == "wrong_shape":
        row["guard_absorption"] = []
    elif fault == "not_applicable":
        row["not_applicable_fields"] = ["attack_power.physical"]
    elif fault == "wrong_axis_type":
        row["upgrade_level"] = True
    elif fault == "null_level":
        row["upgrade_level"] = None
    elif fault == "negative_level":
        row["upgrade_level"] = -1
    else:
        row["attack_power"]["physical"] = {
            "negative": -2, "boolean": False, "infinite": float("inf"),
            "huge": 10**350, "nan": float("nan"), "text": "211",
        }[fault]
    assert [x.affinity for x in mounted.read().rows] == ["standard"]


def test_partial_shield_keeps_known_fields_zero_and_signed_scaling(mounted):
    for key in (PRIMARY, HEAVY):
        mounted.entries[key]["entity_type"] = "shield"
        mounted.records[key][0]["detail_kind"] = "shield"
    mounted.catalog.article_types[PRIMARY] = ["shield"]
    row = _rows(mounted)[0]
    row.update(availability="partial", attack_power={"fire": 0, "magic": None}, guard_boost=0,
               guard_absorption={"physical": 89.5}, status_buildup={"bleed": 0, "poison": None},
               not_applicable_fields=["attack_power.magic", "status_buildup.poison"])
    row["requirements"]["faith"] = 1.25
    data = mounted.read()
    assert data.equipment_type == "shield"
    shield = data.rows[1]
    assert shield.requirements == {"strength": 11}
    assert shield.guard_boost == 0 and shield.guard_absorption == {"physical": 89.5}
    assert shield.scaling_coefficients == {"strength": -0.15}
    assert shield.status_buildup == {"bleed": 0} and shield.attack_power == {"fire": 0}
    assert "source_refs" not in data.model_dump_json() and "sha256:" not in data.model_dump_json()


def test_singleton_does_not_grow_missing_levels_or_affinities(mounted):
    mounted.catalog.member_ids[PRIMARY] = (PRIMARY,)
    mounted.repo.identity_member_ids = lambda key: (PRIMARY,)
    root = mounted.entries[PRIMARY]
    root.update(identity_id=None, identity_primary=int(mounted.dataset == THT), form_id=None)
    record = _record(mounted.dataset, PRIMARY, 0)
    mounted.records[PRIMARY] = [record]
    row, = _rows(mounted, PRIMARY)
    row["affinity"] = None
    mounted.defaults = (replace(mounted.defaults[0], weapon_id=PRIMARY, replaceable=False),)
    data = mounted.read()
    assert [(r.affinity, r.upgrade_level, r.slot_member) for r in data.rows] == [(None, 0, PRIMARY)]
    assert set(data.slots) == {PRIMARY}
    row["upgrade_level"] = 1
    _denied(mounted, 404)


def test_labeled_child_preserves_member_when_point_uses_a_localized_affinity(mounted):
    mounted.entries[HEAVY]["form_id"] = "affinity:厚重"
    assert mounted.read().rows[1].slot_member == HEAVY
    for key in (PRIMARY, HEAVY):
        _rows(mounted, key)[0]["affinity"] = None
    data = mounted.read()
    assert [(x.affinity, x.slot_member) for x in data.rows] == [("standard", PRIMARY), ("厚重", HEAVY)]
    assert set(data.slots) == {HEAVY}


@pytest.mark.parametrize("mounted", [THT], indirect=True)
@pytest.mark.parametrize("fault", [
    "none", "revision", "hundred", "withdrawn", "hidden", "wrong_member", "duplicate",
    "bad_anchor", "wrong_anchor_context", "inherited", "wrong_inherited", "unknown_label",
])
def test_merged_overlay_never_reintroduces_a_rejected_point_from_a_separate_member(mounted, fault):
    standard = mounted.records[PRIMARY][0]
    anchor = _record(THT, HEAVY, 0)["computed"]["equipment"]["rows"][0]
    point = deepcopy(_rows(mounted)[0])
    point["attack_power"]["physical"] = 252
    points = _rows(mounted, PRIMARY)
    points.extend([point, anchor])
    if fault == "revision":
        point["source_refs"][1]["revision"] = "sha256:" + "f" * 64
    elif fault == "hundred":
        point["source_refs"][1] = _source(THT, "ReinforceParamWeapon", 6112)
    elif fault == "withdrawn":
        point["withdrawn"] = True
    elif fault == "hidden":
        point["display_allowed"] = False
    elif fault == "wrong_member":
        point["source_refs"] = deepcopy(points[0]["source_refs"])
    elif fault == "duplicate":
        points.append(deepcopy(point))
    elif fault == "bad_anchor":
        anchor["source_refs"][0]["revoked"] = True
    elif fault == "wrong_anchor_context":
        anchor["context"] = "pve"
    elif fault in ("inherited", "wrong_inherited", "unknown_label"):
        point["source_refs"] = deepcopy(standard["source_refs"])
        if fault == "wrong_inherited":
            point["source_refs"][0]["record_ids"] = ["3000100"]
        if fault == "unknown_label":
            point["affinity"] = "unlisted"
    data = mounted.read()
    assert data.rows[0].attack_power["physical"] == 203
    assert not any(x.attack_power["physical"] == 211 and x.upgrade_level == 12 for x in data.rows)
    selected = [x for x in data.rows if x.upgrade_level == 12 and x.affinity != "standard"]
    if fault in ("none", "inherited"):
        only, = selected
        assert only.attack_power["physical"] == 252
        assert only.slot_member == (HEAVY if fault == "none" else None)
    else:
        assert not selected
    assert len([1 for kind, keys in mounted.reads if kind == "records"]) == 1


@pytest.mark.parametrize("fault", ["empty", "other_context", "stale", "duplicate", "mixed", "late_version"])
def test_current_shared_record_is_unique_and_request_scoped(mounted, fault):
    original, = mounted.records[HEAVY]
    stale = deepcopy(original)
    stale["game_version"] = "old"
    foreign = deepcopy(original)
    foreign["context"] = "pvp"
    for wrong in (stale, foreign):
        wrong["computed"]["equipment"]["rows"][0]["attack_power"]["physical"] = 999
    if fault == "late_version":
        mounted.hook = lambda: original.update(game_version="old")
    else:
        mounted.records[HEAVY] = {
            "empty": [], "stale": [stale], "other_context": [foreign],
            "duplicate": [original, deepcopy(original)], "mixed": [stale, original, foreign],
        }[fault]
    data = mounted.read()
    expected = [203, 211] if fault == "mixed" else [203]
    assert [x.attack_power["physical"] for x in data.rows] == expected
    assert set(data.slots) == ({HEAVY} if len(expected) == 2 else set())
    mounted.hook = lambda: None
    mounted.records[HEAVY] = [_record(mounted.dataset, HEAVY)]
    assert mounted.read().rows[1].attack_power["physical"] == 211
    assert [keys for kind, keys in mounted.reads if kind == "records"] == [(PRIMARY, HEAVY)] * 2


@pytest.mark.parametrize("key", [PRIMARY, HEAVY, ACTIVE, ASH])
def test_names_belong_to_their_exact_article_and_not_every_affinity(mounted, key):
    mounted.entries[key]["name_zh"] = "另一个名字"
    if key == PRIMARY:
        _denied(mounted, 404)
        return
    data = mounted.read()
    assert len(data.rows) == 2
    if key == ACTIVE:
        assert not data.slots
    else:
        assert bool(data.slots[HEAVY].alternatives) == (key == HEAVY)


@pytest.mark.parametrize("fault", ["root_public", "detached", "removed_binding", "reloaded", "replaced"])
def test_inflight_child_request_cannot_outlive_its_registration(mounted, fault):
    root = FastAPI()
    state = mounted.app.state
    root.state.dataset_apps = {mounted.dataset: mounted.app}
    root.state.dataset_publications = {}
    root.state.search_service = SimpleNamespace(repository=SimpleNamespace(public_only=False))
    state.dataset_binding = DatasetBinding.capture(root, mounted.dataset, mounted.app)
    before = mounted.read()

    def change():
        mounted.hook = lambda: None
        if fault == "root_public":
            root.state.search_service.repository.public_only = True
        elif fault == "detached":
            root.state.dataset_apps.clear()
        elif fault == "removed_binding":
            del state.dataset_binding
        elif fault == "reloaded":
            state.dataset_binding = DatasetBinding.capture(root, mounted.dataset, mounted.app)
        else:
            root.state.dataset_apps[mounted.dataset] = FastAPI()

    mounted.hook = change
    _denied(mounted, 503)
    root.state.search_service.repository.public_only = False
    root.state.dataset_apps[mounted.dataset] = mounted.app
    state.dataset_binding = DatasetBinding.capture(root, mounted.dataset, mounted.app)
    assert mounted.read() == before


@pytest.mark.parametrize("mounted", [THT], indirect=True)
@pytest.mark.parametrize("layer", ["detail", "rag"])
def test_overlay_base_cannot_be_swapped_or_withdrawn(mounted, layer):
    state = mounted.app.state
    repo = mounted.repo if layer == "detail" else state.search_service.repository
    base = repo.manifest["overlay_base"]
    mount = deepcopy(base)
    pins = list(state.local_entry_pins["baseline"][layer])

    def change():
        base["database_sha256"] = "e" * 64
        state.local_entry_pins["baseline"][layer] = [base["build_id"], "e" * 64]

    mounted.hook = change
    _denied(mounted, 503)
    mounted.hook = lambda: None
    base.update(mount)
    state.local_entry_pins["baseline"][layer] = pins
    base["display_allowed"] = False
    _denied(mounted, 503)
    del base["display_allowed"]
    assert len(mounted.read().rows) == 2


@pytest.mark.parametrize("node", [
    "standard", "null_axis", "localized", "empty_node", "list", "bool", "number", "object_axis", "bad_label",
])
def test_sibling_expansion_follows_original_article_shape(mounted, node):
    rows = _rows(mounted, PRIMARY)
    if node == "null_axis":
        rows[0]["affinity"] = None
    elif node == "localized":
        rows[0]["affinity"] = "普通"
    elif node in ("empty_node", "list"):
        rows.append(None if node == "empty_node" else [])
    elif node != "standard":
        axis = {"bool": False, "number": 1, "object_axis": {}, "bad_label": "unknown"}[node]
        rows.append({**rows[0], "affinity": axis})
    result = mounted.read()
    expected = [203, 211] if node in ("standard", "null_axis", "localized") else [203]
    assert [row.attack_power["physical"] for row in result.rows] == expected
    assert bool(result.slots) == (len(expected) == 2)
    assert [keys for what, keys in mounted.reads if what == "records"] == [(PRIMARY, HEAVY)]


@pytest.mark.parametrize("fault", ["revoked", "source_axis", "no_value", "duplicate", "missing_level"])
def test_sibling_requires_a_displayable_primary_and_cannot_replace_its_only_level(mounted, fault):
    rows = _rows(mounted, PRIMARY)
    row = rows[0]
    if fault == "revoked":
        row["revoked"] = True
    elif fault == "source_axis":
        row["source_refs"][0]["upgrade_level"] = 0
    elif fault == "no_value":
        for key in ("attack_power", "requirements", "scaling_coefficients", "guard_boost"):
            row.pop(key)
    elif fault == "duplicate":
        rows.append(deepcopy(row))
    else:
        del row["upgrade_level"]
    _denied(mounted, 404)
    mounted.records[PRIMARY] = [_record(mounted.dataset, PRIMARY, 0)]
    data = mounted.read()
    assert [(r.slot_member, r.upgrade_level) for r in data.rows] == [(PRIMARY, 0), (HEAVY, 12)]
    assert set(data.slots) == {HEAVY}


def test_removing_a_sibling_level_does_not_backfill_it_from_a_second_source(mounted):
    rows = _rows(mounted)
    row = rows[0]
    zero = _record(mounted.dataset, HEAVY, 0)["computed"]["equipment"]["rows"][0]
    zero["attack_power"]["physical"] = 109
    rows.append(zero)
    if mounted.dataset == CONV:
        mounted.records[HEAVY][0]["source_refs"].append(deepcopy(zero["source_refs"][1]))
    row["source_refs"].append(deepcopy(zero["source_refs"][1]))
    data = mounted.read()
    assert [(r.affinity, r.upgrade_level, r.attack_power["physical"]) for r in data.rows] == [
        ("standard", 12, 203), ("heavy", 0, 109),
    ]
    rows.remove(row)
    assert [(r.affinity, r.upgrade_level) for r in mounted.read().rows] == [("standard", 12), ("heavy", 0)]
    rows.clear()
    data = mounted.read()
    assert [(r.affinity, r.upgrade_level) for r in data.rows] == [("standard", 12)]
    assert not data.slots
