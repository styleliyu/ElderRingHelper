import { ApiClientError, type ApiClient } from "../api/client";
import type { RelationGraphEdge, RelationGraphNode, RelationGraphResponse } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { createStatePanel } from "../components/state-panel";
import { isEn, localizedName, RELATION_LABELS_EN, t } from "../i18n";
import {
  createRelationGraph,
  type CytoscapeLoader,
  type GraphSelection,
  type RelationGraphController,
} from "./relation-graph";

interface RelationViewOptions {
  api: ApiClient;
  entityId: string;
  query: URLSearchParams;
  updateQuery: (updates: Record<string, string | null>) => void;
  graphLoader?: CytoscapeLoader | null;
}

type RelationViewMode = "list" | "graph";

const RELATION_LABELS: Record<string, string> = {
  same_identity: "同一身份",
  child_of: "子女",
  sibling_of: "手足",
  spouse_of: "配偶",
  consort_of: "伴侣",
  friend_of: "朋友",
  companion_of: "同伴",
  serves: "侍奉",
  hostile_to: "敌对",
  allied_with: "结盟",
  family_of: "亲属",
  associated_with: "相关",
  mentor_of: "指导",
  quest_associated_with: "任务关联",
  key_event_co_participant: "共同参与关键事件",
};

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function entryHref(entityId: string): string {
  return `#/entry/${encodeURIComponent(entityId)}`;
}

function displayName(node: RelationGraphNode | undefined, fallbackZh: string, fallbackEn: string): string {
  return localizedName(node?.name_zh, node?.name_en, fallbackZh, fallbackEn);
}

function relationName(type: string): string {
  if (isEn()) return RELATION_LABELS_EN[type] ?? type.replaceAll("_", " ");
  return RELATION_LABELS[type] ?? type.replaceAll("_", " ");
}

function relationDirection(edge: RelationGraphEdge, nodes: Map<string, RelationGraphNode>): string {
  const source = displayName(nodes.get(edge.source_entity_id), "关系起点", "Source");
  const target = displayName(nodes.get(edge.target_entity_id), "关系终点", "Target");
  return edge.directionality === "symmetric" ? `${source} ↔ ${target}` : `${source} → ${target}`;
}

function endpointLink(node: RelationGraphNode): HTMLAnchorElement {
  const link = element("a", "relation-node-link", displayName(node, "未命名人物", "Unnamed Character"));
  link.href = entryHref(node.entity_id);
  link.dataset.nodeId = node.entity_id;
  return link;
}

function renderEvidence(edge: RelationGraphEdge): HTMLElement {
  const disclosure = element("details", "relation-evidence");
  disclosure.append(element("summary", undefined, isEn() ? `Evidence (${edge.evidence.length})` : `查看依据（${edge.evidence.length}）`));
  const list = element("div", "relation-evidence__items");
  for (const evidence of edge.evidence) {
    const item = element("article", "relation-evidence__item");
    item.dataset.evidenceId = evidence.document_id;
    item.append(element("p", undefined, evidence.quote ?? t("当前资料范围未提供可公开的文字摘录。", "No text excerpt available in the current data scope.")));
    if (evidence.source_url) {
      const source = element("a", "text-link", t("查看公开来源", "View Source"));
      source.href = evidence.source_url;
      source.target = "_blank";
      source.rel = "noreferrer noopener";
      item.append(source);
    }
    list.append(item);
  }
  disclosure.append(list);
  return disclosure;
}

function renderEdgeCard(edge: RelationGraphEdge, nodes: Map<string, RelationGraphNode>): HTMLElement {
  const card = element("article", "relation-card");
  card.dataset.relationId = edge.relationship_id;
  card.dataset.assertionType = edge.assertion_type;
  const heading = element("div", "relation-card__heading");
  const title = element("h3", undefined, relationName(edge.relationship_type));
  const badge = element(
    "span",
    `relation-assertion relation-assertion--${edge.assertion_type}`,
    edge.assertion_type === "direct_fact" ? t("直接事实", "Direct Fact") : t("剧情推断", "Lore Inference"),
  );
  heading.append(title, badge);
  card.append(heading, element("p", "relation-direction", relationDirection(edge, nodes)));
  if (edge.depth === 2) card.append(element("span", "detail-tag", t("二跳关系", "2-Hop")));
  card.append(renderEvidence(edge));
  return card;
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") return t("关系资料加载超时，请稍后重试。", "Relationships timed out. Please try again.");
    if (error.kind === "network") return t("无法连接资料库，关系列表暂不可用。", "Unable to reach the knowledge base; relationships are unavailable.");
    if (error.status === 404) return t("没有找到这个词条的关系资料。", "No relationship records found for this entry.");
  }
  return t("关系资料暂时无法加载，词条其他内容不受影响。", "Relationships could not be loaded right now.");
}

export function mountRelationView(container: HTMLElement, options: RelationViewOptions): () => void {
  let depth: 1 | 2 = options.query.get("relation_depth") === "2" ? 2 : 1;
  let mode: RelationViewMode = options.query.get("relation_view") === "graph" ? "graph" : "list";
  let cursor = options.query.get("relation_cursor");
  let controller: AbortController | null = null;
  let graphController: RelationGraphController | null = null;
  let sequence = 0;
  let disposed = false;
  const graphLoader = options.graphLoader === undefined
    ? (navigator.userAgent.toLowerCase().includes("jsdom") ? null : undefined)
    : options.graphLoader;

  const navigate = (updates: Record<string, string | null>): void => options.updateQuery(updates);

  const render = (response: RelationGraphResponse): void => {
    graphController?.destroy();
    graphController = null;
    const shell = element("section", "detail-section relation-explorer");
    shell.dataset.sectionKind = "relations";
    const heading = element("div", "explorer-heading");
    const headingCopy = element("div");
    headingCopy.append(element("h2", undefined, t("人物关系", "Relationships")));
    const controls = element("div", "explorer-controls");
    const listButton = element("button", `button button--quiet${mode === "list" ? " is-active" : ""}`, t("关系列表", "List"));
    const graphButton = element("button", `button button--quiet${mode === "graph" ? " is-active" : ""}`, t("关系图", "Graph"));
    listButton.type = graphButton.type = "button";
    listButton.setAttribute("aria-pressed", String(mode === "list"));
    graphButton.setAttribute("aria-pressed", String(mode === "graph"));
    controls.append(listButton, graphButton);
    heading.append(headingCopy, controls);

    const depthControls = element("div", "depth-controls");
    depthControls.append(element("span", "field__label", t("探索范围", "Depth")));
    for (const value of [1, 2] as const) {
      const button = element(
        "button",
        `button button--secondary${depth === value ? " is-active" : ""}`,
        value === 1 ? t("一跳关系", "1-Hop") : t("扩展到二跳", "Expand to 2-Hop"),
      );
      button.type = "button";
      button.setAttribute("aria-pressed", String(depth === value));
      button.addEventListener("click", () => {
        if (depth === value) return;
        depth = value;
        cursor = null;
        navigate({ relation_depth: value === 2 ? "2" : null, relation_cursor: null });
        void run();
      });
      depthControls.append(button);
    }

    const summary = element("div", "coverage-note");
    summary.append(element("strong", undefined, response.status === "empty"
      ? t("暂无人物关系", "No relationships")
      : (isEn() ? `${response.total_edges} relationships` : `${response.total_edges} 条人物关系`)));
    if (response.coverage.is_truncated) summary.append(element("span", "detail-tag", t("当前页未显示全部关系", "Showing partial page")));

    const listPanel = element("div", "relation-list-view");
    listPanel.dataset.view = "list";
    const nodes = new Map(response.nodes.map((node) => [node.entity_id, node]));
    if (!response.edges.length) {
      listPanel.append(element("p", "muted", t("暂无人物关系。", "No relationships recorded.")));
    } else {
      const nodeList = element("nav", "relation-node-list");
      nodeList.setAttribute("aria-label", t("相关人物", "Related characters"));
      const thumbTargets: { entityId: string; host: HTMLElement; label: string }[] = [];
      for (const node of response.nodes) {
        if (!node.is_center) {
          const link = endpointLink(node);
          nodeList.append(link);
          thumbTargets.push({ entityId: node.entity_id, host: link, label: link.textContent ?? "" });
        }
      }
      const edgeList = element("div", "relation-card-list");
      for (const edge of response.edges) edgeList.append(renderEdgeCard(edge, nodes));
      listPanel.append(nodeList, edgeList);
      hydrateEntryThumbnails(thumbTargets, options.api, controller?.signal);
    }

    const graphPanel = element("div", "relation-graph-view");
    graphPanel.dataset.view = "graph";
    const graphStatus = element("p", "muted", t("正在准备关系图…", "Preparing relationship graph…"));
    graphStatus.setAttribute("role", "status");
    const graphCanvas = element("div", "relation-graph-canvas");
    graphCanvas.setAttribute("aria-hidden", "true");
    const graphKeys = element("div", "relation-graph-keys");
    graphKeys.setAttribute("aria-label", t("选择图中人物或关系", "Select character or relationship in graph"));
    const inspector = element("div", "graph-selection", t("可用下方按钮选择图中人物或关系。选择结果会与图形同步。", "Use the buttons below to select a character or relationship. Selection stays synced with the graph."));
    inspector.tabIndex = -1;
    const supportKeyboardActivation = (button: HTMLButtonElement): void => {
      button.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        button.click();
      });
    };
    const showSelection = (selection: GraphSelection, focus = false): void => {
      const node = selection.kind === "node" ? nodes.get(selection.id) : undefined;
      const edge = selection.kind === "edge" ? response.edges.find((item) => item.relationship_id === selection.id) : undefined;
      inspector.textContent = node
        ? (isEn()
          ? `Selected character: ${displayName(node, "未命名人物", "Unnamed Character")}. Switch to List view for full evidence.`
          : `已选择人物：${displayName(node, "未命名人物", "Unnamed Character")}。可在列表视图查看完整关系依据。`)
        : edge
          ? (isEn()
            ? `Selected relationship: ${relationDirection(edge, nodes)}, ${relationName(edge.relationship_type)} (${edge.assertion_type === "direct_fact" ? "Direct Fact" : "Lore Inference"}).`
            : `已选择关系：${relationDirection(edge, nodes)}，${relationName(edge.relationship_type)}，${edge.assertion_type === "direct_fact" ? "直接事实" : "剧情推断"}。`)
          : t("未找到选择项。", "Selection not found.");
      if (focus) inspector.focus();
    };
    for (const node of response.nodes) {
      const button = element("button", "graph-key graph-key--node", displayName(node, "未命名人物", "Unnamed Character"));
      button.type = "button";
      button.dataset.graphKind = "node";
      button.dataset.graphId = node.entity_id;
      button.addEventListener("click", () => {
        graphController?.select({ kind: "node", id: node.entity_id });
        showSelection({ kind: "node", id: node.entity_id }, true);
      });
      supportKeyboardActivation(button);
      graphKeys.append(button);
    }
    for (const edge of response.edges) {
      const button = element("button", `graph-key graph-key--${edge.assertion_type}`, relationName(edge.relationship_type));
      button.type = "button";
      button.dataset.graphKind = "edge";
      button.dataset.graphId = edge.relationship_id;
      button.addEventListener("click", () => {
        graphController?.select({ kind: "edge", id: edge.relationship_id });
        showSelection({ kind: "edge", id: edge.relationship_id }, true);
      });
      supportKeyboardActivation(button);
      graphKeys.append(button);
    }
    const legend = element("p", "graph-legend", t("实线＝直接事实 · 虚线＝剧情推断 · 箭头＝关系方向", "Solid = Direct Fact · Dashed = Lore Inference · Arrow = Direction"));
    graphPanel.append(graphStatus, graphCanvas, legend, graphKeys, inspector);

    const pagination = element("div", "pagination relation-pagination");
    pagination.append(element("p", "muted", response.next_cursor ? t("还有更多关系。", "More relationships available.") : t("已显示全部。", "All relationships shown.")));
    if (response.next_cursor) {
      const next = element("button", "button button--secondary", t("查看下一页", "Next Page"));
      next.type = "button";
      next.addEventListener("click", () => {
        cursor = response.next_cursor ?? null;
        navigate({ relation_cursor: cursor });
        void run();
      });
      pagination.append(next);
    }

    const activateMode = (next: RelationViewMode): void => {
      mode = next;
      listPanel.hidden = next !== "list";
      graphPanel.hidden = next !== "graph";
      listButton.classList.toggle("is-active", next === "list");
      graphButton.classList.toggle("is-active", next === "graph");
      listButton.setAttribute("aria-pressed", String(next === "list"));
      graphButton.setAttribute("aria-pressed", String(next === "graph"));
      navigate({ relation_view: next === "graph" ? "graph" : null });
      if (next === "graph") void startGraph();
    };
    listButton.addEventListener("click", () => activateMode("list"));
    graphButton.addEventListener("click", () => activateMode("graph"));

    const startGraph = async (): Promise<void> => {
      if (graphController || graphPanel.hidden) return;
      if (graphLoader === null) {
        graphStatus.textContent = t("当前环境无法显示图形，完整关系仍可在关系列表中操作。", "Graph rendering is unavailable here; full relationships remain accessible in List view.");
        const fallback = element("p", "search-notice", graphStatus.textContent);
        fallback.setAttribute("role", "status");
        listPanel.prepend(fallback);
        activateMode("list");
        return;
      }
      try {
        const graphSequence = sequence;
        const created = await createRelationGraph(graphCanvas, response, (selection) => {
          showSelection(selection);
          const key = graphKeys.querySelector<HTMLButtonElement>(`[data-graph-kind="${selection.kind}"][data-graph-id="${CSS.escape(selection.id)}"]`);
          key?.focus();
        }, graphLoader);
        if (disposed || graphSequence !== sequence) {
          created.destroy();
          return;
        }
        graphController = created;
        graphStatus.textContent = t("关系图已就绪。也可使用下方按钮以键盘选择图中元素。", "Graph ready. You can also select nodes and edges with the buttons below.");
      } catch {
        graphStatus.textContent = t("关系图加载失败，已保留完整关系列表。", "Failed to load graph; full relationship list remains available.");
        activateMode("list");
      }
    };

    listPanel.hidden = mode !== "list";
    graphPanel.hidden = mode !== "graph";
    shell.append(heading, depthControls, summary, listPanel, graphPanel, pagination);
    container.replaceChildren(shell);
    if (mode === "graph") void startGraph();
  };

  const run = async (): Promise<void> => {
    controller?.abort();
    graphController?.destroy();
    graphController = null;
    const current = new AbortController();
    controller = current;
    const currentSequence = ++sequence;
    container.replaceChildren(createStatePanel({
      kind: "loading",
      title: t("正在整理人物关系", "Loading Relationships"),
      message: t("正在读取人物关系。", "Fetching character relationships…"),
    }));
    const query = new URLSearchParams({ depth: String(depth), limit: "3" });
    if (cursor) query.set("cursor", cursor);
    try {
      const response = await options.api.relations<RelationGraphResponse>(options.entityId, query, current.signal);
      if (disposed || current.signal.aborted || currentSequence !== sequence) return;
      if (response.schema_version !== "relation-graph-v1" || response.center_entity_id !== options.entityId) {
        throw new Error("unsupported relation graph response");
      }
      render(response);
    } catch (error) {
      if (disposed || current.signal.aborted || currentSequence !== sequence) return;
      container.replaceChildren(createStatePanel({
        kind: "error",
        title: t("人物关系暂不可用", "Relationships Unavailable"),
        message: errorMessage(error),
      }));
    }
  };

  void run();
  return () => {
    disposed = true;
    controller?.abort();
    graphController?.destroy();
  };
}
