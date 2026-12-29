import { button as control, element } from "../dom";
import type { ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import { entryThumbnail } from "../components/entry-image";
import { restoringReadingFocus } from "../entry-reading";
import { datasetDisplayLabel, displayEntryNames, t } from "../i18n";
import { entryHash, resolveRoute } from "../router";
import { entryTypeLabel } from "./entry-controls";
import { appendCatalogPeers, catalogNavigation, catalogNotice, catalogOnly, catalogTags } from "./catalog-reading";
import { highlightMention } from "./mention-preview";
import { isMentionAnchor, mentionDestination } from "./chapter-mentions";
import { positionReader } from "./reader-position";
import { guideExcerpt, hasDetailContent, hasItemDescription, renderDetailSection } from "./registry";
import { readSkillPreview, renderSkillPreview } from "./skill-preview";
import { recipePreviewSummary } from "./recipe-reading";
import { mountSkillAffinities } from "./skill-affinities";

type ReaderSource = { build_id: string; data_version?: string | null; entry?: Pick<EntryDetailResponse["entry"], "entity_id"> };
type SheetTarget = { id: string; trigger?: never } | { id: string; trigger: string; index: number };
interface ReaderStep {
  id: string;
  y: number;
  expanded: number[];
  href: string;
  index: number;
}

const narrow = () => window.innerWidth < 960;
// A language switch remounts the controls. Only replay a choice issued by this session.
const issued = new WeakMap<ApiClient, SheetTarget & { scope: string; href: string }>();

export function mobileSheet(api: ApiClient, source: ReaderSource, opened?: SheetTarget, lookup?: unknown[]) {
  if (!narrow() || !source.entry?.entity_id || !source.build_id?.trim()) return;
  const address = new URL(location.href);
  address.searchParams.delete("lang");
  const scope = JSON.stringify([address.href, history.state?.p10Navigation, api.datasetId, source.entry.entity_id,
    source.build_id, source.data_version, lookup]);
  if (opened) {
    issued.set(api, { ...opened, scope, href: location.href });
    return;
  }
  const saved = issued.get(api);
  if (saved?.scope === scope) return saved;
}

function recipeLink(id: string, trigger?: HTMLElement) {
  const href = trigger instanceof HTMLAnchorElement ? trigger.getAttribute("href") : trigger?.dataset.recipeHref;
  if (!href || !trigger?.closest('[data-section-kind="crafting-links"], [data-section-kind="cookbook"]')) return;
  const hash = entryHash(id);
  if (href === hash + "?anchor=section-cookbook" || href === hash + "?anchor=section-crafting&crafting_direction=inputs"
    || href === hash + "?anchor=section-crafting&crafting_direction=outputs") return href;
}

function targetId(link: HTMLAnchorElement): string | undefined {
  if (link.closest(".entry-nav-bar") || (link.closest(".entry-heading") && !link.closest(".mechanic-reading, .reading-mention"))) return;
  if (link.closest(".entry-detail-content--guide") && !link.matches(".reading-mention, .reading-mentions a")) return;
  const href = link.getAttribute("href");
  if (!href?.startsWith("#/entry/") || link.hasAttribute("download") || link.target) return;
  const route = resolveRoute(href).route;
  if (route.kind !== "entry") return;
  if (!route.query.size || recipeLink(route.entityId, link) || (route.query.size === 2 && isMentionAnchor(route.query.get("anchor"))
    && route.query.has("mention"))) return route.entityId;
}

function articleLink(id: string, source: ReaderSource, trigger?: HTMLElement) {
  const hash = entryHash(id);
  const mention = source.entry?.entity_id;
  if (!mention || !trigger?.closest(".reading-mentions li")) return recipeLink(id, trigger) ?? hash;
  return mentionDestination(id, mention, trigger.dataset.mentionHref);
}

function linkReason(trigger?: HTMLElement) {
  if (trigger?.closest(".reading-mentions li")) return t("正文提及", "Text mention");
  if (trigger?.closest(".reading-mention, .reading-mention-peek")) return t("文中词条", "In this passage");
  if (trigger?.closest(".entry-catalog .catalog-peers")) return t("同类词条", "Similar entry");
  return trigger?.closest(".mechanic-reading > div")?.querySelector(":scope > small")?.textContent;
}

// Adding or removing the side column can move a whole section above the source link.
function preserveTriggerPosition(trigger?: HTMLElement) {
  if (!trigger?.isConnected) return;
  const before = trigger.getBoundingClientRect();
  if (!before.height) return;
  return () => {
    const after = trigger.getBoundingClientRect();
    if (!after.height) return;
    const section = trigger.closest(".detail-section");
    const minTop = (section && parseFloat(getComputedStyle(section).scrollMarginTop))
      || trigger.closest(".app-shell")?.querySelector(".site-header")?.getBoundingClientRect().bottom || 0;
    const top = Math.max(minTop, Math.min(before.top, window.innerHeight - after.height));
    const shift = after.top - top;
    if (Math.abs(shift) >= 1) window.scrollTo({ top: Math.max(0, window.scrollY + shift), behavior: "instant" });
  };
}

function excerpt(detail: EntryDetailResponse, full: boolean, dataset: string, libraryName: string,
  source: ReaderSource, trigger?: HTMLElement): HTMLElement {
  const { entry, sections } = detail;
  const body = element("div", "wiki-reader__body");
  const names = displayEntryNames(entry.name_zh, entry.name_en);
  const title = element("header");
  const name = element("h2", undefined, names.primary);
  const hint = element("small");
  hint.textContent = [libraryName, entryTypeLabel(entry.detail_kind, entry.entity_type), linkReason(trigger),
    names.secondary].filter(Boolean).join(" · ");
  const icon = entryThumbnail(detail.image, names.primary, "default", dataset);
  if (icon) title.append(icon);
  title.append(name, hint);
  body.append(title);
  const catalog = catalogNavigation(detail, dataset);
  const onlyCatalog = catalogOnly(detail);
  if (onlyCatalog) body.append(catalogNotice());
  if (catalog) body.append(catalogTags(catalog, false));
  if (onlyCatalog) {
    if (full && catalog) appendCatalogPeers(body, catalog);
    return body;
  }
  if (dataset.endsWith("-guide")) {
    const readable = sections.some(section => section.kind === "overview"
      && ["available", "partial"].includes(section.availability));
    // Collected items use entry.description for indexing and carry their readable summary separately.
    if (readable && detail.mod_item) {
      const summary = element("p", "detail-description", t(detail.mod_item.summary_zh, detail.mod_item.summary_en).trim());
      if (summary.textContent) body.append(summary);
    } else if (readable) {
      const description = guideExcerpt(entry, sections);
      if (description) body.append(description);
    }
    if (body.childElementCount === 1) body.append(catalogNotice());
    return body;
  }

  const reason = renderSkillPreview(readSkillPreview(trigger), source, detail, dataset);
  if (reason) body.append(reason);
  const recipe = source.entry && recipeLink(entry.entity_id, trigger)
    ? recipePreviewSummary(trigger, detail, source.entry.entity_id, dataset) : undefined;
  if (recipe) body.append(recipe);
  const order = full
    ? ["overview", "biography", "starting_class", "skill", "acquisition", "weapon", "equipment", "armor", "spell", "mechanic", "drops", "evidence"]
    : ["overview", "biography", "starting_class", "mechanic", "skill", "acquisition"];
  for (const kind of order) {
    if (recipe && kind !== "overview") continue;
    const section = sections.find(item => item.kind === kind && ["available", "partial"].includes(item.availability));
    if (!section || !hasDetailContent(section, entry, sections, dataset)) continue;
    if (kind === "overview" && !hasItemDescription(section, entry, sections)) continue;
    if (kind === "skill" && section.data?.active_slot) {
      const slot = section.data.active_slot as { active_skill?: { entity_id: string; name_zh?: string; name_en?: string } };
      const skill = slot.active_skill;
      if (full && !reason && skill?.entity_id) {
        const row = element("p");
        const link = element("a");
        link.href = entryHash(skill.entity_id);
        link.textContent = displayEntryNames(skill.name_zh, skill.name_en).primary;
        row.append(t("自带战技 · ", "Default skill · "), link);
        body.append(row);
      }
      continue;
    }
    const node = renderDetailSection(section, entry, sections, dataset);
    if (!full) {
      const brief = node.querySelector(".detail-description, .acquisition-card, .skill-card p")?.textContent?.trim();
      if (!brief) continue;
      const copy = element("p", undefined, brief);
      body.append(copy);
      break;
    }
    for (const item of node.querySelectorAll("[id]")) item.removeAttribute("id");
    body.append(node);
  }
  if (body.childElementCount === 1) {
    const empty = element("p", "muted", t("暂无可预览的内容。", "No preview available."));
    body.append(empty);
  }
  return body;
}

export function mountReader(
  container: HTMLElement, sections: HTMLElement, api: ApiClient,
  source: ReaderSource, signal: AbortSignal,
  rememberOrigin?: (trigger: HTMLElement) => void,
  libraryName = datasetDisplayLabel(api.datasetId),
  linksAvailable?: Promise<boolean>, matrixAvailable?: Promise<boolean>,
) {
  const dataset = api.datasetId;
  const panel = element("dialog", "wiki-reader");
  panel.setAttribute("aria-label", t("词条预览", "Entry preview"));
  const tools = element("div", "wiki-reader__tools");
  let current: { id: string; detail?: EntryDetailResponse } | undefined;
  let origin: HTMLElement | undefined;
  let passage: { id: string; href: string } | undefined;
  const trail: ReaderStep[] = [];
  const sourceTrigger = () => trail.length ? undefined : origin;
  const destination = (id: string) => !trail.length && passage?.id === id ? passage.href : entryHash(id);
  const setOrigin = (trigger?: HTMLElement) => {
    origin?.removeAttribute("data-reading");
    if (origin?.hasAttribute("data-preview-id")) origin.setAttribute("aria-expanded", "false");
    origin = trigger;
    const id = trigger?.dataset.previewId ?? (trigger instanceof HTMLAnchorElement ? targetId(trigger) : undefined);
    passage = id && trigger?.isConnected && (trigger.dataset.mentionHref || recipeLink(id, trigger))
      ? { id, href: articleLink(id, source, trigger) } : undefined;
  };
  let pinned = false;
  let returningFocus = false;
  let sheet: { href: string; trigger: HTMLElement; id: string } | undefined;
  let request: AbortController | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let leave: ReturnType<typeof setTimeout> | undefined;
  const triggerKey = (item: HTMLElement) => item.dataset.previewId ?? item.getAttribute("href");
  const triggers = (key: string) => [...sections.querySelectorAll<HTMLElement>("[data-preview-id],a[href]")]
    .filter(item => triggerKey(item) === key);
  const viewingSheet = () => sheet?.href === location.href && history.state?.previewFor === location.href;
  const close = (focus = false) => {
    const returnFromSheet = pinned && viewingSheet();
    clearTimeout(timer);
    clearTimeout(leave);
    request?.abort();
    const target = origin;
    const restore = focus && panel.classList.contains("wiki-reader--side") ? preserveTriggerPosition(target) : undefined;
    current = undefined;
    setOrigin();
    trail.length = 0;
    pinned = false;
    returningFocus = true;
    if (panel.open && typeof panel.close === "function") panel.close();
    else panel.removeAttribute("open");
    panel.remove();
    if (focus && target?.isConnected) target.focus({ preventScroll: true });
    restore?.();
    returningFocus = false;
    if (!signal.aborted && returnFromSheet) history.back();
  };
  const floatingPosition = () => {
    if (!origin || pinned) return;
    positionReader(panel, origin);
  };
  // A sticky dialog must fit above the end of its grid, even when the site footer is visible.
  const fitSide = () => {
    if (!pinned || !panel.open || narrow()) return;
    const end = Math.floor(container.getBoundingClientRect().bottom);
    if (end < innerHeight) panel.style.setProperty("--reader-end", end + "px");
    else panel.style.removeProperty("--reader-end");
  };
  const back = () => {
    const previous = trail.pop();
    if (previous) void open(previous.id, true, previous);
  };
  const showDetail = (detail: EntryDetailResponse, previous?: ReaderStep) => {
    const body = excerpt(detail, pinned, dataset, libraryName, source, sourceTrigger());
    const name = body.querySelector("h2")?.textContent;
    if (name) panel.setAttribute("aria-label", t("词条预览", "Entry preview") + " · " + name);
    const id = detail.entry.entity_id;
    if (pinned && source.entry && request && !catalogOnly(detail)) {
      const active = request.signal;
      const reason = body.querySelector<HTMLElement>(".skill-preview");
      const context = readSkillPreview(sourceTrigger());
      if (destination(id) !== entryHash(id) && sourceTrigger()?.dataset.mentionHref) {
        void highlightMention(body, api, detail, source.entry.entity_id, active, destination(id)).catch(() => undefined);
      } else if (reason && context?.targetType === "weapon" && context.binding.ash_id
        && dataset === "eldenring" && detail.profile === "local-full") {
        void Promise.all([linksAvailable, matrixAvailable]).then(([links, matrix]) => {
          if (links && matrix && !active.aborted && panel.contains(reason)) {
            mountSkillAffinities(reason, context, detail, api, active);
          }
        }).catch(() => undefined);
      }
    }
    if (previous) {
      body.querySelectorAll("details").forEach((item, index) => { item.open = previous.expanded.includes(index); });
    }
    return body;
  };
  const restoreStep = (previous?: ReaderStep) => {
    panel.scrollTop = previous?.y ?? 0;
    if (!previous) return;
    const link = panel.querySelectorAll<HTMLAnchorElement>(".wiki-reader__body a[href]")[previous.index];
    if (link?.getAttribute("href") === previous.href) link.focus({ preventScroll: true });
  };
  const paint = (body: HTMLElement) => {
    if (!current) return;
    const modal = pinned && narrow();
    const openingSide = pinned && !modal && !panel.matches(".wiki-reader--side[open]");
    const restore = openingSide ? preserveTriggerPosition(origin) : undefined;
    const full = element("a", "button button--secondary");
    const href = destination(current.id);
    full.href = href;
    full.textContent = href === entryHash(current.id) ? t("打开词条", "Open entry")
      : sourceTrigger()?.dataset.mentionHref ? t("定位原文", "Open passage") : t("查看配方", "View recipe");
    full.dataset.promote = "true";
    const from = origin?.closest<HTMLElement>("[data-section-kind]")?.dataset.sectionKind;
    if (from) full.dataset.fromSection = from;
    const dismiss = control(t("关闭", "Close"), () => close(true));
    tools.replaceChildren();
    if (trail.length) tools.append(control(t("返回上条", "Previous entry"), back));
    if (!pinned) tools.append(control(t("并排阅读", "Pin beside article"), () => void open(current!.id, true)));
    tools.append(full, dismiss);
    panel.replaceChildren(tools, body);
    if (!panel.isConnected) container.append(panel);
    panel.className = `wiki-reader wiki-reader--${modal ? "sheet" : pinned ? "side" : "floating"}`;
    panel.style.removeProperty("top");
    panel.style.removeProperty("left");
    if (modal && !panel.open && typeof panel.showModal === "function") panel.showModal();
    else if (!panel.open) panel.setAttribute("open", "");
    panel.scrollTop = 0;
    if (pinned) {
      origin?.setAttribute("data-reading", "");
      if (origin?.hasAttribute("data-preview-id")) origin.setAttribute("aria-expanded", "true");
      dismiss.focus({ preventScroll: true });
    } else floatingPosition();
    restore?.();
    fitSide();
  };
  async function open(id: string, pin: boolean, previous?: ReaderStep) {
    clearTimeout(timer);
    clearTimeout(leave);
    if (signal.aborted || (!origin?.isConnected && !pinned)) return;
    pinned = pin;
    if (pin && narrow() && origin) {
      if (!viewingSheet()) {
        // Opening the full article replaces the sheet, so save the source before the push.
        rememberOrigin?.(origin);
        history.pushState({ ...history.state, previewFor: location.href }, "", location.href);
      }
      const rootId = trail[0]?.id ?? id;
      sheet = { href: location.href, trigger: origin, id: rootId };
      const trigger = triggerKey(origin);
      if (trigger) mobileSheet(api, source, { id: rootId, trigger, index: triggers(trigger).indexOf(origin) });
    }
    if (current?.id === id && current.detail) {
      paint(showDetail(current.detail));
      return;
    }
    request?.abort();
    const active = request = new AbortController();
    current = { id };
    const status = element("p", "wiki-reader__status");
    status.setAttribute("role", "status");
    status.textContent = t("正在读取词条…", "Loading entry…");
    panel.setAttribute("aria-label", t("词条预览", "Entry preview"));
    paint(status);
    try {
      const response = await api.entryDetail<EntryDetailResponse>(id, new URLSearchParams(), active.signal);
      if (active.signal.aborted || signal.aborted || api.datasetId !== dataset) return;
      if (response.entry?.entity_id !== id || response.build_id !== source.build_id || response.status !== "found"
        || (source.entry && source.data_version != null && response.data_version !== source.data_version)
        || ("dataset_id" in response && response.dataset_id !== dataset)
        || response.schema_version !== "entry-detail-v1" || !Array.isArray(response.sections)) throw new Error("Entry mismatch");
      current = { id, detail: response };
      status.replaceWith(showDetail(response, previous));
      restoreStep(previous);
      floatingPosition();
    } catch {
      if (!active.signal.aborted && !signal.aborted) {
        status.replaceChildren(t("无法读取预览。", "Preview unavailable. "),
          control(t("重试", "Retry"), () => void open(id, pinned, previous)));
        floatingPosition();
      }
    }
  }
  const hover = (target: EventTarget | null) => {
    if (returningFocus || pinned || narrow() || !(target instanceof Element)) return;
    const link = target.closest<HTMLAnchorElement>("a[href]");
    const id = link && targetId(link);
    if (!id || id === source.entry?.entity_id || !link) return;
    clearTimeout(leave);
    clearTimeout(timer);
    if (origin === link && current?.id === id) return;
    timer = setTimeout(() => {
      if (!link.isConnected) return;
      setOrigin(link);
      void open(id, false);
    }, 320);
  };
  const hideSoon = () => {
    if (pinned) return;
    clearTimeout(timer);
    clearTimeout(leave);
    leave = setTimeout(() => { if (!pinned) close(); }, 190);
  };
  sections.addEventListener("pointerover", e => { if (e.pointerType === "mouse") hover(e.target); }, { signal });
  sections.addEventListener("focusin", e => {
    if (e.target && !restoringReadingFocus.has(e.target)) hover(e.target);
  }, { signal });
  sections.addEventListener("pointerout", hideSoon, { signal });
  sections.addEventListener("focusout", hideSoon, { signal });
  sections.addEventListener("click", e => {
    const trigger = e.target instanceof Element ? e.target.closest<HTMLElement>("[data-preview-id]") : null;
    if (!trigger?.dataset.previewId) return;
    setOrigin(trigger);
    trail.length = 0;
    void open(trigger.dataset.previewId, true);
  }, { signal });
  sections.addEventListener("keydown", e => {
    if (e.key !== "Enter" || !e.altKey || !(e.target instanceof HTMLAnchorElement)) return;
    const id = targetId(e.target);
    if (!id || id === source.entry?.entity_id) return;
    e.preventDefault();
    setOrigin(e.target);
    trail.length = 0;
    void open(id, true);
  }, { signal });
  panel.onpointerenter = () => clearTimeout(leave);
  panel.addEventListener("focusin", () => clearTimeout(leave));
  panel.onpointerleave = hideSoon;
  panel.oncancel = event => { event.preventDefault(); close(true); };
  window.addEventListener("popstate", () => {
    if (api.datasetId !== dataset) return;
    if (!sheet && history.state?.previewFor) {
      const saved = mobileSheet(api, source);
      if (saved?.trigger && saved.href === history.state.previewFor) {
        const trigger = triggers(saved.trigger)[saved.index];
        if (trigger?.isConnected && (trigger instanceof HTMLAnchorElement
          ? targetId(trigger) === saved.id : trigger.dataset.previewId === saved.id && !trigger.matches(":disabled"))) {
          sheet = { trigger, href: location.href, id: saved.id };
          history.replaceState({ ...history.state, previewFor: sheet.href }, "");
        }
      }
    }
    if (sheet?.href !== location.href) return;
    if (!viewingSheet()) {
      if (panel.open) close(true);
    } else if (narrow() && !panel.open && sheet.trigger.isConnected) {
      setOrigin(sheet.trigger);
      void open(sheet.id, true);
    }
  }, { signal });
  panel.onclick = e => {
    if (e.target === panel && panel.classList.contains("wiki-reader--sheet")) {
      const rect = panel.getBoundingClientRect();
      if (e.clientY < rect.top) close(true);
      return;
    }
    if (e.button !== 0 || e.shiftKey || e.ctrlKey || e.altKey || e.metaKey || !(e.target instanceof Element)) return;
    const link = e.target.closest<HTMLAnchorElement>("a[href]");
    if (!link || !current) return;
    const id = targetId(link);
    if (link.hasAttribute("data-promote") || !id) {
      if (link.closest(".skill-affinities")) {
        link.dataset.promote = "true";
        link.dataset.fromSection = "skill_links";
      }
      if (!e.defaultPrevented && origin && !narrow()) rememberOrigin?.(origin);
      return;
    }
    e.preventDefault();
    if (id === source.entry?.entity_id) { close(true); return; }
    if (id === current.id) return;
    const links = [...panel.querySelectorAll<HTMLAnchorElement>(".wiki-reader__body a[href]")];
    const expanded = [...panel.querySelectorAll(".wiki-reader__body details")].flatMap((item, i) =>
      item.hasAttribute("open") ? [i] : []);
    trail.push({ id: current.id, y: panel.scrollTop, expanded, href: link.getAttribute("href")!, index: links.indexOf(link) });
    void open(id, true);
  };
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && panel.open && !event.defaultPrevented) {
      event.preventDefault();
      close(true);
    }
  }, { signal });
  window.addEventListener("scroll", () => { if (!pinned) close(); else fitSide(); }, { signal, passive: true });
  window.addEventListener("resize", () => {
    if (panel.open && (!pinned || panel.classList.contains("wiki-reader--sheet") !== narrow())) close(true);
    else fitSide();
  }, { signal });
  if (typeof ResizeObserver === "function") {
    const observer = new ResizeObserver(fitSide);
    observer.observe(sections);
    signal.addEventListener("abort", () => observer.disconnect(), { once: true });
  }
  signal.addEventListener("abort", () => close(), { once: true });
}
