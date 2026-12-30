"""Private guide gap reports use the actual detail, HTML, and strict article checker."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

import pytest

from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.build.mod_guide import build_guide
from elden_rag.evaluation.wiki_evidence import revision, token
from elden_rag.evaluation.wiki_inventory import Selection

pytestmark = pytest.mark.synthetic_contract

_NAME = "tidal-guide"
_PREFIX = f"er:mechanic:{_NAME}-"
_URL = "https://manual.example.org/private-paper"
_LABEL = "潮汐指南"
_RELEASE = "guide-2026-01-01"


@pytest.fixture(scope="module")
def gaps():
    script = Path(__file__).resolve().parents[3] / "scripts/audit_wiki_guide_gaps.py"
    spec = spec_from_file_location("audit_wiki_guide_gaps", script)
    assert spec and spec.loader
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _source(path, version, locator="Private chapter"):
    return dict(url=_URL + path, revision=version, locator=locator)


def _row(slug, *sources):
    return dict(slug=slug, kind="mechanic", zh="潮位" + slug, en="Tide " + slug, aliases=[],
                summary_zh="敲击试验岛的钟。" + slug, summary_en="Ring the private bell. " + slug,
                sources=list(sources))


@pytest.fixture()
def sample(gaps, tmp_path, monkeypatch, request):
    source = tmp_path / "source"
    source.mkdir()
    one, two = _source("/tide", "edition-1"), _source("/tide", "edition-2")
    hidden, valid = _source("/notes", "restricted/revision"), _source("/clock", "v3")
    rows = [
        _row("both", one, two, hidden, valid),
        _row("shared", one, _source("/tide", "edition-1", "Another private location")),
        _row("hidden", hidden),
        _row("multi", one, two),
        _row("linked", valid),
    ]
    items = {_PREFIX + row["slug"]: dict(summary_zh=row["summary_zh"], summary_en=row["summary_en"],
                                         facts=[], sources=row["sources"]) for row in rows}
    items[_PREFIX + "shared"]["facts"].append(dict(
        label_zh="路线", value_zh="向东。", label_en="Route", value_en="Go east.",
    ))
    rows[1]["summary_zh"] += " 路线 向东。."
    rows[1]["summary_en"] += " Route Go east.."
    edge = dict(from_slug="both", to_slug="linked", kind="related", reviewed=True, evidence_slug="both",
                evidence_zh="敲击试验岛的钟。", evidence_en="Ring the private bell.")
    links = json.dumps(edge).encode() + b"\n"
    entries = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
    manifest = dict(format="mod-guide-v1", purpose="evaluation", dataset=_NAME, edition=_RELEASE,
                    captured_at="2026-01-01", label=_LABEL, label_en="Tidal Guide",
                    source_hosts=["manual.example.org"], license=getattr(request, "param", "Synthetic guide"),
                    uses=["local", "display"], reviewed=True, entries_sha256=sha256(entries).hexdigest(),
                    links_sha256=sha256(links).hexdigest())
    (source / "entries.jsonl").write_bytes(entries)
    (source / "links.jsonl").write_bytes(links)
    (source / "manifest.json").write_bytes(json.dumps(manifest).encode())
    root = tmp_path / "package"
    report = build_guide(source, root)
    publication = Publication.model_validate_json((root / "publication.json").read_bytes())
    cards = json.dumps(dict(format="mod-items-v1", dataset=_NAME, edition=_RELEASE,
                            rag_build_id=report["rag_build_id"], detail_build_id=report["detail_build_id"],
                            images_sha256=None, items=items)).encode()
    (tmp_path / "mod-items.json").write_bytes(cards)
    selected = Selection(_NAME, root, publication, report["rag_build_id"], report["detail_build_id"], None,
                         items_sha=sha256(cards).hexdigest())
    registry = tmp_path / "private-registration.json"
    registry.write_bytes(json.dumps({"datasets": [{"id": _NAME, "label": _LABEL}]}).encode())
    monkeypatch.setattr(gaps, "selections", lambda path: [selected])
    monkeypatch.setattr(gaps, "CURRENT_ATLAS", {_NAME: (_RELEASE, len(rows), 0)})
    return registry, selected


def test_audit_reads_mounted_guide_fields_in_both_languages(gaps, sample, monkeypatch):
    checked = []
    render = gaps._render_entry_html

    def read(**kw):
        page = render(**kw)
        if kw["detail_dict"]["entry"]["entity_id"] == _PREFIX + "shared":
            value = "向东。" if kw["lang"] == "zh" else "Go east."
            assert f"<td>{value}</td>" in page
            assert value + "." not in page
            checked.append(kw["lang"])
        return page

    monkeypatch.setattr(gaps, "_render_entry_html", read)
    report, _, _ = gaps.audit(sample[0])
    assert checked == ["zh", "en"]
    assert report["datasets"][_NAME]["mod_items_sha256"] == sample[1].items_sha


def test_audit_rejects_unregistered_changes_to_display_cards(gaps, sample):
    registry, selection = sample
    path = selection.root.parent / "mod-items.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="digest mismatch"):
        gaps.audit(registry)


def test_real_projections_reject_both_languages_once_per_entry_without_leaking_sources(gaps, sample):
    registry, _ = sample
    summary, queue, impact = gaps.audit(registry)
    assert summary["registry_sha256"] == sha256(registry.read_bytes()).hexdigest()
    assert summary["authorization"] == "not_assessed"
    assert summary["datasets"][_NAME]["purpose"] == "evaluation"
    totals = summary["totals"]
    assert (totals["articles"], totals["pages"], totals["passed_pages"]) == (5, 10, 4)
    assert totals["rejected_by_language"] == {"zh-CN": 3, "en": 3}
    assert totals["failure_codes"] == {"guide_reference": 6}
    assert totals["restricted_articles"] == totals["restricted_pages"] == 0
    assert totals["revision_issue_articles"] == 3 and totals["restricted_revision_articles"] == 0
    assert totals["issue_articles"] == {"multiple_revisions": 2, "revision_not_displayable": 2}
    assert totals["issue_combinations"] == {
        "multiple_revisions": 1, "revision_not_displayable": 1, "multiple_revisions+revision_not_displayable": 1,
    }
    assert [row["entity_id"] for row in queue] == [_PREFIX + s for s in ("both", "hidden", "multi")]
    assert all(row["failures"] == {"zh-CN": "guide_reference", "en": "guide_reference"} for row in queue)
    assert len(queue[0]["source_groups"]) == 2 and len({row["evidence_sha256"] for row in queue}) == 3
    assert all(len(row["evidence_sha256"]) == 64 for row in queue)
    raw = json.dumps([summary, queue, impact], ensure_ascii=False)
    for private in (_URL, "Private chapter", "restricted/revision", "edition-1", "private bell", "试验岛",
                    "Synthetic guide", str(registry.parent), "reviewed", "approval"):
        assert private not in raw


@pytest.mark.parametrize("sample", ["仅限本地检索与展示", "仅供本机资料核对",
                                    "Original summaries for local evaluation and display"], indirect=True)
def test_source_restrictions_do_not_erase_revision_defects_or_count_as_public(gaps, sample, monkeypatch):
    checked = []
    strict = gaps.check_article

    def check(*args):
        checked.append(args[-1])
        return strict(*args)

    monkeypatch.setattr(gaps, "check_article", check)
    summary, queue, impact = gaps.audit(sample[0])
    totals = summary["totals"]
    assert checked == [False, True] * 5
    assert totals["rejected_articles"] == totals["restricted_articles"] == 5
    assert totals["passed_pages"] == 0 and totals["restricted_pages"] == 10
    assert totals["restricted_by_language"] == totals["rejected_by_language"] == {"zh-CN": 5, "en": 5}
    assert totals["revision_issue_articles"] == totals["restricted_revision_articles"] == 3
    assert totals["issue_articles"] == {"multiple_revisions": 2, "revision_not_displayable": 2,
                                        "source_restricted": 5}
    assert totals["issue_combinations"]["source_restricted"] == 2
    assert totals["flagged_source_revisions"] == 3 and totals["withdrawal_articles"] == 4
    assert totals["withdrawal_passed_articles"] == totals["additional_link_review_articles"] == 0
    assert totals["local_link_review_articles"] == 1
    rows = {r["entity_id"]: r for r in queue}
    assert rows[_PREFIX + "both"]["local_link_review_article_ids"] == [_PREFIX + "linked"]
    assert rows[_PREFIX + "linked"]["issues"] == ["source_restricted"]
    assert all(r["restricted_languages"] == ["zh-CN", "en"] for r in queue)
    assert all(set(r["failures"]) == {"zh-CN", "en"} for r in queue)
    assert all(not r["link_review_article_ids"] for r in impact)
    assert summary["authorization"] == "not_assessed"
    raw = json.dumps([summary, queue, impact], ensure_ascii=False)
    for private in (_URL, "Private chapter", "restricted/revision", "private bell", "试验岛",
                    "仅供本机资料核对", "local evaluation and display"):
        assert private not in raw


@pytest.mark.parametrize("sample", ["仅限本地检索与展示"], indirect=True)
def test_restricted_guide_cannot_pass_when_a_projection_exposes_text(gaps, sample, monkeypatch):
    monkeypatch.setattr(gaps, "public_detail", lambda state, eid, detail: detail)
    with pytest.raises(ValueError, match="restricted_guide_exposed"):
        gaps.audit(sample[0])


@pytest.mark.parametrize("sample", ["仅限本地检索与展示"], indirect=True)
def test_withheld_guide_does_not_mask_an_independent_page_error(gaps, sample, monkeypatch):
    render = gaps._render_entry_html

    def altered(**kw):
        page = render(**kw)
        return page.replace("#article", "#another-article") if kw["lang"] == "en" else page

    monkeypatch.setattr(gaps, "_render_entry_html", altered)
    summary, queue, _ = gaps.audit(sample[0])
    assert summary["totals"]["failure_codes"]["article"] == 5
    assert all({"source_restricted", "check_projection"}.issubset(row["issues"]) for row in queue)


def test_english_only_source_restriction_and_mismatched_overview_notice(gaps, sample, monkeypatch):
    get_detail = gaps.KnowledgeFacade.get_entry_detail

    def alter(kind, slug="linked"):
        def altered(self, eid):
            detail = get_detail(self, eid)
            if eid != _PREFIX + slug:
                return detail
            section = next(row for row in detail.sections if row.kind == kind)
            refs = tuple(ref.model_copy(update={"license": "仅限本地检索与展示"}) for ref in section.source_refs)
            replacement = section.model_copy(update={"source_refs": refs})
            return detail.model_copy(update={"sections": tuple(
                replacement if row.kind == kind else row for row in detail.sections
            )})
        return altered

    monkeypatch.setattr(gaps.KnowledgeFacade, "get_entry_detail", alter("evidence"))
    summary, queue, _ = gaps.audit(sample[0])
    row, = [r for r in queue if r["entity_id"] == _PREFIX + "linked"]
    assert row["restricted_languages"] == ["en"] and set(row["failures"]) == {"en"}
    assert summary["totals"]["restricted_by_language"] == {"zh-CN": 0, "en": 1}
    assert not any(r["local_link_review_article_ids"] for r in queue)
    monkeypatch.setattr(gaps.KnowledgeFacade, "get_entry_detail", alter("evidence", "both"))
    with pytest.raises(ValueError, match="restricted_guide_exposed"):
        gaps.audit(sample[0])
    monkeypatch.setattr(gaps.KnowledgeFacade, "get_entry_detail", alter("overview"))
    with pytest.raises(ValueError, match="guide_entry_mismatch"):
        gaps.audit(sample[0])


def test_b01_keys_include_passing_dependencies_and_isolate_link_review(gaps, sample):
    summary, _, impact = gaps.audit(sample[0])
    totals = summary["totals"]
    assert totals["source_revisions"] == 4 and totals["article_source_pairs"] == 9
    assert totals["flagged_source_revisions"] == 3
    assert totals["withdrawal_articles"] == 4 and totals["withdrawal_passed_articles"] == 1
    assert totals["additional_link_review_articles"] == 1
    origin = token("guide_text", _URL + "/tide")
    rows = {row["source_key"]: row for row in impact if row["origin_key"] == origin}
    assert len(rows) == 2
    first = rows[token(origin, revision("edition-1"))]
    second = rows[token(origin, revision("edition-2"))]
    flagged = [_PREFIX + "both", _PREFIX + "multi"]
    assert first["issue_article_ids"] == second["article_ids"] == flagged
    assert first["article_ids"] == flagged + [_PREFIX + "shared"]
    assert first["link_review_article_ids"] == [_PREFIX + "linked"]
    clean, = [row for row in impact if not row["issue_article_ids"]]
    assert clean["article_ids"] == [_PREFIX + "both", _PREFIX + "linked"]


def test_strict_html_failure_with_one_language_never_becomes_a_revision_guess(gaps, sample, monkeypatch):
    render = gaps._render_entry_html

    def altered(**kw):
        page = render(**kw)
        if kw["lang"] == "en" and kw["detail_dict"]["entry"]["entity_id"] == _PREFIX + "linked":
            return page.replace("#article", "#another-article")
        return page

    monkeypatch.setattr(gaps, "_render_entry_html", altered)
    summary, queue, _ = gaps.audit(sample[0])
    assert summary["totals"]["rejected_by_language"] == {"zh-CN": 3, "en": 4}
    row, = [row for row in queue if row["entity_id"] == _PREFIX + "linked"]
    assert row["failures"] == {"en": "article"}
    assert row["issues"] == ["check_projection"] and not row["source_groups"]
    assert summary["totals"]["withdrawal_articles"] == 4


@pytest.mark.parametrize("hidden", ["evidence", "article"])
def test_withheld_projection_cannot_pass_on_html_alone(gaps, sample, monkeypatch, hidden):
    project = gaps.public_detail

    def restricted(state, eid, detail):
        visible = project(state, eid, detail)
        if eid != _PREFIX + "linked":
            return visible
        if hidden == "article":
            return None
        return visible.model_copy(update={"sections": tuple(
            section for section in visible.sections if section.kind != "evidence"
        )})

    monkeypatch.setattr(gaps, "public_detail", restricted)
    summary, queue, _ = gaps.audit(sample[0])
    row, = [item for item in queue if item["entity_id"] == _PREFIX + "linked"]
    assert row["issues"] == ["check_projection"]
    assert set(row["failures"]) == ({"en"} if hidden == "evidence" else {"zh-CN", "en"})
    assert summary["totals"]["additional_link_review_articles"] == (1 if hidden == "evidence" else 0)


@pytest.mark.parametrize("change", ["registry", "manifest", "entries", "snapshot"])
def test_midflight_drift_never_publishes_an_incomplete_report(gaps, sample, change, monkeypatch, tmp_path, capsys):
    registry, sel = sample
    review = gaps._guide

    def changed(*args):
        result = review(*args)
        if change == "snapshot":
            monkeypatch.setattr(gaps, "selections", lambda path: [replace(sel, detail="changed")])
        else:
            path = registry if change == "registry" else tmp_path / "source" / (
                "entries.jsonl" if change == "entries" else "manifest.json")
            path.write_bytes(path.read_bytes() + b" ")
        return result

    monkeypatch.setattr(gaps, "_guide", changed)
    monkeypatch.setattr(gaps, "ROOT", tmp_path)
    monkeypatch.setattr(gaps, "require_ignored", lambda *_: None)
    assert gaps.main(["--registry", str(registry), "--run", "check"]) == 1
    out = capsys.readouterr().out
    assert "guide_audit_incomplete" in out and registry.name not in out
    assert not (tmp_path / "artifacts/rag/wiki-guide-gaps/check").exists()


@pytest.mark.parametrize("change", ["edition", "manifest", "detail", "rag", "count"])
def test_foreign_source_or_projection_cannot_count_as_a_valid_article(gaps, sample, change, monkeypatch, tmp_path):
    registry, sel = sample
    if change == "edition":
        monkeypatch.setattr(gaps, "CURRENT_ATLAS", {_NAME: ("wrong", 5, 0)})
    elif change == "count":
        monkeypatch.setattr(gaps, "CURRENT_ATLAS", {_NAME: (_RELEASE, 6, 0)})
    elif change == "manifest":
        path = tmp_path / "source/manifest.json"
        path.write_bytes(path.read_bytes() + b" ")
    else:
        monkeypatch.setattr(gaps, "selections", lambda path: [replace(sel, **{change: "foreign"})])
    with pytest.raises(ValueError, match="guide_(build|manifest)_mismatch"):
        gaps.audit(registry)


@pytest.mark.parametrize("run", ["../report", "C:/private", "a/b", ".", "", "a" * 65, "con"])
def test_run_must_be_a_private_child_name(gaps, tmp_path, run):
    with pytest.raises(ValueError, match="invalid_run"):
        gaps.write_report(tmp_path / "absent", run)


def test_registry_drift_while_writing_guide_queue_keeps_the_run_reusable(gaps, sample, monkeypatch, tmp_path):
    registry, _ = sample
    monkeypatch.setattr(gaps, "ROOT", tmp_path)
    monkeypatch.setattr(gaps, "require_ignored", lambda *_: None)
    write = gaps.write_new

    def drift(*args):
        write(*args)
        registry.write_bytes(registry.read_bytes() + b" ")

    with monkeypatch.context() as fault:
        fault.setattr(gaps, "write_new", drift)
        with pytest.raises(ValueError, match="registry_changed"):
            gaps.write_report(registry, "late")
    assert not list((tmp_path / "artifacts/rag/wiki-guide-gaps").iterdir())
    assert gaps.write_report(registry, "late")["articles"] == 5


def test_cli_checks_git_ignore_is_reproducible_and_refuses_overwrite(gaps, sample, monkeypatch, tmp_path, capsys):
    registry, _ = sample
    monkeypatch.setattr(gaps, "ROOT", tmp_path)
    args = ["--registry", str(registry), "--run"]
    folder = tmp_path / "artifacts/rag/wiki-guide-gaps"

    def not_ignored(path, root):
        assert path.parent == folder and root == tmp_path
        raise ValueError("unignored")

    monkeypatch.setattr(gaps, "require_ignored", not_ignored)
    assert gaps.main([*args, "unignored"]) == 1
    assert not folder.exists()
    monkeypatch.setattr(gaps, "require_ignored", lambda *_: None)
    for run in ("first", "second"):
        assert gaps.main([*args, run]) == 0
    assert gaps.main([*args, "first"]) == 1
    assert {item.name for item in (folder / "first").iterdir()} == {"summary.json", "queue.jsonl", "withdrawal.jsonl"}
    for path in (folder / "first").iterdir():
        assert path.read_bytes() == (folder / "second" / path.name).read_bytes()
    out = capsys.readouterr().out
    assert "not_assessed" in out and _PREFIX not in out and registry.name not in out
