import type { ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import { entryThumbnail } from "../components/entry-image";
import { datasetDisplayLabel, displayEntryNames, t } from "../i18n";
import { entryHash, resolveRoute } from "../router";
import { entryTypeLabel } from "./entry-controls";
import { hasDetailContent, hasItemDescription, renderDetailSection } from "./registry";

function control(text: string, click: () => void) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button--quiet";
  button.textContent = text;
  button.onclick = click;
  return button;
}

function targetId(link: HTMLAnchorElement): string | undefined {
  const href = link.getAttribute("href");
  if (!href?.startsWith("#/entry/") || link.hasAttribute("download") || link.target) return;
  const route = resolveRoute(href).route;
  if (route.kind !== "entry") return;
  if (!route.query.size || (route.query.size === 2 && route.query.get("anchor") === "section-overview"
    && route.query.has("mention"))) return route.entityId;
}

function excerpt(detail: EntryDetailResponse, full: boolean, dataset: string): HTMLElement {
  const { entry, sections } = detail;
  const body = document.createElement("div");
  body.className = "wiki-reader__body";
  const names = displayEntryNames(entry.name_zh, entry.name_en);
  const title = document.createElement("header");
  const name = document.createElement("h2");
  name.textContent = names.primary;
  const hint = document.createElement("small");
  hint.textContent = [datasetDisplayLabel(dataset), entryTypeLabel(entry.detail_kind, entry.entity_type),
    names.secondary].filter(Boolean).join(" · ");
  const icon = entryThumbnail(detail.image, names.primary, "default", dataset);
  if (icon) title.append(icon);
  title.append(name, hint);
  body.append(title);

  const order = full
    ? ["overview", "skill", "acquisition", "weapon", "equipment", "armor", "spell", "mechanic", "drops", "evidence"]
    : ["overview", "skill", "acquisition"];
  for (const kind of order) {
    const section = sections.find(item => item.kind === kind && ["available", "partial"].includes(item.availability));
    if (!section || !hasDetailContent(section, entry, sections, dataset)) continue;
    if (kind === "overview" && !hasItemDescription(section, entry, sections)) continue;
    if (kind === "skill" && section.data?.active_slot) {
      const slot = section.data.active_slot as { active_skill?: { entity_id: string; name_zh?: string; name_en?: string } };
      const skill = slot.active_skill;
      if (full && skill?.entity_id) {
        const row = document.createElement("p");
        const link = document.createElement("a");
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
      const copy = document.createElement("p");
      copy.textContent = brief;
      body.append(copy);
      break;
    }
    for (const item of node.querySelectorAll("[id]")) item.removeAttribute("id");
    body.append(node);
  }
  return body;
}

export function mountReader(
  container: HTMLElement, sections: HTMLElement, api: ApiClient,
  source: { build_id: string; entry?: Pick<EntryDetailResponse["entry"], "entity_id"> }, signal: AbortSignal,
) {
  const dataset = api.datasetId;
  const panel = document.createElement("dialog");
  panel.className = "wiki-reader";
  panel.setAttribute("aria-label", t("词条预览", "Entry preview"));
  const tools = document.createElement("div");
  tools.className = "wiki-reader__tools";
  let current: { id: string; detail?: EntryDetailResponse } | undefined;
  let origin: HTMLElement | undefined;
  const trail: { id: string; y: number }[] = [];
  let pinned = false;
  let returningFocus = false;
  let sheet: { href: string; trigger: HTMLElement; id: string } | undefined;
  let request: AbortController | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let leave: ReturnType<typeof setTimeout> | undefined;
  const narrow = () => window.innerWidth < 960;
  const viewingSheet = () => sheet && location.href === sheet.href && window.history.state?.previewFor === sheet.href;
  const close = (focus = false) => {
    const returnFromSheet = pinned && viewingSheet();
    clearTimeout(timer);
    clearTimeout(leave);
    request?.abort();
    const target = origin;
    current = origin = undefined;
    trail.length = 0;
    pinned = false;
    returningFocus = true;
    if (panel.open && typeof panel.close === "function") panel.close();
    else panel.removeAttribute("open");
    panel.remove();
    if (focus && target?.isConnected) target.focus({ preventScroll: true });
    returningFocus = false;
    if (!signal.aborted && returnFromSheet) window.history.back();
  };
  const floatingPosition = () => {
    if (!origin || pinned) return;
    const bounds = origin.getBoundingClientRect();
    const left = Math.max(10, Math.min(bounds.left, window.innerWidth - panel.offsetWidth - 12));
    const below = bounds.bottom + 6;
    const top = below + panel.offsetHeight < window.innerHeight - 10 ? below : Math.max(8, bounds.top - panel.offsetHeight - 6);
    panel.style.left = `${left}px`;
    panel.style.top = `${top}px`;
  };
  const back = () => {
    const previous = trail.pop();
    if (previous) void open(previous.id, true, previous.y);
  };
  const paint = (body: HTMLElement, y: number) => {
    if (!current) return;
    const full = document.createElement("a");
    full.className = "button button--secondary";
    full.href = entryHash(current.id);
    full.textContent = t("打开全文", "Open entry");
    full.dataset.promote = "true";
    const dismiss = control(t("关闭", "Close"), () => close(true));
    tools.replaceChildren();
    if (trail.length) tools.append(control(t("返回上条", "Previous entry"), back));
    if (!pinned) tools.append(control(t("并排阅读", "Pin beside article"), () => void open(current!.id, true)));
    tools.append(full, dismiss);
    panel.replaceChildren(tools, body);
    if (!panel.isConnected) container.append(panel);
    const modal = pinned && narrow();
    panel.className = `wiki-reader wiki-reader--${modal ? "sheet" : pinned ? "side" : "floating"}`;
    panel.style.removeProperty("top");
    panel.style.removeProperty("left");
    if (modal && !panel.open && typeof panel.showModal === "function") panel.showModal();
    else if (!panel.open) panel.setAttribute("open", "");
    panel.scrollTop = y;
    if (pinned) dismiss.focus({ preventScroll: true });
    else floatingPosition();
  };
  async function open(id: string, pin: boolean, y = 0) {
    clearTimeout(timer);
    clearTimeout(leave);
    if (signal.aborted || (!origin?.isConnected && !pinned)) return;
    pinned = pin;
    if (pin && narrow() && origin) {
      if (!viewingSheet()) {
        window.history.pushState({ ...window.history.state, previewFor: location.href }, "", location.href);
      }
      sheet = { href: location.href, trigger: origin, id };
    }
    if (current?.id === id && current.detail) {
      paint(excerpt(current.detail, pin, dataset), y);
      return;
    }
    request?.abort();
    const active = request = new AbortController();
    current = { id };
    const status = document.createElement("p");
    status.className = "wiki-reader__status";
    status.setAttribute("role", "status");
    status.textContent = t("正在读取词条…", "Loading entry…");
    paint(status, 0);
    try {
      const response = await api.entryDetail<EntryDetailResponse>(id, new URLSearchParams(), active.signal);
      if (active.signal.aborted || signal.aborted || api.datasetId !== dataset) return;
      if (response.entry?.entity_id !== id || response.build_id !== source.build_id || response.status !== "found"
        || response.schema_version !== "entry-detail-v1" || !Array.isArray(response.sections)) throw new Error("Entry mismatch");
      current = { id, detail: response };
      paint(excerpt(response, pinned, dataset), y);
    } catch {
      if (!active.signal.aborted && !signal.aborted) {
        status.replaceChildren(t("无法读取预览。", "Preview unavailable. "),
          control(t("重试", "Retry"), () => void open(id, pinned, y)));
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
      origin = link;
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
  sections.addEventListener("focusin", e => hover(e.target), { signal });
  sections.addEventListener("pointerout", hideSoon, { signal });
  sections.addEventListener("focusout", hideSoon, { signal });
  sections.addEventListener("click", e => {
    const trigger = e.target instanceof Element ? e.target.closest<HTMLElement>("[data-preview-id]") : null;
    if (!trigger?.dataset.previewId) return;
    origin = trigger;
    trail.length = 0;
    void open(trigger.dataset.previewId, true);
  }, { signal });
  sections.addEventListener("keydown", e => {
    if (e.key !== "Enter" || !e.altKey || !(e.target instanceof HTMLAnchorElement)) return;
    const id = targetId(e.target);
    if (!id || id === source.entry?.entity_id) return;
    e.preventDefault();
    origin = e.target;
    trail.length = 0;
    void open(id, true);
  }, { signal });
  panel.onpointerenter = () => clearTimeout(leave);
  panel.addEventListener("focusin", () => clearTimeout(leave));
  panel.onpointerleave = hideSoon;
  panel.oncancel = event => { event.preventDefault(); close(true); };
  window.addEventListener("popstate", () => {
    if (!sheet || location.href !== sheet.href) return;
    if (!viewingSheet()) {
      if (panel.open) close(true);
    } else if (narrow() && !panel.open && sheet.trigger.isConnected) {
      origin = sheet.trigger;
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
    if (!link || link.dataset.promote || !current) return;
    const id = targetId(link);
    if (!id) return;
    e.preventDefault();
    if (id === source.entry?.entity_id) { close(true); return; }
    if (id === current.id) return;
    trail.push({ id: current.id, y: panel.scrollTop });
    void open(id, true);
  };
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && panel.open && !event.defaultPrevented) {
      event.preventDefault();
      close(true);
    }
  }, { signal });
  window.addEventListener("scroll", () => { if (!pinned) close(); }, { signal, passive: true });
  window.addEventListener("resize", () => {
    if (panel.open && (!pinned || panel.classList.contains("wiki-reader--sheet") !== narrow())) close(true);
  }, { signal });
  signal.addEventListener("abort", () => close(), { once: true });
}
