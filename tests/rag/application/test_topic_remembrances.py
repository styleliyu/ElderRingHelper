"""Read local exchange groups without conflating materials, variants or custom offers."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application import topic_remembrances as topic
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.topic_remembrances import Exchange


_MATERIAL = "er:goods:10"
_OTHER = "er:goods:11"
_MATERIAL_ALIAS = "er:goods:12"
_WEAPON, _VARIANT = "er:weapon:1", "er:weapon:2"
_SPELL = "er:goods:3"
_ASH = "er:gem:4"


def _exchange(slot, material, member, kind, *, runes=None, pending=()):
    costs = [dict(entity_id=material, quantity=1, evidence_id="private-evidence", summary_zh="私有材料记录")]
    if runes:
        costs.append(dict(currency="runes", quantity=runes, evidence_id="private-price"))
    return Exchange(dict(acquisition_type="remembrance_exchange", acquisition_id=f"p10-shop:{slot}:{member}",
                         entity_id=member, requirements=costs, source_refs=[{"path": "private-path"}]),
                    material, kind, pending)


@pytest.fixture
def sample(monkeypatch):
    repository = SimpleNamespace(
        build_id="detail", verified_database_identity=(1, 2, 3, 4), public_only=False, is_mod_guide=False,
        manifest={"database_sha256": "b" * 64, "options": {"detail_game_version": "1.17.1", "entry_content": {
            "version": "entry-content-build-v1", "enrichments": "a" * 64}}},
        iter_acquisitions=lambda: (), _ro_conn=lambda: None,
    )
    catalog = object.__new__(CatalogService)
    catalog.repository, catalog.build_id = repository, "detail"
    catalog.member_ids = {_MATERIAL: (_MATERIAL, _MATERIAL_ALIAS), _OTHER: (_OTHER,),
                          _WEAPON: (_WEAPON, _VARIANT), _SPELL: (_SPELL,), _ASH: (_ASH,)}
    catalog._canonical_by_member = {e: k for k, members in catalog.member_ids.items() for e in members}
    catalog.article_names = {_MATERIAL: "同名追忆", _OTHER: "同名追忆", _WEAPON: "武器", _SPELL: "魔法", _ASH: "战灰"}
    catalog.article_names_en = {_MATERIAL: "Cost", _WEAPON: "Weapon"}
    catalog.article_types = {_MATERIAL: ["consumable"], _OTHER: ["consumable"],
                             _WEAPON: ["weapon"], _SPELL: ["sorcery"], _ASH: ["ash_of_war"]}
    catalog._all_entity_ids = frozenset(catalog.member_ids)
    catalog._member_dlc = {_MATERIAL: 0, _WEAPON: 0, _VARIANT: 1, _OTHER: 1, _SPELL: 1, _ASH: 1}
    rows = [
        _exchange(101898, _MATERIAL, _VARIANT, "weapon", runes=30),
        _exchange(101899, _MATERIAL, _WEAPON, "weapon"),
        _exchange(101900, _MATERIAL_ALIAS, _WEAPON, "weapon"),
        _exchange(101933, _OTHER, _SPELL, "sorcery", pending=((_WEAPON, "weapon"), (_ASH, "ash_of_war"))),
    ]
    monkeypatch.setattr(topic, "exchange_rows", lambda repo: tuple(rows))
    return catalog, repository


@pytest.mark.synthetic_contract
def test_fold_reward_forms_only_and_preserve_each_members_costs_and_scope(sample):
    base, dlc = topic.read_remembrances(*sample)
    assert base.name == dlc.name and (base.entity_id, dlc.entity_id) == (_MATERIAL, _OTHER)
    assert (base.scope, dlc.scope) == ("base", "dlc")
    assert base.name_en == "Cost" and dlc.name_en is None
    item, = base.rewards
    assert (item.entity_id, item.scope, item.entity_type) == (_WEAPON, "base", "weapon")
    first, second = item.acquisitions
    assert (first.member_id, second.member_id) == (_VARIANT, _WEAPON)
    assert first.acquisition_id == f"p10-shop:101898:{_VARIANT}"
    assert [req.model_dump() for req in first.requirements] == [
        dict(entity_id=_MATERIAL, quantity=1, currency=None), dict(entity_id=None, quantity=30, currency="runes"),
    ]
    assert len(second.requirements) == 1 and second.requirements[0].entity_id == _MATERIAL
    assert [r.entity_id for r in dlc.rewards] == [_SPELL] and dlc.pending_custom_rewards == 1
    serialized = json.dumps([base.model_dump(), dlc.model_dump()], ensure_ascii=False)
    for secret in ("private", "私有", "evidence_id", "source_refs", _MATERIAL_ALIAS, _ASH):
        assert secret not in serialized


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", ["public", "overlay", "guide", "unverified", "closed", "version", "catalog", "repo"])
def test_only_the_same_open_local_repository_is_eligible(sample, change, monkeypatch):
    catalog, repository = sample
    if change == "version":
        repository.manifest["options"]["detail_game_version"] = "another-version"
    elif change == "catalog":
        catalog.build_id = "another-build"
    elif change == "repo":
        catalog.repository = SimpleNamespace(**vars(repository))
    elif change == "unverified":
        repository.verified_database_identity = None
    else:
        setattr(repository, {"public": "public_only", "overlay": "_overlay_mode", "guide": "is_mod_guide",
                             "closed": "_closed"}[change], True)
    monkeypatch.setattr(topic, "exchange_rows", lambda _: pytest.fail("ineligible repository was queried"))
    assert not topic.read_remembrances(catalog, repository)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("field", ["manifest", "options", "entry_content"])
@pytest.mark.parametrize("change", [{"revoked": True}, {"withdrawn": True}, {"reviewed": False}, {"uses": ["display"]}])
def test_same_snapshot_loses_local_access_immediately_after_withdrawal(sample, field, change):
    _, repository = sample
    manifest = repository.manifest
    options = manifest["options"]
    assert topic.remembrances_available(repository)
    assert topic.read_remembrances(*sample)
    dict(manifest=manifest, options=options, entry_content=options["entry_content"])[field].update(change)
    assert not topic.remembrances_available(repository)
    assert not topic.read_remembrances(*sample)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", ["hidden", "foreign_type", "scope", "name"])
def test_unbound_custom_component_or_edition_cannot_advertise_an_extra_exchange(sample, change):
    catalog, _ = sample
    if change == "hidden":
        catalog.article_names.pop(_ASH)
    elif change == "foreign_type":
        catalog.article_types[_ASH] = ["item"]
    elif change == "scope":
        catalog._member_dlc[_OTHER] = "1"
    else:
        catalog.article_names[_ASH] = "<private>"
    groups = {item.entity_id: item for item in topic.read_remembrances(*sample)}
    assert groups[_OTHER].pending_custom_rewards == 0
    if change == "scope":
        assert groups[_OTHER].scope == "unknown"


@pytest.mark.synthetic_contract
def test_untrusted_labels_and_cross_type_rewards_stay_out_of_the_topic(sample):
    catalog, _ = sample
    catalog.article_names_en[_WEAPON] = "a" * 385
    catalog._member_dlc[_WEAPON] = None
    catalog.article_types[_SPELL] = ["incantation"]
    group, = topic.read_remembrances(*sample)
    assert group.rewards[0].name_en is None and group.rewards[0].scope == "unknown"
    catalog.article_names[_WEAPON] = "https://example.invalid"
    assert not topic.read_remembrances(*sample)


@pytest.mark.synthetic_contract
def test_unusable_browser_label_or_wrong_item_family_does_not_poison_the_index(sample):
    catalog, _ = sample
    catalog.article_names[_WEAPON] = "𠀀" * 193
    assert [g.entity_id for g in topic.read_remembrances(*sample)] == [_OTHER]
    catalog.article_types[_SPELL] = ["weapon"]
    assert topic._article(catalog, _SPELL, "weapon") is None
    assert not topic.read_remembrances(*sample)


@pytest.mark.private_current
def test_current_exchange_reader_keeps_complete_costs_and_only_uses_three_batches():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    with DetailReadOnlyRepository.open_current(Path(root) / "detail") as repo, closing(
        CatalogService(repo, use_prepared=True)
    ) as catalog:
        assert [repo.build_id, repo.manifest["database_sha256"]] == expectations("player-v5")["eldenring"]["detail"]
        db = repo._ro_conn()
        statements = []
        db.set_trace_callback(statements.append)
        groups = topic.read_remembrances(catalog, repo)
        db.set_trace_callback(None)
        assert len(statements) == 3
        offers = [(group, reward, offer) for group in groups for reward in group.rewards
                  for offer in reward.acquisitions]
        assert Counter(g.scope for g in groups) == {"base": 15, "dlc": 10}
        assert Counter(len(g.rewards) for g in groups) == {1: 1, 2: 23, 3: 1}
        assert {g.entity_id: len(g.rewards) for g in groups if len(g.rewards) != 2} == {
            "er:goods:2002900": 1, "er:goods:2002907": 3,
        }
        assert [(g.entity_id, g.pending_custom_rewards) for g in groups if g.pending_custom_rewards] == [
            ("er:goods:2002900", 1)]
        assert Counter(reward.scope for _, reward, _ in offers) == {"base": 30, "dlc": 20}
        assert Counter(reward.entity_type for _, reward, _ in offers) == {
            "weapon": 27, "incantation": 12, "sorcery": 5, "ash_of_war": 3, "talisman": 2, "item": 1}
        assert len({a.acquisition_id for _, _, a in offers}) == len({r.entity_id for _, r, _ in offers}) == 50
        assert sum(cost.currency == "runes" for _, _, a in offers for cost in a.requirements) == 10
        raw = {key: (member, json.loads(costs)) for key, member, costs in db.execute("""
            SELECT acquisition_id,entity_id,requirements_json FROM acquisitions
            WHERE build_id=? AND acquisition_type='remembrance_exchange'
        """, (repo.build_id,))}
        for group, reward, offer in offers:
            member, costs = raw[offer.acquisition_id]
            assert offer.member_id == member and catalog.article_for_member(member) == reward.entity_id
            assert offer.requirements[0].entity_id == group.entity_id
            assert [item.model_dump() for item in offer.requirements] == [
                {key: cost.get(key) for key in ("entity_id", "quantity", "currency")} for cost in costs]
