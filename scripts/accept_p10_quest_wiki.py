"""Local source -> SQLite -> API acceptance for reviewed Wiki quest spans."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail-root", type=Path, required=True)
    parser.add_argument("--quest-root", type=Path, required=True)
    parser.add_argument("--protected", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    if args.output_root.exists():
        parser.error("acceptance output already exists")
    project = Path(__file__).resolve().parents[1]
    quests = rows(args.quest_root / "questlines.jsonl")
    stages = {row["stage_id"]: row for row in rows(args.quest_root / "quest_stages.jsonl")}
    transitions = rows(args.quest_root / "quest_transitions.jsonl")
    mentions = rows(args.quest_root / "quest_mentions.jsonl")
    examples = {}
    projected = {}
    with DetailReadOnlyRepository.open_current(args.detail_root) as repository:
        service = SearchService(repository, quest_enabled=True, quest_search_enabled=True)
        with TestClient(create_app(service, detail_enabled=True, mcp_enabled=False)) as client:
            characters = sorted({entity for row in quests for entity in row["character_entity_ids"]})
            for entity in characters:
                result = client.get(f"/v1/entries/{entity}/detail?include=questline")
                assert result.status_code == 200
                section = result.json()["sections"][0]
                assert section["availability"] == "partial"
                for stage in section["data"]["stages"]:
                    original = stages[stage["stage_id"]]
                    for field in ("recap_zh", "recap_en", "next_zh", "next_en", "hint_zh", "hint_en", "warning_zh", "warning_en"):
                        assert stage[field] == original[field], (stage["stage_id"], field)
                    assert stage["display_order"] == original["display_order"]
                    expected = sorted((row for row in transitions if row["from_stage_id"] == stage["stage_id"]), key=lambda row: row["transition_id"])
                    actual = sorted(stage["transitions"], key=lambda row: row["transition_id"])
                    assert [(r["transition_id"], r["to_stage_id"], r["transition_type"], r["condition_ids"], r["branch_group"]) for r in actual] == [(r["transition_id"], r["to_stage_id"], r["transition_type"], r["condition_ids"], r["branch_group"]) for r in expected]
                    projected[stage["stage_id"]] = stage
                if entity in {"er:npc:122800", "er:npc:134800", "er:npc:140600"}:
                    examples[entity] = result.json()
            targets = sorted({row["entity_id"] for row in mentions if row["mapping_status"] == "mapped"})
            for target in targets:
                assert client.get(f"/v1/entries/{target}/detail").status_code == 200, target
            service.quest_enabled = False
            for entity in examples:
                response = client.get(f"/v1/entries/{entity}/detail?include=questline").json()
                assert all(section["kind"] != "questline" for section in response["sections"])
        assert set(projected) == set(stages)
        assert sum(len(stage["mentions"]) for stage in projected.values()) == len(mentions)
        for stage in projected.values():
            for mention in stage["mentions"]:
                from elden_rag.domain.quest_text import mention_text
                text = mention_text(stage, mention["field_path"])
                assert text[mention["start"]:mention["end"]] == mention["label"]
                if mention["mapping_status"] == "mapped":
                    assert repository.get_entity(mention["entity_id"])
                else:
                    assert mention["entity_id"] is None
        assert not any(row["transition_type"] == "normal" and (row["to_stage_id"] or "").endswith(":s99") for row in transitions)
        prior = DetailReadOnlyRepository.open_current(project / "artifacts/rag/p9-r5-candidates")
        with prior:
            assert prior.quest_mentions_for_stage(next(iter(stages))) == ()
            old = EntryDetailService(SearchService(prior, quest_enabled=True)).get_detail("er:npc:122800")
            assert all(not stage.mentions for section in old.sections if section.kind == "questline" for stage in section.data.stages)
        public_manifest = project / "tests/fixtures/synthetic_release/release-manifest.json"
        before = hashlib.sha256(public_manifest.read_bytes()).hexdigest()
        with ReadOnlyRepository.open_manifest(public_manifest, public_only=True) as public_repository:
            public = SearchService(public_repository)
            assert not public.quest_enabled
            with TestClient(create_app(public, detail_enabled=True, mcp_enabled=False)) as client:
                assert client.get("/v1/entries/er:npc:122800/detail").status_code == 404
        assert before == hashlib.sha256(public_manifest.read_bytes()).hexdigest()
        protected = json.loads(args.protected.read_text(encoding="utf-8"))["protected"]
        assert all(hashlib.sha256((project / path).read_bytes()).hexdigest() == sha for path, sha in protected.items())
        report = {
            "status": "passed", "build_id": repository.build_id, "questlines": len(quests), "characters": len(characters),
            "stages": len(projected), "transitions": len(transitions), "mentions": len(mentions),
            "mapped_spans": sum(row["mapping_status"] == "mapped" for row in mentions),
            "ambiguous_spans": sum(row["mapping_status"] == "ambiguous" for row in mentions),
            "linked_target_http_checks": len(targets), "master_gate_off_checks": len(examples),
            "old_build_readable": True, "public_isolated": True, "protected_files": len(protected),
            "link_review_quests": 3, "script_verified_stages": 0, "activated": False, "deployed": False,
        }
        args.output_root.mkdir(parents=True)
        for name, value in (("report.json", report), ("examples.json", examples)):
            (args.output_root / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report))


if __name__ == "__main__":
    main()
