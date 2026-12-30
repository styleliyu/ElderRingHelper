import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { datasetShortName } from "../dataset-selection";
import { button, element as node } from "../dom";
import { statContext } from "../entry-detail/entry-summary";
import {
  bounded, loadReadingPair, readingPairTitle, requestHomeReadingPair, sameEdition, samePair, saved, saveReadingPair,
  selectedReadingPairs, type ReadingPair,
} from "../entry-detail/reading-pairs";
import { internalGuideText } from "../entry-detail/source-links";
import { detailHash, parseDetailState } from "../entry-detail/state";
import { t } from "../i18n";
import { selectionHref } from "../router";
import "./reading-pairs.css";

const PREVIEW_SIZE = 2;
// Links can share a left-hand entry. Keep the pair behind an opaque key for this page session only.
const pairKeys = new Map<string, ReadingPair>();
function homePairKey(pair: ReadingPair) {
  for (const [key, item] of pairKeys) if (samePair(pair, item)) return key;
  const key = "home-pair-" + crypto.getRandomValues(new Uint32Array(3)).join("-");
  pairKeys.set(key, pair);
  return key;
}

function sideLabel(choice: DatasetChoice, detail: EntryDetailResponse, side: ReadingPair[number]) {
  const title = readingPairTitle(detail);
  const { context, affinity, upgradeLevel } = parseDetailState(new URLSearchParams(side.query));
  const settings = statContext({ context: context || null, affinity, upgrade_level: upgradeLevel });
  if (!title || internalGuideText(settings)) return;
  return { title, caption: [datasetShortName(choice), settings].filter(Boolean).join(" · ") };
}

export async function loadReadingPairs(
  host: HTMLElement, api: ApiClient, books: DatasetChoice[], ids: string[], signal: AbortSignal,
  input: HTMLInputElement, pressed: () => EventTarget | null | undefined,
) {
  host.hidden = true;
  if (signal.aborted || ids.length < 2 || !ids.includes(api.datasetId)) return;
  const owner = api.datasetId;
  const book = (side: ReadingPair[number]) => books.find(item => ids.includes(item.id) && sameEdition(side, item));
  const current = () => !signal.aborted && api.datasetId === owner;
  const pairs = selectedReadingPairs(ids);
  const list = node("ul");
  const load = async (pair: ReadingPair) => {
    const left = book(pair[0]), right = book(pair[1]);
    if (!left || !right || !current()) return;
    const request = new AbortController();
    const stop = () => request.abort();
    signal.addEventListener("abort", stop, { once: true });
    try {
      const [a, b] = await bounded(request, loadReadingPair(api, pair, left, right, request.signal));
      if (!current() || request.signal.aborted) return;
      const first = sideLabel(left, a, pair[0]), second = sideLabel(right, b, pair[1]);
      if (first && second) return { pair, first, second };
    } finally {
      request.abort();
      signal.removeEventListener("abort", stop);
    }
  };

  const rows = [];
  for (let i = 0; i < pairs.length && current(); i += 3) {
    const group = await Promise.allSettled(pairs.slice(i, i + 3).map(load));
    for (const result of group) if (result.status === "fulfilled" && result.value) rows.push(result.value);
  }
  if (!current()) return;
  list.id = "home-reading-pairs";
  const toggle = button("", undefined, "home-pairs-more");
  toggle.setAttribute("aria-controls", list.id);
  let expanded = history.state?.homePairsOpen === true;
  let returnRow: HTMLLIElement | undefined;
  function showRows() {
    const items = [...list.querySelectorAll("li")];
    toggle.hidden = items.length <= PREVIEW_SIZE;
    if (toggle.hidden) expanded = false;
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.textContent = expanded ? t("收起", "Show less") : t("全部并读", "View all");
    toggle.setAttribute("aria-label", expanded ? t("收起常用并读", "Show fewer saved pairs")
      : t("查看全部常用并读", "View all saved pairs"));
    // A new save can push the return target down while the reader is away.
    const preview = items.slice(0, PREVIEW_SIZE);
    if (returnRow?.parentElement === list && !preview.includes(returnRow)) preview[PREVIEW_SIZE - 1] = returnRow;
    for (const item of items) item.hidden = !expanded && !preview.includes(item);
  }
  toggle.onclick = event => {
    if (!current() || !toggle.isConnected || toggle.hidden || (event.detail && pressed() !== toggle)) return;
    expanded = !expanded;
    showRows();
    history.replaceState({ ...history.state, homePairsOpen: expanded }, "");
  };
  for (const { pair, first, second } of rows) {
    const available = () => current() && pair.every(book) && saved(pair);
    if (!available()) continue;
    const row = node("li");
    const open = node("a");
    const key = homePairKey(pair);
    open.dataset.homePairKey = key;
    if (history.state?.homeView?.key === key) returnRow = row;
    open.href = selectionHref(pair[0].dataset, ids, detailHash(pair[0].id, parseDetailState(new URLSearchParams(pair[0].query))));
    const labels = first.title === second.title
      ? [{ title: first.title, caption: first.caption + " / " + second.caption }] : [first, second];
    const names = labels.map(side => side.title + " · " + side.caption).join(" / ");
    open.setAttribute("aria-label", t("继续并读", "Reopen pair") + " · " + names);
    for (const { title, caption } of labels) {
      const label = node("span");
      label.append(node("strong", "", title), node("small", "", caption));
      open.append(label);
    }
    const remove = button(t("移除", "Remove"));
    remove.setAttribute("aria-label", t("移除常用并读", "Remove saved pair") + " · " + names);
    const hide = () => {
      const index = [...list.querySelectorAll("li")].filter(item => !item.hidden).indexOf(row);
      pairKeys.delete(key);
      row.remove();
      if (returnRow === row) returnRow = undefined;
      showRows();
      if (!list.childElementCount) {
        host.hidden = true;
        host.replaceChildren();
        host.dispatchEvent(new Event("resume-empty", { bubbles: true }));
      }
      const visible = list.querySelectorAll<HTMLAnchorElement>("li:not([hidden]) > a");
      const next = visible[index] ?? visible[index - 1];
      (next ?? input).focus();
      const state = history.state;
      if (state?.homeView?.key === key) {
        const homeView = next ? { key: next.dataset.homePairKey, top: next.getBoundingClientRect().top } : undefined;
        history.replaceState({ ...state, homePairsOpen: expanded, homeView }, "");
      } else if (state?.homePairsOpen && !expanded) {
        history.replaceState({ ...state, homePairsOpen: false }, "");
      }
    };
    open.onclick = event => {
      if (row.hidden || !row.isConnected || !available()) {
        event.preventDefault();
        if (!row.hidden && current() && row.isConnected) hide();
        return;
      }
      if (!event.defaultPrevented && !event.button && !event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey) {
        requestHomeReadingPair(api, pair, open.href);
      }
    };
    remove.onclick = event => {
      if (!current() || row.hidden || !row.isConnected || (event.detail && pressed() !== remove)) return;
      if (saveReadingPair(pair, true)) hide();
      else remove.textContent = t("重试移除", "Retry removal");
    };
    row.append(open, remove);
    list.append(row);
  }
  if (!list.childElementCount) return;
  showRows();
  const line = node("div", "wiki-home__line");
  line.append(node("h2", "", t("常用并读", "Saved pairs")), toggle);
  host.append(line, list);
  host.hidden = false;
}
