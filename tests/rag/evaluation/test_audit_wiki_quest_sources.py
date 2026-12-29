"""Hermetic regressions for the count-only, local P5 provenance audit."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.ingest import quest_sources
from elden_rag.ingest.quest_skeletons import _config_ref, _evidence, _source_ref, _unique_refs

pytestmark = pytest.mark.synthetic_contract

_ROOT = Path(__file__).resolve().parents[3]
_BUILD = "p5-aaaaaaaaaaaaaaaa"
_QUEST = "er:quest:sample"
_NUMBERS = (2, 5, 8, 9)
_SECRET = "PRIVATE-SENTINEL"


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(data, ensure_ascii=False).encode())


def _sources(root, audit, monkeypatch):
    # Use the policy metadata only. Neither real checkout nor any reference source is needed.
    policy = json.loads((_ROOT / "config/quest_sources.json").read_bytes())
    texts = {}
    for lang in ("en", "zh"):
        keys = ["name", "character", "s2.next", "s2.hint", "s5.warn"]
        keys.extend(f"s{i}.{field}" for i in _NUMBERS for field in ("title", "recap"))
        texts[lang] = {f"q77.{key}": f"{_SECRET}-{key}-{lang}" for key in keys}
    coverage = dict(questlines=1, stage_titles=4, stage_recaps=4, next_steps=1, hints=1, warnings=1)
    config = dict(schema_version=1, mode="full", expected_source_coverage=coverage,
                  expected_scope_counts={"base_game": 1}, questlines=[dict(
                      source_key="q77", slug="sample", character_entity_ids=["er:npc:7"], scope="base_game",
                      tracker_supplement={"file": "data/sample.ts", "stage_location_map": {"1": 5}},
                  )])
    _write(root / "config/quest_full.json", config)
    imports = policy["import_sources"]
    imports["questpath_lang"]["coverage"] = coverage
    imports["er_quest_tracker"]["coverage"]["base_game_modules"] = 1
    heads, blobs = {}, {}
    for key, source in imports.items():
        folder = root / source["local_path"]
        (folder / ".git").mkdir(parents=True)
        heads[folder] = source["revision"]
        if key == "questpath_lang":
            for lang, name in (("en", "english"), ("zh", "schinese")):
                _write(folder / f"lang/{name}.json", texts[lang])
        else:
            source["files"] = [e for e in source["files"] if e["purpose"] != "base_game_guide"]
            source["files"].append({"path": "data/sample.ts", "purpose": "base_game_guide"})
            for name in ("types/index.ts", "data/index.ts", "data/sample.ts"):
                path = folder / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(b"const sample = {steps: [{id: 1, zone: Zone.ISLAND,}]};\n")
        notice = source["license"]
        notice["attribution"] = "Copyright (c) Synthetic " + key
        content = f"MIT License\n{notice['attribution']}\n{_SECRET}\n".encode()
        snapshot = root / notice["snapshot_path"]
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_bytes(content)
        (folder / "LICENSE").write_bytes(content.replace(b"\n", b"\r\n"))
        notice["source_sha256"] = notice["snapshot_sha256"] = sha256(content).hexdigest()
        for item in source["files"]:
            item["sha256"] = quest_sources.normalized_text_sha256(folder / item["path"])
            blobs[folder, source["revision"], item["path"]] = item["sha256"]
    _write(root / "config/quest_sources.json", policy)
    monkeypatch.setattr(quest_sources, "_git_head", heads.get)
    monkeypatch.setattr(audit, "_blob_sha256", lambda *args: blobs[args])
    return policy, texts


def _rows(db, root, policy, texts):
    db.executescript("""
        CREATE TABLE detail_records(dummy);
        CREATE TABLE build_manifest(build_id, schema_version, manifest_sha256, manifest_json);
        CREATE TABLE sources(build_id,source_id,kind,path,revision,captured_at,game_version,license,
                             usage_restrictions,dataset);
        CREATE TABLE questlines(build_id,quest_id,visibility,name_zh,name_en,scope,character_names_json,
                                character_entity_ids_json,source_refs_json,field_evidence_json);
        CREATE TABLE quest_stages(build_id,quest_id,stage_id,display_order,visibility,script_verification_status,
            title_zh,title_en,recap_zh,recap_en,next_zh,next_en,hint_zh,hint_en,warning_zh,warning_en,
            field_evidence_json,source_refs_json);
        CREATE TABLE quest_transitions(build_id,quest_id,transition_id,from_stage_id,to_stage_id,
                                      transition_type,visibility);
    """)
    date, imports = policy["captured_at"], policy["import_sources"]
    lang = imports["questpath_lang"]
    en = _source_ref("questpath_lang_en", lang, "lang/english.json", date)
    zh = _source_ref("questpath_lang_zh_cn", lang, "lang/schinese.json", date)
    tracker = _source_ref("er_quest_tracker", imports["er_quest_tracker"], "data/sample.ts", date)
    mapping = _config_ref(root / "config/quest_full.json", root, date, source_id="p9_full_mapping",
                          usage_restrictions="人工审阅的全量角色、地点和流程映射；不得提升为游戏脚本证据。")
    for ref in (en, zh, tracker, mapping):
        source = dict(build=_BUILD, **ref.model_dump(mode="json"))
        db.execute("""INSERT INTO sources VALUES (:build,:source_id,:kind,:path,:revision,:captured_at,
                      :game_version,:license,:usage_restrictions,NULL)""", source)

    def sources(*extra):
        return json.dumps([r.model_dump(mode="json") for r in _unique_refs((en, zh, mapping, *extra))])

    fields = [_evidence("sample." + key, key, "guide", refs) for key, refs in (
        ("name_zh", [zh]), ("name_en", [en]), ("character_names", [zh, en]),
        ("character_entity_ids", [mapping]), ("scope", [mapping]),
    )]
    db.execute("INSERT INTO questlines VALUES (?,?, 'public_only',?,?,'base_game',?,?,?,?)", (
        _BUILD, _QUEST, texts["zh"]["q77.name"], texts["en"]["q77.name"],
        json.dumps([texts[l]["q77.character"] for l in ("zh", "en")]), '["er:npc:7"]', sources(), json.dumps(fields),
    ))
    for order, n in enumerate(_NUMBERS, 1):
        stage = f"{_QUEST}:stage:s{n}"
        prefix = f"sample.s{n}."
        evidence = [_evidence(prefix + "display-order", "display_order", "reviewed_derivation", (en, mapping)),
                    _evidence(prefix + "script-status", "script_verification_status", "unknown")]
        values = []
        for field in ("title", "recap", "next", "hint", "warning"):
            key = "warn" if field == "warning" else field
            for language, ref in (("zh", zh), ("en", en)):
                value = texts[language].get(f"q77.s{n}.{key}")
                values.append(value)
                if value:
                    evidence.append(_evidence(prefix + field + "-" + language, field + "_" + language, "guide", [ref]))
        local = n in (8, 9)
        # Invalid private evidence must never reach the public-field decoder.
        db.execute("INSERT INTO quest_stages VALUES (?,?,?,?,?,'unverified',?,?,?,?,?,?,?,?,?,?,?,?)", (
            _BUILD, _QUEST, stage, order, "local_only" if local else "public_only", *values,
            _SECRET if local else json.dumps(evidence), sources(tracker) if n == 5 else sources(),
        ))
        target = f"{_QUEST}:stage:s{_NUMBERS[order]}" if order < len(_NUMBERS) else None
        db.execute("INSERT INTO quest_transitions VALUES (?,?,?,?,?,?,'public_only')", (
            _BUILD, _QUEST, f"er:quest-transition:sample.t{order:02d}", stage, target,
            "normal" if target else "terminal",
        ))


@pytest.fixture()
def sample(tmp_path, monkeypatch):
    spec = spec_from_file_location("audit_wiki_quest_sources", _ROOT / "scripts/audit_wiki_quest_sources.py")
    audit = module_from_spec(spec)
    spec.loader.exec_module(audit)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    policy, texts = _sources(tmp_path, audit, monkeypatch)
    detail = tmp_path / _SECRET / "detail"
    database = detail / _BUILD / "knowledge.sqlite3"
    database.parent.mkdir(parents=True)
    baseline = dict(build_id="p1-bbbbbbbbbbbbbbbb", database_sha256="b" * 64)
    options = dict(quest_enabled=True, detail_game_version="1.17.1")
    counts = dict(questlines=1, quest_stages=4, quest_transitions=4)
    payload = dict(build_id=_BUILD, rag_baseline=baseline, options=options,
                   quest_input_manifest=dict(enabled=True, counts=counts))
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = sha256(data.encode()).hexdigest()
    with closing(sqlite3.connect(database)) as db, db:
        _rows(db, tmp_path, policy, texts)
        db.execute("INSERT INTO build_manifest VALUES (?,2,?,?)", (_BUILD, digest, data))
    pins = {"rag": [baseline["build_id"], baseline["database_sha256"]]}
    monkeypatch.setattr(audit, "expectations", lambda version: {"eldenring": pins})

    def pin():
        pins["detail"] = [_BUILD, sha256(database.read_bytes()).hexdigest()]
        _write(detail / "current-manifest.json", dict(
            schema_version=2, active_build_id=_BUILD, database_sha256=pins["detail"][1],
            database_path=f"{_BUILD}/knowledge.sqlite3", manifest_sha256=digest,
            options=options, rag_baseline=baseline,
        ))

    pin()
    return SimpleNamespace(audit=audit, root=tmp_path, policy=policy, database=database, pin=pin, detail=detail)


def _run(sample, capsys, expected, args=None):
    argv = ["--detail-root", str(sample.detail)] if args is None else args
    assert sample.audit.main(argv) == expected
    out, err = capsys.readouterr()
    assert not err and _SECRET not in out and sample.root.name not in out
    report = json.loads(out)
    assert report["authorization"] == "not_assessed"
    if expected:
        assert report["reason"] and "counts" not in report and "pairs_by_field" not in report
    return report


def test_offline_counts_follow_inputs_and_leave_no_writes(sample, capsys):
    def snapshot():
        return {p: (p.stat().st_mtime_ns, sha256(p.read_bytes()).digest())
                for p in sample.root.rglob("*") if p.is_file()}

    before = snapshot()
    report = _run(sample, capsys, 0)
    assert report["status"] == "complete"
    assert report["counts"] == dict(
        import_sources=2, inventory_files=7, notice_snapshots=2, verified_files=9,
        questlines=1, quest_stages=4, public_only=2, local_only=2, unverified_stages=4,
        questpath_only=1, questpath_with_tracker=1, bilingual_pairs=7,
        quest_transitions=4, public_only_transitions=4, public_transitions_touching_local=3,
    )
    assert report["pairs_by_field"] == dict(title=2, recap=2, next=1, hint=1, warning=1)
    assert snapshot() == before


def test_counts_follow_visibility_and_do_not_double_count_edges(sample, capsys):
    with closing(sqlite3.connect(sample.database)) as db, db:
        db.execute("UPDATE quest_stages SET visibility='local_only' WHERE display_order=2")
        db.execute("UPDATE quest_transitions SET visibility='local_only' WHERE to_stage_id IS NULL")
    sample.pin()
    counts = _run(sample, capsys, 0)["counts"]
    assert (counts["public_only"], counts["local_only"], counts["bilingual_pairs"]) == (1, 3, 4)
    assert (counts["questpath_only"], counts["questpath_with_tracker"]) == (1, 0)
    assert counts["public_only_transitions"] == counts["public_transitions_touching_local"] == 3


@pytest.mark.parametrize("sql, reason", [
    ("UPDATE quest_stages SET hint_en='PRIVATE-SENTINEL' WHERE display_order=1", "field_text"),
    ("UPDATE quest_stages SET warning_zh=NULL WHERE display_order=2", "field_text"),
    ("UPDATE quest_stages SET field_evidence_json=json_set(field_evidence_json,'$[2].level','game_script') "
     "WHERE display_order=1", "field_evidence"),
    ("UPDATE quest_stages SET field_evidence_json=json_set(field_evidence_json,'$[2].source_refs',"
     "json_extract(field_evidence_json,'$[3].source_refs')) WHERE display_order=1", "field_evidence"),
    ("UPDATE quest_stages SET source_refs_json='[]' WHERE display_order=2", "stage_sources"),
    ("UPDATE quest_stages SET display_order=7 WHERE display_order=2", "stage_identity"),
    ("UPDATE quest_stages SET visibility='other' WHERE display_order=4", "stage_visibility"),
    ("UPDATE quest_stages SET script_verification_status='verified' WHERE display_order=2", "script_boundary"),
    ("UPDATE questlines SET scope='dlc'", "quest_mapping"),
    ("UPDATE sources SET revision='incorrect' WHERE source_id='er_quest_tracker'", "source_registration"),
    ("DELETE FROM quest_stages WHERE display_order=4", "stage_coverage"),
    ("UPDATE quest_transitions SET to_stage_id=from_stage_id WHERE to_stage_id IS NULL", "transition_binding"),
    ("DELETE FROM quest_transitions WHERE to_stage_id IS NULL", "transition_coverage"),
])
def test_rejects_pinned_but_inconsistent_data(sample, capsys, sql, reason):
    with closing(sqlite3.connect(sample.database)) as db, db:
        db.execute(sql)
    sample.pin()
    assert _run(sample, capsys, 1)["reason"] == reason


@pytest.mark.parametrize("problem, reason", [
    ("dirty_checkout", "source_hash_mismatch"), ("stale_head", "source_revision_drift"),
    ("mapping", "mapping_digest"), ("notice", "notice_mismatch"), ("blob", "committed_file_mismatch"),
    ("registration", "p5_database_verification"), ("policy", "field_policy"),
    ("release", "p5_release_mismatch"), ("baseline", "p5_binding"),
])
def test_rejects_input_drift_without_echoing_input(sample, capsys, problem, reason, monkeypatch):
    source = sample.policy["import_sources"]["questpath_lang"]
    if problem == "dirty_checkout":
        (sample.root / source["local_path"] / "lang/english.json").write_bytes(_SECRET.encode())
    elif problem == "stale_head":
        source["revision"] = "d" * 40
    elif problem == "mapping":
        path = sample.root / "config/quest_full.json"
        path.write_bytes(path.read_bytes() + b"\n")
    elif problem == "notice":
        license_info = source["license"]
        shortened = (license_info["attribution"] + "\n").encode()
        (sample.root / license_info["snapshot_path"]).write_bytes(shortened)
        license_info["snapshot_sha256"] = sha256(shortened).hexdigest()
    elif problem == "blob":
        monkeypatch.setattr(sample.audit, "_blob_sha256", lambda *_: "c" * 64)
    elif problem == "registration":
        with closing(sqlite3.connect(sample.database)) as db, db:
            db.execute("DELETE FROM questlines")
    elif problem == "policy":
        source["field_permissions"]["allow"].remove("stage.warn")
    elif problem in ("release", "baseline"):
        path = sample.detail / "current-manifest.json"
        current = json.loads(path.read_bytes())
        if problem == "release":
            current["active_build_id"] = "p5-cccccccccccccccc"
        else:
            current["rag_baseline"]["database_sha256"] = "d" * 64
        _write(path, current)
    _write(sample.root / "config/quest_sources.json", sample.policy)
    assert _run(sample, capsys, 1)["reason"] == reason


@pytest.mark.parametrize("redirect", ["add_import", "forbidden", "local_path", "snapshot_path", "file_path"])
def test_refuses_reference_or_redirect_before_validator_reads_inputs(sample, capsys, monkeypatch, redirect):
    imports = sample.policy["import_sources"]
    source = imports["questpath_lang"]
    if redirect == "add_import":
        imports["saveforge"] = source
    elif redirect == "forbidden":
        source["import_policy"] = "forbidden"
    elif redirect == "local_path":
        source["local_path"] = "data/sources/forbidden"
    elif redirect == "snapshot_path":
        source["license"]["snapshot_path"] = "data/sources/forbidden/LICENSE"
    else:
        source["files"][1]["path"] = "../../forbidden"
    _write(sample.root / "config/quest_sources.json", sample.policy)
    monkeypatch.setattr(sample.audit, "validate_quest_source_manifest", lambda *a, **kw: pytest.fail("unsafe read"))
    assert _run(sample, capsys, 1)["status"] == "rejected"


def test_no_input_is_unavailable_instead_of_metadata_success(sample, capsys):
    assert _run(sample, capsys, 2, [])["status"] == "unavailable"
    assert _run(sample, capsys, 2, ["--detail-root", str(sample.root / "missing")])["reason"] == "p5_unavailable"
    sample.database.unlink()
    assert _run(sample, capsys, 2)["reason"] == "p5_unavailable"
    (sample.root / "data/sources/er-quest-tracker/data/sample.ts").unlink()
    assert _run(sample, capsys, 2)["reason"] == "sources_unavailable"
