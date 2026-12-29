"""A Mod article can cite a visible base entry without establishing a pairing."""

from types import SimpleNamespace

from fastapi import FastAPI
import pytest

from elden_rag.interfaces.seo_pages import _render_dataset_diff_section, _render_entry_html
from elden_rag.interfaces.seo_urls import PublicCatalog, mounted_catalogs


_MOD = "convergence"
_SOURCE = "er:weapon:42"
_TARGET = "er:weapon:17"
_PATH = "/entries/er%3Aweapon%3A17"
_CATALOGS = (
    PublicCatalog(_MOD, entry_visible=lambda key: key == _SOURCE),
    PublicCatalog("eldenring", entry_visible=lambda key: True),
    PublicCatalog("the-hollow-throne", entry_visible=lambda key: True),
)


def _section(**changes):
    return {
        "kind": "dataset_diff",
        "availability": "partial",
        "source_refs": [{"source_id": "comparison"}],
        "data": {
            "dataset_id": _MOD, "status": "modified",
            "paired_dataset_id": "eldenring", "paired_entity_id": _TARGET,
            "paired_name_zh": "旧剑", "paired_name_en": "Old Sword",
            "diff_items": [{"field": "weight", "vanilla_value": 3, "mod_value": 4}],
            **changes,
        },
    }


def _render(section, *, lang="zh", catalogs=_CATALOGS):
    return _render_entry_html(
        detail_dict={
            "entry": {"entity_id": _SOURCE, "entity_type": "weapon", "name_zh": "新剑", "name_en": "New Sword"},
            "sections": [section],
        },
        base_url="https://example.invalid", dataset_id=_MOD, lang=lang, catalogs=catalogs,
    )


@pytest.mark.parametrize(("lang", "path", "action", "caption", "name"), [
    ("zh", _PATH, "查看本篇引用的原版词条 ↗", "本篇引用的原版词条：", "旧剑"),
    ("en", _PATH + "?lang=en", "View referenced base game entry ↗", "Referenced base game entry: ", "Old Sword"),
])
def test_mod_cites_the_same_localized_base_entry_in_both_places(lang, path, action, caption, name):
    page = _render(_section(), lang=lang)
    assert f'href="{path}">{action}</a>' in page
    assert f'{caption}<a href="{path}">{name}</a>' in page
    assert all(word not in page for word in ("对应词条", "对应条目", "Paired entry", "View Base Game Entry"))


@pytest.mark.parametrize("status", ["unchanged", "partial"])
def test_citation_does_not_require_a_stat_change(status):
    page = _render(_section(status=status, diff_items=[]))
    assert page.count(f'href="{_PATH}"') == 1
    assert "查看本篇引用的原版词条" in page and "与原版差异对照" not in page


def test_citation_with_no_name_keeps_the_link_without_printing_an_internal_id():
    page = _render(_section(paired_name_en=None, paired_name_zh=None), lang="en")
    assert f'<a href="{_PATH}?lang=en">Base Game</a>' in page
    assert _TARGET not in page


def _assert_table_only(page):
    assert "<td>重量</td><td>3</td><td>4</td>" in page
    assert all(text not in page for text in ("本篇引用", "旧剑", "Old Sword", "er%3Aweapon%3A17"))


@pytest.mark.parametrize("changes", [
    {"status": "removed"}, {"status": "added"}, {"status": "unknown"}, {"status": None},
    {"paired_dataset_id": "the-hollow-throne"}, {"paired_dataset_id": ["eldenring"]},
    {"paired_entity_id": None}, {"paired_entity_id": 17}, {"paired_entity_id": ["er:weapon:17"]},
    {"paired_entity_id": "er:weapon:１７"}, {"paired_entity_id": "er:weapon:17?lang=en"},
    {"paired_entity_id": "er:weapon:17\n"}, {"paired_entity_id": "er:weapon:guide"},
])
def test_invalid_citation_preserves_attribute_comparison(changes):
    _assert_table_only(_render(_section(**changes)))


def test_fallback_partial_status_cannot_establish_a_citation():
    section = _section()
    del section["data"]["status"]
    _assert_table_only(_render(section))


def test_only_public_same_dataset_evidence_can_generate_a_citation():
    for section in (
        _section(dataset_id="the-hollow-throne"), _section(withdrawn=True),
        dict(_section(), source_refs=[]), dict(_section(), availability="no_data"),
    ):
        assert _render(section) == _render(_section(dataset_id="eldenring"))


def test_citation_requires_a_mounted_base_catalog_and_a_visible_source():
    _assert_table_only(_render(_section(), catalogs=_CATALOGS[:1]))
    hidden_source = PublicCatalog(_MOD, entry_visible=lambda _: False)
    _assert_table_only(_render(_section(), catalogs=(hidden_source, _CATALOGS[1])))
    _assert_table_only(_render_dataset_diff_section(_section()["data"], _MOD))


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_base_reference_checks_the_declared_edition_without_discarding_the_table(lang):
    source = PublicCatalog(_MOD, baseline="v1")
    base = PublicCatalog("eldenring", release="v1")
    page = _render(_section(), lang=lang, catalogs=(source, base))
    assert page.count(_PATH) == 2
    for catalogs in ((base,), (source, PublicCatalog("eldenring", release="v2")), (source, PublicCatalog("eldenring"))):
        page = _render(_section(), lang=lang, catalogs=catalogs)
        assert "<td>3</td><td>4</td>" in page
        assert all(text not in page for text in (_PATH, "旧剑", "Old Sword"))


def test_both_links_disappear_when_target_is_withdrawn_from_mounted_catalog():
    root, mod = FastAPI(), FastAPI()
    root.state.dataset_apps = {_MOD: mod}
    for site, entity in ((root, _TARGET), (mod, _SOURCE)):
        site.state.knowledge_facade = object()
        site.state.catalog_service = SimpleNamespace(member_ids={entity: (entity,)})
    catalogs = mounted_catalogs(root)
    assert _render(_section(), catalogs=catalogs).count(f'href="{_PATH}"') == 2
    del root.state.catalog_service.member_ids[_TARGET]
    _assert_table_only(_render(_section(), catalogs=catalogs))
