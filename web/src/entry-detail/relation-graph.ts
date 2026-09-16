import type cytoscape from "cytoscape";
import type { Core, ElementDefinition, EventObject } from "cytoscape";

import type { RelationGraphResponse } from "../api/types";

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
        label: node.name_zh ?? node.name_en ?? "未命名人物",
        distance: node.distance,
        center: node.is_center ? "yes" : "no",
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
  const cy: Core = cytoscapeFactory({
    container,
    elements: elements(response),
    minZoom: 0.5,
    maxZoom: 2,
    selectionType: "single",
    style: [
      { selector: "node", style: { "background-color": "#fffaf2", "border-color": "#9b3f25", "border-width": 2, color: "#30251d", label: "data(label)", "font-size": "12px", "text-wrap": "wrap", "text-max-width": "96px", "text-valign": "center", width: 82, height: 48, shape: "round-rectangle" } },
      { selector: "node[center = 'yes']", style: { "background-color": "#9b3f25", color: "#fffaf2", "border-color": "#742c1b" } },
      { selector: "edge", style: { width: 2, "line-color": "#8c7766", "target-arrow-color": "#8c7766", "target-arrow-shape": "triangle", "curve-style": "bezier", label: "data(label)", "font-size": "9px", color: "#69594d", "text-background-color": "#fffaf2", "text-background-opacity": 0.92, "text-background-padding": "2px" } },
      { selector: "edge[directionality = 'symmetric']", style: { "source-arrow-color": "#8c7766", "source-arrow-shape": "triangle" } },
      { selector: "edge[assertion = 'plot_inference']", style: { "line-style": "dashed", "line-color": "#6a4e87", "target-arrow-color": "#6a4e87" } },
      { selector: ":selected", style: { "overlay-color": "#245f75", "overlay-opacity": 0.16, "overlay-padding": 8, "border-color": "#245f75", "line-color": "#245f75", "target-arrow-color": "#245f75" } },
    ],
    layout: {
      name: "breadthfirst",
      roots: [response.center_entity_id],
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
