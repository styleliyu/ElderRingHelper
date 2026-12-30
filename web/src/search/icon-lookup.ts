import { button, element as node, textLink, statusElement } from "../dom";
import { temporaryFailure, type ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse, EntryLinks, EntrySuggestions, SkillLinkKind } from "../api/types";
import { entryThumbnail } from "../components/entry-image";
import { datasetReferenceLabel, datasetShortName, datasetVersion, isNameOnlyCatalog } from "../dataset-selection";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { displayEntryNames, isEn, localizedName, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { checkSkillOwners } from "./icon-pair";
import { refocusLookup, rememberLookup, takeLookup, type LookupView } from "./lookup-history";
import { MAX_OBJECTS, objectSelection, selectionResults, type CheckedObject } from "./object-selection";
import { playerText } from "./player-display";
import { relatedGroup, browseRelations, type RelationFilter } from "./relation-browser";
import { ownsEntry } from "./multi-icon-source";
import { canLookupEntry, canLookupTarget, canReadSkillLinks, reverseReads, supported, type ReverseGroup } from "./reverse-links";
import { canReadShared } from "./shared-relations";
import "./icon-lookup.css";

export { canLookupInLibrary } from "./reverse-links";

export type LookupApi = Partial<Pick<ApiClient, "datasetId" | "entryDetail" | "entryLinks" | "datasets" | "suggestions"
  | "entrySummaries" | "mapPage" | "providedItems" | "questRewards" | "questPlaces" | "enchantableWeapons"
  | "readTopic" | "crafting" | "localReader" | "weaponEffects" | "readingMentions">>;
export interface LookupTarget {
  owner: string;
  id: string;
  name: string;
  type: string;
  build?: string;
}
export interface ChooseObject {
  (target: LookupTarget, trigger: HTMLElement): void;
  accepts?: (owner: string, type: string) => boolean;
}

interface CropSelection {
  other?: LookupTarget;
  current: () => boolean;
}

interface LookupOptions {
  root: LookupApi;
  ids: string[];
  choices?: DatasetChoice[];
  client: (owner: string) => LookupApi;
  href: (owner: string, id: string) => string;
  direct?: boolean;
  known?: EntryDetailResponse;
  article?: HTMLElement;
  mentionsReady?: Promise<void>;
  selectedIds?: () => string[];
}

function entry(href: string, name: string) {
  return textLink(href, name, "icon-lookup__entry");
}

const noLinks = () => t("当前资料库暂无可核对的关联。", "No verified links in this library.");

export function confirmObject(target: LookupTarget, choose: ChooseObject, source = false) {
  const accepts = choose.accepts ?? supported;
  if (!accepts(target.owner, target.type) || !ownsEntry(target.owner, target.id, target.type)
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
  more: (cursor: string, limit?: number) => Promise<EntryLinks>, current: () => boolean) {
  const title = labelFor(target.type, request.kind);
  if (!request.items.length) {
    const section = node("div", "icon-lookup__group");
    section.dataset.kind = request.kind;
    section.append(node("strong", "", title), node("p", "muted", request.availability === "empty"
      ? t("当前没有符合条件的记录。", "No records match.") : t("当前资料不足。", "Not enough data.")));
    return section;
  }
  const cursors = new Set<string>(), ids = new Set<string>();
  let owners = new Map<string, string>(), skills = new Map<string, string>();
  function page(data: EntryLinks): ReverseGroup {
    const cursor = data.next_cursor;
    const received = ids.size + data.items.length;
    if (data.total !== request.total || !data.items.length || (cursor && cursors.has(cursor))
      || received > data.total || Boolean(cursor) !== (received < data.total)
      || data.items.some(row => ids.has(row.id)) || new Set(data.items.map(row => row.id)).size !== data.items.length) {
      throw new Error();
    }
    // A rejected page must leave the last good page and its retry cursor intact.
    const nextOwners = new Map(owners), nextSkills = new Map(skills);
    for (const row of data.items) checkSkillOwners(target, data.kind, row, nextOwners, nextSkills);
    owners = nextOwners;
    skills = nextSkills;
    if (cursor) cursors.add(cursor);
    for (const row of data.items) ids.add(row.id);
    return {
      kind: request.kind, title, total: request.total,
      rows: data.items.map(item => ({
        label: displayEntryNames(item.name, item.name_en).primary, href: href(target.owner, item.id),
      })),
      more: cursor ? async limit => page(await more(cursor, limit)) : undefined,
      all: request.direction === "in" && data.total > 4 ? {
        href: href(target.owner, target.id) + "?anchor=section-skill-links",
        label: t("在词条中查看全部", "See the full list in the entry"),
      } : undefined,
    };
  }
  return relatedGroup(page(request), current);
}

export function createIconLookup(options: LookupOptions) {
  const { root, ids, choices, client, href, direct } = options;
  const panel = node("div", "icon-lookup");
  const result = node("div", "icon-lookup__result");
  result.hidden = true;
  result.tabIndex = -1;
  const index = new Map(choices?.filter(choice => choice.available && !isNameOnlyCatalog(choice))
    .map(choice => [choice.id, choice]));
  const library = (owner: string) => {
    const book = index.get(owner);
    return book ? [datasetShortName(book), datasetVersion(book)].filter(Boolean).join(" · ") : datasetReferenceLabel(owner);
  };
  let active: AbortController | undefined;
  let query: AbortController | undefined;
  let last: HTMLElement | undefined;
  let recovery: HTMLElement | undefined;
  let changeCrop: (() => void) | undefined;
  let resetScope: () => void = () => clear();
  let selection: CheckedObject[] = [];
  let pin: ((entries: CheckedObject[], extend: boolean, start?: boolean) => void) | undefined;
  let selectedPair: HTMLElement | undefined;
  const items = node("div", "icon-lookup__candidates");
  const live = node("p", "muted");

  function reset() {
    selection = [];
    selectedPair?.remove();
    selectedPair = undefined;
    resetScope();
  }

  function clear(focus = false) {
    active?.abort();
    result.onclick = null;
    if (selectedPair) selectedPair.onclick = null;
    result.replaceChildren();
    result.hidden = true;
    items.hidden = false;
    if (focus && last?.isConnected) {
      const target = last.closest("details:not([open])")?.querySelector("summary") ?? last;
      target.focus({ preventScroll: true });
      target.scrollIntoView?.({ block: "nearest" });
    }
    last = undefined;
  }

  async function inspect(target: LookupTarget, trigger: HTMLElement, view?: LookupView, crops?: CropSelection,
    previous = selection, search: RelationFilter = view ?? {}) {
    if (trigger.classList.contains("icon-lookup-confirm") && (!trigger.isConnected || trigger.closest("section")?.inert)) return;
    const { owner, id, type, name, build } = target;
    const other = crops?.other;
    const partner = crops ? undefined : previous[0]?.item;
    const selected = () => ids.includes(owner) && (!options.selectedIds || options.selectedIds().includes(owner))
      && (!crops || crops.current());
    if (!selected() || (choices && !index.has(owner)) || !ownsEntry(owner, id, type)) return;
    if (crops && (!build?.trim() || (other && (other.owner !== owner || other.build !== build || other.id === id
      || other.type !== type || !ownsEntry(owner, other.id, type) || owner.endsWith("-guide")
      || (type !== "material" && type !== "skill"))))) return;
    clear();
    // Confirming a screenshot or an existing entry also supersedes a pending name search.
    items.hidden = items.contains(trigger);
    if (items.hidden || (query && !query.signal.aborted)) live.replaceChildren();
    query?.abort();
    last = trigger;
    const { signal } = active = new AbortController();
    const header = node("div", "icon-lookup__header");
    const subject = options.article ? node("strong", "", name) : entry(href(owner, id), name);
    subject.hidden = !name;
    if (other) {
      const pair = node("span");
      pair.append(subject, " + ", entry(href(owner, other.id), other.name));
      header.append(pair);
    } else header.append(subject);
    if (!direct || !options.known) header.append(button(t("收起", "Collapse"), () => clear(true)));
    const status = statusElement("p", "muted", t("正在核对词条…", "Checking entry…"));
    const scope = node("p", "muted");
    result.append(header, scope, status);
    result.ariaBusy = view || search.edited ? "true" : null;
    result.hidden = false;
    result.focus({ preventScroll: true });
    result.scrollIntoView?.({ block: "nearest", behavior: "instant" });
    const panes = [panel.closest("dialog"), panel.closest(".multi-icon-setup")];
    const scrollPositions = () => panes.map(pane => pane?.scrollTop);
    let expected = scrollPositions();
    // Later groups can push the first row below the fold. Leave a visible row or a manual scroll alone.
    function reveal() {
      if (view || document.activeElement !== result || panes.some((pane, i) => pane?.scrollTop !== expected[i])) return;
      const bottom = (result.querySelector("li") ?? result).getBoundingClientRect().bottom;
      if (!panes.some(pane => pane && bottom > pane.getBoundingClientRect().bottom)) return;
      result.scrollIntoView?.({ block: "start", behavior: "instant" });
      expected = scrollPositions();
    }
    try {
      if (partner && (partner.owner !== owner || partner.type !== type
        || previous.length >= MAX_OBJECTS || previous.some(pick => pick.item.id === id))) {
        status.textContent = t("请在同一资料库选择同类的另一条目。", "Choose another entry of the same type and library.");
        return;
      }
      const api = client(owner);
      const current = () => !signal.aborted && panel.isConnected && selected()
        && (api.datasetId === owner || (!api.datasetId && !crops && !view));
      if (!current() || !api.entryDetail) throw new Error();
      const choice = choices ? index.get(owner)
        : (await root.datasets?.(signal))?.datasets.find(item => item.id === owner && item.available);
      if (!current()) return;
      if (!choice) throw new Error();
      index.set(owner, choice);
      scope.textContent = [library(owner), entryTypeLabel(type)].filter(Boolean).join(" · ");
      if (!canLookupTarget(choice, type)) {
        status.textContent = noLinks();
        return;
      }
      const material = type === "material";
      const extend = !!direct && !!pin && !options.known && !crops && (material || type === "skill")
        && choice.capabilities?.detail === true && choice.capabilities.entry_links === true && canReadShared(api, owner);
      if (view?.additional && !extend) throw new Error();
      const verify = async (key: string, label = name) => {
        const known = options.known;
        const detail = known && known.entry?.entity_id === key && known.build_id === build && api.datasetId === owner
          ? known : await api.entryDetail!<EntryDetailResponse>(key, new URLSearchParams(), signal);
        if (!current() || detail.status !== "found" || detail.schema_version !== "entry-detail-v1" || detail.profile !== "local-full"
          || ("dataset_id" in detail && detail.dataset_id !== owner)
          || typeof detail.build_id !== "string" || !detail.build_id.trim() || (build !== undefined && detail.build_id !== build)
          || detail.entry?.entity_id !== key || detail.entry.entity_type !== type
          || !["available", "partial"].includes(detail.entry.availability)
          || (view && detail.data_version !== view.revision)) throw new Error();
        // Crops confirm a displayed name. A text search can legitimately start from an alias.
        if (crops && (typeof detail.data_version !== "string" || !detail.data_version.trim()
          || !label.trim() || localizedName(detail.entry.name_zh, detail.entry.name_en, "", "") !== label)) throw new Error();
        const pairable = api.datasetId === owner && !owner.endsWith("-guide") && (material
          ? choice.capabilities?.detail && detail.links?.crafting && api.crafting
          : type === "skill" && choice.capabilities?.entry_links && api.entryLinks);
        if ((view?.first && (!pairable || !pin)) || (other && !pairable)) throw new Error();
        const title = label && (!extend || (!detail.entry.name_zh && !detail.entry.name_en))
          ? label : displayEntryNames(detail.entry.name_zh, detail.entry.name_en).primary;
        const item = { owner, type, name: title, id: key, build: detail.build_id, revision: detail.data_version };
        return { detail, item, pairable };
      };
      const checked = await verify(id);
      const { detail, item, pairable } = checked;
      if (!current()) return;
      const prior = other ? [await verify(other.id, other.name)]
        : view?.first ? await Promise.all([view.first, ...(view.additional ?? [])].map(key => verify(key, "")))
          : previous;
      if (!current()) return;
      subject.textContent = item.name;
      subject.hidden = false;
      if (prior.length) {
        if (!pairable || (prior.length > 1 && !extend) || prior.some(pick =>
          pick.item.build !== item.build || pick.item.revision !== item.revision)) throw new Error();
        const members = other ? [checked, ...prior] : [...prior, checked];
        if (extend) {
          if (!selection.some(pick => pick.item.id === id)) pin!(members, true);
          header.remove();
          scope.remove();
        } else if (view?.first) pin!(prior, false);
        if (direct) rememberLookup(result, item, prior.map(pick => pick.item.id), false, selectedPair);
        const section = await selectionResults(members, api, signal, key => href(owner, key), current, status);
        if (!current() || !section) return;
        result.append(section);
        if (direct) await browseRelations(result, status, current, view, search);
        return;
      }
      if (direct) rememberLookup(result, item, [], !!options.known);
      if (pairable && pin) {
        const pair = button(material ? t("选另一材料查共同配方", "Find recipes with another material")
          : t("选另一战技查共同武器", "Find weapons for two skills"), () => { if (current()) pin!([checked], extend, true); });
        pair.classList.add("icon-lookup__pair-start");
        status.before(pair);
      }
      const direction = type === "weapon" || type === "shield" ? "out" : "in";
      const kinds: SkillLinkKind[] = type === "ash_of_war" ? ["ash_compatible"] : ["built_in", "ash_compatible"];
      const initialLimit = (kind: string) => view?.kind === kind ? Math.max(4, view.size) : 4;
      async function read(kind: SkillLinkKind, cursor?: string, limit = 100): Promise<EntryLinks> {
        const response = await api.entryLinks!(id, detail.build_id,
          { kind, direction, limit: Math.min(limit, 100), cursor }, signal);
        if (!current() || response.dataset_id !== owner || response.build_id !== detail.build_id
          || response.entity_id !== id || response.kind !== kind || response.direction !== direction
          || !response.items.every(item => ownsEntry(owner, item.id, item.entity_type))) throw new Error();
        return response;
      }
      const reads: Promise<HTMLElement[]>[] = [];
      if (detail.entry.detail_kind !== "ammo" && canReadSkillLinks(api, choice, type)) {
        for (const kind of kinds) {
          reads.push(read(kind, undefined, initialLimit(kind)).then(response => response.availability === "not_applicable"
            ? [] : [renderList(response, target, href, (cursor, limit) => read(kind, cursor, limit), current)]));
        }
      }
      const prefix = href(owner, id).split("#")[0];
      for (const pending of reverseReads({
        api, book: choice, detail, signal, current, article: detail === options.known ? options.article : undefined,
        mentionsReady: options.mentionsReady,
        providedLimit: initialLimit("provided"),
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
        if (!current()) return;
        slot.replaceWith(...sections);
        if (sections.length) reveal();
      }));
      if (!current()) return;
      if (direct) await browseRelations(result, status, current, view, search);
      if (!current()) return;
      status.textContent = "";
      if (groups.some(group => group.status === "rejected")) throw new Error();
      if (!result.querySelector(".icon-lookup__group")) status.textContent = noLinks();
    } catch (error) {
      if (signal.aborted || !panel.isConnected || !selected()) return;
      let message = t("未能核对全部关联。", "Some links could not be verified. ");
      if (temporaryFailure(error)) message = t("暂时无法读取。", "Temporarily unavailable. ");
      else if (partner || view?.first || other) {
        message = type === "material" ? t("资料不完整或版本不一致，无法核实共同配方。", "Cannot verify shared recipes for this edition. ")
          : t("资料不完整或版本不一致，无法核实共同武器。", "Cannot verify shared weapons for this edition. ");
      }
      status.replaceChildren(message,
        button(t("重试", "Retry"), () => {
          if (!signal.aborted && selected()) void inspect(target, trigger, view, crops, previous, search);
        }));
    } finally {
      if (crops && !signal.aborted && !selected()) clear();
      if (!signal.aborted && panel.isConnected && selected()) {
        result.ariaBusy = null;
        if (search.edited && document.activeElement === result) result.querySelector<HTMLInputElement>(".relation-filter input")?.focus();
        else if (view) refocusLookup(result, view);
        else reveal();
      }
    }
  }

  const choose = (target: LookupTarget, trigger: HTMLElement, view?: LookupView) => { void inspect(target, trigger, view); };
  choose.accepts = (owner: string, type: string) =>
    choices || index.has(owner) ? canLookupTarget(index.get(owner), type) : supported(owner, type);
  function canPair(owner: string, type: string) {
    if (owner.endsWith("-guide") || !choose.accepts(owner, type)) return false;
    const book = index.get(owner);
    if (type === "material") return (!book || !!book.capabilities?.detail) && !!(choices || root.crafting);
    return type === "skill" && (!book || !!book.capabilities?.entry_links) && !!(choices || root.entryLinks);
  }
  function inspectCrops(target: LookupTarget, trigger: HTMLElement, crops: CropSelection) {
    if (!crops.current()) return;
    reset();
    void inspect(target, trigger, undefined, crops);
  }
  if (root.suggestions) {
    const picker = node("details", "icon-lookup__picker");
    picker.open = Boolean(direct);
    const defaultTitle = direct ? t("选择词条", "Choose an entry") : t("按名称查关联", "Find links by name");
    const title = node("summary", "", defaultTitle);
    const input = node("input");
    input.type = "search";
    input.autocomplete = "off";
    input.placeholder = t("名称或别名", "Name or alias");
    input.setAttribute("aria-label", input.placeholder);
    input.maxLength = 200;
    const line = node("div", "icon-lookup__line");
    live.setAttribute("aria-live", "polite");
    let multiple = false;
    resetScope = () => {
      query?.abort();
      items.replaceChildren();
      live.replaceChildren();
      if (!selection.length) {
        multiple = false;
        picker.hidden = false;
        title.textContent = defaultTitle;
      }
      clear();
    };
    function remove(id: string) {
      const rest = selection.filter(pick => pick.item.id !== id);
      if (!rest.length || rest.length === selection.length) return;
      resetScope();
      pin!(rest, true);
      if (rest.length === 1) input.focus();
      else void inspect(rest.at(-1)!.item, input, undefined, undefined, rest.slice(0, -1));
    }
    pin = (entries, extend, start) => {
      if (start) resetScope();
      selection = entries;
      multiple = extend;
      const { owner, type } = entries[0]!.item;
      const material = type === "material";
      selectedPair?.remove();
      selectedPair = objectSelection(entries.map(pick => pick.item), library(owner), id => href(owner, id),
        () => { reset(); picker.open = true; input.focus(); }, extend ? remove : undefined);
      panel.prepend(selectedPair);
      picker.hidden = entries.length === MAX_OBJECTS;
      picker.open = true;
      title.textContent = material ? t("再选一种材料", "Pick another material") : t("再选一个战技", "Pick another skill");
      input.value = "";
      if (extend) {
        query?.abort();
        items.replaceChildren();
        items.hidden = false;
        live.replaceChildren();
      }
      if (start) input.focus();
    };
    if (!direct) {
      changeCrop = () => {
        if (!picker.open && !input.value && !items.childElementCount) return;
        reset();
        input.value = "";
        picker.open = false;
      };
      recovery = node("div", "icon-lookup__recovery");
      const byName = button(t("按名称查找", "Try a name instead"), () => {
        clear();
        picker.open = true;
        input.focus({ preventScroll: true });
        input.scrollIntoView?.({ block: "center" });
      });
      title.onclick = event => {
        if (!picker.open || !byName.isConnected || byName.closest("[hidden]")) return;
        event.preventDefault();
        picker.open = false;
        byName.focus();
      };
      recovery.append(byName, entry("#/feedback", t("建议补录", "Suggest a missing entry")));
    }
    function candidate(item: EntrySuggestions["items"][number]) {
      const { id, type, dataset: owner } = item;
      const name = displayEntryNames(item.name, item.name_en).primary;
      const row = node("div", "icon-lookup__option");
      const image = entryThumbnail(item.image, name, "compact", owner);
      const text = node("span");
      const hint = playerText(isEn() ? item.hint_en : item.hint);
      const detail = [library(owner), entryTypeLabel(type), hint].filter(Boolean).join(" · ");
      text.append(entry(href(owner, id), name), node("small", "muted", detail));
      if (image) row.append(image);
      row.append(text);
      if (choose.accepts(owner, type)) {
        const label = selection.length ? t("加入并查", "Add and check") : t("查关联", "Check links");
        const check = button(label, () => {
          if (items.contains(check) && !items.hidden) choose({ owner, id, type, name }, check);
        });
        check.setAttribute("aria-label", [label, name, detail].join(" · "));
        row.append(check);
      }
      return row;
    }
    async function find() {
      const text = input.value.trim();
      if (!text || !root.suggestions) { input.focus(); return; }
      if (selection.length >= MAX_OBJECTS) return;
      if (items.hidden) clear();
      query?.abort();
      const first = selection[0]?.item;
      const selected = options.selectedIds?.() ?? ids;
      const owners = ids.filter(id => (!first || first.owner === id) && selected.includes(id) && (!choices || index.has(id)));
      if (!owners.length) { live.textContent = t("请先选择一个资料库。", "Choose a library first."); return; }
      const { signal } = query = new AbortController();
      live.textContent = t("正在查找…", "Looking up entries…");
      try {
        const matches = await root.suggestions(text, owners, signal);
        if (signal.aborted || !panel.isConnected) return;
        const seen = new Set<string>();
        let duplicate = false;
        const rows = matches.items.filter(item => {
          const key = item?.dataset + "/" + item?.id;
          if (!item || (first && item.type !== first.type)
            || seen.has(key) || !owners.includes(item.dataset) || !ownsEntry(item.dataset, item.id, item.type)
            || typeof item.name !== "string" || !item.name.trim() || (item.name_en != null && typeof item.name_en !== "string")) return false;
          if (selection.some(pick => pick.item.id === item.id)) {
            duplicate = true;
            return false;
          }
          seen.add(key);
          return true;
        }).map(candidate);
        if (matches.unavailable.length && !rows.length) throw new Error();
        items.replaceChildren(...rows);
        if (!multiple) clear();
        if (rows.length) {
          live.textContent = t(`找到 ${rows.length} 条`, `Found ${rows.length}`);
        } else {
          live.textContent = duplicate ? t("该词条已选，请换个名称。", "Already selected. Try another name.")
            : t("没有找到候选，可换个名称。", "No candidates. Try another name.");
        }
        if (matches.unavailable.length) live.append(t(" 部分资料库未响应。", " Some libraries are unavailable."));
        if (!rows.length && !duplicate) live.append(" ", entry("#/feedback", t("建议补录", "Suggest a missing entry")));
      } catch {
        if (!signal.aborted) live.textContent = items.childElementCount
          ? t("查找失败，已保留上次候选。", "Search failed. Previous candidates are still shown.")
          : t("查找失败，请重试。", "Search failed. Try again.");
      } finally {
        if (query?.signal === signal) query = undefined;
      }
    }
    input.onkeydown = event => {
      if (event.key !== "Enter" || event.isComposing) return;
      event.preventDefault();
      void find();
    };
    input.oninput = () => {
      query?.abort();
      if (items.hidden) clear();
      live.textContent = items.childElementCount
        ? t("下方仍是上次查找的候选。", "Still showing candidates from your last search.") : "";
    };
    const findEntry = button(t("找词条", "Find entry"), () => void find());
    if (direct) findEntry.className = "button button--primary";
    line.append(input, findEntry);
    picker.append(title, line, live, items);
    panel.append(picker);
  }
  panel.append(result);
  const recipeClient = (owner: string, type = "material") => canPair(owner, type) ? client(owner) : undefined;
  return { panel, choose, canPair, recipeClient, inspectCrops, clear, recovery, changeCrop, resetScope: reset, dispose: reset };
}

export function entryLookupButton(api: ApiClient, book: DatasetChoice | undefined, detail: EntryDetailResponse,
  signal: AbortSignal, article?: HTMLElement, mentionsReady?: Promise<void>) {
  const { entry, build_id: build } = detail;
  if (!book?.available || book.id !== api.datasetId || signal.aborted
    || detail.status !== "found" || detail.schema_version !== "entry-detail-v1" || typeof build !== "string" || !build.trim()
    || !entry || !["available", "partial"].includes(entry.availability)
    || !ownsEntry(book.id, entry.entity_id, entry.entity_type) || !canLookupEntry(api, book, detail)) return null;
  const name = displayEntryNames(entry.name_zh ?? "", entry.name_en).primary;
  return lookupTrigger(api, [book], signal, {
    known: detail, article, mentionsReady, target: { owner: book.id, name, id: entry.entity_id, type: entry.entity_type, build },
  });
}

export function objectLookupButton(api: ApiClient, choices: DatasetChoice[], signal: AbortSignal) {
  return lookupTrigger(api, choices, signal);
}

const visits = new Map<string, LookupView>();
const visitKey = () => (window.navigation?.currentEntry?.key ?? history.state?.p10Navigation ?? "") + location.href;

function lookupTrigger(api: ApiClient, choices: DatasetChoice[], signal: AbortSignal,
  source?: Pick<LookupOptions, "known" | "article" | "mentionsReady"> & { target: LookupTarget }) {
  const visit = visitKey();
  const title = source ? t("查关联", "Check links") : t("以物查关联", "Find links by entry");
  const trigger = button(source ? title : t("以物查关联", "Find links"), () => open());
  function open(view?: LookupView) {
    if (signal.aborted || trigger.getAttribute("aria-expanded") === "true") return;
    trigger.setAttribute("aria-expanded", "true");
    const ids = choices.map(book => book.id);
    const dialog = node("dialog", "icon-dialog icon-lookup-dialog");
    if (view?.scrollable || view?.filter !== undefined) dialog.dataset.scrollable = "";
    dialog.setAttribute("aria-label", title);
    const lookup = createIconLookup({
      root: source ? {} : api, choices, ids, direct: true, ...source,
      client: owner => api.forDataset(owner),
      href: (owner, id) => source ? entryHash(id) : selectionHref(owner, ids, entryHash(id)),
    });
    let disposed = false;
    function close() {
      if (disposed) return;
      disposed = true;
      unbind();
      trigger.setAttribute("aria-expanded", "false");
      lookup.dispose();
      if (dialog.open && typeof dialog.close === "function") dialog.close();
      dialog.remove();
      // A second Back has no history marker. Only carry an open dialog across navigation.
      if (view && signal.aborted && visit !== visitKey()) {
        visits.set(visit, view);
        if (visits.size > 12) visits.delete(visits.keys().next().value!);
      }
      if (!signal.aborted) {
        trigger.focus({ preventScroll: true });
        trigger.scrollIntoView?.({ block: "nearest", behavior: "instant" });
      }
    }
    const header = node("div", "icon-lookup__header");
    header.append(node("h2", "", title), button(t("关闭", "Close"), close));
    dialog.append(header);
    if (!source) dialog.append(node("p", "muted", t("查物品来源与用途。多选材料查共同配方，多选战技查适配武器。",
      "Find sources and uses. Combine materials for recipes or skills for compatible weapons.")));
    dialog.append(lookup.panel);
    const unbind = bindIconDialog(dialog, signal, close);
    // The home page restores its own links independently of the modal's scroll position.
    (trigger.closest(".wiki-home, form, .entry-nav-bar") ?? trigger).after(dialog);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    if (view) lookup.choose({ ...view, name: "" }, dialog.querySelector("input") ?? trigger, view);
    else if (source) lookup.choose(source.target, trigger);
    else dialog.querySelector("input")?.focus();
  }
  if (history.state?.iconLookup || visits.has(visit)) queueMicrotask(() => {
    if (signal.aborted || !trigger.isConnected) return;
    const view = takeLookup(choices, source?.target, visits.get(visit));
    visits.delete(visit);
    if (view && (!view.additional || canReadShared(api.forDataset(view.owner), view.owner))) open(view);
  });
  trigger.className = source ? "button button--quiet icon-entry-lookup" : "button button--secondary icon-lookup-trigger";
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  return trigger;
}

export function bindIconDialog(dialog: HTMLDialogElement, signal: AbortSignal | undefined, dismiss: () => void) {
  signal?.addEventListener("abort", dismiss, { once: true });
  window.addEventListener("pagehide", dismiss, { once: true });
  dialog.addEventListener("close", dismiss, { once: true });
  dialog.addEventListener("cancel", event => { event.preventDefault(); dismiss(); });
  // A touch click can land on a new result after the pressed row was replaced.
  const pressed = new Map<number, Element | null>();
  const action = (event: PointerEvent) => event.target instanceof Element
    ? event.target.closest("a,button,input,label,summary") : null;
  dialog.addEventListener("pointerdown", event => {
    if (event.pointerType !== "touch") return;
    if (event.isPrimary) pressed.clear();
    pressed.set(event.pointerId, action(event));
  }, true);
  dialog.addEventListener("pointercancel", event => pressed.delete(event.pointerId), true);
  dialog.addEventListener("click", event => {
    if (!event.detail) return;
    const start = pressed.get(event.pointerId);
    pressed.delete(event.pointerId);
    if (start !== undefined && start !== action(event)) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);
  dialog.addEventListener("click", event => {
    if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey && event.button === 0
      && event.target instanceof Element && event.target.closest("a.result-link, a.icon-lookup__entry")) queueMicrotask(dismiss);
  });
  return () => {
    signal?.removeEventListener("abort", dismiss);
    window.removeEventListener("pagehide", dismiss);
    dialog.removeEventListener("close", dismiss);
  };
}
