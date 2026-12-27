import type { ApiClient } from "../api/client";
import type { RelationGraphEdge, RelationGraphNode, RelationGraphResponse } from "../api/types";
import { isEn, RELATION_LABELS_EN } from "../i18n";

const labels: Record<string, string> = {
  same_identity: "同一身份", child_of: "子女", sibling_of: "手足", spouse_of: "配偶",
  consort_of: "伴侣", friend_of: "朋友", companion_of: "同伴", serves: "侍奉",
  hostile_to: "敌对", allied_with: "结盟", family_of: "亲属", associated_with: "相关",
  mentor_of: "指导", quest_associated_with: "支线关联", key_event_co_participant: "共同参与关键事件",
};

export function relationName(type: string): string {
  return (isEn() ? RELATION_LABELS_EN[type] : labels[type]) ?? type.replaceAll("_", " ");
}

export interface CharacterRelations {
  build: string;
  center: RelationGraphNode;
  nodes: RelationGraphNode[];
  edges: RelationGraphEdge[];
  pageSize: number;
}

function isCharacter(node: RelationGraphNode) {
  if (node.subcategory === "unresolved_actor_name") return false;
  return node.entity_type === "character" || node.entity_type === "other_npc"
    || (node.entity_type === "boss" && node.subcategory === "boss"
      && /^er:npc:[A-Za-z0-9._-]+$/.test(node.entity_id) && Boolean(node.name_zh?.trim() || node.name_en?.trim()));
}

function visibleEdge(edge: RelationGraphEdge, center: string, people: Set<string>, depth: 1 | 2) {
  const { source_entity_id: from, target_entity_id: to, path } = edge;
  const reviewed = edge.assertion_type === "direct_fact"
    ? edge.certainty === "confirmed" && edge.inference_note == null
    : edge.assertion_type === "plot_inference" && edge.certainty === "high"
      && typeof edge.inference_note === "string" && edge.inference_note.trim().length > 0;
  return Object.hasOwn(labels, edge.relationship_type)
    && reviewed
    && ["directed", "symmetric"].includes(edge.directionality)
    && Array.isArray(edge.evidence) && edge.evidence.length > 0 && edge.evidence.every(e => e?.document_id)
    && Array.isArray(edge.source_refs) && edge.source_refs.length > 0 && edge.source_refs.every(s => s?.source_id)
    && from !== to && (edge.depth === 1 || (depth === 2 && edge.depth === 2))
    && Array.isArray(path) && path.length === edge.depth + 1
    && path.includes(center) && path.includes(from) && path.includes(to) && path.every(id => people.has(id));
}

export function filterRelations(data: CharacterRelations, type: string): CharacterRelations {
  const edges = type ? data.edges.filter(edge => edge.relationship_type === type) : data.edges;
  const visible = new Set([data.center.entity_id, ...edges.flatMap(edge => [edge.source_entity_id, edge.target_entity_id])]);
  return { ...data, edges, nodes: data.nodes.filter(node => visible.has(node.entity_id)) };
}

export async function readRelations(
  api: ApiClient, center: string, depth: 1 | 2, expectedBuild: string | undefined, signal: AbortSignal,
): Promise<CharacterRelations> {
  const owner = api.datasetId;
  const nodes = new Map<string, RelationGraphNode>();
  const edges = new Map<string, RelationGraphEdge>();
  const cursors = new Set<string>();
  const query = new URLSearchParams({ depth: String(depth), limit: "200" });
  let total: number | undefined;
  let build = expectedBuild;
  while (true) {
    const page = await api.relations<RelationGraphResponse>(center, new URLSearchParams(query), signal);
    signal.throwIfAborted();
    build ??= page.build_id;
    total ??= page.total_edges;
    if (api.datasetId !== owner || page.schema_version !== "relation-graph-v1"
      || !build || page.build_id !== build || page.profile !== "local-full" || page.center_entity_id !== center
      || page.center?.entity_id !== center || !page.center.is_center || page.center.distance !== 0
      || page.depth !== depth || page.coverage?.scope !== "reviewed_p0_relationships"
      || page.coverage.requested_depth !== depth || !Array.isArray(page.nodes) || !Array.isArray(page.edges)
      || !Number.isSafeInteger(total) || total < 0 || total !== page.total_edges || page.status !== (total ? "ok" : "empty")
      || page.coverage.reachable_relation_count !== total || page.coverage.returned_relation_count !== page.edges.length
      || !Number.isSafeInteger(page.limit) || page.limit <= 0 || page.edges.length > page.limit || page.limit > 200
      || !page.nodes.some(node => node.entity_id === center && node.distance === 0 && node.is_center)) {
      throw new Error("Unexpected relationship page");
    }
    const pageIds = new Set<string>();
    for (const node of page.nodes) {
      if (!node.entity_id || pageIds.has(node.entity_id) || node.is_center !== (node.entity_id === center)
        || (node.distance === 0) !== node.is_center || node.distance > depth) throw new Error("Invalid character");
      pageIds.add(node.entity_id);
      const previous = nodes.get(node.entity_id);
      if (previous && (node.entity_type !== previous.entity_type || node.distance !== previous.distance
        || node.name_zh !== previous.name_zh || node.name_en !== previous.name_en)) throw new Error("Inconsistent character");
      nodes.set(node.entity_id, node);
    }
    for (const edge of page.edges) {
      if (!edge.relationship_id || edges.has(edge.relationship_id) || nodes.has(edge.relationship_id)
        || !pageIds.has(edge.source_entity_id) || !pageIds.has(edge.target_entity_id)) throw new Error("Invalid relationship");
      edges.set(edge.relationship_id, edge);
    }
    if (!page.next_cursor) {
      if (edges.size !== total || page.coverage.is_truncated || !page.coverage.is_complete) throw new Error("Incomplete relationships");
      const people = [...nodes.values()].filter(isCharacter);
      const ids = new Set(people.map(node => node.entity_id));
      const visible = [...edges.values()].filter(edge => visibleEdge(edge, center, ids, depth));
      return filterRelations({
        center: nodes.get(center)!, build, nodes: people, edges: visible, pageSize: Math.min(12, page.limit),
      }, "");
    }
    if (cursors.has(page.next_cursor) || !page.edges.length || edges.size >= total || !page.coverage.is_truncated
      || page.coverage.is_complete) throw new Error("Invalid relationship cursor");
    cursors.add(page.next_cursor);
    query.set("cursor", page.next_cursor);
  }
}
