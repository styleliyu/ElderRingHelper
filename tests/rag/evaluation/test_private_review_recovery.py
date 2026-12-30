"""Faults in local review exports must not prevent replay or withdraw."""
from __future__ import annotations

from argparse import Namespace
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

import pytest

from elden_rag.application.link_review_history import event, expected
from elden_rag.domain.dataset import Publication, Release
from elden_rag.retrieval.pagination import filter_hash

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import review_entry_links as links
    from tests.rag.evaluation.test_wiki_identity_review import files, review, selection
    from tests.rag.evaluation.test_wiki_review_desk import batch, desk, gaps, sample
    from tests.rag.interfaces.test_scope_capabilities import _build_dataset_pair

pytestmark = pytest.mark.synthetic_contract


@pytest.fixture
def local_store(tmp_path, monkeypatch):
    store = tmp_path.resolve() / "artifacts/rag/reviews/entry-links"
    monkeypatch.setattr(links, "ROOT", tmp_path)
    monkeypatch.setattr(links, "STORE", store)

    def check(path, root):
        assert root == tmp_path and path.is_relative_to(tmp_path)

    monkeypatch.setattr(links, "require_ignored", check)
    return store


@pytest.fixture
def journal(local_store):
    target = dict(
        dataset="eldenring", release="fixture", build="fixture-v1", weapon="weapon:0", skill="skill:1",
        kind="built_in", ash=None, registry_sha256="a" * 64, database_sha256="b" * 64,
        evidence_sha256="c" * 64, relation_ids=[], detail_record_ids=[],
        edge=filter_hash(("eldenring", "fixture-v1", "default", "weapon:0", "skill:1", None)),
    )
    draft = event(target, None, action="draft", actor="author", reason="合成记录", decision="supported",
                  expect=expected(target, None))
    return links._save(draft)


def _confirm(draft):
    return event(draft["target"], draft, action="review", actor="reviewer", reason="合成复核",
                 decision="confirm", expect=draft["head"])


def _fail_dump(value, stream, **kwargs):
    stream.write('{"partial":')
    stream.flush()
    raise OSError(28, "simulated full disk")


def test_review_interruption_preserves_history_and_withdrawal(journal, monkeypatch, capsys):
    edge = journal["target"]["edge"]
    folder = links.STORE / edge
    old = (folder / "00000001.json").read_bytes()
    decision = _confirm(journal)
    with monkeypatch.context() as failure:
        failure.setattr(json, "dump", _fail_dump)
        with pytest.raises(OSError):
            links._save(decision)
    assert [p.name for p in folder.iterdir()] == ["00000001.json"]
    assert links._history(edge) == ([journal], journal)
    assert links._records(Namespace(dataset="eldenring", state="draft"))["items"] == [journal]
    assert links._save(decision) == decision
    with pytest.raises(links.ReviewError):
        links._save(decision)
    assert links.main(["withdraw", "--edge", edge, "--expect", decision["head"],
                       "--actor", "editor", "--reason", "撤回合成意见"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["local_only"] and result["authorization"] == "not_assessed"
    history, last = links._history(edge)
    assert len(history) == 3 and last["state"] == "withdrawn"
    assert (folder / "00000001.json").read_bytes() == old
    assert [p.name for p in links.STORE.parent.iterdir()] == [links.STORE.name]


def test_changed_predecessor_prevents_appending_to_damaged_log(journal):
    folder = links.STORE / journal["target"]["edge"]
    old = folder / "00000001.json"
    good = old.read_bytes()
    old.write_bytes(b"{}")
    with pytest.raises((ValueError, KeyError, links.ReviewError)):
        links._save(_confirm(journal))
    assert not (folder / "00000002.json").exists()
    old.write_bytes(good)
    assert links._save(_confirm(journal))["state"] == "reviewed"


def test_queue_interruption_and_retry_preserve_withdrawal(files, monkeypatch):
    registry, source, previous = files
    pin = review.prepare(*files)["queue_sha256"]
    pair = json.loads(previous.read_bytes())["rows"][0]["pair_id"]
    new = previous.with_name("withdrawn.json")
    options = dict(previous=previous, previous_sha256=pin, withdraw=[pair])
    before = set(previous.parent.iterdir())
    with monkeypatch.context() as failure:
        failure.setattr(json, "dump", _fail_dump)
        with pytest.raises(OSError):
            review.prepare(registry, source, new, **options)
    assert set(previous.parent.iterdir()) == before
    assert review.audit._sha(previous) == pin
    review.prepare(registry, source, new, **options)
    result = json.loads(new.read_bytes())
    assert result["withdrawn"] == [pair] and result["authorization"] == "not_assessed"
    assert result["sources"]["previous_sha256"] == pin


def test_inputs_changed_while_queue_is_written_prevent_publication(files, monkeypatch):
    registry, source, output = files
    dump = json.dump

    def drift(*args, **kwargs):
        dump(*args, **kwargs)
        registry.write_bytes(b'{"changed":true}')

    monkeypatch.setattr(json, "dump", drift)
    with pytest.raises(ValueError, match="changed inputs"):
        review.prepare(registry, source, output)
    assert not output.exists()


def test_desk_failed_encoding_preserves_inputs_and_allows_retry(batch, monkeypatch):
    registry, queue, target = batch
    original = (registry.read_bytes(), queue.read_bytes())
    with monkeypatch.context() as failure:
        failure.setattr(desk, "_render", lambda snapshot: "unfinished\ud800")
        with pytest.raises(UnicodeEncodeError):
            desk.build(*batch)
    assert not target.exists()
    assert (registry.read_bytes(), queue.read_bytes()) == original
    assert desk.build(*batch)["candidates"] == 2
    assert list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize("fault", ["partial", "drift", "sync"])
def test_identity_audit_cannot_publish_an_incomplete_source(files, tmp_path, monkeypatch, fault):
    registry, original, queue = files
    output = original.with_name("next-audit.json")
    audit = review.audit
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "require_ignored", lambda path, project: None)
    pin = audit._sha(original)
    initial = registry.read_bytes()
    dump = json.dump

    def drift(*args, **kwargs):
        dump(*args, **kwargs)
        registry.write_bytes(b'{"changed":true}')

    def sync_error(fd):
        raise OSError(28, "simulated fsync failure")

    with monkeypatch.context() as failure:
        if fault == "sync":
            failure.setattr(os, "fsync", sync_error)
        else:
            failure.setattr(json, "dump", _fail_dump if fault == "partial" else drift)
        with pytest.raises(ValueError if fault == "drift" else OSError):
            audit.audit(registry, output)
    assert not output.exists() and audit._sha(original) == pin
    registry.write_bytes(initial)
    assert audit.audit(registry, output)["comparison"] == "not_supplied"
    assert review.prepare(registry, output, queue)["queue_sha256"] == audit._sha(queue)


def test_preexisting_concurrent_review_wins_without_overwrite(journal, monkeypatch):
    edge = journal["target"]["edge"]
    winner = _confirm(journal)
    other = event(journal["target"], journal, action="review", actor="editor", reason="需要复查",
                  decision="return", expect=journal["head"])
    sync = os.fsync

    def publish_during_flush(fd):
        sync(fd)
        with monkeypatch.context() as inner:
            inner.setattr(os, "fsync", sync)
            links._save(winner)

    monkeypatch.setattr(os, "fsync", publish_during_flush)
    with pytest.raises(links.ReviewError):
        links._save(other)
    assert links._history(edge) == ([journal, winner], winner)
    assert [p.name for p in links.STORE.parent.iterdir()] == [links.STORE.name]


def test_script_checks_the_registry_after_flushing_a_real_draft(tmp_path, monkeypatch, local_store, capsys):
    pair = _build_dataset_pair(tmp_path, dataset_id="fixture")
    pointer = pair["detail_root"] / "current-manifest.json"
    data = json.loads(pointer.read_bytes())
    database = pair["detail_root"] / data["database_path"]
    build = data["active_build_id"]
    weapon, skill = "er:weapon:9060000", "er:skill:703"
    refs = json.dumps([{"source_id": "synthetic", "kind": "fact", "uses": ["local"]}])
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("INSERT INTO entities VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (skill, build, "1", "skill", "skill", "合成战技", "Test", "合成战技", "test", None, None,
                    1, 0, None, "verified", refs))
        db.execute("INSERT INTO weapon_skill_relations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   ("default", build, weapon, skill, "built_in", 1, "default_active", 1, 1, "slot",
                    "resolved", "[]", refs))
    digest = sha256(database.read_bytes()).hexdigest()
    data["database_sha256"] = digest
    pointer.write_text(json.dumps(data), encoding="utf-8")
    baseline = data["rag_baseline"]
    publication = Publication(
        identity=Release(game="eldenring", dataset="eldenring", release="fixture"),
        scope="snapshot", languages=("zh-CN", "en"), label_en="Synthetic",
        rag_sha256=baseline["database_sha256"], detail_sha256=digest,
    )
    selected = links.Selection("eldenring", tmp_path, publication, baseline["build_id"], build, None)
    registry = tmp_path / "registry.json"
    registry.write_bytes(b"{}")
    monkeypatch.setattr(links, "selections", lambda path: [selected])
    scope = ["--registry", str(registry), "--dataset", "eldenring"]
    assert links.main(["list", *scope, "--weapon", weapon]) == 0
    edge = json.loads(capsys.readouterr().out)["items"][0]["edge"]
    assert links.main(["show", *scope, "--edge", edge]) == 0
    current = json.loads(capsys.readouterr().out)
    assert current["evidence"]["weapon_skill_relations"][0]["relation_id"] == "default"
    draft = ["draft", *scope, "--edge", edge, "--expect", current["head"],
             "--actor", "author", "--reason", "已核对", "--decision", "supported"]
    sync = os.fsync

    def change_registration(fd):
        sync(fd)
        registry.write_bytes(b'{"changed":true}')

    with monkeypatch.context() as inject:
        inject.setattr(os, "fsync", change_registration)
        assert links.main(draft) == 2
    assert not capsys.readouterr().out and not list(local_store.glob("*/*.json"))
    registry.write_bytes(b"{}")
    assert links.main(draft) == 0
    stored = json.loads(capsys.readouterr().out)
    assert stored["state"] == "draft" and stored["authorization"] == "not_assessed"
    assert sha256(database.read_bytes()).hexdigest() == digest
