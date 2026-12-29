import { ApiClientError, type ApiClient } from "../api/client";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { t } from "../i18n";
import type { PanelHistory } from "../entry-reading";
import { relationRecord } from "../router";
import { aliasKey } from "./entry-controls";
import { assertion, button, direction, edgeCard, element, personActions, personName, type People } from "./relation-cards";
import { filterRelations, readRelations, relationName, type CharacterRelations } from "./relation-data";
import { createRelationGraph, type GraphSelection, type RelationGraphController } from "./relation-graph";
import { pathPeople, relationPath, relationPaths, type RelationPaths } from "./relation-path";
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
  name?: string;
  namePage?: number;
  linked?: string;
  choice?: GraphSelection;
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
    && (value.name === undefined || (typeof value.name === "string" && value.name.length <= 100))
    && (value.namePage === undefined || (Number.isSafeInteger(value.namePage) && value.namePage >= 0))
    && (value.mode === "list" || value.mode === "graph") && (value.depth === 1 || value.depth === 2)
    && Number.isSafeInteger(value.page) && value.page >= 0;
}

function linkedRelationship(query: URLSearchParams, entityId: string, data: CharacterRelations) {
  const record = relationRecord(query);
  if (!record || record.build !== data.build || data.center.entity_id !== entityId) return;
  // readRelations already verifies unique IDs, complete pages, paths and reviewed endpoints.
  const edge = data.edges.find(row => row.relationship_id === record.id);
  if (!edge || edge.depth !== 1 || edge.assertion_type !== "direct_fact" || edge.certainty !== "confirmed"
    || !edge.source_refs.some(ref => typeof ref.source_id === "string" && ref.source_id.trim())
    || !edge.evidence.some(item => typeof item.document_id === "string" && item.document_id.trim())) return;
  const endpoints = [edge.source_entity_id, edge.target_entity_id];
  if (endpoints.includes(entityId) && data.nodes.some(node => node.distance === 1 && endpoints.includes(node.entity_id))) {
    return edge.relationship_id;
  }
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
  const owner = api.datasetId;
  const depth = query.get("relation_depth") === "2" ? 2 : 1;
  const startInList = query.get("relation_view") === "list" || (depth === 2 && query.get("relation_view") !== "graph");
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
  let hasPaths = false;
  let disposed = false;
  const message = element("p", "relation-message");
  message.setAttribute("role", "status");
  const root = element("section", "detail-section relation-explorer");
  const results = element("div");
  root.dataset.sectionKind = "relations";
  root.setAttribute("aria-label", t("人物关系", "Character relationships"));
  container.replaceChildren(message, root);

  const active = () => !disposed && api.datasetId === owner;
  const save = () => options.views?.write("relations", { position, trail });

  function cancelVisit() {
    request?.abort();
    root.removeAttribute("aria-busy");
    message.textContent = "";
  }

  const load = async (next: Location, move: "start" | "visit" | "back" | "depth") => {
    if (!active()) return;
    const origin = document.activeElement;
    request?.abort();
    const pending = request = new AbortController();
    root.setAttribute("aria-busy", "true");
    message.textContent = t("正在读取人物关系…", "Reading relationships…");
    try {
      const result = await readRelations(api, next.center, next.depth, build, pending.signal);
      if (!active() || pending.signal.aborted) return;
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
      if (position.mode !== next.mode || (next.mode === "graph" && next.depth === 2 && position.depth !== 2)) {
        changes.relation_view = next.mode;
      }
      // A fresh visit may follow the URL. Every return must revalidate the same saved fact.
      const fresh = move === "start" && !prior;
      const linked = !next.choice && !next.type && (fresh || next.linked)
        ? linkedRelationship(query, entityId, result) : undefined;
      position = { ...next, linked: fresh || next.linked === linked ? linked : undefined };
      data = result;
      if (Object.keys(changes).length) updateQuery(changes);
      message.textContent = "";
      render(move !== "start" && document.activeElement === origin ? ".relation-center" : undefined);
    } catch (error) {
      if (!active() || pending.signal.aborted) return;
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
    if (!active() || mode === position.mode) return;
    const next: Location = { ...position, mode, depth: mode === "graph" && !hasPaths ? 1 : position.depth };
    if (next.depth !== position.depth) {
      void load(next, "depth");
      return;
    }
    cancelVisit();
    position = next;
    updateQuery({ relation_view: mode });
    render(".explorer-controls [aria-pressed=true]");
  }

  function header(all: CharacterRelations) {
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
    if (position.mode === "list" || position.depth === 2 || all.edges.length) {
      for (const value of [1, 2] as const) {
        if (position.mode === "graph" && value === position.depth) continue;
        const label = value === 1 ? t("一跳关系", "1-hop") : t("扩展到二跳", "Expand to 2-hop");
        const control = button(label, () => {
          if (value !== position.depth) void load({
            ...position, depth: value, page: 0, namePage: 0, choice: undefined,
          }, "depth");
        }, "button button--secondary");
        if (position.mode === "list") control.setAttribute("aria-pressed", String(position.depth === value));
        filters.append(control);
      }
    }
    const types = new Set(all.edges.map(edge => edge.relationship_type));
    if (types.size > 1) {
      const type = element("select", "relation-type");
      type.setAttribute("aria-label", t("关系类型", "Relationship type"));
      type.append(new Option(t("全部关系", "All relationships"), ""));
      for (const key of types) type.append(new Option(relationName(key), key));
      type.value = position.type;
      type.onchange = () => {
        cancelVisit();
        position = { ...position, type: type.value, page: 0, namePage: 0, linked: undefined, choice: undefined };
        render(".relation-type");
      };
      filters.append(type);
    }
    if (all.nodes.length > 5 || all.edges.length > 12 || position.name) {
      const input = element("input", "relation-name");
      input.type = "search";
      input.maxLength = 100;
      input.placeholder = t("查找相关人物", "Find related characters");
      input.setAttribute("aria-label", input.placeholder);
      input.value = position.name ?? "";
      const clear = button(t("清空", "Clear"), () => {
        input.value = "";
        input.focus({ preventScroll: true });
        apply();
      });
      clear.hidden = !input.value;
      const apply = () => {
        if (!active() || !root.contains(input)) return;
        clear.hidden = !input.value;
        const name = aliasKey(input.value) ? input.value : "";
        if (name === (position.name ?? "")) return;
        cancelVisit();
        position = { ...position, name, namePage: 0 };
        render(undefined, true);
      };
      input.oninput = event => { if (!(event as InputEvent).isComposing) apply(); };
      input.addEventListener("compositionstart", cancelVisit);
      input.addEventListener("compositionend", apply);
      input.onkeydown = event => {
        if (event.key === "Enter" && !event.isComposing && position.name) {
          event.preventDefault();
          results.querySelector<HTMLElement>(".relation-evidence summary, [data-graph-kind=edge]")?.focus();
        }
      };
      filters.append(input, clear);
    }
    if (filters.childElementCount) root.append(filters);
  }

  function listView(shown: CharacterRelations, people: People, paths: RelationPaths, signal: AbortSignal) {
    const { nodes, edges, pageSize } = shown;
    const list = element("div", "relation-list-view");
    list.dataset.view = "list";
    const related = element("nav", "relation-node-list");
    related.setAttribute("aria-label", t("相关人物", "Related characters"));
    const cards = element("div", "relation-card-list");
    const pages = Math.ceil(edges.length / pageSize);
    const match = edges.find(edge => edge.relationship_id === position.linked);
    const ordered = match ? [match, ...edges.filter(edge => edge !== match)] : edges;
    let page = Math.min(position.name ? position.namePage ?? 0 : position.page, pages - 1);
    const chosen = position.choice?.kind === "node" && paths.has(position.choice.id) ? position.choice.id : undefined;
    if (chosen) {
      const onPath = (edge: CharacterRelations["edges"][number]) => edge.path[2] === chosen;
      if (!ordered.slice(page * pageSize, (page + 1) * pageSize).some(onPath)) {
        page = Math.floor(ordered.findIndex(onPath) / pageSize);
      }
    }
    const slice = ordered.slice(page * pageSize, (page + 1) * pageSize);
    const endpoints = new Set(slice.flatMap(edge => [edge.source_entity_id, edge.target_entity_id]));
    const inspector = element("div", "relation-list-inspector");
    const controls = new Map<string, HTMLButtonElement>();
    const showPath = (id?: string) => {
      inspector.replaceChildren();
      const routes = id && paths.get(id);
      if (id && routes) {
        const promoted = list.querySelector<HTMLElement>(".relation-card--target");
        if (promoted) {
          promoted.classList.remove("relation-card--target");
          promoted.removeAttribute("aria-current");
          cards.prepend(promoted);
        }
        inspector.append(relationPath(people.get(id)!, routes, people));
      }
      for (const [person, control] of controls) {
        const open = person === id;
        const label = open ? t("收起路径", "Hide path") : t("看路径", "Show path");
        control.textContent = label;
        control.setAttribute("aria-label", label + " · " + personName(people.get(person)!));
        control.setAttribute("aria-expanded", String(open));
      }
      if (routes) cards.replaceWith(inspector);
      else inspector.replaceWith(cards);
    };
    const thumbs = nodes.filter(node => !node.is_center && endpoints.has(node.entity_id)).map(candidate => {
      const node = people.get(candidate.entity_id)!;
      const actions = personActions(node, entityId, position.center, recenter);
      if (paths.has(node.entity_id)) {
        const control = button(t("看路径", "Show path"), () => {
          if (!active() || signal.aborted) return;
          cancelVisit();
          const id = control.getAttribute("aria-expanded") === "true" ? undefined : node.entity_id;
          position = { ...position, linked: undefined, choice: id ? { kind: "node", id } : undefined,
            [position.name ? "namePage" : "page"]: page };
          save();
          showPath(id);
          inspector.querySelector<HTMLElement>(".relation-path")?.focus();
        });
        control.classList.add("relation-path-toggle");
        controls.set(node.entity_id, control);
        actions.append(control);
      }
      related.append(actions);
      return { entityId: node.entity_id, host: actions.querySelector("a")!, label: personName(node) };
    });
    for (const edge of slice) {
      const card = edgeCard(edge, people);
      if (edge === match) {
        card.classList.add("relation-card--target");
        card.setAttribute("aria-current", "true");
        list.append(card);
      } else cards.append(card);
    }
    if (position.depth === 2 && (position.name || position.type) && nodes.some(node =>
      node.distance === 2 && endpoints.has(node.entity_id) && !paths.has(node.entity_id))) {
      cards.prepend(element("p", "muted relation-path-missing", t(
        "当前筛选下部分人物缺少完整路径，只列可见关系。",
        "Some paths have only one visible step. Adjust the filters to look for both steps.")));
    }
    list.append(related, cards);
    showPath(chosen);
    results.append(list);
    const hydrate = () => {
      if (active() && !signal.aborted) hydrateEntryThumbnails(thumbs, api, signal, shown.build);
    };
    if (position.name) setTimeout(hydrate, 200);
    else hydrate();
    if (pages > 1) {
      const nav = element("div", "pagination relation-pagination");
      const go = (n: number) => {
        cancelVisit();
        position = { ...position, [position.name ? "namePage" : "page"]: n, choice: undefined };
        render(".relation-center");
      };
      const previous = button(t("上一页", "Previous"), () => go(page - 1));
      const next = button(t("查看下一页", "Next page"), () => go(page + 1));
      if (page > 0) nav.append(previous);
      nav.append(element("span", "muted", `${page + 1} / ${pages}`));
      if (page < pages - 1) nav.append(next);
      results.append(nav);
    }
  }

  function graphView(shown: CharacterRelations, people: People, paths: RelationPaths, signal: AbortSignal) {
    // The star renderer draws every arm from the center. Second-hop edges belong only in the inspector.
    const star = filterRelations({ ...shown, nodes: [...people.values()], edges: shown.edges.filter(edge =>
      edge.depth === 1 && [edge.source_entity_id, edge.target_entity_id].includes(position.center)) }, "");
    if (!star.edges.length) {
      results.append(element("p", "muted", t("当前筛选未保留完整路径，可切换到关系列表查看单段依据。",
        "No complete paths match these filters. Open the list to inspect individual relationships.")));
      return;
    }
    const panel = element("div", "relation-graph-view");
    panel.dataset.view = "graph";
    const canvas = element("div", "relation-graph-canvas");
    canvas.tabIndex = 0;
    canvas.setAttribute("role", "group");
    canvas.setAttribute("aria-label", t("人物星图。方向键平移，加减键缩放，0 复位。下方有可选择的人物与关系。",
      "Star map. Arrow keys pan, plus and minus zoom, zero resets. Select characters and relationships below."));
    const rows = Math.ceil((star.nodes.length - 1) / 2);
    canvas.style.setProperty("--relation-height", Math.max(320, rows * 80 + 88) + "px");
    const status = element("p", "muted relation-graph-status", t("正在准备人物星图…", "Preparing the star map…"));
    status.setAttribute("role", "status");
    const legend = element("p", "graph-legend", t("实线表示直接事实，虚线表示剧情推断，箭头表示关系方向。",
      "Solid lines show direct facts. Dashed lines show inferences. Arrows show direction."));
    const keys = element("div", "relation-graph-keys");
    keys.setAttribute("role", "group");
    keys.setAttribute("aria-label", t("选择图中人物或关系", "Select a character or relationship"));
    const inspector = element("div", "graph-selection", t("选人物预览或换中心，选关系查看依据。",
      "Select a character to recenter or preview their entry. Select a relationship to read the evidence."));
    inspector.tabIndex = -1;
    const select = ({ kind, id }: GraphSelection, source: "initial" | "pointer" | "key") => {
      if (!active() || signal.aborted) return;
      const node = kind === "node" ? people.get(id) : undefined;
      const edge = kind === "edge" ? star.edges.find(row => row.relationship_id === id) : undefined;
      const routes = paths.get(id);
      if (node && !routes && !star.nodes.some(person => person.entity_id === id)) return;
      if (!node && !edge) return;
      if (source !== "initial") {
        cancelVisit();
        if (kind !== "edge" || position.linked !== id) {
          position = { ...position, linked: undefined, choice: { kind, id } };
          save();
        }
      }
      const linked = kind === "edge" && position.linked === id;
      if (source !== "pointer") renderer?.select({ kind, id });
      for (const key of keys.querySelectorAll("button")) {
        key.setAttribute("aria-pressed", String(key.dataset.graphKind === kind && key.dataset.graphId === id));
      }
      inspector.replaceChildren();
      inspector.classList.toggle("graph-selection--target", Boolean(linked));
      if (linked || position.name) panel.prepend(inspector);
      else if (panel.firstElementChild === inspector) legend.after(inspector);
      if (node) {
        inspector.append(personActions(node, entityId, position.center, recenter));
        if (routes) inspector.append(relationPath(node, routes, people));
        else if (!node.is_center) {
          for (const row of star.edges) {
            if (row.source_entity_id === id || row.target_entity_id === id) inspector.append(edgeCard(row, people));
          }
        }
      } else if (edge) {
        const other = edge.source_entity_id === position.center ? edge.target_entity_id : edge.source_entity_id;
        const actions = personActions(people.get(other)!, entityId, position.center, recenter);
        const card = edgeCard(edge, people);
        inspector.append(element("span", "relation-selection-title", t("已选择关系", "Selected relationship")),
          ...(linked ? [card, actions] : [actions, card]));
      }
      if (source === "key") inspector.focus();
    };
    function addKey(selection: GraphSelection, label: string, cls: string, host = keys) {
      const key = button(label, () => select(selection, "key"), "graph-key " + cls);
      key.dataset.graphKind = selection.kind;
      key.dataset.graphId = selection.id;
      key.setAttribute("aria-pressed", "false");
      key.onkeydown = event => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        key.click();
      };
      host.append(key);
    }
    for (const node of star.nodes) addKey({ kind: "node", id: node.entity_id }, personName(node), "graph-key--node");
    for (const edge of star.edges) {
      const text = [direction(edge, people), relationName(edge.relationship_type), assertion(edge)].join(" · ");
      addKey({ kind: "edge", id: edge.relationship_id }, text, "graph-key--" + edge.assertion_type);
    }
    if (paths.size) {
      const indirect = element("div", "relation-path-keys");
      indirect.append(element("strong", undefined, t("二跳人物", "Two hops away")));
      for (const id of paths.keys()) {
        addKey({ kind: "node", id }, personName(people.get(id)!), "graph-key--node", indirect);
      }
      keys.prepend(indirect);
      legend.append(t(" 星图只画一跳关系，选择下方二跳人物查看路径。", " Only direct neighbors appear on the map. Select a two-hop character below to see the path."));
    }
    panel.append(status, canvas, legend, inspector, keys);
    results.append(panel);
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
        renderer = createRelationGraph(canvas, star, selection => select(selection, "pointer"), fallback);
        const initial = position.linked ? { kind: "edge" as const, id: position.linked } : position.choice;
        if (initial && !(position.name && initial.id === position.center)) select(initial, "initial");
        if (position.name && star.nodes.length === 2 && !paths.size && !inspector.childElementCount) {
          select({ kind: "node", id: star.nodes.find(node => !node.is_center)!.entity_id }, "initial");
        }
        status.textContent = t("关系图已就绪。", "Star map ready.");
        status.classList.add("visually-hidden");
      } catch {
        fallback();
      }
    };
    disclosure?.addEventListener("toggle", start, { signal });
    start();
  }

  function render(focus?: string, typing = false) {
    if (!data || !active()) return;
    display?.abort();
    renderer?.destroy();
    renderer = undefined;
    display = new AbortController();
    const name = aliasKey(position.name);
    let subset = data;
    if (name) {
      const ids = new Set(data.nodes.filter(node => !node.is_center &&
        [node.name_zh, node.name_en].some(text => aliasKey(text).includes(name))).map(node => node.entity_id));
      subset = { ...data, edges: data.edges.filter(edge => ids.has(edge.source_entity_id) || ids.has(edge.target_entity_id)) };
    }
    const shown = filterRelations(subset, position.type);
    const people = pathPeople(shown.nodes);
    const paths: RelationPaths = position.depth === 2 ? relationPaths(shown, people) : new Map();
    hasPaths = paths.size > 0;
    save();
    results.replaceChildren();
    if (!typing) {
      root.replaceChildren();
      header(data);
      root.append(results);
    }
    if (shown.edges.length) {
      if (position.mode === "graph") graphView(shown, people, paths, display.signal);
      else listView(shown, people, paths, display.signal);
    } else {
      const empty = element("p", "muted", name ? t("当前范围内没有匹配的人物", "No matching characters")
        : t("暂无可展示的审核关系", "No reviewed relationships available"));
      empty.setAttribute("role", "status");
      results.append(empty);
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
