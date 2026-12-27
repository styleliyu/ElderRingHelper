"""Synthetic source and identity boundaries for the two local guide schemas."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.storage import mod_map_routes as guides
from elden_rag.storage.overlay import canonical_json, sha256_text


pytestmark = pytest.mark.synthetic_contract
_DOC = "convergence:entry:goods:11:GoodsCaption"
_LINE = f"{_DOC}:line:8"
_CLAIM = "tht:claim:ash:sample"
_MEMBER = "er:goods:35"


def _row(dataset):
    ref = dict(kind="fact", license="synthetic", usage_restrictions="local-full")
    row = dict(entity_id=_MEMBER, source_refs=[ref])
    if dataset == "convergence":
        ref.update(source_id=_LINE, game_version="convergence-3.0.2.0", revision=guides._CAPTIONS[0],
                   path="local://convergence/msg/zhocn/sample", captured_at="2026-10-26")
        row.update(
            acquisition_id=_LINE, source_record_id=_LINE, local_param_row_id="11", acquisition_type="unknown",
            location="石桥", verification_status="pending_region", source_tags=["convergence_in_game_guide"],
            prerequisites=[dict(summary_zh="石桥", mapping_status="in_game_guide", document_id=_DOC)],
        )
    else:
        ref.update(dataset=dataset, source_id="tht:author_manual", revision=guides._MANUAL,
                   game_version=guides._VERSIONS[dataset], record_ids=[_CLAIM, "示例页"],
                   url="local://the-hollow-throne/manual", path="local://the-hollow-throne/manual")
        row.update(
            acquisition_id=_CLAIM, source_record_id=_CLAIM, acquisition_type="author_guide",
            verification_status="verified_source_record_identity", source_tags=["author_guide"],
            requirements=[dict(summary_zh="作者说明 · 示例页  取得样本道具")],
        )
    return row


@pytest.mark.parametrize("dataset", ["convergence", "the-hollow-throne"])
@pytest.mark.parametrize("change", [
    {"source_id": "er_archipelago_locations"}, {"dataset": "eldenring"}, {"kind": "opinion"},
    {"usage_restrictions": "public"}, {"game_version": "1.17.1"}, {"revision": "stale"}, {"license": " "},
    {"uses": ["archive"]}, {"reviewed": False}, {"revoked": True}, {"withdrawn": True},
])
def test_guide_rejects_foreign_stale_or_withdrawn_references(dataset, change):
    row = _row(dataset)
    assert guides._guide(row, dataset) is not None
    row["source_refs"][0].update(change)
    assert guides._guide(row, dataset) is None


@pytest.mark.parametrize("dataset", ["convergence", "the-hollow-throne"])
def test_guide_never_adds_unattested_entities_or_regions(dataset):
    row = _row(dataset)
    for values in ({"region": "Altus"}, {"source_entity_id": "er:npc:1"}, {"source_flag_id": "1"},
                   {"source_refs": [None]}, {"source_record_id": "other"}, {"source_tags": ["pickup"]},
                   {"verification_status": "unverified"}, {"location": "另一地点"}, {"revoked": True}):
        assert guides._guide({**row, **values}, dataset) is None
    field = "prerequisites" if dataset == "convergence" else "requirements"
    row[field][0]["withdrawn"] = True
    assert guides._guide(row, dataset) is None


def test_caption_english_peer_and_split_piece_must_match_the_correct_guide():
    row = _row("convergence")
    row["acquisition_id"] = row["source_record_id"] = f"{_LINE}:{_MEMBER}"
    english = dict(row["source_refs"][0], revision=guides._CAPTIONS[1],
                   source_id=f"{_DOC}:en:line:3", path="local://convergence/msg/engus/sample")
    row["source_refs"].append(english)
    assert guides._guide(row, "convergence").member == _MEMBER
    for patch in ({"entity_id": "er:goods:88"}, {"local_param_row_id": "12"},
                  {"source_refs": [english]}, {"source_refs": list(reversed(row["source_refs"]))}):
        assert guides._guide({**row, **patch}, "convergence") is None
    english["source_id"] = "convergence:entry:goods:12:GoodsCaption:en:line:3"
    assert guides._guide(row, "convergence") is None


def test_only_an_explicit_guide_location_can_be_grouped():
    row = _row("convergence")
    row["prerequisites"][0]["summary_zh"] = "于石桥击败守卫"
    assert guides._guide(row, "convergence").location == "石桥"
    row["prerequisites"][0]["summary_zh"] = "从石桥东边经过"
    assert guides._guide(row, "convergence") is None
    row["location"] = None
    assert guides._guide(row, "convergence").location is None


def test_caption_registration_rehashes_the_bound_source_record():
    row = _row("convergence")
    ref = row["source_refs"][0]
    key = sha256_text(canonical_json(ref))
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE sources(source_key,source_id,kind,path,revision,captured_at,game_version,license,
                                 usage_restrictions,build_id,dataset);
            CREATE TABLE acquisitions(build_id,acquisition_id);
        """)
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,'demo',NULL)", (
            key, ref["source_id"], ref["kind"], ref["path"], ref["revision"], ref["captured_at"],
            ref["game_version"], ref["license"], ref["usage_restrictions"],
        ))
        db.execute("INSERT INTO acquisitions VALUES ('demo',?)", (_LINE,))
        repo = SimpleNamespace(_ro_conn=lambda: db, _decode_row=lambda *args: row, build_id="demo")
        assert list(guides._caption_rows(repo)) == [row]
        db.execute("UPDATE sources SET usage_restrictions='withdrawn'")
        assert not list(guides._caption_rows(repo))


def test_manual_overlay_cannot_supply_inherited_removed_or_unresolved_guide_rows():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE acquisitions(build_id,acquisition_id,entity_id,acquisition_type,
                                      source_refs_json,requirements_json);
            CREATE TABLE ov_acquisitions_local(acquisition_id,entity_id,acquisition_type,
                                               source_ref_id,requirements_json);
            CREATE TABLE ov_source_pool(ref_id,payload_json,digest);
            CREATE TABLE ov_acquisition_decisions(mod_acquisition_id,entity_id,base_acquisition_id,decision,reason);
            CREATE TABLE ov_members(entity_id,storage_mode,mapping_status);
            CREATE TABLE ov_acquisitions_removed(acquisition_id);
            INSERT INTO acquisitions VALUES ('demo','guide','owner','author_guide','[]','sample');
            INSERT INTO ov_acquisitions_local VALUES ('guide','owner','author_guide',1,'sample');
            INSERT INTO ov_acquisition_decisions VALUES ('guide','owner',NULL,'local_only','local_entity_local_full');
            INSERT INTO ov_members VALUES ('owner','local_full','new');
        """)
        db.execute("INSERT INTO ov_source_pool VALUES (1,'[]',?)", (sha256_text("[]"),))
        db.commit()
        repo = SimpleNamespace(_ro_conn=lambda: db, _decode_row=lambda _, raw: raw, build_id="demo")
        assert len(list(guides._manual_rows(repo))) == 1
        for sql in (
            "DELETE FROM ov_acquisitions_local", "UPDATE ov_source_pool SET digest='stale'",
            "UPDATE ov_members SET mapping_status='unknown'", "UPDATE acquisitions SET requirements_json='other'",
            "UPDATE ov_acquisition_decisions SET decision='partial_override'",
            "UPDATE ov_acquisition_decisions SET decision='unresolved'",
            "UPDATE ov_acquisition_decisions SET base_acquisition_id='vanilla'",
            "INSERT INTO ov_acquisitions_removed VALUES ('guide')",
        ):
            db.execute(sql)
            assert not list(guides._manual_rows(repo))
            db.rollback()


@pytest.mark.parametrize("dataset", ["convergence", "the-hollow-throne"])
def test_dual_reader_rejects_disagreement_even_if_each_row_is_well_formed(monkeypatch, dataset):
    rag, detail = SimpleNamespace(build_id="rag"), SimpleNamespace(build_id="detail")
    row = _row(dataset)
    other = deepcopy(row)
    monkeypatch.setattr(guides, "mod_pair_available", lambda *args: True)
    monkeypatch.setattr(guides, "_rows", lambda repo, _: {
        row["acquisition_id"]: dict(row if repo is detail else other, build_id=repo.build_id),
    })
    assert len(list(guides.mod_guides(detail, rag, dataset))) == 1
    other["entity_id"] = "er:goods:36"
    assert not list(guides.mod_guides(detail, rag, dataset))
