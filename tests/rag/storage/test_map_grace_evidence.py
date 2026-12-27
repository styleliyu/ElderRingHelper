"""A recorded distance has a stricter grammar and ownership than ordinary route text."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.storage import map_graces as grace


pytestmark = pytest.mark.synthetic_contract


def _source(name, path):
    table = name == "p10_archipelago_vanilla_tables"
    return dict(source_id=name, path=grace._DIR + path if table else path, kind="fact",
                revision=grace._REVISION if table else "local", game_version=None if table else "1.17.1",
                license="local", usage_restrictions="local")


def _measurement(name: str, distance: int) -> str:
    return f"距赐福“{name}”约 {distance} 米（直线位置参考）"


@pytest.fixture
def recorded(monkeypatch):
    languages = [_source("local_game_zh_text", "zh"), _source("local_game_en_text", "en")]
    regulation = _source("local_regulation", "parameters")
    refs = [regulation, *languages, _source("p10_local_original_game", "placement"),
            _source("p10_archipelago_vanilla_tables", "item_grace_coords.tsv")]
    registered = {grace._digest(ref) for ref in refs}
    monkeypatch.setattr(grace, "_LANGUAGES", {grace._digest(ref) for ref in languages})
    monkeypatch.setattr(grace, "_LOT_SOURCE", grace._digest(regulation))
    monkeypatch.setattr(grace, "_registered", lambda db, build: registered)
    measured = {}
    monkeypatch.setattr(grace, "measured_references", lambda repo, rows: measured)
    key = "p10-local:pickup:123:123:1:er:goods:10"
    row = dict(build_id="detail", acquisition_id=key, entity_id="er:goods:10", source_refs=refs,
               acquisition_type="pickup", verification_status="pending_region",
               location=_measurement("“城”内", 4))
    visible = {"er:place:1": "“城”内", "er:place:2": "渡口", "er:place:3": "渡口"}
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE entities(build_id,entity_id,entity_type,name_zh,name_en,source_refs_json);
            CREATE TABLE structured_entities(build_id,entity_key,entity_kind,authoritative_id,name_en,
                payload_json,source_refs_json,content_hash,visibility);
        """)
        for n, (member, name) in enumerate(visible.items(), 1):
            db.execute("INSERT INTO entities VALUES ('detail',?,'location',?,?,?)",
                       (member, name, "City" if n == 1 else "Pier", json.dumps(languages)))
            payload = dict(event_flag_id=10+n, bonfire_entity_id=20+n, text_id=n,
                           is_warp_destination=True, disabled=False)
            source = dict(record_id=str(n), source_id="local_regulation", game_version="1.17.1",
                          revision=grace._WARP, visibility="local_only", table="BonfireWarpParam")
            entry = dict(entity_key=f"er:grace:{n}", entity_kind="grace", authoritative_id=str(n),
                         name_en="raw", payload=payload)
            db.execute("INSERT INTO structured_entities VALUES ('detail',?,'grace',?,'raw',?,?,?,'local_only')",
                       (entry["entity_key"], str(n), json.dumps(payload), json.dumps([source]), grace._digest(entry)))
        repo = SimpleNamespace(
            build_id="detail", public_only=False, is_mod_guide=False, _ro_conn=lambda: db,
            verified_database_identity=(1,), iter_acquisitions=lambda: iter([row]),
            manifest={"options": {"detail_game_version": "1.17.1", "entry_content": {
                "enrichments": "a" * 64, "version": "entry-content-build-v1",
            }}},
        )

        def project():
            return grace.grace_evidence(repo, [row], visible.get).get(key, ())

        yield project, row, registered, visible, db, measured


def test_groups_exact_nested_quotes_repeated_distance_and_unresolved_names(recorded):
    project, row, _, visible, _, _ = recorded
    row["location"] = "；".join([_measurement("渡口", 12), _measurement("渡口", 4),
                               _measurement("渡口", 4), _measurement("“城”内", 1)])
    city, pier = project()
    assert city == grace.GraceEvidence("er:place:1", "“城”内", "City", "recorded_location", (1,))
    assert pier == grace.GraceEvidence(None, "渡口", "Pier", "recorded_location", (4, 12))
    del visible["er:place:2"]
    assert project() == (city, pier)
    del visible["er:place:1"]
    assert project() == (pier,)


def test_explicit_member_must_match_the_bound_name_and_existing_measurement(recorded):
    project, row, _, _, _, measured = recorded
    key = row["acquisition_id"]
    row["location"] = _measurement("渡口", 11)
    measured[key] = ("er:place:3", 11)
    assert project() == (grace.GraceEvidence("er:place:3", "渡口", "Pier", "nearest_grace", (11,)),)
    for proposal in (("er:place:2", 9), ("er:place:1", 11), ("er:place:99", 11)):
        measured[key] = proposal
        assert project() == (grace.GraceEvidence(None, "渡口", "Pier", "recorded_location", (11,)),)


@pytest.mark.parametrize("invalid", [
    "near “城”内", "距赐福““城”内”约 30 米", _measurement("“城”内", -1), _measurement("“城”内", 10) + "；说明",
    _measurement("“城”内", 1).replace("直线位置参考", "步行路程"), _measurement("其他同名字样", 9),
])
def test_no_reverse_parsing_of_ordinary_localized_or_untrusted_hints(recorded, invalid):
    project, row, *_ = recorded
    row["location"] = invalid
    assert not project()


@pytest.mark.parametrize("problem", ["version", "kind", "withdrawn", "registration", "language", "member", "route",
                                     "coordinates", "owner", "hidden", "warp", "hash"])
def test_withholds_missing_or_revoked_evidence(recorded, problem):
    project, row, registered, _, db, _ = recorded
    assert project()
    if problem == "version":
        row["build_id"] = "old"
    elif problem == "kind":
        row["source_refs"][0]["kind"] = "opinion"
    elif problem == "withdrawn":
        row["withdrawn"] = True
    elif problem == "registration":
        registered.remove(grace._digest(row["source_refs"][-1]))
    elif problem == "language":
        row["source_refs"].pop(1)
    elif problem == "member":
        row["entity_id"] = "er:goods:99"
    elif problem == "route":
        row["acquisition_type"] = "crafting"
    elif problem == "coordinates":
        row["source_refs"].pop()
    elif problem == "owner":
        row["source_refs"].pop(3)
    elif problem == "hidden":
        db.execute("UPDATE structured_entities SET visibility='hidden'")
    elif problem == "warp":
        db.execute("UPDATE structured_entities SET source_refs_json='[]'")
    elif problem == "hash":
        db.execute("UPDATE structured_entities SET content_hash='bad'")
    assert not project()
