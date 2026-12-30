import { element } from "../dom";
import type { ModItemFact, ModItemPreview } from "../api/types";
import { isEn, t } from "../i18n";
import { resolveRoute } from "../router";
import { cardFactText, playerName, playerText, showCardFact } from "./player-display";
import { CATALOG_SORTS, type SearchState } from "./state";

const VIEW_KEY = "elden-rag:catalog-layout:v1";
type Layout = "grid" | "list";

export function catalogSortSelect(state: SearchState, change: (sort: SearchState["sort"]) => void): HTMLSelectElement {
  const select = element("select", "catalog-sort");
  select.setAttribute("aria-label", t("目录排序", "Catalog order"));
  select.title = t("图鉴顺序优先显示有图标的词条", "Gallery order shows illustrated entries first");
  select.append(new Option(t("图鉴顺序", "Gallery order"), "default"));
  const zh = [
    new Option(t("中文名 · 字序 ↑", "Chinese name ↑"), "name_asc"),
    new Option(t("中文名 · 字序 ↓", "Chinese name ↓"), "name_desc"),
  ];
  const en = [
    new Option(t("英文名 · A–Z", "Name · A–Z"), "name_en_asc"),
    new Option(t("英文名 · Z–A", "Name · Z–A"), "name_en_desc"),
  ];
  select.append(...(isEn() ? [...en, ...zh] : [...zh, ...en]));
  select.value = state.sort ?? "default";
  select.onchange = () => change(CATALOG_SORTS.find(sort => sort === select.value));
  return select;
}

function savedLayout(): Layout {
  try {
    if (localStorage.getItem(VIEW_KEY) === "list") return "list";
  } catch { /* The current page still supports changing the layout. */ }
  return "grid";
}

export function catalogViewSwitch(results: HTMLElement): HTMLElement {
  const group = element("div", "catalog-view");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", t("词条布局", "Entry layout"));
  const select = (layout: Layout): void => {
    results.dataset.layout = layout;
    for (const button of group.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.layout === layout));
    }
  };
  for (const [layout, title] of [["grid", t("图鉴", "Grid")], ["list", t("列表", "List")]] as const) {
    const button = element("button");
    button.type = "button";
    button.dataset.layout = layout;
    button.textContent = title;
    button.onclick = () => {
      select(layout);
      try { localStorage.setItem(VIEW_KEY, layout); } catch { /* Storage is optional. */ }
    };
    group.append(button);
  }
  select(savedLayout());
  return group;
}

export function catalogTextKey(value: string): string {
  return value.normalize("NFKC").trim().replace(/\s+/gu, " ").replace(/ ?\/ ?/gu, "/").replace(/[‘’]/gu, "'").toLowerCase();
}

// Prefer a short stat, route or skill over another description of the same move.
const QUICK_FACTS = [
  "requirements", "skill", "fp cost", "acquisition", "how to obtain", "merchant location", "shop",
  "location", "drop", "starting gear", "starting class", "weapon", "armament type", "type",
  "weight", "piece weight", "cost", "unit price", "spell school", "memory slots", "slot", "version",
];

function alreadyDescribed(value: string, summary: string): boolean {
  const phrase = catalogTextKey(value).replace(/[.。!！]+$/u, "");
  if (!summary || phrase.length < 2 || /^[\d.]+$/u.test(phrase)) return false;
  if (summary.includes(phrase)) return true;
  const words = phrase.match(/[a-z]{3,}/g) ?? [];
  if (words.length < 2 || /\d/.test(phrase)) return false;
  const summaryWords = new Set(summary.match(/[a-z]{3,}/g));
  return words.every(word => summaryWords.has(word));
}

function showMatchedText(host: HTMLElement, value: string, query: string): void {
  const start = query ? value.toLowerCase().indexOf(query.toLowerCase()) : -1;
  if (start < 0) {
    host.textContent = value;
    return;
  }
  const prefix = [...value.slice(0, start)];
  const context = /[\u3400-\u9fff]/u.test(value) ? 8 : 18;
  const mark = element("mark", undefined, value.slice(start, start + query.length));
  host.append(value.length > context * 3 && prefix.length > context + 2 ? "…" + prefix.slice(-context).join("") : prefix.join(""),
    mark, value.slice(start + query.length));
}

function appendMatchedFact(host: HTMLElement, fact: ModItemFact, seen: Set<string>): boolean {
  if (!showCardFact(fact)) return false;
  const label = playerName(t(fact.label_zh, fact.label_en));
  const value = cardFactText(fact);
  if (!label || !value || seen.has(catalogTextKey(`${label} ${value}`))) return false;
  const route = resolveRoute(location.hash).route;
  const query = route.kind === "search" ? route.query.get("q")?.trim() ?? "" : "";
  const named = seen.has(catalogTextKey(query));
  const match = element("dl", "catalog-matched-fact");
  const term = element("dt", undefined, named ? label : t("匹配 · ", "Match · ") + label);
  const definition = element("dd");
  definition.title = value;
  // The place or required item often comes before a repeated entry name.
  const lead = query + "的" + label + "为";
  if (named && value.startsWith(lead)) definition.textContent = value.slice(lead.length).replace(/。$/u, "") || value;
  else showMatchedText(definition, value, named ? "" : query);
  match.append(term, definition);
  const english = cardFactText(fact, true);
  let full = label + " · " + value;
  if (!isEn() && english && english.length <= 42 && value.length <= 20
    && /[\u3400-\u9fff]/u.test(value) && /[a-z]/iu.test(english) && !/[.!?。！？]/u.test(english)
    && !seen.has(catalogTextKey(english)) && !catalogTextKey(value).includes(catalogTextKey(english))) {
    const alias = element("dd");
    alias.lang = "en";
    showMatchedText(alias, english, query);
    match.append(alias);
    full += " · " + english;
  }
  match.title = full;
  // The result link covers the whole card, including a clamped definition.
  const link = host.querySelector<HTMLAnchorElement>(".result-link");
  if (link) {
    if (!link.title) link.title = full;
    link.setAttribute("aria-description", full);
  }
  host.append(match);
  return true;
}

export function appendModPreview(host: HTMLElement, item: ModItemPreview, shown: string[] = []): void {
  const seen = new Set(shown.map(catalogTextKey));
  if (item.matched_fact && appendMatchedFact(host, item.matched_fact, seen)) return;
  const summary = playerText(t(item.summary_zh, item.summary_en));
  const summaryKey = summary && !seen.has(catalogTextKey(summary)) ? catalogTextKey(summary) : "";
  const limit = (summaryKey ? 1 : 2) - Number(Boolean(host.querySelector(".catalog-result-hint")));
  const facts = element("dl", "catalog-facts");
  const ranked = (item.facts ?? []).map(fact => {
    const priority = QUICK_FACTS.indexOf(catalogTextKey(fact.label_en));
    return { fact, priority: priority < 0 ? QUICK_FACTS.length : priority };
  }).sort((a, b) => a.priority - b.priority);
  for (const { fact, priority } of ranked) {
    if (facts.childElementCount >= limit) break;
    if (summaryKey && priority === QUICK_FACTS.length) continue;
    if (!showCardFact(fact)) continue;
    const label = playerName(t(fact.label_zh, fact.label_en));
    const value = cardFactText(fact);
    if (!label || !value || value.length > (isEn() ? 42 : 22) || seen.has(catalogTextKey(value))) continue;
    if (seen.has(catalogTextKey(`${label} ${value}`)) || alreadyDescribed(value, summaryKey)) continue;
    const pair = element("div");
    const term = element("dt", undefined, label);
    const definition = element("dd", undefined, value);
    pair.append(term, " ", definition);
    facts.append(pair);
    seen.add(catalogTextKey(`${label} ${value}`));
    if (!/^[\d.]+$/u.test(value)) seen.add(catalogTextKey(value));
  }
  if (facts.childElementCount) host.append(facts);
  if (summaryKey) {
    const excerpt = element("p", "catalog-summary", summary);
    host.append(excerpt);
  }
}
