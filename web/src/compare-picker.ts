import { button, element, statusElement } from "./dom";
import type { ApiClient } from "./api/client";
import type { EntryImage } from "./api/types";
import type { CompareSlot } from "./compare-state";
import { entryThumbnail } from "./components/entry-image";
import { isEn, t } from "./i18n";
import { entryLabel, readableEntryText } from "./saved-label";
import type { CatalogResponse } from "./search/catalog";

interface Candidate {
  id: string;
  name: string;
  name_en?: string | null;
  type: string;
  image?: EntryImage | null;
  disambiguation_hint?: string | null;
  disambiguation_hint_en?: string | null;
}

interface PickerOptions {
  side: 0 | 1;
  dataset: () => string;
  client: (dataset: string) => ApiClient;
  allowedTypes: () => string[];
  typeLabel: (type: string) => string;
  open: () => void;
  select: (slot: CompareSlot) => void;
}

async function candidates(
  api: ApiClient, query: string, types: string[], signal: AbortSignal,
): Promise<Candidate[]> {
  if (!query || typeof api.search !== "function") {
    if (typeof api.catalog !== "function") return [];
    const data = await api.catalog<CatalogResponse>({ query, types, scope: "all", offset: 0, limit: 12 }, signal);
    return data.items ?? [];
  }
  const response = await api.search({ query, entity_types: types, limit: 12, include_facets: false }, signal);
  return response.groups.flatMap(group => group.results.map(result => ({
    id: result.article_entity_id || result.entity_id,
    name: result.article_name || result.display_name,
    type: result.entity_type,
    name_en: result.name_en,
    disambiguation_hint: result.disambiguation_hint,
    disambiguation_hint_en: result.disambiguation_hint_en,
    image: result.image,
  })));
}

let sequence = 0;

export function comparisonPicker(options: PickerOptions) {
  const root = element("div", "compare-picker");
  const input = element("input", "compare-picker__input");
  input.type = "search";
  input.autocomplete = "off";
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-label", options.side ? t("搜索右侧词条", "Search right entry") : t("搜索左侧词条", "Search left entry"));
  input.setAttribute("aria-autocomplete", "list");
  const list = element("ul", "compare-picker__results");
  list.id = "compare-options-" + ++sequence;
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", t("可选词条", "Matching entries"));
  input.setAttribute("aria-controls", list.id);
  root.append(input, list);

  let controller: AbortController | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let active = -1;
  let compositing = false;

  function show(open: boolean): void {
    if (open) {
      options.open();
      const { top, bottom } = input.getBoundingClientRect();
      const above = top - Math.max(0, document.querySelector(".site-header")?.getBoundingClientRect().bottom ?? 0);
      const below = innerHeight - bottom;
      list.style.bottom = above > below ? "100%" : "";
      list.style.maxHeight = `min(22rem, ${Math.max(above, below) - 6}px)`;
    }
    list.hidden = !open;
    input.setAttribute("aria-expanded", String(open));
    input.removeAttribute("aria-activedescendant");
    list.querySelector('[aria-selected="true"]')?.setAttribute("aria-selected", "false");
    active = -1;
  }

  function close(): void {
    clearTimeout(timer);
    timer = undefined;
    show(false);
  }

  function reset(clear = false): void {
    close();
    controller?.abort();
    controller = undefined;
    if (clear) input.value = "";
    list.replaceChildren();
  }

  function status(message: string) {
    const row = statusElement("li", "compare-picker__status muted", message);
    list.replaceChildren(row);
    return row;
  }

  function result(item: Candidate, dataset: string): HTMLLIElement {
    const li = element("li");
    li.setAttribute("role", "presentation");
    const button = element("button");
    button.type = "button";
    button.tabIndex = -1;
    button.id = list.id + "-item-" + list.childElementCount;
    button.className = "compare-picker__option";
    button.setAttribute("role", "option");
    button.setAttribute("aria-selected", "false");
    const label = entryLabel(item.id, item.name, item.name_en);
    button.value = label;
    const thumb = entryThumbnail(item.image, label, "compact", dataset);
    if (thumb) button.append(thumb);
    const title = element("span", "compare-picker__name", label);
    const meta = element("span", "compare-picker__meta muted");
    const hint = isEn() ? item.disambiguation_hint_en ?? item.disambiguation_hint : item.disambiguation_hint;
    meta.textContent = [options.typeLabel(item.type), readableEntryText(hint, item.id)].filter(Boolean).join(" · ");
    button.append(title, meta);
    button.onmousedown = event => event.preventDefault();
    button.onclick = () => {
      if (dataset !== options.dataset() || !list.contains(button)) return;
      options.select({ dataset, id: item.id, type: item.type, label });
    };
    li.append(button);
    return li;
  }

  async function search(): Promise<void> {
    reset();
    const dataset = options.dataset();
    if (!dataset) return;
    const current = new AbortController();
    controller = current;
    const types = options.allowedTypes();
    show(true);
    status(t("正在查找…", "Searching…"));
    try {
      const matches = await candidates(options.client(dataset), input.value.trim(), types, current.signal);
      if (current.signal.aborted || dataset !== options.dataset()) return;
      list.replaceChildren();
      const seen = new Set<string>();
      for (const item of matches) {
        if (!item.id || seen.has(item.id) || !types.includes(item.type)) continue;
        seen.add(item.id);
        list.append(result(item, dataset));
        if (seen.size >= 10) break;
      }
      if (!seen.size) status(t("没有匹配的同类词条，换个名字或资料库试试。", "No matching entries of this type. Try another name or dataset."));
    } catch {
      if (current.signal.aborted) return;
      const retry = button(t("重试", "Retry"), search);
      retry.tabIndex = -1;
      retry.onmousedown = event => event.preventDefault();
      status(t("暂时无法查找。", "Search failed.")).append(retry);
    } finally {
      if (controller === current) controller = undefined;
    }
  }

  function schedule(): void {
    reset();
    if (!compositing) timer = setTimeout(() => void search(), 220);
  }

  input.addEventListener("compositionstart", () => { compositing = true; reset(); });
  input.addEventListener("compositionend", () => { compositing = false; schedule(); });
  input.oninput = schedule;
  input.onfocus = input.onclick = () => {
    if (!list.hidden || compositing || timer !== undefined) return;
    if (list.childElementCount) show(true);
    else void search();
  };
  input.onkeydown = event => {
    if (event.isComposing || compositing) return;
    if (event.key === "Escape" && (!list.hidden || timer !== undefined)) {
      event.preventDefault();
      close();
      return;
    }
    if (event.key === "Tab") { close(); return; }
    if (!["Enter", "ArrowDown", "ArrowUp"].includes(event.key)) return;
    event.preventDefault();
    const choices = [...list.querySelectorAll<HTMLButtonElement>(".compare-picker__option")];
    if (event.key === "Enter") {
      if (list.hidden || !choices.length) return controller ? show(true) : void search();
      if (active >= 0) return choices[active]!.click();
      const exact = choices.filter(choice => choice.value === input.value.trim());
      if (exact.length < 2) return (exact[0] ?? choices[0]!).click();
      active = choices.indexOf(exact[0]!) - 1;
    }
    if (list.hidden && !list.childElementCount) { void search(); return; }
    if (list.hidden) show(true);
    if (!choices.length) return;
    choices[active]?.setAttribute("aria-selected", "false");
    active = event.key === "ArrowUp" ? (active <= 0 ? choices.length : active) - 1 : (active + 1) % choices.length;
    const choice = choices[active]!;
    choice.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", choice.id);
    choice.scrollIntoView?.({ block: "nearest" });
  };

  show(false);
  return {
    root, input, close, reset,
    prefill(value: string): void {
      reset();
      input.value = value;
      if (document.activeElement === input) void search();
      else input.focus();
    },
  };
}
