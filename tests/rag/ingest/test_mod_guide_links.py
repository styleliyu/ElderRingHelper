"""Reviewed editorial links remain distinct from game parameter relations."""

from argparse import Namespace
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from elden_rag.domain.guide import GUIDE_LINK_KINDS, guide_link_types
from elden_rag.evaluation.build.mod_guide import build_guide, check_guide
from elden_rag.ingest.knowledge import create_store, release_id
from elden_rag.ingest.mod_guide import load_guide
from elden_rag.ingest.mod_guide_store import guide_link_rows, import_guide
from elden_rag.storage.snapshot_writer import write_snapshot_pair
from scripts.prepare_mod_guide import _run
from test_mod_guide import _save


def _entries():
    for slug, kind, zh, en, summary_zh, summary_en in (
        ("mace", "weapon", "试验锤", "Trial Mace", "试验锤自带鸣响。", "The mace starts with Chime."),
        ("shield", "shield", "试验盾", "Trial Shield", "试验盾不重。", "The trial shield is light."),
        ("chime", "skill", "鸣响", "Chime", "鸣响是试验盾的固定战技。", "Chime is fixed to the shield."),
        ("mist", "ash_of_war", "雾", "Mist", "敲钟后试验锤可用雾。", "After ringing the bell the mace can use Mist."),
        ("tower", "location", "钟楼", "Tower", "在钟楼寻找试验锤。", "Look for the mace in the tower."),
    ):
        yield dict(slug=slug, kind=kind, zh=zh, en=en, aliases=[], summary_zh=summary_zh, summary_en=summary_en,
                   sources=[dict(url=f"https://docs.example.org/{slug}", locator="Guide", revision="r3")])


def _link(**changes):
    row = dict(from_slug="mace", to_slug="chime", kind="default_skill", reviewed=True,
               evidence_slug="mace", evidence_zh="试验锤自带鸣响", evidence_en="mace starts with Chime")
    return {**row, **changes}


def _links():
    return [
        _link(),
        _link(from_slug="shield", kind="fixed_skill", evidence_slug="chime", evidence_zh="试验盾的固定战技",
              evidence_en="Chime is fixed to the shield"),
        _link(to_slug="mist", kind="compatible_ash", evidence_slug="mist", evidence_zh="试验锤可用雾",
              evidence_en="the mace can use Mist", qualifier_zh="敲钟后", qualifier_en="After ringing the bell"),
        _link(from_slug="tower", to_slug="mace", kind="related", evidence_slug="tower",
              evidence_zh="钟楼寻找试验锤", evidence_en="Look for the mace in the tower",
              qualifier_zh=None, qualifier_en=None),
    ]


def _source(folder: Path, links=None, **options):
    links = _links() if links is None else links
    raw = b"".join(json.dumps(link, ensure_ascii=False).encode() + b"\n" for link in links)
    _save(folder, list(_entries()), links_sha256=sha256(raw).hexdigest(), **options)
    (folder / "links.jsonl").write_bytes(raw)
    return folder


def test_links_are_bound_to_both_projections_and_the_standard_store(tmp_path):
    source = _source(tmp_path / "source")
    guide = load_guide(source)
    output = tmp_path / "output"
    report = build_guide(source, output)
    package = check_guide(output, source)
    assert report["transfer_sha256"] == guide.digest == sha256((source / "manifest.json").read_bytes()).hexdigest()
    assert report["links_sha256"] == sha256((source / "links.jsonl").read_bytes()).hexdigest()
    assert report["links"] == 4 and report["link_kinds"] == {kind: 1 for kind in GUIDE_LINK_KINDS}
    expected = guide_link_rows(guide)
    assert expected[0][:4] == ("er:weapon:tidal-guide-mace", "er:skill:tidal-guide-chime",
                               "default_skill", "er:weapon:tidal-guide-mace")
    assert expected[0][-2:] == (None, None)
    assert expected[2][-2:] == ("敲钟后", "After ringing the bell")
    for layer in ("standard", "rag", "detail"):
        standard = layer == "standard"
        key = release_id(package.publication.identity) if standard else report[layer + "_build_id"]
        path = output / "standard.sqlite3" if standard else output / layer / key / "knowledge.sqlite3"
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert set(db.execute("SELECT * FROM guide_links")) == {(key, *row) for row in expected}
            indexes = {row[1] for row in db.execute("PRAGMA index_list(guide_links)")}
            assert "guide_links_by_target" in indexes
            if standard:
                assert db.execute("SELECT count(*) FROM configurations").fetchone() == (0,)
                proof, = db.execute("""
                    SELECT s.metadata FROM guide_links l
                    JOIN entities e ON e.release=l.release AND e.id=l.evidence_id
                    JOIN evidence_sources es ON es.release=e.release AND es.bundle=e.proof
                    JOIN sources s ON s.release=es.release AND s.digest=es.source
                    WHERE l.kind='fixed_skill'
                """).fetchone()
                assert json.loads(proof)["source"] == "https://docs.example.org/chime"
                continue
            assert db.execute("SELECT count(*) FROM stats").fetchone() == (0,)
            if layer == "detail":
                assert db.execute("SELECT count(*) FROM weapon_skill_relations").fetchone() == (0,)
            manifest = json.loads(db.execute("SELECT manifest_json FROM build_manifest").fetchone()[0])
            assert manifest["bindings"]["links_sha256"] == report["links_sha256"]
            ref, = db.execute("""
                SELECT e.source_refs_json FROM guide_links l
                JOIN entities e ON e.build_id=l.build_id AND e.entity_id=l.evidence_id
                WHERE l.kind='fixed_skill'
            """).fetchone()
            assert json.loads(ref)[0]["url"] == "https://docs.example.org/chime"


def test_original_no_link_guide_remains_byte_identical_to_the_v1_projection(tmp_path):
    source = _save(tmp_path / "source", list(_entries()))
    output = tmp_path / "output"
    guide = load_guide(source)
    report = build_guide(source, output)
    check_guide(output, source)
    assert not guide.links and not {"links", "links_sha256", "link_kinds"}.intersection(report)
    with create_store(tmp_path / "original.sqlite3") as db:
        writer, snapshot, _ = import_guide(db, guide)
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='guide_links'").fetchone()
        assert "guide_links" not in snapshot and "links_sha256" not in snapshot
        pair = write_snapshot_pair(
            tmp_path / "legacy", snapshot=snapshot, dataset_id=guide.manifest.dataset,
            release_version=guide.manifest.edition, data_version=f"sha256:{guide.digest}",
            category_label=guide.manifest.label, chunk_version="mod-guide-v1", bindings={"transfer_sha256": guide.digest},
        )
        writer.bind(pair[0]["database_sha256"], pair[1]["database_sha256"])
    assert (tmp_path / "original.sqlite3").read_bytes() == (output / "standard.sqlite3").read_bytes()
    for layer in ("rag", "detail"):
        for relative in ("current-manifest.json", report[layer + "_build_id"] + "/knowledge.sqlite3"):
            assert (output / layer / relative).read_bytes() == (tmp_path / "legacy" / layer / relative).read_bytes()


@pytest.mark.parametrize("changes", [
    {"reviewed": False}, {"reviewed": 1}, {"reviewed": "true"}, {"reviewed": None},
    {"from_slug": "other-guide-mace"}, {"to_slug": "er:skill:other-guide-chime"}, {"to_slug": "mace"},
    {"kind": "unknown"}, {"kind": "compatible_ash"}, {"kind": "fixed_skill", "to_slug": "mist"},
    {"from_slug": "tower", "evidence_slug": "chime"}, {"to_slug": "shield"}, {"evidence_slug": "tower"},
    {"evidence_zh": "试验盾的固定战技"}, {"evidence_en": "Chime is fixed to the shield"},
    {"evidence_en": "Mace starts with Chime"}, {"evidence_en": ""}, {"evidence_zh": " 试验锤自带鸣响"},
    {"qualifier_zh": "战前"}, {"qualifier_en": "Before battle"},
    {"qualifier_en": "unknown", "qualifier_zh": "敲钟后"}, {"qualifier_zh": "", "qualifier_en": ""},
    {"dataset": "other-guide"}, {"game_id": 1},
])
def test_unreviewed_conflicting_or_misquoted_links_are_rejected_before_build(tmp_path, changes):
    source = _source(tmp_path / "source", [_link(**changes)])
    with pytest.raises(ValueError, match="links:1"):
        build_guide(source, tmp_path / "output")
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("links", [[], [_link(), _link(evidence_en="starts with Chime")]])
def test_empty_or_duplicate_links_are_not_accepted(tmp_path, links):
    with pytest.raises(ValueError, match="empty|duplicate"):
        load_guide(_source(tmp_path / "source", links))


def test_reference_types_are_explicit_and_unknown_relations_never_pass():
    assert guide_link_types("related", "npc", "boss")
    assert not guide_link_types("related", "other-library", "boss")
    assert not guide_link_types("unknown", "weapon", "skill")
    assert guide_link_types("compatible_ash", "shield", "ash_of_war")
    assert not guide_link_types("compatible_ash", "skill", "weapon")


def test_missing_unbound_and_changed_files_are_rejected(tmp_path):
    source = _source(tmp_path / "source")
    path = source / "links.jsonl"
    payload = path.read_bytes()
    path.write_bytes(payload + b" ")
    with pytest.raises(ValueError, match="digest"):
        load_guide(source)
    path.unlink()
    with pytest.raises(ValueError, match="missing"):
        load_guide(source)
    old = _save(tmp_path / "old", list(_entries()))
    (old / "links.jsonl").write_bytes(payload)
    with pytest.raises(ValueError, match="digest"):
        load_guide(old)


def test_inspect_exposes_link_scope_without_reprinting_the_review(tmp_path):
    source = _source(tmp_path / "source")
    schema = _run(Namespace(command="schema"))
    assert "links_sha256" in schema["manifest"]["properties"]
    assert set(schema["link"]["properties"]["kind"]["enum"]) == set(GUIDE_LINK_KINDS)
    metadata = _run(Namespace(command="inspect", source=source))
    guide = load_guide(source)
    assert metadata["links"] == len(guide.links)
    assert metadata["links_sha256"] == guide.manifest.links_sha256
    assert "mace starts with Chime" not in json.dumps(metadata)
    with pytest.raises(ValueError, match="digest"):
        replace(guide, links=())


def test_duplicate_json_fields_cannot_override_review_even_with_a_matching_digest(tmp_path):
    source = _source(tmp_path / "source")
    payload = b'{"reviewed":false,' + json.dumps(_link()).encode()[1:] + b"\n"
    manifest = json.loads((source / "manifest.json").read_bytes())
    manifest["links_sha256"] = sha256(payload).hexdigest()
    (source / "links.jsonl").write_bytes(payload)
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    with pytest.raises(ValueError, match="duplicate JSON key"):
        load_guide(source)


def test_review_rejects_missing_link_summary_even_if_databases_are_unchanged(tmp_path):
    source, output = _source(tmp_path / "source"), tmp_path / "output"
    report = build_guide(source, output)
    del report["links_sha256"]
    (output / "report.json").write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(ValueError, match="link summary"):
        check_guide(output, source)


def test_new_link_review_changes_both_builds_and_invalidates_previous_approval(tmp_path):
    source = _source(tmp_path / "first", purpose="release")
    first = build_guide(source, tmp_path / "a")
    previous = check_guide(tmp_path / "a", source)
    links = _links()
    links[2]["qualifier_zh"] = "在钟声响起之后"
    changed = _source(tmp_path / "second", links, purpose="release")
    second = build_guide(changed, tmp_path / "b")
    for key in ("transfer_sha256", "links_sha256", "rag_build_id", "detail_build_id"):
        assert first[key] != second[key]
    with pytest.raises(ValueError, match="review"):
        check_guide(tmp_path / "a", changed)
    with pytest.raises(ValueError, match="approval"):
        check_guide(tmp_path / "b", changed, approval=previous.report_sha256)


@pytest.mark.parametrize("tamper", ["DROP TABLE guide_links", "DELETE FROM guide_links WHERE kind='related'"])
def test_rewriting_inventory_does_not_hide_missing_standard_links(tmp_path, tamper):
    source, output = _source(tmp_path / "source"), tmp_path / "output"
    report = build_guide(source, output)
    database = output / "standard.sqlite3"
    with closing(sqlite3.connect(database)) as db, db:
        db.execute(tamper)
    report["files"]["standard.sqlite3"] = sha256(database.read_bytes()).hexdigest()
    (output / "report.json").write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(ValueError, match="standard:"):
        check_guide(output, source)
