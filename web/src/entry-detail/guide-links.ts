import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, GuideLink } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import type { CheckedRecipe } from "../crafting-list-store";
import { displayEntryNames, ENTITY_TYPE_LABELS_EN, isEn, t } from "../i18n";
import { entryHash, resolveRoute } from "../router";
import { ENTITY_TYPES } from "../search/state";
import { entryTypeLabel } from "./entry-controls";
import { guideRecipes, isRecipeLink } from "./guide-recipes";
import { fixedRecipe, supportsRecipeLink } from "./guide-recipes-math";
import "./guide-links.css";

export const GUIDE_EXCERPT_ANCHOR = "guide-excerpt";
const FILTER_AT = 7;
const typeNames = new Map<string, string>(ENTITY_TYPES);
const verifiedTargets = new WeakMap<HTMLElement, { dataset: string; ids: Set<string> }>();

function hasText(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function displayable(link: GuideLink, entry: EntryDetailResponse["entry"], dataset: string): boolean {
  if (link?.source_type !== "mod_guide" || (link.direction !== "incoming" && link.direction !== "outgoing")) return false;
  if (isRecipeLink(link)) {
    if (!supportsRecipeLink(entry, link, dataset)) return false;
  } else if (link.kind !== "related") {
    if (!["default_skill", "fixed_skill", "compatible_ash"].includes(link.kind)) return false;
    const source = link.direction === "outgoing" ? entry.entity_type : link.entity_type;
    const target = link.direction === "outgoing" ? link.entity_type : entry.entity_type;
    if ((source !== "weapon" && source !== "shield")
      || target !== (link.kind === "compatible_ash" ? "ash_of_war" : "skill")) return false;
  }
  const prefix = "er:" + link.entity_type + ":" + dataset + "-";
  if (!hasText(link.entity_id) || link.entity_id === entry.entity_id || !link.entity_id.startsWith(prefix)
    || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(link.entity_id.slice(prefix.length))) return false;
  if (link.evidence_id !== entry.entity_id && link.evidence_id !== link.entity_id) return false;
  return [link.name_zh, link.name_en, link.evidence_zh, link.evidence_en].every(hasText)
    && ((link.qualifier_zh == null && link.qualifier_en == null)
      || (hasText(link.qualifier_zh) && hasText(link.qualifier_en)));
}

export function verifiedGuideLinks(detail: EntryDetailResponse, dataset: string): GuideLink[] {
  if (!Array.isArray(detail.guide_links)) return [];
  const seen = new Set<string>();
  return detail.guide_links.filter(link => {
    if (!displayable(link, detail.entry, dataset)) return false;
    const key = JSON.stringify([link.kind, link.direction, link.entity_id, link.evidence_id,
      link.evidence_zh, link.evidence_en, link.qualifier_zh, link.qualifier_en,
      link.recipe?.output_quantity, link.recipe?.ingredient_quantity, link.name_zh, link.name_en]);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function checkedGuideRecipe(
  detail: EntryDetailResponse, dataset: string, links = verifiedGuideLinks(detail, dataset),
): CheckedRecipe | null {
  if (detail.status !== "found" || !hasText(detail.build_id) || !Array.isArray(detail.guide_links)) return null;
  if (detail.guide_links.some(link => link?.kind === "crafting_ingredient"
    && link.direction === "outgoing" && !displayable(link, detail.entry, dataset))) return null;
  const ingredients = links.filter(link => link.kind === "crafting_ingredient" && link.direction === "outgoing");
  const rows = fixedRecipe(detail.entry, ingredients);
  return rows ? { dataset, build_id: detail.build_id, entry: detail.entry, rows } : null;
}

function relationLabel(link: GuideLink): string {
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

function cardFor(
  link: GuideLink, entry: EntryDetailResponse["entry"], showExcerpt: () => void,
): HTMLElement {
  const card = document.createElement("article");
  card.className = "guide-link";
  card.dataset.kind = link.kind;
  card.dataset.direction = link.direction;
  const badge = document.createElement("span");
  badge.className = "guide-link__kind";
  badge.textContent = relationLabel(link);

  const other = document.createElement("a");
  other.className = "text-link guide-link__target";
  other.href = entryHash(link.entity_id);
  other.textContent = t(link.name_zh, link.name_en);
  const heading = document.createElement("h3");
  heading.append(other, badge);
  card.append(heading);
  if (link.kind === "fixed_skill") {
    const fixed = document.createElement("p");
    fixed.className = "guide-link__scope";
    fixed.textContent = t("此战技无法更换。", "This skill cannot be replaced.");
    card.append(fixed);
  }

  const qualifier = link.qualifier_zh && link.qualifier_en && t(link.qualifier_zh, link.qualifier_en);
  if (qualifier && link.kind !== "related") {
    const scope = document.createElement("p");
    scope.className = "guide-link__scope";
    scope.textContent = qualifier;
    card.append(scope);
  }
  card.append(citation(link, entry, showExcerpt));
  return card;
}

function citation(link: GuideLink, entry: EntryDetailResponse["entry"], showExcerpt: () => void): HTMLDetailsElement {
  const current = displayEntryNames(entry.name_zh, entry.name_en).primary;
  const other = t(link.name_zh, link.name_en);
  const evidence = document.createElement("details");
  evidence.className = "guide-link__evidence";
  const summary = document.createElement("summary");
  summary.textContent = t("引文与出处", "Citation");
  evidence.append(summary);
  if (link.kind === "related") {
    const direction = document.createElement("p");
    const names = link.direction === "outgoing" ? [current, other] : [other, current];
    direction.textContent = t("延伸阅读", "Further reading") + " · " + names.join(" → ");
    evidence.append(direction);
  }

  const qualifier = link.qualifier_zh && link.qualifier_en && t(link.qualifier_zh, link.qualifier_en);
  if (qualifier && link.kind === "related") {
    const scope = document.createElement("p");
    scope.className = "guide-link__scope";
    scope.textContent = qualifier;
    evidence.append(scope);
  }
  const quote = document.createElement("blockquote");
  quote.lang = isEn() ? "en" : "zh-CN";
  quote.textContent = t(link.evidence_zh, link.evidence_en);
  const source = document.createElement("a");
  source.className = "text-link guide-link__source";
  source.href = entryHash(link.evidence_id) + "?anchor=" + GUIDE_EXCERPT_ANCHOR;
  const local = link.evidence_id === entry.entity_id;
  source.textContent = t("查看原文 · ", "Source entry · ") + (local ? current : other);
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

function relatedCards(rows: GuideLink[], entry: EntryDetailResponse["entry"], showExcerpt: () => void): HTMLElement {
  const list = document.createElement("div");
  list.className = "guide-links__cards";
  const limit = rows.length >= FILTER_AT ? 5 : Math.max(5, rows.filter(link => link.kind !== "related").length);
  const cards = rows.map(link => cardFor(link, entry, showExcerpt));
  list.append(...cards.slice(0, limit));
  if (cards.length <= limit) return list;
  const more = document.createElement("details");
  more.className = "guide-links__more";
  const summary = document.createElement("summary");
  const moreTitle = (n: number) => t("更多相关词条 · " + n, "More related entries · " + n);
  summary.textContent = moreTitle(cards.length - limit);
  more.append(summary, ...cards.slice(limit));
  list.append(more);
  if (rows.length < FILTER_AT) return list;

  const tools = document.createElement("div");
  tools.className = "guide-links__tools";
  const search = document.createElement("input");
  search.type = "search";
  search.className = "guide-links__filter";
  search.placeholder = t("按名称、类型或说明筛选", "Filter by name, type or note");
  search.setAttribute("aria-label", t("筛选相关词条", "Filter related entries"));
  search.autocomplete = "off";
  const count = document.createElement("small");
  count.className = "guide-links__count";
  count.setAttribute("role", "status");
  const clear = document.createElement("button");
  clear.type = "button";
  clear.className = "button button--quiet guide-links__clear";
  clear.textContent = t("清空", "Clear");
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
  let filtering = false;
  let previousOpen = false;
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
        const note = document.createElement("p");
        note.className = "guide-link__match";
        note.textContent = text;
        card.querySelector("h3")!.after(note);
      }
      if (!hit) more.append(card);
      else if (!remaining.length) matches.push(card);
      else other.push(card);
    }
    // A product's own name takes precedence over incidental mentions in another item's citation.
    matches.push(...other);
    more.before(...matches.slice(0, limit));
    more.append(...matches.slice(limit));
    const matched = matches.length;
    more.hidden = matched <= limit;
    summary.textContent = more.hidden ? "" : moreTitle(matched - limit);
    const total = matched + " / " + rows.length;
    count.textContent = matched ? t("匹配 " + total + " 项", total + " matches")
      : t("没有匹配的词条 · ", "No matches · ") + total;
  }
  function reset() {
    search.value = "";
    refresh();
    search.focus({ preventScroll: true });
  }
  clear.onclick = reset;
  search.oninput = event => { if (!(event as InputEvent).isComposing) refresh(); };
  search.addEventListener("compositionend", refresh);
  search.onkeydown = event => {
    if (event.isComposing || event.key !== "Escape" || !search.value) return;
    event.preventDefault();
    event.stopPropagation();
    reset();
  };
  refresh();
  return list;
}

export function guideLinks(
  detail: EntryDetailResponse, dataset: string, showExcerpt: () => void,
): HTMLElement | null {
  const all = verifiedGuideLinks(detail, dataset);
  if (!all.length) return null;
  const rows = all.filter(link => !isRecipeLink(link));
  const recipes = guideRecipes(detail.entry, all.filter(isRecipeLink), checkedGuideRecipe(detail, dataset, all),
    link => citation(link, detail.entry, showExcerpt));

  const section = document.createElement("section");
  section.className = "detail-section guide-links";
  section.dataset.sectionKind = "guide_links";
  verifiedTargets.set(section, { dataset, ids: new Set(all.map(link => link.entity_id)) });
  const title = document.createElement("h2");
  title.textContent = recipes?.title ?? t("相关词条", "Related entries");
  section.append(title);
  if (recipes) {
    section.classList.add("guide-links--recipes");
    section.append(recipes.content);
    if (!rows.length) return section;
    const other = document.createElement("h3");
    other.className = "guide-recipes__heading";
    other.textContent = t("相关词条", "Related entries");
    section.append(other);
  }
  rows.sort((a, b) => Number(a.kind === "related") - Number(b.kind === "related"));
  section.append(relatedCards(rows, detail.entry, showExcerpt));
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
