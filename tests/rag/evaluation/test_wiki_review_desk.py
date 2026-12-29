"""The private desk replays the existing synthetic guide and comparison snapshots."""
from __future__ import annotations

from base64 import b64encode
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

import pytest

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import build_wiki_review_desk as desk
    from tests.rag.evaluation.test_wiki_guide_gaps import sample
    from tests.rag.evaluation.test_wiki_identity_review import _queue, selection

pytestmark = pytest.mark.synthetic_contract


@pytest.fixture
def gaps():
    return desk.guides


@pytest.fixture
def batch(tmp_path, monkeypatch, selection, sample):
    root = tmp_path.resolve()
    registry, _ = sample
    queue = root / "queue.json"
    sources = {"registry_sha256": desk.identity._sha(registry), "audit_sha256": "a" * 64}
    queue.write_text(json.dumps(_queue(selection, sources=sources)), encoding="utf-8")
    monkeypatch.setattr(desk, "ROOT", root)
    monkeypatch.setattr(desk.identity, "_catalogs", lambda _: (*selection, set(), [], {}))
    monkeypatch.setattr(desk, "require_ignored", lambda path, base: None)
    return registry, queue, root / "artifacts/rag/review/local.html"


def _records(page: str) -> dict:
    return json.loads(page.split('<script id="records" type="application/json">')[1].split("</script>")[0])


def test_live_projections_keep_keys_without_source_material_or_identity_decisions(batch):
    report = desk.build(*batch)
    assert report == dict(citations=3, candidates=2, blocked=0, rejected_pages=6,
                          restricted_articles=0, restricted_pages=0, revision_issue_articles=3,
                          restricted_revision_articles=0, local_link_review_articles=0,
                          flagged_source_revisions=3, withdrawal_articles=4, additional_link_review_articles=1)
    page = batch[-1].read_text(encoding="utf-8")
    data = _records(page)
    assert len(data["candidates"]) == 2 and all(r["state"] == "pending" for r in data["candidates"])
    assert not any({"proof", "status"} & row.keys() for row in data["candidates"])
    mixed, = [r for r in data["citations"] if len(r["issues"]) == 2]
    assert len(mixed["groups"]) == 2
    records = [item for group in mixed["groups"] for item in group["records"]]
    assert len(records) == 3 and all(mixed["entity_id"] in r["article_ids"] for r in records)
    assert any(r["link_review_article_ids"] for r in records)
    for text in ("Private name", "私有名", "manual.example.org", "Private chapter", "restricted/revision",
                 "Ring the private bell", "敲击试验岛", str(batch[0].parent), "private-registration"):
        assert text not in page
    with pytest.raises(ValueError):
        desk.build(*batch)
    assert batch[-1].read_text(encoding="utf-8") == page


@pytest.mark.parametrize("sample", ["本机合成说明，仅限本地检索与展示"], indirect=True)
def test_withheld_articles_keep_private_link_ids_separate_from_public_revision_review(batch):
    report = desk.build(*batch)
    assert report["restricted_articles"] == report["citations"] == 5
    assert report["restricted_pages"] == report["rejected_pages"] == 10
    assert report["revision_issue_articles"] == report["restricted_revision_articles"] == 3
    assert report["local_link_review_articles"] == 1 and report["additional_link_review_articles"] == 0
    page = batch[-1].read_text(encoding="utf-8")
    data = _records(page)
    row, = [row for row in data["citations"] if row["local_link_review_article_ids"]]
    assert row["entity_id"].endswith("-both") and row["local_link_review_article_ids"][0].endswith("-linked")
    assert row["restricted_languages"] == ["zh-CN", "en"]
    assert "source_restricted" in row["issues"] and len(row["groups"]) == 2
    assert not any(r["link_review_article_ids"] for g in row["groups"] for r in g["records"])
    for text in ("本机合成说明", "manual.example.org", "Ring the private bell", "敲击试验岛", "Private chapter"):
        assert text not in page


def test_prior_pin_is_required_and_withdrawals_are_preserved(batch, selection):
    registry, queue, output = batch
    previous = queue.with_name("previous.json")
    previous.write_bytes(queue.read_bytes())
    old = desk.read_object(previous)
    key = old["rows"][0]["pair_id"]
    sources = dict(old["sources"], previous_sha256=desk.identity._sha(previous))
    current = _queue(selection, previous=old, withdraw=[key], sources=sources)
    queue.write_text(json.dumps(current), encoding="utf-8")
    for missing_or_wrong in (None, queue):
        with pytest.raises(ValueError, match="unbound"):
            desk.build(*batch, previous=missing_or_wrong)
    assert not output.exists()
    assert desk.build(registry, queue, output, previous)["candidates"] == 1
    data = _records(output.read_text(encoding="utf-8"))
    assert data["withdrawn"] == [key] and data["invalidated"][0]["reason"] == "withdrawn"
    assert data["candidates"][0]["pair_id"] != key


def test_intact_queue_does_not_override_changed_snapshot_evidence(batch, selection):
    _, articles = selection
    for address in ((desk.review.BASE, "a"), (desk.review.MOD, "x")):
        articles[address] = replace(articles[address], detail_sha256="d" * 64)
    with pytest.raises(ValueError, match="stale identity"):
        desk.build(*batch)
    assert not batch[-1].exists()


@pytest.mark.parametrize("change", ["registry", "row", "change", "approval", "source", "guide", "midflight"])
def test_unbound_or_tampered_batch_never_leaves_a_page(batch, change, monkeypatch):
    registry, queue, output = batch
    report = desk.read_object(queue)
    row = report["rows"][0]
    if change == "registry":
        registry.write_bytes(registry.read_bytes() + b"\n")
    elif change == "row":
        row["target"]["entity"] = "another"
    elif change == "change":
        row["change"] = "unchanged"
        report.pop("content_sha256")
        report["content_sha256"] = desk.review._digest(report)
    elif change == "approval":
        row["status"] = "matched"
    else:
        audit = desk.guides.audit

        def altered(path):
            summary, citations, impact = audit(path)
            if change == "source":
                citations[0]["source_groups"][0]["origin_key"] = "0" * 32
            if change == "guide":
                summary["registry_sha256"] = "c" * 64
            if change == "midflight":
                registry.write_bytes(registry.read_bytes() + b"\n")
            return summary, citations, impact

        monkeypatch.setattr(desk.guides, "audit", altered)
    queue.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError):
        desk.build(*batch)
    assert not output.exists()


@pytest.mark.parametrize("target", ["../outside.html", "new.json", "file:stream.html", "con.html", "sub/../index.html"])
def test_target_rejects_escapes_and_windows_special_names(tmp_path, monkeypatch, target):
    monkeypatch.setattr(desk, "ROOT", tmp_path.resolve())
    monkeypatch.setattr(desk, "require_ignored", lambda *_: pytest.fail("invalid output reached Git check"))
    with pytest.raises(ValueError):
        desk._target(tmp_path / "artifacts/rag" / target)


def test_target_requires_an_ignored_html_path_and_sanitizes_cli_errors(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(desk, "ROOT", tmp_path.resolve())
    # Keep the temporary project independent of a Git-ignored --basetemp.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.resolve().parent))
    target = tmp_path / "artifacts/rag/local.html"
    assert desk.main(["--output", str(target), "--registry", "private", "--identity", "private"]) == 2
    assert json.loads(capsys.readouterr().out) == {"error": "review_desk_incomplete", "reason": "ValueError"}
    assert not target.exists()


def test_payload_cannot_break_out_of_json_and_the_only_script_is_hash_bound():
    payload = {"id": "</script><script>alert(0)</script><img src='https://invalid.example'>"}
    page = desk._render(payload)
    assert _records(page) == payload
    assert page.count("<script>") == 1 and "<img " not in page and "default-src 'none'" in page
    for tag in ("script", "style"):
        text = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        pin = b64encode(sha256(text.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page
    assert not any(unsafe in page for unsafe in ("innerHTML", "unsafe-inline", "fetch(", "localStorage", "<form"))


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node to execute the offline page's filter")
def test_exact_ids_precede_affected_articles_and_member_hints():
    html = desk._render({})
    locate = html[html.index("function locate("):html.index("function filter()")]
    checks = """
const assert = require("node:assert/strict");
const articles = [
  {entity_id:"id:10", groups:[]},
  {entity_id:"id:2", groups:[{records:[{article_ids:["id:2"], link_review_article_ids:["id:1"]}]}]},
  {entity_id:"id:3", groups:[{records:[{article_ids:["id:1","id:3","id:4"], link_review_article_ids:[]}]}]},
  {entity_id:"id:1", groups:[], evidence_sha256:"evidence-hash"}
];
const exact = locate(articles, "id:1", false);
assert.deepEqual(exact.map(hit => hit.row.entity_id), ["id:1","id:2","id:3"]);
assert.deepEqual(exact.map(hit => hit.match), ["主条 ID 匹配","命中关联复查名单","命中直接引用名单"]);
assert.equal(locate(articles, "id:4", false)[0].match, "命中直接引用名单");
assert.equal(locate(articles, "evidence-h", false)[0].row.entity_id, "id:1");
assert.equal(locate(articles, "", false).length, 4);
assert.equal(locate(articles, "missing", false).length, 0);
const overlap = {entity_id:"id:6", groups:[{origin:"hash-group", records:[
  {source_key:"ref-a",article_ids:["id:6","id:5"],link_review_article_ids:[]},
  {source_key:"ref-b",article_ids:["id:6"],link_review_article_ids:["id:5"]}
]}]};
const dual = locate([overlap], "id:5", false)[0];
assert.equal(dual.match,"命中直接引用与关联复查名单");
assert.equal(dual.query, "id:5");
assert.equal(locate([overlap], "id:6", false)[0].query, "id:6");
assert.equal(locate([overlap], "source_key", false).length,0);
assert.equal(locate([overlap], "ref-b", false).length,1);
assert.equal(locate([overlap], "hash-gr", false).length,1);
assert.equal(locate(articles, "sha256", false).length,0);
const withheld = {...overlap, restricted_languages:["zh-CN","en"], issues:["source_restricted","multiple_revisions"],
  local_link_review_article_ids:["id:4"],failures:{"zh-CN":"malformed_public_response",en:"malformed_public_response"}};
assert.equal(locate([withheld], "id:4", false)[0].match, "命中仅本机关联名单");
assert(guideMatch(withheld,"source_restricted","zh-CN"));
assert(guideMatch(withheld,"local_links","en"));
assert(guideMatch(withheld,"restricted_revision",""));
assert(!guideMatch(withheld,"mixed",""));
assert(guideMatch({...withheld, issues:[...withheld.issues,"revision_not_displayable"]},"mixed",""));
assert(!guideMatch(withheld,"revision_only",""));
const unbound = {...withheld, restricted_languages:[], issues:["multiple_revisions"],failures:{en:"guide_reference"}};
assert(guideMatch(unbound,"revision_only","en"));
assert(!guideMatch(unbound,"revision_only","zh-CN"));
assert(!guideMatch(unbound,"source_restricted","en"));
assert(guideMatch(unbound,"revision_issue","en"));
assert(!guideMatch(unbound,"restricted_revision","en"));
const pairs = [
  {original:"id:10", target:"mod:10", pair_id:"aaa", members:[{original:"id:1", target:"mod:2"}]},
  {original:"id:1", target:"mod:1", pair_id:"bbb", members:[]}
];
assert.deepEqual(locate(pairs, "id:1", true).map(hit => hit.match), ["主条 ID 匹配","成员线索匹配"]);
assert.equal(locate(pairs, "mod:1", true)[0].row.pair_id, "bbb");
assert.equal(locate(pairs, "bbb", true)[0].match, "候选编号匹配");
assert.equal(locate(pairs, "pair_id", true).length,0);
assert.equal(locate(pairs, "original", true).length,0);
"""
    subprocess.run(["node", "-"], input=locate + checks, encoding="utf-8", check=True, timeout=10)
