import type { EntryDetailResponse } from "./api/types";
import { datasetContext } from "./atlas-navigation";
import type { MatrixView } from "./entry-detail/matrix-table";
import type { MentionView } from "./entry-detail/reading-mentions";
import { isMentionAnchor } from "./entry-detail/chapter-mentions";
import type { RecipeReadingView } from "./entry-detail/recipe-reading";
import type { RelationSnapshot } from "./entry-detail/relation-view";
import type { WeaponSkillView } from "./entry-detail/weapon-skill-list";
import { resolveRoute } from "./router";
import type { WorkshopDraft } from "./trial-return";

interface Views {
  guideLinks: number;
  classGuides: string[];
  ash: string;
  coating: string;
  workshop: boolean;
  workshopMore: boolean;
  workshopAffinities: boolean;
  workshopPin: number;
  workshopGuard: { level: number; open: boolean; from: string; to: string };
  catalysts: Record<string, { id: string; level: number }>;
  workshopDraft: WorkshopDraft;
  wearable: { open: boolean; metric: string; cap: boolean; offset: number };
  modEquipment: import("./entry-detail/mod-equipment-table").ModView;
  mentions: MentionView;
  recipes: RecipeReadingView;
  weaponSkills: WeaponSkillView;
  matrix: MatrixView & { open: boolean };
  relations: RelationSnapshot;
}

export interface PanelHistory {
  read<K extends keyof Views>(view: K): Views[K] | undefined;
  write<K extends keyof Views>(view: K, data: Views[K]): void;
}

function stillReading(location: Location, owner: string, id: string) {
  const route = resolveRoute(location.hash).route;
  return route.kind === "entry" && route.entityId === id
    && datasetContext(new URLSearchParams(location.search), []).owner === owner;
}

// History identifies a visit. Unsubmitted attributes live only in the current tab's memory.
const workshopDrafts = new Map<number, WorkshopDraft>();
let nextWorkshop = Date.now();

export function panelHistory(
  content: HTMLElement, owner: string, build: string, id: string, history: History, location: Location,
): PanelHistory {
  const key = JSON.stringify([owner, build, id]);
  const current = () => history.state?.entryViews?.key === key ? history.state.entryViews : {};
  return {
    read: name => name === "workshopDraft" ? workshopDrafts.get(current()[name]) : current()[name],
    write(name, data) {
      if (!content.isConnected || !stillReading(location, owner, id)) return;
      const previous = current();
      let value: unknown = data;
      if (name === "workshopDraft") {
        const marker = workshopDrafts.has(previous[name]) ? previous[name] : ++nextWorkshop;
        workshopDrafts.set(marker, data as WorkshopDraft);
        if (workshopDrafts.size > 24) workshopDrafts.delete(workshopDrafts.keys().next().value!);
        value = marker;
      }
      if (JSON.stringify(previous[name]) === JSON.stringify(value)) return;
      history.replaceState({ ...history.state, entryViews: { ...previous, key, [name]: value } }, "", location.href);
    },
  };
}

export interface EnemyView {
  key: string;
  baseline?: { key: string; choices: string[] };
}

// Keep internal row keys off the rendered controls.
export const enemyViews = new WeakMap<Element, EnemyView>();
const enemySelector = ".enemy-controls select";
const metricSelector = ".enemy-comparison tr[data-metric], .enemy-card .detail-stat[data-metric]";
export function enemyChoices(content: ParentNode) {
  return [...content.querySelectorAll<HTMLSelectElement>(enemySelector)].map(select => select.value);
}

interface ReadingPosition {
  owner: string;
  entity: string;
  build: string;
  y: number;
  section?: string;
  offset?: number;
  collapsed: string[];
  open?: string[];
  smithing?: boolean;
  fromMain?: boolean;
  enemy?: string[];
  enemyView?: EnemyView;
  enemyFocus?: number;
  enemyMetric?: { key: string; offset: number };
  stock?: { row?: string; offset?: number };
  enemySources?: string[];
  comparing?: boolean;
  acquisition?: { method: string; expanded: boolean; targetTop?: number; focused?: boolean; clues?: string[] };
  focus?: string;
  lookup?: "entry" | "picker";
  toolsOpen?: boolean;
  peer?: string;
  mention?: "inline" | "source";
  guideMention?: boolean;
  passage?: string;
  preview?: boolean;
  focusOffset?: number;
  focusSection?: string;
  focusRow?: string;
  focusIndex?: number;
}

function savedPosition(history: History, owner: string, detail: EntryDetailResponse): ReadingPosition | undefined {
  const saved = history.state?.reading as ReadingPosition | undefined;
  if (saved?.owner === owner && saved.entity === detail.entry.entity_id
    && saved.build === detail.build_id && Number.isFinite(saved.y)) return saved;
}

export function hasReadingPosition(history: History, owner: string, detail: EntryDetailResponse): boolean {
  return !!savedPosition(history, owner, detail);
}

// Identical destinations can arrive in a different order on the next visit.
function readingRow(item: HTMLElement | null): string | undefined {
  if (item?.closest(".guide-smithing")) return "smithing";
  if (item?.matches(".guide-link__source")) return item.closest("article")?.querySelector<HTMLAnchorElement>(".guide-link__target")?.hash;
  const row = item?.closest<HTMLElement>(
    ".skill-links__group[data-kind], .skill-card[data-skill-id], [data-recipe-id], .crafting-card[data-crafting-link-id], .questline-stage[id], #section-quest-rewards, [data-offer-index], .acquisition-card[data-acquisition-id]",
  );
  if (!row) return;
  if (row.dataset.kind) return "group:" + row.dataset.kind;
  if (row.dataset.offerIndex) return "offer:" + row.dataset.offerIndex;
  if (row.dataset.acquisitionId) {
    return (item?.closest(".acquisition-location-links details") ? "graces:" : "clue:") + row.dataset.acquisitionId;
  }
  if (row.dataset.skillId) return "skill:" + row.dataset.skillId;
  if (row.dataset.recipeId) return "recipe:" + row.dataset.recipeId;
  if (row.dataset.craftingLinkId) return "crafting:" + row.dataset.craftingLinkId;
  if (row.id) return "stage:" + row.id;
}

function isTopicLink(focus?: string, passage?: string): boolean {
  return !!passage || !!focus?.startsWith("#/topic/collections?");
}

function mentionOf(item: HTMLElement | null): ReadingPosition["mention"] {
  if (item?.matches(".reading-mention, .reading-mention-peek")) return "inline";
  if (item?.dataset.mentionHref || item?.closest(".reading-mentions li")) return "source";
}

function readingInset(content: HTMLElement): number {
  const header = content.closest(".app-shell")?.querySelector(".site-header");
  const nav = content.querySelector(".detail-directory");
  // Before the scroll, the directory may still be far below its sticky position.
  const height = nav && getComputedStyle(nav).position === "sticky" ? nav.getBoundingClientRect().height : 0;
  return Math.max(0, header?.getBoundingClientRect().bottom ?? 0) + height;
}

function restoreSelect(select: HTMLSelectElement | null, value: string | undefined): boolean {
  if (!select || typeof value !== "string" || ![...select.options].some(item => item.value === value)) return false;
  if (select.value !== value) {
    select.value = value;
    select.dispatchEvent(new Event("change"));
  }
  return true;
}

function restoreEnemy(content: HTMLElement, choices: string[]): boolean {
  if (!Array.isArray(choices)) return false;
  // Older history entries may contain several dependent selectors.
  for (const [i, value] of choices.entries()) {
    if (!restoreSelect(content.querySelectorAll<HTMLSelectElement>(enemySelector).item(i), value)) return false;
  }
  return content.querySelectorAll(enemySelector).length === choices.length;
}

export function readingIntent(keepArticleBehindLookup = false) {
  const settled = new AbortController();
  const stop = (event: Event) => {
    if (keepArticleBehindLookup && event.target instanceof Element && event.target.closest("dialog.same-name-lookup")) return;
    settled.abort();
  };
  for (const type of ["pointerdown", "wheel", "keydown", "touchstart"]) {
    window.addEventListener(type, stop, { capture: true, passive: true, signal: settled.signal });
  }
  return settled;
}

function followLayout(content: HTMLElement, settled: AbortController, restore: () => void, lateLink?: MutationObserver) {
  const resize = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => {
    if (!settled.signal.aborted) restore();
  }) : undefined;
  resize?.observe(content);
  lateLink?.observe(content, {
    subtree: true, childList: true, attributeFilter: ["id", "open", "hidden", "disabled", "href", "data-preview-id"],
  });
  settled.signal.addEventListener("abort", () => {
    resize?.disconnect();
    lateLink?.disconnect();
  }, { once: true });
}

// focusin is synchronous. Restoring the link must not start another preview request.
export const restoringReadingFocus = new WeakSet<EventTarget>();
export const sectionMarkers = new WeakMap<Element, () => void>();
export const peerReturns = new WeakMap<HTMLDetailsElement, { hash: string; select: boolean; active: () => boolean }>();

const lookupTrigger = ".same-name-trigger";
const pickerTrigger = ".dataset-picker__trigger";
const trialTrigger = "button[data-trial-return]";
const correction = ".entry-feedback :is(textarea, button[type=submit])";
const clickTargets = `a[href], ${pickerTrigger}, ${lookupTrigger}, ${trialTrigger}, ${correction}`;

export function rememberReading(
  content: HTMLElement, owner: string, detail: EntryDetailResponse, history: History, location: Location,
  settled = readingIntent(true), translating = false,
) {
  const entity = detail.entry.entity_id;
  const build = detail.build_id;
  const sectionSelector = ':is(.detail-sections,.reading-column,.weapon-reading,.armor-reading,.detail-widget-root[data-widget="crafting"]) > [id]';
  const sections = () => [...content.querySelectorAll<HTMLElement>(sectionSelector)];
  // A late mention or topic can share a destination with an already visible related entry.
  const passageOf = (item?: HTMLElement | null) => item?.closest<HTMLElement>("[data-passage]")?.dataset.passage;
  const clues = () => [...content.querySelectorAll<HTMLDetailsElement>(".acquisition-details, .acquisition-location-links details")];
  const sameTargets = (
    parent: HTMLElement, value: string, preview?: boolean, mention?: ReadingPosition["mention"], passage?: string, row?: string,
  ) =>
    value === "clue" ? clues().filter(d => readingRow(d) === row).map(d => d.querySelector("summary")!) :
    value === "correction" ? [...parent.querySelectorAll<HTMLElement>(correction)] :
    value.startsWith("trial:") ? [...parent.querySelectorAll<HTMLElement>(trialTrigger)]
      .filter(button => button.dataset.trialReturn === value.slice(6)) :
    [...parent.querySelectorAll<HTMLElement>(preview ? "button[data-preview-id]" : "a[href]")]
      .filter(item => (preview ? item.dataset.previewId : item.getAttribute("href")) === value
        && mentionOf(item) === mention && passageOf(item) === passage && (!row || readingRow(item) === row));
  const old = savedPosition(history, owner, detail);
  const main = content.closest("main");
  const fromMain = old?.fromMain || (!!main && document.activeElement === main);
  const initialRoute = resolveRoute(location.hash).route;
  const initialAnchor = initialRoute.kind === "entry" ? initialRoute.query.get("anchor") : null;
  const bar = content.querySelector(".enemy-pin-bar, .enemy-selection");
  const stock = content.querySelector<HTMLDetailsElement>("details.guide-stock");
  const smithing = content.querySelector<HTMLDetailsElement>("details.guide-smithing");
  const excerpt = content.querySelector<HTMLElement>(".guide-excerpt");
  const offers = stock && [...stock.querySelectorAll<HTMLElement>("[data-offer-index]")];
  const enemy = bar ? enemyViews.get(bar) : undefined;
  const sources = () => [...content.querySelectorAll<HTMLDetailsElement>("details.enemy-sources")];
  const side = (panel: HTMLElement) => panel.parentElement?.dataset.sources ?? "single";
  const comparing = () => !!content.querySelector(".enemy-comparison");
  const enemyControls = () => [...content.querySelectorAll<HTMLElement>(enemySelector + ", .enemy-pin-action")];
  let enemyFocus = -1;
  const trackFocus = (event: FocusEvent) => { enemyFocus = enemyControls().indexOf(event.target as HTMLElement); };
  const current = () => content.isConnected && stillReading(location, owner, entity);
  const returning = !!old;
  const initialSections = sections();
  const chapter = initialSections.find(node => returning && old.section
    ? node.id === old.section : node.contains(document.activeElement));
  if (chapter) sectionMarkers.get(chapter)?.();
  let pendingFocus: string | undefined;
  let pendingSection = chapter && !chapter.hidden ? undefined : old?.section;
  const pendingClues = new Set(old?.acquisition?.clues);
  let clamped = false;
  if (returning) {
    let sameEnemy = false;
    if (!settled.signal.aborted) pendingFocus = old.lookup ?? old.focus;
    const restoreSection = (section: HTMLElement) => {
      if (section instanceof HTMLDetailsElement && section.dataset.sectionKind !== "questline" && Array.isArray(old.open)) {
        section.open = old.open.includes(section.id);
      }
      if (Array.isArray(old.collapsed) && old.collapsed.includes(section.id) !== section.classList.contains("detail-section--collapsed")) {
        section.querySelector<HTMLButtonElement>(":scope > .detail-section__header .section-collapse-toggle")?.click();
      }
    };
    initialSections.forEach(restoreSection);
    if (excerpt instanceof HTMLDetailsElement && old.open?.includes(excerpt.id)) excerpt.open = true;
    if (stock && old.stock) stock.open = true;
    if (smithing && typeof old.smithing === "boolean") smithing.open = old.smithing;
    if (Array.isArray(old.enemy)) {
      const initial = enemyChoices(content);
      const saved = old.enemyView;
      if (!restoreEnemy(content, old.enemy) || saved?.key !== enemy?.key) {
        restoreEnemy(content, initial);
      } else if (enemy && saved) {
        // Check the current member first. Never pin a row using just a translated name or option index.
        const baseline = saved.baseline;
        if (enemy.key && baseline?.key) {
          if (restoreEnemy(content, baseline.choices) && baseline.key === enemy.key) {
            bar?.querySelector<HTMLButtonElement>('[data-enemy-action="pin"]')?.click();
          }
          restoreEnemy(content, old.enemy);
        }
        sameEnemy = !!enemy.key && enemy.key === saved.key && enemy.baseline?.key === baseline?.key
          && comparing() === old.comparing;
        if (sameEnemy && Array.isArray(old.enemySources)) {
          for (const panel of sources()) panel.open = old.enemySources.includes(side(panel));
        }
        if (!settled.signal.aborted && !pendingFocus && old.enemyFocus !== undefined && Number.isInteger(old.enemyFocus)) {
          enemyFocus = old.enemyFocus;
          enemyControls()[enemyFocus]?.focus({ preventScroll: true });
        }
      }
    }
    if (old.toolsOpen) content.querySelector<HTMLButtonElement>('.entry-more[aria-expanded="false"]')?.click();
    if (old.acquisition) {
      restoreSelect(content.querySelector(".acquisition-filter select"), old.acquisition.method);
      const more = content.querySelector<HTMLButtonElement>(".acquisition-more-toggle");
      if (more && !more.hidden && old.acquisition.expanded === true && more.getAttribute("aria-expanded") !== "true") more.click();
    }
    if (old.lookup && document.activeElement !== document.body && document.activeElement?.id !== initialAnchor) {
      pendingFocus = undefined;
    }
    const picker = old.lookup === "picker";
    const scope = picker ? content.closest<HTMLElement>(".app-shell") ?? content : content;
    let restoredFocus: HTMLElement | undefined;
    const targetTop = !pendingFocus && (translating || old.acquisition?.focused) ? old.acquisition?.targetTop : undefined;
    const topic = isTopicLink(old.focus, old.passage);
    const mention = old.guideMention ? "inline"
      : old.mention ?? (old.focusSection === "section-mentions" ? "source" : undefined);
    const metric = sameEnemy && old.enemyMetric
      ? [...content.querySelectorAll<HTMLElement>(metricSelector)].find(row => row.dataset.metric === old.enemyMetric?.key)
      : undefined;
    const offer = stock?.open && old.stock?.row ? offers?.find(row => row.dataset.offerIndex === old.stock?.row) : undefined;
    if (fromMain && !pendingFocus && !settled.signal.aborted && document.activeElement === document.body) {
      if (offer) offer.tabIndex = -1;
      (offer ?? main)?.focus({ preventScroll: true });
    }
    const restore = () => {
      if (settled.signal.aborted || !current()) return;
      // Nearby graces may arrive after their source, even when that source is folded.
      if (pendingClues.size) for (const note of clues()) if (pendingClues.delete(readingRow(note)!)) note.open = true;
      const nodes = sections();
      const anchor = nodes.find(section => section.id === old.section);
      if (pendingSection && anchor && !anchor.hidden) {
        pendingSection = undefined;
        restoreSection(anchor);
        if (!restoredFocus) sectionMarkers.get(anchor)?.();
      }
      if (pendingFocus) {
        const parent = old.focusSection ? nodes.find(section => section.id === old.focusSection) : content;
        const panel = old.peer ? parent?.querySelector<HTMLDetailsElement>(".weapon-peers") : undefined;
        if (panel && !panel.open && old.peer) {
          peerReturns.set(panel, {
            hash: old.peer, select: old.peer !== pendingFocus, active: () => !settled.signal.aborted && current(),
          });
          panel.open = true;
        }
        let target: HTMLElement | null | undefined;
        if (old.lookup) target = scope.querySelector(picker ? pickerTrigger : lookupTrigger);
        else if (excerpt && pendingFocus === excerpt.id) {
          target = excerpt;
          target.tabIndex = -1;
        }
        else if (old.peer) target = panel && [...panel.querySelectorAll("a")].find(link => link.hash === pendingFocus);
        else target = parent && sameTargets(parent, pendingFocus, old.preview, mention, old.passage, old.focusRow)[old.focusIndex ?? 0];
        // The fallback weapon list exists before the saved candidate page has been restored.
        if (target?.closest(".skill-candidates-disclosure:not([open])") && old.focusSection === "section-skill") {
          target = undefined;
        }
        if (target && !target.matches(":disabled") && !target.closest("[hidden]:not(.entry-tools)")) {
          target.closest(".entry-tools[hidden]")?.parentElement?.querySelector<HTMLButtonElement>(".entry-more")?.click();
          for (let node = target.parentElement; node; node = node.parentElement) {
            // Reopen the path to the saved link, including nested inventory and recipe rows.
            if (node instanceof HTMLDetailsElement && !node.open && !node.querySelector(":scope > summary")?.contains(target)) {
              node.open = true;
            }
          }
          restoredFocus = target;
          restoringReadingFocus.add(target);
          try { target.focus({ preventScroll: true }); }
          finally { restoringReadingFocus.delete(target); }
          if (document.activeElement === target) {
            pendingFocus = undefined;
            if (parent && old.focusSection) sectionMarkers.get(parent)?.();
          } else restoredFocus = undefined;
        }
      }
      // Reopen only the visible map source the reader left, after any filter restoration.
      if (targetTop !== undefined && !restoredFocus && document.activeElement === document.body) {
        const card = content.querySelector<HTMLElement>(".acquisition-card--target");
        if (card && card.getBoundingClientRect().height) {
          restoredFocus = card;
          card.tabIndex = -1;
          card.focus({ preventScroll: true });
        }
      }
      const bounds = (offer ?? metric ?? anchor)?.getBoundingClientRect();
      const offset = offer ? old.stock?.offset : metric ? old.enemyMetric?.offset : old.offset;
      // Translated links and links beside a preview can wrap onto more lines on return.
      const control = restoredFocus?.isConnected && restoredFocus.getBoundingClientRect();
      let y = old.y;
      const controlTop = targetTop ?? old.focusOffset;
      if (control && control.height && controlTop !== undefined && Number.isFinite(controlTop)) {
        const inset = readingInset(content);
        const top = Math.max(inset, Math.min(controlTop, innerHeight - (restoredFocus === excerpt ? 0 : control.height)));
        y = window.scrollY + control.top - top;
      } else if (old.y > 0 && bounds?.height && offset !== undefined && Number.isFinite(offset)) {
        y = window.scrollY + bounds.top - offset;
      }
      if (settled.signal.aborted || !current()) return;
      y = Math.max(0, y);
      if (Math.abs(window.scrollY - y) > 1) window.scrollTo?.({ top: y, behavior: "instant" });
      clamped = Math.abs(window.scrollY - y) > 1;
    };
    // During translation the already resolved library actions finish the heading in this turn.
    if (translating) queueMicrotask(() => { if (!settled.signal.aborted) restore(); });
    else if (!settled.signal.aborted) restore();
    // Late edition badges, image actions and relationship lists can move the section.
    if (!settled.signal.aborted && (old.y > 0 || pendingFocus || pendingSection || pendingClues.size || mention || topic || old.focusOffset !== undefined)) {
      const waitForTopic = pendingFocus && old.passage;
      // A sibling column can mask the insertion from ResizeObserver. Wait for
      // the actual row or chapter, including when the old scroll offset was zero.
      const pending = () => pendingSection || pendingClues.size || (pendingFocus && !waitForTopic);
      const lateLink = pending() ? new MutationObserver(() => {
        if (pending()) restore();
        if (!pending()) lateLink?.disconnect();
      }) : undefined;
      followLayout(scope, settled, restore, lateLink);
      window.addEventListener("focusin", event => {
        if (old.lookup && event.target instanceof Element && event.target.closest("dialog.same-name-lookup, .same-name-trigger")) return;
        if (event.target !== restoredFocus) settled.abort();
      }, { capture: true, signal: settled.signal });
      if (waitForTopic) {
        // A public chapter waits for both the reading list and its member summaries.
        content.addEventListener("entry-topics-ready", () => {
          if (pendingFocus) restore();
        }, { once: true, signal: settled.signal });
      }
    }
  } else {
    // A deep link is focused before the matrix and other earlier panels finish loading.
    const anchor = initialAnchor;
    if (anchor && !settled.signal.aborted) {
      followLayout(content, settled, () => {
        const target = document.activeElement;
        if (!(target instanceof HTMLElement) || !content.contains(target) || !current()) return;
        const mention = isMentionAnchor(anchor) && initialRoute.kind === "entry" && initialRoute.query.has("mention");
        const passage = mention && (target.matches(".reading-mention-note")
          ? target : target.querySelector<HTMLElement>('.reading-mention[aria-current="location"]'));
        if (passage) {
          passage.scrollIntoView?.({ block: "center", behavior: "instant" });
        } else if (target.id === anchor || target.closest(".detail-section")?.id === anchor) {
          target.scrollIntoView?.({ block: "start", behavior: "instant" });
        }
      });
    }
  }

  let timer: ReturnType<typeof setTimeout> | undefined;
  let departure: { event: MouseEvent; intent: AbortController } | undefined;
  const resume = () => {
    departure?.intent.abort();
    departure = undefined;
  };
  const waiting = () => !settled.signal.aborted && (!!pendingFocus || !!pendingSection || !!pendingClues.size || clamped
    || (!returning && !!initialAnchor && !content.contains(document.getElementById(initialAnchor))));
  const save = (event?: Event, origin?: HTMLElement) => {
    if (!current()) return;
    const clicked = event?.target instanceof Element ? event.target.closest(clickTargets) : null;
    const leaving = departure && !departure.event.defaultPrevented && !departure.intent.signal.aborted;
    if (!origin && !clicked && (waiting() || leaving)) return;
    const nodes = sections();
    const focused = origin ?? clicked ?? document.activeElement;
    if (returning && old.lookup && !settled.signal.aborted
        && focused?.closest("dialog.same-name-lookup, .same-name-trigger")) return;
    // Save the opener both before the mobile sheet pushes history and when a desktop dialog link is followed.
    const lookup = focused?.closest(`${lookupTrigger}, dialog.same-name-lookup, .entry-switch, ${pickerTrigger}`);
    const directory = content.querySelector(".detail-directory")?.getBoundingClientRect().bottom;
    const section = nodes.find(node => node.classList.contains("detail-section"));
    const line = Math.max(directory ?? 90, section ? parseFloat(getComputedStyle(section).scrollMarginTop) || 0 : 0);
    const bounds = focused && content.contains(focused) ? focused.getBoundingClientRect() : undefined;
    const picker = enemyFocus >= 0 ? enemyControls()[enemyFocus]?.getBoundingClientRect() : undefined;
    // Side-by-side sections can share a top edge. Prefer the actual visible reading target.
    const active = bounds && bounds.top < window.innerHeight && bounds.bottom > line
      ? nodes.find(node => node.contains(focused)) : undefined;
    // Both columns may start at the same height. Restoration scrolls must keep the reader's column.
    const previous = returning && !settled.signal.aborted && !origin && !clicked
      ? nodes.find(node => node.id === old.section && node.getBoundingClientRect().height) : undefined;
    const anchor = active ?? previous ?? nodes.find(node => node.getBoundingClientRect().bottom > line);
    // A reload during the first layout must keep the requested chapter, even
    // while earlier panels are pushing it down or the page cannot scroll far enough.
    if (!returning && initialAnchor && !settled.signal.aborted && focused?.id === initialAnchor
        && (anchor?.id !== initialAnchor || Math.abs(anchor.getBoundingClientRect().top - line) > 2)) return;
    const metric = bar && enemy?.key && anchor?.contains(bar) && bar.getBoundingClientRect().top <= line
      ? [...anchor.querySelectorAll<HTMLElement>(metricSelector)].find(row => {
        const rect = row.getBoundingClientRect();
        return rect.bottom >= window.innerHeight / 2 && rect.top < window.innerHeight;
      }) : undefined;
    const visible = bounds && bounds.top < innerHeight && bounds.bottom > 0;
    const offer = stock?.open ? offers?.find(row => {
      const rect = row.getBoundingClientRect();
      return rect.bottom >= innerHeight / 2 && rect.top < innerHeight;
    }) : undefined;
    const link = !lookup && (clicked || origin || visible || !bounds?.height) && focused instanceof HTMLElement && content.contains(focused)
      && focused.matches(`a[href], button[data-preview-id], .acquisition-details summary, ${trialTrigger}, ${correction}`) ? focused : null;
    const preview = link?.matches("button[data-preview-id]") || undefined;
    // The row and its configured reading link can move when the language changes.
    const destination = link instanceof HTMLAnchorElement ? link : null;
    const peer = destination?.closest(".weapon-peers__item")?.querySelector<HTMLAnchorElement>(".weapon-peers__read")?.hash;
    const focus = link?.matches(correction) ? "correction" : link?.dataset.trialReturn ? "trial:" + link.dataset.trialReturn
      : link?.tagName === "SUMMARY" ? "clue" : preview ? link?.dataset.previewId
      : peer ? destination?.hash : destination?.getAttribute("href") ?? undefined;
    const mention = mentionOf(link);
    const inset = link ? readingInset(content) : 0;
    const passage = passageOf(link);
    const parent = link?.closest<HTMLElement>(sectionSelector);
    const focusRow = readingRow(link);
    const card = initialAnchor === "section-acquisition" ? content.querySelector(".acquisition-card--target") : null;
    const target = card?.getBoundingClientRect();
    const readingExcerpt = excerpt && focused === excerpt && visible && bounds.top >= line - 1;
    const reading: ReadingPosition = {
      owner, entity, build, y: window.scrollY,
      section: anchor?.id, offset: anchor?.getBoundingClientRect().top,
      collapsed: nodes.filter(node => node.classList.contains("detail-section--collapsed")).map(node => node.id),
      open: nodes.filter(node => node instanceof HTMLDetailsElement && node.open).map(node => node.id),
      smithing: smithing?.open,
      fromMain,
      enemy: enemyChoices(content),
      enemyView: enemy && { ...enemy },
      enemySources: enemy?.key ? sources().filter(panel => panel.open).map(side) : undefined,
      comparing: enemy?.key ? comparing() : undefined,
      enemyFocus: picker && (!picker.height || (picker.bottom > line && picker.top < innerHeight)) ? enemyFocus : undefined,
      enemyMetric: metric && { key: metric.dataset.metric!, offset: metric.getBoundingClientRect().top },
      stock: stock?.open ? { row: offer?.dataset.offerIndex, offset: offer?.getBoundingClientRect().top } : undefined,
      acquisition: {
        method: content.querySelector<HTMLSelectElement>(".acquisition-filter select")?.value ?? "",
        expanded: content.querySelector(".acquisition-more-toggle")?.getAttribute("aria-expanded") === "true",
        focused: card === focused,
        clues: clues().filter(note => note.open).map(readingRow).filter((key): key is string => !!key),
        targetTop: target && target.height && target.bottom > line && target.top < innerHeight ? target.top : undefined,
      },
      focus: readingExcerpt ? excerpt.id : focus, peer, preview, passage, focusSection: parent?.id, focusRow,
      ...(owner.endsWith("-guide") && mention === "inline" ? { guideMention: true } : { mention }),
      lookup: lookup ? (content.contains(lookup) ? "entry" : "picker") : undefined,
      toolsOpen: !!content.querySelector('.entry-more[aria-expanded="true"]'),
      focusOffset: readingExcerpt ? bounds.top : link && visible && bounds.bottom > inset ? Math.max(inset, bounds.top) : undefined,
      focusIndex: link && focus && !peer ? sameTargets(parent ?? content, focus, preview, mention, passage, focusRow).indexOf(link) : undefined,
    };
    if (excerpt instanceof HTMLDetailsElement && excerpt.open) reading.open!.push(excerpt.id);
    history.replaceState({ ...history.state, reading }, "", location.href);
  };
  const flush = () => {
    if (timer === undefined) return;
    clearTimeout(timer);
    timer = undefined;
    save();
  };
  const scroll = (event: Event) => {
    if (waiting()) return;
    if (enemy?.key && event.target instanceof HTMLDetailsElement && event.target.matches(".enemy-sources")) return save();
    if (timer !== undefined) return;
    if (event.type === "scroll") save();
    timer = setTimeout(flush, 180);
  };
  const capture = (event: MouseEvent) => {
    const target = event.target instanceof Element ? event.target.closest(clickTargets) : null;
    if (!target) return;
    resume();
    save(event);
    // A native navigation may blur the clicked row before pagehide. Keep its
    // snapshot through pending scroll events, unless the click was cancelled.
    if (target instanceof HTMLAnchorElement && !event.button && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey
      && (!target.target || target.target === "_self") && !target.hasAttribute("download")
      && (target.origin !== location.origin || target.pathname !== location.pathname)) {
      departure = { event, intent: readingIntent() };
    }
  };
  // Later sections can push a focused chapter or the correction form out of view.
  let chapterIntent: AbortController | undefined;
  const followChapter = (event: FocusEvent) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;
    if (target.matches("a[href]") && !restoringReadingFocus.has(target) && !target.closest("dialog")) save();
    if (!settled.signal.aborted) return;
    const correcting = target.matches(correction);
    if (!correcting && !sectionMarkers.has(target)) return;
    chapterIntent?.abort();
    const intent = readingIntent();
    chapterIntent = intent;
    const top = correcting ? target.getBoundingClientRect().top : undefined;
    target.addEventListener("blur", () => intent.abort(), { once: true, signal: intent.signal });
    followLayout(content, intent, () => {
      if (document.activeElement === target && current()) {
        if (top === undefined) target.scrollIntoView?.({ block: "start", behavior: "instant" });
        else {
          const distance = target.getBoundingClientRect().top - top;
          if (Math.abs(distance) > 1) window.scrollBy({ top: distance, behavior: "instant" });
          save(undefined, target);
        }
      }
    });
  };
  window.addEventListener("scroll", scroll, { passive: true });
  window.addEventListener("scrollend", flush);
  window.addEventListener("pagehide", save);
  window.addEventListener("pageshow", resume);
  document.addEventListener("click", capture, true);
  content.addEventListener("focusin", followChapter);
  if (bar) content.addEventListener("focusin", trackFocus);
  bar?.addEventListener("click", save);
  const enemyFilters = content.querySelector(".enemy-controls");
  enemyFilters?.addEventListener("change", save);
  content.addEventListener("change", scroll);
  content.addEventListener("toggle", scroll, true);
  if (fromMain && !old && !initialAnchor) save();
  return {
    save,
    saveOrigin: (trigger: HTMLElement) => {
      if (content.contains(trigger)) save(undefined, trigger);
    },
    canReveal: () => !returning && !settled.signal.aborted && current(),
    dispose: () => {
      resume();
      settled.abort();
      chapterIntent?.abort();
      clearTimeout(timer);
      window.removeEventListener("scroll", scroll);
      window.removeEventListener("scrollend", flush);
      window.removeEventListener("pagehide", save);
      window.removeEventListener("pageshow", resume);
      document.removeEventListener("click", capture, true);
      content.removeEventListener("focusin", followChapter);
      content.removeEventListener("focusin", trackFocus);
      bar?.removeEventListener("click", save);
      enemyFilters?.removeEventListener("change", save);
      content.removeEventListener("change", scroll);
      content.removeEventListener("toggle", scroll, true);
    },
  };
}
