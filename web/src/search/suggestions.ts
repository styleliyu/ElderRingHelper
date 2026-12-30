import { element } from "../dom";
import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntrySuggestions } from "../api/types";
import type { TopicCollections } from "../api/wiki-topics";
import { entryThumbnail } from "../components/entry-image";
import { entrySigil } from "../components/sigil";
import { datasetFullName, datasetReferenceLabel, datasetShortName, datasetVersion } from "../dataset-selection";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { topicAccess, topicLookup } from "../home/topic-suggestions";
import { collectionHash } from "../home/topics";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { playerName, playerText } from "./player-display";
import "./suggestions.css";

let nextMenu = 0;

/** A name jump is deliberately separate from submitting a full, filtered search. */
export function attachSuggestions(
  host: HTMLElement, client: Pick<ApiClient, "suggestions">, ids: string[], choices: () => DatasetChoice[],
  destination?: (item: EntrySuggestions["items"][number]) => string | undefined,
  libraryRequest?: Promise<TopicCollections | undefined>,
): () => void {
  const input = host.querySelector<HTMLInputElement>(":is(.search-bar,.map-search) [name=query]");
  const bar = input?.closest<HTMLElement>(".search-bar,.map-search");
  const form = input?.form;
  if (!input || !bar || !form || !ids.length || (!client.suggestions && !libraryRequest)) return () => {};

  const lifetime = new AbortController();
  const access = libraryRequest && !destination ? topicAccess(ids, choices()) : undefined;
  const allowed = () => !!access && !lifetime.signal.aborted && access === topicAccess(ids, choices());
  const topics = libraryRequest?.then(data => allowed() ? topicLookup(data) : undefined).catch(() => undefined);
  const limit = Math.min(12, Math.max(8, ids.length));
  const list = element("div", "suggestions__list");
  list.id = "entry-suggestions-" + ++nextMenu;
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", destination ? t("在地图查找", "Find on map")
    : access ? t("直接打开词条或专题", "Open an entry or topic") : t("直接打开词条", "Open an entry"));
  const menu = element("div", "suggestions");
  menu.hidden = true;
  const label = element("div", "suggestions__label");
  const status = element("span", "suggestions__status");
  label.append(element("strong", "", destination ? t("在地图查找", "Find on map")
    : t("直接打开", access ? "Open directly" : "Open an entry")), status);
  menu.append(label, list);
  bar.append(menu);
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", list.id);
  input.setAttribute("aria-expanded", "false");
  const events = { signal: lifetime.signal };
  let timer: number | undefined;
  let route = location.href;
  let composing = false;
  let active = -1;
  let request: AbortController | null = null;
  let links: HTMLAnchorElement[] = [];

  const dismiss = () => {
    window.clearTimeout(timer);
    timer = undefined;
    request?.abort();
    request = null;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    menu.hidden = true;
    if (links.length) {
      links = [];
      list.replaceChildren();
    }
    active = -1;
  };
  const select = (index: number) => {
    links[active]?.setAttribute("aria-selected", "false");
    active = index;
    const current = links[active];
    if (!current) {
      input.removeAttribute("aria-activedescendant");
      return;
    }
    current.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", current.id);
    current.scrollIntoView?.({ block: "nearest" });
  };
  const append = (
    href: string, primary: string, detail: string, dataset: string, library?: DatasetChoice, icon?: HTMLElement | null,
  ) => {
    const option = element("a", "suggestions__option");
    option.id = list.id + "-" + links.length;
    option.tabIndex = -1;
    option.href = href;
    option.setAttribute("role", "option");
    option.setAttribute("aria-selected", "false");
    if (icon) {
      icon.setAttribute("aria-hidden", "true");
      option.append(icon);
    }
    const names = element("span", "suggestions__name");
    names.append(element("strong", "", primary), element("small", "muted", detail));
    option.append(names);
    if (ids.length > 1) {
      const name = library ? datasetShortName(library) : datasetReferenceLabel(dataset, ids.indexOf(dataset) + 1);
      const version = library ? datasetVersion(library) : "";
      const source = element("span", "suggestions__library");
      source.append(element("strong", "", name));
      if (version) source.append(element("small", "suggestions__edition", version));
      if (library) source.title = datasetFullName(library);
      option.append(source);
      option.setAttribute("aria-label", [primary, name, version, detail].filter(Boolean).join(" · "));
    }
    links.push(option);
    list.append(option);
    return option;
  };
  const reveal = (unavailable: Set<string>) => {
    if (!links.length || !menu.hidden) return;
    status.classList.toggle("is-unavailable", unavailable.size > 0);
    status.textContent = unavailable.size
      ? t("部分资料库暂不可用", "Some datasets are unavailable")
      : t("↑ ↓ 选择，回车打开 · 不选直接回车搜索", "↑ ↓ to select · Enter to open or search");
    menu.hidden = false;
    input.setAttribute("aria-expanded", "true");
    list.scrollTop = 0;
  };
  const show = async (response: EntrySuggestions, text: string, current: () => boolean) => {
    const seen = new Set<string>();
    const registry = new Map(choices().map(choice => [choice.id, choice]));
    const unavailable = new Set(response.unavailable?.filter(id => ids.includes(id)));
    for (const id of ids) if (registry.get(id)?.available === false) unavailable.add(id);
    for (const item of response.items) {
      const unique = item.dataset + "/" + item.id;
      if (!ids.includes(item.dataset) || unavailable.has(item.dataset) || seen.has(unique)
          || !item.id?.trim() || !item.name?.trim() || !item.type?.trim()) continue;
      const href = destination ? destination(item) : selectionHref(item.dataset, ids, entryHash(item.id));
      if (!href) continue;
      seen.add(unique);
      const { primary, secondary } = displayEntryNames(playerName(item.name), playerName(item.name_en));
      const hint = playerText(isEn() ? item.hint_en : item.hint) || secondary;
      const detail = [entryTypeLabel(item.type), hint].filter(Boolean).join(" · ");
      const icon = entryThumbnail(item.image, primary, "compact", item.dataset);
      append(href, primary, detail, item.dataset, registry.get(item.dataset), icon ?? (destination ? null : entrySigil(item.type)));
      if (links.length === limit) break;
    }
    // A late directory can append options without moving a selected entry or resetting the scroll position.
    reveal(unavailable);
    if (!topics || unavailable.has("eldenring") || !allowed()) return;
    const lookup = await topics;
    if (!lookup || !current() || !allowed()) return;
    for (const topic of lookup(text)) {
      const href = selectionHref("eldenring", ids, collectionHash(topic.slug));
      const option = append(href, t(topic.title, topic.title_en), t("专题", "Topic"), "eldenring", registry.get("eldenring"));
      option.onclick = option.onauxclick = (event: Event) => {
        if (!allowed() || !option.isConnected || location.href !== route || input.value.trim() !== text
          || !lookup(text).includes(topic)) event.preventDefault();
      };
    }
    reveal(unavailable);
  };

  const acceptsNames = () => !composing && document.activeElement === input
    && form.querySelector<HTMLSelectElement>("[name=mode]")?.value !== "visual";
  const schedule = (event?: Event) => {
    dismiss();
    const text = input.value.trim();
    if (!acceptsNames() || (event instanceof InputEvent && event.isComposing)
        || !/[\p{L}\p{N}]/u.test(text) || text.length > 200) return;
    route = location.href;
    const current = () => acceptsNames() && input.value.trim() === text && location.href === route;
    timer = window.setTimeout(async () => {
      timer = undefined;
      if (!current()) return;
      const pending = new AbortController();
      request = pending;
      const live = () => request === pending && current();
      try {
        let data: EntrySuggestions = { items: [], unavailable: [] };
        try {
          if (client.suggestions) data = await client.suggestions(text, ids, pending.signal);
        } catch (error) {
          if (!topics) throw error;
        }
        if (live()) await show(data, text, live);
      } catch {
        // A slow or older server must not interfere with submitting the search form.
        if (request === pending) dismiss();
      } finally {
        if (request === pending) request = null;
      }
    }, 165);
  };
  input.addEventListener("compositionstart", () => { composing = true; dismiss(); }, events);
  input.addEventListener("compositionend", () => { composing = false; schedule(); }, events);
  input.addEventListener("input", schedule, events);
  input.addEventListener("keydown", event => {
    if (event.defaultPrevented || composing || event.isComposing || event.keyCode === 229
        || event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return;
    if (event.key === "Escape" && (!menu.hidden || request || timer !== undefined)) {
      event.preventDefault();
      event.stopPropagation();
      dismiss();
    } else if (links.length && ["ArrowDown", "ArrowUp"].includes(event.key)) {
      event.preventDefault();
      if (event.key === "ArrowDown") select(active + 1 < links.length ? active + 1 : -1);
      else select(active === -1 ? links.length - 1 : active - 1);
    } else if (active >= 0 && (event.key === "Home" || event.key === "End")) {
      event.preventDefault();
      select(event.key === "Home" ? 0 : links.length - 1);
    } else if (event.key === "Enter" && active >= 0) {
      event.preventDefault();
      links[active]?.click();
    }
  }, events);
  bar.addEventListener("focusout", event => {
    if (event.relatedTarget instanceof Node && menu.contains(event.relatedTarget)) return;
    dismiss();
  }, events);
  // Keep focus on the combobox while the browser handles click, auxclick or the context menu.
  menu.addEventListener("mousedown", event => event.preventDefault(), events);
  document.addEventListener("pointerdown", event => {
    if (event.target !== input && event.target instanceof Node && !menu.contains(event.target)) dismiss();
  }, events);
  form.addEventListener("submit", dismiss, events);
  form.addEventListener("reset", dismiss, events);
  form.addEventListener("clearfilters", dismiss, events);
  form.addEventListener("filterschange", dismiss, events);
  form.addEventListener("change", event => {
    if (event.target instanceof HTMLSelectElement && event.target.name === "mode") dismiss();
  }, events);
  const routeChanged = () => { if (location.href !== route) dismiss(); };
  window.addEventListener("hashchange", routeChanged, events);
  window.addEventListener("popstate", routeChanged, events);
  window.addEventListener("pagehide", dismiss, events);
  return () => {
    lifetime.abort();
    dismiss();
    menu.remove();
    for (const attribute of ["role", "aria-autocomplete", "aria-controls", "aria-expanded"]) input.removeAttribute(attribute);
  };
}
