from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from pydantic import ValidationError

from elden_rag.application.catalog import CatalogQuery, CatalogService


class _Repository:
    build_id = "sample"

    def __init__(self, alternate: str = "Silver Greatsword") -> None:
        self.names = {
            "w1": [("alias", alternate), ("alias", "Old Silver Greatsword"), ("alias", "50%_Fire")],
            "form": [("name_zh", "银白剑"), ("name_en", "Moonlit Sword"), ("form_alias", "月晕")],
            "w2": [("evidence_alias", "GREATsword"), ("shared_alias", "Lunar")],
            "w3": [("alias", "火焰"), ("alias", "炎龙"), ("alias", "Lunar Steel")],
            "ash": [("alias", "Steel Greatsword")],
        }
        self.reads: Counter[str] = Counter()

    def iter_entities(self):
        for eid, kind, zh, en, dlc in (
            ("w1", "weapon", "月刃", "Azure", False),
            ("form", "weapon", "银白剑", "Moonlit Sword", False),
            ("w2", "weapon", "骑士大剑", "Knight's Greatsword", True),
            ("w3", "weapon", "火焰剑", "Red Blade", False),
            ("ash", "skill", "银辉", "Art", False),
            ("loc", "location", "古塔", "Old Tower", False),
        ):
            yield {
                "entity_id": eid, "entity_type": kind, "name_zh": zh, "name_en": en, "is_dlc": dlc,
                "identity_id": "sword" if eid in ("w1", "form") else None, "identity_primary": eid == "w1",
                "description": "能释放大剑战技。Receives the Silver Greatsword." if eid == "w3" else "",
            }

    def _aliases(self, mid):
        for i, (kind, spelling) in enumerate(self.names.get(mid, ())):
            yield {"entity_id": mid, "alias_id": f"{mid}-{i}", "alias_type": kind, "alias": spelling}

    def iter_alias_records(self):
        self.reads["all"] += 1
        for eid in self.names:
            yield from self._aliases(eid)

    def aliases_for_entity(self, mid):
        self.reads[mid] += 1
        yield from self._aliases(mid)

    def iter_acquisitions(self):
        for eid, region in (("w1", "North"), ("w2", "South"), ("w3", "East")):
            yield {"entity_id": eid, "region": region, "acquisition_type": "merchant"}

    def iter_stats(self):
        for eid, weight in (("w1", 4), ("w2", 9), ("w3", 3)):
            yield {"entity_id": eid, "context": "shared", "weight": weight}


def _query(text: str, **filters) -> CatalogQuery:
    return CatalogQuery(query=text, name_only=True, **filters)


@pytest.mark.parametrize("other", [{"require_all_terms": True}, {"exact_names": ["Moon"]}])
@pytest.mark.parametrize("text", ["", "moon"])
def test_name_mode_rejects_incompatible_requests(other, text):
    with pytest.raises(ValidationError, match="name_only"):
        _query(text, **other)
    with pytest.raises(ValidationError, match="name_only"):
        CatalogQuery(query=text, name_only="true")


@pytest.mark.parametrize("prepared", [False, True])
def test_original_spelling_member_names_and_literal_boundaries(tmp_path, prepared):
    repo = _Repository()
    if prepared:
        repo.database_path = tmp_path / "knowledge.sqlite3"
        with closing(CatalogService(repo)) as builder:
            builder.write_projection()
    with closing(CatalogService(repo)) as catalog:
        assert catalog.prepared == prepared
        original = catalog.browse(CatalogQuery())
        assert catalog.browse(_query(" \t ")) == original
        repo.reads.clear()
        assert catalog.browse(_query("大剑"))["items"][0]["id"] == "w2"
        assert not repo.reads
        results = catalog.browse(_query("  grEATsWORD  "))
        assert {r["id"]: r.get("matched_name") for r in results["items"]} == {
            "w1": "Silver Greatsword", "w2": None, "ash": "Steel Greatsword",
        }
        assert "matched_name" not in next(r for r in results["items"] if r["id"] == "w2")
        assert catalog.browse(_query("moonlit"))["items"][0]["matched_name"] == "Moonlit Sword"
        assert catalog.browse(_query("银白"))["items"][0]["matched_name"] == "银白剑"
        assert catalog.browse(_query("月晕"))["items"][0]["matched_name"] == "月晕"
        assert catalog.browse(_query("%_"))["items"][0]["matched_name"] == "50%_Fire"
        assert repo.reads == Counter(w1=1, form=1, ash=1)
        for query in ("火焰\n炎龙", "Azure\nSilver", "银 白", "Receives", "银晕", "Silver  Great"):
            assert catalog.browse(_query(query))["total"] == 0
        assert catalog.browse(CatalogQuery(query="Receives", require_all_terms=True))["total"] == 1
        assert catalog.browse(CatalogQuery(query="银白"))["total"] == 1
        assert catalog.browse(CatalogQuery(exact_names=["Moonlit Sword"]))["total"] == 0
        assert catalog.browse(CatalogQuery()) == original


@pytest.mark.parametrize("prepared", [False, True])
def test_width_equivalent_name_fragments_keep_literal_spacing_and_original_alias(tmp_path, prepared):
    class VariantNames(_Repository):
        def iter_entities(self):
            for row in super().iter_entities():
                if row["entity_id"] == "w2":
                    row.update(name_zh="银钟长袍（轻装）", name_en="Silver Robe (Altered)")
                yield row

    repo = VariantNames("银钟护符＋２")
    if prepared:
        repo.database_path = tmp_path / "knowledge.sqlite3"
        with closing(CatalogService(repo)) as builder:
            builder.write_projection()
    with closing(CatalogService(repo)) as catalog:
        assert catalog.prepared == prepared
        for query in ("长袍（轻装）", "长袍(轻装)", "ＲＯＢＥ （ＡＬＴＥＲＥＤ）"):
            row, = catalog.browse(_query(query))["items"]
            assert row["id"] == "w2" and row["name"] == "银钟长袍（轻装）"
            assert "matched_name" not in row
            assert catalog.eligible_entity_ids(_query(query, scope="base")) == set()
        for query in ("护符＋２", "护符+2", "护符＋2"):
            row, = catalog.browse(_query(query))["items"]
            assert row["id"] == "w1" and row["matched_name"] == "银钟护符＋２"
        for query in ("护符+3", "护符 +2", "银钟 护符", "Robe  (Altered)", "长袍(轻 装)"):
            assert not catalog.browse(_query(query))["items"]


def test_number_at_end_of_title_is_not_a_prefix_of_another_grade():
    repo = _Repository("银露瓶＋１")
    repo.names["w2"].append(("alias", "银露瓶＋１１"))
    repo.names["w3"].append(("alias", "银露瓶＋１０"))
    with closing(CatalogService(repo)) as catalog:
        assert [item["id"] for item in catalog.browse(_query("银露瓶+1"))["items"]] == ["w1"]
        assert [item["id"] for item in catalog.browse(_query("露瓶＋１１"))["items"]] == ["w2"]
        assert catalog.browse(_query("银露瓶+"))["total"] == 3


def test_legacy_projection_hints_are_never_display_names(monkeypatch):
    monkeypatch.setattr(
        "elden_rag.application.catalog_builder.build_location_disambiguation",
        lambda entities, links: ({"loc": "古塔"}, {"loc": {"zh": "雪山", "en": "Snowfield"}}),
    )
    with closing(CatalogService(_Repository())) as catalog:
        for hint in ("雪山", "SnowFIELD"):
            before = catalog.browse(CatalogQuery(query=hint))
            assert before["total"] == 1
            assert catalog.browse(_query(hint))["total"] == 0
            assert catalog.browse(CatalogQuery(query=hint)) == before
        assert catalog.browse(_query("tower"))["items"][0]["disambiguation_hint"] == "雪山"


def test_full_range_filters_dynamic_facets_and_stable_pagination():
    with closing(CatalogService(_Repository())) as catalog:
        catalog.bind_illustrations({"w1", "w3"})
        request = _query("greatsword", types=["weapon"], limit=1, sort="name_en_desc")
        pages = [catalog.browse(request.model_copy(update={"offset": i})) for i in range(3)]
        assert [row["id"] for page in pages for row in page["items"]] == ["w2", "w1"]
        assert all(p["total"] == 2 and p["facets"] == pages[0]["facets"] for p in pages)
        assert pages[0]["type_unfiltered_total"] == 3
        assert pages[0]["category_counts"]["weapons"] == 3
        assert {f["value"]: f["count"] for f in pages[0]["facets"]["types"]} == {"weapon": 2, "skill": 1}
        assert {f["value"] for f in pages[0]["facets"]["regions"]} == {"North", "South"}
        assert catalog.eligible_entity_ids(request) == {"w1", "form", "w2"}
        restricted = catalog.facets_for_query(request, base_entity_ids=frozenset({"form", "w3"}))
        assert {f["value"] for f in restricted["regions"]} == {"North"}
        for filters, expected in (
            ({"scope": "dlc"}, "w2"), ({"illustrated": True}, "w1"), ({"regions": ["North"]}, "w1"),
            ({"numeric_conditions": [{"field": "weight", "operator": "lt", "value": 5}]}, "w1"),
        ):
            query = _query("greatsword", types=["weapon"], **filters)
            assert [row["id"] for row in catalog.browse(query)["items"]] == [expected]
            assert expected in catalog.eligible_entity_ids(query)


def test_legacy_member_without_alias_rows_and_repository_without_bulk_reader():
    repo = _Repository()
    repo.iter_alias_records = None
    repo.names["form"] = []
    with closing(CatalogService(repo)) as catalog:
        result = catalog.browse(_query("moonlit"))
        assert result["total"] == 1
        assert result["items"][0]["matched_name"] == "Moonlit Sword"
        assert catalog.eligible_entity_ids(_query("moonlit")) == {"w1", "form"}


def test_broad_queries_read_source_once_for_concurrent_pages(monkeypatch):
    monkeypatch.setattr("elden_rag.application.catalog._NAME_LOOKUP_LIMIT", 1)
    repo = _Repository()
    with closing(CatalogService(repo)) as catalog:
        repo.reads.clear()
        with ThreadPoolExecutor(max_workers=3) as pool:
            answers = list(pool.map(catalog.browse, [_query("Greatsword", limit=1, offset=i) for i in range(3)]))
        assert len({p["items"][0]["id"] for p in answers}) == 3
        assert repo.reads == Counter(all=1)
        assert catalog.browse(_query("Lunar"))["total"] == 2
        assert repo.reads == Counter(all=1)


def test_full_and_point_reads_agree_and_never_share_spellings_between_builds(monkeypatch):
    with closing(CatalogService(_Repository())) as point, closing(CatalogService(_Repository())) as scan:
        baseline = point.browse(_query("greatsword"))
        monkeypatch.setattr("elden_rag.application.catalog._NAME_LOOKUP_LIMIT", 0)
        assert scan.browse(_query("greatsword")) == baseline
        with closing(CatalogService(_Repository("Copper Pike"))) as other:
            assert other.browse(_query("Copper"))["total"] == 1
            assert point.browse(_query("Copper"))["total"] == 0
            assert scan.browse(_query("Copper"))["total"] == 0
