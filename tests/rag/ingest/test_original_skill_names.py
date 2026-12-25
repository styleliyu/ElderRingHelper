from __future__ import annotations

import json
from pathlib import Path
import runpy

import pytest

from elden_rag.domain.dataset import Publication, Release, ReleaseSpec
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, _make_source_ref
from elden_rag.ingest.tht_audit import DATASET_ID, MOD_VERSION, file_sha256
from elden_rag.ingest.tht_diff import REVIEWED_SAME_ENTITY_RENAMES, compare_tht_against_vanilla


_P0 = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts/build_p0_knowledge.py"))
_ID = "er:skill:777"
_FOLDER = "item_dlc02-msgbnd-dcx"
_BUNDLE = "item_dlc02.msgbnd.dcx"


def _messages(parent: Path, title: str | None, patch: str, *, conflict: bool = False) -> None:
    folder = parent / _FOLDER
    folder.mkdir(parents=True)
    (parent / _BUNDLE).write_bytes(parent.name.encode())
    for suffix, text in (("", title), ("_dlc01", None), ("_dlc02", patch)):
        rows = f'<text id="777">{text}</text>' if text is not None else ""
        if conflict and not suffix:
            rows += '<text id="777">Conflicting name</text>'
        (folder / f"ArtsName{suffix}.fmg.xml").write_text(
            f"<fmg><entries>{rows}</entries></fmg>", encoding="utf-8",
        )


def _inputs(tmp_path: Path, case: str) -> tuple[Path, Path, dict]:
    zh = tmp_path / "zhocn"
    en = tmp_path / "engus"
    _messages(zh, "示例技能", "真实改名" if case == "renamed" else "DLC dummy")
    patch = {"deleted": "", "dlc_title": "Updated Art", "error": "[ERROR]old"}.get(case, "DLC dummy")
    _messages(en, None if case == "missing" else "Example Art", patch, conflict=case == "conflict")
    sources = {
        key: {"kind": "fact", "revision": "sha256:" + file_sha256(path / _BUNDLE), "license": "test",
              "path": path.name, "usage_restrictions": "local-only"}
        for key, path in [("local_game_zh_text", zh), ("local_game_en_text", en), ("local_regulation", zh)]
    }
    if case == "unlicensed":
        sources["local_game_en_text"]["usage_restrictions"] = "denied"
    if case == "wrong_archive":
        sources["local_game_en_text"]["revision"] = "sha256:" + "0" * 64
    return zh, en, {"sources": sources, "captured_at": "2025-01-01", "game_version": "1.17.1"}


def _original(tmp_path: Path, monkeypatch, case: str):
    zh, en, config = _inputs(tmp_path, case)
    build = _P0["build_skills_and_bindings"]
    monkeypatch.setitem(build.__globals__, "ZH_FMG", zh / _FOLDER)
    monkeypatch.setitem(build.__globals__, "EN_FMG", en / _FOLDER)
    entities = [{"entity_id": "er:gem:4", "game_id": "Gem:4", "entity_type": "ash_of_war"}]
    sid = "888" if case == "foreign_reference" else "777"
    tables = {"EquipParamGem": {"4": {"swordArtsParamId": sid}}, "SwordArtsParam": {sid: {"textId": "777"}}}
    rows, _, _ = build(entities, tables, config)
    return rows


def test_p0_skill_uses_the_paired_original_stable_titles(tmp_path, monkeypatch):
    row, = _original(tmp_path, monkeypatch, "valid")
    assert (row["name_zh"], row["name_en"], row["is_dlc"]) == ("示例技能", "Example Art", False)
    assert {s["source_id"] for s in row["source_refs"]} == {
        "local_game_zh_text", "local_game_en_text", "local_regulation",
    }


def test_p0_skill_prefers_a_real_english_dlc_title(tmp_path, monkeypatch):
    row, = _original(tmp_path, monkeypatch, "dlc_title")
    assert row["name_en"] == "Updated Art"


@pytest.mark.parametrize("case", [
    "missing", "conflict", "deleted", "renamed", "unlicensed", "wrong_archive", "foreign_reference", "error",
])
def test_p0_does_not_resurrect_an_unverified_or_withdrawn_english_name(tmp_path, monkeypatch, case):
    rows = _original(tmp_path, monkeypatch, case)
    assert not any(row["name_en"] for row in rows)


def _compare(tmp_path: Path, case: str):
    zh, en, config = _inputs(tmp_path, case)
    mod = tmp_path / "decoded/standard"
    mod_zh = mod / "msg/zhocn"
    _messages(mod_zh, "示例技能", "DLC dummy")
    (mod / "regulation.bin").write_bytes(b"example")
    van_params = tmp_path / "vanilla-params"
    for root in (van_params, mod / "regulation-bin"):
        root.mkdir()
        value = "888" if root != van_params and case == "foreign_reference" else "777"
        (root / "SwordArtsParam.param.xml").write_text(
            '<param><fields><field name="textId" type="s32" defaultValue="0"/></fields>'
            f'<rows><row id="777" textId="{value}"/></rows></param>', encoding="utf-8",
        )
    base = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    owner = Release(game="eldenring", dataset=DATASET_ID, release=THT_RELEASE_VERSION)
    checks = []
    for lang in (zh, en):
        digest = file_sha256(lang / _BUNDLE)
        checks.append({"check_id": f"msg_{lang.name}_item", "mod_sha256": digest, "repo_sha256": digest,
                       "exact_match": True})
    inventory = [{"file": f.name, "sha256": file_sha256(f)} for f in (mod_zh / _FOLDER).glob("*.fmg.xml")]
    audit = {
        "schema_version": 1, "dataset_id": DATASET_ID, "status": "passed",
        "mod": {"version": MOD_VERSION, "mode": "standard", "licensing": {"permitted_uses": ["local"]}},
        "randomizer_isolation": {"contaminated": False},
        "standard_mode": {
            "languages_present_in_mod_msg": ["zhocn", "zhotw"], "active_regulation_matches_backup": True,
            "active_regulation_sha256": file_sha256(mod / "regulation.bin"),
            "active_regulation_matches_randomizer_backup": False,
        },
        "baseline": {"target_vanilla_release": base.model_dump(), "exact_match": True, "checks": checks},
        "extraction": {
            "standard_regulation_version": "11711000", "vanilla_regulation_version": "11711000",
            "msg_inventory": {"zhocn": {"item": inventory}},
        },
        "active_files": [{"relative_path": "mod/msg/zhocn/" + _BUNDLE, "sha256": file_sha256(mod_zh / _BUNDLE)}],
    }
    if case != "missing_audit":
        (tmp_path / "audit-manifest.json").write_text(json.dumps(audit), encoding="utf-8")
    if case == "english_override":
        (mod / "msg/engus").mkdir()
    base_refs = [dict(ref, source_id=key) for key, ref in config["sources"].items()]
    patch = en / _FOLDER / "ArtsName_dlc02.fmg.xml"
    base_refs.append({
        "source_id": "original-ui-en:ArtsName:777:2", "kind": "fact", "license": "test",
        "usage_restrictions": "local-only", "revision": "sha256:" + file_sha256(patch),
    })
    if case == "foreign_patch":
        base_refs[-1]["revision"] = "sha256:" + "0" * 64
    mod_refs = [
        _make_source_ref(source_id=f"{DATASET_ID}:{name}:777{layer}", path=path.relative_to(mod).as_posix(),
                         revision="sha256:" + file_sha256(path), table=name, record_id="777")
        for name, layer, path in (
            ("ArtsName", ":L0", mod_zh / _FOLDER / "ArtsName.fmg.xml"),
            ("SwordArtsParam", "", mod / "regulation-bin/SwordArtsParam.param.xml"),
        )
    ]
    if case == "foreign_record":
        mod_refs[0]["record_ids"] = ["111"]
    with create_store(tmp_path / "test.sqlite3") as db:
        original = Writer(db, Publication(
            identity=base, scope="excerpt", languages=("zh-CN", "en"), label_en="Original",
            rag_sha256="0" * 64, detail_sha256="1" * 64,
        ))
        target = Writer(db, ReleaseSpec(
            identity=owner, baseline=base, scope="overlay", languages=("zh-CN", "zh-Hant"), label_en="Mod",
        ))
        for writer, game, refs, name in (
            (original, "SwordArts:777", base_refs, "DLC dummy"), (target, "Arts:777", mod_refs, None),
        ):
            writer.entity({
                "entity_id": _ID, "entity_type": "skill", "subcategory": "skill", "game_id": game,
                "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0, "description": None,
                "verification_status": "verified_by_game_id", "name_zh": "示例技能", "name_en": name,
                "name_zh_normalized": "示例技能", "name_en_normalized": name, "source_refs_json": json.dumps(refs),
            })
        review = compare_tht_against_vanilla(
            base_writer=original, mod_writer=target, vanilla_param_dir=van_params, vanilla_zh_dir=zh,
            vanilla_en_dir=en, mod_decoded_root=mod,
        )
        target.bind("2" * 64, "3" * 64)
        row = db.execute("""
            SELECT state, value, inheritance_proof FROM resolved_fields
            WHERE release=? AND entity=? AND json_extract(slot, '$.field')='name_en'
        """, (target.key, _ID)).fetchone()
        return review["entities"][_ID], tuple(row)


def test_reviewed_stable_raw_english_replaces_inherited_dummy_only_in_resolved_fields(tmp_path):
    review, (state, value, proof) = _compare(tmp_path, "valid")
    assert review["inherited_name_en"] == "Example Art"
    assert proof and state == "known" and json.loads(value) == "Example Art"
    assert any(row["field"] == "catalog_english_placeholder" for row in review["audit_only_diffs"])


@pytest.mark.parametrize("case", [
    "missing", "conflict", "deleted", "renamed", "unlicensed", "wrong_archive", "foreign_reference",
    "error", "dlc_title", "missing_audit", "english_override", "foreign_patch", "foreign_record", "reviewed_rename",
])
def test_inheritance_never_promotes_technical_text_or_assumes_a_missing_translation(tmp_path, monkeypatch, case):
    if case == "reviewed_rename":
        monkeypatch.setitem(REVIEWED_SAME_ENTITY_RENAMES, _ID, "reviewed rename")
    review, fact = _compare(tmp_path, case)
    assert not review["inherited_name_en"] and fact == ("uncollected", None, None)
