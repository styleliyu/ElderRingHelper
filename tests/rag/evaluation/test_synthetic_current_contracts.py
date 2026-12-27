"""Hermetic synthetic contract tests covering active runtime behavior blocked by frozen P1/P9 paths."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from fastapi.testclient import TestClient
from mcp import Client
import pytest

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.application.random_entry_service import RandomEntryRequest, RandomEntryService
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.mcp import create_mcp_server
from elden_rag.storage import (
    DetailReadOnlyRepository,
    ReadOnlyRepository,
    RepositoryVersionError,
)


pytestmark = pytest.mark.synthetic_contract

REPO_ROOT = Path(__file__).resolve().parents[3]
STORAGE_DIR = REPO_ROOT / "src/elden_rag/storage"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _create_synthetic_store(
    root: Path,
    *,
    build_id: str,
    schema_version: int,
    include_questlines: bool = True,
) -> Path:
    schema_file = "schema_v2.sql" if schema_version == 2 else "schema.sql"
    schema_sql = (STORAGE_DIR / schema_file).read_text(encoding="utf-8")
    build_dir = root / build_id
    build_dir.mkdir(parents=True, exist_ok=True)
    db_path = build_dir / "knowledge.sqlite3"
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(schema_sql)
        manifest_payload = {
            "build_id": build_id,
            "schema_version": schema_version,
            "profile": "local-full",
            "game_version": "1.17.1",
            "counts": {},
        }
        serialized = json.dumps(
            manifest_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        msha = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        conn.execute(
            "INSERT INTO build_manifest VALUES(?,?,?,?)",
            (build_id, schema_version, msha, serialized),
        )
        public_refs = json.dumps(
            [
                {
                    "dataset": "synthetic",
                    "source_id": "syn:public",
                    "kind": "fact",
                    "path": "synthetic://public",
                    "revision": "1.0",
                    "license": "MIT",
                    "usage_restrictions": "public-ok",
                    "record_ids": ["1"],
                    "url": "https://example.invalid/public",
                }
            ],
            ensure_ascii=False,
        )
        local_refs = json.dumps(
            [
                {
                    "dataset": "synthetic",
                    "source_id": "detail_recipe_ammo_candidates",
                    "kind": "fact",
                    "path": "local://private",
                    "revision": "1.0",
                    "license": "proprietary",
                    "usage_restrictions": "local-full",
                    "record_ids": ["2"],
                    "url": "local://private",
                }
            ],
            ensure_ascii=False,
        )
        entities = [
            (
                "er:weapon:9060000",
                build_id,
                "Weapon:9060000",
                "weapon",
                "katana",
                "名刀月隐",
                "Moonveil",
                "名刀月隐",
                "moonveil",
                None,
                None,
                1,
                0,
                "辉石锻造的魔法刀。",
                "verified",
                public_refs,
            ),
            (
                "er:weapon:9060001",
                build_id,
                "Weapon:9060001",
                "weapon",
                "katana",
                "影地星刃",
                "Shadow Starblade",
                "影地星刃",
                "shadow starblade",
                None,
                None,
                1,
                1,
                "幽影之地遗留的刀。",
                "verified",
                public_refs,
            ),
            (
                "er:npc:110600",
                build_id,
                "Npc:110600",
                "character",
                "npc",
                "魔女菈妮",
                "Ranni the Witch",
                "魔女菈妮",
                "ranni the witch",
                None,
                None,
                1,
                0,
                "群星时代的引导者。",
                "verified",
                public_refs,
            ),
            (
                "er:goods:150",
                build_id,
                "Goods:150",
                "consumable",
                "pot",
                "火焰壶",
                "Fire Pot",
                "火焰壶",
                "fire pot",
                None,
                None,
                1,
                0,
                "投掷造成火焰伤害。",
                "verified",
                public_refs,
            ),
            (
                "er:goods:20680",
                build_id,
                "Goods:20680",
                "material",
                "crafting",
                "蘑菇",
                "Mushroom",
                "蘑菇",
                "mushroom",
                None,
                None,
                1,
                0,
                "常见制作材料。",
                "verified",
                local_refs,
            ),
            (
                "er:goods:151",
                build_id,
                "Goods:151",
                "consumable",
                "pot",
                "毒壶",
                "Poison Pot",
                "毒壶",
                "poison pot",
                None,
                None,
                1,
                0,
                "投掷积累中毒。",
                "verified",
                local_refs,
            ),
        ]
        conn.executemany(
            "INSERT INTO entities VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", entities
        )
        for row in entities:
            eid, _, _, etype, _, zh, en, zhn, enn, *_ = row
            is_dlc = row[12]
            desc = row[13]
            is_public = 1 if row[15] == public_refs else 0
            conn.execute(
                "INSERT INTO aliases VALUES(?,?,?,?,?,?)",
                (f"a:{eid}:zh", build_id, eid, zh, zhn, "name_zh"),
            )
            conn.execute(
                "INSERT INTO aliases VALUES(?,?,?,?,?,?)",
                (f"a:{eid}:en", build_id, eid, en, enn, "name_en"),
            )
            text = f"{zh}\n{en}\n{desc}"
            ch_id = f"chunk:{eid}"
            ev_id = f"ev:{eid}"
            conn.execute(
                "INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ch_id,
                    build_id,
                    ev_id,
                    "item_description",
                    "词条",
                    etype,
                    zh,
                    text,
                    "zh-CN",
                    json.dumps([f"doc:{eid}"]),
                    json.dumps(
                        [
                            {
                                "document_id": f"doc:{eid}",
                                "document_sequence": 0,
                                "start": 0,
                                "end": len(text),
                            }
                        ]
                    ),
                    "[]",
                    0,
                    1,
                    None,
                    None,
                    json.dumps([eid]),
                    "original_text",
                    "direct",
                    row[15],
                    "1.17.1",
                    "v1",
                    "syn-v1",
                    f"sha256:{hashlib.sha256(text.encode()).hexdigest()}",
                    is_dlc,
                    is_public,
                ),
            )
            conn.execute(
                "INSERT INTO chunk_entities VALUES(?,?,?,?,?,?)",
                (build_id, ch_id, eid, "direct", zh, 1.0),
            )

        conn.execute(
            "INSERT INTO relations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "rel:ranni-moonveil",
                build_id,
                "er:npc:110600",
                "er:weapon:9060000",
                "wields",
                "equipment",
                "directed",
                0.95,
                "confirmed",
                "direct_fact",
                None,
                None,
                json.dumps([{"document_id": "doc:er:weapon:9060000", "excerpt": "关联证据"}], ensure_ascii=False),
                public_refs,
            ),
        )
        conn.execute(
            "INSERT INTO relations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "rel:ranni-starblade",
                build_id,
                "er:npc:110600",
                "er:weapon:9060001",
                "mentions",
                "lore",
                "directed",
                0.9,
                "confirmed",
                "direct_fact",
                None,
                None,
                json.dumps([{"document_id": "doc:er:weapon:9060001", "excerpt": "关联证据2"}], ensure_ascii=False),
                public_refs,
            ),
        )

        if schema_version == 2:
            conn.execute(
                "INSERT INTO detail_records VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "dr:weapon:9060000",
                    build_id,
                    "er:weapon:9060000",
                    "weapon",
                    "1.17.1",
                    "shared",
                    None,
                    None,
                    json.dumps({"weight": 6.5, "categories": {"weapon_type": "katana"}}),
                    "{}",
                    "{}",
                    None,
                    "[]",
                    public_refs,
                    "local_only",
                    "a" * 64,
                    "k:9060000",
                ),
            )
            conn.execute(
                "INSERT INTO recipes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "rec:fire-pot",
                    build_id,
                    "er:goods:150",
                    "Goods:150",
                    "火焰壶",
                    "Fire Pot",
                    1,
                    "1.17.1",
                    None,
                    "not_required",
                    None,
                    local_refs,
                    "local_only",
                    "1" * 64,
                ),
            )
            conn.execute(
                "INSERT INTO recipes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "rec:poison-pot",
                    build_id,
                    "er:goods:151",
                    "Goods:151",
                    "毒壶",
                    "Poison Pot",
                    1,
                    "1.17.1",
                    None,
                    "not_required",
                    None,
                    local_refs,
                    "local_only",
                    "2" * 64,
                ),
            )
            conn.execute(
                "INSERT INTO recipe_ingredients VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "ri:1",
                    build_id,
                    "rec:fire-pot",
                    "er:goods:20680",
                    "er:goods:150",
                    "crafts_into",
                    1,
                    1,
                    "1.17.1",
                    None,
                    local_refs,
                    "local_only",
                    "3" * 64,
                ),
            )
            conn.execute(
                "INSERT INTO recipe_ingredients VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "ri:2",
                    build_id,
                    "rec:poison-pot",
                    "er:goods:20680",
                    "er:goods:151",
                    "crafts_into",
                    2,
                    1,
                    "1.17.1",
                    None,
                    local_refs,
                    "local_only",
                    "4" * 64,
                ),
            )
            if include_questlines:
                ev_field = json.dumps(
                    [
                        {
                            "evidence_id": "qev:1",
                            "field_path": "next_zh",
                            "level": "guide",
                            "source_ref_ids": ["syn:public"],
                        }
                    ],
                    ensure_ascii=False,
                )
                conn.execute(
                    "INSERT INTO questlines VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        "er:quest:ranni",
                        build_id,
                        "魔女菈妮支线",
                        "Ranni Questline",
                        json.dumps(["魔女菈妮"], ensure_ascii=False),
                        json.dumps(["er:npc:110600"]),
                        "base_game",
                        public_refs,
                        ev_field,
                        "public_only",
                    ),
                )
                conn.execute(
                    "INSERT INTO questline_characters VALUES(?,?,?,?,?)",
                    (build_id, "er:quest:ranni", "er:npc:110600", 0, "public_only"),
                )
                s1_next = "前往魔法师塔与魔女菈妮对话。"
                conn.execute(
                    "INSERT INTO quest_stages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        "er:quest:ranni:stage:s1",
                        build_id,
                        "er:quest:ranni",
                        1,
                        "初次会面",
                        "First Meeting",
                        "初见",
                        "Met",
                        s1_next,
                        "Visit tower.",
                        None,
                        None,
                        None,
                        None,
                        "[]",
                        "[]",
                        "[]",
                        "[]",
                        "[]",
                        "unverified",
                        public_refs,
                        ev_field,
                        "public_only",
                    ),
                )
                conn.execute(
                    "INSERT INTO quest_stages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        "er:quest:ranni:stage:s2",
                        build_id,
                        "er:quest:ranni",
                        2,
                        "后续委托",
                        "Next Step",
                        "接受委托",
                        "Accepted",
                        "取得名刀月隐。",
                        "Obtain Moonveil.",
                        None,
                        None,
                        None,
                        None,
                        "[]",
                        "[]",
                        "[]",
                        "[]",
                        "[]",
                        "unverified",
                        public_refs,
                        ev_field,
                        "public_only",
                    ),
                )
                conn.execute(
                    "INSERT INTO quest_transitions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        "er:quest:ranni:tr:1",
                        build_id,
                        "er:quest:ranni",
                        "er:quest:ranni:stage:s1",
                        "er:quest:ranni:stage:s2",
                        "normal",
                        "[]",
                        None,
                        "推进",
                        "Advance",
                        public_refs,
                        ev_field,
                        "public_only",
                    ),
                )
                mention = {
                    "stage_id": "er:quest:ranni:stage:s1",
                    "field_path": "next_zh",
                    "start": s1_next.index("魔女菈妮"),
                    "end": s1_next.index("魔女菈妮") + len("魔女菈妮"),
                    "label": "魔女菈妮",
                    "entity_id": "er:npc:110600",
                    "mapping_status": "mapped",
                    "evidence_ids": ["qev:1"],
                    "review_status": "reviewed",
                    "text_sha256": hashlib.sha256(s1_next.encode()).hexdigest(),
                }
                conn.execute(
                    "INSERT INTO quest_mentions VALUES(?,?,?,?,?,?,?)",
                    (
                        build_id,
                        mention["stage_id"],
                        mention["field_path"],
                        mention["start"],
                        mention["end"],
                        json.dumps(mention, ensure_ascii=False),
                        "public_only",
                    ),
                )
            else:
                conn.executescript(
                    "DROP TABLE quest_search_documents;"
                    "DROP TABLE quest_dialogue_links;"
                    "DROP TABLE quest_mentions;"
                    "DROP TABLE quest_transitions;"
                    "DROP TABLE quest_stages;"
                    "DROP TABLE questline_characters;"
                    "DROP TABLE questlines;"
                )

        conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')")
        conn.commit()
    finally:
        conn.close()

    db_sha = _sha256_file(db_path)
    build_manifest = {
        "build_id": build_id,
        "schema_version": schema_version,
        "database_path": "knowledge.sqlite3",
        "database_sha256": db_sha,
        "manifest_sha256": msha,
        "profile": "local-full",
    }
    build_manifest_path = build_dir / "build-manifest.json"
    build_manifest_path.write_text(
        json.dumps(build_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    current = {
        "active_build_id": build_id,
        "schema_version": schema_version,
        "database_path": f"{build_id}/knowledge.sqlite3",
        "build_manifest_path": f"{build_id}/build-manifest.json",
        "database_sha256": db_sha,
        "manifest_sha256": msha,
        "build_manifest_sha256": _sha256_file(build_manifest_path),
    }
    (root / "current-manifest.json").write_text(
        json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return root


async def _mcp_call(
    facade: KnowledgeFacade, tool_name: str, request: dict[str, Any]
) -> Any:
    async with Client(create_mcp_server(facade)) as client:
        return await client.call_tool(tool_name, {"request": request})


def test_synthetic_random_entry_filters_readonly_and_public_boundary(
    tmp_path: Path,
) -> None:
    detail_root = _create_synthetic_store(
        tmp_path / "detail", build_id="p5-syn0001", schema_version=2
    )
    with DetailReadOnlyRepository.open_current(detail_root) as repo:
        ids = repo.random_entry_candidates()
        assert len(ids) == 6
        assert len(ids) == len(set(ids))
        assert repo._connection.execute("PRAGMA query_only").fetchone()[0] == 1

        assert set(repo.random_entry_candidates(entity_type="weapon", scope="base")) == {
            "er:weapon:9060000"
        }
        assert set(repo.random_entry_candidates(entity_type="weapon", scope="dlc")) == {
            "er:weapon:9060001"
        }
        assert set(
            repo.random_entry_candidates(
                entity_type="weapon", scope="all", exclude_entity_id="er:weapon:9060000"
            )
        ) == {"er:weapon:9060001"}

        svc = RandomEntryService(repo, choose=lambda cands: cands[-1])
        assert svc.select(RandomEntryRequest()).entity_id == ids[-1]

        facade = KnowledgeFacade(SearchService(repo))
        with TestClient(create_app(facade=facade, mcp_enabled=False)) as client:
            res = client.get("/v1/entities/random")
            assert res.status_code == 200
            assert res.headers["cache-control"] == "no-store"
            body = res.json()
            assert body["status"] == "found"
            assert body["build_id"] == "p5-syn0001"
            assert client.get("/v1/entities/random?type=invalid").status_code == 422
            assert client.get("/v1/entities/random?scope=invalid").status_code == 422
            assert client.get("/v1/entities/random?exclude_entity_id=").status_code == 422

        with TestClient(
            create_app(facade=facade, mcp_enabled=False, random_enabled=False)
        ) as client:
            disabled = client.get("/v1/entities/random")
            assert disabled.status_code == 404
            assert disabled.headers["cache-control"] == "no-store"
            assert (
                client.get("/v1/diagnostics").json()["capabilities"]["random_entry"]
                is False
            )

    with DetailReadOnlyRepository.open_current(detail_root, public_only=True) as pub:
        pub_ids = set(pub.random_entry_candidates())
        assert "er:weapon:9060000" in pub_ids
        assert "er:goods:20680" not in pub_ids


def test_synthetic_rest_and_mcp_detail_equivalence_errors_and_build_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    rag_root = _create_synthetic_store(
        tmp_path / "rag", build_id="p1-syn0001", schema_version=1
    )
    detail_root = _create_synthetic_store(
        tmp_path / "detail", build_id="p5-syn0001", schema_version=2
    )
    with (
        ReadOnlyRepository.open_current(rag_root) as rag_repo,
        DetailReadOnlyRepository.open_current(detail_root) as detail_repo,
    ):
        cfg = tmp_path / "local-full.toml"
        cfg.write_text(
            """schema_version = 1
profile = "local-full"

[content]
scope = "local-full"
allow_proprietary_text = true
source = "environment"
root_env = "ELDEN_RAG_DATA_ROOT"

[detail]
enabled = true
output_root = "detail"

[mcp]
enabled = false
http_enabled = false
stdio_enabled = false

[ui]
enabled = false
default_entry = false
""",
            encoding="utf-8",
        )
        search_svc = SearchService(rag_repo, profile=Profile.LOCAL_FULL)
        with TestClient(
            create_app(
                search_svc,
                output_root=rag_root,
                detail_output_root=detail_root,
                config_path=cfg,
                project_root=tmp_path,
                mcp_enabled=False,
            )
        ) as client:
            diag = client.get("/v1/diagnostics").json()
            assert diag["build_id"] == "p1-syn0001"
            assert diag["detail"]["build_id"] == "p5-syn0001"
            assert diag["detail"]["schema_version"] == 2
            assert diag["detail"]["crafting_ready"] is True
            rnd = client.get("/v1/entities/random").json()
            assert rnd["build_id"] == "p5-syn0001"

        facade = KnowledgeFacade(SearchService(detail_repo))
        with TestClient(
            create_app(facade=facade, mcp_enabled=False),
            base_url="http://127.0.0.1", client=("127.0.0.1", 3210),
        ) as client:
            rest_detail = client.get(
                "/v1/entries/er:weapon:9060000/detail",
                params=[
                    ("game_version", "1.17.1"),
                    ("context", "shared"),
                    ("include", "overview"),
                    ("include", "evidence"),
                ],
            )
            rest_graph = client.get(
                "/v1/entries/er:npc:110600/relations", params={"depth": 1, "limit": 1}
            )
            rest_craft = client.get(
                "/v1/entries/er:goods:20680/crafting",
                params={"direction": "outputs", "limit": 1},
            )
            assert rest_detail.status_code == 200
            assert rest_graph.status_code == 200
            assert rest_craft.status_code == 200
            assert rest_craft.json()["relationship_state"] == "available"

            mcp_detail = _run(
                _mcp_call(
                    facade,
                    "get_entry_detail",
                    {
                        "entity_id": "er:weapon:9060000",
                        "game_version": "1.17.1",
                        "context": "shared",
                        "include": ["overview", "evidence"],
                    },
                )
            )
            mcp_graph = _run(
                _mcp_call(
                    facade,
                    "get_entry_graph",
                    {"entity_id": "er:npc:110600", "depth": 1, "limit": 1},
                )
            )
            mcp_craft = _run(
                _mcp_call(
                    facade,
                    "get_crafting_links",
                    {"entity_id": "er:goods:20680", "direction": "outputs", "limit": 1},
                )
            )
            assert not mcp_detail.is_error
            assert not mcp_graph.is_error
            assert not mcp_craft.is_error
            assert mcp_detail.structured_content["data"] == rest_detail.json()
            assert mcp_graph.structured_content["data"] == rest_graph.json()
            assert mcp_craft.structured_content["data"] == rest_craft.json()

            for missing in (
                "/v1/entries/er:missing:1/detail",
                "/v1/entries/er:missing:1/relations",
                "/v1/entries/er:missing:1/crafting",
            ):
                r = client.get(missing)
                assert r.status_code == 404
                assert r.json()["code"] == "not_found"

            cursor = rest_craft.json()["next_cursor"]
            assert cursor
            stale = client.get(
                "/v1/entries/er:goods:20680/crafting",
                params={"direction": "inputs", "limit": 1, "cursor": cursor},
            )
            assert stale.status_code == 409
            assert stale.json()["code"] == "cursor_mismatch"


def test_synthetic_questline_projection_order_and_unavailable_fallback(
    tmp_path: Path,
) -> None:
    with_quests = _create_synthetic_store(
        tmp_path / "with-quests",
        build_id="p5-syn0002",
        schema_version=2,
        include_questlines=True,
    )
    with DetailReadOnlyRepository.open_current(with_quests) as repo:
        assert repo.questline_storage_status() == "available"
        assert repo.questline_status_for_character("er:npc:110600") == "available"
        quests = repo.questlines_for_character("er:npc:110600")
        assert [q["quest_id"] for q in quests] == ["er:quest:ranni"]
        stages = repo.quest_stages_for_quest("er:quest:ranni")
        assert [s["display_order"] for s in stages] == [1, 2]
        transitions = repo.quest_transitions_for_quest("er:quest:ranni")
        assert len(transitions) == 1
        assert transitions[0]["from_stage_id"] == "er:quest:ranni:stage:s1"
        mentions = repo.quest_mentions_for_stage("er:quest:ranni:stage:s1")
        assert len(mentions) == 1
        assert mentions[0]["entity_id"] == "er:npc:110600"

    without_quests = _create_synthetic_store(
        tmp_path / "without-quests",
        build_id="p5-syn0003",
        schema_version=2,
        include_questlines=False,
    )
    with DetailReadOnlyRepository.open_current(without_quests) as repo:
        assert repo.questline_storage_status() == "unavailable"
        assert repo.questline_status_for_character("er:npc:110600") == "unavailable"
        assert repo.questlines_for_character("er:npc:110600") == ()


def test_synthetic_repository_rejects_tampered_manifest_and_writes(
    tmp_path: Path,
) -> None:
    rag_root = _create_synthetic_store(
        tmp_path / "rag", build_id="p1-syn0004", schema_version=1
    )
    with ReadOnlyRepository.open_current(rag_root) as repo:
        with pytest.raises(sqlite3.OperationalError):
            repo._connection.execute("DELETE FROM entities")

    manifest_path = rag_root / "current-manifest.json"
    current = json.loads(manifest_path.read_text(encoding="utf-8"))
    current["database_sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(current), encoding="utf-8")
    with pytest.raises(RepositoryVersionError):
        ReadOnlyRepository.open_current(rag_root)
