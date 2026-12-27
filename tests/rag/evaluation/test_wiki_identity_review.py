"""Synthetic checks for the private, unapproved Hollow Throne review queue."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import pytest

from elden_rag.domain.dataset import Publication, Release
from elden_rag.evaluation.build.comparisons import build_comparisons
from elden_rag.evaluation.comparison_inventory import Snapshot
from elden_rag.ingest.comparison_review import ComparisonReview

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import audit_wiki_identity as audit
    from scripts import prepare_wiki_identity_review as review

pytestmark = pytest.mark.synthetic_contract
BASE, MOD = review.BASE, review.MOD


def _hint(entity, status="unchanged"):
    return dict(peer=BASE, entity=entity, status=status, visibility="local_only", differences=0,
                source_sha256=sha256(entity.encode()).hexdigest())


@pytest.fixture()
def selection():
    stores, articles = {}, {}
    for ds, ids in ((BASE, ("a", "b")), (MOD, ("x", "y"))):
        pub = Publication(
            identity=Release(game="eldenring", dataset=ds, release="synthetic-v1"),
            baseline=stores[BASE].publication.identity if stores else None, scope="excerpt",
            languages=("zh-CN", "en"), label_en=ds, rag_sha256="a" * 64, detail_sha256="b" * 64,
        )
        stores[ds] = Snapshot(pub, frozenset(ids), frozenset((*ids, "variant")), {},
                              members={key: (key,) for key in ids}, article_types={key: ("weapon",) for key in ids})
        for index, key in enumerate(ids):
            articles[ds, key] = audit.Article(f"私有名{index}", f"Private name {index}", str(index) * 64)
    stores[MOD].hints.update(x=_hint("a"), y=_hint("b"))
    return stores, articles


def _audit(selection):
    return audit.review_queue(*selection, set(), set(), set())


def _queue(selection, **kwargs):
    return review.review_queue(*selection, _audit(selection)["rows"], **kwargs)


def test_deduplicated_direct_pairs_are_addresses_only_and_never_approvals(selection):
    rows = _audit(selection)["rows"]
    queue = review.review_queue(*selection, [*rows, *reversed(rows)])
    assert queue == _queue(selection)
    assert queue["summary"]["states"] == {"pending": 2}
    first, second = queue["rows"]
    assert first["original"] == {"owner": queue["base"]["identity"], "entity": "a"}
    assert first["target"] == {"owner": queue["mods"][0]["identity"], "entity": "x"}
    assert first["target_sha256"] != first["original_sha256"]
    assert first["evidence_sha256"] != second["evidence_sha256"]
    assert queue["authorization"] == "not_assessed"
    assert not any({"proof", "status"} & row.keys() for row in queue["rows"])
    raw = json.dumps(queue, ensure_ascii=False)
    assert "私有名" not in raw and "Private name" not in raw
    with pytest.raises(ValueError):
        ComparisonReview.model_validate_json(raw)


def test_incomplete_forged_and_conflicting_audit_rows_are_rejected(selection):
    rows = _audit(selection)["rows"]
    fake = dict(rows[0], signals=["matched"])
    malformed = dict(rows[0], signals=dict.fromkeys(rows[0]["signals"]))
    for invalid in ([*rows, fake], [fake, rows[1]], rows[:1], [dict(rows[0], proof={}), rows[1]],
                    [malformed, rows[1]]):
        with pytest.raises(ValueError):
            review.review_queue(*selection, invalid)


def test_no_reciprocal_inference_from_titles_images_or_member_clues(selection):
    stores, articles = selection
    stores[MOD].hints.pop("x")
    stores[MOD].members["x"] = ("x", "variant")
    stores[MOD].hints["variant"] = _hint("a")
    articles[MOD, "y"] = replace(articles[MOD, "y"], detail_sha256="0" * 64)
    assert _queue(selection)["rows"] == []


@pytest.mark.parametrize("reason", ["different_categories", "picture_collision", "title_collision"])
def test_ambiguous_or_incompatible_pairs_are_excluded(selection, reason):
    stores, articles = selection
    if reason == "different_categories":
        stores[MOD].article_types["x"] = ("armor",)
    elif reason == "picture_collision":
        articles[BASE, "b"] = replace(articles[BASE, "b"], detail_sha256="0" * 64)
    else:
        articles[BASE, "b"] = replace(articles[BASE, "b"], en=articles[BASE, "a"].en)
    result = _queue(selection)
    assert not any(row["target"]["entity"] == "x" for row in result["rows"])
    assert result["summary"]["excluded"]["ambiguous_or_incompatible"] >= 1


def test_member_evidence_conflicts_block_only_the_affected_pair(selection):
    stores, _ = selection
    for ds, key in ((BASE, "a"), (MOD, "x")):
        stores[ds].members[key] = (key, "variant")
    stores[MOD].hints["variant"] = _hint("variant", "modified")
    first, second = _queue(selection)["rows"]
    assert first["state"] == "blocked" and first["flags"] == ["different_statuses", "member_review"]
    assert first["member_hints"][0]["legacy_sha256"] == _hint("variant")["source_sha256"]
    assert second["state"] == "pending"
    stores[MOD].hints["variant"] = _hint("variant")
    resolved = _queue(selection)["rows"][0]
    assert resolved["state"] == "pending" and resolved["flags"] == ["member_review"]
    assert resolved["target_sha256"] != first["target_sha256"]
    stores[MOD].hints["x"].pop("source_sha256")
    assert _queue(selection)["rows"][0]["state"] == "blocked"


def test_conflicting_reverse_hint_is_blocked_but_an_unrelated_mod_is_ignored(selection):
    stores, _ = selection
    stores[BASE].hints["a"] = dict(_hint("y"), peer=MOD)
    stores[BASE].hints["b"] = dict(_hint("x"), peer="unrelated")
    first, second = _queue(selection)["rows"]
    assert first["flags"] == ["conflicting_reverse_hint"] and first["state"] == "blocked"
    assert second["state"] == "pending"
    stores[BASE].hints["a"] = dict(_hint("x", "modified"), peer=MOD)
    assert _queue(selection)["rows"][0]["flags"] == ["different_statuses"]


def test_same_release_rebuilt_side_and_changed_mapping_invalidate_only_that_side(selection):
    stores, _ = selection
    bindings = {ds: dict(images_sha256="a" * 64, mapping_sha256=None) for ds in stores}
    previous = _queue(selection, bindings=bindings)
    mod = stores[MOD]
    pub = mod.publication.model_copy(update={"rag_sha256": "c" * 64})
    stores[MOD] = replace(mod, publication=pub)
    current = _queue(selection, previous=previous, bindings=bindings)
    bindings[MOD]["mapping_sha256"] = "f" * 64
    remapped = _queue(selection, previous=current, bindings=bindings)
    for before, after in ((previous, current), (current, remapped)):
        assert after["summary"]["changes"] == {"changed": 2}
        for left, right in zip(before["rows"], after["rows"], strict=True):
            assert left["pair_id"] == right["pair_id"]
            assert left["original_sha256"] == right["original_sha256"]
            assert left["target_sha256"] != right["target_sha256"]


def test_incremental_change_invalidates_only_the_changed_evidence(selection):
    stores, _ = selection
    old = _queue(selection)
    assert _queue(selection, previous=old)["summary"]["changes"] == {"unchanged": 2}
    stores[MOD].hints["x"]["source_sha256"] = "f" * 64
    new = _queue(selection, previous=old)
    assert new["summary"]["changes"] == {"changed": 1, "unchanged": 1}
    before, after = old["rows"][0], new["rows"][0]
    assert before["original_sha256"] == after["original_sha256"]
    assert before["target_sha256"] != after["target_sha256"]
    assert new["invalidated"] == [dict(pair_id=before["pair_id"], evidence_sha256=before["evidence_sha256"],
                                      reason="evidence_changed")]
    stores[MOD].hints.clear()
    dropped = _queue(selection, previous=new)
    assert not dropped["rows"] and dropped["summary"]["invalidated"] == {"no_longer_candidate": 2}
    assert not dropped["withdrawn"]


def test_withdrawal_survives_absence_new_build_and_release_and_never_means_removed(selection):
    stores, _ = selection
    initial = _queue(selection)
    key = initial["rows"][0]["pair_id"]
    first = _queue(selection, previous=initial, withdraw=[key, key])
    assert first["withdrawn"] == [key] and first["summary"]["invalidated"] == {"withdrawn": 1}
    assert first["summary"]["changes"] == {"unchanged": 1}
    stores[MOD].hints.pop("x")
    absent = _queue(selection, previous=first)
    stores[MOD].hints["x"] = _hint("a")
    for ds in (MOD, BASE):
        store = stores[ds]
        owner = store.publication.identity.model_copy(update={"release": "synthetic-v2"})
        pub = store.publication.model_copy(update={"identity": owner, "detail_sha256": "c" * 64})
        stores[ds] = replace(store, publication=pub)
    with pytest.raises(ValueError):
        _queue(selection, previous=absent)
    mod = stores[MOD]
    pub = mod.publication.model_copy(update={"baseline": stores[BASE].publication.identity})
    stores[MOD] = replace(mod, publication=pub)
    updated = _queue(selection, previous=absent)
    assert updated["withdrawn"] == [key] and updated["summary"]["changes"] == {"changed": 1}
    assert updated["rows"][0]["target"]["entity"] == "y"
    assert "removed" not in json.dumps(updated)
    with pytest.raises(ValueError, match="unknown withdrawal"):
        _queue(selection, previous=updated, withdraw=["0" * 64])


def test_prior_queue_rejects_forged_decisions_duplicates_and_tampered_withdrawals(selection):
    old = _queue(selection)
    forged = deepcopy(old)
    forged["withdrawn"].append("f" * 64)
    with pytest.raises(ValueError):
        _queue(selection, previous=forged)
    for field in ("proof", "status", "pair_id", "state", "duplicate"):
        forged = deepcopy(old)
        if field == "duplicate":
            forged["rows"].append(forged["rows"][0])
        else:
            forged["rows"][0][field] = "matched"
        forged.pop("content_sha256")
        forged["content_sha256"] = review._digest(forged)
        with pytest.raises(ValueError):
            _queue(selection, previous=forged)


@pytest.fixture()
def files(tmp_path, monkeypatch, selection):
    monkeypatch.setattr(review, "ROOT", tmp_path)
    root = tmp_path / "artifacts/rag"
    root.mkdir(parents=True)
    registry, source = root / "registry.json", root / "audit.json"
    registry.write_bytes(b"{}")
    bindings = {ds: dict(publication=store.publication.model_dump(), images_sha256="d" * 64, mapping_sha256=None)
                for ds, store in selection[0].items()}
    report = dict(_audit(selection), bindings=bindings, schema="wiki-identity-audit-v1",
                  purpose="private-review-only", authorization="not_assessed", comparison={"status": "not_supplied"},
                  unbound_replacements=[], registry_sha256=audit._sha(registry))
    audit.write_new(source, report)
    monkeypatch.setattr(audit, "_catalogs", lambda _: (*selection, set(), [], bindings))
    monkeypatch.setattr(review, "require_ignored", lambda path, project: None)
    return registry, source, root / "queue.json"


def test_cli_prior_pin_is_external_and_binds_the_exact_previous_file(files, capsys):
    registry, source, output = files
    args = ["--registry", str(registry), "--audit", str(source), "--output", str(output)]
    assert review.main(args) == 0
    result = capsys.readouterr().out
    assert "entity" not in result and str(registry) not in result
    pin = json.loads(result)["queue_sha256"]
    assert pin == audit._sha(output)
    key = json.loads(output.read_bytes())["rows"][0]["pair_id"]
    assert review.main(args) == 2 and audit._sha(output) == pin
    next_path = output.with_name("next.json")
    more = [*args[:-1], str(next_path), "--previous", str(output), "--withdraw", key]
    assert review.main(more) == 2
    assert review.main([*more, "--previous-sha256", "0" * 64]) == 2
    assert not next_path.exists()
    assert review.main([*more, "--previous-sha256", pin]) == 0
    later = json.loads(next_path.read_bytes())
    assert later["withdrawn"] == [key] and later["sources"]["previous_sha256"] == pin
    output.write_bytes(output.read_bytes() + b" ")
    with pytest.raises(ValueError, match="previous queue pin"):
        review.prepare(registry, source, output.with_name("fail.json"), previous=output, previous_sha256=pin)


@pytest.mark.parametrize("case", ["registry", "publication", "media", "approval", "comparison", "signals", "keys"])
def test_cli_rejects_changed_bindings_and_unverifiable_package_claims(files, case, capsys):
    registry, source, output = files
    report = json.loads(source.read_bytes())
    if case == "registry":
        registry.write_bytes(b'{"changed": true}')
    elif case == "publication":
        report["bindings"][MOD]["publication"]["detail_sha256"] = "e" * 64
    elif case == "media":
        report["bindings"][BASE]["images_sha256"] = "e" * 64
    elif case == "approval":
        report["authorization"] = "approved"
    elif case == "comparison":
        report["comparison"] = dict(status="checked", manifest_sha256="f" * 64)
    elif case == "signals":
        report["rows"][0]["signals"].append("matched")
    raw = json.dumps(report)
    source.write_text(raw if case != "keys" else '{"schema":"duplicate",' + raw[1:], encoding="utf-8")
    assert review.main(["--registry", str(registry), "--audit", str(source), "--output", str(output)]) == 2
    assert not output.exists()
    err = capsys.readouterr()
    assert not err.err and "registry.json" not in err.out
    assert json.loads(err.out)["error"] == "identity_review_incomplete"


def test_private_output_boundary_and_ignore_check(files, tmp_path, monkeypatch):
    registry, source, output = files
    for other in (tmp_path / "public.json", output.with_suffix(".txt")):
        with pytest.raises(ValueError):
            review.prepare(registry, source, other)
        assert not other.exists()

    def reject(path, project):
        assert path == output and project == tmp_path
        raise ValueError("tracked")

    monkeypatch.setattr(review, "require_ignored", reject)
    with pytest.raises(ValueError, match="tracked"):
        review.prepare(registry, source, output)
    assert not output.exists()


def test_change_during_snapshot_read_cannot_publish_a_mixed_queue(files, monkeypatch):
    registry, source, output = files
    read_catalogs = audit._catalogs

    def changed(path):
        registry.write_bytes(b'{"changed": true}')
        return read_catalogs(path)

    monkeypatch.setattr(audit, "_catalogs", changed)
    with pytest.raises(ValueError, match="changed inputs"):
        review.prepare(registry, source, output)
    assert not output.exists()


def test_synthetic_handoff_requires_separate_review_and_package_withdrawal(selection, tmp_path):
    stores, _ = selection
    queue = _queue(selection)
    first, second = queue["rows"]
    source = tmp_path / "synthetic.json"

    def package(name, data, *, pin=None):
        raw = json.dumps(data).encode()
        source.write_bytes(raw)
        root = tmp_path / name
        digest, count = build_comparisons(
            source, root, approved_review=pin or sha256(raw).hexdigest(), stores=stores,
        )
        assert count == len(data["mappings"])
        return root, digest

    with pytest.raises(ValueError):
        package("queue", queue)
    assert not (tmp_path / "queue").exists()

    # Only these two synthetic decisions have independent test evidence.
    proof = dict(owner=queue["mods"][0]["identity"], source="fixture-review", revision="fixture-1",
                 locator="fixture-row-1", license="synthetic-test", reviewed=True, uses=["local", "display"])
    visible = dict(original=first["original"], target=first["target"], status="matched", proof=proof)
    private = dict(original=second["original"], target=second["target"], status="matched",
                   proof=dict(proof, locator="fixture-row-2", uses=["local"]))
    plan = dict(schema_version=1, base=queue["base"], mods=queue["mods"], mappings=[visible, private])
    with pytest.raises(ValueError, match="approval"):
        package("stale", plan, pin=sha256(json.dumps(queue).encode()).hexdigest())
    with pytest.raises(ValueError):
        package("unreviewed", dict(plan, mappings=[dict(visible, proof=dict(proof, reviewed=False))]))
    assert not (tmp_path / "stale").exists() and not (tmp_path / "unreviewed").exists()

    original = package("both", plan)
    assert audit._decisions(stores, *original)[0] == {((BASE, "a"), (MOD, "x"))}
    updated = _queue(selection, previous=queue, withdraw=[first["pair_id"]])
    assert [row["pair_id"] for row in updated["rows"]] == [second["pair_id"]]
    # Suppressing a candidate cannot mutate a previously pinned package.
    assert audit._decisions(stores, *original)[0] == {((BASE, "a"), (MOD, "x"))}
    replacement = package("local-only", dict(plan, mappings=[private]))
    assert audit._decisions(stores, *replacement)[:2] == (set(), set())
