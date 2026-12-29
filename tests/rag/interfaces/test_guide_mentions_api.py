"""Local, card-bound guide prose uses no game projection or factual relation privileges."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import guide_mentions
from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.config import Profile
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.entry_access import bind_guide_reading


pytestmark = pytest.mark.synthetic_contract
DATASET = "reforged-guide"
FIRST, SECOND, LAKE, STONE, OTHER = (f"er:item:{DATASET}-{n}" for n in range(5))
SOURCE = ModItemSource(url="https://guide.example/cards", revision="sample", locator="Table only")
FACT = ModItemFact(label_zh="新增或调整配方", label_en="Recipes", value_zh="远山石", value_en="Hill Stone")


def _card(zh="收录物品。", en="Collection item.", *facts):
    return ModItem(summary_zh=zh, summary_en=en, facts=facts, sources=(SOURCE,))


@pytest.fixture
def mounted(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    app = create_app(facade=KnowledgeFacade(), detail_enabled=True, mcp_enabled=False)
    state = app.state
    state.dataset_id = DATASET
    state.detail_diagnostics = {"status": "ready"}
    for layer, attr, digest in (("detail", "detail_projection_service", "d"), ("rag", "search_service", "a")):
        repo = SimpleNamespace(
            build_id=layer, is_mod_guide=True, public_only=False, guide_dataset_id=DATASET,
            verified_database_identity=(1, 2, 3, 4), _closed=False, manifest={"database_sha256": digest * 64},
        )
        setattr(state, attr, SimpleNamespace(
            serving_dataset_id=DATASET, repository=repo, profile=Profile.LOCAL_FULL,
        ))
    detail = state.detail_projection_service.repository
    detail.manifest["rag_baseline"] = {"build_id": "rag", "database_sha256": "a" * 64}
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog._closed, catalog.repository, catalog.build_id = False, detail, "detail"
    catalog.article_names = {FIRST: "浮云钥匙", SECOND: "晴空石", LAKE: "月光湖", STONE: "远山石", OTHER: "长明灯"}
    catalog.article_names_en = {FIRST: "Sky Key", SECOND: "Blue Stone", LAKE: "Moon Lake",
                                STONE: "Hill Stone", OTHER: "Light"}
    catalog._all_entity_ids = frozenset(catalog.article_names)
    catalog._canonical_by_member = {key: key for key in catalog.article_names}
    catalog.member_ids = {key: (key,) for key in catalog.article_names}
    catalog._sorted_rows = tuple(
        {"id": key, "type": "item", "name": label, "description": "月光湖 Moon Lake"}
        for key, label in catalog.article_names.items()
    )
    state.mod_items = {
        FIRST: _card("🌙月光湖遇见远山石。月光湖和浮云钥匙。", "🌙Hill Stone at mOOn LAKE. Moon Lake and Sky Key."),
        SECOND: _card("前往月光湖。", "Visit Moon Lake.", FACT),
        LAKE: _card("解锁远山石的制作配方。", "Unlocks crafting for Hill Stone.", FACT),
        STONE: _card(),
        OTHER: _card("无需查表。", "No ingredients.", FACT),
    }
    bind_guide_reading(app, "c" * 64)
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 4102)) as client:
        yield client, app


def _get(client, entry=FIRST, *, headers=None, **params):
    return client.get(f"/v1/entries/{entry}/mentions", params=params, headers=headers)


def test_only_current_language_positions_and_bilingual_pairs_are_returned(mounted):
    client, _ = mounted
    response = _get(client)
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "dataset_id": DATASET, "entity_id": FIRST, "build_id": "detail", "availability": "available",
        "outgoing": [
            {"id": LAKE, "language": "zh", "text": "月光湖", "start": 2},
            {"id": STONE, "language": "zh", "text": "远山石", "start": 7},
        ],
        "incoming": {"items": [], "total": 0, "next_cursor": None},
    }
    assert _get(client, lang="en").json()["outgoing"] == [
        {"id": STONE, "language": "en", "text": "Hill Stone", "start": 2},
        {"id": LAKE, "language": "en", "text": "mOOn LAKE", "start": 16},
    ]
    assert _get(client, lang="both").status_code == 422
    assert _get(client, "unknown").status_code == 404


def test_table_only_sources_can_be_targets_and_index_fields_and_facts_never_count(mounted):
    client, _ = mounted
    assert _get(client, OTHER).json()["availability"] == "empty"
    assert _get(client, LAKE).json()["outgoing"] == []
    assert _get(client, STONE, lang="en").json()["incoming"] == {
        "total": 1, "next_cursor": None,
        "items": [{"id": FIRST, "entity_type": "item", "name": "浮云钥匙", "name_en": "Sky Key"}],
    }


def test_cursor_is_bound_to_language_center_and_card_manifest(mounted):
    client, app = mounted
    first = _get(client, LAKE, limit=1).json()["incoming"]
    assert first["total"] == 2 and first["items"][0]["id"] == FIRST
    query = {"limit": 1, "cursor": first["next_cursor"]}
    assert _get(client, LAKE, **query).json()["incoming"]["items"][0]["id"] == SECOND
    assert _get(client, STONE, **query).status_code == 409
    assert _get(client, LAKE, lang="en", **query).status_code == 409
    bind_guide_reading(app, "b" * 64)
    assert _get(client, LAKE, **query).status_code == 409
    assert _get(client, LAKE, cursor="invalid").status_code == 422


@pytest.mark.parametrize(("zh", "en"), [
    ("月光湖。", "No destination."),
    ("去旅行。", "Visit Moon Lake."),
    ("Moon Lake", "Moon Lake"),
    ("照明用具。", "Light the way."),
    ("寻找月光湖守卫。", "Find the Moon Lake Guard."),
    ("古老月光湖。", "Visit the Ancient Moon Lake."),
    ("月光湖。", "Moon Lake-side stop."),
    ("远山石。", "Visit Moon Lake."),
    ("旧资料。", r"D:\private\Moon Lake"),
])
def test_excludes_single_language_single_spelling_and_partial_titles(mounted, zh, en):
    client, app = mounted
    app.state.mod_items[FIRST] = _card(zh, en)
    bind_guide_reading(app, "e" * 64)
    assert _get(client).json()["outgoing"] == []
    assert _get(client, LAKE, lang="en").json()["incoming"]["total"] == 1


@pytest.mark.parametrize("language", ["zh", "en"])
def test_ambiguity_in_either_language_suppresses_the_link_in_both(mounted, language):
    client, app = mounted
    catalog = app.state.catalog_service
    names = catalog.article_names if language == "zh" else catalog.article_names_en
    names[OTHER] = names[LAKE]
    for lang in ("zh", "en"):
        assert [row["id"] for row in _get(client, lang=lang).json()["outgoing"]] == [STONE]
        assert _get(client, LAKE, lang=lang).json()["incoming"]["total"] == 0


@pytest.mark.parametrize("kind", ["default_skill", "fixed_skill", "related", "missing"])
def test_a_shared_spell_and_skill_title_needs_direct_weapon_skill_identity(mounted, kind):
    client, app = mounted
    catalog = app.state.catalog_service
    weapon, skill = f"er:weapon:{DATASET}-blade", f"er:skill:{DATASET}-flash"
    catalog.article_names.update({weapon: "星辉直剑", skill: "星辉一闪"})
    catalog.article_names_en.update({weapon: "Starlit Sword", skill: "Starlit Flash"})
    catalog._all_entity_ids |= {weapon, skill}
    for key, category in ((weapon, "weapon"), (skill, "skill")):
        catalog._canonical_by_member[key] = key
        catalog.member_ids[key] = (key,)
        catalog._sorted_rows += ({"id": key, "type": category, "name": catalog.article_names[key]},)
    app.state.mod_items[weapon] = _card("发动星辉一闪。", "Use Starlit Flash.")
    app.state.mod_items[skill] = _card()
    app.state.mod_items[SECOND] = _card("学会星辉一闪。", "Learn Starlit Flash.")
    bind_guide_reading(app, "f" * 64)
    if kind != "missing":
        links = [
            SimpleNamespace(source_id=weapon, target_id=skill, kind=kind),
            SimpleNamespace(source_id=skill, target_id=SECOND, kind="fixed_skill"),
            SimpleNamespace(source_id=SECOND, target_id=LAKE, kind="default_skill"),
        ]
        catalog.repository.guide_links = lambda key: tuple(
            link for link in links if key in (link.source_id, link.target_id)
        )
    expected = kind in ("default_skill", "fixed_skill")
    assert bool(_get(client, weapon).json()["outgoing"]) is expected
    assert not _get(client, SECOND).json()["outgoing"]
    assert _get(client, skill, lang="en").json()["incoming"]["total"] == int(expected)


def test_direct_local_permissions_are_rechecked_before_cold_and_warm_reads(mounted, monkeypatch):
    client, app = mounted
    calls = []
    original = guide_mentions._build

    def build(*args):
        calls.append(1)
        return original(*args)

    monkeypatch.setattr(guide_mentions, "_build", build)
    for headers in ({"Via": "edge"}, {"X-Forwarded-For": "127.0.0.1"}, {"Origin": "https://other.invalid"}):
        assert _get(client, headers=headers).json()["availability"] == "no_data"
    assert not calls
    assert _get(client).json()["outgoing"]
    assert _get(client, lang="en").json()["outgoing"]
    assert _get(client, LAKE, headers={"Via": "edge"}).json()["availability"] == "no_data"
    monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://public.invalid")
    assert _get(client).json()["availability"] == "no_data"
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL")
    app.state.mod_items[FIRST] = _card()
    assert _get(client, LAKE).json()["availability"] == "no_data"
    assert len(calls) == 1
    bind_guide_reading(app, "e" * 64)
    assert _get(client, LAKE).json()["incoming"]["total"] == 1
    assert len(calls) == 2


@pytest.mark.parametrize("change", ["database", "foreign", "missing", "public", "closed", "hidden"])
def test_guide_and_catalogue_must_still_agree_after_initial_read(mounted, change):
    client, app = mounted
    state = app.state
    assert _get(client).json()["outgoing"]
    repo = state.detail_projection_service.repository
    if change == "database":
        repo.manifest["database_sha256"] = "f" * 64
    elif change == "foreign":
        repo.guide_dataset_id = "other-guide"
    elif change == "missing":
        del state.mod_items[LAKE]
        bind_guide_reading(app, "f" * 64)
    elif change == "public":
        repo.public_only = True
    elif change == "closed":
        repo._closed = True
    else:
        state.catalog_service._all_entity_ids -= {LAKE}
    denied = _get(client).json()
    assert denied["availability"] == "no_data" and not denied["outgoing"] and not denied["incoming"]["items"]


def test_concurrent_translations_build_one_index_and_only_link_the_same_first_32_targets(mounted, monkeypatch):
    client, app = mounted
    catalog = app.state.catalog_service
    names = {f"er:item:{DATASET}-bloom-{i}": (f"星月花【{i}】", f"Star Bloom [{i}]") for i in range(38)}
    catalog.article_names.update({key: pair[0] for key, pair in names.items()})
    catalog.article_names_en.update({key: pair[1] for key, pair in names.items()})
    catalog._canonical_by_member.update({key: key for key in names})
    catalog._all_entity_ids |= frozenset(names)
    catalog.member_ids.update({key: (key,) for key in names})
    catalog._sorted_rows += tuple({"id": key, "type": "item", "name": pair[0]} for key, pair in names.items())
    app.state.mod_items.update({key: _card() for key in names})
    app.state.mod_items[FIRST] = _card(
        "、".join(zh for zh, _ in names.values()), ", ".join(en for _, en in reversed(names.values())),
    )
    bind_guide_reading(app, "e" * 64)
    calls = []
    original = guide_mentions._build

    def build(*args):
        calls.append(1)
        return original(*args)

    def read(lang):
        return [link["id"] for link in _get(client, lang=lang).json()["outgoing"]]

    monkeypatch.setattr(guide_mentions, "_build", build)
    ids = list(names)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(read, ["zh", "en"] * 4))
    assert results == [ids[:32], ids[:32][::-1]] * 4 and len(calls) == 1
    assert _get(client, ids[31], lang="en").json()["incoming"]["total"] == 1
    assert _get(client, ids[32], lang="en").json()["incoming"]["total"] == 0
