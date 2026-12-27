"""Exercise the writer, read-only repositories and guide article using actual paired test builds."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.evaluation.build.mod_guide import build_guide
from elden_rag.interfaces.seo_pages import _render_entry_html
from elden_rag.interfaces.seo_urls import PublicCatalog
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.guide_links import guide_evidence_languages
from test_mod_guide import _entry, _save


pytestmark = pytest.mark.synthetic_contract
_GUIDE = "tidal-guide"
_MOON = "er:mechanic:tidal-guide-moon-tide"
_SUN = "er:mechanic:tidal-guide-sun-tide"
_ENGLISH = "Ring the bell marked 月潮 to change the tide."


@pytest.fixture(scope="module")
def package(tmp_path_factory):
    folder = tmp_path_factory.mktemp("language-binding")
    source = _save(folder / "input", [
        _entry(summary_en=_ENGLISH),
        _entry(slug="sun-tide", en="Sun Tide", zh="日潮", aliases=["Solar Tide"],
               summary_en="Leave the bell still.", summary_zh="不要触碰时钟。"),
    ])
    build_guide(source, folder / "package")
    return folder / "package"


def _items(detail):
    return next(section.data.items for section in detail.sections if section.kind == "evidence")


@pytest.mark.parametrize("repository,layer", [(ReadOnlyRepository, "rag"), (DetailReadOnlyRepository, "detail")])
def test_guide_language_is_bound_to_the_chunk_not_the_presence_of_a_chinese_name(package, repository, layer):
    with repository.open_current(package / layer) as repo, SearchService(repo, defer_retrieval=True) as service:
        service.serving_dataset_id = _GUIDE
        facade = KnowledgeFacade(service)
        statements = []
        repo._connection.set_trace_callback(statements.append)
        detail = facade.get_entry_detail(_MOON)
        assert sum("FROM main.chunk_entities AS ce" in sql for sql in statements) == 1
        assert len(_items(detail)) == 2 and {item.language for item in _items(detail)} == {"en", "zh"}
        english = next(item for item in _items(detail) if item.language == "en")
        assert english.owner_entity_id == _MOON and english.text == "Moon Tide\n\n" + _ENGLISH
        assert EntryDetailService._evidence_language(english.text) == "zh"
        for lang in ("zh", "en"):
            page = _render_entry_html(
                dataset_id=_GUIDE, detail_dict=detail.model_dump(mode="json"), lang=lang,
                catalogs=(PublicCatalog(_GUIDE, "v1", "excerpt"),), base_url="https://example.test",
            )
            assert (_ENGLISH in page) == (lang == "en")
            assert (_entry()["summary_zh"] in page) == (lang == "zh")
        service.serving_dataset_id = "different-guide"
        assert all(item.language == "unknown" for item in _items(facade.get_entry_detail(_MOON)))


def test_projected_chunk_must_still_match_the_stored_proof_and_the_serving_build(package):
    with DetailReadOnlyRepository.open_current(package / "detail") as repo, SearchService(
        repo, defer_retrieval=True,
    ) as service:
        row = next(item.model_dump() for item in service.get_entity(_MOON).evidence if _ENGLISH in item.text)
        assert repo.guide_evidence_languages(_MOON, [row]) == ("en",)
        assert repo.guide_evidence_languages(_SUN, [row]) == ("unknown",)
        for key, invalid in (("chunk_id", "other"), ("evidence_id", "other"), ("text", "Altered English"),
                             ("source_refs", []), ("entity_id", _SUN), ("evidence_type", "fact")):
            assert repo.guide_evidence_languages(_MOON, [{**row, key: invalid}]) == ("unknown",)
        service.serving_dataset_id = _GUIDE
        detail = KnowledgeFacade(service).get_entry_detail(_MOON)
        reader = EntryDetailService(service)
        assert reader._guide_evidence_languages(detail.entry, [row], "different-build") == ("unknown",)
    assert repo.guide_evidence_languages(_MOON, [row]) == ("unknown",)
    with DetailReadOnlyRepository.open_current(package / "detail", public_only=True) as public:
        assert public.guide_evidence_languages(_MOON, [row]) == ("unknown",)


@pytest.mark.parametrize("change", [
    "language='zh-CN'", "rule_version='unknown'", "content_hash='wrong'", "title='foreign'",
    "document_ids_json='[]'", "entity_ids_json='[]'", "sources_json='[]'", "document_ids_json='invalid'",
])
def test_tampered_chunk_never_acquires_a_guide_language(package, change):
    with DetailReadOnlyRepository.open_current(package / "detail") as repo, SearchService(
        repo, defer_retrieval=True,
    ) as service, closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        repo._connection.backup(db)
        row = next(item.model_dump() for item in service.get_entity(_MOON).evidence if _ENGLISH in item.text)
        original = deepcopy(row)
        assert guide_evidence_languages(db, repo.build_id, _GUIDE, _MOON, [row]) == ("en",)
        db.execute("UPDATE chunks SET " + change + " WHERE chunk_id = ?", (row["chunk_id"],))
        assert guide_evidence_languages(db, repo.build_id, _GUIDE, _MOON, [row]) == ("unknown",)
        assert row == original
