import { button as makeButton, element as makeElement, statusElement, textLink } from "../dom";
import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, GuideLink } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import type { PanelHistory } from "../entry-reading";
import { displayEntryNames, ENTITY_TYPE_LABELS_EN, isEn, t } from "../i18n";
import { entryHash, resolveRoute } from "../router";
import { onSearchInput } from "../search/interaction";
import { ENTITY_TYPES } from "../search/state";
import { entryTypeLabel } from "./entry-controls";
import { guideRecipes, type Citation, type GuideListView, type GuideReading } from "./guide-recipes";
import { checkedGuideRecipe, hasText, isRecipeLink, verifiedGuideLinks } from "./guide-link-data";
import "./guide-links.css";

export const GUIDE_EXCERPT_ANCHOR = "guide-excerpt";
const FILTER_AT = 7;
const typeNames = new Map<string, string>(ENTITY_TYPES);
const verifiedTargets = new WeakMap<HTMLElement, { dataset: string; ids: Set<string> }>();
const visits = new Map<number, { lists: GuideListView[]; citations: boolean[] }>();
let nextVisit = Date.now();

export function relationLabel(link: GuideLink): string {
  const fromEquipment = link.direction === "outgoing";
  switch (link.kind) {
    case "default_skill":
      return fromEquipment ? t("自带战技", "Default skill") : t("自带此战技", "Comes with this skill");
    case "fixed_skill":
      return fromEquipment ? t("固定战技", "Fixed skill") : t("固定使用此战技", "Has this fixed skill");
    case "compatible_ash":
      return fromEquipment ? t("可装配战灰", "Compatible Ash of War") : t("可装配此战灰", "Can equip this Ash");
    default:
      return entryTypeLabel(link.entity_type);
  }
}

function appendQualifier(host: HTMLElement, link: GuideLink) {
  if (link.qualifier_zh && link.qualifier_en) {
    host.append(makeElement("p", "guide-link__scope", t(link.qualifier_zh, link.qualifier_en)));
  }
}

function cardFor(link: GuideLink, cite: Citation): HTMLElement {
  const card = makeElement("article", "guide-link");
  card.dataset.kind = link.kind;
  card.dataset.direction = link.direction;
  const badge = makeElement("span", "guide-link__kind", relationLabel(link));

  const other = textLink(entryHash(link.entity_id), t(link.name_zh, link.name_en), "text-link guide-link__target");
  const heading = makeElement("h3");
  heading.append(other, badge);
  card.append(heading);
  if (link.kind === "fixed_skill") {
    const fixed = makeElement("p", "guide-link__scope", t("此战技无法更换。", "This skill cannot be replaced."));
    card.append(fixed);
  }

  if (link.kind !== "related") appendQualifier(card, link);
  card.append(cite(link));
  return card;
}

function citation(link: GuideLink, entry: EntryDetailResponse["entry"], showExcerpt: () => void): HTMLDetailsElement {
  const current = displayEntryNames(entry.name_zh, entry.name_en).primary;
  const other = t(link.name_zh, link.name_en);
  const evidence = makeElement("details", "guide-link__evidence");
  const summary = makeElement("summary", undefined, t("引文", "Citation"));
  summary.setAttribute("aria-label", summary.textContent + " · " + other);
  evidence.append(summary);
  if (link.kind === "related") {
    const direction = makeElement("p");
    const names = link.direction === "outgoing" ? [current, other] : [other, current];
    direction.textContent = t("延伸阅读", "Further reading") + " · " + names.join(" → ");
    evidence.append(direction);
    appendQualifier(evidence, link);
  }
  const quote = makeElement("blockquote");
  quote.lang = isEn() ? "en" : "zh-CN";
  quote.textContent = t(link.evidence_zh, link.evidence_en);
  const local = link.evidence_id === entry.entity_id;
  const source = textLink(entryHash(link.evidence_id) + "?anchor=" + GUIDE_EXCERPT_ANCHOR,
    t("查看原文 · ", "Source entry · ") + (local ? current : other), "text-link guide-link__source");
  if (local) {
    source.addEventListener("click", event => {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      showExcerpt();
    });
  }
  evidence.append(quote, source);
  return evidence;
}

function key(text: string): string {
  return text.normalize("NFKC").toLowerCase().replace(/[\s\p{P}\p{S}]+/gu, "");
}

function relatedCards(rows: GuideLink[], cite: Citation, reading: GuideReading): HTMLElement {
  const list = makeElement("div", "guide-links__cards");
  const limit = rows.length >= FILTER_AT ? 5 : Math.max(5, rows.filter(link => link.kind !== "related").length);
  const cards = rows.map(link => cardFor(link, cite));
  list.append(...cards.slice(0, limit));
  if (cards.length <= limit) return list;
  const more = makeElement("details", "guide-links__more");
  const search = makeElement("input");
  let previousOpen = false;
  const saved = reading.list(() => ({ query: search.value, before: previousOpen, open: more.open }));
  previousOpen = !!saved?.before;
  const summary = makeElement("summary", undefined, t("更多相关词条", "More related entries"));
  const extraCards = makeElement("div", "guide-links__cards");
  extraCards.append(...cards.slice(limit));
  more.append(summary, extraCards);
  list.append(more);
  more.open = !!saved?.open;
  if (rows.length < FILTER_AT) return list;

  const tools = makeElement("div", "guide-links__tools");
  search.type = "search";
  search.className = "guide-links__filter";
  search.placeholder = t("按名称、类型或说明筛选", "Filter by name, type or note");
  search.setAttribute("aria-label", t("筛选相关词条", "Filter related entries"));
  search.autocomplete = "off";
  const count = statusElement("small", "guide-links__count");
  const clear = makeButton(t("清空", "Clear"), undefined, "button button--quiet guide-links__clear");
  clear.setAttribute("aria-label", t("清空相关词条筛选", "Clear related entry filter"));
  tools.append(search, clear, count);
  list.prepend(tools);

  const indexed = rows.map((link, i) => {
    const names = [key(link.name_zh), key(link.name_en)];
    const fields = [link.entity_type, relationLabel(link), entryTypeLabel(link.entity_type),
      typeNames.get(link.entity_type), ENTITY_TYPE_LABELS_EN[link.entity_type]].filter(hasText).map(key);
    const notes = [link.qualifier_zh || link.evidence_zh, link.qualifier_en || link.evidence_en] as const;
    return { card: cards[i]!, names, fields, notes: notes.map(key), text: t(...notes) };
  });
  search.value = saved?.query ?? "";
  let filtering = !!search.value;
  function refresh() {
    const terms = search.value.trim().split(/\s+/u).map(key).filter(Boolean);
    if (!filtering && terms.length) previousOpen = more.open;
    filtering = terms.length > 0;
    more.open = filtering ? false : previousOpen;
    clear.hidden = !search.value;
    const matches: HTMLElement[] = [];
    const other: HTMLElement[] = [];
    for (const { card, names, fields, notes, text } of indexed) {
      const remaining = terms.filter(word => !names.some(name => name.includes(word)));
      const extra = remaining.filter(word => !fields.some(field => field.includes(word)));
      const hit = extra.every(word => notes.some(note => note.includes(word)));
      card.hidden = !hit;
      card.querySelector(".guide-link__match")?.remove();
      if (hit && extra.length && card.dataset.kind === "related") {
        const note = makeElement("p", "guide-link__match", text);
        card.querySelector("h3")!.after(note);
      }
      if (!hit) extraCards.append(card);
      else if (!remaining.length) matches.push(card);
      else other.push(card);
    }
    // A product's own name takes precedence over incidental mentions in another item's citation.
    matches.push(...other);
    more.before(...matches.slice(0, limit));
    extraCards.append(...matches.slice(limit));
    more.hidden = matches.length <= limit;
    count.hidden = !!matches.length;
    count.textContent = matches.length ? "" : t("没有匹配的词条", "No matches");
    reading.remember();
  }
  function reset() {
    search.value = "";
    refresh();
    search.focus({ preventScroll: true });
  }
  clear.onclick = reset;
  onSearchInput(search, refresh);
  search.onkeydown = event => {
    if (event.isComposing || event.key !== "Escape" || !search.value) return;
    event.preventDefault();
    event.stopPropagation();
    reset();
  };
  refresh();
  more.open = !!saved?.open;
  return list;
}

export function guideLinks(
  detail: EntryDetailResponse, dataset: string, showExcerpt: () => void,
  shownSellers?: ReadonlySet<GuideLink>, views?: PanelHistory,
): HTMLElement | null {
  const all = verifiedGuideLinks(detail, dataset).filter(link => !shownSellers?.has(link));
  if (!all.length) return null;
  const rows = all.filter(link => !isRecipeLink(link));
  const section = makeElement("section", "detail-section guide-links");
  const saved = visits.get(views?.read("guideLinks") ?? 0);
  const visit = ++nextVisit;
  const lists: (() => GuideListView)[] = [];
  const citations: HTMLDetailsElement[] = [];
  const reading: GuideReading = {
    list(read) {
      const initial = saved?.lists[lists.length];
      lists.push(read);
      return initial;
    },
    remember() {
      if (!views || !section.isConnected) return;
      visits.set(visit, { lists: lists.map(read => read()), citations: citations.map(c => c.open) });
      if (visits.size > 24) visits.delete(visits.keys().next().value!);
      views.write("guideLinks", visit);
    },
  };
  section.addEventListener("toggle", reading.remember, true);
  // The filtered DOM can be reordered. Capture citations in their original evidence order.
  const cite: Citation = link => {
    const note = citation(link, detail.entry, showExcerpt);
    if (saved?.citations[citations.length]) note.open = true;
    citations.push(note);
    return note;
  };
  const recipes = guideRecipes(detail.entry, all.filter(isRecipeLink), checkedGuideRecipe(detail, dataset, all), cite, reading);
  section.dataset.sectionKind = "guide_links";
  verifiedTargets.set(section, { dataset, ids: new Set(all.map(link => link.entity_id)) });
  const title = makeElement("h2", undefined, recipes?.title ?? t("相关词条", "Related entries"));
  section.append(title);
  if (recipes) {
    section.classList.add("guide-links--recipes");
    section.append(recipes.content);
    if (!rows.length) return section;
    const other = makeElement("h3", "guide-recipes__heading", t("相关词条", "Related entries"));
    section.append(other);
  }
  rows.sort((a, b) => Number(a.kind === "related") - Number(b.kind === "related"));
  section.append(relatedCards(rows, cite, reading));
  return section;
}

export function hydrateGuideLinkThumbnails(
  root: HTMLElement, api: Pick<ApiClient, "datasetId" | "entrySummaries">, signal: AbortSignal, build: string,
): void {
  const section = root.matches(".guide-links") ? root : root.querySelector<HTMLElement>(".guide-links");
  if (!section || signal.aborted) return;
  const source = verifiedTargets.get(section);
  if (!source || source.dataset !== api.datasetId || typeof api.entrySummaries !== "function") return;
  const dataset = source.dataset;
  const pending = new Map<Element, { host: HTMLElement; entityId: string; label: string }>();
  for (const host of section.querySelectorAll<HTMLAnchorElement>(".guide-link__target, .guide-recipe__link")) {
    const route = resolveRoute(host.hash).route;
    if (route.kind !== "entry" || !source.ids.has(route.entityId) || host.querySelector(".entry-thumbnail")) continue;
    pending.set(host, { host, entityId: route.entityId, label: host.textContent?.trim() || route.entityId });
  }
  if (!pending.size) return;

  let observer: IntersectionObserver | MutationObserver;
  function visible(elements: Iterable<Element>) {
    if (signal.aborted || api.datasetId !== dataset) return;
    const batch = [];
    for (const element of elements) {
      const target = pending.get(element);
      if (!target || !element.isConnected || element.closest("[hidden], details:not([open]), .detail-section--collapsed")) continue;
      batch.push(target);
      pending.delete(element);
      if ("unobserve" in observer) observer.unobserve(element);
    }
    if (!pending.size) observer.disconnect();
    if (batch.length) hydrateEntryThumbnails(batch, api, signal, build);
  }
  if (typeof IntersectionObserver === "function") {
    observer = new IntersectionObserver(records => visible(records.filter(row => row.isIntersecting).map(row => row.target)));
    for (const host of pending.keys()) observer.observe(host);
  } else {
    observer = new MutationObserver(() => visible(pending.keys()));
    observer.observe(section, { attributes: true, subtree: true, childList: true, attributeFilter: ["hidden", "open", "class"] });
    visible(pending.keys());
  }
  signal.addEventListener("abort", () => {
    observer.disconnect();
    pending.clear();
  }, { once: true });
}
