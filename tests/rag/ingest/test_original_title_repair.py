from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import importlib
import json
from pathlib import Path
import sqlite3
import sys

import pytest

from elden_rag.ingest.original_skill_names import BUNDLE, DIRECTORY
from elden_rag.ingest.original_title_repair import RULE, review_original_titles


_ROOT = Path(__file__).resolve().parents[3]
_EID = "er:skill:742"


@pytest.fixture
def builder(monkeypatch):
    monkeypatch.syspath_prepend(str(_ROOT / "scripts"))
    return importlib.import_module("build_player_repair_v2_candidates")


def _source(source_id: str, path: Path) -> dict:
    return {
        "source_id": source_id, "path": path.name, "kind": "fact", "game_version": "1.17.1",
        "license": "private test", "usage_restrictions": "local-only", "captured_at": "2025-01-01",
        "revision": "sha256:" + sha256(path.read_bytes()).hexdigest(),
    }


def _text(path: Path, value: str) -> None:
    path.write_text(f'<fmg><entries><text id="742">{value}</text></entries></fmg>', encoding="utf-8")


@pytest.fixture
def owner(tmp_path: Path):
    zh = tmp_path / "eldenring-local-game/zhocn"
    en = tmp_path / "eldenring-local-game-en/engus"
    for directory, name in ((zh, "示例技能"), (en, "Example Skill")):
        (directory / DIRECTORY).mkdir(parents=True)
        (directory / BUNDLE).write_bytes(directory.name.encode())
        _text(directory / DIRECTORY / "ArtsName.fmg.xml", name)
        (directory / DIRECTORY / "ArtsName_dlc01.fmg.xml").write_text("<fmg/>")
        _text(directory / DIRECTORY / "ArtsName_dlc02.fmg.xml", "DLC dummy")
    _text(en / DIRECTORY / "ArtsCaption_dlc02.fmg.xml", "DLC dummy")
    params = tmp_path / "eldenring-local-params"
    (params / "extracted").mkdir(parents=True)
    (params / "regulation.bin").write_bytes(b"example")
    table = params / "extracted/SwordArtsParam.param.xml"
    table.write_text('<param><fields><field name="textId" defaultValue="0"/></fields>'
                     '<rows><row id="742" textId="742"/></rows></param>')
    manifest = tmp_path / "detail-structured/source_manifest.json"
    manifest.parent.mkdir()
    manifest.write_text(json.dumps({
        "scope": "structured_entry_detail_non_rag", "schema_version": 1,
        "canonical_source": {"regulation_version_code": 11711000, "sha256": sha256(b"example").hexdigest()},
        "tables": [{"name": "SwordArtsParam", "rows": 1, "sha256": sha256(table.read_bytes()).hexdigest()}],
    }))
    old = _source("original-ui-en:ArtsName:742:2", en / DIRECTORY / "ArtsName_dlc02.fmg.xml")
    old["path"] = f"local://original/{DIRECTORY}/ArtsName_dlc02.fmg.xml#id=742"
    return {
        "entity_id": _EID, "game_id": "SwordArts:742", "entity_type": "skill", "is_dlc": False,
        "verification_status": "verified_by_game_id", "name_zh": "示例技能", "name_en": "DLC dummy",
        "source_refs": [_source("local_game_zh_text", zh / BUNDLE), _source("local_game_en_text", en / BUNDLE),
                        _source("local_regulation", params / "regulation.bin"), old],
    }


def _review(root, owner, *, dataset="eldenring", release="1.17.1"):
    repair, = review_original_titles(root, dataset=dataset, release=release, lookup={_EID: owner}.get)
    return repair


def _seed(db, builder, patch, version):
    schema = "schema_v2.sql" if version == 2 else "schema.sql"
    db.executescript((_ROOT / "src/elden_rag/storage" / schema).read_text(encoding="utf-8"))
    db.execute("INSERT INTO build_manifest VALUES('current',?,'digest','{}')", (version,))
    db.execute(
        "INSERT INTO entities(entity_id,build_id,game_id,entity_type,subcategory,name_zh,name_en,name_en_normalized,"
        "identity_primary,is_dlc,description,verification_status,source_refs_json) "
        "VALUES(?,'current','SwordArts:742','skill','shared','示例技能','DLC dummy','dlc dummy',0,0,"
        "'retained','verified_by_game_id',?)", (_EID, json.dumps(patch.original_refs)),
    )
    for name in ("Example Skill", "DLC dummy"):
        db.execute("INSERT INTO aliases VALUES(?,'current',?,?,?,'name_en')", (name, _EID, name, name.casefold()))
    row = builder.content_builder.chunk_row(patch.previous, "current")
    db.execute("INSERT INTO chunks VALUES(" + ",".join("?" for _ in row) + ")", row)
    db.execute("INSERT INTO chunk_entities VALUES('current',?,?,'explicit_entry_owner',?,1)",
               (patch.previous.chunk_id, _EID, _EID))


@pytest.mark.parametrize("version", [1, 2])
def test_title_repair_preserves_description_and_replaces_only_placeholder_evidence(tmp_path, owner, builder, version):
    patch = _review(tmp_path, owner)
    assert builder._title_seed([patch])["rule"] == RULE
    with closing(sqlite3.connect(":memory:")) as db:
        _seed(db, builder, patch, version)
        builder._apply_title_repair(db, "current", patch)
        assert db.execute("SELECT name_en,name_en_normalized,description FROM entities").fetchall() == [
            ("Example Skill", "example skill", "retained"),
        ]
        refs = json.loads(db.execute("SELECT source_refs_json FROM entities").fetchone()[0])
        assert refs[:-1] == owner["source_refs"][:-1]
        assert refs[-1]["source_id"] == "original-ui-en:ArtsName:742:0"
        assert refs[-1]["path"].endswith("ArtsName.fmg.xml#id=742")
        assert db.execute("SELECT alias FROM aliases").fetchall() == [("Example Skill",)]
        assert db.execute("SELECT content_type,text,publicly_releasable FROM chunks").fetchall() == [
            ("other", "Example Skill", 0),
        ]
        assert db.execute("SELECT chunk_id FROM chunk_entities").fetchall() == [(patch.title.chunk_id,)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("case", [
    "mod", "release", "source", "unlicensed", "parameter", "foreign", "renamed", "deleted",
    "existing_title", "owner", "caption", "missing_prior", "duplicate_prior",
])
def test_unbound_or_non_placeholder_source_cannot_change_a_title(tmp_path, owner, case):
    active = tmp_path / "eldenring-local-game-en/engus" / DIRECTORY
    if case == "source":
        (active.parent / BUNDLE).write_bytes(b"mismatch")
    if case == "unlicensed":
        owner["source_refs"][1]["usage_restrictions"] = "denied"
    if case == "parameter":
        (tmp_path / "eldenring-local-params/regulation.bin").write_bytes(b"mismatch")
    if case == "foreign":
        owner["game_id"] = "SwordArts:1"
    if case in ("renamed", "deleted"):
        _text(active / "ArtsName_dlc02.fmg.xml", "Actual Mod Name" if case == "renamed" else "")
    if case == "existing_title":
        owner["name_en"] = "Already Resolved"
    if case == "owner":
        owner["name_zh"] = "其他技能"
    if case == "caption":
        _text(active / "ArtsCaption_dlc02.fmg.xml", "Actual description")
    if case == "missing_prior":
        owner["source_refs"].pop()
    if case == "duplicate_prior":
        owner["source_refs"].append(owner["source_refs"][-1])
    with pytest.raises(ValueError):
        _review(tmp_path, owner, dataset="convergence" if case == "mod" else "eldenring",
                release="1.17.2" if case == "release" else "1.17.1")


@pytest.mark.parametrize("sql", [
    "UPDATE entities SET verification_status='unknown'",
    "DELETE FROM aliases WHERE alias='Example Skill'",
    "UPDATE aliases SET alias='Unverified' WHERE alias='Example Skill'",
    "UPDATE chunks SET text='Actual description'",
    "UPDATE chunks SET publicly_releasable=1",
    "UPDATE chunk_entities SET method='inferred'",
])
def test_changed_candidate_fails_before_mutation(tmp_path, owner, builder, sql):
    patch = _review(tmp_path, owner)
    with closing(sqlite3.connect(":memory:")) as db:
        _seed(db, builder, patch, 2)
        db.execute(sql)
        before = db.total_changes
        with pytest.raises(ValueError):
            builder._apply_title_repair(db, "current", patch)
        assert db.total_changes == before


@pytest.mark.parametrize("opt_in", [True, False])
def test_only_opted_in_original_candidate_receives_review_inputs(tmp_path, monkeypatch, builder, opt_in):
    out = tmp_path / "fresh"
    args = ["project", "--runtime-manifest", "runtime", "--output-pair", str(out)]
    if opt_in:
        args.extend(["--reviewed-skill-sources", str(tmp_path)])
    calls = {}
    monkeypatch.setattr(builder, "project_dataset", lambda **kw: calls.update(
        {kw["dataset_id"]: kw["reviewed_skill_sources"]}) or {})
    monkeypatch.setattr(sys, "argv", args)
    builder.main()
    assert calls == {"eldenring": tmp_path if opt_in else None, "convergence": None}
    if opt_in:
        with pytest.raises(FileExistsError):
            builder.main()
