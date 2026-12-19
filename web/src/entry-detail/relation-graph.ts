import type cytoscape from "cytoscape";
import type { Core, ElementDefinition, EventObject } from "cytoscape";

import type { RelationGraphResponse } from "../api/types";
import { isEn, localizedName, RELATION_LABELS_EN } from "../i18n";

export interface GraphSelection {
  kind: "node" | "edge";
  id: string;
}

export interface RelationGraphController {
  select(selection: GraphSelection): void;
  destroy(): void;
}

export type CytoscapeLoader = () => Promise<typeof cytoscape>;

const RELATION_LABELS: Record<string, string> = {
  same_identity: "同一身份",
  child_of: "子女",
  sibling_of: "手足",
  spouse_of: "配偶",
  serves: "侍奉",
  hostile_to: "敌对",
  allied_with: "结盟",
  family_of: "亲属",
  associated_with: "相关",
  mentor_of: "指导",
  quest_associated_with: "任务关联",
  key_event_co_participant: "共同参与关键事件",
};

function relationLabel(value: string): string {
  if (isEn()) return RELATION_LABELS_EN[value] ?? value.replaceAll("_", " ");
  return RELATION_LABELS[value] ?? value.replaceAll("_", " ");
}

async function loadCytoscape(): Promise<typeof cytoscape> {
  const module = await import("cytoscape");
  return ("default" in module ? module.default : module) as typeof cytoscape;
}

function elements(response: RelationGraphResponse): ElementDefinition[] {
  return [
    ...response.nodes.map((node) => ({
      group: "nodes" as const,
      data: {
        id: node.entity_id,
        label: localizedName(node.name_zh, node.name_en, "未命名人物", "Unnamed Character"),
        distance: "distance" in node ? node.distance : 0,
        center: "is_center" in node && node.is_center ? "yes" : "no",
      },
    })),
    ...response.edges.map((edge) => ({
      group: "edges" as const,
      data: {
        id: edge.relationship_id,
        source: edge.source_entity_id,
        target: edge.target_entity_id,
        label: relationLabel(edge.relationship_type),
        assertion: edge.assertion_type,
        directionality: edge.directionality,
        evidenceIds: edge.evidence.map((item) => item.document_id),
      },
    })),
  ];
}

export async function createRelationGraph(
  container: HTMLElement,
  response: RelationGraphResponse,
  onSelect: (selection: GraphSelection) => void,
  loader: CytoscapeLoader = loadCytoscape,
): Promise<RelationGraphController> {
  const cytoscapeFactory = await loader();
  const centerId = "center_entity_id" in response ? response.center_entity_id : null;
  const cy: Core = cytoscapeFactory({
    container,
    elements: elements(response),
    minZoom: 0.5,
    maxZoom: 2,
    selectionType: "single",
    style: [
      { selector: "node", style: { "background-color": "#191c17", "border-color": "#c6ab6b", "border-width": 2, color: "#eee9dc", label: "data(label)", "font-size": "12px", "text-wrap": "wrap", "text-max-width": "96px", "text-valign": "center", width: 82, height: 48, shape: "round-rectangle" } },
      { selector: "node[center = 'yes']", style: { "background-color": "#c6ab6b", color: "#191c17", "border-color": "#e5cd8f" } },
      { selector: "edge", style: { width: 2, "line-color": "#a69b79", "target-arrow-color": "#a69b79", "target-arrow-shape": "triangle", "curve-style": "bezier", label: "data(label)", "font-size": "9px", color: "#b7b5a6", "text-background-color": "#191c17", "text-background-opacity": 0.92, "text-background-padding": "2px" } },
      { selector: "edge[directionality = 'symmetric']", style: { "source-arrow-color": "#a69b79", "source-arrow-shape": "triangle" } },
      { selector: "edge[assertion = 'plot_inference']", style: { "line-style": "dashed", "line-color": "#c6b5df", "target-arrow-color": "#c6b5df" } },
      { selector: ":selected", style: { "overlay-color": "#a8d4de", "overlay-opacity": 0.16, "overlay-padding": 8, "border-color": "#a8d4de", "line-color": "#a8d4de", "target-arrow-color": "#a8d4de" } },
    ],
    layout: {
      name: centerId ? "breadthfirst" : "cose",
      roots: centerId ? [centerId] : undefined,
      directed: true,
      padding: 24,
      spacingFactor: 1.15,
      animate: false,
    },
  });

  const notify = (event: EventObject): void => {
    const target = event.target;
    onSelect({ kind: target.isNode() ? "node" : "edge", id: target.id() });
  };
  cy.on("tap select", "node, edge", notify);

  return {
    select(selection) {
      cy.elements().unselect();
      const selected = cy.getElementById(selection.id);
      if (selected.nonempty()) selected.select();
    },
    destroy() {
      cy.destroy();
    },
  };
}
