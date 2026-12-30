import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { matchesSettings } from "../compare-basis";
import { node, sectionByKind, weaponStat } from "../compare-fields";
import { matchesQuery } from "../dataset-comparison/identity";
import { datasetShortName, isGuideDataset, isNameOnlyCatalog, selectedDatasets } from "../dataset-selection";
import { button, deferWhilePressed, statusElement } from "../dom";
import { readingIntent } from "../entry-reading";
import { displayEntryNames, isEn, t } from "../i18n";
import { selectionHref } from "../router";
import type { CatalogResponse } from "../search/catalog";
import { entryEdition, entryTypeLabel } from "./entry-controls";
import { statContext } from "./entry-summary";
import { citedBaseEntry } from "./diff-view";
import { mentionsOriginal, modCitations } from "./mod-citations";
import {
  bounded, checkedDetails, fetchDetail, loadReadingPair, readingPairs, readingPairTitle, readingSide, registerReadingLink,
  sameEdition, samePair, sameSide, saved, saveReadingPair, takeHomeReadingPair, takeReadingReturn, type PreviewCheck, type ReadingPair,
} from "./reading-pairs";
import { verifiedReplacements } from "./replacements";
import { detailHash, parseDetailState, serializeDetailState, toDetailRequestQuery } from "./state";
import { currentSlot, readingLibraryName, readingView, readTogether, restoreReadingView, type ReadingView } from "./world-reading-view";
import { offerHomeReadingPreview } from "../mod-reading-preview";

export type ReadingSnapshot = () => { detail: EntryDetailResponse; query: URLSearchParams };
type PairDetails = Awaited<ReturnType<typeof loadReadingPair>>;
type CatalogRow = CatalogResponse["items"][number];
type CatalogPage = CatalogResponse & { build_id?: string; dataset_id?: string };
export const nameKey = (text?: string | null) => (text ?? "").normalize("NFKC").trim().toLowerCase().replace(/\s+/gu, " ");
interface Target {
  choice: DatasetChoice;
  id: string;
  name: string;
  basis: string;
  build?: string;
  namesake?: boolean;
  hint?: string;
  replacementVersion?: string;
  relation?: "match" | "cited" | "citing";
  pair?: ReadingPair;
  previewPair?: ReadingPair;
  previewCheck?: PreviewCheck;
  preview?: (signal: AbortSignal) => Promise<PairDetails>;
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

const opening = new WeakMap<ApiClient, ReadingPair>();

export interface ReadingResume {
  pair: ReadingPair;
  selected: string[];
  sourceQuery: string;
  favorite: boolean;
  target: Pick<Target, "basis" | "namesake" | "relation" | "replacementVersion" | "previewCheck">;
  view: ReadingView;
  listTop: number;
  panelTop: number;
}
const restoring = new WeakMap<ApiClient, { resume: ReadingResume; details: PairDetails; sheet?: string }>();

export function returningSheet(api: ApiClient) {
  const pending = restoring.get(api);
  return pending && (pending.sheet ?? null);
}

function replacementConfirmed(
  current: DatasetChoice, other: DatasetChoice, left: EntryDetailResponse, right: EntryDetailResponse, version: string,
) {
  const guide = current.id === "eldenring" ? other : current;
  const confirms = (detail: EntryDetailResponse, owner: string, dataset: string, id: string) =>
    detail.entry.availability === "available" && verifiedReplacements(detail, owner, [dataset]).some(({ item }) =>
      item.dataset === dataset && item.entity_id === id && item.version === version);
  return isGuideDataset(guide) && version === (guide.release?.release ?? guide.version)
    && confirms(left, current.id, other.id, right.entry.entity_id) && confirms(right, other.id, current.id, left.entry.entity_id);
}

function comparisonLibraries(choices: DatasetChoice[]) {
  return new Map(choices.filter(choice => choice.available && !isNameOnlyCatalog(choice) && choice.capabilities?.dataset_comparison)
    .map(choice => [choice.id, choice]));
}

function stillNamesakes(left: EntryDetailResponse, right: EntryDetailResponse) {
  const names = [nameKey(left.entry.name_zh), nameKey(left.entry.name_en)];
  return [nameKey(right.entry.name_zh), nameKey(right.entry.name_en)].some(name => name && names.includes(name));
}

async function verifyReturn(api: ApiClient, resume: ReadingResume, signal: AbortSignal) {
  const { pair, target, favorite } = resume;
  const { datasets } = await api.datasets(signal);
  const [current, other] = pair.map(side => {
    const candidates = datasets.filter(book => book.id === side.dataset);
    const book = candidates.length === 1 && candidates[0];
    if (!book || book.capabilities?.detail !== true || !sameEdition(side, book)) throw new Error("Library changed");
    return book;
  });
  if (!current || !other || signal.aborted || api.datasetId !== current.id) return;
  const details = await checkedDetails(api, pair, current, other, signal);
  const [left, right] = details;
  if (api.datasetId !== current.id || signal.aborted) return;
  if (target.namesake && !stillNamesakes(left, right)) return;
  if (target.relation === "citing" && !mentionsOriginal(left, right, current, other)) return;
  if (target.replacementVersion && !replacementConfirmed(current, other, left, right, target.replacementVersion)) return;
  if (target.relation === "cited" && (other.id !== "eldenring"
    || citedBaseEntry(sectionByKind(left, "dataset_diff"), current.id) !== pair[1].id)) return;
  if (target.relation === "match") {
    const active = comparisonLibraries(datasets);
    if (!active.has(current.id) || !active.has(other.id)) return;
    const response = await api.datasetComparisons(pair[0].id, signal);
    if (!matchesQuery(response, current.id, pair[0].id, active)) return;
    const mod = current.id === "eldenring" ? other.id : current.id;
    if (response.items.some(item => item.status === "removed" && item.target.dataset_id === mod)) return;
    const matches = response.items.filter(item => {
      const side = current.id === "eldenring" ? item.target : item.original;
      return item.status === "matched" && side.dataset_id === other.id && side.entity_id === pair[1].id;
    });
    if (matches.length !== 1) return;
  }
  if (target.previewCheck && (!target.previewCheck(current, left) || !target.previewCheck(other, right))) return;
  if (favorite && !saved(pair)) return;
  return details;
}

async function returnToReading(
  trip: NonNullable<ReturnType<typeof takeReadingReturn>>, trigger: HTMLButtonElement | undefined,
  api: ApiClient, detail: EntryDetailResponse, choices: DatasetChoice[], selected: string[], signal: AbortSignal,
) {
  const { request, resume, sheet } = trip;
  let restored = false;
  const { pair, sourceQuery } = resume;
  const stop = () => request.abort();
  const href = location.href;
  const ready = () => !signal.aborted && !request.signal.aborted && api.datasetId === pair[0].dataset
    && selected.join() === resume.selected.join() && selected.includes(pair[0].dataset)
    && (selected.length === 1 || selected.includes(pair[1].dataset)) && location.href === href && !document.querySelector("dialog[open]")
    && (sheet ? history.state?.lookupFor?.id === sheet && history.state.lookupFor.href === href : !history.state?.lookupFor)
    && !history.state?.previewFor && trigger?.isConnected && !trigger.disabled;
  try {
    const current = choices.find(book => book.id === pair[0].dataset);
    const other = choices.find(book => book.id === pair[1].dataset);
    if (!trigger || !ready() || !current || !other || !sameEdition(pair[0], current, detail) || !sameEdition(pair[1], other)
      || !readingSide(current, detail, new URLSearchParams(sourceQuery)) || !readingPairTitle(detail)
      || (resume.favorite && !saved(pair))) return;
    signal.addEventListener("abort", stop, { once: true });
    const details = await bounded(request, verifyReturn(api, resume, request.signal));
    if (!details || !ready()) return;
    restoring.set(api, { resume, details, sheet });
    trigger.click();
    restored = !!document.querySelector("dialog.same-name-lookup--reading[open]");
  } catch {
    // A stale or interrupted return leaves the underlying article in control.
  } finally {
    restoring.delete(api);
    signal.removeEventListener("abort", stop);
    trip.finish(restored);
  }
}

export function reopenHomeReadingPair(
  trigger: HTMLButtonElement | undefined, api: ApiClient, detail: EntryDetailResponse,
  choices: DatasetChoice[], selected: string[], signal: AbortSignal,
) {
  const trip = takeReadingReturn(api);
  if (trip) {
    void returnToReading(trip, trigger, api, detail, choices, selected, signal);
    return;
  }
  const pair = takeHomeReadingPair(api);
  if (!pair || !trigger?.isConnected || trigger.disabled || signal.aborted || api.datasetId !== pair[0].dataset
    || !pair.every(side => selected.includes(side.dataset))) return;
  const current = choices.find(item => item.id === pair[0].dataset);
  const other = choices.find(item => item.id === pair[1].dataset);
  if (!current || !other || !sameEdition(pair[1], other) || !readingPairTitle(detail)
    || !sameSide(pair[0], readingSide(current, detail, new URLSearchParams(pair[0].query)))) return;
  opening.set(api, pair);
  try { trigger.click(); }
  finally { opening.delete(api); }
}

async function sourceDetail(options: Options, state: ReturnType<ReadingSnapshot>, signal: AbortSignal) {
  const { detail, query } = state;
  if (isNameOnlyCatalog(options.current)) return detail;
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
  if (selected.data_version !== detail.data_version || selected.profile !== detail.profile
      || !section || !["available", "partial"].includes(section.availability) || !actual || !matchesSettings(slot, actual)
      || (stat?.game_version && stat.game_version !== actual.game_version)) throw new Error("Settings changed");
  return selected;
}

function suggestedTargets(options: Options, targets: DatasetChoice[], pick: (item: Target) => HTMLButtonElement, resumed?: Target) {
  const { api, current, choices, signal, snapshot } = options;
  const list = node("div", "world-reading__suggestions");
  if (isNameOnlyCatalog(current)) return list;
  const detail = snapshot().detail;
  const byId = new Map(targets.map(choice => [choice.id, choice]));
  const seen = new Set<string>();
  const suggest = (item: Target) => {
    if (resumed?.choice.id === item.choice.id && resumed.id === item.id
      && resumed.replacementVersion === item.replacementVersion && resumed.relation === item.relation) return;
    const key = item.choice.id + "/" + item.id;
    if (seen.has(key)) return;
    seen.add(key);
    const row = node("div", "world-reading__suggestion");
    const label = node("div");
    label.append(node("small", "muted", readingLibraryName(item.choice) + " · " + item.basis), node("strong", "", item.name));
    row.append(label, pick(item));
    list.append(row);
  };
  for (const { item } of verifiedReplacements(detail, current.id, [...byId.keys()])) {
    const choice = byId.get(item.dataset);
    const guide = current.id === "eldenring" ? choice : current;
    if (!choice || !guide || !isGuideDataset(guide) || isNameOnlyCatalog(guide) || (guide.release && guide.release.dataset !== guide.id)
        || item.version !== (guide.release?.release ?? guide.version)) continue;
    suggest({ choice, id: item.entity_id, name: t(item.name, item.name_en), replacementVersion: item.version,
      basis: item.direction === "replaces"
        ? t("替换此原版词条", "Replaces this entry") : t("由此词条替换", "Replaced by this entry") });
  }
  const active = comparisonLibraries(choices);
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
        suggest({ choice, id: other.entity_id, relation: "match", name: displayEntryNames(other.name, other.name_en).primary,
          basis: t("已核对版本的对应词条", "Verified pairing") });
      }
    }).catch(() => {
      if (!signal.aborted) list.append(node("p", "muted", t("无法核对版本，可按名称查找。", "Pairings unavailable. Search by name.")));
    });
  }
  const diff = sectionByKind(detail, "dataset_diff");
  const data = diff?.data;
  const reference = citedBaseEntry(diff, current.id);
  const base = byId.get("eldenring");
  if (base && !isGuideDataset(current) && !(active.has(current.id) && active.has(base.id))
      && reference && typeof data?.paired_name_zh === "string" && typeof data.paired_name_en === "string") {
    suggest({ choice: base, id: reference, relation: "cited", name: displayEntryNames(data.paired_name_zh, data.paired_name_en).primary,
      basis: t("本篇标明的原版词条", "Base game entry cited here") });
  }
  return list;
}

function nameSearch(options: Options, targets: DatasetChoice[], pick: (item: Target) => HTMLButtonElement) {
  const { api, current, signal } = options;
  const form = node("form", "world-reading__search");
  const select = node("select");
  select.setAttribute("aria-label", t("目标资料库", "Other library"));
  for (const choice of targets) select.append(new Option(readingLibraryName(choice), choice.id));
  const type = options.snapshot().detail.entry.entity_type;
  if (targets.length > 1) select.append(new Option(t("所有可查库", "All searchable libraries"), ""),
    new Option(t("跨库仅查", "All libraries · ") + entryTypeLabel(type), ":type"));
  const input = node("input");
  input.type = "search";
  input.maxLength = 200;
  input.required = true;
  const submit = node("button", "button button--secondary", t("查找", "Find"));
  submit.type = "submit";
  const status = statusElement("p", "muted");
  const results = node("div", "world-reading__manual");
  results.setAttribute("aria-live", "polite");
  form.append(select, input, submit, status, results);
  const pending = new Set<AbortController>();
  const queue: (() => void)[] = [];
  const clear = () => {
    for (const request of pending) request.abort();
    pending.clear();
    for (const resume of queue.splice(0)) resume();
    results.replaceChildren();
    status.textContent = "";
  };
  const selectLibrary = () => {
    clear();
    input.placeholder = !targets[select.selectedIndex] || isNameOnlyCatalog(targets[select.selectedIndex])
      ? t("输入中文名或英文名", "Chinese or English name") : t("输入另一个名称或别名", "Another name or alias");
    input.setAttribute("aria-label", input.placeholder);
  };
  selectLibrary();
  select.onchange = selectLibrary;
  input.oninput = clear;
  signal.addEventListener("abort", clear, { once: true });
  const search = async (choice: DatasetChoice, query: string, box: HTMLElement, offset = 0, previous?: CatalogPage) => {
    const request = new AbortController();
    pending.add(request);
    const message = box === results ? status : node("p", "muted");
    box.replaceChildren();
    if (box !== results) box.append(node("strong", "", readingLibraryName(choice)), message);
    const intent = previous && readingIntent();
    const focus = document.activeElement;
    message.textContent = t("查找中…", "Searching…");
    const limit = 6;
    try {
      if (pending.size > 3) await new Promise<void>(resume => queue.push(resume));
      if (request.signal.aborted || signal.aborted) return;
      const client = api.forDataset(choice.id);
      if (client.datasetId !== choice.id || current.id !== api.datasetId) throw new Error("Library changed");
      const sameType = select.value === ":type";
      const page = await bounded(request, client.catalog<CatalogPage>({
        query, name_only: true, limit, offset, ...(sameType && { types: [type] }),
      }, request.signal));
      if (signal.aborted || !pending.has(request)) return;
      if (request.signal.aborted || client.datasetId !== choice.id || current.id !== api.datasetId
        || (page.dataset_id !== undefined && page.dataset_id !== choice.id)
        || !Array.isArray(page.items) || !Number.isSafeInteger(page.total) || page.total < 0
        || (page.offset ?? 0) !== offset || page.items.length > limit || offset + page.items.length > page.total
        || (page.total > 0 && !page.items.length) || new Set(page.items.map(row => row.id)).size !== page.items.length
        || (page.items.length && !page.build_id?.trim())
        || (previous && (previous.build_id !== page.build_id || previous.total !== page.total))) {
        throw new Error("Invalid page");
      }
      const rows = page.items.map(item => {
        if (!item.id?.trim() || !item.type?.trim() || !(item.name?.trim() || item.name_en?.trim())) throw new Error("Invalid entry");
        if (sameType && item.type !== type && !item.types?.includes(type)) throw new Error("Type mismatch");
        if (isNameOnlyCatalog(choice) && ![item.name, item.name_en].some(name => nameKey(name).includes(nameKey(query)))) {
          throw new Error("Not a public title");
        }
        const name = displayEntryNames(item.name, item.name_en).primary;
        const line = node("div", "world-reading__suggestion");
        const text = node("div");
        const context = !isNameOnlyCatalog(choice) && (isEn() ? item.disambiguation_hint_en : item.disambiguation_hint);
        const hint = [entryTypeLabel(item.type), context].filter(Boolean).join(" · ");
        text.append(node("strong", "", name), node("small", "muted", hint));
        line.append(text, pick({ choice, id: item.id, name, hint, build: page.build_id,
          basis: t("手选并读 · 未确认对应关系", "Manual pick · identity unconfirmed") }));
        return line;
      });
      box.append(...rows);
      const pager = node("div", "same-name-lookup__footer");
      const turn = (label: string, start: number) => {
        pager.append(button(label, () => void search(choice, query, box, start, page)));
      };
      if (offset) turn(t("上一页", "Previous"), Math.max(0, offset - limit));
      if (offset + rows.length < page.total && page.build_id) turn(t("下一页", "Next"), offset + rows.length);
      if (pager.childElementCount) {
        message.textContent = (offset + 1) + "–" + (offset + rows.length) + " / " + page.total;
        box.append(pager);
      } else message.textContent = rows.length ? "" : box === results
        ? t("未找到，请缩短名称重试。", "No matches. Try a shorter query.") : t("无匹配", "No matches");
      if (intent && !intent.signal.aborted && document.activeElement === focus) box.querySelector("button")?.focus();
    } catch {
      if (pending.has(request) && !signal.aborted) {
        message.textContent = t("未能核对结果，请重试。", "Could not verify results. Retry.");
        if (box !== results) box.append(button(t("重试", "Retry"), () => void search(choice, query, box)));
      }
    } finally {
      intent?.abort();
      if (pending.delete(request)) queue.shift()?.();
    }
  };
  form.onsubmit = event => {
    event.preventDefault();
    const query = input.value.trim();
    if (!query || signal.aborted) return;
    clear();
    const single = targets[select.selectedIndex];
    for (const choice of single ? [single] : targets) {
      const box = single ? results : node("div", "world-reading__library");
      if (box !== results) results.append(box);
      void search(choice, query, box);
    }
  };
  return form;
}

function onlyCurrent({ current, selected }: Options) {
  return selected.length === 1 && selected[0] === current.id;
}

function allowedPair(options: Options, pair: ReadingPair, choice: DatasetChoice) {
  const { current, selected, signal, api, snapshot } = options;
  return !signal.aborted && api.datasetId === current.id
    && (onlyCurrent(options) || (selected.includes(current.id) && selected.includes(choice.id)))
    && sameEdition(pair[0], current, snapshot().detail) && sameEdition(pair[1], choice);
}

async function savedDetails(options: Options, pair: ReadingPair, choice: DatasetChoice, signal: AbortSignal) {
  if (!allowedPair(options, pair, choice)) throw new Error("Pair unavailable");
  return loadReadingPair(options.api, pair, options.current, choice, signal, options.snapshot());
}

function pairSettings(pair: ReadingPair, current: DatasetChoice, other: DatasetChoice) {
  return pair.map((side, i) => {
    const { context, affinity, upgradeLevel } = parseDetailState(new URLSearchParams(side.query));
    const setting = statContext({ context: context || null, affinity, upgrade_level: upgradeLevel });
    return setting && datasetShortName(i ? other : current) + " " + setting;
  }).filter(Boolean).join(" · ");
}

function savedTargets(
  options: Options, targets: DatasetChoice[], pick: (item: Target) => HTMLButtonElement,
  resume: (action: HTMLButtonElement, details: PairDetails) => void,
) {
  const { current, heading, list, signal, snapshot } = options;
  const requested = opening.get(options.api);
  const block = node("section", "world-reading__pairs");
  const rows = new Map<ReadingPair, HTMLElement>();
  const rowKey = (pair: ReadingPair) => [...rows.keys()].find(item => samePair(item, pair));
  const press = deferWhilePressed(list, signal);
  const forget = (pair: ReadingPair) => {
    if (signal.aborted || !saveReadingPair(pair, true)) return false;
    const key = rowKey(pair);
    if (!key) return true;
    const row = rows.get(key);
    const focus = row?.contains(document.activeElement);
    const next = row?.nextElementSibling ?? row?.previousElementSibling;
    rows.delete(key);
    row?.remove();
    if (!rows.size) block.replaceChildren();
    if (focus) (next?.querySelector("button") ?? list.querySelector("input") ?? heading.querySelector("button"))?.focus();
    return true;
  };
  const show = (pair: ReadingPair, choice: DatasetChoice, right: EntryDetailResponse) => {
    if (rowKey(pair) || !allowedPair(options, pair, choice) || !saved(pair)) return;
    const side = pair[1];
    const entry = right.entry;
    const name = readingPairTitle(right);
    if (!name) return;
    const hint = [readingLibraryName(choice), entryEdition(choice), entryTypeLabel(entry.detail_kind, entry.entity_type),
      isEn() ? entry.disambiguation_hint_en : entry.disambiguation_hint, pairSettings(pair, current, choice)].filter(Boolean).join(" · ");
    const open = pick({ choice, id: side.id, build: side.build, pair, name, hint,
      basis: t("常用并读 · 手选，未确认对应关系", "Saved pair · identity unconfirmed") });
    open.className = "world-reading__open text-link";
    open.replaceChildren(node("strong", "", name), node("small", "muted", hint));
    open.setAttribute("aria-label", [t("恢复并读", "Open saved pair"), name, hint].join(" · "));
    const row = node("div", "world-reading__suggestion");
    row.append(open);
    if (onlyCurrent(options)) {
      const direct = node("a", "text-link world-reading__direct", t("打开词条", "Open entry"));
      direct.href = selectionHref(choice.id, [current.id, choice.id],
        detailHash(side.id, parseDetailState(new URLSearchParams(side.query))));
      direct.setAttribute("aria-label", [direct.textContent, name, hint].join(" · "));
      direct.onclick = event => {
        if (row.isConnected && onlyCurrent(options) && allowedPair(options, pair, choice) && saved(pair)) return;
        event.preventDefault();
        direct.removeAttribute("href");
        direct.textContent = t("暂不可用", "Unavailable");
      };
      row.append(direct);
    }
    const remove = button(t("移除", "Remove"), () => {
      if (signal.aborted || !row.isConnected) return;
      if (!forget(pair)) remove.textContent = t("移除失败，重试", "Retry removal");
    });
    remove.setAttribute("aria-label", [t("移除常用并读", "Remove saved pair"), name, hint].join(" · "));
    row.append(remove);
    if (!rows.size) {
      block.append(node("h3", "", t("常用并读", "Saved pairs")));
      if (onlyCurrent(options)) block.append(node("p", "muted", t("点名称并读，打开词条时加入目标库。",
        "Select a name to read here. Opening the entry adds its library.")));
    }
    rows.set(pair, row);
    block.append(row);
    return open;
  };

  // A bookmark is not permission to disclose a title. Read it from the live target.
  async function load() {
    if (isNameOnlyCatalog(current) || !current.available || signal.aborted) return;
    const pairs = readingPairs(current.id, snapshot().detail.entry.entity_id);
    if (requested) pairs.sort((a, b) => Number(samePair(b, requested)) - Number(samePair(a, requested)));
    for (const pair of pairs) {
      if (signal.aborted) return;
      const choice = targets.find(item => item.id === pair[1].dataset);
      if (!choice || !allowedPair(options, pair, choice)) continue;
      const intent = requested && samePair(pair, requested) ? readingIntent() : undefined;
      const notice = node("p", "muted", t("正在核对常用并读…", "Checking saved pair…"));
      if (intent) {
        notice.setAttribute("role", "status");
        block.append(notice);
      }
      const request = new AbortController();
      const stop = () => request.abort();
      signal.addEventListener("abort", stop, { once: true });
      try {
        const details = await bounded(request, savedDetails(options, pair, choice, request.signal));
        if (!request.signal.aborted) press.run(() => {
          notice.remove();
          const action = show(pair, choice, details[1]);
          if (action && intent && !intent.signal.aborted && list.isConnected
            && (document.activeElement === document.body || heading.contains(document.activeElement))) {
            resume(action, details);
          }
        });
      } catch {
        if (intent && !signal.aborted) {
          notice.textContent = t("未能核对已存组合，已保留原词条。", "Could not verify this pair. Your entry is unchanged.");
        }
      } finally {
        intent?.abort();
        request.abort();
        signal.removeEventListener("abort", stop);
      }
    }
  }
  return { block, show, forget, load };
}

export function createWorldReading(options: Options) {
  const { dialog, panel, list, heading, current, others, api, signal, selected, snapshot } = options;
  const targets = others.filter(choice => choice.available && choice.capabilities?.detail !== false);
  const original = [...panel.children];
  const picks = new WeakMap<HTMLButtonElement, Target>();
  const area = node("div", "same-name-lookup__list world-reading");
  const bar = node("div", "world-reading__bar");
  const change = node("select", "text-select");
  change.setAttribute("aria-label", t("切换并读词条", "Switch comparison entry"));
  const basis = statusElement("span", "muted");
  const swap = button(t("交换左右", "Swap sides"));
  const pin = button(t("存为常用", "Save pair"));
  swap.hidden = pin.hidden = true;
  let trigger: HTMLButtonElement;
  let scroll = 0;
  let panelTop = 0;
  let startLookup: (() => void) | undefined;
  let active: AbortController | undefined;
  const update = () => {
    const scope = trigger.closest(".world-reading__citations") ?? list;
    const choices = [...scope.querySelectorAll<HTMLButtonElement>(".world-reading__open")];
    change.hidden = choices.length < 2;
    if (change.hidden) {
      change.replaceChildren();
      return;
    }
    const entries = choices.map(action => picks.get(action)!);
    change.replaceChildren(...entries.map(item => {
      const label = readingLibraryName(item.choice) + " · " + item.name;
      if (!entries.some(other => other !== item && other.choice.id === item.choice.id && other.name === item.name)) {
        return new Option(label);
      }
      const source = item.replacementVersion ? t("核对替换", "Check replacement") : item.basis.split(" · ")[0];
      return new Option([label, item.hint, source].filter(Boolean).join(" · "));
    }));
    change.selectedIndex = choices.indexOf(trigger);
    change.onchange = () => {
      const next = choices[change.selectedIndex];
      if (!next || !list.contains(next)) return;
      trigger = next;
      void read();
    };
  };
  const observer = new MutationObserver(update);
  const back = button(t("返回候选", "Back to results"), () => {
    observer.disconnect();
    active?.abort();
    dialog.classList.remove("same-name-lookup--reading");
    panel.replaceChildren(...original);
    startLookup?.();
    startLookup = undefined;
    list.scrollTop = scroll;
    panel.scrollTop = panelTop;
    const focus = list.contains(trigger) ? trigger
      : list.querySelector(".world-reading__pairs button, input") ?? heading.querySelector("button");
    if (focus instanceof HTMLElement) {
      focus.focus({ preventScroll: true });
      focus.scrollIntoView?.({ block: "nearest" });
    }
  });
  bar.append(back, swap, pin, change, basis);
  signal.addEventListener("abort", () => {
    observer.disconnect();
    active?.abort();
    dialog.classList.remove("same-name-lookup--reading");
  }, { once: true });

  const read = async (verified?: PairDetails, view?: ReadingView) => {
    if (signal.aborted || api.datasetId !== current.id) return;
    const target = picks.get(trigger)!;
    const { choice, replacementVersion, pair } = target;
    active?.abort();
    const request = new AbortController();
    active = request;
    const state = snapshot();
    const requested = pair ?? target.previewPair;
    const leftQuery = requested ? new URLSearchParams(requested[0].query) : state.query;
    const rightQuery = new URLSearchParams(requested?.[1].query);
    swap.hidden = pin.hidden = true;
    swap.onclick = null;
    pin.onclick = null;
    basis.textContent = "";
    const status = statusElement("p", "muted", t("正在读取", "Reading"));
    area.replaceChildren(status);
    area.scrollTop = 0;
    try {
      if (!pair) status.append(" · " + datasetShortName(choice) + " · " + target.name);
      const [left, right] = verified ?? await bounded(request, target.preview
        ? target.preview(request.signal)
        : pair
          ? savedDetails(options, pair, choice, request.signal)
          : Promise.all([
            sourceDetail(options, state, request.signal),
            fetchDetail(api.forDataset(choice.id), choice.id, target.id, request.signal, target.build),
          ]));
      const latest = snapshot();
      if (request.signal.aborted || api.datasetId !== current.id || latest.query.toString() !== state.query.toString()
        || latest.detail.build_id !== left.build_id || latest.detail.data_version !== left.data_version
        || latest.detail.entry.entity_id !== left.entry.entity_id || left.profile !== right.profile
        || (!isNameOnlyCatalog(choice) && !["available", "partial"].includes(right.entry.availability))
        || (!isNameOnlyCatalog(current) && !["available", "partial"].includes(left.entry.availability))) {
        throw new Error("Changed selection");
      }
      const zh = nameKey(left.entry.name_zh), en = nameKey(left.entry.name_en);
      const otherZh = nameKey(right.entry.name_zh), otherEn = nameKey(right.entry.name_en);
      if (target.namesake && !stillNamesakes(left, right)) {
        throw new Error("Name changed");
      }
      if (target.relation === "citing" && !mentionsOriginal(left, right, current, choice)) {
        throw new Error("Citation changed");
      }
      if (replacementVersion && !replacementConfirmed(current, choice, left, right, replacementVersion)) {
        throw new Error("Replacement changed");
      }
      const first = readingSide(current, left, leftQuery);
      const second = readingSide(choice, right, rightQuery);
      const ready: ReadingPair | undefined = first && second && [first, second];
      if (requested && (!ready || !samePair(requested, ready) || !allowedPair(options, requested, choice)
        || (pair && !saved(pair)))) {
        throw new Error("Reading selection changed");
      }
      const ids = selected.length > 1 ? selected : [current.id, choice.id];
      const zhDiff = zh && otherZh && zh !== otherZh;
      const enDiff = en && otherEn && en !== otherEn;
      const source = {
        detail: left, choice: current, query: new URLSearchParams(first?.query ?? leftQuery),
        linkSelection: pair && onlyCurrent(options) ? [current.id] : ids,
      };
      const other = { detail: right, choice, query: new URLSearchParams(second?.query ?? rightQuery) };
      const stillReading = () => !signal.aborted && panel.contains(area) && api.datasetId === current.id
        && snapshot().query.toString() === state.query.toString() && (!ready || allowedPair(options, ready, choice));
      let swapped = view?.swapped ?? false;
      const render = (previous?: ReadingView) => {
        const a = swapped ? other : source;
        const b = swapped ? source : other;
        area.replaceChildren(readTogether(a, b, ids, a.query, b.query));
        if (ready) area.querySelectorAll<HTMLAnchorElement>(".world-reading__entry").forEach((link, index) => {
          registerReadingLink(api, link, () => {
            if (!stillReading() || (pair && !saved(pair))) return;
            const query = new URLSearchParams(location.search);
            const scope = query.has("dataset") || query.has("datasets") ? selectedDatasets(query, []) : ["eldenring"];
            if (!scope.includes(current.id) || (scope.length > 1 && !scope.includes(choice.id))) return;
            const { basis, namesake, relation, previewCheck } = target;
            return {
              pair: ready, selected: scope, favorite: !!pair, listTop: scroll, panelTop,
              sourceQuery: serializeDetailState(parseDetailState(state.query)).toString(),
              target: { basis, namesake, relation, replacementVersion, previewCheck },
              view: readingView(area, panel, dialog, swapped, index),
            };
          });
        });
        if (replacementVersion) {
          basis.textContent = a.choice.id === "eldenring" ? t("右侧替换左侧", "Right replaces left")
            : t("左侧替换右侧", "Left replaces right");
        } else {
          basis.textContent = [target.basis, !target.relation && (zhDiff && enDiff ? t("中英文名均不同", "Both names differ")
            : zhDiff ? t("中文名不同", "Chinese names differ") : enDiff && t("英文名不同", "English names differ"))].filter(Boolean).join(" · ");
        }
        swap.setAttribute("aria-pressed", String(swapped));
        if (previous) restoreReadingView(area, panel, dialog, previous);
      };
      swap.hidden = false;
      swap.onclick = () => {
        if (!stillReading() || (pair && !saved(pair))) return;
        const previous = readingView(area, panel, dialog, swapped);
        swapped = !swapped;
        render(previous);
      };
      if (ready && allowedPair(options, ready, choice)) {
        let stored = saved(ready);
        const mark = () => {
          pin.textContent = stored ? t("移除常用", "Remove pair") : t("存为常用", "Save pair");
        };
        pin.hidden = false;
        mark();
        pin.onclick = () => {
          if (!stillReading()) return;
          if (stored) {
            if (!favorites.forget(ready)) {
              pin.textContent = t("移除失败，重试", "Retry removal");
              return;
            }
            if (pair) {
              back.click();
              return;
            }
          } else {
            if (!saveReadingPair(ready)) {
              pin.textContent = t("本机保存失败，重试", "Retry saving");
              return;
            }
            favorites.show(ready, choice, right);
          }
          stored = !stored;
          mark();
        };
      }
      render(view);
    } catch {
      if (signal.aborted || active !== request || !panel.contains(area)) return;
      status.textContent = replacementVersion
        ? t("未能核对替换关系，原词条已保留。", "Could not verify this replacement. Your entry is unchanged.")
        : t("未能核对词条和档位，原词条已保留。", "Could not verify entries or settings. Your entry is unchanged.");
      area.append(button(t("重试", "Retry"), () => void read()));
    } finally {
      request.abort();
      if (active === request) active = undefined;
    }
  };
  const begin = (action: HTMLButtonElement, details?: PairDetails, resume?: ReadingResume) => {
    if (signal.aborted || api.datasetId !== current.id || !list.contains(action)) return;
    trigger = action;
    scroll = resume?.listTop ?? list.scrollTop;
    panelTop = resume?.panelTop ?? panel.scrollTop;
    dialog.classList.add("same-name-lookup--reading");
    panel.replaceChildren(heading, bar, area);
    panel.scrollTop = 0;
    update();
    observer.observe(list, { childList: true, subtree: true });
    back.focus({ preventScroll: true });
    void read(details, resume?.view);
  };
  const pick = (target: Target) => {
    const action = button(t("并读", "Read together"), () => begin(action), "button button--secondary world-reading__open");
    picks.set(action, target);
    action.setAttribute("aria-label", [action.textContent, readingLibraryName(target.choice), target.name].join(" · "));
    return action;
  };
  const picker = node("div", "world-reading__picker");
  if (offerHomeReadingPreview(opening.get(api), options, picker, pick)) opening.delete(api);
  const favorites = savedTargets(options, targets, pick, begin);
  picker.append(favorites.block);
  list.prepend(picker);
  const candidates = (resumed?: Target) => {
    void favorites.load();
    picker.append(suggestedTargets(options, targets, pick, resumed));
    const references = modCitations(api, current, snapshot().detail, targets, selected, signal,
      (choice, build, id, name) => pick({ choice, build, id, name, relation: "citing", basis: "Mod 改动引用了原版词条" }));
    if (references) picker.append(references);
    const searchable = targets.filter(choice => choice.capabilities?.catalog !== false);
    if (searchable.length) picker.append(nameSearch(options, searchable, pick));
  };
  const returning = restoring.get(api);
  let resumed: Target | undefined;
  if (!returning) candidates();
  return {
    deferLookup(pump: () => void) {
      if (!returning) return false;
      const action = restoreTarget(returning.resume, returning.details);
      if (!action) {
        dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
        return true;
      }
      startLookup = () => { candidates(resumed); pump(); };
      begin(action, returning.details, returning.resume);
      return true;
    },
    openReplacement(dataset: string, id: string) {
      if (signal.aborted || api.datasetId !== current.id || !list.isConnected || !dialog.open) return false;
      const matches = [...list.querySelectorAll<HTMLButtonElement>(".world-reading__open")].filter(action => {
        const item = picks.get(action);
        return item?.replacementVersion && item.choice.id === dataset && item.id === id;
      });
      if (matches.length !== 1 || !matches[0]) return false;
      begin(matches[0]);
      return true;
    },
    sameName(choice: DatasetChoice, row: CatalogRow, build: string | undefined, hint: string) {
      if (!targets.includes(choice)) return;
      if (resumed?.namesake && resumed.choice.id === choice.id && resumed.id === row.id && resumed.build === build) return;
      return pick({ choice, id: row.id, build, hint, namesake: true, name: displayEntryNames(row.name, row.name_en).primary,
        basis: t("同名并读 · 未确认对应关系", "Same name · identity unconfirmed") });
    },
  };

  function restoreTarget(resume: ReadingResume, details: PairDetails) {
    const { pair, favorite } = resume;
    const choice = targets.find(item => item.id === pair[1].dataset);
    if (!choice || !dialog.open || !allowedPair(options, pair, choice)
      || serializeDetailState(parseDetailState(snapshot().query)).toString() !== resume.sourceQuery) return;
    if (favorite) return favorites.show(pair, choice, details[1]);
    const name = readingPairTitle(details[1])!;
    resumed = {
      ...resume.target, choice, name, id: pair[1].id, build: pair[1].build, previewPair: pair,
      async preview(request) {
        const verified = await verifyReturn(api, resume, request);
        if (!verified) throw new Error("Reading selection changed");
        return verified;
      },
    };
    const action = pick(resumed);
    const row = node("div", "world-reading__suggestion");
    const label = node("div");
    label.append(node("small", "muted", readingLibraryName(choice) + " · " + resumed.basis), node("strong", "", name));
    row.append(label, action);
    picker.prepend(row);
    return action;
  }
}
