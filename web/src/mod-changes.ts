import type { ApiClient } from "./api/client";
import { button, element as el, textLink } from "./dom";
import { datasetDisplayLabel, ENTRY_TYPE_LABELS_ZH, t } from "./i18n";
import { modList, modOptions, modPageSelect } from "./mod-list";
import { mechanicsDirectory } from "./mod-mechanics";
import { entryHash } from "./router";
import { onSearchInput } from "./search/interaction";
import { playerName, playerText } from "./search/player-display";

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
    q: (query.get("q") ?? "").trim().replace(/\s+/g, " ").slice(0, 64),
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

function controls(filters: Filters, change: (values: Filters) => void) {
  const form = el("form");
  form.setAttribute("role", "search");
  const kind = el("select");
  const type = el("select");
  kind.ariaLabel = "改动类型";
  type.ariaLabel = "词条类型";
  const types = { all: "全部类型", ...ENTRY_TYPE_LABELS_ZH };
  modOptions(kind, Object.keys(labels), labels, filters.kind);
  modOptions(type, Object.keys(types), types, filters.entity_type);
  type.disabled = kind.disabled = true;
  const name = el("input");
  name.type = "search";
  name.maxLength = 64;
  name.placeholder = name.ariaLabel = "原版或 Mod 名称";
  name.value = filters.q;
  const go = () => change({
    kind: kind.value as Kind, entity_type: type.value, q: name.value.trim().replace(/\s+/g, " "), offset: 0,
  });
  const submit = button("查找", undefined, "button button--primary");
  submit.type = "submit";
  form.onsubmit = event => { event.preventDefault(); go(); };
  kind.onchange = type.onchange = go;
  onSearchInput(name, () => { if (!name.value && filters.q) go(); });
  form.append(type, kind, name, submit);
  const reset = button("清除筛选", () => {
    name.value = "";
    name.focus();
    change(readFilters(new URLSearchParams()));
  }, "text-link");
  return {
    form, reset, name,
    start(next: Filters) {
      filters = next;
      type.value = filters.entity_type;
      kind.value = filters.kind;
    },
    update(data: ModChanges, filtered: boolean, totals?: Totals) {
      type.disabled = kind.disabled = false;
      modOptions(kind, data.kinds, labels, filters.kind, filtered ? totals?.kind_counts : undefined);
      if (totals) {
        const keys = Object.keys(ENTRY_TYPE_LABELS_ZH).filter(key => totals.entity_types.includes(key));
        modOptions(type, ["all", ...keys], types, filters.entity_type, filtered ? totals.entity_type_counts : undefined);
      } else {
        type.remove();
        name.placeholder = name.ariaLabel = "搜词条名";
      }
    },
  };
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

function pages(filters: Filters, go: (filters: Filters) => void, next: number | null, total?: number) {
  const { offset } = filters;
  const nav = el("nav");
  nav.setAttribute("aria-label", "改动翻页");
  const toPage = (start: number, label: string) => {
    const target = { ...filters, offset: start };
    const link = textLink(address(target), label);
    link.onclick = event => {
      if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      go(target);
    };
    nav.append(link);
  };
  if (total !== undefined && offset > 0 && offset >= total) {
    toPage(0, "回到第一页");
    return nav;
  }
  if (offset > 0) toPage(offset - size, "上一页");
  if (offset > 0 || next != null) {
    if (total !== undefined) {
      nav.append(modPageSelect(Math.ceil(total / size), offset, value => go({ ...filters, offset: value }), size));
    } else nav.append(el("span", "muted", "第 " + (1 + offset / size) + " 页"));
  }
  if (next != null && next > offset) toPage(next, "下一页");
  return nav;
}

export function mountChanges(
  host: HTMLElement, api: ApiClient, build: unknown, query: URLSearchParams, ids: string[], push: (hash: string) => void,
) {
  const owner = api.datasetId;
  let pending: AbortController | undefined;
  const initial = readFilters(query);
  const page = modList("mod-changes", datasetDisplayLabel(owner).replace(/ Mod$/, "") + "改动");
  page.reading.prepend(textLink(mechanicsDirectory(owner, ids), t("本库机制", "Library mechanics")));
  const navigate = (next: Filters, jump = false) => {
    const hash = address(next);
    if (hash !== location.hash) push(hash);
    void load(next, jump);
  };
  const fields = controls(initial, navigate);
  page.root.append(fields.form, page.results);
  host.replaceChildren(page.root);
  async function load(filters: Filters, jump = false) {
    pending?.abort();
    const { signal } = pending = new AbortController();
    const source = location.href;
    const active = () => !signal.aborted && api.datasetId === owner && source === location.href;
    const request = params(filters);
    request.set("limit", String(size));
    const filtered = !!filters.q || filters.kind !== "all" || filters.entity_type !== "all";
    if (filtered) page.reading.append(fields.reset);
    else fields.reset.remove();
    fields.start(filters);
    page.loading(jump);
    try {
      const local = api.localReader?.();
      if (!local || local.datasetId !== owner || (owner !== "convergence" && owner !== "the-hollow-throne") || !build) throw new Error();
      const data = await local.modChanges(request, signal);
      if (!active()) return;
      if (data.dataset_id !== owner || data.build_id !== build) throw new Error();
      const totals = checkedTotals(data, filters);
      const list = el("ul");
      const paging = pages(filters, next => navigate(next, true), data.next_offset, totals?.total);
      const bind = page.position(paging, active, owner, build);
      for (const item of data.items) {
        const li = el("li");
        const link = row(item, filters.kind);
        bind(link, item.entity_id);
        li.append(link);
        list.append(li);
      }
      const columns = el("div", "mod-changes__columns");
      if (list.querySelector(".mod-changes__example")) {
        columns.append(el("span", "", "词条"), example("改动项", "改动前", "改动后", ""));
      }
      fields.update(data, filtered, totals);
      const label = !data.items.length ? totals?.total ? "本页为空" : "未找到改动"
        : filtered && totals ? "共 " + totals.total + " 条" : "";
      page.show(label, columns, list, paging);
    } catch {
      if (!active()) return;
      page.failed(fields.name, filters.q, () => void load(filters));
    }
  }
  void load(initial);
  return () => { pending?.abort(); page.dispose(); };
}
