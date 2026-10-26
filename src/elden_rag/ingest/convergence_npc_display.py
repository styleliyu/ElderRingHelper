"""User-authorized display consolidation; no species or individual inference."""
from collections import defaultdict
import unicodedata

from elden_rag.domain.entry_detail import GeographyData, GeographySection
from elden_rag.domain.p0 import Entity, TextDocument


def _name(entity: Entity) -> str:
    return " ".join(unicodedata.normalize("NFKC", entity.name_zh or "").casefold().split())


def merge_npc_display(entities: list[Entity], documents: list[TextDocument], geography: list[dict]):
    """Keep concrete NPC records, remove their same-name derived place entries."""
    groups = defaultdict(list)
    for entity in entities:
        if entity.entity_id.startswith("er:npc:") and _name(entity):
            groups[_name(entity)].append(entity)
    priority = {"boss": 0, "character": 1, "creature": 2, "npc": 3}
    roots = {name: min(members, key=lambda e: (
        priority.get(e.entity_type, 4), int(e.entity_id.rsplit(":", 1)[1]),
    )) for name, members in groups.items()}
    removed = {e.entity_id: e for e in entities if e.entity_id.startswith("er:place:") and _name(e) in roots}
    removed_documents = {doc for e in removed.values() for doc in e.evidence_document_ids}
    output = []
    references = defaultdict(list)
    mapping = {eid: roots[_name(e)].entity_id for eid, e in removed.items()}
    for record in geography:
        if record["entity_id"] in mapping:
            references[mapping[record["entity_id"]]].append(record["section"])
    source_refs = defaultdict(dict)
    for entity in removed.values():
        target = mapping[entity.entity_id]
        source_refs[target].update({ref.source_id: ref for ref in entity.source_refs})
    for entity in entities:
        if entity.entity_id in removed:
            continue
        updates = {}
        if entity.entity_id.startswith("er:npc:"):
            root = roots[_name(entity)]
            if len(groups[_name(entity)]) > 1:
                updates.update(identity_id=f"er:identity:entry:convergence:npc:{root.entity_id.rsplit(':', 1)[1]}",
                               identity_primary=entity.entity_id == root.entity_id)
            if entity.entity_id in source_refs:
                refs = {ref.source_id: ref for ref in entity.source_refs}
                refs.update(source_refs[entity.entity_id])
                updates["source_refs"] = tuple(refs.values())
        output.append(entity.model_copy(update=updates))
    sections = [row for row in geography if row["entity_id"] not in removed]
    for entity_id, records in sorted(references.items()):
        refs = {ref["source_id"]: ref for record in records for ref in record["source_refs"]}
        positions = [position for record in records for position in record["data"]["positions"]]
        section = GeographySection(availability="partial", context={}, source_refs=tuple(refs.values()),
            data=GeographyData(positions=tuple(positions), coverage_note=
                "同名地图标注合并展示，仅作参考；具体个体与参数配置的地点绑定、入口、通路和可见条件尚未核验。"))
        sections.append({"entity_id": entity_id, "section": section.model_dump(mode="json")})
    report = {
        "removed_place_entries": len(removed), "removed_derived_documents": len(removed_documents),
        "npc_groups": sum(len(v) > 1 for v in groups.values()),
        "npc_group_members": sum(len(v) for v in groups.values() if len(v) > 1),
        "npc_catalog_entries_saved": sum(len(v) - 1 for v in groups.values()),
        "marker_sections_moved": sum(map(len, references.values())),
        "marker_targets": len(references), "raw_sources_deleted": False,
        "individual_identity_inferred": False, "taxonomy_implemented": False,
        "place_to_npc": mapping,
        "groups": [{"canonical_entity_id": roots[name].entity_id,
                    "members": [e.entity_id for e in members], "name": roots[name].name_zh}
                   for name, members in sorted(groups.items()) if len(members) > 1],
    }
    return output, [doc for doc in documents if doc.id not in removed_documents], sections, report
