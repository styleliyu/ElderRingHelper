from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest

from elden_rag.ingest.image_mapping import manifest_sha256


_PREPARE = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts/prepare_catalog_images.py"))["prepare_base"]
_VERSION = "ei-1234567890abcdef"
_SKILL = "er:skill:701"
_ASH = "er:gem:901"


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _prepare(tmp_path: Path, monkeypatch, fault: str = ""):
    pair = tmp_path / "pair"
    _write(pair / "rag/current-manifest.json", {"active_build_id": "rag"})
    _write(pair / "detail/current-manifest.json", {
        "active_build_id": "detail", "rag_baseline": {"build_id": "rag"},
        "options": {"detail_game_version": "2.0" if fault == "wrong_version" else "1.17.1"},
    })
    params = tmp_path / "params/extracted"
    params.mkdir(parents=True)
    regulation = params.parent / "regulation.bin"
    regulation.write_bytes(b"example")
    table = params / "EquipParamGem.param.xml"
    sid = "701.5" if fault == "fractional_id" else "701"
    body = f'<row id="901" swordArtsParamId="{sid}" iconId="51"/>'
    if fault in {"multiple", "same_icon", "missing_second"}:
        icon = 51 if fault == "same_icon" else 52
        body += f'<row id="902" swordArtsParamId="701" iconId="{icon}"/>'
    if fault == "duplicate_id":
        body += '<row id="901" swordArtsParamId="702" iconId="51"/>'
    table.write_text(f"<param><fields/><rows>{body}</rows></param>", encoding="utf-8")
    revision = manifest_sha256(regulation)
    xml_digest = manifest_sha256(table)
    manifest = tmp_path / "detail-structured/source_manifest.json"
    if fault != "missing_manifest":
        _write(manifest, {
            "schema_version": 1, "scope": "structured_entry_detail_non_rag",
            "canonical_source": {"sha256": revision, "regulation_version_code": 11711000},
            "tables": [{"name": "EquipParamGem", "sha256": xml_digest}],
        })
    if fault == "stale_digest":
        table.write_bytes(table.read_bytes() + b" ")
    if fault == "other_snapshot":
        regulation.write_bytes(b"other")

    def entity(key: str, kind: str, game: str) -> dict:
        return {
            "entity_id": key, "entity_type": kind, "build_id": "detail", "game_id": game,
            "verification_status": "verified_by_game_id",
            "source_refs": [{"source_id": "local_regulation", "kind": "fact", "revision": "sha256:" + revision}],
        }

    source = tmp_path / "reviewed-images"

    def image(icon: int) -> dict:
        result = {}
        for role, side in (("thumbnail", "thumb"), ("detail", "detail")):
            path = f"{_VERSION}/{side}/{icon:05}.webp"
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            (source / path).write_bytes(b"synthetic")
            result[role] = {"url": "/media/entry-images/" + path, "width": 2, "height": 2}
        return result

    entries = {_ASH: image(50 if fault == "wrong_icon" else 51), "er:gem:902": image(52)}
    if fault == "unapproved":
        entries.pop(_ASH)
    if fault == "missing_second":
        entries.pop("er:gem:902")
    if fault == "split_assets":
        entries[_ASH]["detail"] = image(53)["detail"]
    if fault == "empty_asset":
        (source / _VERSION / "detail/00051.webp").write_bytes(b"")
    if fault == "variants":
        entries[_ASH]["alternatives"] = [{"label": "Alternate", **image(53)}]
    if fault == "existing":
        entries[_SKILL] = image(54)
    _write(source / "manifest.json", {"schema_version": 1, "rag_build_id": "prior",
        "asset_version": _VERSION, "detail_build_ids": ["previous"], "entries": entries})
    entities = {
        _SKILL: entity(_SKILL, "skill", "SwordArts:701"),
        _ASH: entity(_ASH, "ash_of_war", "Gem:901"),
        "er:gem:902": entity("er:gem:902", "ash_of_war", "Gem:902"),
    }
    if fault == "different_game_id":
        entities[_ASH]["game_id"] = "Gem:903"
    if fault == "other_build":
        entities[_SKILL]["build_id"] = "previous"
    if fault == "foreign_revision":
        entities[_SKILL]["source_refs"][0]["revision"] = "sha256:" + sha256(b"other").hexdigest()
    if fault == "no_revision":
        entities[_ASH]["source_refs"].clear()
    relations = [{"weapon_entity_id": f"weapon-{n}", "skill_entity_id": _SKILL,
                  "binding_kind": "built_in"} for n in range(2)]
    if fault == "no_weapon":
        relations.clear()
    if fault == "contradictory_relations":
        relations[0]["gem_entity_ids"] = [_ASH, "er:gem:902"]
    graph = entities, [_SKILL], {_ASH, "er:gem:902"}, relations, {}, {}
    monkeypatch.setitem(_PREPARE.__globals__, "_load_target_dataset_graph", lambda root: graph)
    store, _, audit = _PREPARE(pair, source, tmp_path / "result", params=params)
    assert _SKILL not in json.loads((source / "manifest.json").read_bytes())["entries"] or fault == "existing"
    return store.get(_SKILL, build_id="detail"), audit


@pytest.mark.parametrize("case", ["multiple_weapons", "no_weapon"])
def test_confirmed_direct_ash_resolves_a_skill_without_a_unique_weapon(tmp_path, monkeypatch, case):
    image, audit = _prepare(tmp_path, monkeypatch, case)
    assert image and image.detail.url.endswith("/detail/00051.webp")
    assert audit["counts"] == {"mapped_by_direct_ash": 1}
    assert audit["base_parameter_review"]["links"] == {_SKILL: _ASH}


@pytest.mark.parametrize("fault", [
    "multiple", "same_icon", "missing_second", "unapproved", "other_build", "split_assets",
    "wrong_icon", "foreign_revision", "no_revision", "different_game_id", "missing_manifest",
    "empty_asset", "variants",
])
def test_unproven_or_conflicting_ash_does_not_resolve_a_skill(tmp_path, monkeypatch, fault):
    image, audit = _prepare(tmp_path, monkeypatch, fault)
    assert image is None
    assert audit["counts"] == {"ambiguous_multiple_weapons": 1}
    assert not audit["base_parameter_review"]["links"]


def test_contradictory_ash_relations_keep_the_existing_block(tmp_path, monkeypatch):
    image, audit = _prepare(tmp_path, monkeypatch, "contradictory_relations")
    assert not image and audit["counts"] == {"ambiguous_multiple_ashes": 1}


@pytest.mark.parametrize("fault", ["duplicate_id", "stale_digest", "wrong_version", "other_snapshot", "fractional_id"])
def test_invalid_base_params_cannot_rebind_a_release(tmp_path, monkeypatch, fault):
    with pytest.raises(ValueError, match="base (parameter|gem)"):
        _prepare(tmp_path, monkeypatch, fault)
    assert not (tmp_path / "result/manifest.json").exists()


def test_primary_skill_image_keeps_priority(tmp_path, monkeypatch):
    image, audit = _prepare(tmp_path, monkeypatch, "existing")
    assert image and image.detail.url.endswith("/detail/00054.webp")
    assert not audit["base_parameter_review"]["links"]
