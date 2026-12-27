import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse, EntryLinks, EntrySuggestions, SkillLinkKind } from "../api/types";
import { entryThumbnail } from "../components/entry-image";
import { datasetReferenceLabel, datasetShortName, datasetVersion } from "../dataset-selection";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { displayEntryNames, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { commonLinks, type PairTarget } from "./icon-pair";
import { ownsEntry } from "./multi-icon-source";
import { canLookupTarget, reverseReads, skillTarget, supported, type ReverseGroup } from "./reverse-links";
import "./icon-lookup.css";

export { canLookupInLibrary } from "./reverse-links";

export type LookupApi = Partial<Pick<ApiClient, "datasetId" | "entryDetail" | "entryLinks" | "datasets" | "suggestions"
  | "entrySummaries" | "mapPage" | "providedItems" | "questRewards" | "questPlaces" | "enchantableWeapons"
  | "readTopic" | "crafting">>;
export interface LookupTarget {
  owner: string;
  id: string;
  name: string;
  type: string;
  build?: string;
}
export type ChooseObject = (target: LookupTarget, trigger: HTMLElement) => void;

interface LookupOptions {
  root: LookupApi;
  ids: string[];
  choices?: DatasetChoice[];
  client: (owner: string) => LookupApi;
  href: (owner: string, id: string) => string;
  direct?: boolean;
  known?: EntryDetailResponse;
  selectedIds?: () => string[];
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", text?: string) {
  const el = document.createElement(tag);
  el.className = className;
  if (text) el.textContent = text;
  return el;
}

function button(label: string, run: () => void) {
  const el = node("button", "button button--quiet", label);
  el.type = "button";
  el.onclick = run;
  return el;
}

function entry(href: string, name: string) {
  const a = node("a", "icon-lookup__entry", name);
  a.href = href;
  return a;
}

export function confirmObject(target: LookupTarget, choose: ChooseObject, source = false) {
  if (!supported(target.owner, target.type) || !ownsEntry(target.owner, target.id, target.type)
    || !target.name.trim() || typeof target.build !== "string" || !target.build.trim()) return;
  const action = source ? t("查当前词条关联", "Check this entry’s links") : t("确认并查关联", "Confirm and check links");
  const check = button(action, () => choose(target, check));
  check.classList.add("icon-lookup-confirm");
  check.setAttribute("aria-label", [action, datasetReferenceLabel(target.owner), target.name].join(" · "));
  return check;
}

function labelFor(type: string, kind: SkillLinkKind) {
  if (type === "skill" || type === "ash_of_war") {
    return kind === "built_in" ? t("自带此战技", "Default skill on") : t("可安装此战灰", "Compatible equipment");
  }
  return kind === "built_in" ? t("自带战技", "Default skill") : t("可通过战灰安装的战技", "Skills available via ashes");
}

function renderList(request: EntryLinks, target: LookupTarget, href: LookupOptions["href"],
  more: (cursor: string) => Promise<EntryLinks>, signal: AbortSignal) {
  const section = node("div", "icon-lookup__group");
  const label = labelFor(target.type, request.kind);
  const total = request.total === 0 && request.availability !== "empty" ? "" : " · " + request.total;
  section.append(node("strong", "", label + total));
  if (!request.items.length) {
    section.append(node("p", "muted", request.availability === "empty"
      ? t("当前没有符合条件的记录。", "No records match.") : t("当前资料不足。", "Not enough data.")));
    return section;
  }
  const list = node("ul");
  const seen = new Set<string>();
  function append(data: EntryLinks) {
    for (const item of data.items) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      const row = node("li");
      row.append(entry(href(target.owner, item.id), displayEntryNames(item.name, item.name_en).primary));
      list.append(row);
    }
  }
  append(request);
  section.append(list);
  let cursor = request.next_cursor;
  if (cursor) {
    const moreLabel = t("查看更多", "Show more");
    const next = button(moreLabel, async () => {
      if (!cursor || signal.aborted) return;
      next.disabled = true;
      try {
        const data = await more(cursor);
        if (signal.aborted || !section.isConnected) return;
        if (data.total !== request.total || !data.items.length || data.next_cursor === cursor) throw new Error();
        const last = list.lastElementChild;
        append(data);
        cursor = data.next_cursor;
        next.hidden = !cursor;
        next.textContent = moreLabel;
        last?.nextElementSibling?.querySelector("a")?.focus();
      } catch {
        if (!signal.aborted) next.textContent = t("加载失败，重试", "Load failed. Retry");
      } finally {
        next.disabled = false;
      }
    });
    const controls = node("div", "icon-lookup__more");
    controls.append(next);
    if (request.direction === "in") controls.append(entry(href(target.owner, target.id) + "?anchor=section-skill-links",
      t("在词条中查看全部", "See the full list in the entry")));
    section.append(controls);
  }
  return section;
}

function relatedGroup(group: ReverseGroup, current: () => boolean) {
  const section = node("div", "icon-lookup__group icon-lookup__related");
  const list = node("ul");
  const controls = node("div", "icon-lookup__more");
  const rows = [...group.rows];
  const total = group.total ?? rows.length;
  section.append(node("strong", "", group.title + " · " + total), list, controls);
  let more = group.more;
  const label = t("查看更多", "Show more");
  const next = button(label, async () => {
    if (!current() || next.disabled) return;
    next.disabled = true;
    try {
      if (!rows.length && more) {
        const page = await more();
        if (!current()) return;
        if (page.total !== total || !page.rows.length) throw new Error();
        rows.push(...page.rows);
        more = page.more;
      }
      const last = list.lastElementChild;
      append(12);
      last?.nextElementSibling?.querySelector("a")?.focus();
    } catch {
      if (current()) next.textContent = t("加载失败，重试", "Load failed. Retry");
    } finally {
      next.disabled = false;
    }
  });
  function append(limit: number) {
    for (const { label, href, note, related } of rows.splice(0, limit)) {
      const row = node("li");
      row.append(entry(href, label));
      if (note) row.append(node("small", "muted", note));
      if (related?.length) {
        const links = node("div", "icon-lookup__also");
        for (const item of related) links.append(entry(item.href, item.label));
        row.append(links);
      }
      list.append(row);
    }
    next.textContent = label;
    next.hidden = !rows.length && !more;
    controls.hidden = next.hidden && !group.all;
  }
  append(4);
  controls.append(next);
  if (group.all) controls.append(entry(group.all.href, group.all.label));
  return section;
}

export function createIconLookup(options: LookupOptions) {
  const { root, ids, choices, client, href, direct } = options;
  const panel = node("div", "icon-lookup");
  const result = node("div", "icon-lookup__result");
  result.hidden = true;
  result.tabIndex = -1;
  const index = new Map(choices?.filter(choice => choice.available).map(choice => [choice.id, choice]));
  const library = (owner: string) => {
    const book = index.get(owner);
    return book ? [datasetShortName(book), datasetVersion(book)].filter(Boolean).join(" · ") : datasetReferenceLabel(owner);
  };
  let active: AbortController | undefined;
  let query: AbortController | undefined;
  let last: HTMLElement | undefined;
  let recovery: HTMLElement | undefined;
  let resetScope: () => void = () => clear();
  let first: PairTarget | undefined;
  let pin: ((item: PairTarget) => void) | undefined;
  const selectedPair = node("div", "icon-lookup__recovery icon-lookup__pair");

  function reset() {
    first = undefined;
    selectedPair.remove();
    resetScope();
  }

  function clear(focus = false) {
    active?.abort();
    result.replaceChildren();
    result.hidden = true;
    if (focus && last?.isConnected) {
      last.focus({ preventScroll: true });
      last.scrollIntoView?.({ block: "nearest" });
    }
    last = undefined;
  }

  async function inspect(target: LookupTarget, trigger: HTMLElement) {
    const { owner, id, type, name, build } = target;
    const partner = first;
    const selected = () => ids.includes(owner) && (!options.selectedIds || options.selectedIds().includes(owner));
    if (!selected() || (choices && !index.has(owner)) || !ownsEntry(owner, id, type)) return;
    clear();
    last = trigger;
    const { signal } = active = new AbortController();
    const header = node("div", "icon-lookup__header");
    header.append(entry(href(owner, id), name));
    if (!direct || !options.known) header.append(button(t("收起", "Collapse"), () => clear(true)));
    const status = node("p", "muted", t("正在核对词条…", "Checking entry…"));
    status.setAttribute("role", "status");
    const scope = node("p", "muted", [library(owner), entryTypeLabel(type)].filter(Boolean).join(" · "));
    result.append(header, scope, status);
    result.hidden = false;
    result.focus({ preventScroll: true });
    result.scrollIntoView?.({ block: "nearest" });
    if (partner && (partner.owner !== owner || partner.type !== type || partner.id === id)) {
      status.textContent = t("请在同一资料库选择同类的另一条目。", "Choose another entry of the same type and library.");
      return;
    }
    try {
      const api = client(owner);
      const current = () => !signal.aborted && panel.isConnected && selected() && (!api.datasetId || api.datasetId === owner);
      if (!current() || !api.entryDetail) throw new Error();
      const choice = choices ? index.get(owner)
        : (await root.datasets?.(signal))?.datasets.find(item => item.id === owner && item.available);
      if (!current()) return;
      if (!choice) throw new Error();
      index.set(owner, choice);
      scope.textContent = [library(owner), entryTypeLabel(type)].filter(Boolean).join(" · ");
      if (!canLookupTarget(choice, type)) {
        status.textContent = t("此处暂无可核对的反查资料，打开词条查看详情。", "No verified links here. Open the entry for details.");
        return;
      }
      const known = options.known;
      const detail = known && known.entry?.entity_id === id && known.build_id === build && api.datasetId === owner
        ? known : await api.entryDetail<EntryDetailResponse>(id, new URLSearchParams(), signal);
      if (!current()) return;
      if (detail.status !== "found" || detail.schema_version !== "entry-detail-v1" || detail.profile !== "local-full"
        || typeof detail.build_id !== "string" || !detail.build_id.trim()
        || (build !== undefined && detail.build_id !== build) || detail.entry?.entity_id !== id || detail.entry.entity_type !== type
        || !["available", "partial"].includes(detail.entry.availability)) {
        throw new Error();
      }
      const material = type === "material";
      const pairable = api.datasetId === owner && !owner.endsWith("-guide") && (material
        ? choice.capabilities?.detail && detail.links?.crafting && api.crafting
        : type === "skill" && choice.capabilities?.entry_links && api.entryLinks);
      const item = { ...target, build: detail.build_id, revision: detail.data_version };
      if (partner) {
        if (!pairable) throw new Error();
        status.textContent = t("正在核对双方的全部记录…", "Checking both complete lists…");
        const group = await commonLinks(partner, item, api, signal, key => href(owner, key));
        if (!current()) return;
        if (!group.rows.length) {
          status.textContent = material ? t("已收录的配方没有同时使用这两种材料。", "No recorded recipe uses both materials.")
            : t("已收录的武器中没有两种战技都能装的。", "No recorded weapon accepts both alternatives.");
          return;
        }
        status.textContent = material ? t("配方可能还需其他材料或制作笔记。", "Recipes may require other materials or cookbooks.")
          : t("每把武器均可分别安装这两种战技，一次只能选一种。", "Each weapon accepts either skill, one at a time.");
        result.append(relatedGroup(group, current));
        return;
      }
      if (pairable && pin) {
        const pair = button(material ? t("选另一材料查共同配方", "Find recipes with another material")
          : t("选另一战技查共同武器", "Find weapons for two skills"), () => pin!(item));
        pair.classList.add("icon-lookup__pair-start");
        status.before(pair);
      }
      const direction = type === "weapon" || type === "shield" ? "out" : "in";
      const kinds: SkillLinkKind[] = type === "ash_of_war" ? ["ash_compatible"] : ["built_in", "ash_compatible"];
      async function read(kind: SkillLinkKind, cursor?: string) {
        const response = await api.entryLinks!(id, detail.build_id,
          { kind, direction, limit: cursor ? 12 : 4, cursor }, signal);
        if (!current() || response.dataset_id !== owner || response.build_id !== detail.build_id
          || response.entity_id !== id || response.kind !== kind || response.direction !== direction
          || !response.items.every(item => ownsEntry(owner, item.id, item.entity_type))) throw new Error();
        return response;
      }
      const reads: Promise<HTMLElement[]>[] = [];
      if (skillTarget(type) && !owner.endsWith("-guide") && choice.capabilities?.entry_links && api.entryLinks) {
        for (const kind of kinds) reads.push(read(kind).then(response => response.availability === "not_applicable"
          ? [] : [renderList(response, target, href, cursor => read(response.kind, cursor), signal)]));
      }
      const prefix = href(owner, id).split("#")[0];
      for (const pending of reverseReads({
        api, book: choice, detail, signal, current,
        href: (target, anchor) => href(owner, target) + (anchor ? "?anchor=" + encodeURIComponent(anchor) : ""),
        page: hash => prefix + hash,
      })) {
        reads.push(pending.then(groups => groups.filter(group => group.rows.length).map(group => relatedGroup(group, current))));
      }
      status.textContent = t("正在核对关联…", "Checking links…");
      const groups = await Promise.allSettled(reads.map(async pending => {
        const slot = document.createComment("links");
        result.append(slot);
        const sections = await pending;
        if (current()) slot.replaceWith(...sections);
      }));
      if (!current()) return;
      if (groups.some(group => group.status === "rejected")) throw new Error();
      status.textContent = "";
      if (!result.querySelector(".icon-lookup__group")) {
        status.textContent = t("当前资料库暂无可核对的关联，可打开词条查看详情。", "No verified links in this library. Open the entry for details.");
      }
    } catch {
      if (signal.aborted || !panel.isConnected) return;
      status.replaceChildren(partner
        ? t("资料不完整或版本不一致，无法确认交集。", "Incomplete or mismatched records. Cannot verify common results. ")
        : t("未能核对全部关联。", "Some links could not be verified. "),
        button(t("重试", "Retry"), () => void inspect(target, trigger)));
    }
  }

  const choose: ChooseObject = (target, trigger) => { void inspect(target, trigger); };
  if (root.suggestions) {
    const picker = node("details", "icon-lookup__picker");
    picker.open = Boolean(direct);
    const title = node("summary", "", t("按名称选择已有词条", "Choose a known entry by name"));
    const input = node("input");
    input.type = "search";
    input.autocomplete = "off";
    input.placeholder = t("输入名称或别名", "Name or alias");
    input.setAttribute("aria-label", input.placeholder);
    input.maxLength = 200;
    const line = node("div", "icon-lookup__line");
    const items = node("div", "icon-lookup__candidates");
    const live = node("p", "muted");
    live.setAttribute("aria-live", "polite");
    resetScope = () => {
      query?.abort();
      items.replaceChildren();
      live.replaceChildren();
      clear();
    };
    pin = item => {
      resetScope();
      first = item;
      selectedPair.replaceChildren(
        node("strong", "", library(item.owner)), entry(href(item.owner, item.id), item.name),
        node("span", "", item.type === "material" ? t("再选一种材料", "Pick another material") : t("再选一个战技", "Pick another skill")),
        button(t("取消组合", "Cancel pair"), () => { reset(); input.focus(); }),
      );
      panel.prepend(selectedPair);
      picker.open = true;
      input.value = "";
      input.focus();
    };
    if (!direct) {
      recovery = node("div", "icon-lookup__recovery");
      recovery.append(button(t("改用名称查找", "Try a name instead"), () => {
        clear();
        picker.open = true;
        input.focus({ preventScroll: true });
        input.scrollIntoView?.({ block: "center" });
      }), entry("#/feedback", t("建议补录", "Suggest a missing entry")));
    }
    function candidate(item: EntrySuggestions["items"][number]) {
      const { id, type, dataset: owner } = item;
      const name = displayEntryNames(item.name, item.name_en).primary;
      const row = node("div", "icon-lookup__option");
      const image = entryThumbnail(item.image, name, "compact", owner);
      const text = node("span");
      text.append(entry(href(owner, id), name), node("small", "muted", [library(owner), entryTypeLabel(type)].join(" · ")));
      if (image) row.append(image);
      row.append(text);
      if (choices ? canLookupTarget(index.get(owner), type) : supported(owner, type)) {
        const label = first ? t("查交集", "Find shared") : t("查关联", "Check links");
        const check = button(label, () => choose({ owner, id, type, name }, check));
        check.setAttribute("aria-label", [label, library(owner), name].join(" · "));
        row.append(check);
      }
      return row;
    }
    async function find() {
      const text = input.value.trim();
      if (!text || !root.suggestions) { input.focus(); return; }
      query?.abort();
      const { signal } = query = new AbortController();
      live.textContent = t("正在查找…", "Looking up entries…");
      const selected = options.selectedIds?.() ?? ids;
      const owners = ids.filter(id => (!first || first.owner === id) && selected.includes(id) && (!choices || index.has(id)));
      if (!owners.length) { live.textContent = t("请先选择一个资料库。", "Choose a library first."); return; }
      try {
        const matches = await root.suggestions(text, owners, signal);
        if (signal.aborted || !panel.isConnected) return;
        const seen = new Set<string>();
        const rows = matches.items.filter(item => {
          const key = item?.dataset + "/" + item?.id;
          if (!item || (first && (item.type !== first.type || item.id === first.id))
            || seen.has(key) || !owners.includes(item.dataset) || !ownsEntry(item.dataset, item.id, item.type)
            || typeof item.name !== "string" || !item.name.trim() || (item.name_en != null && typeof item.name_en !== "string")) return false;
          seen.add(key);
          return true;
        }).map(candidate);
        if (matches.unavailable.length && !rows.length) throw new Error();
        items.replaceChildren(...rows);
        clear();
        live.textContent = rows.length ? t("请选择资料库和词条。", "Choose a library and an entry.")
          : t("没有找到候选，可换个名称。", "No candidates. Try another name.");
        if (matches.unavailable.length) live.append(t(" 部分资料库未响应。", " Some libraries are unavailable."));
        if (!rows.length) live.append(" ", entry("#/feedback", t("建议补录", "Suggest a missing entry")));
      } catch {
        if (!signal.aborted) live.textContent = items.childElementCount
          ? t("查找失败，已保留上次候选。", "Search failed. Previous candidates are still shown.")
          : t("查找失败，请重试。", "Search failed. Try again.");
      }
    }
    input.onkeydown = event => {
      if (event.key !== "Enter" || event.isComposing) return;
      event.preventDefault();
      void find();
    };
    input.oninput = () => {
      query?.abort();
      live.textContent = items.childElementCount
        ? t("下方仍是上次查找的候选。", "Still showing candidates from your last search.") : "";
    };
    line.append(input, button(t("找词条", "Find entry"), () => void find()));
    picker.append(title, line, live, items);
    panel.append(picker);
  }
  panel.append(result);
  return { panel, choose, clear, recovery, resetScope: reset, dispose: reset };
}

export function entryLookupButton(api: ApiClient, book: DatasetChoice | undefined, detail: EntryDetailResponse, signal: AbortSignal) {
  const { entry, build_id: build } = detail;
  if (!book?.available || book.id !== api.datasetId || signal.aborted
    || detail.status !== "found" || detail.schema_version !== "entry-detail-v1" || typeof build !== "string" || !build.trim()
    || !entry || !["available", "partial"].includes(entry.availability)
    || !canLookupTarget(book, entry.entity_type) || !ownsEntry(book.id, entry.entity_id, entry.entity_type)) return null;
  const name = displayEntryNames(entry.name_zh ?? "", entry.name_en).primary;
  return lookupTrigger(api, [book], signal, {
    detail, target: { owner: book.id, name, id: entry.entity_id, type: entry.entity_type, build },
  });
}

export function objectLookupButton(api: ApiClient, choices: DatasetChoice[], signal: AbortSignal) {
  return lookupTrigger(api, choices, signal);
}

function lookupTrigger(api: ApiClient, choices: DatasetChoice[], signal: AbortSignal,
  source?: { target: LookupTarget; detail: EntryDetailResponse }) {
  const title = source ? t("查关联", "Check links") : t("以物查关联", "Find links by entry");
  const trigger = button(source ? title : t("以物查关联", "Find links"), () => {
    if (signal.aborted || trigger.getAttribute("aria-expanded") === "true") return;
    trigger.setAttribute("aria-expanded", "true");
    const ids = choices.map(book => book.id);
    const dialog = node("dialog", "icon-dialog icon-lookup-dialog");
    dialog.setAttribute("aria-label", title);
    const lookup = createIconLookup({
      root: source ? {} : api, choices, ids, direct: true, known: source?.detail,
      client: owner => api.forDataset(owner),
      href: (owner, id) => source ? entryHash(id) : selectionHref(owner, ids, entryHash(id)),
    });
    let disposed = false;
    function close() {
      if (disposed) return;
      disposed = true;
      signal.removeEventListener("abort", close);
      window.removeEventListener("pagehide", close);
      trigger.setAttribute("aria-expanded", "false");
      lookup.dispose();
      if (dialog.open && typeof dialog.close === "function") dialog.close();
      dialog.remove();
      if (!signal.aborted) trigger.focus({ preventScroll: true });
    }
    const header = node("div", "icon-lookup__header");
    header.append(node("h2", "", title), button(t("关闭", "Close"), close));
    dialog.append(header);
    if (!source) dialog.append(node("p", "muted", t("选物品查获取与用途，选人物、敌人或地点查物品，也可以查战技与适配武器。",
      "Find sources and uses for an item, items from people, enemies or places, or weapons compatible with a skill.")));
    dialog.append(lookup.panel);
    signal.addEventListener("abort", close, { once: true });
    window.addEventListener("pagehide", close, { once: true });
    dialog.addEventListener("close", close, { once: true });
    dialog.addEventListener("cancel", event => { event.preventDefault(); close(); });
    closeOnNavigation(dialog, close);
    (trigger.closest("form, .entry-nav-bar") ?? trigger).after(dialog);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    if (source) lookup.choose(source.target, trigger);
    else dialog.querySelector("input")?.focus();
  });
  trigger.className = source ? "button button--quiet icon-entry-lookup" : "button button--secondary icon-lookup-trigger";
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  return trigger;
}

export function closeOnNavigation(dialog: HTMLDialogElement, dismiss: () => void) {
  dialog.addEventListener("click", event => {
    if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey && event.button === 0
      && event.target instanceof Element && event.target.closest("a.result-link, a.icon-lookup__entry")) queueMicrotask(dismiss);
  });
}
