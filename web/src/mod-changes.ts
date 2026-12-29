import type { ApiClient } from "./api/client";
import { button, element as el, textLink } from "./dom";
import { datasetDisplayLabel, ENTRY_TYPE_LABELS_ZH, t } from "./i18n";
import { mechanicsDirectory } from "./mod-mechanics";
import { entryHash } from "./router";
import { playerName, playerText } from "./search/player-display";
import "./mod-changes.css";

const labels = {
  all: "全部改动", added: "新增词条", modified: "修改词条", skill: "战技", scaling: "能力补正",
  requirement: "能力需求", attack: "攻击", defense: "防御", cost: "消耗", passive: "被动效果", description: "说明",
};
const size = 24;
const directory = "#/mod-changes";
type Kind = keyof typeof labels;
type Counts = Record<string, number>;
type Change = {
  entity_id: string; name_zh: string; entity_type: string;
  original_name?: string | null; original_id?: string | null;
  status: "added" | "modified"; has_fields: boolean; kinds: Kind[]; labels: string[];
  examples?: { label: string; before: string; after: string }[];
};
interface Filters {
  kind: Kind; entity_type: string; q: string; offset: number;
}
interface Totals extends Filters {
  entity_types: string[]; entity_type_counts: Counts; kind_counts: Counts; total: number; limit: number;
}
export interface ModChanges extends Partial<Totals> {
  dataset_id: string; build_id: string; kinds: Kind[]; items: Change[]; next_offset: number | null;
  original_id?: string | null;
}

function readFilters(query: URLSearchParams): Filters {
  const kind = query.get("kind") ?? "all";
  const type = query.get("entity_type") ?? "all";
  const offset = Number(query.get("offset"));
  return {
    kind: Object.hasOwn(labels, kind) ? kind as Kind : "all",
    entity_type: Object.hasOwn(ENTRY_TYPE_LABELS_ZH, type) ? type : "all",
    q: (query.get("q") ?? "").trim().slice(0, 64),
    offset: Number.isSafeInteger(offset) && offset > 0 && offset <= 100000 ? offset - offset % size : 0,
  };
}

function params(filters: Filters) {
  const result = new URLSearchParams();
  if (filters.kind !== "all") result.set("kind", filters.kind);
  if (filters.entity_type !== "all") result.set("entity_type", filters.entity_type);
  if (filters.q) result.set("q", filters.q);
  if (filters.offset) result.set("offset", String(filters.offset));
  return result;
}

function address(filters: Filters) {
  const search = params(filters);
  return directory + (search.size ? "?" + search : "");
}

function checkedTotals(data: ModChanges, filters: Filters): Totals | undefined {
  const { kind, entity_type, q, offset } = filters;
  if (!data.kinds.includes(kind) || data.items.some(item =>
    !item.entity_id || !playerName(item.name_zh) || !Object.hasOwn(ENTRY_TYPE_LABELS_ZH, item.entity_type)
    || (kind !== "all" && !item.kinds.includes(kind))
    || (entity_type !== "all" && item.entity_type !== entity_type))) throw new Error();
  // Earlier local readers return labels and a single next-page cursor.
  if (data.total === undefined && data.entity_types === undefined && entity_type === "all") return;
  const { total, entity_types, entity_type_counts, kind_counts } = data;
  if (!entity_types || !entity_type_counts || !kind_counts || total === undefined || !Number.isSafeInteger(total)
    || total < 0 || data.limit !== size || data.offset !== offset || data.q !== q
    || data.entity_type !== entity_type || data.kind !== kind || kind_counts[kind] !== total
    || entity_type_counts[entity_type] !== total || (entity_type !== "all" && !entity_types.includes(entity_type))
    || data.items.length !== Math.max(0, Math.min(size, total - offset))
    || data.next_offset !== (offset + size < total ? offset + size : null)) throw new Error();
  return { ...filters, total, limit: size, entity_types, entity_type_counts, kind_counts };
}

function selector(label: string, values: string[], titles: Record<string, string>, selected: string, counts?: Counts) {
  const control = el("select");
  control.setAttribute("aria-label", label);
  for (const value of values) {
    if (!Object.hasOwn(titles, value)) continue;
    const count = counts?.[value];
    const option = value !== selected && count !== undefined && Number.isSafeInteger(count) && count >= 0
      ? titles[value] + " · " + count : titles[value];
    control.append(new Option(option, value, false, value === selected));
  }
  return control;
}

function controls(data: ModChanges, filters: Filters, totals?: Totals) {
  const form = el("form");
  form.setAttribute("role", "search");
  const kind = selector("改动类型", data.kinds, labels, filters.kind, totals?.kind_counts);
  const type = totals && selector(
    "词条类型", ["all", ...Object.keys(ENTRY_TYPE_LABELS_ZH).filter(key => totals.entity_types.includes(key))],
    { all: "全部类型", ...ENTRY_TYPE_LABELS_ZH }, filters.entity_type, totals.entity_type_counts,
  );
  const name = el("input");
  name.type = "search";
  name.maxLength = 64;
  name.placeholder = totals ? "搜 Mod 或原版词条名" : "搜词条名";
  name.setAttribute("aria-label", name.placeholder);
  name.value = filters.q;
  const go = () => {
    location.hash = address({ kind: kind.value as Kind, entity_type: type?.value ?? "all", q: name.value.trim(), offset: 0 });
  };
  const submit = button("查找", undefined, "button button--primary");
  submit.type = "submit";
  form.onsubmit = event => { event.preventDefault(); go(); };
  kind.onchange = go;
  name.addEventListener("search", () => { if (!name.value && filters.q) go(); });
  if (type) {
    type.onchange = go;
    form.append(type);
  }
  form.append(kind, name, submit);
  return form;
}

function example(label: string, before: string, after: string, arrow = "→") {
  const line = el("span", "mod-changes__example");
  line.append(el("span", "", label), el("span", "", before), el("span", "", arrow), el("span", "", after));
  return line;
}

function row(item: Change, kind: Kind) {
  let href = entryHash(item.entity_id);
  if (item.has_fields) {
    href += "?anchor=section-dataset-diff";
    if (kind !== "all" && kind !== "added" && kind !== "modified") href += "&diff_kind=" + kind;
  } else if (item.entity_type === "mechanic") href += "?anchor=section-mechanic";
  const link = textLink(href, "", "mod-changes__row");
  const entry = el("span", "mod-changes__entry");
  const name = playerName(item.name_zh);
  entry.append(el("strong", "", name), el("small", "muted", ENTRY_TYPE_LABELS_ZH[item.entity_type]));
  const original = playerName(item.original_name);
  if (original && original !== name) entry.append(el("small", "muted", "原版参考 · " + original));
  const fields = el("span", "mod-changes__fields");
  for (const value of item.has_fields ? item.examples ?? [] : []) {
    const label = playerText(value.label);
    const before = playerText(value.before);
    const after = playerText(value.after);
    if (label && before && after) fields.append(example(label, before, after));
  }
  if (!fields.childElementCount) fields.textContent = item.labels.map(playerText).filter(Boolean).join("、") || labels[item.status];
  link.append(entry, fields);
  return link;
}

function pages(filters: Filters, next: number | null, total?: number) {
  const { offset } = filters;
  const nav = el("nav");
  nav.setAttribute("aria-label", "改动翻页");
  const toPage = (start: number) => address({ ...filters, offset: start });
  if (total !== undefined && offset > 0 && offset >= total) {
    nav.append(textLink(toPage(0), "回到第一页"));
    return nav;
  }
  if (offset > 0) nav.append(textLink(toPage(offset - size), "上一页"));
  if (offset > 0 || next != null) {
    if (total !== undefined) {
      const choose = el("select");
      choose.setAttribute("aria-label", "选择页码");
      const count = Math.ceil(total / size);
      for (let i = 0; i < count; i++) {
        choose.append(new Option((i + 1) + " / " + count + " 页", String(i * size), false, offset === i * size));
      }
      choose.onchange = () => { location.hash = toPage(Number(choose.value)); };
      nav.append(choose);
    } else nav.append(el("span", "muted", "第 " + (1 + offset / size) + " 页"));
  }
  if (next != null && next > offset) nav.append(textLink(toPage(next), "下一页"));
  return nav;
}

export function mountChanges(host: HTMLElement, api: ApiClient, build: unknown, query: URLSearchParams, ids: string[] = [api.datasetId]) {
  const owner = api.datasetId;
  const stop = new AbortController();
  const source = location.href;
  const filters = readFilters(query);
  const request = params(filters);
  const page = el("div", "mod-list mod-changes");
  const reading = el("div");
  reading.append(textLink("#/home", t("返回首页", "Home")));
  const heading = el("header");
  const status = el("span", "muted", "正在查找改动…");
  status.setAttribute("role", "status");
  heading.append(el("h1", "page-title", datasetDisplayLabel(owner) + " · 浏览改动"), status);
  if (filters.q || filters.kind !== "all" || filters.entity_type !== "all") reading.append(textLink(directory, "清除筛选"));
  heading.append(reading);
  page.append(heading);
  host.replaceChildren(page);
  request.set("limit", String(size));
  const active = () => !stop.signal.aborted && api.datasetId === owner && source === location.href;
  async function load() {
    status.textContent = "正在查找改动…";
    try {
      const local = api.localReader?.();
      if (!local || local.datasetId !== owner || (owner !== "convergence" && owner !== "the-hollow-throne") || !build) throw new Error();
      const data = await local.modChanges(request, stop.signal);
      if (!active()) return;
      if (data.dataset_id !== owner || data.build_id !== build) throw new Error();
      const totals = checkedTotals(data, filters);
      const list = el("ul");
      const spot = history.state?.changeRow;
      let target: HTMLAnchorElement | undefined;
      for (const item of data.items) {
        const li = el("li");
        const link = row(item, filters.kind);
        link.onclick = event => {
          if (!active() || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          const changeRow = { source, owner, build, id: item.entity_id, top: link.getBoundingClientRect().top };
          history.replaceState({ ...history.state, changeRow }, "");
        };
        if (spot?.source === source && spot.owner === owner && spot.build === build && spot.id === item.entity_id) target = link;
        li.append(link);
        list.append(li);
      }
      const columns = el("div", "mod-changes__columns");
      if (list.querySelector(".mod-changes__example")) {
        columns.append(el("span", "", "词条"), example("改动项", "改动前", "改动后", ""));
      }
      const paging = pages(filters, data.next_offset, totals?.total);
      page.append(controls(data, filters, totals), columns, list, paging);
      reading.prepend(textLink(mechanicsDirectory(owner, ids), t("本库机制", "Library mechanics")));
      status.textContent = !data.items.length ? totals?.total ? "本页没有改动。" : "未找到相关改动。"
        : totals ? "共 " + totals.total + " 条" : "";
      if (spot) {
        const state = { ...history.state };
        delete state.changeRow;
        history.replaceState(state, "");
      }
      if (target?.offsetHeight && Number.isFinite(spot.top)
        && (document.activeElement === document.body || document.activeElement?.id === "main-content")) {
        target.focus({ preventScroll: true });
        window.scrollBy?.({ top: target.getBoundingClientRect().top - spot.top, behavior: "instant" });
      }
    } catch {
      if (active()) status.replaceChildren("暂时无法查看改动。", button("重试", load, "text-link"));
    }
  }
  void load();
  return () => stop.abort();
}
