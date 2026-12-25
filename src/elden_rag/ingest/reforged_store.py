"""Resolve reviewed Reforged records into an offline standard store and a bounded serving snapshot."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import sqlite3
from typing import Any

from elden_rag.domain.dataset import Address, Evidence, Fact, Inherit, Mapping, Release, Slot
from elden_rag.ingest.knowledge import Writer, encode
from elden_rag.ingest.reforged import DATASET_ID, Manifest, Record, Transfer

_UNITS = {"weight": "weight", "fp_cost": "fp", "stamina_cost": "stamina"}
_GROUPS = ("requirements", "damage_types", "scaling", "status_buildup")


def _normalize(value: str) -> str:
    return " ".join(value.split()).casefold()


def _digest(value: object) -> str:
    return sha256(encode(value).encode()).hexdigest()


def _runtime_ref(manifest: Manifest, eid: str, evidence: Evidence) -> dict[str, Any]:
    evidence.require(manifest.release.identity, "display")
    source = manifest.sources[evidence.source.split("@", 1)[0]]
    key = _digest(evidence.model_dump())
    path = f"local://{DATASET_ID}/{key}"
    return dict(dataset=DATASET_ID, source_id=f"{DATASET_ID}:{key}", file=key, path=path,
                revision=source.revision, captured_at=source.captured_at.isoformat(), kind="fact",
                record_ids=[eid], license=source.license, usage_restrictions="local-full",
                game_version=manifest.release.identity.release, url=path, repository_url=None, table=None)


def _entity(manifest: Manifest, writer: Writer, row: Record, *, visible: bool) -> dict[str, Any]:
    owner, eid = writer.pub.identity, row.entity_id
    proofs = [manifest.proof(row.source, owner, eid, "metadata", display=visible)]
    labels = list(row.names.items()) + [(f"alias:{i}", v) for i, v in enumerate(row.aliases)]
    if row.description:
        labels.append(("description", row.description))
    for role, label in labels:
        proofs.append(manifest.proof(label.source, owner, f"{eid}/{role}", "text", "translation", display=visible))
    entry = dict(entity_id=eid, game_id=row.game_id, entity_type=row.kind, subcategory=row.subtype,
                 identity_id=eid, form_id=row.form, identity_primary=1, is_dlc=row.dlc,
                 description=row.description.text if row.description else None, verification_status="reviewed")
    for language, column in (("zh-CN", "name_zh"), ("en", "name_en")):
        name = row.names.get(language)
        entry[column] = name.text if name else None
        entry[column + "_normalized"] = _normalize(name.text) if name else None
    writer.entity(dict(entry, source_refs_json=encode([p.model_dump() for p in proofs])))
    writer.db.executemany("INSERT INTO names VALUES(?,?,?,?,?,?)",
                          ((writer.key, eid, "alias", "und", a.text, _normalize(a.text)) for a in row.aliases))
    if visible:
        entry["source_refs"] = [_runtime_ref(manifest, eid, p) for p in proofs]
    return entry


def _facts(manifest: Manifest, owner: Release, row: Record) -> list[Fact]:
    address = Address(owner=owner, entity=row.entity_id)
    return [Fact(address=address, value=f.value, slot=f.slot, state=f.state,
                 evidence=manifest.proof(f.source, owner, f"{row.entity_id}/facts/{i}", "parameter"))
            for i, f in enumerate(row.facts)]


def _routes(manifest: Manifest, writer: Writer, row: Record, visible: set[str]) -> list[dict]:
    result = []
    for route in row.routes:
        proof = manifest.proof(route.source, writer.pub.identity, route.id, "route", display=True)
        refs = [_runtime_ref(manifest, row.entity_id, proof)]
        if route.provider and route.provider not in visible:
            raise ValueError("route provider is not visible")
        writer.db.execute("INSERT INTO routes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (writer.key, route.id, row.entity_id, route.method, route.provider, route.region,
                           route.location, route.earliest, route.repeatable, route.id, None, route.id, "[]",
                           "reviewed", writer.evidence([proof.model_dump()])))
        conditions: dict[str, list] = {"requirements": [], "prerequisites": []}
        for kind, items in conditions.items():
            for i, condition in enumerate(getattr(route, kind)):
                if condition.entity and condition.entity not in visible:
                    raise ValueError("condition refers to a hidden entity")
                writer.db.execute("INSERT INTO conditions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                  (writer.key, route.id, kind, i, condition.entity, condition.quantity,
                                   condition.currency, None, "mapped" if condition.entity else None,
                                   condition.summary_zh, None, None, None))
                item = condition.model_dump(exclude_none=True)
                if condition.entity:
                    item["entity_id"] = item.pop("entity")
                items.append(item)
        result.append(dict(acquisition_id=route.id, entity_id=row.entity_id, acquisition_type=route.method,
                           region=route.region, location=route.location, source_entity_id=route.provider,
                           earliest_stage=route.earliest, is_repeatable=route.repeatable, source_flag_id=None,
                           local_param_row_id=route.id, source_record_id=route.id, source_tags=[],
                           verification_status="reviewed", source_refs=refs, **conditions))
    return result


def _stats(manifest: Manifest, writer: Writer, row: Record, fields: dict[Slot, Fact],
           inherited: dict[Slot, Evidence]) -> tuple[list[dict], int]:
    """The existing serving schema represents one configuration per context. Never splice configurations."""
    stats: dict[str, dict] = {}
    proofs: dict[str, list[dict]] = {}
    measurements = []
    projected = 0
    for slot, fact in fields.items():
        if fact.state != "known" or slot.route is not None:
            continue
        group, _, attribute = slot.field.partition(".")
        if slot.field not in _UNITS and (group not in _GROUPS or not attribute):
            continue
        if (slot.form != row.form or type(fact.value) is not float
                or slot.unit != _UNITS.get(slot.field, group) or fact.value < 0):
            raise ValueError("unsupported equipment measurement")
        fact.evidence.require(fact.address.owner, "display")
        source = inherited.get(slot, fact.evidence)
        ref = _runtime_ref(manifest, row.entity_id, source)
        key = _digest([row.entity_id, slot.form, slot.affinity, slot.level, slot.context])
        stat = stats.setdefault(slot.context, dict(
            stat_id=key, entity_id=row.entity_id, game_version=writer.pub.identity.release,
            context=slot.context, affinity=slot.affinity, upgrade_level=slot.level,
            weight=None, fp_cost=None, stamina_cost=None, source_refs=[], **{g: {} for g in _GROUPS}))
        if stat["stat_id"] != key:
            raise ValueError("multiple configurations cannot project into one context")
        if slot.field in _UNITS:
            stat[slot.field] = fact.value
        else:
            stat[group][attribute] = fact.value
            measurements.append((writer.key, key, group, attribute, fact.value, slot.unit))
        stat["source_refs"].append(ref)
        proofs.setdefault(key, []).append(source.model_dump())
        projected += 1
    for stat in stats.values():
        writer.db.execute("INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          (writer.key, row.entity_id, stat["game_version"], stat["context"], row.form,
                           stat["affinity"], stat["upgrade_level"], stat["stat_id"], stat["weight"],
                           stat["fp_cost"], stat["stamina_cost"], writer.evidence(proofs[stat["stat_id"]])))
    writer.db.executemany("INSERT INTO measurements VALUES(?,?,?,?,?,?)", measurements)
    return list(stats.values()), projected


def import_transfer(db: sqlite3.Connection, transfer: Transfer) -> tuple[Writer, dict, dict]:
    manifest = transfer.manifest
    base = Writer(db, manifest.baseline)
    writer = Writer(db, manifest.release)
    originals: dict[str, list[Fact]] = {}
    snapshot: dict[str, Any] = dict(entities=[], aliases_by_entity={}, default_skill_name_by_weapon={},
                                    stats_rows=[], acquisitions=[], detail_records=[], wsr_rows=[], recipes=[],
                                    recipe_ingredients=[], drops=[], enrichments=[])
    targets = [r for r in transfer.rows if r.side == "target"]
    visible = {r.entity_id for r in targets if r.decision.status != "removed"}
    for row in transfer.rows:
        if row.side == "base":
            _entity(manifest, base, row, visible=False)
            local = _facts(manifest, base.pub.identity, row)
            originals[row.entity_id] = local
            base.resolve(Mapping(target=Address(owner=base.pub.identity, entity=row.entity_id),
                                 status="unknown"), local, [], [])
        else:
            entity = _entity(manifest, writer, row, visible=row.entity_id in visible)
            if row.entity_id in visible:
                snapshot["entities"].append(entity)
                snapshot["aliases_by_entity"][row.entity_id] = [("alias", label.text) for label in row.aliases]
    owner = writer.pub.identity
    counts = Counter()
    for row in targets:
        eid, decision = row.entity_id, row.decision
        if decision.original and decision.original not in originals:
            raise ValueError("missing exact original")
        mapping = Mapping(
            target=Address(owner=owner, entity=eid), status=decision.status,
            original=Address(owner=base.pub.identity, entity=decision.original) if decision.original else None,
            proof=manifest.proof(decision.source, owner, f"{eid}/identity", "mapping") if decision.source else None,
        )
        rules = [Inherit(slot=rule.slot, proof=manifest.proof(rule.source, owner, f"{eid}/inherit/{i}", "mapping"))
                 for i, rule in enumerate(row.inherit)]
        snapshot["acquisitions"].extend(_routes(manifest, writer, row, visible))
        fields = writer.resolve(mapping, _facts(manifest, owner, row), originals.get(decision.original, []), rules)
        stats, count = _stats(manifest, writer, row, fields, {rule.slot: rule.proof for rule in rules})
        snapshot["stats_rows"].extend(stats)
        counts.update(fields=len(fields), projected=count, inherited=len(rules))
    report = dict(decisions=dict(Counter(row.decision.status for row in targets)), entities=len(visible),
                  routes=len(snapshot["acquisitions"]), inherited=counts["inherited"], fields=counts["fields"],
                  standard_only=counts["fields"] - counts["projected"], configurations=len(snapshot["stats_rows"]))
    return writer, snapshot, report
