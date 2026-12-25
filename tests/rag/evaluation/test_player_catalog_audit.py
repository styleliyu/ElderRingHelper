"""Synthetic public payloads and pages for the strict player catalog audit."""

from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from urllib.parse import unquote

import pytest


@pytest.fixture(scope="module")
def audit():
    script = Path(__file__).resolve().parents[3] / "scripts/audit_player_catalog_repair.py"
    spec = spec_from_file_location("audit_player_catalog_repair", script)
    assert spec and spec.loader
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _section(audit, section):
    entry = {"entity_id": "er:weapon:1", "entity_type": "weapon"}
    return audit._audit_detail_payload("test-mod", "er:weapon:1", {"entry": entry, "sections": [section]})


def _diff(audit, *rows):
    return _section(audit, {"kind": "dataset_diff", "availability": "available", "data": {"diff_items": list(rows)}})


def _reasons(result):
    return {row["reason"] for row in result["findings"]}


def test_recognizes_localized_public_fields_and_distinct_passive_effects(audit):
    first = {"field": "passive_effect", "label": "被动特效", "vanilla_value": None, "mod_value": "回复 0 点"}
    second = {**first, "mod_value": "增加防御"}
    numeric = {"field": "scaling.strength", "label": "Strength Scaling", "vanilla_value": 0, "mod_value": 1}
    result = _diff(audit, first, second, numeric)
    assert not _reasons(result)
    assert not result["unknown_diff_fields"] and not result["unknown_diff_labels"]
    assert "diff_duplicate_rows" in _reasons(_diff(audit, first, {**first, "delta": "变更"}))
    assert "diff_duplicate_rows" in _reasons(_diff(audit, numeric, {**numeric, "mod_value": 2}))
    assert _diff(audit, {**numeric, "label": "Unknown"})["unknown_diff_labels"] == ["Unknown"]
    assert _diff(audit, {**numeric, "field": "unlisted"})["unknown_diff_fields"] == ["unlisted"]


@pytest.mark.parametrize("value", ["效果（<?bleedATKpwr?>）", "Effect <?unknown?>", "&lt;?value?&gt;"])
def test_dynamic_values_fail_in_detail_and_ssr(audit, value):
    row = {"field": "passive_effect", "label": "Passive Effect", "mod_value": value}
    assert "diff_raw:dynamic_template" in _reasons(_diff(audit, row))
    assert "dynamic_template" in _ssr_reasons(audit, f"<main><p>{value}</p></main>")


def _ssr_reasons(audit, fragment):
    class Pages:
        def request(self, method, path):
            return 200, fragment.encode(), "text/html"

    result = audit._audit_ssr_pages(Pages(), "the-hollow-throne", ["er:weapon:1"])
    assert result["checked"] == 2 and not result["failed"]
    return {reason for row in result["hits"] for reason in row["reasons"]}


def test_ssr_checks_main_diff_title_and_header_but_not_navigation_or_ordinary_english(audit):
    nav = "<nav>法魂 Mod 目录 · Convergence Mod</nav>"
    body = "<main><p>Returns to life after a lifetime of service.</p><h2>与原版差异对照 · 2 项改动</h2>"
    table = "<table><tr><th>字段</th><th>游戏原版</th><th>重回巅峰 Mod（The Hollow Throne）</th><th>变化</th></tr></table></main>"
    assert not _ssr_reasons(audit, nav + body + table)
    assert "ssr_wrong_mod_label" in _ssr_reasons(audit, nav + body + table.replace("重回巅峰", "法魂"))
    assert "ssr_wrong_mod_label" in _ssr_reasons(audit, body.replace("与原版", "与法魂 Mod") + table)
    assert "ssr_wrong_mod_label" in _ssr_reasons(audit, "<main><h2>Diff vs. Convergence Mod</h2></main>")
    english = "<main><table><tr><th>Field</th><th>Base Game</th><th>The Hollow Throne Mod</th><th>Delta</th></tr></table></main>"
    assert not _ssr_reasons(audit, english)
    assert "ssr_wrong_mod_label" in _ssr_reasons(audit, english.replace("Hollow Throne", "Convergence"))
    assert "raw_param_sub_columns" in _ssr_reasons(audit, "<main>life = 20</main>")
    assert "raw_param_sub_columns" in _ssr_reasons(audit, "<main>lifeRate</main>")
    assert "raw_param_sub_columns" in _ssr_reasons(audit, "<main><td>life</td></main>")
    assert "diff_raw:raw_param_sub_columns" in _reasons(_diff(audit, {"field": "life", "mod_value": 2}))


def _acquisition(audit, record, availability="partial"):
    return _section(audit, {"kind": "acquisition", "availability": availability,
                            "source_refs": record.get("source_refs", []), "data": {"records": [record]}})


@pytest.mark.parametrize("kind,location,english,refs,category", [
    ("pickup", "洞窟附近（区域待确认）", "Near Cave (region unconfirmed)",
     ["local_regulation", "er_archipelago_locations"], "region_unconfirmed"),
    ("unknown", "场景事件奖励与「火山」有关，触发条件未确认。",
     "Event reward associated with Volcano. Trigger conditions are unconfirmed.",
     ["local_original_game_geography"], "event_location"),
    ("unknown", "本词条地图标出了拾取位置，触发条件未确认。",
     "The entry map marks the pickup location. Trigger conditions are unconfirmed.",
     ["vanilla_verified_marker"], "pickup_map"),
])
def test_uncertainty_requires_matching_bilingual_evidence_and_is_counted(
    audit, kind, location, english, refs, category,
):
    record = {"acquisition_type": kind, "location_zh": location, "location": english,
              "source_refs": [{"source_id": source, "kind": "fact"} for source in refs]}
    result = _acquisition(audit, record)
    assert not _reasons(result) and not result["novel_acq_phrases"]
    assert result["verified_uncertainties"] == {category: 1}
    for changed in ({"source_refs": []}, {"location": ""}, {"location_zh": location + "待确认"},
                    {"location_zh": "旗标" + location}, {"notes": "额外待确认"}):
        assert _acquisition(audit, {**record, **changed})["novel_acq_phrases"]
    if kind == "unknown":
        assert _acquisition(audit, record, "available")["novel_acq_phrases"]
        assert _acquisition(audit, {**record, "is_repeatable": True})["novel_acq_phrases"]


def _weapon(owner="er:weapon:10000"):
    return {
        "build_id": "p5-current", "status": "found",
        "entry": {"entity_id": owner, "entity_type": "weapon", "identity_primary": True,
                  "identity_id": "er:identity:entry:test-mod:weapon:" + owner.split(":")[-1]},
        "weapon_affinities": {"canonical_entity_id": owner, "variants": [
            {"entity_id": owner, "label": "普通"}, {"entity_id": "er:weapon:10100", "label": "厚重"},
        ]},
        "sections": [{"kind": "overview", "availability": "available", "data": {}}],
    }


def test_affinity_redirect_needs_prior_owner_and_matching_dataset_build_and_membership(audit):
    body = _weapon()
    owner, member = "er:weapon:10000", "er:weapon:10100"

    def check(payload, owners=frozenset({owner})):
        return _reasons(audit._audit_detail_payload(
            "test-mod", member, payload, affinity_owners=owners, build_id="p5-current",
        ))

    assert not check(body)
    assert "wrong_identity" in check(body, frozenset())
    assert "wrong_identity" in check(body, {owner, "er:weapon:20000"})
    assert "wrong_identity" in check({**body, "build_id": "p5-old"})
    assert "wrong_identity" in check({**body, "dataset_id": "other-mod"})
    for field, value in (("identity_id", "er:identity:entry:other-mod:weapon:10000"),
                         ("identity_primary", False), ("entity_type", "skill")):
        assert "wrong_identity" in check({**body, "entry": {**body["entry"], field: value}})
    for field, value in (("canonical_entity_id", member), ("variants", [{"entity_id": owner}])):
        invalid = deepcopy(body)
        invalid["weapon_affinities"][field] = value
        assert "wrong_identity" in check(invalid)


@pytest.mark.parametrize("scenario", ["linked", "search", "ambiguous", "primary", "skipped"])
def test_scan_only_follows_explicit_non_primary_members_and_keeps_skipped_visible(audit, monkeypatch, scenario):
    owner, other, member = "er:weapon:10000", "er:weapon:20000", "er:weapon:10100"
    catalog = [owner]
    if scenario == "ambiguous":
        catalog.append(other)
    if scenario == "primary":
        catalog.append(member)

    class Pool:
        def post_json(self, path, payload):
            if path.endswith("search"):
                hits = [{"entity_id": member}] if scenario == "search" else []
                return 200, {"total": len(hits), "groups": [{"results": hits}]}
            return 200, {"build_id": "p5-current", "total": len(catalog),
                         "items": [{"id": e, "type": "weapon"} for e in catalog]}

        def get_json(self, path):
            weapon = _weapon(other if other in unquote(path) else owner)
            if owner in unquote(path):
                record = {
                    "acquisition_type": "pickup", "location_zh": "洞窟附近（区域待确认）",
                    "location": "Near Cave (region unconfirmed)",
                    "source_refs": [{"source_id": source, "kind": "fact"}
                                    for source in ("local_regulation", "er_archipelago_locations")],
                }
                weapon["sections"].append({"kind": "acquisition", "availability": "available",
                                           "data": {"records": [record]}})
            return 200, weapon

    monkeypatch.setattr(audit, "_audit_ssr_pages", lambda *args: {"checked": 0, "failed": [], "hits": []})
    report = audit._audit_dataset(Pool(), {"id": "test-mod"}, workers=2,
                                  max_linked_extra=0 if scenario == "skipped" else 5)
    scan = report["detail_scan"]
    assert report["verified_acquisition_uncertainties"]["region_unconfirmed"] == {
        "record_count": 1, "entity_count": 1, "sample_ids": [owner],
    }
    assert scan["skipped_ids"] == ([member] if scenario == "skipped" else [])
    if scenario in ("linked", "search"):
        assert scan["verified_affinity_redirects"] == {member: owner}
    else:
        assert not scan["verified_affinity_redirects"]
    if scenario in ("ambiguous", "primary"):
        finding = report["findings_by_section_and_reason"]["entry"]["wrong_identity"]
        assert finding["sample_ids"] == [member]
    else:
        assert not report["findings_by_section_and_reason"]


@pytest.mark.parametrize("workers", [1, 3])
def test_detail_fetch_consumes_a_bounded_window_and_delivers_every_response(audit, workers):
    counts = {"issued": 0, "consumed": 0}

    def identifiers():
        for index in range(257):
            counts["issued"] += 1
            assert counts["issued"] - counts["consumed"] <= 2 * workers + 1
            yield str(index)

    def fetch(eid):
        return eid, 404 if eid == "17" else 200, {"id": eid}

    responses = {}
    for eid, status, payload in audit._fetch_details(fetch, identifiers(), workers):
        counts["consumed"] += 1
        assert eid == payload["id"]
        assert eid not in responses
        responses[eid] = status
    assert responses == {str(i): 404 if i == 17 else 200 for i in range(257)}
    assert list(audit._fetch_details(fetch, [], workers)) == []
