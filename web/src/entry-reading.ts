import type { EntryDetailResponse } from "./api/types";
import type { MatrixView } from "./entry-detail/matrix-table";
import type { RelationSnapshot } from "./entry-detail/relation-view";
import { resolveRoute } from "./router";

interface Views {
  mentions: { expanded: boolean; cursors: string[] };
  matrix: MatrixView & { open: boolean };
  relations: RelationSnapshot;
}

export interface PanelHistory {
  read<K extends keyof Views>(view: K): Views[K] | undefined;
  write<K extends keyof Views>(view: K, data: Views[K]): void;
}

export function panelHistory(
  content: HTMLElement, owner: string, build: string, id: string, history: History, location: Location,
): PanelHistory {
  const key = JSON.stringify([owner, build, id]);
  const current = () => history.state?.entryViews?.key === key ? history.state.entryViews : {};
  return {
    read: name => current()[name],
    write(name, data) {
      const route = resolveRoute(location.hash).route;
      if (!content.isConnected || route.kind !== "entry" || route.entityId !== id
        || (new URLSearchParams(location.search).get("dataset") ?? "eldenring") !== owner) return;
      const previous = current();
      if (JSON.stringify(previous[name]) === JSON.stringify(data)) return;
      history.replaceState({ ...history.state, entryViews: { ...previous, key, [name]: data } }, "", location.href);
    },
  };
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
  enemy?: string[];
  acquisition?: { method: string; expanded: boolean };
  focus?: string;
  focusSection?: string;
  focusIndex?: number;
}

function restoreSelect(select: HTMLSelectElement | null, value: string | undefined): boolean {
  if (!select || typeof value !== "string" || ![...select.options].some(item => item.value === value)) return false;
  if (select.value !== value) {
    select.value = value;
    select.dispatchEvent(new Event("change"));
  }
  return true;
}

export function rememberReading(
  content: HTMLElement, owner: string, detail: EntryDetailResponse, history: History, location: Location,
) {
  const entity = detail.entry.entity_id;
  const build = detail.build_id;
  const sections = () => [...content.querySelectorAll<HTMLElement>(".detail-sections > [id]")];
  const sameLinks = (parent: HTMLElement, href: string) =>
    [...parent.querySelectorAll<HTMLAnchorElement>("a[href]")].filter(item => item.getAttribute("href") === href);
  const old = history.state?.reading as ReadingPosition | undefined;
  let stopRestore: (() => void) | undefined;
  const current = () => {
    const route = resolveRoute(location.hash).route;
    return content.isConnected && route.kind === "entry" && route.entityId === entity
      && (new URLSearchParams(location.search).get("dataset") ?? "eldenring") === owner;
  };
  if (old?.owner === owner && old.entity === entity && old.build === build && Number.isFinite(old.y)) {
    for (const section of sections()) {
      if (section instanceof HTMLDetailsElement && section.dataset.sectionKind !== "questline" && Array.isArray(old.open)) {
        section.open = old.open.includes(section.id);
      }
      if (Array.isArray(old.collapsed) && old.collapsed.includes(section.id) !== section.classList.contains("detail-section--collapsed")) {
        section.querySelector<HTMLButtonElement>(":scope > .detail-section__header .section-collapse-toggle")?.click();
      }
    }
    if (Array.isArray(old.enemy)) {
      for (const [i, value] of old.enemy.slice(0, 5).entries()) {
        // Upstream selectors rebuild the choices for each subsequent stage.
        const select = content.querySelectorAll<HTMLSelectElement>(".enemy-controls select").item(i);
        if (!restoreSelect(select, value)) break;
      }
    }
    if (old.acquisition) {
      restoreSelect(content.querySelector(".acquisition-filter select"), old.acquisition.method);
      const more = content.querySelector<HTMLButtonElement>(".acquisition-more-toggle");
      if (more && !more.hidden && old.acquisition.expanded === true && more.getAttribute("aria-expanded") !== "true") more.click();
    }
    let pendingFocus = old.focus;
    const restore = () => {
      if (!current()) return;
      const anchor = sections().find(section => section.id === old.section);
      const bounds = anchor?.getBoundingClientRect();
      const y = old.y > 0 && bounds?.height && old.offset !== undefined && Number.isFinite(old.offset)
        ? window.scrollY + bounds.top - old.offset : old.y;
      if (Math.abs(window.scrollY - y) > 1) window.scrollTo?.({ top: Math.max(0, y), behavior: "instant" });
      if (pendingFocus) {
        const parent = old.focusSection ? sections().find(section => section.id === old.focusSection) : content;
        const link = parent && sameLinks(parent, pendingFocus)[old.focusIndex ?? 0];
        if (link) {
          pendingFocus = undefined;
          link.focus({ preventScroll: true });
        }
      }
    };
    restore();
    // Late edition badges, image actions and relationship lists can move the section.
    if (old.y > 0 || pendingFocus) {
      const settled = new AbortController();
      const resize = typeof ResizeObserver !== "undefined" ? new ResizeObserver(restore) : undefined;
      resize?.observe(content);
      const lateLink = pendingFocus ? new MutationObserver(() => {
        if (pendingFocus) restore();
        if (!pendingFocus) lateLink?.disconnect();
      }) : undefined;
      lateLink?.observe(content, { subtree: true, childList: true });
      const stop = () => {
        resize?.disconnect();
        lateLink?.disconnect();
        settled.abort();
        clearTimeout(timeout);
      };
      const timeout = setTimeout(stop, 1200);
      for (const type of ["pointerdown", "wheel", "keydown", "touchstart"]) {
        window.addEventListener(type, stop, { capture: true, passive: true, signal: settled.signal });
      }
      stopRestore = stop;
    }
  }

  let timer: ReturnType<typeof setTimeout> | undefined;
  const save = (event?: Event) => {
    if (!current()) return;
    const nodes = sections();
    const anchor = nodes.find(section => section.getBoundingClientRect().bottom > 90);
    const clicked = event?.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
    const focused = clicked ?? document.activeElement;
    const link = focused instanceof HTMLAnchorElement && content.contains(focused) ? focused : null;
    const focus = link?.getAttribute("href") ?? undefined;
    const parent = link?.closest<HTMLElement>(".detail-sections > [id]");
    const reading: ReadingPosition = {
      owner, entity, build, y: window.scrollY,
      section: anchor?.id, offset: anchor?.getBoundingClientRect().top,
      collapsed: nodes.filter(node => node.classList.contains("detail-section--collapsed")).map(node => node.id),
      open: nodes.filter(node => node instanceof HTMLDetailsElement && node.open).map(node => node.id),
      enemy: [...content.querySelectorAll<HTMLSelectElement>(".enemy-controls select")].map(select => select.value),
      acquisition: {
        method: content.querySelector<HTMLSelectElement>(".acquisition-filter select")?.value ?? "",
        expanded: content.querySelector(".acquisition-more-toggle")?.getAttribute("aria-expanded") === "true",
      },
      focus, focusSection: parent?.id,
      focusIndex: link && focus ? sameLinks(parent ?? content, focus).indexOf(link) : undefined,
    };
    history.replaceState({ ...history.state, reading }, "", location.href);
  };
  const scroll = () => {
    if (timer === undefined) timer = setTimeout(() => { timer = undefined; save(); }, 180);
  };
  const capture = (event: Event) => {
    if (event.target instanceof Element && event.target.closest("a[href], .dataset-picker__trigger")) save(event);
  };
  window.addEventListener("scroll", scroll, { passive: true });
  window.addEventListener("pagehide", save);
  document.addEventListener("click", capture, true);
  content.addEventListener("change", scroll);
  content.addEventListener("toggle", scroll, true);
  return {
    save,
    dispose: () => {
      stopRestore?.();
      clearTimeout(timer);
      window.removeEventListener("scroll", scroll);
      window.removeEventListener("pagehide", save);
      document.removeEventListener("click", capture, true);
      content.removeEventListener("change", scroll);
      content.removeEventListener("toggle", scroll, true);
    },
  };
}
