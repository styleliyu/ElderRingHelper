"""Check public searches and request boundaries without starting a browser or service."""
from unittest.mock import Mock

import pytest

from scripts import smoke_wiki_public_reading as reading


pytestmark = pytest.mark.synthetic_contract
ORIGIN = "http://127.0.0.1:8957"
RANNI = reading.smoke.RANNI
CHARACTER = ORIGIN + "/v1/entries/er%3Anpc%3A110600"


@pytest.mark.parametrize("port", [8957, 8971, 8972, 8973])
def test_public_probe_pins_each_read_to_its_selected_loopback_port(port):
    root = f"http://127.0.0.1:{port}"
    assert reading.allowed(root + "/ui/", "GET", port)
    assert not reading.allowed(root + "/v1/site-feedback", "POST", port)
    assert not reading.allowed("http://127.0.0.1:443/ui/", "GET", 443)
    probe = reading.PublicProbe(Mock(), port, 390)
    probe.select_hilde()
    assert probe.pending_reads == {root + "/v1/entries/er%3Agoods%3A2203000/detail"}
    probe.select_guide(*reading.GUIDE_SAMPLES[0])
    assert probe.guide_prefix.startswith(root + "/datasets/")
    for other in set(reading.PORTS) - {port}:
        assert not reading.allowed(f"http://127.0.0.1:{other}/ui/", "GET", port)


@pytest.mark.parametrize(("method", "url"), [
    ("GET", "http://127.0.0.1:8958/ui/"),
    ("GET", "https://127.0.0.1:8957/ui/"),
    ("GET", ORIGIN + "@example.invalid/ui/"),
    ("GET", ORIGIN + "/v1/topics/collections"),
    ("GET", ORIGIN + "/v1/topics/collections/legendary-armaments/acquisitions"),
    ("GET", ORIGIN + "/ui/%2e%2e/v1/topics"),
    ("GET", CHARACTER + "/detail"),
    ("GET", CHARACTER + "/crafting?direction=both&limit=12"),
    ("POST", ORIGIN + "/v1/search"),
    ("POST", ORIGIN + "/v1/search?view=player&view=full"),
    ("POST", ORIGIN + "/v1/entry-feedback"),
    ("POST", ORIGIN + "/v1/site-feedback"),
    ("POST", ORIGIN + "/v1/answer"),
    ("PUT", ORIGIN + "/v1/catalog"),
])
def test_disallowed_reads_and_writes_are_aborted_before_fetch(method: str, url: str) -> None:
    probe = reading.PublicProbe(Mock(), reading.PORT, 320)
    route = Mock()
    route.request.method, route.request.url = method, url
    probe.intercept(route)
    route.fetch.assert_not_called()
    route.abort.assert_called_once_with()
    assert probe.errors == {"blocked": 1}


def test_public_guide_sample_never_unlocks_full_text_search_or_private_links() -> None:
    probe = reading.PublicProbe(Mock(), reading.PORT, 390)
    dataset, article = reading.GUIDE_SAMPLES[0]
    with pytest.raises(reading.smoke.CheckFailed, match="unexpected_guide"):
        probe.select_guide("other-guide", article)
    probe.select_guide(dataset, article)
    base = f"{ORIGIN}/datasets/{dataset}/v1/"
    path = base + "entries/" + article.replace(":", "%3A")
    for method, url in (("GET", path + "/mentions"), ("POST", base + "search"),
                        ("GET", path + "/detail?include=evidence"), ("GET", path + "/relations"),
                        ("POST", base + "entry-feedback"), ("GET", path + "/links")):
        route = Mock()
        route.request.method, route.request.url = method, url
        probe.intercept(route)
        route.fetch.assert_not_called()
        route.abort.assert_called_once_with()


def test_public_collection_redirect_is_never_followed() -> None:
    probe = reading.PublicProbe(Mock(), reading.PORT, 1440)
    route = Mock()
    route.request.method, route.request.url = "GET", ORIGIN + "/v1/reading/collections"
    route.fetch.return_value.status = 307
    probe.intercept(route)
    route.fetch.assert_called_once_with(max_redirects=0)
    route.abort.assert_called_once_with()
    route.fulfill.assert_not_called()
    assert probe.errors == {"redirect": 1}


def test_selected_character_reads_are_scoped_to_one_click() -> None:
    probe = reading.PublicProbe(Mock(), reading.PORT, 390)
    with pytest.raises(reading.smoke.CheckFailed, match="unexpected_character"):
        probe.select_character("er:npc:1")
    probe.select_character(RANNI)
    for url in (CHARACTER + "/relations", CHARACTER + "/detail?anchor=section-relations",
                CHARACTER + "/crafting?direction=both&limit=12",
                CHARACTER + "/crafting?direction=outputs&limit=12", ORIGIN + "/v1/entries/er%3Anpc%3A121600/detail"):
        route = Mock()
        route.request.method, route.request.url = "GET", url
        probe.intercept(route)
        route.fetch.assert_not_called()
        route.abort.assert_called_once_with()
    for url in (CHARACTER + "/detail", ORIGIN + "/v1/entries/er%3Agoods%3A8185/detail"):
        if "goods" in url:
            with pytest.raises(reading.smoke.CheckFailed, match="unexpected_mechanic"):
                probe.select_mechanic_item(RANNI)
            probe.select_mechanic_item("er:goods:8185")
        route = Mock()
        route.request.method, route.request.url = "GET", url
        route.fetch.return_value.status = 200
        probe.intercept(route)
        route.fulfill.assert_called_once_with(response=route.fetch.return_value)
        probe.intercept(route)
        route.fetch.assert_called_once_with(max_redirects=0)
        route.abort.assert_called_once_with()
    assert not probe.pending_reads


def test_hilde_read_is_single_use_and_never_unlocks_the_two_queelign_articles() -> None:
    probe = reading.PublicProbe(Mock(), reading.PORT, 390)
    probe.select_hilde()
    base = ORIGIN + "/v1/entries/"
    detail = base + "er%3Agoods%3A2203000/detail"
    for url in (base + "er%3Anpc%3A141300/detail", base + "er%3Agoods%3A2218000/detail",
                detail + "?include=evidence", detail.replace("8957", "8958")):
        route = Mock()
        route.request.method, route.request.url = "GET", url
        probe.intercept(route)
        route.fetch.assert_not_called()
        route.abort.assert_called_once_with()
    route = Mock()
    route.request.method, route.request.url = "GET", detail
    route.fetch.return_value.status = 200
    probe.intercept(route)
    route.fulfill.assert_called_once_with(response=route.fetch.return_value)
    probe.intercept(route)
    route.fetch.assert_called_once_with(max_redirects=0)
    route.abort.assert_called_once_with()
    assert not probe.pending_reads


def player_response() -> dict:
    return {
        "status": "ok",
        "groups": [{"results": [{"entity_id": RANNI, "hit_channels": ["relationship"]}]}],
        "weak_results": [],
    }


def test_public_results_follow_distinct_articles_instead_of_a_fixed_count() -> None:
    data = player_response()
    assert reading.public_articles(data, RANNI) == {RANNI}
    data["weak_results"] = [{"entity_id": "er:npc:1", "article_entity_id": RANNI}, {"entity_id": reading.BLAIDD}]
    articles = reading.public_articles(data, RANNI)
    assert articles == {RANNI, reading.BLAIDD}
    cards = [{"id": eid, "links": [reading.smoke.entry(eid)], "extra": False} for eid in articles]
    reading.check_result_cards(cards, articles, "魔女菈妮 Ranni the Witch")
    with pytest.raises(reading.smoke.CheckFailed, match="wrong_public_cards"):
        reading.check_result_cards(cards[:1], articles, "")
    with pytest.raises(reading.smoke.CheckFailed, match="missing_public_result"):
        reading.public_articles(data, reading.BLAIDD)


@pytest.mark.parametrize("field", ["evidence", "source_refs", "preview", "matched_fields", "structured_fact", "score"])
def test_secondary_hits_cannot_return_private_search_fields(field: str) -> None:
    data = player_response()
    data["weak_results"].append({"entity_id": reading.BLAIDD, field: "private"})
    with pytest.raises(reading.smoke.CheckFailed, match="private_result_fields"):
        reading.public_articles(data, RANNI)


@pytest.mark.parametrize("section", ["acquisition", "relationship_summary"])
def test_public_search_rejects_unavailable_chapters_in_the_response_and_links(section: str) -> None:
    data = player_response()
    data["groups"][0]["results"][0]["intent_section"] = section
    with pytest.raises(reading.smoke.CheckFailed, match="unsupported_chapter"):
        reading.public_articles(data, RANNI)
    href = reading.smoke.entry(RANNI)
    anchor = "section-acquisition" if section == "acquisition" else "section-relations"
    direct = href + "?anchor=" + anchor
    for links in ([direct], [href, direct]):
        with pytest.raises(reading.smoke.CheckFailed, match="not_plain_article"):
            reading.check_result_cards([{"id": RANNI, "links": links, "extra": False}], {RANNI}, "")


@pytest.mark.parametrize("text", ["召回证据", "Evidence", "intent_section", "er:npc:110600",
                                  "rel:blaidd:serves:ranni", "hit_channels", "score=0.93", "query plan"])
def test_internal_text_cannot_appear_in_public_results_or_accessible_labels(text: str) -> None:
    card = {"id": RANNI, "links": [reading.smoke.entry(RANNI)], "extra": False}
    with pytest.raises(reading.smoke.CheckFailed, match="private_result_text"):
        reading.check_result_cards([card], {RANNI}, text)


def test_unlabelled_card_prose_is_not_a_public_name() -> None:
    card = {"id": RANNI, "links": [reading.smoke.entry(RANNI)], "extra": True}
    with pytest.raises(reading.smoke.CheckFailed, match="unexpected_result_content"):
        reading.check_result_cards([card], {RANNI}, "魔女菈妮")


def test_topic_siblings_exclude_the_current_entry_and_never_cross_chapters() -> None:
    marais, grafted = reading.MARAIS, reading.GRAFTED
    expected = [(grafted, "武器", "剑骸大剑")]
    row = [reading.smoke.entry(grafted), "武器", "武器 剑骸大剑", grafted]
    reading.check_sibling_rows([grafted, marais], marais, expected, [row])
    for entries in ([grafted], [marais], [marais, marais, grafted], [grafted, grafted, marais],
                    [marais, reading.ALABASTER], [grafted, marais, reading.ALABASTER]):
        with pytest.raises(reading.smoke.CheckFailed, match="wrong_topic_chapter"):
            reading.check_sibling_rows(entries, marais, expected, [row])
    for actual in ([], [row, row], [[row[0] + "?anchor=section-acquisition", *row[1:]]],
                   [[reading.smoke.entry(marais), *row[1:]]]):
        with pytest.raises(reading.smoke.CheckFailed, match="wrong_topic_siblings"):
            reading.check_sibling_rows([grafted, marais], marais, expected, actual)


def test_same_name_chapter_links_keep_type_order_and_preview_identity() -> None:
    npc, ash, source = reading.QUEELIGN, reading.QUEELIGN_ASHES, reading.HILDE
    name = "Fire Knight Queelign"
    expected = [(npc, "Character", name), (ash, "Spirit Ash", name)]
    character = [reading.smoke.entry(npc), "Character", "Character " + name, npc]
    spirit = [reading.smoke.entry(ash), "Spirit Ash", "Spirit Ash " + name, ash]
    reading.check_sibling_rows([npc, ash, source], source, expected, [character, spirit])
    for actual in ([spirit, character], [character, character], [character], [character, [*spirit[:3], npc]],
                   [character, [spirit[0], *character[1:3], ash]], [character, [character[0], *spirit[1:]]]):
        with pytest.raises(reading.smoke.CheckFailed, match="wrong_topic_siblings"):
            reading.check_sibling_rows([npc, ash, source], source, expected, actual)


@pytest.fixture
def peer_source() -> dict:
    return {
        "entry": {"entity_id": reading.MARAIS}, "status": "found",
        "links": {"crafting": None, "relations": "/unused"},
        "sections": [{"kind": "acquisition", "availability": "no_data"}],
        "catalog_navigation": {"peers": [{"id": reading.ALABASTER}]},
    }


def test_peer_fixture_requires_a_unique_expected_destination(peer_source) -> None:
    reading.check_peer_source(peer_source)
    for peers in ([], [{"id": "different"}], [{"id": reading.ALABASTER}] * 2):
        peer_source["catalog_navigation"]["peers"] = peers
        with pytest.raises(reading.smoke.CheckFailed, match="missing_or_duplicate_peer"):
            reading.check_peer_source(peer_source)
    peer_source["entry"]["entity_id"] = reading.ALABASTER
    with pytest.raises(reading.smoke.CheckFailed, match="wrong_peer_source"):
        reading.check_peer_source(peer_source)


@pytest.mark.parametrize("source", [
    {"links": {"crafting": "/crafting"}},
    {"remembrance_rewards": [{"entity_id": "er:weapon:1"}]},
    {"sections": [{"kind": "acquisition", "availability": "partial", "data": {"records": [{}]}}]},
    {"sections": [{"kind": "drops", "availability": "available", "data": {"items": [{}]}}]},
])
def test_available_reverse_sources_cannot_stand_in_for_the_empty_case(peer_source, source) -> None:
    with pytest.raises(reading.smoke.CheckFailed, match="unexpected_reverse_source"):
        reading.check_peer_source({**peer_source, **source})


def test_guide_reverse_lookup_must_pair_each_visible_name_with_its_actual_target() -> None:
    detail = {"guide_links": [
        {"entity_id": "er:skill:sample-guide-wind", "name_zh": "风", "name_en": "Wind"},
        {"entity_id": "er:skill:sample-guide-rain", "name_zh": "雨", "name_en": "Rain"},
    ]}
    wind, rain = [reading.smoke.entry(link["entity_id"]) for link in detail["guide_links"]]
    reading.check_guide_targets(detail, "zh", [[rain, "雨"], [wind, "风"]])
    reading.check_guide_targets(detail, "en", [[wind, "Wind"], [rain, "Rain"]])
    for actual in ([], [[wind, "Wind"]], [[wind, "Wind"]] * 2, [[wind, "Rain"], [rain, "Wind"]],
                   [[wind, "风"], [rain, "雨"]]):
        with pytest.raises(reading.smoke.CheckFailed, match="wrong_guide_reverse_link"):
            reading.check_guide_targets(detail, "en", actual)
