"""Guide publication decisions are read from the mounted build, not the prepared catalogue."""
from contextlib import closing
import sqlite3

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from tests.rag.application.test_catalog import Repository


class Guide(Repository):
    is_mod_guide = True
    guide_dataset_id = "sample-guide"
    public_only = False
    _closed = False
    iter_guide_source_notices = DetailReadOnlyRepository.iter_guide_source_notices

    def __init__(self, db):
        self._connection = db


@pytest.fixture
def guide():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE sources(build_id, dataset, source_id, license, usage_restrictions, path)")
        db.executemany("INSERT INTO sources VALUES (?,?,?,?,?,?)", [
            ("stale", "sample-guide", "obsolete", "仅限本地", None, "PRIVATE"),
            ("test", "other-guide", "foreign", "仅供本机", None, "PRIVATE"),
        ])
        yield Guide(db)


@pytest.mark.parametrize(("source", "license_text", "restricted"), [
    ("guide:note", "Independent editorial text", False),
    ("guide:note", "本地只读", True),
    ("guide:note", "For local evaluation and display", True),
    ("local_regulation", "Internal data", True),
])
@pytest.mark.parametrize("prepared", [False, True])
def test_notices_read_once_for_this_guide_and_build_only(guide, tmp_path, source, license_text, restricted, prepared):
    if prepared:
        guide.database_path = tmp_path / "knowledge.sqlite3"
        with closing(CatalogService(guide)) as catalog:
            assert catalog.public_names_only
            catalog.write_projection()
    guide._connection.executemany("INSERT INTO sources VALUES (?,?,?,?,?,?)", [
        ("test", "sample-guide", "guide:summary", "Editorial", None, "PRIVATE"),
        ("test", "sample-guide", source, license_text, "local-full", "PRIVATE"),
    ])
    notices = list(guide.iter_guide_source_notices())
    assert len(notices) == 2
    assert all(set(ref) == {"source_id", "license", "usage_restrictions"} for ref in notices)
    queries = []
    guide._connection.set_trace_callback(queries.append)
    with closing(CatalogService(guide)) as catalog:
        assert catalog.prepared is prepared
        assert catalog.public_names_only is restricted
        assert "public_names_only" not in catalog._projection_binding()
        assert catalog.browse(CatalogQuery(regions=["Limgrave"]))["total"] == 1
        assert len(list(catalog.names_for_browse("default"))) == 3
        assert catalog.public_names_only is restricted
    assert len(queries) == 1


@pytest.mark.parametrize("missing_table", [False, True])
def test_missing_guide_sources_limit_public_reads_without_disabling_local_browsing(guide, missing_table):
    if missing_table:
        guide._connection.execute("DROP TABLE sources")
    with closing(CatalogService(guide)) as catalog:
        assert catalog.public_names_only is True
        assert catalog.browse(CatalogQuery(types=["weapon"]))["total"] == 2


def test_ordinary_catalogues_and_standalone_releases_do_not_read_guide_notices():
    def forbidden():
        pytest.fail("must not query private guide sources")

    normal, release = Repository(), Repository()
    release.is_mod_guide = release.public_only = release.verified_public_release = True
    for repo in (normal, release):
        repo.iter_guide_source_notices = forbidden
        with closing(CatalogService(repo)) as catalog:
            assert catalog.public_names_only is False
    release.verified_public_release = False
    with closing(CatalogService(release)) as catalog:
        assert catalog.public_names_only is True


def test_name_rows_ignore_gallery_order_and_never_read_ranking_aliases_or_stats(monkeypatch):
    class Names(Repository):
        def iter_entities(self):
            for index, (zh, en, dlc) in enumerate((("A", "Zulu", None), ("B", "Beta", False), ("C", "Alpha", True))):
                yield {"entity_id": str(index), "entity_type": "weapon", "name_zh": zh, "name_en": en,
                       "description": "PRIVATE", "is_dlc": dlc}

        def iter_acquisitions(self):
            return iter(())

        def iter_detail_records(self):
            return iter(())

    def forbidden(*args, **kwargs):
        pytest.fail("name rows must not consult private filters")

    with closing(CatalogService(Names())) as catalog:
        catalog.bind_illustrations({"1"})
        assert catalog.browse(CatalogQuery())["items"][0]["id"] == "1"
        for key in ("browse", "_name_matches", "_compute_facets", "_matching_canonical_ids"):
            monkeypatch.setattr(catalog, key, forbidden)
        for sort, ids in (("default", "012"), ("name_asc", "012"), ("name_desc", "210"),
                          ("name_en_asc", "210"), ("name_en_desc", "012")):
            rows = list(catalog.names_for_browse(sort))
            assert [r["id"] for r in rows] == list(ids)
            assert all(set(r) == {"id", "name", "name_en", "type", "types", "dlc"} for r in rows)
        assert [r["dlc"] for r in rows] == [None, 0, 1]
        rows[0]["types"].clear()
        assert next(catalog.names_for_browse("default"))["types"] == ["weapon"]
    assert not list(catalog.names_for_browse("default"))
