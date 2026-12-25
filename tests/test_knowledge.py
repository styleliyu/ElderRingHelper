from contextlib import closing
import hashlib
import sqlite3

import pytest

from elden_rag.application.dataset_comparison import ComparisonService
from elden_rag.domain.dataset import Address, Evidence, Icon, Mapping, Publication, Release
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.storage.dataset_comparison import ComparisonReader


def writer(db, name="eldenring", baseline=None):
    owner = Release(game="eldenring", dataset=name, release="1")
    result = Writer(db, Publication(identity=owner, baseline=baseline, scope="overlay" if baseline else "excerpt",
                                   languages=("zh",), label_en=name, rag_sha256="a"*64, detail_sha256="b"*64))
    for entity in ["one", "two"]:
        result.entity(dict(entity_id=entity, entity_type="weapon", subcategory="weapon", game_id=entity,
                           name_zh="同名", name_en=None, name_zh_normalized=None, identity_id=None, form_id=None,
                           identity_primary=0, is_dlc=None, description=None, verification_status="test",
                           source_refs_json='[{"revision":"1"}]'))
    return result


def proof(w):
    return Evidence(owner=w.pub.identity, source="review", revision="1", locator="row", license="test",
                    uses=("local", "display"), reviewed=True)


def test_reviewed_split_and_merge_and_release_isolation(tmp_path):
    with create_store(tmp_path / "db") as db:
        base = writer(db)
        mods = []
        for name in ["first", "second"]:
            mod = writer(db, name, base.pub.identity)
            mods.append(mod.pub)
            for a, b in [("one", "one"), ("one", "two"), ("two", "one")]:
                mod.map(Mapping(target=Address(owner=mod.pub.identity, entity=a),
                                original=Address(owner=base.pub.identity, entity=b), status="matched", proof=proof(mod)))
            with pytest.raises(sqlite3.IntegrityError):
                mod.map(Mapping(target=Address(owner=mod.pub.identity, entity="one"), status="new", proof=proof(mod)))
        assert db.execute("SELECT count(*) FROM correspondences WHERE original='one'").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM ambiguous_primaries").fetchone()[0] == 0
        reader = ComparisonReader(db, base.pub, tuple(reversed(mods)))
        original = Address(owner=base.pub.identity, entity="one")
        links = reader.lookup(original)
        assert [(link.target.owner.dataset, link.target.entity) for link in links] == [
            ("first", "one"), ("first", "two"), ("second", "one"), ("second", "two")
        ]
        for link in links:
            assert link in reader.lookup(link.target)
        assert len(reader.lookup(links[0].target)) == 2


def test_comparison_rejects_stale_publications_and_inactive_addresses(tmp_path):
    with create_store(tmp_path / "db") as db:
        base = writer(db)
        mod = writer(db, "sample", base.pub.identity)
        stale = base.pub.identity.model_copy(update={"release": "0"})
        for change in ({"detail_sha256": "c"*64}, {"rag_sha256": "d"*64}, {"baseline": stale}):
            with pytest.raises(ValueError):
                ComparisonReader(db, base.pub, (mod.pub.model_copy(update=change),))
        with pytest.raises(ValueError, match="duplicate"):
            ComparisonReader(db, base.pub, (mod.pub, mod.pub))
        reader = ComparisonReader(db, base.pub, (mod.pub,))
        with pytest.raises(ValueError, match="inactive"):
            reader.lookup(Address(owner=stale, entity="one"))


def test_comparison_batches_fields_and_evidence_per_request(tmp_path):
    from elden_rag.domain.dataset import Fact, Slot

    with create_store(tmp_path / "bound") as db:
        base = writer(db)
        source = Address(owner=base.pub.identity, entity="one")
        slots = [Slot(field="weight", form="standard", affinity="plain", level=i,
                      context="shared", unit="weight") for i in range(7)]
        base.resolve(Mapping(target=source, status="unknown"), [
            Fact(address=source, slot=slot, state="known", value=0, evidence=proof(base))
            for slot in slots
        ], [], [])
        mods = [writer(db, name, base.pub.identity) for name in ("first", "second")]
        for mod in mods:
            for target in ("one", "two"):
                address = Address(owner=mod.pub.identity, entity=target)
                mod.resolve(Mapping(target=address, original=source, status="matched", proof=proof(mod)), [
                    Fact(address=address, slot=slot, state="known", value=1, evidence=proof(mod))
                    for slot in slots
                ], [], [])
        reader = ComparisonReader(db, base.pub, tuple(m.pub for m in mods))
        lookups = []
        service = ComparisonService(reader, lambda a: lookups.append(a) is None, set(slots))
        statements = []
        db.set_trace_callback(statements.append)
        links = service.compare(source)
        db.set_trace_callback(None)
        assert len(links) == 4 and all(len(link.fields) == 7 for link in links)
        assert len(statements) <= 3
        assert len(lookups) == len(set(lookups)) == 5
        db.execute("UPDATE sources SET metadata='{}' WHERE release=?", (mods[0].key,))
        assert [r.target.owner.dataset for r in service.compare(source)] == ["second", "second"]


def test_inheritance_cannot_leak_fields_across_merged_identities(tmp_path):
    from elden_rag.domain.dataset import Fact, Inherit, Slot

    with create_store(tmp_path / "merged") as db:
        base = writer(db)
        mod = writer(db, "first", base.pub.identity)
        source = Address(owner=base.pub.identity, entity="one")
        other = Address(owner=base.pub.identity, entity="two")
        target = Address(owner=mod.pub.identity, entity="one")
        slot = Slot(field="weight", form="base", affinity="plain", level=0, context="shared", unit="weight")
        fact = Fact(address=source, slot=slot, state="known", value=0, evidence=proof(base))
        base.resolve(Mapping(target=source, status="unknown"), [fact], [], [])
        mod.resolve(Mapping(target=target, original=source, status="matched", proof=proof(mod)),
                    [], [fact], [Inherit(slot=slot, proof=proof(mod))])
        mod.map(Mapping(target=target, original=other, status="matched", proof=proof(mod)))
        reader = ComparisonReader(db, base.pub, (mod.pub,))
        service = ComparisonService(reader, lambda _: True, {slot})
        assert service.compare(source)[0].fields[0].target_value == 0
        assert not service.compare(other)[0].fields
        db.execute("UPDATE resolved_fields SET value='9' WHERE release=?", (mod.key,))
        assert not service.compare(source)[0].fields


def test_comparison_requires_review_and_keeps_removal_distinct(tmp_path):
    with create_store(tmp_path / "db") as db:
        base = writer(db)
        mod = writer(db, "sample", base.pub.identity)
        original = Address(owner=base.pub.identity, entity="one")
        target = Address(owner=mod.pub.identity, entity="one")
        reader = ComparisonReader(db, base.pub, (mod.pub,))
        assert reader.lookup(original) == reader.lookup(target) == ()
        db.execute("INSERT INTO correspondences VALUES(?,?,?,?,?,?)", (
            mod.key, "one", base.key, "one", "candidate", mod.evidence([proof(mod).model_dump()])
        ))
        assert reader.lookup(original) == reader.lookup(target) == ()
        removed = Address(owner=mod.pub.identity, entity="two")
        mod.map(Mapping(target=removed, original=original, status="removed", proof=proof(mod)))
        link, = reader.lookup(original)
        assert link.status == "removed" and link.fields == () and link.proof
        assert reader.lookup(removed) == (link,)
        visible, = ComparisonService(reader, lambda item: item == original, set()).compare(original)
        assert visible.status == "removed" and visible.target_link is None and not visible.fields


def test_fourth_dataset_can_be_withdrawn_without_changing_existing_links(tmp_path):
    with create_store(tmp_path / "db") as db:
        base = writer(db)
        source = Address(owner=base.pub.identity, entity="one")
        mods = []
        for name in ("first", "second", "fourth"):
            mod = writer(db, name, base.pub.identity)
            mod.map(Mapping(target=Address(owner=mod.pub.identity, entity="two"),
                            original=source, status="matched", proof=proof(mod)))
            mods.append(mod.pub)
        current = ComparisonReader(db, base.pub, tuple(mods[:2]))
        before = current.lookup(source)
        expanded = ComparisonReader(db, base.pub, tuple(mods))
        added = Address(owner=mods[-1].identity, entity="two")
        assert len(expanded.lookup(source)) == 3
        assert expanded.lookup(added)[0].original == source
        restored = ComparisonReader(db, base.pub, tuple(mods[:2]))
        assert restored.lookup(source) == before
        with pytest.raises(ValueError, match="inactive"):
            restored.lookup(added)


def test_resource_binding_and_store_exclusivity(tmp_path):
    path = tmp_path / "db"
    file = tmp_path / "sample"
    file.write_bytes(b"sample")
    with create_store(path) as db:
        w = writer(db)
        icon = Icon(asset="icon", kind="original", width=1, height=1, alpha=True,
                    sha256=hashlib.sha256(file.read_bytes()).hexdigest(), evidence=proof(w))
        w.icon(icon, {"one", "two"}, file)
        file.write_bytes(b"changed")
        with pytest.raises(ValueError, match="digest"):
            w.icon(icon, {"one"}, file)
        assert db.execute("SELECT count(*) FROM icon_links").fetchone()[0] == 2
    with pytest.raises(FileExistsError), create_store(path):
        pass


def test_configuration_uniqueness_and_single_skill_slot(tmp_path):
    with create_store(tmp_path / "db") as db:
        w = writer(db)
        bundle = w.evidence([{"source": "test"}])
        def config(level, affinity, key):
            db.execute("INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (w.key, "one", "1", "shared", None, affinity, level, key, 0, None, None, bundle))
        config(None, None, "initial")
        config(0, None, "base")
        config(1, None, "plus")
        config(1, "fire", "fire")
        with pytest.raises(sqlite3.IntegrityError):
            config(None, None, "duplicate")
        db.execute("INSERT INTO defaults VALUES(?,?,?,?,?)", (w.key, "one", "two", 0, bundle))
        with pytest.raises(sqlite3.IntegrityError, match="not replaceable"):
            db.execute("INSERT INTO compatible_ashes VALUES(?,?,?,?,?)", (w.key, "one", "two", "cat", bundle))


def test_inheritance_binds_persisted_source_and_review(tmp_path):
    from elden_rag.domain.dataset import Fact, Inherit, Slot

    with create_store(tmp_path / "db") as db:
        base = writer(db)
        mod = writer(db, "mod", base.pub.identity)
        original = Address(owner=base.pub.identity, entity="one")
        slot = Slot(field="weight", form="base", affinity="plain", level=0, context="shared", unit="weight")
        fact = Fact(address=original, slot=slot, state="known", value=0, evidence=proof(base))
        base.resolve(Mapping(target=original, status="unknown"), [fact], [], [])
        mapping = Mapping(target=Address(owner=mod.pub.identity, entity="two"), original=original,
                          status="matched", proof=proof(mod))
        mod.resolve(mapping, [], [fact], [Inherit(slot=slot, proof=proof(mod))])
        result = db.execute("SELECT value,source_release,inheritance_proof FROM resolved_fields WHERE release=?",
                            (mod.key,)).fetchone()
        assert float(result[0]) == 0 and result[1] == base.key and result[2]
        assert db.execute("SELECT comparison FROM field_comparisons").fetchone()[0] == "inherited"
        altered = mapping.model_copy(update={"target": Address(owner=mod.pub.identity, entity="one")})
        with pytest.raises(ValueError, match="unbound"):
            mod.resolve(altered, [], [fact.model_copy(update={"value": 1})], [Inherit(slot=slot, proof=proof(mod))])
        assert db.execute("SELECT count(*) FROM correspondences").fetchone()[0] == 1
        target = altered.target
        facts = [Fact(address=target, slot=slot, state="known", value=1, evidence=proof(mod)),
                 Fact(address=target, slot=slot.model_copy(update={"level": 2}), state="known",
                      value=0, evidence=proof(mod))]
        mod.resolve(altered, facts, [], [])
        assert {r[0] for r in db.execute("SELECT comparison FROM field_comparisons WHERE target='one'")} == {
            "modified", "uncompared"}
        reader = ComparisonReader(db, base.pub, (mod.pub,))
        changed, inherited = reader.lookup(original)
        weight, missing = changed.fields
        assert (weight.original_value, weight.target_value) == (0, 1)
        assert weight.original_proof and weight.target_proof
        assert missing.original_state is None and missing.comparison == "uncompared"
        assert inherited.fields[0].inheritance_proof and inherited.fields[0].comparison == "inherited"
        public = ComparisonService(reader, lambda item: True, {slot}).compare(original)
        assert len(public) == 2
        assert [len(row.fields) for row in public] == [1, 1]
        assert public[0].fields[0].original_value == 0
        assert public[1].fields[0].comparison == "inherited"
        assert public[1].target_link == mapping.target
        assert not hasattr(public[0].fields[0], "original_proof")
        assert all(not row.fields for row in ComparisonService(reader, lambda item: True, set()).compare(original))
        assert not ComparisonService(reader, lambda item: item == original, {slot}).compare(original)


def test_local_or_incomplete_evidence_never_generates_player_links(tmp_path):
    with create_store(tmp_path / "db") as db:
        base = writer(db)
        mod = writer(db, "mod", base.pub.identity)
        original = Address(owner=base.pub.identity, entity="one")
        local = proof(mod).model_copy(update={"uses": ("local",)})
        mod.map(Mapping(target=Address(owner=mod.pub.identity, entity="one"), original=original,
                        status="matched", proof=local))
        reader = ComparisonReader(db, base.pub, (mod.pub,))
        assert len(reader.lookup(original)) == 1
        assert ComparisonService(reader, lambda item: True, set()).compare(original) == ()
        mixed = mod.evidence([proof(mod).model_dump(), local.model_dump()])
        assert not reader.displayable(mod.pub.identity, mixed)
        public = mod.evidence([proof(mod).model_dump()])
        assert reader.displayable(mod.pub.identity, public)
        assert not reader.displayable(base.pub.identity, public)
        db.execute("DELETE FROM evidence_sources WHERE release=? AND bundle=?", (mod.key, public))
        assert not reader.displayable(mod.pub.identity, public)


def test_route_condition_rejects_unknown_and_fractional_quantities():
    from elden_rag.ingest.standard_equipment import RouteCondition

    assert RouteCondition(quantity=0).quantity == 0
    for data in ({"quantity": 1.5}, {"quantity": -1}, {"undocumented": "field"}):
        with pytest.raises(ValueError):
            RouteCondition.model_validate(data)


def test_stage_sources_collect_nested_proof_without_mutating_original():
    from elden_rag.ingest.standard_quests import stage_sources

    data = dict(source_refs=[{"id": 1}], field_evidence=[], conditions=[], state_changes=[],
                rewards=[{"field_evidence": [{"source_refs": [{"id": 1}, {"id": 2}]}]}])
    assert stage_sources(data) == [{"id": 1}, {"id": 2}]
    assert data["source_refs"] == [{"id": 1}]


def test_quest_scope_and_branch_links(tmp_path):
    from elden_rag.ingest.standard_quests import guide

    with create_store(tmp_path / "db") as db:
        w = writer(db)
        bundle = w.evidence([{"source": "guide"}])
        for i in ("a", "b"):
            db.execute("INSERT INTO quests VALUES(?,?,?,?,?,?,?,?)",
                       (w.key, i, i, None, "base_game", "[]", bundle, "[]"))
        for quest, stage, pos in [("a", "1", 1), ("a", "2", 2), ("b", "3", 1)]:
            db.execute("INSERT INTO stages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (w.key, quest, stage, pos, stage, None, None, None, None, None, None, None, None, None,
                        "unverified", "[]", "[]", "[]", "[]", bundle))
        def link(target, kind, group=None):
            db.execute("INSERT INTO transitions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (w.key, "a", "edge", "1", target, kind, group, None, None, "[]", "[]", bundle))
        for dest, kind in [("3", "normal"), ("2", "exclusive"), ("2", "terminal"), (None, "normal")]:
            with pytest.raises(sqlite3.IntegrityError):
                link(dest, kind)
        link("2", "exclusive", "branch")
        guide(db, w.key, tmp_path / "guide")
        page = (tmp_path / "guide/01.md").read_text(encoding="utf8")
        assert "互斥" in page and "(#step-2)" in page and "unverified" in page


def test_unbound_draft_rolls_back(tmp_path):
    from elden_rag.domain.dataset import ReleaseSpec

    spec = ReleaseSpec(identity=Release(game="eldenring", dataset="demo", release="1"), scope="excerpt",
                       languages=("zh",), label_en="Example")
    with pytest.raises(ValueError, match="unpublished"), create_store(tmp_path / "draft") as db:
        Writer(db, spec)
    with closing(sqlite3.connect(tmp_path / "draft")) as abandoned:
        assert not abandoned.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone()
    with create_store(tmp_path / "complete") as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        pub = Writer(db, spec).bind("a"*64, "b"*64)
        assert pub.identity == spec.identity


def test_queries_do_not_mix_configurations_or_acquisition_routes(tmp_path):
    from elden_rag.storage.knowledge_queries import Bound, configurations, routes

    with create_store(tmp_path / "db") as db:
        w = writer(db)
        bundle = w.evidence([{"source": "proof"}])
        for level, damage, weight in [(0, 10, 2), (1, 20, 5)]:
            db.execute("INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (w.key, "one", "1", "shared", None, "fire", level, str(level), weight, None, None, bundle))
            db.execute("INSERT INTO measurements VALUES(?,?,?,?,?,?)",
                       (w.key, str(level), "damage_types", "fire", damage, "attack_points"))
        bound = Bound("damage_types", "fire", "attack_points", ">", 15)
        assert not configurations(db, w.key, "shared", (bound,), version="1", max_weight=2)
        assert configurations(db, w.key, "shared", (bound,), version="1", max_weight=5) == [("one", "1")]
        for route, amount in [("shop-a", 100), ("shop-b", 10)]:
            db.execute("INSERT INTO routes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (w.key, route, "one", "merchant", None, None, None, None, None, route, None, route, "[]", "test", bundle))
            db.execute("INSERT INTO conditions(release,route,kind,position,quantity,currency) VALUES(?,?,?,?,?,?)",
                       (w.key, route, "requirements", 0, amount, "runes"))
        db.execute("INSERT INTO conditions(release,route,kind,position,entity) VALUES(?,?,?,?,?)",
                   (w.key, "shop-a", "prerequisites", 0, "two"))
        assert not routes(db, w.key, "one", method="merchant", prerequisites=("two",), price=("runes", 10))
        assert routes(db, w.key, "one", method="merchant", prerequisites=("two",), price=("runes", 100)) == ["shop-a"]
