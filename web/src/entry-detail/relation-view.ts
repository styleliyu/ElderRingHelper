import { ApiClientError, type ApiClient } from "../api/client";
import type { RelationGraphEdge, RelationGraphNode, RelationGraphResponse } from "../api/types";
import { createStatePanel } from "../components/state-panel";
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

function displayName(node: RelationGraphNode | undefined, fallback: string): string {
  return node?.name_zh ?? node?.name_en ?? fallback;
}

function relationName(type: string): string {
  return RELATION_LABELS[type] ?? type.replaceAll("_", " ");
}

function relationDirection(edge: RelationGraphEdge, nodes: Map<string, RelationGraphNode>): string {
  const source = displayName(nodes.get(edge.source_entity_id), "关系起点");
  const target = displayName(nodes.get(edge.target_entity_id), "关系终点");
  return edge.directionality === "symmetric" ? `${source} ↔ ${target}` : `${source} → ${target}`;
}

function endpointLink(node: RelationGraphNode): HTMLAnchorElement {
  const link = element("a", "relation-node-link", displayName(node, "未命名人物"));
  link.href = entryHref(node.entity_id);
  link.dataset.nodeId = node.entity_id;
  return link;
}

function renderEvidence(edge: RelationGraphEdge): HTMLElement {
  const disclosure = element("details", "relation-evidence");
  disclosure.append(element("summary", undefined, `查看依据（${edge.evidence.length}）`));
  const list = element("div", "relation-evidence__items");
  for (const evidence of edge.evidence) {
    const item = element("article", "relation-evidence__item");
    item.dataset.evidenceId = evidence.document_id;
    item.append(element("p", undefined, evidence.quote ?? "当前资料范围未提供可公开的文字摘录。"));
    if (evidence.source_url) {
      const source = element("a", "text-link", "查看公开来源");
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
    edge.assertion_type === "direct_fact" ? "直接事实" : "剧情推断",
  );
  heading.append(title, badge);
  card.append(heading, element("p", "relation-direction", relationDirection(edge, nodes)));
  if (edge.depth === 2) card.append(element("span", "detail-tag", "二跳关系"));
  if (edge.inference_note) card.append(element("p", "relation-inference", edge.inference_note));
  card.append(renderEvidence(edge));
  return card;
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") return "关系资料加载超时，请稍后重试。";
    if (error.kind === "network") return "无法连接资料库，关系列表暂不可用。";
    if (error.status === 404) return "没有找到这个词条的关系资料。";
  }
  return "关系资料暂时无法加载，词条其他内容不受影响。";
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
    headingCopy.append(element("h2", undefined, "人物关系"), element("p", "muted", "关系仅来自审核记录；推断会单独标明。"));
    const controls = element("div", "explorer-controls");
    const listButton = element("button", `button button--quiet${mode === "list" ? " is-active" : ""}`, "证据列表");
    const graphButton = element("button", `button button--quiet${mode === "graph" ? " is-active" : ""}`, "关系图");
    listButton.type = graphButton.type = "button";
    listButton.setAttribute("aria-pressed", String(mode === "list"));
    graphButton.setAttribute("aria-pressed", String(mode === "graph"));
    controls.append(listButton, graphButton);
    heading.append(headingCopy, controls);

    const depthControls = element("div", "depth-controls");
    depthControls.append(element("span", "field__label", "探索范围"));
    for (const value of [1, 2] as const) {
      const button = element("button", `button button--secondary${depth === value ? " is-active" : ""}`, value === 1 ? "一跳关系" : "扩展到二跳");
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
    const directFacts = response.edges.filter((edge) => edge.assertion_type === "direct_fact").length;
    const inferences = response.edges.filter((edge) => edge.assertion_type === "plot_inference").length;
    summary.append(
      element("strong", undefined, response.status === "empty" ? "暂无审核关系" : `共找到 ${response.total_edges} 条可达关系`),
      element("p", undefined, response.coverage.note),
      element(
        "p",
        "muted",
        response.status === "empty"
          ? `审核库现有 ${response.coverage.reviewed_relation_count} 条关系，但当前人物尚未进入可达审核集；这不代表人物之间没有剧情联系。`
          : `本页：${directFacts} 条直接事实，${inferences} 条剧情推断；审核库共 ${response.coverage.reviewed_relation_count} 条。`,
      ),
    );
    if (response.coverage.is_truncated) summary.append(element("span", "detail-tag", "当前页未显示全部关系"));

    const listPanel = element("div", "relation-list-view");
    listPanel.dataset.view = "list";
    const nodes = new Map(response.nodes.map((node) => [node.entity_id, node]));
    if (!response.edges.length) {
      listPanel.append(element("p", "muted", "尚无可展示的审核关系。可尝试二跳范围；未经人工审核的文本共现不会自动生成关系边。"));
    } else {
      const nodeList = element("nav", "relation-node-list");
      nodeList.setAttribute("aria-label", "相关人物");
      for (const node of response.nodes) {
        if (!node.is_center) nodeList.append(endpointLink(node));
      }
      const edgeList = element("div", "relation-card-list");
      for (const edge of response.edges) edgeList.append(renderEdgeCard(edge, nodes));
      listPanel.append(nodeList, edgeList);
    }

    const graphPanel = element("div", "relation-graph-view");
    graphPanel.dataset.view = "graph";
    const graphStatus = element("p", "muted", "正在准备关系图…");
    graphStatus.setAttribute("role", "status");
    const graphCanvas = element("div", "relation-graph-canvas");
    graphCanvas.setAttribute("aria-hidden", "true");
    const graphKeys = element("div", "relation-graph-keys");
    graphKeys.setAttribute("aria-label", "选择图中人物或关系");
    const inspector = element("div", "graph-selection", "可用下方按钮选择图中人物或关系。选择结果会与图形同步。");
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
        ? `已选择人物：${displayName(node, "未命名人物")}。可在列表视图查看完整关系依据。`
        : edge
          ? `已选择关系：${relationDirection(edge, nodes)}，${relationName(edge.relationship_type)}，${edge.assertion_type === "direct_fact" ? "直接事实" : "剧情推断"}。`
          : "未找到选择项。";
      if (focus) inspector.focus();
    };
    for (const node of response.nodes) {
      const button = element("button", "graph-key graph-key--node", displayName(node, "未命名人物"));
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
    const legend = element("p", "graph-legend", "实线＝直接事实 · 虚线＝剧情推断 · 箭头＝关系方向");
    graphPanel.append(graphStatus, graphCanvas, legend, graphKeys, inspector);

    const pagination = element("div", "pagination relation-pagination");
    pagination.append(element("p", "muted", response.next_cursor ? "本页已按服务端边界截取。" : "已到当前范围末页。"));
    if (response.next_cursor) {
      const next = element("button", "button button--secondary", "查看下一页");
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
        graphStatus.textContent = "当前环境无法显示图形，完整关系仍可在证据列表中操作。";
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
        graphStatus.textContent = "关系图已就绪。也可使用下方按钮以键盘选择图中元素。";
      } catch {
        graphStatus.textContent = "关系图加载失败，已保留完整证据列表。";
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
    container.replaceChildren(createStatePanel({ kind: "loading", title: "正在整理人物关系", message: "读取经过审核的有界关系记录。" }));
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
      container.replaceChildren(createStatePanel({ kind: "error", title: "人物关系暂不可用", message: errorMessage(error) }));
    }
  };

  void run();
  return () => {
    disposed = true;
    controller?.abort();
    graphController?.destroy();
  };
}
