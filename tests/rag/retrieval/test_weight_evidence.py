"""Source checks for the intersection of a named shared weight and manual theme filters."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import sqlite3

import pytest

from elden_rag.application.search_channels import _coverage_requests
from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_timing import SearchTiming
from elden_rag.domain.p0 import Entity, NumericStat, SourceRef, ThemeTag
from elden_rag.retrieval import QueryPlanner, SearchRequest, StructuredFilters, StructuredRetriever
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.sqlite_builder import SQLiteBuilder, _SourceCatalog


OWNER = "er:accessory:999992"
OTHER = "er:accessory:999991"
BUILD = "fixture-release"
VERSION = "1.17.1"
TITLE = "星屿护符"
BOUND = TITLE + "的共享重量低于3"
DETAIL = TITLE + "的共享重量是多少"
TAG = StructuredFilters(theme="fire", relation="actual_fire_damage")
THEME = StructuredFilters(theme="fire")
SOURCE = SourceRef(
    source_id="local_regulation", kind="fact", game_version=VERSION, revision="regulation-r7",
    path="fixture/parameters", captured_at="2026-12-28", license="fixture", usage_restrictions="local-full",
)
TEXT = SourceRef(
    **{**SOURCE.model_dump(), "source_id": "local_game_zh_text", "path": "fixture/text", "revision": "text-r3"},
)


def stat(owner=OWNER, **changes):
    values = dict(schema_version=1, entity_id=owner, game_version=VERSION, context="shared", damage_types={"fire": 10},
                  requirements=None, scaling=None, weight=1, fp_cost=None, stamina_cost=None, status_buildup=None,
                  upgrade_level=None, affinity=None, source_refs=[SOURCE])
    return NumericStat.model_validate({**values, **changes})


def tag(owner=OWNER, **changes):
    values = dict(schema_version=1, tag_id="tag-" + owner, entity_id=owner, theme="fire", subtype="fire",
                  relation="actual_fire_damage", basis="structured_mechanism", evidence="fixture-mechanism",
                  include_in_build=True, source_refs=[SOURCE])
    return ThemeTag.model_validate({**values, **changes})


class Input(ReadOnlyRepository):
    """Materialize only the four tables used by the read paths, using the actual P0 serializers."""

    def __init__(self, *, measurement=None, tags=None, sources=None, declared=(TEXT, SOURCE), other_contexts=()):
        self._connection = sqlite3.connect(":memory:")
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA temp_store=MEMORY")
        self._current_manifest = {"active_build_id": BUILD, "dataset_id": "eldenring"}
        self._overlay_mode, self._closed, self.public_only = False, False, False
        self._serving_reads, self._public_release_binding = None, None
        self.members = {
            eid: dict(build_id=BUILD, entity_id=eid, entity_type="talisman", is_dlc=0, name_zh=name)
            for eid, name in ((OWNER, TITLE), (OTHER, "晨星链坠"))
        }
        schema = Path("src/elden_rag/storage/schema.sql").read_text(encoding="utf-8")
        entities = [Entity(
            schema_version=1, entity_id=eid, entity_type="talisman", game_id=None, subcategory="fixture",
            name_zh=item["name_zh"], name_en=None, aliases=(), is_dlc=False, description=None,
            verification_status="verified_by_game_id", source_refs=declared if eid == OWNER else (TEXT, SOURCE),
        ) for eid, item in self.members.items()]
        values = (measurement or stat(), stat(OTHER), *other_contexts)
        labels = (*(tags if tags is not None else [tag()]), tag(OTHER))
        catalog = _SourceCatalog(BUILD)
        if sources is None:
            for record in (*entities, *values, *labels):
                catalog.add_refs(record.source_refs)
        else:
            catalog.add_refs(sources)
        for table, records in (
            ("sources", catalog.rows.values()),
            ("entities", [SQLiteBuilder._entity_row(BUILD, row) for row in entities]),
            ("stats", [SQLiteBuilder._stat_row(BUILD, row) for row in values]),
            ("facts", [SQLiteBuilder._fact_row(BUILD, row) for row in labels]),
        ):
            start = "CREATE TABLE " + table + " ("
            self._connection.execute(start + schema.split(start, 1)[1].split(");", 1)[0] + ")")
            for row in records:
                self._connection.execute("INSERT INTO " + table + " VALUES (" + ",".join("?" for _ in row) + ")", row)
        self._connection.execute("PRAGMA query_only=ON")
        self.index = StructuredRetriever(self, use_prepared=False)
        self.planner = QueryPlanner(mention_resolver=MentionResolver(entities=self.members))

    def iter_retrieval_entities(self):
        return self.members.values()

    def iter_alias_records(self):
        return ()

    iter_retrieval_aliases = iter_alias_records
    iter_retrieval_acquisitions = iter_alias_records

    def close(self):
        self._connection.close()

    def ask(self, text=BOUND, filters=TAG, public=False, detail=None, **kw):
        return prepare_query(
            SearchRequest(text, filters=filters, allow_local_descriptions=not public, **kw), planner=self.planner,
            detail=detail, retrievers={"structured": self.index}, player_results_enabled=True,
            timing=SearchTiming(False), allow_full_text=not public,
        )

    def inject(self, layer, **changes):
        """Change a returned object only. No updates to a database or its projected input."""
        method = "facts_for_entities" if layer.startswith("tag") else "stats_for_entities"
        original = getattr(self, method)

        def changed(ids):
            grouped = deepcopy(original(ids))
            if not grouped.get(OWNER):
                return grouped
            if layer.endswith("missing"):
                grouped[OWNER] = ()
                return grouped
            row = grouped[OWNER][0]
            if "payload" in layer:
                row = row["payload"]
            if layer.endswith("ref"):
                row = row["source_refs"][0]
            row.update(changes)
            return grouped

        setattr(self, method, changed)


def projected_facts(index, result):
    return {key for step in _coverage_requests(result.plan) for hit in index.retrieve(step)
            for key in hit.evidence_ids if key.startswith("tag-")}


@pytest.mark.parametrize("public", [False, True])
@pytest.mark.parametrize("filters", [TAG, THEME])
@pytest.mark.parametrize("text", [DETAIL, BOUND])
def test_current_projected_weight_and_theme_keep_the_named_owner(public, filters, text):
    with closing(Input()) as reader:
        assert all("source_refs" not in row for row in (*reader.index._stats, *reader.index._facts))
        result = reader.ask(text, filters, public)
        assert not result.stopped and result.plan.request.allowed_entity_ids == {OWNER}
        if text == BOUND:
            assert set(result.configurations.rows) == {OWNER}


@pytest.mark.parametrize("public", [False, True])
@pytest.mark.parametrize("layer", ["row", "stat_ref", "tag_ref"])
def test_wrong_version_is_a_real_model_input_but_not_joint_evidence(layer, public):
    ref = SourceRef(**{**SOURCE.model_dump(), "game_version": "9.99"})
    kwargs = {"row": dict(measurement=stat(game_version="9.99")),
              "stat_ref": dict(measurement=stat(source_refs=[ref])), "tag_ref": dict(tags=[tag(source_refs=[ref])])}
    with closing(Input(**kwargs[layer])) as reader:
        for filters in (TAG, THEME):
            rejected = reader.ask(filters=filters, public=public)
            assert rejected.stopped and not rejected.plan.request.allowed_entity_ids
            assert not rejected.configurations


@pytest.mark.parametrize(("layer", "change"), [
    ("tag_missing", {}), ("stat_missing", {}), ("tag", {"build_id": "obsolete"}),
    ("stat", {"build_id": "obsolete"}), ("tag", {"entity_id": OTHER}), ("stat", {"entity_id": OTHER}),
    ("tag", {"fact_id": "replaced"}), ("stat", {"stat_id": "replaced"}), ("tag", {"include_in_build": 0}),
    ("stat", {"weight": 9}), ("stat", {"context": "pvp"}), ("stat", {"upgrade_level": 1}),
    ("tag_payload", {"tag_id": "replaced"}), ("tag_payload", {"evidence": "different"}),
    ("tag_payload", {"schema_version": 2}), ("tag", {"fact_id": []}),
    ("tag_payload", {"include_in_build": False}), ("tag_payload", {"source_refs": []}),
    ("tag_ref", {"withdrawn": True}), ("stat_ref", {"revoked": True}), ("tag_payload_ref", {"revoked": True}),
    ("tag", {"withdrawn": True}), ("stat", {"reviewed": False}), ("tag", {"availability": "unavailable"}),
])
def test_stale_projection_and_injected_retractions_stop_before_configuration_selection(layer, change):
    with closing(Input()) as reader:
        reader.inject(layer, **change)
        rejected = reader.ask()
        assert rejected.stopped and not rejected.plan.request.allowed_entity_ids
        assert not rejected.configurations
        unaffected = reader.ask("晨星链坠的共享重量低于3")
        assert not unaffected.stopped and unaffected.plan.request.allowed_entity_ids == {OTHER}


@pytest.mark.parametrize("change", [
    dict(revision="stale"), dict(source_id="unregistered"), dict(kind="opinion"),
    dict(usage_restrictions="withdrawn"), dict(license="unknown-license"), dict(game_version=None),
])
def test_unregistered_or_incompatible_sources_cannot_support_either_fact(change):
    changed = SourceRef(**{**SOURCE.model_dump(), **change})
    for kwargs in (dict(tags=[tag(source_refs=[changed])]), dict(measurement=stat(source_refs=[changed]))):
        with closing(Input(**kwargs, sources=(SOURCE, TEXT))) as reader:
            assert reader.ask().stopped


def test_wrong_projected_values_are_not_used_even_with_current_rows():
    for field, value in (("weight", 0.25), ("game_version", "9.99"), ("stat_id", "duplicate")):
        with closing(Input()) as reader:
            row = next(r for r in reader.index._stats if r["entity_id"] == OWNER)
            row[field] = value
            assert reader.ask().stopped


def test_manual_filter_and_release_controls():
    with closing(Input()) as reader:
        reader.inject("tag_missing")
        assert reader.ask().stopped
        assert not reader.ask(filters=StructuredFilters()).stopped
        released = reader.ask(ignored_conditions=("equipment:subject",))
        assert not released.stopped and OTHER in released.plan.request.allowed_entity_ids
        assert not reader.ask("共享重量低于3的护符", allowed_entity_ids={OTHER}).stopped
        assert not reader.ask(ignored_conditions=("context",)).stopped


def test_distinct_text_revisions_are_permitted_locally_and_not_mixed_into_public_numeric_evidence():
    story = tag(basis="game_text", relation="fire_boosting_equipment", source_refs=[TEXT, SOURCE], tag_id="tag-story")
    boost = StructuredFilters(theme="fire", relation=story.relation)
    with closing(Input(tags=[tag(), story])) as reader:
        local = reader.ask(filters=boost)
        assert not local.stopped and local.plan.request.allowed_entity_ids == {OWNER}
        assert reader.ask(filters=boost, public=True).stopped
        public = reader.ask(filters=THEME, public=True)
        assert not public.stopped and public.plan.request.allowed_entity_ids == {OWNER}
        assert projected_facts(reader.index, public) == {tag().tag_id}


def test_current_weight_preserves_an_independent_valid_label_after_an_extra_stale_hit():
    second = tag(tag_id="tag-stale", relation="fire_ability", basis="game_text", source_refs=[TEXT, SOURCE])
    with closing(Input(tags=[tag(), second])) as reader:
        row = next(row for row in reader.index._facts if row["fact_id"] == "tag-stale")
        row["evidence"] = "stale-projection"
        result = reader.ask(filters=THEME)
        assert not result.stopped and result.plan.request.allowed_entity_ids == {OWNER}
        assert projected_facts(reader.index, result) == {tag().tag_id}


@pytest.mark.parametrize("change", [
    dict(source_id="unrelated-source"), dict(path="unrelated-table"), dict(revision="regulation-r6"),
    dict(kind="opinion"), dict(game_version=None),
])
def test_even_registered_refs_must_agree_on_the_mechanism_origin_and_edition(change):
    bad = SourceRef(**{**SOURCE.model_dump(), **change})
    with closing(Input(tags=[tag(source_refs=[bad])])) as reader:
        assert reader.ask().stopped
    with closing(Input(measurement=stat(source_refs=[bad]))) as reader:
        assert reader.ask().stopped


@pytest.mark.parametrize("extra", [dict(subtype="fire"), dict(theme="fire", subtype="talisman")])
def test_subtype_can_describe_the_tag_or_the_owner(extra):
    with closing(Input()) as reader:
        filters = StructuredFilters(**extra)
        assert reader.ask(filters=filters).plan.request.allowed_entity_ids == {OWNER}
        reader.inject("tag_missing")
        assert reader.ask(filters=filters).stopped
        assert not reader.ask(filters=StructuredFilters(subtype="talisman")).stopped


def test_only_the_unproved_member_is_removed_before_a_multi_owner_configuration_query():
    with closing(Input()) as reader:
        reader.inject("stat_missing")
        for filters in (TAG, THEME):
            selected = reader.ask(TITLE + "和晨星链坠的共享重量低于3", filters)
            assert selected.plan.request.allowed_entity_ids == set(selected.configurations.rows) == {OTHER}
            assert projected_facts(reader.index, selected) == {tag(OTHER).tag_id}


def test_manual_context_and_question_withdrawal_do_not_leave_a_hidden_check():
    with closing(Input()) as reader:
        reader.inject("stat", game_version="different")
        assert reader.ask(TITLE + "的重量低于3", stat_context="shared").stopped
        assert not reader.ask(TITLE + "的重量低于3").stopped
        assert reader.ask(DETAIL).stopped
        assert not reader.ask(DETAIL, ignored_conditions=("question",)).stopped
        with pytest.raises(ValueError):
            StructuredFilters.from_mapping({"_named_shared_weight": True})


def test_unknown_source_interface_is_not_permission_or_a_reason_to_drop_unrelated_conditions():
    with closing(Input()) as reader:
        reader.registered_fact_sources = None
        assert reader.ask().stopped
        assert not reader.ask(filters=StructuredFilters()).stopped
        assert not reader.ask("共享重量低于3的护符", allowed_entity_ids={OTHER}).stopped


def test_only_the_caller_scope_determines_if_older_projections_require_revalidation():
    with closing(Input(measurement=stat(weight=0))) as reader:
        current = reader.ask(filters=replace(TAG, stat_field="weight", stat_max=2))
        assert not current.stopped and current.plan.request.allowed_entity_ids == {OWNER}
        reader.inject("stat", weight=True)
        assert reader.ask().stopped
        assert not reader.ask("共享重量低于3的护符", allowed_entity_ids={OWNER}).stopped


def test_retracted_public_use_preserves_authorized_local_evidence():
    with closing(Input()) as reader:
        reader.inject("tag", uses=["local"], reviewed=True)
        assert not reader.ask().stopped
        assert reader.ask(public=True).stopped
        assert not reader.ask().stopped


def test_tag_only_public_reader_is_distinct_from_an_independently_verified_release():
    class Standalone(Input):
        @property
        def verified_public_release(self):
            return True

    story = tag(basis="game_text", relation="fire_ability", source_refs=[TEXT, SOURCE])
    with closing(Standalone(tags=[story])) as reader:
        reader.public_only = True
        assert not reader.ask(filters=THEME, public=True).stopped
        reader.inject("tag", display_allowed=False)
        assert reader.ask(filters=THEME, public=True).stopped


def test_previous_plans_do_not_leak_evidence_scope_into_a_new_question():
    with closing(Input()) as reader:
        original = reader.ask()
        filters = original.plan.request.filters
        assert filters.values() == TAG.values()
        reader.inject("tag_missing")
        assert not reader.ask(BOUND, filters, ignored_conditions=("equipment:subject",)).stopped
        assert not reader.ask(BOUND, filters, ignored_conditions=("context",)).stopped
        assert reader.ask(BOUND, filters).stopped


def test_a_missing_catalog_cannot_be_replaced_by_matching_projected_values():
    with closing(Input(sources=())) as reader:
        assert reader.ask().stopped
    with closing(Input(measurement=stat(weight=None))) as reader:
        assert reader.ask(DETAIL).stopped


@pytest.mark.parametrize("alien", [
    SOURCE.model_copy(update={"game_version": "2.00"}), SOURCE.model_copy(update={"revision": "old"}),
    SOURCE.model_copy(update={"source_id": "different-family"}), TEXT,
])
def test_registration_of_two_consistent_but_foreign_rows_does_not_change_the_owner_source(alien):
    with closing(Input(
        measurement=stat(game_version=alien.game_version, source_refs=[alien]), tags=[tag(source_refs=[alien])],
    )) as reader:
        assert reader.ask().stopped and reader.ask(public=True).stopped


def test_matching_edition_can_change_without_a_hard_coded_version_or_source_digest():
    other = SOURCE.model_copy(update={"game_version": "2.00", "revision": "future"})
    with closing(Input(declared=(other,), measurement=stat(game_version="2.00", source_refs=[other]),
                       tags=[tag(source_refs=[other])])) as reader:
        assert reader.ask().plan.request.allowed_entity_ids == {OWNER}


def test_a_redacted_owner_can_confirm_a_numeric_origin_without_exposing_sources():
    with closing(Input()) as reader:
        reader.public_only = True
        assert reader.get_entities_many([OWNER])[OWNER]["source_refs"] == []
        assert not reader.ask(public=True).stopped
        assert reader.get_entities_many([OWNER])[OWNER]["source_refs"] == []
    with closing(Input(declared=(TEXT,))) as reader:
        reader.public_only = True
        assert reader.ask(public=True).stopped


def test_a_message_shared_with_the_stat_is_not_a_parameter_source_for_a_mechanism():
    with closing(Input(measurement=stat(source_refs=[SOURCE, TEXT]), tags=[tag(source_refs=[TEXT])])) as reader:
        assert reader.ask().stopped


def test_other_contexts_are_irrelevant_but_two_shared_editions_are_ambiguous():
    with closing(Input(other_contexts=(stat(context="pvp", weight=4), stat(context="pve", weight=5)))) as reader:
        assert reader.ask().plan.request.allowed_entity_ids == {OWNER}
    older = SOURCE.model_copy(update={"game_version": "older"})
    with closing(Input(other_contexts=(stat(game_version="older", weight=9, source_refs=[older]),))) as reader:
        assert reader.ask().stopped
