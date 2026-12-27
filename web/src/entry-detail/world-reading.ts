import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { matchesSettings } from "../compare-basis";
import { node, sectionByKind, weaponStat } from "../compare-fields";
import { matchesQuery } from "../dataset-comparison/identity";
import { datasetShortName, isGuideDataset } from "../dataset-selection";
import { displayEntryNames, isEn, t } from "../i18n";
import type { CatalogResponse } from "../search/catalog";
import { entryTypeLabel } from "./entry-controls";
import { verifiedReplacements } from "./replacements";
import { parseDetailState, toDetailRequestQuery } from "./state";
import { currentSlot, readTogether } from "./world-reading-view";

export type ReadingSnapshot = () => { detail: EntryDetailResponse; query: URLSearchParams };
type CatalogRow = CatalogResponse["items"][number];
type CatalogPage = CatalogResponse & { build_id?: string; dataset_id?: string };
interface Target {
  choice: DatasetChoice;
  id: string;
  name: string;
  basis: string;
  build?: string;
}
interface Options {
  dialog: HTMLDialogElement;
  panel: HTMLElement;
  heading: HTMLElement;
  list: HTMLElement;
  api: ApiClient;
  current: DatasetChoice;
  choices: DatasetChoice[];
  others: DatasetChoice[];
  selected: string[];
  signal: AbortSignal;
  snapshot: ReadingSnapshot;
}

function button(text: string, style = "button--quiet") {
  const action = node("button", "button " + style, text);
  action.type = "button";
  return action;
}

async function bounded<T>(request: AbortController, pending: Promise<T>) {
  const timer = window.setTimeout(() => request.abort(), 10000);
  try {
    return await new Promise<T>((resolve, reject) => {
      request.signal.addEventListener("abort", () => reject(new Error("Read interrupted")), { once: true });
      pending.then(resolve, reject);
    });
  } finally { clearTimeout(timer); }
}

async function fetchDetail(
  api: ApiClient, dataset: string, id: string, signal: AbortSignal, build?: string, query = new URLSearchParams(),
) {
  if (api.datasetId !== dataset) throw new Error("Unexpected library");
  const detail = await api.entryDetail<EntryDetailResponse>(id, query, signal);
  if (api.datasetId !== dataset || detail?.schema_version !== "entry-detail-v1" || detail.status !== "found"
      || detail.entry?.entity_id !== id || !Array.isArray(detail.sections) || !detail.links
      || (build && detail.build_id !== build)) throw new Error("Unexpected entry or edition");
  return detail;
}

async function sourceDetail(options: Options, state: ReturnType<ReadingSnapshot>, signal: AbortSignal) {
  const { detail, query } = state;
  const slot = { dataset: options.current.id, id: detail.entry.entity_id, ...currentSlot(query) };
  const stat = weaponStat(detail);
  const weapon = sectionByKind(detail, "weapon");
  if (!weapon || !["available", "partial"].includes(weapon.availability)
    || (!slot.affinity && slot.upgrade === undefined && !slot.context)
    || (stat && matchesSettings(slot, stat))) return detail;
  // The in-page matrix can change the selection without replacing the original response.
  const request = toDetailRequestQuery(parseDetailState(query));
  const selected = await fetchDetail(options.api, slot.dataset, slot.id, signal, detail.build_id, request);
  const actual = weaponStat(selected);
  const section = sectionByKind(selected, "weapon");
  if (!section || !["available", "partial"].includes(section.availability) || !actual || !matchesSettings(slot, actual)
      || (stat?.game_version && stat.game_version !== actual.game_version)) throw new Error("Configuration mismatch");
  return selected;
}

function suggestedTargets(options: Options, targets: DatasetChoice[], pick: (item: Target) => HTMLButtonElement) {
  const { api, current, choices, signal, snapshot } = options;
  const list = node("div", "world-reading__suggestions");
  const detail = snapshot().detail;
  const byId = new Map(targets.map(choice => [choice.id, choice]));
  const seen = new Set<string>();
  const suggest = (item: Target) => {
    const key = item.choice.id + "/" + item.id;
    if (seen.has(key)) return;
    seen.add(key);
    const row = node("div", "world-reading__suggestion");
    const label = node("div");
    label.append(node("small", "muted", datasetShortName(item.choice) + " · " + item.basis), node("strong", "", item.name));
    row.append(label, pick(item));
    list.append(row);
  };
  for (const { item } of verifiedReplacements(detail, current.id, [...byId.keys()])) {
    const choice = byId.get(item.dataset);
    const guide = current.id === "eldenring" ? choice : current;
    if (!choice || !guide || !isGuideDataset(guide) || (guide.release && guide.release.dataset !== guide.id)
        || item.version !== (guide.release?.release ?? guide.version)) continue;
    suggest({ choice, id: item.entity_id, name: t(item.name, item.name_en), basis: item.direction === "replaces"
      ? t("替换此原版词条", "Replaces this base game entry") : t("由此词条替换", "Replaced by this entry") });
  }
  const active = new Map(choices.filter(choice => choice.available && choice.capabilities?.dataset_comparison)
    .map(choice => [choice.id, choice]));
  const id = detail.entry.entity_id;
  if (active.has(current.id) && targets.some(choice => active.has(choice.id)
      && (current.id === "eldenring" || choice.id === "eldenring"))) {
    void api.datasetComparisons(id, signal).then(response => {
      if (signal.aborted || api.datasetId !== current.id || !matchesQuery(response, current.id, id, active)) return;
      const removed = new Set(response.items.filter(pair => pair.status === "removed").map(pair => pair.target.dataset_id));
      for (const pair of response.items) {
        const other = current.id === "eldenring" ? pair.target : pair.original;
        const choice = byId.get(other.dataset_id);
        if (!choice || !other.entity_id || removed.has(pair.target.dataset_id)) continue;
        suggest({ choice, id: other.entity_id, name: displayEntryNames(other.name, other.name_en).primary,
          basis: t("已核对版本的对应词条", "Verified pairing for these editions") });
      }
    }).catch(() => {
      if (!signal.aborted) list.append(node("p", "muted", t("暂时无法核对版本，可按名称查找。", "Pairings unavailable. Search by name instead.")));
    });
  }
  // A link in the Mod article is directional. A matching base-game ID alone has no reverse meaning.
  const diff = sectionByKind(detail, "dataset_diff");
  const data = diff?.data;
  const base = byId.get("eldenring");
  if (base && !isGuideDataset(current) && !(active.has(current.id) && active.has(base.id))
      && diff && ["available", "partial"].includes(diff.availability)
      && data?.dataset_id === current.id && data.paired_dataset_id === base.id && data.status !== "removed"
      && typeof data.paired_entity_id === "string" && /^er:[a-z_]+:\d+$/.test(data.paired_entity_id)
      && typeof data.paired_name_zh === "string" && typeof data.paired_name_en === "string") {
    suggest({ choice: base, id: data.paired_entity_id, name: displayEntryNames(data.paired_name_zh, data.paired_name_en).primary,
      basis: t("本篇标明的原版词条", "Base game entry cited here") });
  }
  return list;
}

function nameSearch(options: Options, targets: DatasetChoice[], pick: (item: Target) => HTMLButtonElement) {
  const { api, current, signal } = options;
  const form = node("form", "world-reading__search");
  const select = node("select");
  select.setAttribute("aria-label", t("目标资料库", "Other library"));
  for (const choice of targets) select.append(new Option(datasetShortName(choice), choice.id));
  const input = node("input");
  input.type = "search";
  input.maxLength = 200;
  input.required = true;
  input.placeholder = t("输入另一个名称或别名", "Another name or alias");
  input.setAttribute("aria-label", input.placeholder);
  const submit = button(t("查找", "Find"), "button--secondary");
  submit.type = "submit";
  const status = node("p", "muted");
  status.setAttribute("role", "status");
  const results = node("div", "world-reading__manual");
  form.append(select, input, submit, status, results);
  let pending: AbortController | undefined;
  const clear = () => {
    pending?.abort();
    pending = undefined;
    results.replaceChildren();
    status.textContent = "";
  };
  select.onchange = input.oninput = clear;
  signal.addEventListener("abort", clear, { once: true });
  const search = async (choice: DatasetChoice, query: string, offset = 0, previous?: CatalogPage) => {
    clear();
    pending = new AbortController();
    const request = pending;
    status.textContent = t("查找中…", "Searching…");
    const limit = 6;
    try {
      const client = api.forDataset(choice.id);
      if (client.datasetId !== choice.id || current.id !== api.datasetId) throw new Error("Unexpected library");
      const page = await bounded(request, client.catalog<CatalogPage>({ query, name_only: true, limit, offset }, request.signal));
      if (signal.aborted || request !== pending) return;
      if (request.signal.aborted || client.datasetId !== choice.id || current.id !== api.datasetId
        || (page.dataset_id !== undefined && page.dataset_id !== choice.id)
        || !Array.isArray(page.items) || !Number.isSafeInteger(page.total) || page.total < 0
        || (page.offset ?? 0) !== offset || page.items.length > limit || offset + page.items.length > page.total
        || (page.total > 0 && !page.items.length) || new Set(page.items.map(row => row.id)).size !== page.items.length
        || (previous && (!page.build_id || previous.build_id !== page.build_id || previous.total !== page.total))) {
        throw new Error("Invalid catalog page");
      }
      const rows = page.items.map(item => {
        if (!item.id?.trim() || !item.type?.trim() || !(item.name?.trim() || item.name_en?.trim())) throw new Error("Invalid entry");
        const name = displayEntryNames(item.name, item.name_en).primary;
        const line = node("div", "world-reading__suggestion");
        const text = node("div");
        const hint = isEn() ? item.disambiguation_hint_en : item.disambiguation_hint;
        text.append(node("strong", "", name), node("small", "muted", [entryTypeLabel(item.type), hint].filter(Boolean).join(" · ")));
        line.append(text, pick({ choice, id: item.id, name, build: page.build_id,
          basis: t("手选并读 · 未确认对应关系", "Manual pick · identity unconfirmed") }));
        return line;
      });
      status.textContent = page.total ? t("手动选择", "Pick an entry") + " · " + (offset + 1) + "–" + (offset + rows.length) + " / " + page.total
        : t("未找到匹配名称，试试更短的关键词。", "No matching names. Try a shorter query.");
      results.append(...rows);
      const pager = node("div", "same-name-lookup__footer");
      const turn = (label: string, start: number) => {
        const action = button(label);
        action.onclick = () => void search(choice, query, start, page);
        pager.append(action);
      };
      if (offset) turn(t("上一页", "Previous"), Math.max(0, offset - limit));
      if (offset + rows.length < page.total && page.build_id) turn(t("下一页", "Next"), offset + rows.length);
      if (pager.childElementCount) results.append(pager);
      if (previous) results.querySelector("button")?.focus();
    } catch {
      if (request === pending && !signal.aborted) status.textContent = t("未能核对检索结果，请重新查找。", "Could not verify the results. Search again.");
    } finally {
      if (pending === request) pending = undefined;
    }
  };
  form.onsubmit = event => {
    event.preventDefault();
    const choice = targets.find(target => target.id === select.value);
    const query = input.value.trim();
    if (choice && query && !signal.aborted) void search(choice, query);
  };
  return form;
}

export function createWorldReading(options: Options) {
  const { dialog, panel, list, heading, current, others, api, signal, selected, snapshot } = options;
  const targets = others.filter(choice => choice.available && choice.capabilities?.detail !== false);
  const original = [...panel.children];
  let active: AbortController | undefined;
  signal.addEventListener("abort", () => {
    active?.abort();
    dialog.classList.remove("same-name-lookup--reading");
  }, { once: true });

  const read = async (target: Target, trigger: HTMLButtonElement) => {
    if (signal.aborted || api.datasetId !== current.id) return;
    const scroll = list.scrollTop;
    const request = new AbortController();
    active = request;
    const state = snapshot();
    const area = node("div", "same-name-lookup__list world-reading");
    const bar = node("div", "world-reading__bar");
    const back = button(t("← 换个词条", "← Choose another"));
    back.onclick = () => {
      request.abort();
      dialog.classList.remove("same-name-lookup--reading");
      panel.replaceChildren(...original);
      list.scrollTop = scroll;
      trigger.focus({ preventScroll: true });
    };
    bar.append(back, node("span", "muted", target.basis));
    dialog.classList.add("same-name-lookup--reading");
    panel.replaceChildren(heading, bar, area);
    back.focus({ preventScroll: true });
    const status = node("p", "muted", t("正在读取", "Reading") + " · " + datasetShortName(target.choice) + " · " + target.name);
    status.setAttribute("role", "status");
    area.append(status);
    try {
      const [left, right] = await bounded(request, Promise.all([
        sourceDetail(options, state, request.signal),
        fetchDetail(api.forDataset(target.choice.id), target.choice.id, target.id, request.signal, target.build),
      ]));
      if (request.signal.aborted || api.datasetId !== current.id || snapshot().query.toString() !== state.query.toString()) {
        throw new Error("Changed selection");
      }
      const ids = selected.length > 1 ? selected : [current.id, target.choice.id];
      area.replaceChildren(readTogether({ detail: left, choice: current }, { detail: right, choice: target.choice }, ids, state.query));
    } catch {
      if (signal.aborted || !panel.contains(area)) return;
      status.textContent = t("未能核对正文和档位，原词条已保留。", "Could not verify both articles and settings. Your entry is unchanged.");
      const retry = button(t("重试", "Retry"));
      retry.onclick = () => void read(target, trigger);
      area.append(retry);
    } finally {
      request.abort();
      if (active === request) active = undefined;
    }
  };
  const pick = (target: Target) => {
    const action = button(t("并读", "Read together"), "button--secondary world-reading__open");
    action.setAttribute("aria-label", [action.textContent, datasetShortName(target.choice), target.name].join(" · "));
    action.onclick = () => void read(target, action);
    return action;
  };
  const picker = node("div", "world-reading__picker");
  picker.append(suggestedTargets(options, targets, pick));
  const searchable = targets.filter(choice => choice.capabilities?.catalog !== false);
  if (searchable.length) picker.append(nameSearch(options, searchable, pick));
  list.prepend(picker);
  return {
    sameName(choice: DatasetChoice, row: CatalogRow, build?: string) {
      if (!targets.includes(choice)) return;
      return pick({ choice, id: row.id, build, name: displayEntryNames(row.name, row.name_en).primary,
        basis: t("同名并读 · 未确认对应关系", "Same name · identity unconfirmed") });
    },
  };
}
