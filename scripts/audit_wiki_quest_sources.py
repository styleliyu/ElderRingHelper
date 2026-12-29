"""Offline audit of the vanilla P5 quest guide fields. No release decisions or output files.

Run with --detail-root pointing to the directory containing current-manifest.json.
Exit 0 means the comparison completed, 1 means inconsistent inputs, 2 means unavailable.
Counts cover quest identity, stage-level provenance, five bilingual guide fields and
transition endpoints. Rewards, script facts, translation rights and public delivery
of license notices are outside this audit.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from elden_rag.domain.p0 import Questline, SourceRef
from elden_rag.evaluation.atlas_release import check_game_layer, read_object, regular
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.ingest.quest_skeletons import (
    _default_transition_values, _evidence, _quest_source_coverage, _quest_source_keys, _quest_stage_numbers,
    _source_ref, _source_text, _transition, _unique_refs, _unique_texts,
)
from elden_rag.ingest.quest_sources import normalized_text_sha256, validate_quest_source_manifest
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.quest_rewards import _payload, vanilla_rewards_available
from elden_rag.storage.repository import RepositoryVersionError
from elden_rag.storage.topic_quest_choices import _topic_source

_INPUTS = {
    "questpath_lang": ("data/sources/questpath-lang", "ER_QuestPath-Lang.LICENSE.txt"),
    "er_quest_tracker": ("data/sources/er-quest-tracker", "er-quest-tracker.LICENSE.txt"),
}
_LANGUAGES = {
    "en": ("questpath_lang_en", "lang/english.json"),
    "zh": ("questpath_lang_zh_cn", "lang/schinese.json"),
}
_FIELDS = {"title": "title", "recap": "recap", "next": "next", "hint": "hint", "warning": "warn"}


class Rejected(Exception):
    """Only constant reason codes may leave the audit."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise Rejected(reason)


def _check_paths(manifest: dict) -> None:
    # The shared validator opens every declared import. Restrict its inputs before calling it.
    imports = manifest["import_sources"]
    _require(imports.keys() == _INPUTS.keys()
             and set(manifest["reference_only_sources"]) == {"saveforge", "er_save_manager"}, "source_policy")
    for key, (folder, notice) in _INPUTS.items():
        spec = imports[key]
        license_info = spec["license"]
        _require(spec["import_policy"] == "allow_transformed_fields" and spec["authority"] == "guide"
                 and license_info["spdx"] == "MIT", "source_policy")
        _require(spec["local_path"] == folder and license_info["source_path"] == "LICENSE"
                 and license_info["snapshot_path"] == f"docs/licenses/questlines/{notice}", "source_path")
        directory = regular(ROOT / folder, directory=True)
        regular(directory / ".git", directory=True)
        regular(ROOT / license_info["snapshot_path"])
        paths = {entry["path"] for entry in spec["files"]}
        if key == "questpath_lang":
            _require(paths == {"LICENSE"} | {p for _, p in _LANGUAGES.values()}, "language_inventory")
            required = {"quest.id", "quest.name", "quest.character", "stage.id"}
            required.update("stage." + key for key in _FIELDS.values())
        else:
            modules = {e["path"] for e in spec["files"] if e["purpose"] == "base_game_guide"}
            _require(paths == modules | {"LICENSE", "types/index.ts", "data/index.ts"}
                     and len(modules) == spec["coverage"]["base_game_modules"]
                     and all(re.fullmatch(r"data/[A-Za-z0-9_-]+\.ts", name) for name in modules),
                     "tracker_inventory")
            required = {"step.id", "step.zone"}
        _require(required.issubset(spec["field_permissions"]["allow"]), "field_policy")
        for name in paths:
            regular(directory / name)


def _blob_sha256(directory: Path, revision: str, name: str) -> str:
    # Git must never fetch missing objects from a partial clone.
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(directory), "cat-file", "blob", f"{revision}:{name}"],
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_TERMINAL_PROMPT": "0"},
        stdin=subprocess.DEVNULL, capture_output=True, check=True,
    )
    return hashlib.sha256(result.stdout.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest()


def _inputs(counts: Counter) -> tuple[dict, dict, dict]:
    path = regular(ROOT / "config/quest_sources.json")
    manifest = read_object(path)
    _check_paths(manifest)
    result = validate_quest_source_manifest(path, repository_root=ROOT, check_source_files=True, check_git=True)
    if not result.ok:
        codes = {issue.code for issue in result.issues}
        if codes & {"missing_file", "source_unavailable", "git_unavailable"}:
            raise FileNotFoundError
        raise Rejected("source_" + sorted(codes)[0])
    imports = manifest["import_sources"]
    for spec in imports.values():
        license_info = spec["license"]
        notice = (ROOT / license_info["snapshot_path"]).read_text(encoding="utf-8")
        _require(bool(license_info["attribution"].strip())
                 and license_info["attribution"] in notice.splitlines()
                 and license_info["source_sha256"] == license_info["snapshot_sha256"], "notice_mismatch")
        for entry in spec["files"]:
            actual = _blob_sha256(ROOT / spec["local_path"], spec["revision"], entry["path"])
            _require(actual == entry["sha256"], "committed_file_mismatch")
            counts["inventory_files"] += 1
        counts["notice_snapshots"] += 1
    counts.update(import_sources=result.imported_sources, verified_files=result.verified_files)
    qp = imports["questpath_lang"]
    texts = {lang: read_object(ROOT / qp["local_path"] / name) for lang, (_, name) in _LANGUAGES.items()}
    config = read_object(regular(ROOT / "config/quest_full.json"))
    _require(config["schema_version"] == 1 and config["mode"] == "full", "mapping_mode")
    for lang, other in (("en", "zh"), ("zh", "en")):
        coverage = _quest_source_coverage(texts[lang], texts[other])
        _require(coverage == config["expected_source_coverage"]
                 and all(qp["coverage"][k] == v for k, v in coverage.items()), "source_coverage")
    return manifest, config, texts


def _registered(repo: DetailReadOnlyRepository, manifest: dict, config: dict) -> dict[str, SourceRef]:
    imports, date = manifest["import_sources"], manifest["captured_at"]
    expected = {lang: _source_ref(key, imports["questpath_lang"], path, date)
                for lang, (key, path) in _LANGUAGES.items()}
    tracker = imports["er_quest_tracker"]
    modules = {e["path"] for e in tracker["files"] if e["purpose"] == "base_game_guide"}
    for line in config["questlines"]:
        if supplement := line.get("tracker_supplement"):
            name = supplement["file"]
            _require(line["scope"] == "base_game" and name in modules, "tracker_mapping")
            expected[name] = _source_ref("er_quest_tracker", tracker, name, date)
    rows = repo._ro_conn().execute("""
        SELECT source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM sources WHERE build_id=? AND dataset IS NULL
          AND source_id IN ('questpath_lang_en','questpath_lang_zh_cn','er_quest_tracker','p9_full_mapping')
    """, (repo.build_id,))
    registered = [SourceRef.model_validate(dict(row)) for row in rows]
    mappings = [ref for ref in registered if ref.source_id == "p9_full_mapping"]
    _require(len(mappings) == 1, "mapping_registration")
    mapping = mappings[0]
    expected["mapping"] = mapping
    _require(mapping.kind == "fact" and mapping.captured_at.isoformat() == date
             and mapping.path == "config/quest_full.json"
             and mapping.revision == "sha256:" + normalized_text_sha256(ROOT / mapping.path), "mapping_digest")
    _require(len(registered) == len(expected) and set(registered) == set(expected.values())
             and all(_topic_source(ref) for ref in registered), "source_registration")
    return expected


def _lines(repo: DetailReadOnlyRepository, config: dict, texts: dict, refs: dict) -> dict:
    lines = {f"er:quest:{q['slug']}": q for q in config["questlines"]}
    keys = {q["source_key"] for q in lines.values()}
    _require(bool(lines) and len(keys) == len(lines) == len(config["questlines"])
             and keys == set(_quest_source_keys(texts["en"], texts["zh"]))
             and Counter(q["scope"] for q in lines.values()) == config["expected_scope_counts"], "quest_inventory")
    seen = set()
    for row in repo._ro_conn().execute("SELECT * FROM questlines WHERE build_id=?", (repo.build_id,)):
        quest = Questline.model_validate(_payload(repo._decode_row("questlines", row)))
        _require(quest.quest_id in lines and quest.quest_id not in seen, "quest_identity")
        seen.add(quest.quest_id)
        line = lines[quest.quest_id]
        key = line["source_key"]
        names = _unique_texts(_source_text(texts[lang][key + ".character"]) for lang in ("zh", "en"))
        _require(quest.scope == line["scope"] and quest.character_names == names
                 and quest.character_entity_ids == tuple(line["character_entity_ids"])
                 and quest.source_refs == _unique_refs((refs["en"], refs["zh"], refs["mapping"])), "quest_mapping")
        evidence = {item.field_path: item for item in quest.field_evidence}
        for lang in _LANGUAGES:
            field = "name_" + lang
            _require(getattr(quest, field) == _source_text(texts[lang][key + ".name"])
                     and evidence[field].level == "guide" and evidence[field].source_refs == (refs[lang],),
                     "quest_name")
    _require(seen == lines.keys(), "quest_coverage")
    return lines


def _stage_index(repo: DetailReadOnlyRepository, lines: dict, texts: dict, counts: Counter) -> tuple[dict, set]:
    expected = {}
    for qid, line in lines.items():
        numbers = _quest_stage_numbers(texts["en"], line["source_key"])
        _require(numbers == _quest_stage_numbers(texts["zh"], line["source_key"]), "stage_keys")
        for order, number in enumerate(numbers, 1):
            expected[f"{qid}:stage:s{number}"] = (qid, order, number)
    seen, local = set(), set()
    rows = repo._ro_conn().execute("""
        SELECT stage_id,quest_id,display_order,visibility,script_verification_status
        FROM quest_stages WHERE build_id=?
    """, (repo.build_id,))
    for sid, qid, order, visibility, verification in rows:
        _require(sid in expected and sid not in seen and expected[sid][:2] == (qid, order), "stage_identity")
        _require(visibility in ("local_only", "public_only"), "stage_visibility")
        _require(verification == "unverified", "script_boundary")
        seen.add(sid)
        if visibility == "local_only":
            local.add(sid)
    _require(seen == expected.keys(), "stage_coverage")
    counts.update(questlines=len(lines), quest_stages=len(seen), public_only=len(seen - local),
                  local_only=len(local), unverified_stages=len(seen))
    return expected, local


def _check_stage_sources(row: sqlite3.Row, line: dict, number: int, refs: dict) -> str:
    supplement = line.get("tracker_supplement", {})
    expected = [refs["en"], refs["zh"], refs["mapping"]]
    if (number in supplement.get("stage_location_map", {}).values()
            or number in supplement.get("reward_stage_by_name", {}).values()):
        expected.append(refs[supplement["file"]])
    sources = json.loads(row["source_refs_json"])
    _require(sources == [ref.model_dump(mode="json") for ref in _unique_refs(expected)], "stage_sources")
    if any(ref["source_id"] == "er_quest_tracker" for ref in sources):
        return "questpath_with_tracker"
    return "questpath_only"


def _compare_fields(repo: DetailReadOnlyRepository, lines: dict, texts: dict, refs: dict,
                    stages: dict, counts: Counter) -> dict:
    # Never select local-only bodies or infer reward provenance from a stage's source list.
    rows = repo._ro_conn().execute("""
        SELECT stage_id,title_zh,title_en,recap_zh,recap_en,next_zh,next_en,hint_zh,hint_en,
               warning_zh,warning_en,field_evidence_json,source_refs_json
        FROM quest_stages WHERE build_id=? AND visibility='public_only'
    """, (repo.build_id,))
    pairs = dict.fromkeys(_FIELDS, 0)
    categories = Counter()
    for row in rows:
        qid, _, number = stages[row["stage_id"]]
        line = lines[qid]
        categories[_check_stage_sources(row, line, number, refs)] += 1
        items = json.loads(row["field_evidence_json"])
        evidence = {e["field_path"]: e for e in items}
        token = f"{line['slug']}.s{number}"
        _require(len(items) == len(evidence)
                 and evidence.get("display_order") == _evidence(
                     token + ".display-order", "display_order", "reviewed_derivation", (refs["en"], refs["mapping"]))
                 and evidence.get("script_verification_status") == _evidence(
                     token + ".script-status", "script_verification_status", "unknown"), "field_evidence")
        for field, suffix in _FIELDS.items():
            source_key = f"{line['source_key']}.s{number}.{suffix}"
            present = 0
            for lang in _LANGUAGES:
                key = f"{field}_{lang}"
                value = texts[lang].get(source_key)
                _require((value is None or isinstance(value, str)) and row[key] == _source_text(value), "field_text")
                if row[key] is None:
                    _require(key not in evidence, "field_evidence")
                    continue
                expected = _evidence(f"{token}.{field}-{lang}", key, "guide", (refs[lang],))
                _require(evidence.get(key) == expected, "field_evidence")
                present += 1
            _require(present in (0, len(_LANGUAGES)), "unpaired_field")
            pairs[field] += int(present > 0)
    _require(categories.total() == counts["public_only"], "stage_coverage")
    counts.update(questpath_only=categories["questpath_only"],
                  questpath_with_tracker=categories["questpath_with_tracker"], bilingual_pairs=sum(pairs.values()))
    return pairs


def _transitions(repo: DetailReadOnlyRepository, lines: dict, texts: dict, refs: dict,
                 stages: dict, local: set, counts: Counter) -> None:
    expected = {}
    for qid, line in lines.items():
        values = line.get("transitions")
        if values is None:
            values = _default_transition_values(_quest_stage_numbers(texts["en"], line["source_key"]))
        _require(bool(values), "empty_transitions")
        for index, value in enumerate(values, 1):
            edge = _transition(slug=line["slug"], index=index, value=value,
                               default_sources=_unique_refs((refs["en"], refs["mapping"])))
            expected[edge.transition_id] = (qid, edge.from_stage_id, edge.to_stage_id, edge.transition_type)
    public = touching = 0
    rows = repo._ro_conn().execute("""
        SELECT transition_id,quest_id,from_stage_id,to_stage_id,transition_type,visibility
        FROM quest_transitions WHERE build_id=?
    """, (repo.build_id,))
    for tid, qid, start, end, kind, visibility in rows:
        _require(expected.pop(tid, None) == (qid, start, end, kind) and start in stages
                 and (end is None or end in stages), "transition_binding")
        _require(visibility in ("local_only", "public_only"), "transition_visibility")
        counts["quest_transitions"] += 1
        if visibility == "public_only":
            public += 1
            touching += int(start in local or end in local)
    _require(not expected, "transition_coverage")
    counts.update(public_only_transitions=public, public_transitions_touching_local=touching)


def _compare(detail: Path, counts: Counter, manifest: dict, config: dict, texts: dict) -> dict:
    pins = expectations("player-v5")["eldenring"]
    try:
        check_game_layer(detail, pins["detail"], None)
    except ValueError:
        raise Rejected("p5_release_mismatch") from None
    with DetailReadOnlyRepository.open_current(detail) as repo:
        _require(vanilla_rewards_available(repo)
                 and [repo.build_id, repo.manifest["database_sha256"]] == pins["detail"], "p5_identity")
        record, = repo._ro_conn().execute(
            "SELECT manifest_json FROM build_manifest WHERE build_id=?", (repo.build_id,)
        ).fetchone()
        build = json.loads(record)
        baseline = build["rag_baseline"]
        quests = build["quest_input_manifest"]
        _require(build["build_id"] == repo.build_id and build["options"] == repo.manifest["options"]
                 and baseline == repo.manifest["rag_baseline"]
                 and [baseline["build_id"], baseline["database_sha256"]] == pins["rag"]
                 and quests["enabled"] is True, "p5_binding")
        refs = _registered(repo, manifest, config)
        lines = _lines(repo, config, texts, refs)
        stages, local = _stage_index(repo, lines, texts, counts)
        pairs = _compare_fields(repo, lines, texts, refs, stages, counts)
        _transitions(repo, lines, texts, refs, stages, local, counts)
        _require(all(quests["counts"][key] == counts[key]
                     for key in ("questlines", "quest_stages", "quest_transitions")), "p5_coverage")
        return pairs


def audit(detail_root: Path | None) -> dict:
    outcome = {"authorization": "not_assessed", "scope": "quest_guide_fields"}
    if detail_root is None:
        return dict(outcome, status="unavailable", reason="detail_root_required")
    counts = Counter()
    phase = "sources"
    try:
        manifest, config, texts = _inputs(counts)
        phase = "p5"
        detail = regular(Path(os.path.abspath(detail_root)), directory=True)
        pairs = _compare(detail, counts, manifest, config, texts)
    except Rejected as exc:
        return dict(outcome, status="rejected", reason=str(exc))
    except RepositoryVersionError:
        return dict(outcome, status="rejected", reason="p5_database_verification")
    except (OSError, subprocess.CalledProcessError):
        return dict(outcome, status="unavailable", reason=phase + "_unavailable")
    except (ValueError, RuntimeError, TypeError, LookupError, AttributeError, sqlite3.Error, OverflowError):
        return dict(outcome, status="rejected", reason=phase + "_invalid")
    return dict(outcome, status="complete", counts=dict(counts), pairs_by_field=pairs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="audit_wiki_quest_sources.py", description=__doc__,
                                     allow_abbrev=False, exit_on_error=False)
    parser.add_argument("--detail-root", type=Path, help="Local vanilla P5 directory")
    try:
        args, unknown = parser.parse_known_args(argv)
        report = audit(None if unknown else args.detail_root)
    except argparse.ArgumentError:
        report = audit(None)
    print(json.dumps(report, sort_keys=True))
    return {"complete": 0, "rejected": 1, "unavailable": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
