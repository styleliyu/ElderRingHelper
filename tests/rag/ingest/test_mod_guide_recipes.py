"""Bilingual editorial crafting formulas use complete, same-build link groups."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.domain.entry_detail import GuideLinkedEntry
from elden_rag.domain.guide import guide_link_types
from elden_rag.evaluation.build.mod_guide import build_guide, check_guide
from elden_rag.ingest.mod_guide import load_guide
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.seo_guide_links import render_guide_links
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.guide_links import GuideLinkIndex
from test_mod_guide import _entry, _save


pytestmark = pytest.mark.synthetic_contract
DATASET = "tidal-guide"
PRODUCT = "er:consumable:tidal-guide-powder"
SAND = "er:material:tidal-guide-sand"
WAX = "er:item:tidal-guide-beeswax"
BOOK = "er:item:tidal-guide-book"
ZH = "铃粉 ×50 ← 金砂 ×2 + 蜂蜡 ×3"
EN = "Chime Powder ×50 ← Gold Sand ×2 + Beeswax ×3"
UNLOCK = ("从潮汐笔记学习配方", "Learn the recipe from the Tidal Notes")


def _entries(zh: str = ZH, en: str = EN) -> list[dict]:
    return [
        _entry(kind="consumable", slug="powder", zh="铃粉", en="Chime Powder", aliases=[],
               summary_zh=f"{zh}。{UNLOCK[0]}。", summary_en=f"{en}. {UNLOCK[1]}."),
        _entry(kind="material", slug="sand", zh="金砂", en="Gold Sand", aliases=[]),
        _entry(kind="item", slug="beeswax", zh="蜂蜡", en="Beeswax", aliases=[]),
        _entry(kind="item", slug="book", zh="潮汐笔记", en="Tidal Notes", aliases=[]),
    ]


def _links(zh: str = ZH, en: str = EN) -> list[dict]:
    return [
        dict(from_slug="powder", to_slug=slug, reviewed=True, kind="crafting_ingredient",
             evidence_slug="powder", evidence_zh=zh, evidence_en=en,
             qualifier_zh=f"×{amount}", qualifier_en=f"×{amount}")
        for slug, amount in (("sand", 2), ("beeswax", 3))
    ] + [
        dict(from_slug="powder", to_slug="book", reviewed=True, kind="recipe_unlock",
             evidence_slug="powder", evidence_zh=UNLOCK[0], evidence_en=UNLOCK[1]),
    ]


def _source(folder: Path, rows=None, links=None) -> Path:
    payload = b"".join(json.dumps(link).encode() + b"\n" for link in (links or _links()))
    _save(folder, rows or _entries(), links_sha256=sha256(payload).hexdigest())
    (folder / "links.jsonl").write_bytes(payload)
    return folder


@pytest.fixture(scope="module")
def package(tmp_path_factory):
    root = tmp_path_factory.mktemp("guide-crafting")
    path, source = root / "package", _source(root / "review")
    report = build_guide(source, path)
    check_guide(path, source)
    assert report["link_kinds"] == {"crafting_ingredient": 2, "recipe_unlock": 1}
    return path


def test_only_item_categories_form_crafting_links():
    for kind in ("consumable", "material", "item"):
        assert guide_link_types("recipe_unlock", kind, "item")
        assert not guide_link_types("recipe_unlock", kind, "material")
        for other in ("consumable", "material", "item"):
            assert guide_link_types("crafting_ingredient", kind, other)
        assert not guide_link_types("crafting_ingredient", kind, "weapon")
    for kind in ("recipe_unlock", "crafting_ingredient"):
        assert not guide_link_types(kind, "weapon", "item")


def test_crafting_filters_read_verified_roles_without_duplicating_products(package):
    with DetailReadOnlyRepository.open_current(package / "detail") as repo, closing(CatalogService(repo)) as catalog:
        facets = catalog.summary()["facets"]["guide_roles"]
        assert {row["value"]: row["count"] for row in facets} == {
            "craftable": 1, "ingredient": 2, "recipe_book": 1, "needs_book": 1,
        }
        for roles, expected in (
            (["craftable", "needs_book"], {PRODUCT}),
            (["ingredient"], {SAND, WAX}),
            (["ingredient", "recipe_book"], {SAND, WAX, BOOK}),
            (["fixed_art"], set()),
        ):
            request = CatalogQuery(guide_roles=roles)
            assert {row["id"] for row in catalog.browse(request)["items"]} == expected
            assert catalog.eligible_entity_ids(request) == expected
        by_name = catalog.browse(CatalogQuery(guide_roles=["ingredient"], query="金砂"))
        assert [row["id"] for row in by_name["items"]] == [SAND]


def test_wire_quantities_match_in_both_directions_without_extra_sql_columns(package):
    with DetailReadOnlyRepository.open_current(package / "detail") as repo, SearchService(
        repo, defer_retrieval=True,
    ) as service:
        assert len(repo._connection.execute("PRAGMA table_info(guide_links)").fetchall()) == 9
        app = create_app(facade=KnowledgeFacade(service), dataset_id=DATASET,
                         project_root=package.parent, mcp_enabled=False, ui_enabled=False)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            detail = client.get(f"/v1/entries/{PRODUCT}/detail").json()
            links = {link["entity_id"]: link for link in detail["guide_links"]}
            assert list(links) == [SAND, WAX, BOOK]
            assert links[BOOK]["kind"] == "recipe_unlock" and "recipe" not in links[BOOK]
            for eid, count in ((SAND, 2), (WAX, 3)):
                expected = {"ingredient_quantity": count, "output_quantity": 50}
                assert links[eid]["direction"] == "outgoing" and links[eid]["recipe"] == expected
                ingredient = client.get(f"/v1/entries/{eid}/detail").json()
                reverse, = ingredient["guide_links"]
                assert reverse["entity_id"] == reverse["evidence_id"] == PRODUCT
                assert reverse["direction"] == "incoming" and reverse["recipe"] == expected
                assert reverse["qualifier_zh"] == reverse["qualifier_en"] == f"×{count}"
                incoming = render_guide_links(ingredient, DATASET, "en", "")
                assert "Chime Powder</a> ×50" in incoming and f"×{count}</p>" in incoming
                assert "Used per batch" in incoming
            for lang, quote, unlock in (("zh", ZH, "解锁"), ("en", EN, "Learn to craft")):
                body = render_guide_links(detail, DATASET, lang, quote + " " + " ".join(UNLOCK))
                assert unlock in body and body.count(quote) == 1
                assert "×50</h3>" in body and "</a> ×2" in body and "</a> ×3" in body
                assert body.index("</a> ×2") < body.index("</a> ×3")
                assert "Applies to" not in body and "适用范围" not in body
            assert not render_guide_links(detail, DATASET, "en", EN + ".5")
            for recipe in (None, {"output_quantity": 50, "ingredient_quantity": 3},
                           {"output_quantity": True, "ingredient_quantity": 2}):
                with pytest.raises(ValueError):
                    GuideLinkedEntry.model_validate(dict(links[SAND], recipe=recipe))
            tampered = deepcopy(detail)
            tampered["guide_links"][0]["recipe"]["output_quantity"] = 100
            assert not render_guide_links(tampered, DATASET, "en", EN)


@pytest.mark.parametrize("zh,en", [
    (ZH.replace("铃粉", "铃"), EN), (ZH, EN.replace("Chime Powder", "Powder")),
    (ZH.replace("金砂", "金沙"), EN), (ZH, EN.replace("Beeswax", "Wax")),
    (ZH, EN.replace("×50", "×5")), (ZH, EN.replace("×3", "×4")),
    (ZH, EN.replace("Gold Sand ×2 + Beeswax ×3", "Beeswax ×3 + Gold Sand ×2")),
    (ZH.replace("×2", "×02"), EN), (ZH.replace("×50", "×0"), EN),
    (ZH.replace("×2", "×-2"), EN), (ZH.replace("×2", "×2.5"), EN),
    (ZH.replace("×2", "×２"), EN), (ZH.replace("×2", "x2"), EN),
    (ZH.replace(" ← ", "←"), EN), (ZH.replace(" + ", "+"), EN), (ZH, EN + "."),
    (ZH + " + 金砂 ×2", EN + " + Gold Sand ×2"),
])
def test_bad_formula_rejected_even_when_both_quotes_exist(tmp_path, zh, en):
    with pytest.raises(ValueError):
        load_guide(_source(tmp_path / "source", _entries(zh, en), _links(zh, en)))


@pytest.mark.parametrize("error", [
    "missing", "duplicate", "mixed", "wrong-end", "wrong-type", "wrong-note", "missing-count",
    "bad-count", "different-count", "count-prefix", "formula-prefix", "wrong-witness",
])
def test_links_must_describe_the_complete_reviewed_formula(tmp_path, error):
    rows, links = _entries(), _links()
    if error == "missing":
        del links[1]
    elif error == "duplicate":
        links.append(links[0])
    elif error == "mixed":
        other_zh, other_en = ZH.replace("×50", "×1"), EN.replace("×50", "×1")
        rows[0]["summary_zh"] += other_zh
        rows[0]["summary_en"] += other_en
        links[1].update(evidence_zh=other_zh, evidence_en=other_en)
    elif error == "wrong-end":
        links[0]["to_slug"] = "book"
    elif error == "wrong-type":
        rows[1]["kind"] = "weapon"
    elif error == "wrong-note":
        rows[3]["kind"] = "material"
    elif error == "missing-count":
        links[0].update(qualifier_zh=None, qualifier_en=None)
    elif error == "bad-count":
        links[0].update(qualifier_zh="×3", qualifier_en="×3")
    elif error == "different-count":
        links[0]["qualifier_en"] = "×3"
    elif error == "count-prefix":
        rows = _entries(ZH + "0", EN + "0")
    elif error == "formula-prefix":
        rows = _entries(ZH + " + 盐 ×1", EN + " + Salt ×1")
    elif error == "wrong-witness":
        rows[1].update(summary_zh=ZH, summary_en=EN)
        links[0]["evidence_slug"] = "sand"
    with pytest.raises(ValueError):
        load_guide(_source(tmp_path / "source", rows, links))


@pytest.mark.parametrize("change", [
    "DELETE FROM guide_links WHERE target_id=?",
    "UPDATE guide_links SET target_id='er:item:tidal-guide-missing' WHERE target_id=?",
    "UPDATE guide_links SET qualifier_zh='×3', qualifier_en='×3' WHERE target_id=?",
    "UPDATE guide_links SET evidence_id=target_id WHERE target_id=?",
    "UPDATE guide_links SET evidence_en='Different formula' WHERE target_id=?",
    "UPDATE entities SET name_zh='其他材料' WHERE entity_id=?",
    "UPDATE entities SET source_refs_json='[]' WHERE entity_id=?",
    "UPDATE entities SET subcategory='other' WHERE entity_id=?",
    "INSERT INTO guide_links SELECT build_id,source_id,'er:item:tidal-guide-orphan',kind,evidence_id,"
    "evidence_zh,evidence_en,qualifier_zh,qualifier_en FROM guide_links WHERE target_id=?",
])
def test_read_discards_entire_corrupt_recipe_but_keeps_independent_unlock(package, change):
    manifest = json.loads((package / "detail" / "current-manifest.json").read_bytes())
    path = package / "detail" / manifest["database_path"]
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(":memory:")) as db:
        source.backup(db)
        db.execute(change, (SAND,))
        db.execute("PRAGMA query_only=ON")
        index = GuideLinkIndex.load(db, manifest["active_build_id"], DATASET)
        assert [link.kind for link in index.links] == ["recipe_unlock"]
        assert not index.by_entity.get(SAND) and not index.by_entity.get(WAX)
