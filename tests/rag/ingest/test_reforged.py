from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.build.reforged import build_reforged
from elden_rag.ingest.reforged import load_transfer


BASE = Publication.model_validate(dict(
    identity=dict(game="eldenring", dataset="eldenring", release="fixture-base"),
    scope="excerpt", languages=["en"], label_en="Base", rag_sha256="1" * 64, detail_sha256="2" * 64))
MOD = dict(game="eldenring", dataset="reforged", release="fixture-v1")
WEIGHT = dict(field="weight", form="base", affinity="plain", level=0, context="shared", unit="weight")


def _extract():
    def source(category, base=False):
        return dict(category=category, owner=BASE.identity.model_dump() if base else MOD.copy(),
                    revision="transfer-1", sha256="3" * 64, license="fixture",
                    uses=["local", "display"], reviewed=True, grant="local-decision-17", captured_at="2026-01-01")

    def entity(number, base=False):
        return dict(side="base" if base else "target", entity_id=f"er:weapon:{number}",
                    kind="weapon", subtype="staff", game_id=str(number), form="base", dlc=False,
                    source="base-meta" if base else "metadata",
                    names={"en": {"text": f"Mistbridge Staff {number}", "source": "base-text" if base else "text"}})

    manifest = dict(format="reforged-transfer-v1", purpose="evaluation", baseline=BASE.model_dump(),
                    release=dict(identity=MOD.copy(), scope="overlay", baseline=BASE.identity.model_dump(),
                                 languages=["zh-CN", "en"], label_en="Reforged Fixture"),
                    coverage="coverage", sources={
                        name: source(name) for name in ("coverage", "metadata", "text", "translation",
                                                         "mapping", "parameter", "route")})
    manifest["sources"].update({"base-meta": source("metadata", True), "base-text": source("text", True),
                                "base-stats": source("parameter", True)})
    original = entity(10, True)
    original["facts"] = [dict(source="base-stats", slot=WEIGHT, state="known", value=0)]
    target = entity(30)
    target["names"]["zh-CN"] = dict(text="雾桥试验杖", source="translation")
    target["description"] = dict(text="雾港工坊的测试样品。", source="translation")
    target["decision"] = dict(status="matched", original=original["entity_id"], source="mapping")
    target["inherit"] = [dict(slot=WEIGHT, source="mapping")]
    target["routes"] = [dict(id="route-1", method="pickup", location="雾港", source="route")]
    removed = dict(entity(11), decision=dict(status="removed", original="er:weapon:11", source="mapping"))
    recycled = entity(10)
    recycled["names"]["en"]["text"] = "Unrelated hammer"
    return manifest, [original, entity(11, True), target, removed, recycled]


def _save(folder: Path, manifest, records):
    folder.mkdir(exist_ok=True)
    data = "".join(json.dumps(row) + "\n" for row in records).encode()
    manifest["records_sha256"] = sha256(data).hexdigest()
    (folder / "records.jsonl").write_bytes(data)
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    return folder


def test_bound_snapshot_keeps_only_reviewed_inheritance_and_excludes_tombstones(tmp_path):
    source = _save(tmp_path / "transfer", *_extract())
    out = tmp_path / "out"
    report = build_reforged(source, out, base=BASE)
    assert report["decisions"] == {"matched": 1, "removed": 1, "unknown": 1}
    assert report["inherited"] == 1 and report["routes"] == 1
    pub = Publication.model_validate_json((out / "publication.json").read_bytes())
    assert pub.identity.dataset == "reforged" and pub.baseline == BASE.identity
    with closing(sqlite3.connect(out / "standard.sqlite3")) as db:
        row = db.execute("SELECT rag_hash,detail_hash FROM releases WHERE dataset='reforged'").fetchone()
        assert row == (pub.rag_sha256, pub.detail_sha256)
        assert db.execute("SELECT comparison FROM field_comparisons").fetchone()[0] == "inherited"
        assert not db.execute("SELECT 1 FROM correspondences WHERE target='er:weapon:10'").fetchone()
    for part in ("rag", "detail"):
        pointer = json.loads((out / part / "current-manifest.json").read_bytes())
        path = out / part / pointer["database_path"]
        assert sha256(path.read_bytes()).hexdigest() == getattr(pub, f"{part}_sha256")
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT count(*) FROM entities").fetchone()[0] == 2
            assert db.execute("SELECT entity_id,weight FROM stats").fetchall() == [("er:weapon:30", 0.0)]
            assert db.execute("SELECT location FROM acquisitions").fetchone()[0] == "雾港"
            assert not db.execute("SELECT 1 FROM sources WHERE dataset != 'reforged'").fetchone()
            for text, refs in db.execute("SELECT text,sources_json FROM chunks"):
                assert "local-decision-17" not in refs and "base-stats" not in refs
                assert "Staff 11" not in text
    assert not (out / "registry.json").exists()
    with pytest.raises(FileExistsError):
        build_reforged(source, out, base=BASE)


@pytest.mark.parametrize("scope", ["snapshot", "excerpt"])
def test_no_implicit_inheritance_or_unknown_as_new(tmp_path, scope):
    meta, rows = _extract()
    meta["release"]["scope"] = scope
    rows[2].pop("inherit")
    rows[2]["facts"] = [dict(slot=WEIGHT, source="parameter", state="uncollected")]
    source = _save(tmp_path / "in", meta, rows)
    report = build_reforged(source, tmp_path / "new", base=BASE)
    assert report["inherited"] == 0 and report["decisions"].get("new", 0) == 0
    with closing(sqlite3.connect(tmp_path / "new/standard.sqlite3")) as db:
        assert db.execute("SELECT comparison FROM field_comparisons").fetchone()[0] == "uncompared"


@pytest.mark.parametrize("failure", [
    "foreign", "revision", "missing-base", "scope", "unreviewed", "duplicate", "license", "wrong-category",
    "local-only", "base-rights", "wrong-original", "conflict", "non-number", "dead-provider", "repeated-field",
    "foreign-owner", "wrong-hash", "tombstone-fields", "bool-flag", "wrong-language", "mixed-stat",
])
def test_bad_review_leaves_no_published_directory(tmp_path, failure):
    meta, rows = _extract()
    target = rows[2]
    sources = meta["sources"]
    if failure == "foreign":
        meta["release"]["identity"]["dataset"] = "wrong"
    if failure == "revision":
        sources["parameter"]["revision"] = ""
    if failure == "missing-base":
        meta["release"]["baseline"] = None
    if failure == "scope":
        meta["release"]["scope"] = "snapshot"
    if failure == "unreviewed":
        sources["metadata"]["reviewed"] = False
    if failure == "duplicate":
        rows.append(rows[2])
    if failure == "license":
        sources["translation"]["license"] = "unknown"
    if failure == "wrong-category":
        target["description"]["source"] = "parameter"
    if failure == "local-only":
        sources["translation"]["uses"] = ["local"]
    if failure == "base-rights":
        sources["base-stats"]["uses"] = ["local"]
    if failure == "wrong-original":
        target["decision"]["original"] = "er:weapon:missing"
    if failure == "conflict":
        target["facts"] = [dict(source="parameter", slot=WEIGHT, state="known", value=1)]
    if failure == "non-number":
        rows[0]["facts"][0]["value"] = True
    if failure == "dead-provider":
        target["routes"][0]["provider"] = "er:weapon:11"
    if failure == "repeated-field":
        rows[0]["facts"] *= 2
    if failure == "foreign-owner":
        sources["mapping"]["owner"] = BASE.identity.model_dump()
    if failure == "wrong-hash":
        meta["baseline"]["rag_sha256"] = "f" * 64
    if failure == "tombstone-fields":
        rows[3]["routes"] = target["routes"]
    if failure == "bool-flag":
        sources["mapping"]["reviewed"] = "true"
    if failure == "wrong-language":
        meta["release"]["languages"] = ["en"]
    if failure == "mixed-stat":
        target["facts"] = [dict(source="parameter", slot=dict(WEIGHT, field="fp_cost", unit="fp", level=2),
                                state="known", value=4)]
    folder = _save(tmp_path / "in", meta, rows)
    with pytest.raises(ValueError):
        build_reforged(folder, tmp_path / "out", base=BASE)
    assert not (tmp_path / "out").exists()


def test_transfer_digest_duplicate_keys_and_diagnostics(tmp_path):
    folder = _save(tmp_path, *_extract())
    with (folder / "records.jsonl").open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError, match="digest"):
        load_transfer(folder, base=BASE)
    folder = _save(tmp_path, *_extract())
    path = folder / "manifest.json"
    path.write_text('{"purpose": "release",' + path.read_text()[1:])
    with pytest.raises(ValueError, match="duplicate"):
        load_transfer(folder, base=BASE)


def test_candidate_rejects_evaluation_corrupt_and_unapproved_packages(tmp_path):
    from elden_rag.evaluation.build.registration import check_package

    source = _save(tmp_path / "transfer", *_extract())
    package = tmp_path / "package"
    build_reforged(source, package, base=BASE)
    digest = sha256((package / "report.json").read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="approval"):
        check_package(package, source, base=BASE, approval="0" * 64)
    with pytest.raises(ValueError, match="evaluation"):
        check_package(package, source, base=BASE, approval=digest)
    result = check_package(package, source, base=BASE)
    assert not result.report["hybrid"]
    assert result.publication.identity.dataset == "reforged"
    (package / "standard.sqlite3").write_bytes(b"damaged")
    with pytest.raises(ValueError, match="integrity"):
        check_package(package, source, base=BASE)


def test_withdraw_does_not_need_the_damaged_package_or_rebase_other_datasets(tmp_path):
    from elden_rag.evaluation.build.registration import withdraw

    source, target = tmp_path / "before/registry.json", tmp_path / "after/registry.json"
    source.parent.mkdir()
    target.parent.mkdir()
    data = dict(schema_version=2, base=BASE.model_dump(), datasets=[
        dict(id="convergence", label="Mod", rag_root="one/rag", detail_root="one/detail",
             image_mapping_manifest="one/mapping.json", feedback_root="../feedback/one"),
        dict(id="reforged", rag_root="missing/rag", detail_root="missing/detail")])
    source.write_text(json.dumps(data))
    original = source.read_bytes()
    withdraw(source, target)
    result = json.loads(target.read_bytes())
    assert source.read_bytes() == original
    item, = result["datasets"]
    assert item["id"] == "convergence" and item["label"] == "Mod"
    for key in ("rag_root", "detail_root", "image_mapping_manifest", "feedback_root"):
        assert (target.parent / item[key]).resolve() == (source.parent / data["datasets"][0][key]).resolve()
    with pytest.raises(FileExistsError):
        withdraw(source, target)
    with pytest.raises(ValueError, match="not present"):
        withdraw(target, tmp_path / "extra.json")
