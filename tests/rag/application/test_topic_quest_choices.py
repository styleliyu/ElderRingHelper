"""Quest topic grouping, safe text and optional current-build navigation checks."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application import topic_quest_choices as topic
from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.domain.p0 import QuestFieldEvidence, QuestStage, QuestTransition, Questline, SourceRef
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.topic_quest_choices import ChoiceBinding


PRIMARY, MEMBER, OTHER = "er:npc:1", "er:npc:2", "er:npc:3"
GUIDE = json.loads(Path("config/quest_sources.json").read_bytes())["import_sources"]["questpath_lang"]
REF = SourceRef(
    source_id="questpath_lang_en", kind="fact", path="private/guide", revision=GUIDE["revision"],
    captured_at="2026-01-01", game_version=None, license="MIT", usage_restrictions=GUIDE["usage_restrictions"],
)


def _evidence(*names, level="guide"):
    return tuple(QuestFieldEvidence(
        evidence_id=f"er:quest-evidence:test.{key}", field_path=key, level=level, source_refs=(REF,),
    ) for key in names)


def _binding(quest, start, end, kind="exclusive"):
    quest_id = f"er:quest:{quest}"
    line = Questline(
        schema_version=1, quest_id=quest_id, name_zh="支线", name_en="Quest", scope="base_game",
        character_names=("角色", "同名"), character_entity_ids=(MEMBER, OTHER), source_refs=(REF,),
        field_evidence=_evidence("name_zh", "name_en", "scope", "character_names", "character_entity_ids"),
    )

    def stage(number):
        return QuestStage(
            schema_version=1, quest_id=quest_id, stage_id=f"{quest_id}:stage:s{number}", display_order=number,
            title_zh="选择", title_en="Choice", next_zh="继续", next_en="Step " * 100, recap_en="Before",
            warning_zh="可能错过", warning_en="Warning", script_verification_status="unverified", source_refs=(REF,),
            field_evidence=_evidence("display_order", "title_zh", "title_en", "next_zh", "next_en", "recap_en",
                                     "warning_zh", "warning_en", "script_verification_status"),
        )

    source, target = stage(start), stage(end)
    branch = "private-branch" if kind == "exclusive" else None
    transition = QuestTransition(
        schema_version=1, transition_id=f"er:quest-transition:{quest}.{start}.{end}", quest_id=quest_id,
        from_stage_id=source.stage_id, to_stage_id=target.stage_id, transition_type=kind,
        branch_group=branch, label_zh="结果", label_en="Outcome", source_refs=(REF,),
        field_evidence=_evidence("from_stage_id", "to_stage_id", "transition_type", "label_zh", "label_en",
                                 *(["branch_group"] if branch else []), level="reviewed_derivation"),
    )
    return ChoiceBinding(line, line.character_entity_ids, source, transition, target)


@pytest.fixture()
def mounted(monkeypatch):
    repo = SimpleNamespace(build_id="active")
    catalog = object.__new__(CatalogService)
    catalog.repository, catalog.build_id = repo, repo.build_id
    catalog.article_names = {PRIMARY: "角色", OTHER: "角色"}
    catalog.article_names_en = {PRIMARY: "Actor", OTHER: "Other"}
    catalog.article_types = {PRIMARY: ["character"], OTHER: ["character"]}
    catalog.member_ids = {PRIMARY: (PRIMARY, MEMBER), OTHER: (OTHER,)}
    catalog._all_entity_ids = frozenset(catalog.article_names)
    catalog._canonical_by_member = {key: owner for owner, ids in catalog.member_ids.items() for key in ids}
    bindings = [
        _binding("second", 1, 2, "failure"), _binding("first", 2, 4, "failure"),
        _binding("first", 1, 3), _binding("first", 1, 2),
    ]
    monkeypatch.setattr(topic, "choice_bindings", lambda _: bindings)
    return catalog, repo, bindings


@pytest.mark.synthetic_contract
def test_exact_quest_origin_and_member_links_are_preserved_without_cross_quest_merges(mounted):
    catalog, repo, _ = mounted
    groups = topic.read_quest_choices(catalog, repo)
    assert [(g.quest_id, g.source.display_order, len(g.choices)) for g in groups] == [
        ("er:quest:first", 1, 2), ("er:quest:first", 2, 1), ("er:quest:second", 1, 1),
    ]
    first = groups[0]
    assert [(c.entity_id, c.member_id) for c in first.characters] == [(PRIMARY, MEMBER), (OTHER, OTHER)]
    assert [(c.kind, c.target.display_order) for c in first.choices] == [("exclusive", 2), ("exclusive", 3)]
    assert first.choices[0].evidence_level == "reviewed_derivation"
    assert first.source.evidence_level == "guide" and first.source.script_verification_status == "unverified"
    assert first.source.warning_zh == "可能错过" and first.source.warning_en == "Warning"
    assert first.source.recap_zh is None and first.source.recap_en == "Before"
    assert first.source.next_zh == "继续" and first.source.next_en == ("Step " * 100).strip()
    assert topic.QuestChoiceGroup.model_validate_json(first.model_dump_json()) == first
    assert not any(k in first.model_dump_json() for k in ("private", "source_refs", "field_evidence", "condition_ids"))


@pytest.mark.synthetic_contract
def test_noncanonical_or_missing_actors_never_fall_back_to_shared_display_names(mounted):
    catalog, repo, _ = mounted
    catalog.member_ids[PRIMARY] = (PRIMARY,)
    assert all([c.entity_id for c in group.characters] == [OTHER] for group in topic.read_quest_choices(catalog, repo))
    catalog.article_types[OTHER] = ["boss"]
    assert not topic.read_quest_choices(catalog, repo)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("bad_id", ["er:weapon:2", "er:npc:../../a", "er:npc:", "er:npc:" + "x" * 192])
def test_wrong_actor_namespace_path_or_length_rejected_even_if_listed(mounted, bad_id):
    catalog, repo, bindings = mounted
    catalog.member_ids[PRIMARY] = (PRIMARY, bad_id)
    catalog._canonical_by_member[bad_id] = PRIMARY
    bindings[:] = [replace(bindings[0], character_ids=(bad_id,))]
    assert not topic.read_quest_choices(catalog, repo)


@pytest.mark.synthetic_contract
def test_wrong_catalog_identity_is_rejected_before_reading(mounted, monkeypatch):
    catalog, repo, _ = mounted
    monkeypatch.setattr(topic, "choice_bindings", lambda _: pytest.fail("unbound lookup"))
    assert not topic.read_quest_choices(catalog, SimpleNamespace(build_id=repo.build_id))
    catalog.build_id = "other"
    assert not topic.read_quest_choices(catalog, repo)


@pytest.mark.synthetic_contract
def test_invalid_titles_drop_only_their_transition_and_unsafe_optional_text_is_omitted(mounted):
    catalog, repo, bindings = mounted
    row = bindings[-1]
    bindings[-1] = replace(row, target=row.target.model_copy(update={"title_zh": "x" * 385, "title_en": "<html>"}))
    row = bindings[-2]
    target = row.target.model_copy(update={"warning_en": "token=private", "next_zh": "x" * 1025})
    transition = row.transition.model_copy(update={"label_zh": "file:private"})
    bindings[-2] = replace(row, target=target, transition=transition)
    chosen, = topic.read_quest_choices(catalog, repo)[0].choices
    assert chosen.target.display_order == 3 and chosen.target.warning_en is None and chosen.target.next_zh is None
    assert chosen.label_zh is None and chosen.label_en == "Outcome"


@pytest.mark.synthetic_contract
def test_web_safe_integer_and_utf16_limits_are_enforced_before_returning_groups(mounted):
    catalog, repo, bindings = mounted
    row = bindings[0]
    target = row.target.model_copy(update={"next_en": "🗺" * 513, "title_zh": "🗺" * 193})
    bindings[:] = [replace(row, target=target)]
    choice = topic.read_quest_choices(catalog, repo)[0].choices[0]
    assert choice.target.next_en is None and choice.target.title_zh is None and choice.target.title_en
    bindings[:] = [replace(row, target=target.model_copy(update={"display_order": 2**53}))]
    assert not topic.read_quest_choices(catalog, repo)


@pytest.mark.private_current
def test_current_choices_match_the_pinned_rows_and_exact_member_detail_sections():
    """Optional. ELDEN_RAG_MAP_TEST_ROOT is the same vanilla parent used for map audits."""
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    pin = json.loads(Path("config/rag/catalog-release.json").read_bytes())["player-v5"]["eldenring"]
    with DetailReadOnlyRepository.open_current(Path(root) / "detail") as repository, closing(
        CatalogService(repository)
    ) as catalog, closing(SearchService(repository, defer_retrieval=True, quest_enabled=True)) as search:
        assert [repository.build_id, repository.manifest["database_sha256"]] == pin["detail"]
        baseline = repository.manifest["rag_baseline"]
        assert [baseline["build_id"], baseline["database_sha256"]] == pin["rag"]
        assert topic.quest_choices_available(repository)
        groups = topic.read_quest_choices(catalog, repository)
        expected = set(map(tuple, repository._ro_conn().execute("""
            SELECT quest_id,from_stage_id,transition_id,to_stage_id,transition_type FROM quest_transitions
            WHERE build_id=? AND transition_type IN ('exclusive','failure') AND visibility IN ('local_only','public_only')
        """, (repository.build_id,))))
        found = [(g.quest_id, g.source.stage_id, c.transition_id, c.target.stage_id, c.kind)
                 for g in groups for c in g.choices]
        assert len(found) == len(expected) == 35 and not expected.difference(found)
        assert len({g.quest_id for g in groups}) == 13
        assert Counter(g.scope for g in groups) == {"base_game": 8, "dlc": 9}
        assert Counter((g.scope, c.kind) for g in groups for c in g.choices) == {
            ("base_game", "exclusive"): 10, ("base_game", "failure"): 4,
            ("dlc", "exclusive"): 20, ("dlc", "failure"): 1,
        }
        assert Counter(len(g.characters) for g in groups) == {1: 16, 2: 1}
        assert all(c.label_zh and c.label_en for g in groups for c in g.choices)
        assert all(c.evidence_level == "reviewed_derivation" for g in groups for c in g.choices)
        steps = {stage.stage_id: stage for g in groups for stage in (g.source, *(c.target for c in g.choices))}
        assert len(steps) == 44 and sum(bool(s.warning_en and s.warning_zh) for s in steps.values()) == 24
        assert all(s.script_verification_status == "unverified" and s.evidence_level == "guide" for s in steps.values())
        assert all(s.title_en and s.title_zh and s.next_en and s.next_zh and s.recap_en and s.recap_zh
                   for s in steps.values())
        actors = {(c.entity_id, c.member_id) for g in groups for c in g.characters}
        assert len(actors) == len({owner for owner, _ in actors}) == 14
        assert sum(owner != member for owner, member in actors) == 1
        service = EntryDetailService(search)
        for main, member in actors:
            assert catalog.article_for_member(member) == main
            page = service.get_detail({"entity_id": member, "include": ["questline"]})
            assert page.entry.entity_id == member
            data = next(s.data for s in page.sections if s.kind == "questline")
            stages = {s.stage_id: s for s in data.stages}
            for group in groups:
                if not any(actor.member_id == member for actor in group.characters):
                    continue
                source = stages[group.source.stage_id]
                edges = {(edge.transition_id, edge.to_stage_id) for edge in source.transitions}
                assert all((c.transition_id, c.target.stage_id) in edges and c.target.stage_id in stages
                           for c in group.choices)
