import { ApiClientError, type ApiClient } from "../api/client";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { t } from "../i18n";
import type { PanelHistory } from "../entry-reading";
import { assertion, button, direction, edgeCard, element, personActions, personName } from "./relation-cards";
import { filterRelations, readRelations, relationName, type CharacterRelations } from "./relation-data";
import { createRelationGraph, type GraphSelection, type RelationGraphController } from "./relation-graph";
import "./relation-view.css";

interface RelationViewOptions {
  api: ApiClient;
  entityId: string;
  buildId?: string;
  views?: PanelHistory;
  query: URLSearchParams;
  updateQuery: (updates: Record<string, string | null>) => void;
}

interface Location {
  center: string;
  type: string;
  mode: "list" | "graph";
  depth: 1 | 2;
  page: number;
}

export interface RelationSnapshot {
  position: Location;
  trail: Location[];
}

const actorId = /^er:(?:npc|identity):[A-Za-z0-9._-]{1,125}$/;

function validPosition(value: Location, entityId: string) {
  return value && typeof value.center === "string" && (value.center === entityId
    || (actorId.test(value.center) && actorId.test(entityId)))
    && typeof value.type === "string" && value.type.length < 100
    && (value.mode === "list" || value.mode === "graph") && (value.depth === 1 || value.depth === 2)
    && (value.mode !== "graph" || value.depth === 1) && Number.isSafeInteger(value.page) && value.page >= 0;
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") return t("读取人物关系超时。", "Relationships timed out.");
    if (error.kind === "network") return t("暂时无法连接资料库。", "Unable to reach the library.");
    if (error.status === 404) return t("没有找到这位人物。", "Character not found.");
  }
  return t("暂时无法读取这一版的人物关系。", "Relationships unavailable for this edition.");
}

export function mountRelationView(container: HTMLElement, options: RelationViewOptions): () => void {
  const { api, entityId, query, updateQuery } = options;
  const depth = query.get("relation_depth") === "2" ? 2 : 1;
  const startInList = depth === 2 || query.get("relation_view") === "list";
  let position: Location = { center: entityId, type: "", mode: startInList ? "list" : "graph", depth, page: 0 };
  const trail: Location[] = [];
  const prior = options.views?.read("relations");
  if (prior && validPosition(prior.position, entityId) && Array.isArray(prior.trail)
    && prior.trail.length <= 32 && prior.trail.every(place => validPosition(place, entityId))) {
    position = { ...prior.position };
    trail.push(...prior.trail);
  }
  let data: CharacterRelations | undefined;
  let build = options.buildId;
  let request: AbortController | undefined;
  let display: AbortController | undefined;
  let renderer: RelationGraphController | undefined;
  let disposed = false;
  const message = element("p", "relation-message");
  message.setAttribute("role", "status");
  const root = element("section", "detail-section relation-explorer");
  root.dataset.sectionKind = "relations";
  root.setAttribute("aria-label", t("人物关系", "Character relationships"));
  container.replaceChildren(message, root);

  function cancelVisit() {
    request?.abort();
    root.removeAttribute("aria-busy");
    message.textContent = "";
  }

  const load = async (next: Location, move: "start" | "visit" | "back" | "depth") => {
    request?.abort();
    const pending = request = new AbortController();
    root.setAttribute("aria-busy", "true");
    message.textContent = t("正在读取人物关系…", "Reading relationships…");
    try {
      const result = await readRelations(api, next.center, next.depth, build, pending.signal);
      if (disposed || pending.signal.aborted) return;
      build = result.build;
      if (move === "visit") {
        trail.push(position);
        if (trail.length > 32) trail.shift();
      }
      if (move === "back") trail.pop();
      if (!result.edges.some(edge => edge.relationship_type === next.type)) next.type = "";
      const changes: Record<string, string | null> = {};
      if (position.depth !== next.depth) {
        changes.relation_depth = next.depth === 2 ? "2" : null;
        changes.relation_cursor = null;
      }
      if (position.mode !== next.mode) changes.relation_view = next.mode;
      position = next;
      data = result;
      if (Object.keys(changes).length) updateQuery(changes);
      message.textContent = "";
      render(move === "start" ? undefined : ".relation-center");
    } catch (error) {
      if (disposed || pending.signal.aborted) return;
      message.replaceChildren(errorMessage(error), button(t("重试", "Retry"), () => void load(next, move)));
    } finally {
      if (!pending.signal.aborted) root.removeAttribute("aria-busy");
    }
  };

  function recenter(center: string) {
    if (center !== position.center && data?.nodes.some(node => node.entity_id === center)) {
      void load({ center, depth: 1, mode: position.mode, type: "", page: 0 }, "visit");
    }
  }

  function setMode(mode: Location["mode"]) {
    if (mode === position.mode) return;
    const next: Location = { ...position, mode, page: 0, depth: mode === "graph" ? 1 : position.depth };
    if (next.depth !== position.depth) {
      void load(next, "depth");
      return;
    }
    cancelVisit();
    position = next;
    updateQuery({ relation_view: mode });
    render(".explorer-controls [aria-pressed=true]");
  }

  function header(all: CharacterRelations, shown: CharacterRelations) {
    const heading = element("div", "explorer-heading");
    const center = all.center.entity_id === entityId ? element("strong", undefined, personName(all.center))
      : personActions(all.center, entityId, position.center, recenter);
    center.classList.add("relation-center");
    center.tabIndex = -1;
    const controls = element("div", "explorer-controls");
    for (const mode of ["graph", "list"] as const) {
      const label = mode === "graph" ? t("人物星图", "Star map") : t("关系列表", "List");
      const control = button(label, () => setMode(mode));
      control.setAttribute("aria-pressed", String(mode === position.mode));
      control.classList.toggle("is-active", mode === position.mode);
      controls.append(control);
    }
    const previous = trail.at(-1);
    if (previous) {
      const back = button(t("← 上个中心", "← Previous center"), () => void load(previous, "back"));
      back.classList.add("relation-back");
      heading.append(back);
    }
    heading.append(center, controls);
    root.append(heading);
    const filters = element("div", "depth-controls");
    if (position.mode === "list") {
      for (const value of [1, 2] as const) {
        const label = value === 1 ? t("一跳关系", "1-hop") : t("扩展到二跳", "Expand to 2-hop");
        const control = button(label, () => {
          if (value !== position.depth) void load({ ...position, depth: value, type: "", page: 0 }, "depth");
        }, "button button--secondary");
        control.setAttribute("aria-pressed", String(position.depth === value));
        filters.append(control);
      }
    }
    const counts = new Map<string, number>();
    for (const edge of all.edges) counts.set(edge.relationship_type, (counts.get(edge.relationship_type) ?? 0) + 1);
    if (counts.size > 1) {
      const type = element("select", "relation-type");
      type.setAttribute("aria-label", t("关系类型", "Relationship type"));
      type.append(new Option(t("全部关系", "All relationships"), ""));
      for (const [key, n] of counts) type.append(new Option(`${relationName(key)} · ${n}`, key));
      type.value = position.type;
      type.onchange = () => {
        cancelVisit();
        position = { ...position, type: type.value, page: 0 };
        render(".relation-type");
      };
      filters.append(type);
    }
    const size = shown.edges.length;
    const summary = element("span", "relation-count", size
      ? t(`${size} 条人物关系`, size === 1 ? "1 relationship" : `${size} relationships`)
      : t("暂无可展示的审核关系", "No reviewed relationships available"));
    summary.setAttribute("role", "status");
    filters.append(summary);
    root.append(filters);
  }

  function listView(shown: CharacterRelations, signal: AbortSignal) {
    const { nodes, edges, pageSize } = shown;
    const people = new Map(nodes.map(node => [node.entity_id, node]));
    const list = element("div", "relation-list-view");
    list.dataset.view = "list";
    const related = element("nav", "relation-node-list");
    related.setAttribute("aria-label", t("相关人物", "Related characters"));
    const cards = element("div", "relation-card-list");
    const pages = Math.ceil(edges.length / pageSize);
    const page = Math.min(position.page, pages - 1);
    const slice = edges.slice(page * pageSize, (page + 1) * pageSize);
    const endpoints = new Set(slice.flatMap(edge => [edge.source_entity_id, edge.target_entity_id]));
    const thumbs = [];
    for (const node of nodes) {
      if (node.is_center || !endpoints.has(node.entity_id)) continue;
      const actions = personActions(node, entityId, position.center, recenter);
      related.append(actions);
      thumbs.push({ entityId: node.entity_id, host: actions.querySelector("a")!, label: personName(node) });
    }
    for (const edge of slice) cards.append(edgeCard(edge, people));
    list.append(related, cards);
    if (shown.edges.some(edge => edge.assertion_type === "plot_inference")) {
      list.append(element("p", "relation-note", t("剧情推断由线索归纳，展开依据可核对原文和推断理由。",
        "Lore inferences draw on clues. Expand evidence to check their sources and reasoning.")));
    }
    root.append(list);
    hydrateEntryThumbnails(thumbs, api, signal, shown.build);
    if (pages > 1) {
      const nav = element("div", "pagination relation-pagination");
      const go = (n: number) => {
        cancelVisit();
        position = { ...position, page: n };
        render(".relation-center");
      };
      const previous = button(t("上一页", "Previous"), () => go(page - 1));
      const next = button(t("查看下一页", "Next page"), () => go(page + 1));
      if (page > 0) nav.append(previous);
      nav.append(element("span", "muted", `${page + 1} / ${pages}`));
      if (page < pages - 1) nav.append(next);
      root.append(nav);
    }
  }

  function graphView(shown: CharacterRelations, signal: AbortSignal) {
    const people = new Map(shown.nodes.map(node => [node.entity_id, node]));
    const panel = element("div", "relation-graph-view");
    panel.dataset.view = "graph";
    const canvas = element("div", "relation-graph-canvas");
    canvas.tabIndex = 0;
    canvas.setAttribute("role", "group");
    canvas.setAttribute("aria-label", t("人物星图。方向键平移，加减键缩放，0 复位。下方有可选择的人物与关系。",
      "Star map. Arrow keys pan, plus and minus zoom, zero resets. Select characters and relationships below."));
    const rows = Math.ceil((shown.nodes.length - 1) / 2);
    canvas.style.setProperty("--relation-height", Math.max(320, rows * 80 + 88) + "px");
    const status = element("p", "muted relation-graph-status", t("正在准备人物星图…", "Preparing the star map…"));
    status.setAttribute("role", "status");
    const legend = element("p", "graph-legend", t("实线表示直接事实，虚线表示剧情推断，箭头表示关系方向。",
      "Solid lines show direct facts. Dashed lines show inferences. Arrows show direction."));
    const keys = element("div", "relation-graph-keys");
    keys.setAttribute("role", "group");
    keys.setAttribute("aria-label", t("选择图中人物或关系", "Select a character or relationship"));
    const inspector = element("div", "graph-selection", t("选择人物可以换中心或预览词条，选择关系可以查看依据。",
      "Select a character to recenter or preview their entry. Select a relationship to read the evidence."));
    inspector.tabIndex = -1;
    const select = ({ kind, id }: GraphSelection, focus = false) => {
      if (signal.aborted) return;
      const node = kind === "node" ? people.get(id) : undefined;
      const edge = kind === "edge" ? shown.edges.find(row => row.relationship_id === id) : undefined;
      if (!node && !edge) return;
      for (const key of keys.querySelectorAll("button")) {
        key.setAttribute("aria-pressed", String(key.dataset.graphKind === kind && key.dataset.graphId === id));
      }
      inspector.replaceChildren();
      if (node) {
        inspector.append(personActions(node, entityId, position.center, recenter));
        if (!node.is_center) {
          for (const row of shown.edges) {
            if (row.source_entity_id === id || row.target_entity_id === id) inspector.append(edgeCard(row, people));
          }
        }
      } else if (edge) {
        const other = edge.source_entity_id === position.center ? edge.target_entity_id : edge.source_entity_id;
        inspector.append(element("span", "relation-selection-title", t("已选择关系", "Selected relationship")),
          personActions(people.get(other)!, entityId, position.center, recenter), edgeCard(edge, people));
      }
      if (focus) inspector.focus();
    };
    function addKey(selection: GraphSelection, label: string, cls: string) {
      const key = button(label, () => {
        renderer?.select(selection);
        select(selection, true);
      }, "graph-key " + cls);
      key.dataset.graphKind = selection.kind;
      key.dataset.graphId = selection.id;
      key.setAttribute("aria-pressed", "false");
      key.onkeydown = event => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        key.click();
      };
      keys.append(key);
    }
    for (const node of shown.nodes) addKey({ kind: "node", id: node.entity_id }, personName(node), "graph-key--node");
    for (const edge of shown.edges) {
      const text = [direction(edge, people), relationName(edge.relationship_type), assertion(edge)].join(" · ");
      addKey({ kind: "edge", id: edge.relationship_id }, text, "graph-key--" + edge.assertion_type);
    }
    panel.append(status, canvas, legend, inspector, keys);
    root.append(panel);
    const disclosure = root.closest("details");
    let started = false;
    const fallback = () => {
      if (signal.aborted) return;
      position = { ...position, mode: "list" };
      updateQuery({ relation_view: "list" });
      render();
      message.textContent = t("星图暂时无法显示，仍可查看关系列表。", "Star map unavailable. Relationships are listed below.");
    };
    const start = () => {
      if (signal.aborted || started || (disclosure && !disclosure.open)) return;
      started = true;
      try {
        renderer = createRelationGraph(canvas, shown, selection => select(selection), fallback);
        status.textContent = t("关系图已就绪。", "Star map ready.");
        status.classList.add("visually-hidden");
      } catch {
        fallback();
      }
    };
    disclosure?.addEventListener("toggle", start, { signal });
    start();
  }

  function render(focus?: string) {
    if (!data || disposed) return;
    display?.abort();
    renderer?.destroy();
    renderer = undefined;
    display = new AbortController();
    const shown = filterRelations(data, position.type);
    options.views?.write("relations", { position, trail });
    root.replaceChildren();
    header(data, shown);
    if (shown.edges.length) {
      if (position.mode === "graph") graphView(shown, display.signal);
      else listView(shown, display.signal);
    }
    if (focus) root.querySelector<HTMLElement>(focus)?.focus({ preventScroll: true });
  }

  void load(position, "start");
  return () => {
    disposed = true;
    request?.abort();
    display?.abort();
    renderer?.destroy();
  };
}
