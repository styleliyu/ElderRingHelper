"""Offline publication of independently written, scoped mod reference entries."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.evaluation.build.mod_guide import build_guide, check_guide, stage_guide, withdraw_guide
from elden_rag.ingest.mod_guide import load_guide
from elden_rag.retrieval.base import SearchRequest
from elden_rag.storage.repository import ReadOnlyRepository


def _entry(**changes):
    return {
        "slug": "moon-tide", "zh": "月潮", "en": "Moon Tide", "kind": "mechanic",
        "summary_zh": "在试验岛上敲钟可以改变潮位。", "summary_en": "Ring the bell on Test Island to change the tide.",
        "aliases": ["敲钟", "Tide Bell"],
        "sources": [{"url": "https://docs.example.org/mod#tide", "locator": "Play / Tides", "revision": "r3"}],
        **changes,
    }


def _save(source: Path, rows=None, **changes):
    source.mkdir()
    records = b"".join(json.dumps(row, ensure_ascii=False).encode() + b"\n"
                       for row in ([_entry()] if rows is None else rows))
    spec = {
        "format": "mod-guide-v1", "purpose": "evaluation", "dataset": "tidal-guide",
        "edition": "guide-2026-01-01", "captured_at": "2026-01-01", "label": "潮汐 · 玩法指南",
        "label_en": "Tidal Guide", "source_hosts": ["docs.example.org"],
        "license": "original editorial summary", "uses": ["local", "display"], "reviewed": True,
        "entries_sha256": sha256(records).hexdigest(), **changes,
    }
    (source / "manifest.json").write_text(json.dumps(spec), encoding="utf8")
    (source / "entries.jsonl").write_bytes(records)
    return source


def test_independent_bilingual_guide_has_real_search_detail_and_auditable_provenance(tmp_path):
    source = _save(tmp_path / "src", [_entry(), _entry(
        kind="weapon", slug="bell-mace", zh="潮钟锤", en="Tidal Mace", aliases=["潮汐锤"],
        summary_zh="回到试验岛的钟楼寻找这把锤。", summary_en="Return to the bell tower on Test Island to find the mace.",
    )])
    package = tmp_path / "package"
    report = build_guide(source, package)
    assert report["entities"] == 2 and report["kinds"] == {"mechanic": 1, "weapon": 1}
    checked = check_guide(package, source)
    assert checked.publication.scope == "excerpt" and checked.publication.baseline is None
    assert checked.publication.identity.dataset == "tidal-guide"
    assert checked.publication.languages == ("zh-CN", "en")
    with closing(sqlite3.connect(package / "standard.sqlite3")) as db:
        assert db.execute("SELECT dataset,scope FROM releases").fetchall() == [("tidal-guide", "excerpt")]
        assert "Play / Tides" in db.execute("SELECT * FROM sources").fetchone()[-1]
        assert db.execute("SELECT count(*) FROM configurations").fetchone() == (0,)
    for layer in ("rag", "detail"):
        db_path = package / layer / report[layer + "_build_id"] / "knowledge.sqlite3"
        with closing(sqlite3.connect(db_path)) as db:
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert db.execute("SELECT DISTINCT dataset FROM sources").fetchall() == [("tidal-guide",)]
            assert db.execute("SELECT count(*) FROM acquisitions").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM stats").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM aliases WHERE alias = 'Tide Bell'").fetchone() == (1,)
            rows = db.execute("SELECT language, text, json_extract(sources_json, '$[0].table') FROM chunks ORDER BY language").fetchall()
            assert len(rows) == 4 and [row[0] for row in rows] == ["en", "en", "zh-CN", "zh-CN"]
            assert all(row[2] == "mod_guide" for row in rows)
            assert ("en", "Moon Tide\n\n" + _entry()["summary_en"], "mod_guide") in rows
            assert db.execute("SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH '\"Island\"'").fetchone()[0] >= 1
    with pytest.raises(FileExistsError):
        build_guide(source, package)
    with pytest.raises(ValueError, match="evaluation"):
        check_guide(package, source, approval=checked.report_sha256)


@pytest.mark.parametrize("changes", [
    {"dataset": "eldenring"}, {"dataset": "reforged"}, {"dataset": "a-../-guide"}, {"reviewed": False},
    {"scope": "overlay"}, {"uses": ["local"]}, {"uses": ["display"]}, {"uses": ["local", "display", "redistribute"]},
    {"license": "pending"}, {"source_hosts": []}, {"entries_sha256": "f" * 64},
])
def test_rejects_unreviewed_or_misrepresented_collection(tmp_path, changes):
    with pytest.raises(ValueError):
        load_guide(_save(tmp_path / "src", **changes))


@pytest.mark.parametrize("url", [
    "http://docs.example.org/unsafe", "file:///C:/private", "https://docs.example.org.evil.org/",
    "https://user:pass@docs.example.org/", "https://docs.example.org:8080/", "https://docs.example.org/?key=x",
    "https://docs.example.org\\@not.example.org/", "https://docs.example.org/\nprivate",
])
def test_rejects_invalid_or_unreviewed_links(tmp_path, url):
    row = _entry(sources=[dict(_entry()["sources"][0], url=url)])
    with pytest.raises(ValueError):
        load_guide(_save(tmp_path / "src", [row]))


@pytest.mark.parametrize("rows", [
    [], [_entry(), _entry(kind="item")], [_entry(sources=[])], [_entry(summary_en="")],
    [_entry(aliases=["MOON  TIDE"])], [_entry(aliases=["Bell", "bell"])], [_entry(slug="a:b")],
    [_entry(stats={"weight": 3})], [_entry(summary_zh="待定")], [_entry(zh="无\n效")],
])
def test_rejects_ambiguous_rows_and_fields_outside_editorial_scope(tmp_path, rows):
    target = tmp_path / "package"
    with pytest.raises(ValueError):
        build_guide(_save(tmp_path / "src", rows), target)
    assert not target.exists()


def test_tamper_rejection_and_no_staging_without_bound_vectors(tmp_path):
    source = _save(tmp_path / "src", purpose="release")
    package = tmp_path / "package"
    build_guide(source, package)
    checked = check_guide(package, source)
    with pytest.raises(ValueError, match="approval"):
        check_guide(package, source, approval="e" * 64)
    old, new = tmp_path / "registry.json", tmp_path / "new.json"
    base = dict(identity=dict(game="eldenring", dataset="eldenring", release="abc"),
                scope="excerpt", languages=["en"], label_en="Base", rag_sha256="1"*64, detail_sha256="2"*64)
    old.write_text(json.dumps(dict(schema_version=2, base=base, datasets=[])))
    with pytest.raises(ValueError, match="hybrid"):
        stage_guide(old, new, directory=package, source=source, approval=checked.report_sha256,
                    runtime=tmp_path / "unused", feedback=tmp_path / "feedback")
    assert not new.exists()
    (package / "standard.sqlite3").write_bytes(b"replaced")
    with pytest.raises(ValueError, match="integrity"):
        check_guide(package, source)
    (source / "entries.jsonl").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        load_guide(source)


def test_guide_withdrawal_never_removes_a_non_guide_or_modifies_prior_registry(tmp_path):
    old, new = tmp_path / "registry.json", tmp_path / "staged.json"
    old.write_text(json.dumps(dict(schema_version=2, datasets=[{"id": "tidal-guide"}, {"id": "other"}])))
    before = old.read_bytes()
    with pytest.raises(ValueError):
        withdraw_guide(old, new, "other")
    withdraw_guide(old, new, "tidal-guide")
    assert json.loads(new.read_bytes())["datasets"] == [{"id": "other"}]
    assert old.read_bytes() == before


def test_guide_search_treats_descriptive_terms_as_prose_and_honors_manual_categories(tmp_path):
    source = _save(tmp_path / "src", [_entry(
        kind="weapon", slug="bell-mace", zh="潮钟锤", en="Tidal Mace", aliases=["潮汐锤"],
        summary_zh="潮钟锤的战技能改变试验岛的潮位。", summary_en="Use its skill to change the tide on Test Island.",
    )])
    package = tmp_path / "package"
    build_guide(source, package)
    with ReadOnlyRepository.open_current(package / "rag") as repo, SearchService(repo) as service:
        assert repo.is_mod_guide
        request = SearchRequest(query="潮钟锤战技是什么")
        assert tuple(service.search(request).ordered_result_ids) == ("er:weapon:tidal-guide-bell-mace",)
        assert request.automatic_conditions
        assert not service.search(SearchRequest(query="潮钟锤", entity_types=("skill",))).ordered_result_ids


def test_guide_english_description_uses_own_body_without_a_vector_service(tmp_path):
    source = _save(tmp_path / "src", [
        _entry(summary_en="The ferryman gives a cobalt compass for recovering a lost journal."),
        _entry(slug="echo", zh="夜响", en="Night Echo", aliases=["Echo Bell"],
               summary_en="Strike a bell for a buff to heavy attacks after each dodge."),
        _entry(slug="lake", zh="大湖", en="The Silent Lake", aliases=["Quiet Bay"],
               summary_en="Visit the submerged town by the lake at night."),
        _entry(slug="pilot", zh="摆渡人", en="Ferryman", aliases=[],
               summary_en="Row across the open water to reach the fishing village."),
    ])
    package = tmp_path / "package"
    build_guide(source, package)
    with ReadOnlyRepository.open_current(package / "rag") as repo, SearchService(repo) as service:
        question = "Where can I get the cobalt compass from a ferryman?"
        request = SearchRequest(query=question, limit=5)
        plan = service.planner.plan(request)
        assert plan.diagnostics["guide_english_clues"] == ("cobalt", "compass", "ferryman")
        assert plan.request.query == question.casefold()
        assert list(service.search(request).ordered_result_ids) == ["er:mechanic:tidal-guide-moon-tide"]
        for name in ("Night Echo", "Quiet Bay", "The Silent Lake"):
            assert "guide_english_clues" not in service.planner.plan(name).diagnostics
        for missing in (
            "Which beast steals a cobalt lamp in the underwater forest?",
            "Which halberd can smash stone with heavy attacks?",
            "How do I equip an invisible dragon in my courtyard?",
        ):
            result = service.search(SearchRequest(query=missing))
            assert not result.ordered_result_ids and not result.weak_results


def test_guide_returns_the_requested_owner_not_the_items_used_as_clues(tmp_path):
    source = _save(tmp_path / "src", [
        _entry(slug="tide-runner", zh="踏浪人", en="Tide Runner", kind="class", aliases=[],
               summary_zh="踏浪人一开始就有潮钟锤和灯芯盾。",
               summary_en="The Tide Runner starts with a Tide Mace and a Wick Shield."),
        _entry(slug="sun-runner", zh="逐日者", en="Sun Runner", kind="class", aliases=[],
               summary_zh="逐日者开局有潮钟锤、落日弓和 17 支箭。",
               summary_en="The Sun Runner starts with a Tide Mace, a Sunset Bow and 17 arrows."),
        _entry(slug="wharf-trader", zh="码头商人", en="Wharf Merchant", kind="npc", aliases=[],
               summary_zh="码头商人出售灯芯盾、潮钟锤和落日弓。",
               summary_en="The Wharf Merchant sells a Wick Shield, a Tide Mace and a Sunset Bow."),
        _entry(slug="boatman", zh="船夫", en="Ferryman", kind="npc", aliases=[],
               summary_zh="船夫出售灯芯盾和落日弓。潮钟锤曾经是他的配武。",
               summary_en="The Ferryman sells a Wick Shield and a Sunset Bow. He once wielded a Tide Mace."),
        _entry(slug="bell", zh="潮钟锤", en="Tide Mace", kind="weapon", aliases=[],
               summary_zh="两种初始职业都能同时带上潮钟锤和灯芯盾。",
               summary_en="Find this Tide Mace next to a Wick Shield."),
        _entry(slug="wick", zh="灯芯盾", en="Wick Shield", kind="shield", aliases=[],
               summary_zh="在旧港口能买到灯芯盾。",
               summary_en="Buy the medium shield near Old Harbour for a few coins."),
        _entry(slug="wolf", zh="星狼", en="Starlit Wolf", kind="creature", aliases=[],
               summary_zh="这是星狼的成年个体。",
               summary_en="A wolf with two variants in the mountains."),
        _entry(slug="wolf-ashes", zh="星狼的骨灰", en="Starlit Wolf Ashes", kind="spirit_ash", aliases=[],
               summary_zh="星狼的两个骨灰变种位于山中。",
               summary_en="Find both variants of Starlit Wolf Ashes in the mountains."),
    ])
    package = tmp_path / "package"
    build_guide(source, package)
    with ReadOnlyRepository.open_current(package / "rag") as repo, SearchService(repo) as service:
        for query, expected in (
            ("哪个出身一开始就有潮钟锤和灯芯盾？", "er:class:tidal-guide-tide-runner"),
            ("Which class starts with a Tide Mace and a Wick Shield?", "er:class:tidal-guide-tide-runner"),
            ("Which starting class gets a Tide Mace, a Sunset Bow and 17 arrows together?", "er:class:tidal-guide-sun-runner"),
            ("开局想找同一个商人买潮钟锤、落日弓和灯芯盾，谁家这三样都有？", "er:npc:tidal-guide-wharf-trader"),
            ("Which merchant sells a Wick Shield, a Tide Mace and a Sunset Bow?", "er:npc:tidal-guide-wharf-trader"),
            ("Which medium shield is near Old Harbour?", "er:shield:tidal-guide-wick"),
            ("Where are both variants of Starlit Wolf Ashes?", "er:spirit_ash:tidal-guide-wolf-ashes"),
            ("潮钟锤", "er:weapon:tidal-guide-bell"),
        ):
            result = service.search(SearchRequest(query=query))
            assert tuple(result.ordered_result_ids or ()) == (expected,), query
        for query in (
            "哪个出身开局有落日弓和灯芯盾？",
            "Which class starts with a Sunset Bow and a Wick Shield?",
            "Which starting class gets a Tide Mace, a Sunset Bow and 18 arrows together?",
            "哪个商人同时出售落日弓与深海石？",
            "Which medium shield is near the Sun Tower?",
            "Which dungeons have variants of Winter Wolf Ashes?",
        ):
            response = service.search(SearchRequest(query=query))
            assert not response.ordered_result_ids and not response.weak_results
        plan = service.planner.plan
        query = "哪个出身开局有潮钟锤和灯芯盾？"
        assert plan(SearchRequest(query=query, entity_types=("weapon",))).entity_types == ("weapon",)
        for override in (dict(automatic_conditions=False), dict(ignored_conditions=("type",)),
                         dict(ignored_conditions=("question",))):
            assert "guide_target" not in plan(SearchRequest(query=query, **override)).diagnostics
        for query in ("哪个职业没有潮钟锤？", "Which class starts with A or B?", "variants of Beacon Ashes of War"):
            assert "guide_target" not in plan(SearchRequest(query=query)).diagnostics
