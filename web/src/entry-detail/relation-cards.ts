import type { RelationGraphEdge, RelationGraphNode } from "../api/types";
import { localizedName, t } from "../i18n";
import { entryHash } from "../router";
import { relationName } from "./relation-data";

export type People = Map<string, RelationGraphNode>;

export function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function button(text: string, click?: () => void, cls = "button button--quiet") {
  const node = element("button", cls, text);
  node.type = "button";
  if (click) node.onclick = click;
  return node;
}

export function personName(node: RelationGraphNode) {
  return localizedName(node.name_zh, node.name_en, "未命名人物", "Unnamed character");
}

export function direction(edge: RelationGraphEdge, nodes: People): string {
  const source = personName(nodes.get(edge.source_entity_id)!);
  const target = personName(nodes.get(edge.target_entity_id)!);
  return edge.directionality === "symmetric" ? `${source} ↔ ${target}` : `${source} → ${target}`;
}

export function personActions(
  node: RelationGraphNode, article: string, center: string, recenter: (id: string) => void,
) {
  const group = element("div", "relation-person");
  const name = personName(node);
  const link = element("a", "relation-node-link", name);
  link.href = entryHash(node.entity_id);
  link.dataset.nodeId = node.entity_id;
  group.append(link);
  if (node.entity_id !== article) {
    const preview = button(t("预览", "Preview"));
    preview.dataset.previewId = node.entity_id;
    preview.setAttribute("aria-label", t("预览" + name, "Preview " + name));
    group.append(preview);
  }
  if (node.entity_id !== center) {
    const change = button(t("换为中心", "Recenter"), () => recenter(node.entity_id));
    change.dataset.recenter = node.entity_id;
    change.setAttribute("aria-label", t("以" + name + "为中心", "Center on " + name));
    group.append(change);
  }
  return group;
}

export function assertion(edge: RelationGraphEdge) {
  return edge.assertion_type === "direct_fact" ? t("直接事实", "Direct fact") : t("剧情推断", "Lore inference");
}

function validSource(value: unknown): string | undefined {
  if (typeof value !== "string") return;
  try {
    const url = new URL(value);
    if (["http:", "https:"].includes(url.protocol) && !url.username && !url.password) return url.href;
  } catch { return; }
}

function renderEvidence(edge: RelationGraphEdge) {
  const disclosure = element("details", "relation-evidence");
  disclosure.append(element("summary", undefined, t(`查看依据（${edge.evidence.length}）`, `Evidence (${edge.evidence.length})`)));
  const list = element("div", "relation-evidence__items");
  for (const evidence of edge.evidence) {
    const item = element("article", "relation-evidence__item");
    item.dataset.evidenceId = evidence.document_id;
    item.append(element("p", undefined, evidence.quote || t("当前资料未提供文字摘录。", "No excerpt provided.")));
    const href = validSource(evidence.source_url) ?? validSource(evidence.source_ref?.url);
    if (href) {
      const source = element("a", "text-link", t("查看来源", "View source"));
      source.href = href;
      source.target = "_blank";
      source.rel = "noreferrer noopener";
      item.append(source);
    }
    list.append(item);
  }
  disclosure.append(list);
  return disclosure;
}

export function edgeCard(edge: RelationGraphEdge, nodes: People) {
  const card = element("article", "relation-card");
  card.dataset.relationId = edge.relationship_id;
  card.dataset.assertionType = edge.assertion_type;
  const heading = element("div", "relation-card__heading");
  const title = element("h3", undefined, relationName(edge.relationship_type));
  const badge = element("span", "relation-assertion relation-assertion--" + edge.assertion_type, assertion(edge));
  heading.append(title, badge);
  card.append(heading, element("p", "relation-direction", direction(edge, nodes)));
  if (edge.depth === 2) card.append(element("span", "detail-tag", t("二跳关系", "2-hop")));
  if (edge.event_name) card.append(element("p", "relation-event", t("相关事件 · ", "Event · ") + edge.event_name));
  if (edge.assertion_type === "plot_inference" && edge.inference_note) {
    card.append(element("p", "relation-inference", edge.inference_note));
  }
  card.append(renderEvidence(edge));
  return card;
}
