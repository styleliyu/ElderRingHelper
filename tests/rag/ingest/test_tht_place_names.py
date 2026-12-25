from __future__ import annotations

import json
from pathlib import Path

import pytest

from elden_rag.domain.dataset import Publication, Release, ReleaseSpec
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, _make_source_ref
from elden_rag.ingest.tht_audit import DATASET_ID, MOD_VERSION, file_sha256
from elden_rag.ingest.tht_diff import REVIEWED_SAME_ENTITY_RENAMES, compare_tht_against_vanilla


_RID = "31001"
_ID = "er:place:" + _RID
_BUNDLE = "item_dlc02.msgbnd.dcx"
_FOLDER = "item_dlc02-msgbnd-dcx"


def _message(path: Path, name: str, *, duplicate: bool, conflict: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = f'<text id="{_RID}">{name}</text>'
    if duplicate:
        body += f'<text id="31002">{name}</text>'
    if conflict:
        body += f'<text id="{_RID}">冲突地名</text>'
    path.write_text(f"<fmg><entries>{body}</entries></fmg>", encoding="utf-8")


def _entity(writer: Writer, zh: str, en: str | None, refs: list[dict], *, mod: bool, fault: str) -> None:
    writer.entity({
        "entity_id": _ID, "entity_type": "location", "subcategory": "location",
        "game_id": "Place:0" if mod and fault == "other_game_id" else "Place:" + _RID,
        "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0, "description": None,
        "verification_status": "verified_source_record_identity" if mod else "verified_by_game_id",
        "name_zh": zh, "name_en": en, "name_zh_normalized": zh, "name_en_normalized": en,
        "source_refs_json": json.dumps(refs),
    })


def _compare(tmp_path: Path, fault: str = "", *, suffix: str = "东岸") -> tuple[dict, dict | None]:
    mod = tmp_path / "decoded/standard"
    folders = {"zhocn": tmp_path / "zhocn", "engus": tmp_path / "engus", "mod": mod / "msg/zhocn"}
    if fault == "english_override":
        (mod / "msg/engus").mkdir(parents=True)
    zh, en = "示例灯塔", "Example Lighthouse"
    title = "变更灯塔" if fault == "renamed" else zh
    files = {}
    for lang, parent in folders.items():
        name = {"zhocn": zh, "engus": en, "mod": title}[lang]
        layer = "_dlc01" if fault == "dlc" or (fault == "foreign_layer" and lang == "engus") else ""
        path = parent / _FOLDER / f"PlaceName{layer}.fmg.xml"
        _message(path, name, duplicate=fault != "unique_name", conflict=fault == "conflict" and lang == "engus")
        files[lang] = path
        (parent / _BUNDLE).write_bytes(lang.encode())
    if fault == "changed_caption":
        _message(files["mod"].with_name("PlaceCaption.fmg.xml"), "发生了变化", duplicate=False)
    (mod / "regulation.bin").write_bytes(b"synthetic")
    base = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    owner = Release(game="eldenring", dataset=DATASET_ID, release=THT_RELEASE_VERSION)
    checks, refs = [], []
    for lang, source in (("zhocn", "local_game_zh_text"), ("engus", "local_game_en_text")):
        sha = file_sha256(folders[lang] / _BUNDLE)
        checks.append({"check_id": f"msg_{lang}_item", "mod_sha256": sha, "repo_sha256": sha, "exact_match": True})
        refs.append({
            "kind": "fact", "source_id": source, "revision": "sha256:" + sha, "license": "test",
            "usage_restrictions": "local-only",
        })
    if fault == "unbound_english":
        refs[1]["revision"] = "sha256:" + "0" * 64
    if fault == "unlicensed_base":
        refs[1]["usage_restrictions"] = "denied"
    inventory = [{"file": files["mod"].name, "sha256": file_sha256(files["mod"])}]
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
        "active_files": [{"relative_path": "mod/msg/zhocn/" + _BUNDLE,
                          "sha256": file_sha256(folders["mod"] / _BUNDLE)}],
    }
    if fault == "unapproved":
        audit["status"] = "failed"
    if fault == "unlicensed":
        audit["mod"]["licensing"]["permitted_uses"] = []
    if fault == "other_release":
        audit["baseline"]["target_vanilla_release"]["release"] = "2.0"
    if fault == "randomizer":
        audit["randomizer_isolation"]["contaminated"] = True
    if fault == "active_english":
        audit["active_files"].append({"relative_path": "mod/msg/engus/" + _BUNDLE})
    if fault == "malformed_inventory":
        audit["active_files"].append({"relative_path": None})
    if fault == "other_package":
        (folders["engus"] / _BUNDLE).write_bytes(b"other release")
    if fault == "changed_inventory":
        inventory[0]["sha256"] = "0" * 64
    if fault != "missing_audit":
        (tmp_path / "audit-manifest.json").write_text(json.dumps(audit), encoding="utf-8")
    dlc = int(fault == "dlc")
    source = _make_source_ref(
        source_id=f"{DATASET_ID}:PlaceName:{_RID}:L{dlc}", path=files["mod"].relative_to(mod).as_posix(),
        revision="sha256:" + file_sha256(files["mod"]), table="PlaceName", record_id=_RID,
    )
    if fault == "different_row":
        source["record_ids"] = ["31002"]
    mod_refs = [source]
    if fault == "ambiguous_source":
        mod_refs.append({**source, "revision": "sha256:" + "0" * 64})
    with create_store(tmp_path / "test.sqlite3") as db:
        original = Writer(db, Publication(
            identity=base, scope="excerpt", languages=("zh-CN", "en"), label_en="Original",
            rag_sha256="0" * 64, detail_sha256="1" * 64,
        ))
        target = Writer(db, ReleaseSpec(
            identity=owner, baseline=base, scope="overlay", languages=("zh-CN", "zh-Hant"), label_en="Mod",
        ))
        _entity(original, f"{zh}（{suffix}）", "Other" if fault == "different_english" else en, refs,
                mod=False, fault=fault)
        _entity(target, title, "Local" if fault == "local_english" else None, mod_refs, mod=True, fault=fault)
        if fault == "duplicate_display":
            db.execute("INSERT INTO names VALUES(?,?,?,?,?,?)", (original.key, _ID, "display", "en", "Other", "other"))
        report = compare_tht_against_vanilla(
            base_writer=original, mod_writer=target, vanilla_param_dir=tmp_path / "vanilla-params",
            vanilla_zh_dir=folders["zhocn"], vanilla_en_dir=folders["engus"], mod_decoded_root=mod,
        )
        target.bind("2" * 64, "3" * 64)
        row = db.execute("""
            SELECT s.metadata FROM resolved_fields f
            JOIN evidence_sources e ON e.release=f.release AND e.bundle=f.inheritance_proof
            JOIN sources s ON s.release=e.release AND s.digest=e.source
            WHERE f.release=? AND f.entity=? AND json_extract(f.slot, '$.field')='name_en'
        """, (target.key, _ID)).fetchone()
        return report["entities"][_ID], json.loads(row[0]) if row else None


@pytest.mark.parametrize("suffix", ["东岸", "海岛·第3处", "Example Lighthouse"])
def test_approved_place_annotation_does_not_count_as_a_rename(tmp_path: Path, suffix: str):
    review, proof = _compare(tmp_path, suffix=suffix)
    assert review["mapping_status"] == "matched" and review["diff_status"] == "partial"
    assert review["inherited_name_en"] == "Example Lighthouse"
    assert not review["diff_items"]
    assert review["audit_only_diffs"][0]["field"] == "catalog_place_annotation"
    assert review["audit_only_diffs"][0]["vanilla_value"] == f"示例灯塔（{suffix}）"
    assert proof and proof["reviewed"] and proof["uses"] == ["local"]
    assert proof["source"] == "me3-vfs-engus-fallback-review"
    assert "PlaceName:31001:L0" in proof["locator"] and "sha256:" in proof["locator"]


def test_verified_dlc_layer_is_recorded_in_the_proof(tmp_path: Path):
    review, proof = _compare(tmp_path, "dlc")
    assert proof and "PlaceName:31001:L1" in proof["locator"]
    assert review["diff_status"] == "partial"


def test_place_name_does_not_hide_a_caption_change(tmp_path: Path):
    review, proof = _compare(tmp_path, "changed_caption")
    assert proof and review["diff_status"] == "modified"
    assert [item["field"] for item in review["diff_items"]] == ["description"]


def test_reviewed_rename_takes_precedence_over_place_annotation(tmp_path: Path, monkeypatch):
    monkeypatch.setitem(REVIEWED_SAME_ENTITY_RENAMES, _ID, "explicit rename")
    review, proof = _compare(tmp_path)
    assert not proof and review["diff_status"] == "modified"


@pytest.mark.parametrize("fault", [
    "renamed", "foreign_layer", "unapproved", "other_release", "unbound_english", "unique_name", "conflict",
    "local_english", "english_override", "active_english", "different_row", "other_game_id", "different_english",
    "unlicensed", "missing_audit", "other_package", "changed_inventory", "randomizer",
    "duplicate_display", "unlicensed_base", "malformed_inventory", "ambiguous_source",
])
def test_unproven_place_annotation_never_enables_inheritance(tmp_path: Path, fault: str):
    review, proof = _compare(tmp_path, fault)
    assert review["diff_status"] == "modified"
    assert review["diff_items"][0]["field"] == "name_zh"
    assert not review["inherited_name_en"] and not proof
