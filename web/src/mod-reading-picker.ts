import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import { datasetShortName } from "./dataset-selection";
import { element } from "./dom";
import { requestHomeReadingPair, sameEdition, sameSide, type ReadingPair } from "./entry-detail/reading-pairs";
import { t } from "./i18n";
import { entryHash, selectionHref } from "./router";
import "./mod-reading-picker.css";

export interface ModReadingOption {
  book: DatasetChoice;
  side: ReadingPair[number];
  name: string;
}

// The link URL identifies only the left article, and can also belong to a preset card.
const visits = new Map<string, ReadingPair>();
const visitKey = (manual: boolean) => (manual ? "chosen-" : "preset-") + history.state?.p10Navigation;
export function savedMechanicPair(manual: boolean) {
  const key = visitKey(manual);
  if (history.state?.homeView?.key === key) return visits.get(key);
}

export function modReadingPicker(
  api: ApiClient, ids: string[], options: ModReadingOption[], current: () => boolean,
  check: (book: DatasetChoice, detail: EntryDetailResponse) => boolean, manual = false,
) {
  if (options.length < 2 || new Set(options.map(item => item.book.id)).size !== options.length) return;
  const bar = element("div", "mod-reading-picker");
  const open = element("a", "button button--secondary", t("并读所选", "Read together"));
  const fixed = options.length === 2;
  const select = (label: string) => {
    const field = element("select");
    field.setAttribute("aria-label", label);
    field.append(new Option(label, ""));
    for (const { book, name } of options) {
      field.append(new Option(datasetShortName(book) + " · " + name, book.id));
    }
    field.onchange = update;
    return field;
  };
  const left = select(t("左侧资料库", "Left library"));
  const right = select(t("右侧资料库", "Right library"));
  const saved = savedMechanicPair(manual);
  const key = visitKey(manual);
  if (saved?.every(side => options.some(option => sameSide(option.side, side)))) {
    left.value = saved[0].dataset;
    right.value = saved[1].dataset;
    open.dataset.homePairKey = key;
  }
  function selection() {
    const a = fixed ? options[0] : options.find(item => item.book.id === left.value);
    const b = fixed ? options[1] : options.find(item => item.book.id === right.value);
    if (!a || !b || a.book.id === b.book.id || !current()) return;
    if (![a, b].every(item => ids.includes(item.book.id) && sameEdition(item.side, item.book))) return;
    return [a, b] as const;
  }
  function update() {
    for (const option of left.options) option.disabled = !!option.value && option.value === right.value;
    for (const option of right.options) option.disabled = !!option.value && option.value === left.value;
    const pair = selection();
    if (!pair) {
      open.removeAttribute("href");
      open.removeAttribute("aria-label");
      open.setAttribute("aria-disabled", "true");
      return;
    }
    const [a, b] = pair;
    open.removeAttribute("aria-disabled");
    open.href = selectionHref(a.book.id, ids, entryHash(a.side.id));
    if (fixed) open.textContent = t("并读", "Read together") + " · " + datasetShortName(a.book) + " / " + datasetShortName(b.book);
    open.setAttribute("aria-label", [open.textContent, a.name, b.name].join(" · "));
  }
  open.onclick = event => {
    const pair = selection();
    if (!pair || !open.isConnected || open.getAttribute("href") !== selectionHref(pair[0].book.id, ids, entryHash(pair[0].side.id))) {
      event.preventDefault();
      update();
      return;
    }
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const sides: ReadingPair = [pair[0].side, pair[1].side];
    open.dataset.homePairKey = key;
    visits.set(key, sides);
    if (visits.size > 8) visits.delete(visits.keys().next().value!);
    requestHomeReadingPair(api, sides, open.href, check);
  };
  if (!fixed) bar.append(left, right);
  bar.append(open, element("small", "muted",
    t(manual ? "自选的两项未必对应。" : "主题相同，机制未必一一对应。", "These mechanics may differ.")));
  update();
  return bar;
}
