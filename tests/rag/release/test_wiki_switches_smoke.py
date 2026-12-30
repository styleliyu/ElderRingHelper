"""Synthetic checks for the local cross-library browser runner."""
from collections import Counter
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import smoke_wiki_switches as switches


pytestmark = pytest.mark.synthetic_contract


def test_switch_reports_use_new_directories_inside_the_local_artifact_root(tmp_path, monkeypatch):
    monkeypatch.setattr(switches.smoke, "ROOT", tmp_path)
    root = tmp_path / "artifacts/rag"
    target = root / "run1/switches"
    assert switches.report_directory(target.relative_to(tmp_path)) == target
    assert target.is_dir()
    for invalid in (target, root, tmp_path / "outside", root / "../outside"):
        with pytest.raises(ValueError):
            switches.report_directory(invalid)
    assert not (tmp_path / "outside").exists()
    assert not (root.parent / "outside").exists()


@pytest.fixture
def books() -> dict:
    return {key: {
        "id": key, "api_prefix": switches.prefix(key), "available": True,
        "capabilities": {"detail": True, "catalog": True}, "release": {"release": "edition"},
        "mod_collection": {"items": 1} if key in switches.GUIDES else None,
    } for key in switches.LIBRARIES}


def test_all_directed_pairs_have_separate_controls_and_no_self_switch() -> None:
    ids = list(switches.LIBRARIES)
    jobs = list(switches.jobs(ids, ids))
    pairs = [(a, b) for a, targets, case, _ in jobs if case == "pair" for b in targets]
    assert len(pairs) == len(set(pairs)) == 90
    assert set(pairs) == {(a, b) for a in ids for b in ids if a != b}
    assert [case for _, _, case, _ in jobs if case != "pair"] == ["missing", "replacement", "original"]
    assert list(switches.jobs(["eldenring"], ["eldenring"])) == []


def test_registry_requires_all_and_only_the_ten_real_library_ids(books: dict) -> None:
    rows = list(books.values())
    assert switches.registry({"default": switches.BASE, "datasets": rows}) == books
    for wrong in (rows[:-1], rows + rows[:1], rows + [{"id": "private"}]):
        with pytest.raises(switches.Unverified, match="registry_mismatch"):
            switches.registry({"default": switches.BASE, "datasets": wrong})


@pytest.mark.parametrize("patch", [
    {"api_prefix": ""}, {"available": False}, {"capabilities": {"detail": True}},
    {"release": {}}, {"mod_collection": {"items": 0}},
])
def test_an_unavailable_target_is_never_reported_as_missing(books: dict, patch: dict) -> None:
    guide = switches.smoke.GUIDE
    books[guide].update(patch)
    with pytest.raises(switches.Unverified, match="library_unavailable"):
        switches.destination(books, switches.BASE, guide, {})


@pytest.mark.parametrize("reverse", [False, True])
def test_only_a_matching_direction_and_edition_can_authorize_a_replacement(books: dict, reverse: bool) -> None:
    source, target = switches.BASE, switches.smoke.GUIDE
    if reverse:
        source, target = target, source
    row = {"dataset": target, "direction": "replaces" if reverse else "replaced_by",
           "entity_id": "example", "version": "edition"}
    detail = {"replacements": [row]}
    assert switches.destination(books, source, target, detail) == "example"
    assert switches.destination(books, source, "convergence", detail) is None
    for invalid in ([row, row], [{**row, "version": "old"}], [{**row, "direction": "same_name"}]):
        with pytest.raises(switches.Unverified, match="ambiguous_or_stale_replacement"):
            switches.destination(books, source, target, {"replacements": invalid})
    for owner in (source, target):
        books[owner]["capabilities"]["dataset_comparison"] = True
    with pytest.raises(switches.Unverified, match="comparison_requires_review"):
        switches.destination(books, source, target, {})


@pytest.mark.parametrize("change", [
    {}, {"dataset_id": "another"}, {"paired_dataset_id": "another"}, {"paired_name_en": " "},
    {"paired_name_zh": None}, {"status": "removed"}, {"paired_entity_id": "er:weapon:42?level=2"},
])
def test_switch_distinguishes_citation_from_verified_replacement(books: dict, change: dict) -> None:
    item = {"dataset_id": "convergence", "paired_dataset_id": switches.BASE, "status": "modified",
            "paired_entity_id": "er:weapon:42", "paired_name_zh": "弓", "paired_name_en": "Bow", **change}
    section = {"kind": "dataset_diff", "availability": "partial", "data": item}
    detail = {"sections": [section]}
    assert switches.destination(books, "convergence", switches.BASE, detail) is None
    assert switches.citation("convergence", switches.BASE, detail) == (None if change else ("er:weapon:42", "弓"))
    assert switches.citation("convergence", switches.smoke.GUIDE, detail) is None
    assert switches.citation(switches.smoke.GUIDE, switches.BASE, detail) is None
    with pytest.raises(switches.Unverified, match="ambiguous_citation"):
        switches.citation("convergence", switches.BASE, {"sections": [section, section]})


def test_no_match_message_tracks_the_target_library(books: dict) -> None:
    guide = dict(books[switches.smoke.GUIDE], scope="excerpt")
    assert "图鉴暂无已核实的替换记录" in switches.no_match_message(guide)
    assert "暂无可靠的对应词条" in switches.no_match_message(books[switches.BASE])
    guide["capabilities"]["catalog_names_only"] = True
    assert "只提供名称" in switches.no_match_message(guide)


def test_source_reads_track_every_detail_including_related_mechanics() -> None:
    book, sample = "erte-guide", "er:mechanic:erte-guide-one"
    base = "/datasets/erte-guide/v1/entries/"
    own = base + sample + "/detail"
    reads = Counter({own: 1, "/v1/datasets": 1})
    assert switches.source_reads_only(reads, book, sample)
    for item in ("two", "three", "four"):
        reads[base + "er:mechanic:erte-guide-" + item + "/detail"] += 1
    assert switches.source_reads_only(reads, book, sample)
    for extra in (own, base + "er:mechanic:erte-guide-five/detail", base + "er:mechanic:erte-guide-two/detail"):
        assert not switches.source_reads_only(reads + Counter({extra: 1}), book, sample)
    for path in ("/v1/entries/er:mechanic:erte-guide-one/detail",
                 "/datasets/clever-guide/v1/entries/er:mechanic:clever-guide-two/detail",
                 base + "er:mechanic:clever-guide-two/detail", base + "er:weapon:4520000/detail"):
        assert not switches.source_reads_only(Counter({own: 1, path: 1}), book, sample)
    assert not switches.source_reads_only(Counter(), book, sample)


def test_base_weapon_only_allows_the_two_implicit_rule_reads_once():
    sample = "er:weapon:123"
    load = "/v1/entries/er:mechanic:vanilla-equip-load/detail"
    reads = Counter({f"/v1/entries/{sample}/detail": 1, load: 1,
                     "/v1/entries/er:mechanic:vanilla-weapon-scaling/detail": 1})
    assert switches.source_reads_only(reads, switches.BASE, sample)
    for extra in (load, "/datasets/convergence" + load, "/v1/entries/er:weapon:124/detail"):
        assert not switches.source_reads_only(reads + Counter({extra: 1}), switches.BASE, sample)


def test_summary_excludes_controls_failures_and_duplicates_from_pair_count() -> None:
    row = {"source": switches.BASE, "target": "convergence", "case": "pair",
           "width": 390, "status": "pass", "result": "retained_no_verified_match"}
    rows = [row, row, {**row, "case": "missing", "target": "other"},
            {**row, "target": "private", "status": "fail"}, {**row, "width": 1440, "status": "unverified"}]
    report = switches.summary(rows, [390, 1440], 5198)
    assert report["widths"]["390"]["distinct_passed_pairs"] == 1
    assert report["widths"]["390"]["controls"] == {"missing": 1}
    assert report["widths"]["1440"]["distinct_passed_pairs"] == 0
    assert report["full_pair_count_per_width"] == 90
    assert report["checks"] == {"pass": 3, "unverified": 1, "fail": 1}
    assert "private" not in json.dumps(report)


def test_base_citation_requires_one_explicit_diff_and_is_never_a_replacement(books: dict) -> None:
    source = "convergence"
    data = {"dataset_id": source, "paired_dataset_id": switches.BASE, "status": "modified",
            "paired_entity_id": "er:weapon:1", "paired_name_zh": "引用", "paired_name_en": "Citation"}
    section = {"kind": "dataset_diff", "availability": "partial", "data": data}
    detail = {"sections": [section]}
    assert switches.citation(source, switches.BASE, detail) == ("er:weapon:1", "引用")
    assert switches.destination(books, source, switches.BASE, detail) is None
    assert switches.citation(source, "the-hollow-throne", detail) is None
    assert switches.citation("the-hollow-throne", switches.BASE, detail) is None
    with pytest.raises(switches.Unverified, match="ambiguous_citation"):
        switches.citation(source, switches.BASE, {"sections": [section, section]})
    for patch in ({"paired_dataset_id": source}, {"status": "removed"}, {"paired_name_en": None},
                  {"paired_entity_id": "er:weapon:wrong"}, {"paired_name_zh": "  "}):
        invalid = {"sections": [{**section, "data": {**data, **patch}}]}
        assert switches.citation(source, switches.BASE, invalid) is None


@pytest.mark.parametrize("width", [390, 1440])
def test_switch_activates_the_visible_button_without_scrolling_the_sticky_header(width: int) -> None:
    page, button = Mock(), Mock()
    p = switches.smoke.Probe(page, 5198, width)
    button.bounding_box.return_value = {"x": 20, "y": 40, "width": 90, "height": 36}
    button.evaluate.return_value = False
    with pytest.raises(switches.smoke.CheckFailed, match="covered_action"):
        switches.activate(p, button)
    page.mouse.click.assert_not_called()
    page.touchscreen.tap.assert_not_called()
    button.evaluate.return_value = True
    switches.activate(p, button)
    button.click.assert_not_called()
    if width == 390:
        page.touchscreen.tap.assert_called_once_with(65, 58)
        page.mouse.click.assert_not_called()
    else:
        page.mouse.click.assert_called_once_with(65, 58)
        page.touchscreen.tap.assert_not_called()


def test_source_failure_preserves_local_guards_and_omits_private_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(Error=ConnectionError, expect=Mock()))
    browser = Mock()
    context = browser.new_context.return_value

    def fail(probe, *_):
        probe.step = "source_detail"
        probe.errors["connection_failed"] += 1
        raise AssertionError("private URL, body and source material")

    monkeypatch.setattr(switches, "read_source", fail)
    rows = switches.run_source(browser, 5198, 1200, 390, "eldenring", ["convergence", "erte-guide"])
    assert [item["status"] for item in rows] == ["fail", "unverified", "unverified"]
    assert rows[0]["errors"] == {"connection_failed": 1}
    assert "private" not in json.dumps(rows)
    assert browser.new_context.call_args.kwargs["service_workers"] == "block"
    assert context.route.call_args.args[1].__func__ is switches.smoke.Probe.intercept
    context.route_web_socket.assert_called_once()
    context.unroute_all.assert_called_once_with(behavior="wait")
    context.close.assert_called_once()


def test_report_counts_a_late_connection_failure_even_after_assertions_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(Error=ConnectionError, expect=Mock()))
    browser = Mock()
    context = browser.new_context.return_value

    def configure(probe, *_):
        context.unroute_all.side_effect = lambda **_: probe.errors.update(["connection_failed"])
        return {}, {"entry": {}}, "sample"

    monkeypatch.setattr(switches, "read_source", configure)
    monkeypatch.setattr(switches, "switch", lambda *_: "explicit_replacement")
    rows = switches.run_source(browser, 8937, 1200, 1440, "eldenring", ["onimusha-guide"], "replacement", "sample")
    assert rows[0]["status"] == "fail"
    assert rows[0]["errors"] == {"connection_failed": 1}


@pytest.mark.parametrize("argv", [
    ["--port", "443"], ["--source", "other"], ["--source", "erte-guide", "--target", "erte-guide"],
])
def test_runner_rejects_nonpreview_port_or_unplanned_pairs_before_launch(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        switches.main(argv)
    assert exc.value.code == 2
