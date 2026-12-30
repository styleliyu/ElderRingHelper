"""Synthetic safety checks for the optional local browser runner."""
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import smoke_wiki_browser as smoke


pytestmark = pytest.mark.synthetic_contract
ORIGIN = "http://127.0.0.1:5198"


def test_map_pagination_keeps_one_representative_per_article_across_pages() -> None:
    first = smoke.grouped_articles([{"article": "a", "clues": 1}, {"article": "b", "clues": 1}], 2)
    assert smoke.grouped_articles([{"article": "c", "clues": 1}], 1, first) == {"c"}
    with pytest.raises(smoke.CheckFailed, match="duplicate_or_missing_map_item"):
        smoke.grouped_articles([{"article": "b", "clues": 1}], 1, first)
    assert first == {"a", "b"}


def test_shadow_view_counts_original_anchors_at_edges_and_excludes_other_layers() -> None:
    regions = [
        {"id": "Ancient Ruins", "total": 3}, {"id": "Rauh Base", "total": 7},
        {"id": "Limgrave", "total": 91}, {"id": "Abyssal", "total": 18},
    ]
    assert smoke.visible_shadow_regions(regions, [4440, 4680, 4670, 4920]) == ("Ancient Ruins|Rauh Base", 10)
    assert smoke.visible_shadow_regions(regions, [3035, 1864, 7914, 7804]) == ("Abyssal|Ancient Ruins|Rauh Base", 28)
    with pytest.raises(smoke.CheckFailed, match="missing_visible_regions"):
        smoke.visible_shadow_regions(regions, [4441, 4680, 4670, 4920])


def test_quest_text_mention_is_not_a_reward_and_preserves_language() -> None:
    stage = "er:quest:millicent:stage:s7"
    mention = {
        "stage_id": stage, "display_order": 7, "relation": "text_mention", "evidence_level": "guide",
        "mention_fields": ["next"], "mention_languages": ["zh"], "characters": [{"member_id": smoke.MILLICENT}],
    }
    data = {"mentions": [mention], "items": [{"stage_id": "another:step"}]}
    assert smoke.mention_anchor(data, 7, ["zh"]) == "quest-stage-" + stage
    with pytest.raises(smoke.CheckFailed, match="wrong_item_mention"):
        smoke.mention_anchor(data, 7, ["zh", "en"])
    with pytest.raises(smoke.CheckFailed, match="mention_promoted_to_reward"):
        smoke.mention_anchor({**data, "items": [{"stage_id": stage}]}, 7, ["zh"])


@pytest.mark.parametrize(("rows", "reason"), [
    ([], "wrong_grouped_page_size"),
    ([{"article": "", "clues": 1}], "duplicate_or_missing_map_item"),
    ([{"article": "a", "clues": 1}] * 2, "duplicate_or_missing_map_item"),
    ([{"article": "a", "clues": 0}], "wrong_representative_count"),
    ([{"article": "a", "clues": 2}], "wrong_representative_count"),
])
def test_grouped_map_cannot_hide_missing_or_repeated_rows(rows: list[dict], reason: str) -> None:
    with pytest.raises(smoke.CheckFailed, match=reason):
        smoke.grouped_articles(rows, 1)


def test_step_link_requires_actual_stage_id_even_when_order_differs() -> None:
    marker = "quest-stage-er:quest:example:stage:"
    link = "#/entry/er%3Anpc%3A1?anchor=quest-stage-er%3Aquest%3Aexample%3Astage%3As99"
    assert smoke.reading_target(link, marker + "s99") == "er:npc:1"
    with pytest.raises(smoke.CheckFailed, match="wrong_reading_target"):
        smoke.reading_target(link, marker + "s9")


def test_search_card_preserves_grouped_article_and_exact_member_separately() -> None:
    smoke.check_search_card("place:1", "#/entry/place%3A2", "place:1", "place:2")
    smoke.check_search_card("item:1", "#/entry/item%3A1", "item:1", "item:1")
    with pytest.raises(smoke.CheckFailed, match="wrong_result_article"):
        smoke.check_search_card("place:2", "#/entry/place%3A2", "place:1", "place:2")


@pytest.mark.parametrize("href", [
    None, "#/entry/place%3A1", "#/entry/place%3A20", "#/entry/place%3A2?anchor=section-geography",
    "https://example.invalid/#/entry/place%3A2",
])
def test_direct_search_rejects_missing_or_inexact_member_links(href: str | None) -> None:
    with pytest.raises(smoke.CheckFailed, match="wrong_result_member"):
        smoke.check_search_card("place:1", href, "place:1", "place:2")


def test_reading_links_require_the_exact_article_section_and_mention() -> None:
    link = "#/entry/example%3Abook?anchor=section-overview&mention=example%3Aplace"
    assert smoke.reading_target(link, "section-overview", mention="example:place") == "example:book"
    with pytest.raises(smoke.CheckFailed, match="wrong_mention_target"):
        smoke.reading_target(link, "section-overview", mention="example:other")
    with pytest.raises(smoke.CheckFailed, match="wrong_reading_target"):
        smoke.reading_target(link, "section-relations")
    with pytest.raises(smoke.CheckFailed, match="wrong_reading_target"):
        smoke.reading_target("https://example.invalid/" + link, "section-overview")


@pytest.mark.parametrize("query", [
    "anchor=other&record=shop%3A4&edition=a%2Bb",
    "anchor=section-acquisition&record=shop%3A41&edition=a%2Bb",
    "anchor=section-acquisition&record=shop%3A4&record=&edition=a%2Bb",
    "anchor=section-acquisition&record=shop%3A4&edition=a+b",
    "anchor=section-acquisition&record=shop%3A4&edition=a%2Bb&edition=other",
    "anchor=section-acquisition&record=shop%3A4&edition=",
    "anchor=section-acquisition&edition=a%2Bb",
])
def test_record_links_reject_missing_conflicting_or_misencoded_identifiers(query: str) -> None:
    with pytest.raises(smoke.CheckFailed):
        smoke.record_target("#/entry/example%3Aitem?" + query, "shop:4", "a+b")


def test_record_links_bind_member_key_and_edition_after_decoding() -> None:
    url = "#/entry/example%3Aitem?record=shop%3A4&anchor=section-acquisition&edition=a%2Bb"
    assert smoke.record_target(url, "shop:4", "a+b") == "example:item"
    with pytest.raises(smoke.CheckFailed, match="wrong_record_edition"):
        smoke.record_target(url, "shop:4", None)


@pytest.fixture
def collection_data() -> dict:
    items = [
        {"slug": "legendary-" + group, "target": count,
         "chapters": [{"entries": [f"{group}:{i}" for i in range(count)]}]}
        for group, count in (("armaments", 9), ("spirit-ashes", 6), ("talismans", 8), ("spells", 7))
    ]
    items.append({"slug": "ancient-dragon-lightning", "target": 0,
                  "chapters": [{"entries": ["armaments:8"]}, {"entries": ["other"]}]})
    return {"dataset_id": "eldenring", "build_id": "example", "items": items}


def test_collection_entries_can_overlap_across_topics_but_not_between_chapters(collection_data: dict) -> None:
    index = smoke.collection_index(collection_data)
    assert index["legendary-armaments"][-1] == index["ancient-dragon-lightning"][0]
    collection_data["items"][-1]["chapters"][1]["entries"].append("armaments:8")
    with pytest.raises(smoke.CheckFailed, match="invalid_collection_entries"):
        smoke.collection_index(collection_data)


@pytest.mark.parametrize(("patch", "error"), [
    ({"target": 0}, "wrong_legendary_groups"),
    ({"target": 8}, "incomplete_collection"),
    ({"slug": "legendary-spells"}, "invalid_collection_entries"),
    ({"target": 1, "chapters": [{"entries": ["a"]}]}, "missing_armament_topics"),
])
def test_legendary_sets_need_unique_slugs_and_complete_members(collection_data: dict, patch: dict, error: str) -> None:
    collection_data["items"][0].update(patch)
    with pytest.raises(smoke.CheckFailed, match=error):
        smoke.collection_index(collection_data)


def test_topic_counts_distinguish_rewards_from_exchange_pairs_and_records() -> None:
    reward = {
        "entity_id": "article",
        "acquisitions": [
            {"member_id": "variant", "acquisition_id": "shop-1"},
            {"member_id": "variant", "acquisition_id": "shop-2"},
        ],
    }
    groups = [{"name": "material A", "rewards": [reward]}, {"name": "material B", "rewards": [reward]}]
    data = {
        "id": "remembrances", "dataset_id": "eldenring", "build_id": "example", "availability": "available",
        "total": 2, "article_total": 1, "relation_total": 2, "items": groups,
    }
    assert smoke.topic_counts(data, "remembrances") == (2, 1, 2)
    assert smoke.exchange_target(groups) == ("material B", "article", "variant", "shop-1")
    with pytest.raises(smoke.CheckFailed, match="topic_count_mismatch"):
        smoke.topic_counts({**data, "relation_total": 4}, "remembrances")
    with pytest.raises(smoke.CheckFailed, match="missing_exchange"):
        smoke.exchange_target([{"name": "material", "rewards": [{"acquisitions": []}]}])


def test_choice_target_uses_the_filtered_stage_and_supports_exclusive_only_topics() -> None:
    actor = {"entity_id": "character", "member_id": "character-member"}
    optional = {"kind": "exclusive", "target": {"stage_id": "option", "display_order": 6}}
    failure = {"kind": "failure", "target": {"stage_id": "missed", "display_order": 13}}
    groups = [{"characters": [actor], "choices": [optional]}, {"characters": [actor], "choices": [optional, failure]}]
    data = {
        "id": "quest-choices", "dataset_id": "eldenring", "build_id": "example", "availability": "available",
        "total": 2, "article_total": 1, "relation_total": 3, "items": groups,
    }
    assert smoke.topic_counts(data, "quest-choices") == (2, 1, 3)
    assert smoke.choice_target(groups) == ("failure", groups[1], failure["target"])
    assert smoke.choice_target(groups[:1]) == ("exclusive", groups[0], optional["target"])
    with pytest.raises(smoke.CheckFailed, match="missing_choice"):
        smoke.choice_target([{"choices": []}])
    with pytest.raises(smoke.CheckFailed, match="invalid_choice"):
        smoke.choice_target([{"characters": [], "choices": [failure]}])


@pytest.mark.parametrize("patch", [
    {"availability": "no_data"}, {"id": "remembrances"}, {"dataset_id": "other"}, {"build_id": ""},
    {"items": []}, {"items": [{}]}, {"article_total": 0}, {"total": True}, {"relation_total": 2},
])
def test_missing_or_inconsistent_topic_must_not_pass(patch: dict) -> None:
    data = {
        "id": "quest-choices", "dataset_id": "eldenring", "build_id": "example", "availability": "available",
        "total": 1, "article_total": 1, "relation_total": 1,
        "items": [{"characters": [{"entity_id": "sample"}], "choices": [{"kind": "failure"}]}],
    }
    with pytest.raises(smoke.CheckFailed):
        smoke.topic_counts({**data, **patch}, "quest-choices")


def test_topic_probe_checks_home_tile_and_reports_only_verified_totals(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(Error=ConnectionError))
    browser = Mock()
    page = browser.new_context.return_value.new_page.return_value
    page.evaluate.return_value = 320
    page.url = ORIGIN + "/ui/#/topic/quest-choices"
    page.locator.return_value.count.return_value = 1
    tile = page.locator.return_value
    label = tile.locator.return_value
    label.inner_text.return_value = "支线分歧与错过"
    label.count.return_value = 0
    tile.evaluate.return_value = "#/topic/remembrances"
    response = Mock()
    response.json.return_value = {
        "id": "quest-choices", "dataset_id": "eldenring", "build_id": "private edition",
        "availability": "available", "total": 1, "article_total": 1, "relation_total": 2,
        "items": [{"characters": [{"entity_id": "private character"}], "choices": [
            {"kind": "failure"}, {"kind": "exclusive"},
        ]}],
    }
    page.expect_response.side_effect = lambda _: nullcontext(SimpleNamespace(value=response))
    monkeypatch.setitem(smoke.SCENARIOS, "test_topic", lambda probe: smoke.open_topic(probe, "quest-choices"))
    wrong = smoke.run_case(browser, 320, 5198, "test_topic", 1000)
    assert not wrong["ok"] and wrong["failure"] == "wrong_topic_tile"
    tile.evaluate.return_value = "#/topic/quest-choices"
    outdated = smoke.run_case(browser, 320, 5198, "test_topic", 1000)
    assert not outdated["ok"] and outdated["failure"] == "wrong_topic_tile"
    label.inner_text.return_value = "人物支线"
    tile.evaluate.return_value = "#/topic/remembrances"
    mismatch = smoke.run_case(browser, 320, 5198, "test_topic", 1000)
    assert not mismatch["ok"] and mismatch["failure"] == "wrong_topic_tile"
    tile.evaluate.return_value = "#/topic/quest-choices"
    label.count.return_value = 1
    extra = smoke.run_case(browser, 320, 5198, "test_topic", 1000)
    assert not extra["ok"] and extra["failure"] == "redundant_topic_counts"
    label.count.return_value = 0
    response.json.return_value["relation_total"] = 1
    stale = smoke.run_case(browser, 320, 5198, "test_topic", 1000)
    assert not stale["ok"] and "topic_groups" not in stale
    response.json.return_value["relation_total"] = 2
    tile.click.reset_mock()
    result = smoke.run_case(browser, 320, 5198, "test_topic", 1000)
    assert result["ok"]
    assert tile.click.call_count == 2
    page.locator.assert_any_call('.quest-tabs a[href="#/topic/quest-choices?view=choices"]')
    assert (result["topic_groups"], result["topic_articles"], result["topic_relations"]) == (1, 1, 2)
    assert "private" not in json.dumps([wrong, outdated, mismatch, extra, stale, result])


def test_location_target_distinguishes_display_order_and_character_from_stage_id() -> None:
    row = {
        "location_id": smoke.LATENNA_PLACE, "stage_id": smoke.LATENNA_STAGE, "display_order": 5,
        "relation": "stage_location", "characters": [{"member_id": smoke.LATENNA}],
        "evidence_level": "reviewed_derivation", "mention_languages": [],
    }
    data = {
        "dataset_id": "eldenring", "build_id": "example", "entity_id": smoke.LATENNA_PLACE,
        "availability": "available", "total": 1, "items": [row],
    }
    assert smoke.quest_place_target(data, smoke.LATENNA_PLACE) == (smoke.LATENNA, smoke.LATENNA_STAGE, 5)
    for patch in ({"display_order": 99}, {"characters": []}, {"mention_languages": ["en"]},
                  {"relation": "text_mention"}, {"evidence_level": "guide"}):
        with pytest.raises(smoke.CheckFailed, match="wrong_place_evidence"):
            smoke.quest_place_target({**data, "items": [{**row, **patch}]}, smoke.LATENNA_PLACE)


def test_an_english_step_mention_cannot_double_as_an_actual_location() -> None:
    row = {
        "location_id": smoke.DLC_MENTION, "scope": "dlc", "stage_id": "example:step", "display_order": 2,
        "relation": "text_mention", "characters": [{"member_id": "example:actor"}],
        "evidence_level": "guide", "mention_languages": ["en"],
    }
    data = {
        "dataset_id": "eldenring", "build_id": "example", "entity_id": smoke.DLC_MENTION,
        "availability": "available", "total": 1, "items": [row],
    }
    assert smoke.quest_place_target(data, smoke.DLC_MENTION) == ("example:actor", "example:step", 2)
    for patch in ({"mention_languages": ["zh"]}, {"scope": "base_game"}, {"relation": "stage_location"}):
        with pytest.raises(smoke.CheckFailed, match="wrong_place_evidence"):
            smoke.quest_place_target({**data, "items": [{**row, **patch}]}, smoke.DLC_MENTION)
    mixed = {**data, "total": 2, "items": [row, {**row, "relation": "stage_location"}]}
    with pytest.raises(smoke.CheckFailed, match="mention_promoted_to_location"):
        smoke.quest_place_target(mixed, smoke.DLC_MENTION)


@pytest.fixture
def grease_index() -> dict:
    return {
        "dataset_id": "eldenring", "build_id": "example", "game_version": "test", "source_revision": "sample",
        "entity_id": smoke.FIRE_GREASE, "context": "shared", "upgrade_level": 0, "hand": "unspecified",
        "availability": "available", "total": 1, "items": [{
            "member_id": smoke.SWORD, "entity_id": smoke.SWORD, "affinities": ["heavy"], "weapon_type": 5,
        }],
    }


@pytest.mark.parametrize("patch", [
    {"weapon_type": 14}, {"affinities": ["standard", "heavy"]}, {"member_id": "other"},
])
def test_grease_result_must_reopen_the_filtered_weapon_member(grease_index: dict, patch: dict) -> None:
    assert smoke.enchantment_target(grease_index) == smoke.SWORD
    grease_index["items"][0].update(patch)
    with pytest.raises(smoke.CheckFailed, match="wrong_enchantable_selection"):
        smoke.enchantment_target(grease_index)


@pytest.mark.parametrize(("affinity", "level", "enabled"), [("heavy", 0, True), ("heavy", 12, True), ("fire", 12, False)])
def test_enchantment_checks_the_exact_build_revision_configuration_and_reverse_link(
    grease_index: dict, affinity: str, level: int, enabled: bool,
) -> None:
    conditions = {
        "source_revision": "sample", "member_id": smoke.SWORD, "can_enchant": enabled,
        "links": [{"id": smoke.FIRE_GREASE}] if enabled else [],
    }
    data = {
        "dataset_id": "eldenring", "build_id": "example", "game_version": "test", "context": "shared",
        "entity_id": smoke.SWORD, "affinity": affinity, "upgrade_level": level,
        "availability": "available", "conditions": conditions,
    }
    args = grease_index, smoke.SWORD, affinity, level, enabled
    smoke.check_enchantment(data, *args)
    for patch in ({"build_id": "old"}, {"affinity": "standard"}, {"upgrade_level": level + 1},
                  {"conditions": {**conditions, "source_revision": "different"}}):
        with pytest.raises(smoke.CheckFailed, match="wrong_effect_configuration"):
            smoke.check_enchantment({**data, **patch}, *args)
    conditions["links"] = [] if enabled else [{"id": smoke.FIRE_GREASE}]
    with pytest.raises(smoke.CheckFailed, match="wrong_enchantment"):
        smoke.check_enchantment(data, *args)


def test_selected_member_requires_matching_stat_and_unambiguous_article_variant() -> None:
    variants = [{"entity_id": "base", "label": "plain"}, {"entity_id": "altered", "label": "special"}]
    stats = [{"upgrade_level": 12, "affinity": "special"}]
    detail = {
        "entry": {"entity_id": "base"},
        "weapon_affinities": {"canonical_entity_id": "base", "variants": variants},
        "sections": [{"kind": "weapon", "data": {"stats": stats}}],
    }
    assert smoke.selected_member(detail, "base", 12, "special") == "altered"
    assert smoke.selected_member(detail, "altered", 12, "special") is None
    assert smoke.selected_member(detail, "base", 12, "plain") is None
    assert smoke.selected_member(detail, "base", 11, "special") is None
    assert smoke.selected_member({}, "base", 12, "special") is None
    variants.append({"entity_id": "ambiguous", "label": "special"})
    assert smoke.selected_member(detail, "base", 12, "special") is None
    variants.pop()
    stats.append({"upgrade_level": 13, "affinity": "special"})
    assert smoke.selected_member(detail, "base", 12, "special") is None


def test_configured_detail_must_load_the_requested_member_from_the_correct_library() -> None:
    page = Mock()
    page.url = ORIGIN + "/ui/?dataset=other#/entry/example%3Aarticle?upgrade=12"
    page.evaluate.return_value = 320
    probe = smoke.Probe(page, 5198, 320)
    probe.requests["/datasets/other/v1/entries/example:article/detail"] = 1
    probe.requests["/v1/entries/example:variant/detail"] = 1
    with pytest.raises(smoke.CheckFailed, match="detail_not_loaded"):
        probe.check_detail("example:article", "other", requested="example:variant")
    probe.requests["/datasets/other/v1/entries/example:variant/detail"] = 1
    probe.check_detail("example:article", "other", requested="example:variant")
    page.url = ORIGIN + "/ui/?dataset=other#/entry/example%3Aanother"
    with pytest.raises(smoke.CheckFailed, match="wrong_article"):
        probe.check_detail("example:article", "other", requested="example:variant")


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/ui/"),
    ("GET", "/v1/entries/a%3Ab/detail"),
    ("POST", "/v1/catalog"),
    ("POST", "/v1/entries/summary"),
    ("POST", "/v1/wearable-effects"),
    ("POST", "/datasets/some-library/v1/search?a=1"),
    ("POST", "/datasets/some-library/v1/entry-suggestions"),
])
def test_permits_same_origin_read_operations(method: str, path: str) -> None:
    assert smoke.allowed(ORIGIN + path, method, 5198)


@pytest.mark.parametrize(("method", "url"), [
    ("GET", "https://example.invalid/"),
    ("GET", "http://127.0.0.1:5198@example.invalid/ui/"),
    ("GET", "http://localhost:5198/ui/"),
    ("GET", "http://127.0.0.1:8937/v1/datasets"),
    ("GET", "http://[invalid/"),
    ("GET", "file:///tmp/example"),
    ("GET", ORIGIN + "/datasets/other/v1/entry%2Dfeedback/"),
    ("POST", ORIGIN + "/v1/entry-feedback"),
    ("POST", ORIGIN + "/v1/site-feedback?path=/v1/catalog"),
    ("POST", ORIGIN + "/v1/answer"),
    ("POST", ORIGIN + "/datasets/other/v1/wearable-effects"),
    ("POST", ORIGIN + "/v1/wearable-effects?path=/v1/catalog"),
    ("POST", ORIGIN + "/v1/wearable-effects/other"),
    ("POST", ORIGIN + "/v1/catalog/../site-feedback"),
    ("POST", ORIGIN + "/datasets/a%2Fb/v1/catalog"),
    ("DELETE", ORIGIN + "/v1/catalog"),
])
def test_denies_requests_before_fetch(method: str, url: str) -> None:
    probe = smoke.Probe(Mock(), 5198, 320)
    route = Mock()
    route.request.url = url
    route.request.method = method
    probe.intercept(route)
    route.fetch.assert_not_called()
    route.abort.assert_called_once()
    assert probe.errors == {"blocked": 1}
    assert not probe.requests


@pytest.mark.parametrize(("status", "errors"), [
    (200, {}), (302, {"redirect": 1}), (307, {"redirect": 1}), (503, {"http_503": 1}),
])
def test_interception_never_follows_redirects(status: int, errors: dict[str, int]) -> None:
    probe = smoke.Probe(Mock(), 5198, 320)
    route = Mock()
    route.request.url = ORIGIN + "/v1/entries/a%3Ab/detail?query=private"
    route.request.method = "GET"
    response = route.fetch.return_value
    response.status = status
    probe.intercept(route)
    route.fetch.assert_called_once_with(max_redirects=0)
    response.dispose.assert_called_once()
    if 300 <= status < 400:
        route.abort.assert_called_once()
        route.fulfill.assert_not_called()
    else:
        route.fulfill.assert_called_once_with(response=response)
    assert probe.requests == {"/v1/entries/a:b/detail": 1}
    assert probe.errors == errors


def test_server_restart_reports_only_a_failure_code() -> None:
    probe = smoke.Probe(Mock(), 5198, 320)
    route = Mock()
    route.request.url = ORIGIN + "/ui/"
    route.request.method = "GET"
    route.fetch.side_effect = OSError("private connection details")
    probe.intercept(route)
    route.abort.assert_called_once()
    assert probe.errors == {"connection_failed": 1}


def test_case_errors_omit_page_contents_and_private_request_details(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(Error=ConnectionError))
    browser = Mock()
    context = browser.new_context.return_value

    def failure(probe: smoke.Probe) -> None:
        probe.step = "matrix.reload"
        probe.requests["/v1/entries/private/matrix"] += 1
        raise AssertionError("private page excerpt")

    monkeypatch.setitem(smoke.SCENARIOS, "example", failure)
    result = smoke.run_case(browser, 390, 5198, "example", 1000)
    assert result == {
        "width": 390, "case": "example", "step": "matrix.reload", "failure": "AssertionError",
        "ok": False, "errors": {}, "language_switches": 0, "api_requests": 1, "matrix_requests": 1,
    }
    assert browser.new_context.call_args.kwargs["service_workers"] == "block"
    context.route.assert_called_once()
    context.route_web_socket.assert_called_once()
    context.unroute_all.assert_called_once_with(behavior="wait")
    context.close.assert_called_once()


def test_optional_cases_use_isolated_contexts_and_private_aggregate_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setattr(smoke, "ROOT", root)
    engine = Mock()
    browser = engine.chromium.launch.return_value
    browser.version = "test-browser"
    api = SimpleNamespace(Error=ConnectionError, expect=Mock(), sync_playwright=lambda: nullcontext(engine))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)

    def localized(probe: smoke.Probe) -> None:
        probe.language("en")
        probe.requests["/v1/entries/private/relations"] += 1

    def provided(probe: smoke.Probe) -> None:
        probe.provided_counts = (3, 8)
        probe.requests["/v1/entries/private/provided-items"] += 1

    monkeypatch.setitem(smoke.SCENARIOS, "star", localized)
    monkeypatch.setitem(smoke.SCENARIOS, "provided", provided)
    report = "artifacts/rag/browser/summary.json"
    assert smoke.main(["--case", "star", "--case", "provided", "--timeout", "15", "--report", report]) == 0
    raw = (root / report).read_text(encoding="utf-8")
    assert "private" not in raw + capsys.readouterr().out
    data = json.loads(raw)
    assert data["timeout_seconds"] == 15
    api.expect.set_options.assert_called_once_with(timeout=15000)
    assert data["passed"] == data["total"] == 10
    assert [(case["width"], case["case"]) for case in data["cases"]] == [
        (width, name) for width in (320, 390, 959, 960, 1440) for name in ("star", "provided")
    ]
    for case in data["cases"]:
        assert case["api_requests"] == 1
        assert case["language_switches"] == int(case["case"] == "star")
        if case["case"] == "provided":
            assert (case["provided_items"], case["provided_records"]) == (3, 8)
        else:
            assert "provided_records" not in case
    assert browser.new_context.call_count == browser.new_context.return_value.close.call_count == 10
    browser.close.assert_called_once()


def test_report_stays_under_private_root_and_refuses_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setattr(smoke, "ROOT", root)
    local = Path("artifacts/rag/browser")
    target = smoke.report_path(local / "report.json")
    assert target == root / local / "report.json"
    target.parent.mkdir(parents=True)
    target.write_text("original", encoding="utf-8")
    for invalid in [target, local / "report.txt", local / ".." / "new.json", Path("report.json")]:
        with pytest.raises(ValueError):
            smoke.report_path(invalid)
    assert target.read_text(encoding="utf-8") == "original"
