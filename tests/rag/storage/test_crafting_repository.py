from __future__ import annotations

from contextlib import closing
import hashlib
import os
import sqlite3
from pathlib import Path

import pytest

from elden_rag.storage import (
    CraftingSQLiteBuilder,
    DetailReadOnlyRepository,
    ReadOnlyRepository,
    RepositoryVersionError,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
P0_ROOT = REPO_ROOT / "data" / "p0"
DOCUMENTS = REPO_ROOT / "data" / "normalized" / "documents.jsonl"
P0_SCHEMA = REPO_ROOT / "schemas" / "p0.schema.json"
RAG_BUILD = REPO_ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"
RAG_MANIFEST = RAG_BUILD / "build-manifest.json"


def _builder(output_root: Path) -> CraftingSQLiteBuilder:
    return CraftingSQLiteBuilder(
        p0_root=P0_ROOT,
        documents_path=DOCUMENTS,
        schema_path=P0_SCHEMA,
        rag_build_dir=RAG_BUILD,
        output_root=output_root,
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.private_current
def test_crafting_members_match_both_directions_in_the_active_build():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("Set ELDEN_RAG_MAP_TEST_ROOT to a vanilla release containing detail")
    with closing(DetailReadOnlyRepository.open_current(Path(root) / "detail")) as repository:
        members = repository.crafting_members
        assert members is repository.crafting_members
        expected = {row["output_entity_id"] for row in repository.iter_recipes()}
        expected.update(row["source_entity_id"] for row in repository.iter_recipe_ingredients())
        assert members == expected
        assert {"er:goods:300", "er:goods:20760", "er:goods:20802"} <= members
        assert "er:mechanic:vanilla-crafting-and-containers" not in members


def test_crafting_build_is_complete_deterministic_and_bidirectional(tmp_path: Path) -> None:
    rag_before = RAG_MANIFEST.read_bytes()
    first = _builder(tmp_path).build()
    first_database_hash = _sha256(first.database_path)
    second = _builder(tmp_path).build()

    assert first.build_id == second.build_id
    assert first.manifest.model_dump(mode="json") == second.manifest.model_dump(mode="json")
    assert first_database_hash == _sha256(second.database_path)
    assert RAG_MANIFEST.read_bytes() == rag_before
    assert first.manifest.counts["entities"] == 4553
    assert first.manifest.counts["detail_records"] == 1626
    assert first.manifest.counts["recipes"] == 187
    assert first.manifest.counts["recipe_ingredients"] == 458
    assert first.manifest.options["crafting_enabled"] is True
    assert first.manifest.recipe_input_manifest is not None

    with DetailReadOnlyRepository.open_current(tmp_path) as repository:
        forward = repository.recipes_for_output("er:goods:150")
        assert len(forward) == 1
        assert forward[0]["output_quantity"] == 1
        assert forward[0]["ingredients"][0]["source_entity_id"] == "er:goods:20680"
        assert forward[0]["ingredients"][0]["quantity"] == 2
        assert forward[0]["ingredients"][0]["output_quantity"] == forward[0]["output_quantity"]
        assert forward[0]["unlock_status"] == "not_required"

        reverse = repository.recipes_for_ingredient("er:goods:20680")
        matching = next(item for item in reverse if item["recipe_id"] == "er:recipe:30000")
        assert matching["target_entity_id"] == "er:goods:150"
        assert matching["quantity"] == 2
        assert matching["output_quantity"] == 1
        assert matching["ingredient"]["source_refs"] == matching["edge_source_refs"]
        assert matching["game_version"] == forward[0]["game_version"]

        links = repository.get_crafting_links("er:goods:20680")
        assert links["build_id"] == first.build_id
        assert any(item["recipe_id"] == "er:recipe:30000" for item in links["used_in"])

        ammo = repository.get_entity("er:weapon:50030000")
        assert ammo is not None
        assert ammo["entity_type"] == "weapon"
        assert ammo["subcategory"] == "arrow"
        ammo_detail = repository.get_detail_record("er:weapon:50030000")
        assert ammo_detail is not None
        assert ammo_detail["detail_kind"] == "ammo"

        counts = repository.counts()
        assert counts["recipes"] == 187
        assert counts["recipe_ingredients"] == 458
        assert repository._connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not repository._connection.execute("PRAGMA foreign_key_check").fetchall()
        assert repository._connection.execute("PRAGMA query_only").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError):
            repository._connection.execute("DELETE FROM recipes")

    with DetailReadOnlyRepository.open_current(tmp_path, public_only=True) as repository:
        assert repository.counts()["recipes"] == 0
        assert repository.counts()["recipe_ingredients"] == 0
        assert repository.recipes_for_output("er:goods:150") == ()
        assert repository.recipes_for_ingredient("er:goods:20680") == ()
        assert repository.get_entity("er:weapon:50030000") is None

    with pytest.raises(RepositoryVersionError):
        ReadOnlyRepository.open_current(tmp_path)
