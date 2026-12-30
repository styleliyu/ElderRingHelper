"""Only the private current test reads game data. No fixture is an import decision."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.config import Profile
from elden_rag.domain.p0 import SourceRef
from elden_rag.storage import DetailReadOnlyRepository
from scripts import audit_wiki_custom_exchange as audit


@pytest.fixture
def evidence():
    params = {name: {"id": key} for name, key in audit.PARAMETERS.items()}
    params["ShopLineupParam"].update(
        equipType="5", equipId="4400039", mtrlId="900054", costType="0", value="0", sellQuantity="1",
        setNum="1", eventFlag_forStock="8", eventFlag_forRelease="0", value_Magnification="1",
    )
    params["EquipMtrlSetParam"].update(materialCate01="4", materialId01="2002900", itemNum01="1",
                                       **{f"materialId{i:02}": "-1" for i in range(2, 7)})
    params["EquipParamCustomWeapon"].update(baseWepId="3500000", gemId="400000", reinforceLv="0")
    params["EquipParamGem"]["swordArtsParamId"] = "4000"
    params["EquipParamWeapon"]["swordArtsParamId"] = "101"
    stock = [{"row_id": str(i)} for i in (*range(1, 452), *range(101898, 101949))]
    stock[485].update(equip_type="5", equip_id="4400039", value="0", sell_qty="1", stock_flag="8", release_flag="0")
    return params, {
        "shop_rows": stock, "merchant_shops": [{"row_id": "101932", "talk_id": "1"}],
        "shop_open_ranges": [{"begin": "101898", "end": "101949", "opener": "OpenTranspositionShop",
                              "talk_ids": "t1", "check_rows": "51"}],
    }


@pytest.mark.synthetic_contract
def test_zero_price_is_one_composite_with_a_material_not_two_free_components(evidence):
    result = audit.review_configuration(*evidence)
    assert result == {
        "slot": "101932", "shop_record": 486, "configuration_id": "4400039", "material_set": "900054",
        "material_quantity": 1, "additional_runes": 0, "configured_offers": 1, "upgrade_level": 0,
        "stock_flag_present": True, "menu_conditions": "unknown",
    }


@pytest.mark.synthetic_contract
@pytest.mark.parametrize(("table", "patch"), [
    ("ShopLineupParam", {"mtrlId": "900055"}), ("ShopLineupParam", {"costType": "1"}),
    ("ShopLineupParam", {"value": "1"}), ("ShopLineupParam", {"setNum": "2"}),
    ("ShopLineupParam", {"eventFlag_forRelease": "1"}), ("ShopLineupParam", {"equipType": "0"}),
    ("EquipMtrlSetParam", {"materialId01": "2002907"}), ("EquipMtrlSetParam", {"materialId06": "100"}),
    ("EquipMtrlSetParam", {"materialCate01": "0"}), ("EquipMtrlSetParam", {"itemNum01": "2"}),
    ("EquipParamCustomWeapon", {"baseWepId": "1"}), ("EquipParamCustomWeapon", {"gemId": "-1"}),
    ("EquipParamCustomWeapon", {"reinforceLv": "1"}), ("EquipParamGem", {"swordArtsParamId": "101"}),
    ("EquipParamWeapon", {"swordArtsParamId": "4000"}), ("SwordArtsParam", {"id": "101"}),
])
def test_no_substitution_from_neighbor_costs_or_default_skill(evidence, table, patch):
    params, _ = evidence
    params[table].update(patch)
    with pytest.raises(ValueError):
        audit.review_configuration(*evidence)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", ["duplicate", "seller", "missing", "other_menu", "stock", "quantity"])
def test_separate_shop_record_and_opening_are_required(evidence, change):
    _, tables = evidence
    if change == "duplicate":
        tables["shop_rows"].append(tables["shop_rows"][485])
    elif change == "seller":
        tables["merchant_shops"][0]["talk_id"] = "2"
    elif change == "missing":
        tables["shop_open_ranges"].clear()
    elif change == "other_menu":
        tables["shop_open_ranges"][0]["opener"] = "OpenRegularShop"
    elif change == "stock":
        tables["shop_rows"][485]["stock_flag"] = "0"
    else:
        tables["shop_rows"][485]["sell_qty"] = "2"
    with pytest.raises(ValueError):
        audit.review_configuration(*evidence)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("talk", ["", "unknown", "١"])
def test_matching_invalid_talk_ids_do_not_prove_a_merchant(evidence, talk):
    _, tables = evidence
    tables["merchant_shops"][0]["talk_id"] = talk
    tables["shop_open_ranges"][0]["talk_ids"] = "t" + talk
    with pytest.raises(audit.ReviewMismatch, match="merchant"):
        audit.review_configuration(*evidence)


@pytest.mark.synthetic_contract
def test_retained_xml_applies_defaults_and_rejects_duplicate_slot(tmp_path):
    path = tmp_path / "synthetic.xml"
    row = '<row id="101932" />'
    for count in (1, 2):
        path.write_text('<p><fields><field name="value" defaultValue="0"/></fields><rows>'
                        + row * count + "</rows></p>", encoding="utf-8")
        if count == 1:
            assert audit._param(path, "101932")["value"] == "0"
        else:
            with pytest.raises(ValueError):
                audit._param(path, "101932")


@pytest.mark.synthetic_contract
def test_parameter_digest_includes_original_bytes_after_the_selected_row(tmp_path):
    path = tmp_path / "large.xml"
    raw = ('<p><rows><row id="101932" value="0"/>' + " " * 70_000
           + '<row id="101933" value="1"/></rows></p>\r\n').encode()
    path.write_bytes(raw)
    digest = sha256()
    assert audit._param(path, "101932", on_chunk=digest.update)["value"] == "0"
    assert digest.hexdigest() == sha256(raw).hexdigest()
    path.write_bytes(raw[:-6])
    with pytest.raises(audit.ElementTree.ParseError):
        audit._param(path, "101932")


@pytest.mark.synthetic_contract
def test_ash_skill_must_have_its_own_resolved_link_and_cannot_be_the_default():
    source = SourceRef(source_id="local_regulation", path="fixture", kind="fact", game_version="fixture",
                       revision="fixture", license="fixture", captured_at="2026-01-01", usage_restrictions="fixture")
    shared = dict(is_replaceable=1, resolution_status="resolved", compatibility_category="test",
                  source_refs_json="[" + source.model_dump_json() + "]")
    active = dict(shared, binding_kind="built_in", skill_entity_id="er:skill:101", is_primary=1,
                  slot_role="default_active", is_default=1, gem_entity_ids_json="[]")
    attached = dict(shared, binding_kind="ash_compatible", skill_entity_id="er:skill:4000", is_primary=0,
                    slot_role="compatible_candidate", is_default=0, gem_entity_ids_json='["er:gem:400000"]')
    audit.verify_skills([active, attached], source)
    for change in ({"skill_entity_id": "er:skill:101"}, {"is_default": 1}, {"gem_entity_ids_json": "[]"},
                   {"source_refs_json": "[]"}, {"resolution_status": "unknown"}, {"compatibility_category": "other"}):
        with pytest.raises(ValueError):
            audit.verify_skills([active, attached | change], source)


@pytest.mark.synthetic_contract
def test_equipment_links_require_matching_xml_revisions_and_local_visibility():
    hashes = {"EquipParamWeapon": "a" * 64, "EquipParamCustomWeapon": "b" * 64}
    refs = [dict(source_id="local_regulation", table=k, record_id=audit.PARAMETERS[k], game_version="1.17.1",
                 revision="sha256:" + v, visibility="local_only") for k, v in hashes.items()]
    base = dict(affinity="standard", upgrade_level=0, source_refs=[refs[0]])
    variant = dict(base, variant_id="4400039", mapped=True, gem_id=400000, source_refs=[refs[1]])
    equipment = {"custom_variants": [variant], "rows": [base]}
    audit.verify_equipment(equipment, refs, hashes)
    for change in ({"mapped": False}, {"gem_id": 0}, {"upgrade_level": False}, {"affinity": "heavy"},
                   {"source_refs": []}, {"variant_id": "3500000"}):
        with pytest.raises(ValueError):
            audit.verify_equipment(equipment | {"custom_variants": [variant | change]}, refs, hashes)
    for change in ({"visibility": "withheld"}, {"revision": "other"}, {"game_version": "stale"}, {"revoked": True}):
        altered = refs[1] | change
        with pytest.raises(ValueError):
            audit.verify_equipment(equipment | {"custom_variants": [variant | {"source_refs": [altered]}]},
                                   [refs[0], altered], hashes)


@pytest.mark.synthetic_contract
def test_prior_review_neither_authorizes_the_slot_nor_survives_drift():
    hashes = {"ShopLineupParam": "a", "EquipMtrlSetParam": "b"}
    inputs = dict(game=audit._BUILD, ap_revision=audit.REVISION, regulation_sha256="regulation", param_sha256=hashes,
                  manifest_sha256={"archipelago-b8173e6-tables": "snapshot"})
    pins = {"detail": ["detail", "hash"], "rag": ["rag", "hash"]}
    identity = dict(schema="provider-audit-v1", dataset="eldenring", release=pins, version="1.17.1", inputs=inputs)
    previous = dict(identity, status="review_only", audit_id=audit.digest(identity))
    current = dict(inputs, shop_manifest_sha256="snapshot")
    assert audit.compare_review(previous, pins, current) == previous["audit_id"]
    for patch in ({"audit_id": "stale"}, {"status": "approved"}, {"withdrawn": True}):
        with pytest.raises(ValueError):
            audit.compare_review(previous | patch, pins, current)
    with pytest.raises(ValueError):
        audit.compare_review(previous, pins, current | {"param_sha256": {**hashes, "ShopLineupParam": "other"}})
    with pytest.raises(ValueError):
        audit.compare_review(previous, {"detail": ["changed", "hash"]}, current)


@pytest.mark.synthetic_contract
def test_private_export_is_create_only_and_check_detects_modification(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "require_ignored", lambda file, root: None)
    result = dict(status="review_only", runtime_eligible=False, official_rewards_added=0, previous_review=None,
                  gaps=["binding"], audit_id="private-evidence")
    monkeypatch.setattr(audit, "audit", lambda *args: result)
    assert audit.main(["--release", "local", "--run", "../escape"]) == 1
    assert audit.main(["--release", "local", "--run", "test"]) == 0
    assert audit.main(["--release", "local", "--run", "test"]) == 1
    assert audit.main(["--release", "local", "--check-run", "test"]) == 0
    audit._private("test").write_bytes(b"changed")
    assert audit.main(["--release", "local", "--check-run", "test"]) == 1
    assert "private-evidence" not in capsys.readouterr().out


@pytest.mark.synthetic_contract
def test_failed_exchange_flush_allows_retry_and_keeps_the_concurrent_winner(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "require_ignored", lambda *_: None)
    report = dict(status="review_only", runtime_eligible=False, official_rewards_added=0, previous_review=None,
                  gaps=["unbound"])
    monkeypatch.setattr(audit, "audit", lambda *_: report)
    target = audit._private("test")
    args = ["--release", "local", "--run", "test"]

    def fail(fd):
        raise OSError("flush failed")

    with monkeypatch.context() as context:
        context.setattr(os, "fsync", fail)
        assert audit.main(args) == 1
    assert not list(target.parent.iterdir())
    assert audit.main(args) == 0
    winner = audit._private("race")
    with monkeypatch.context() as context:
        context.setattr(os, "fsync", lambda _: winner.write_bytes(b"other"))
        assert audit.main([*args[:-1], "race"]) == 1
    assert winner.read_bytes() == b"other" and json.loads(target.read_bytes()) == report


@pytest.mark.private_current
def test_current_configuration_stays_review_only_and_has_reachable_members():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires current vanilla release and approved private local tables")
    prior = os.environ.get("ELDEN_RAG_PROVIDER_REVIEW")
    review = audit.audit(Path(root), prior)
    assert review["status"] == "review_only" and review["runtime_eligible"] is False
    assert review["acquisition_id"] is None and review["official_rewards_added"] == 0
    assert review["shop_xml_cross_check"] == ("matched_previous_review" if prior else "retained_only")
    assert review["configuration"]["configured_offers"] == 1
    assert len(review["members"]) == 5
    assert not any(s in json.dumps(review) for s in ("source_refs", "paramdexName", "path", "name_zh", "name_en"))
    with DetailReadOnlyRepository.open_current(Path(root) / "detail") as repo, closing(
        SearchService(repo, profile=Profile.LOCAL_FULL, defer_retrieval=True)
    ) as search:
        service = EntryDetailService(search)
        for item in review["members"].values():
            page = service.get_detail({"entity_id": item["member_id"]})
            assert page.entry.entity_id == item["member_id"] and page.build_id == repo.build_id
            assert any(s.kind == "overview" and s.availability == "available" for s in page.sections)
