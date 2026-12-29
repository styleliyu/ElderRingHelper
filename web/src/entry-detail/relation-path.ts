import type { RelationGraphEdge, RelationGraphNode } from "../api/types";
import { element, textLink } from "../dom";
import { t } from "../i18n";
import { entryHash } from "../router";
import { edgeCard, personName, type People } from "./relation-cards";
import type { CharacterRelations } from "./relation-data";

interface Via {
  person: RelationGraphNode;
  first: RelationGraphEdge[];
  second: RelationGraphEdge[];
}

export type RelationPaths = Map<string, Map<string, Via>>;

export function pathPeople(nodes: RelationGraphNode[]): People {
  const people: People = new Map();
  for (const node of nodes) {
    const name = personName(node);
    const matches = nodes.filter(other => personName(other) === name);
    if (matches.length === 1) people.set(node.entity_id, node);
    else {
      const label = name + " (" + (matches.indexOf(node) + 1) + ")";
      people.set(node.entity_id, { ...node, name_zh: label, name_en: label });
    }
  }
  return people;
}

function connects(edge: RelationGraphEdge, a: string, b: string) {
  return ((edge.source_entity_id === a && edge.target_entity_id === b)
    || (edge.source_entity_id === b && edge.target_entity_id === a))
    && edge.evidence.length > 0 && edge.evidence.every(item => typeof item.document_id === "string" && item.document_id.trim())
    && edge.source_refs.length > 0 && edge.source_refs.every(ref => typeof ref.source_id === "string" && ref.source_id.trim());
}

// Only join reviewed edges that survived both filters, including across display pages.
export function relationPaths(shown: CharacterRelations, people: People): RelationPaths {
  const paths: RelationPaths = new Map();
  const center = shown.center.entity_id;
  if (!people.get(center)?.is_center) return paths;
  for (const edge of shown.edges) {
    if (edge.depth !== 2 || edge.path.length !== 3 || edge.path[0] !== center) continue;
    const via = people.get(edge.path[1]!);
    const target = people.get(edge.path[2]!);
    if (via?.distance !== 1 || target?.distance !== 2 || !connects(edge, via.entity_id, target.entity_id)
      || shown.edges.some(other => connects(other, center, target.entity_id))) continue;
    const first = shown.edges.filter(other => other.depth === 1 && other.path.length === 2
      && other.path.includes(center) && other.path.includes(via.entity_id) && connects(other, center, via.entity_id));
    if (!first.length) continue;
    const routes = paths.get(target.entity_id) ?? new Map<string, Via>();
    const route: Via = routes.get(via.entity_id) ?? { person: via, first, second: [] };
    route.second.push(edge);
    routes.set(via.entity_id, route);
    paths.set(target.entity_id, routes);
  }
  return paths;
}

export function relationPath(target: RelationGraphNode, routes: Map<string, Via>, people: People) {
  const panel = element("section", "relation-path");
  panel.tabIndex = -1;
  const title = t(`到${personName(target)}的两段关系`, `Paths to ${personName(target)}`);
  panel.setAttribute("aria-label", title);
  panel.append(element("strong", "relation-path__title", title),
    element("p", "muted", t("箭头沿用每段关系的方向。两段关系不能证明首尾人物直接相关。",
      "Arrows show the recorded direction of each relationship. These steps do not establish a direct link.")));
  for (const { person, first, second } of routes.values()) {
    const group = element("section", "relation-path__route");
    const via = element("div", "relation-path__via");
    const link = textLink(entryHash(person.entity_id), personName(person));
    via.append(t("经由 ", "Via "), link);
    const steps = element("div", "relation-path__steps");
    for (const [title, edges] of [[t("第一段", "First step"), first], [t("第二段", "Second step"), second]] as const) {
      const step = element("div", "relation-path__step");
      step.append(element("strong", undefined, title));
      for (const edge of edges) step.append(edgeCard(edge, people));
      steps.append(step);
    }
    group.append(via, steps);
    panel.append(group);
  }
  return panel;
}
