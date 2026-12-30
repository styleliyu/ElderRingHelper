import { temporaryFailure } from "../api/client";
import { button, element, statusElement, textLink } from "../dom";
import { getLocale, t } from "../i18n";
import type { createIconLookup } from "./icon-lookup";
import type { Choice } from "./screenshot-selected";
import { canReadShared } from "./shared-relations";

export type Picked = Pick<Choice, "crop" | "target">;
export type CropLookup = Pick<ReturnType<typeof createIconLookup>, "canPair" | "recipeClient" | "clear">;

export function keepIconPosition() {
  const item = document.activeElement;
  if (!item?.closest(".multi-icon-group, .visual-grid")) return;
  const pane = item.closest(".icon-matches");
  const viewport = pane && getComputedStyle(pane).overflowY === "auto" ? pane : item.closest("dialog");
  if (!viewport) return;
  const top = item.getBoundingClientRect().top;
  return () => {
    if (item === document.activeElement) viewport.scrollTop += item.getBoundingClientRect().top - top;
  };
}

type CropSection = {
  title: string;
  unavailable: string;
  allowed: () => boolean;
  read: (status: HTMLElement, body: HTMLElement, signal: AbortSignal, current: () => boolean) => Promise<void>;
};

export function showCropLinks(status: HTMLElement, body: HTMLElement, list: HTMLElement) {
  status.textContent = "";
  body.append(list);
  if (document.activeElement === status) list.querySelector("a")?.focus();
}

export function cropSection(
  area: HTMLDetailsElement, { title, allowed, read, unavailable }: CropSection,
  valid: () => boolean, lookup?: CropLookup,
) {
  const status = statusElement("div", "muted");
  const body = element("div");
  area.append(element("summary", "", title), status, body);
  let request: AbortController | undefined;
  function stop() {
    request?.abort();
    request = undefined;
    status.textContent = "";
    body.replaceChildren();
  }
  function load() {
    stop();
    if (!area.open || !valid() || !allowed()) return;
    lookup?.clear();
    const locale = getLocale();
    const { signal } = request = new AbortController();
    const current = () => !signal.aborted && area.open && area.isConnected && !area.hidden
      && locale === getLocale() && valid() && allowed();
    void read(status, body, signal, current).catch(error => {
      if (!current()) return;
      readFailure(status, error, load, unavailable);
      request?.abort();
    });
  }
  area.ontoggle = load;
  return () => { area.ontoggle = null; stop(); area.replaceChildren(); };
}

export function mountCropSections(
  host: HTMLElement, className: string, lookup: CropLookup,
  sections: (picks: readonly Picked[], add: (section: CropSection) => void) => void,
) {
  const panel = element("div", className + " screenshot-relations");
  panel.hidden = true;
  host.append(panel);
  let previous: readonly Picked[] | undefined;
  const cleanups: (() => void)[] = [];
  function clear() {
    previous = undefined;
    for (const cleanup of cleanups.splice(0)) cleanup();
    panel.replaceChildren();
    panel.hidden = true;
  }
  function sync(picks: readonly Picked[], valid: () => boolean) {
    if (previous === picks) return;
    clear();
    previous = picks;
    sections(picks, section => {
      if (!section.allowed()) return;
      const area = element("details");
      panel.append(area);
      panel.hidden = false;
      cleanups.push(cropSection(area, section, () => !panel.hidden && valid(), lookup));
    });
  }
  return { sync, clear };
}

export function cropLibrary(lookup: CropLookup, owner: string, type: "skill" | "material") {
  try {
    const api = lookup.recipeClient(owner, type);
    if (api && canReadShared(api, owner)) return api;
  } catch { return; }
}

export function groupedCrops(picks: readonly Picked[], accepts: (item: Picked["target"]) => boolean) {
  const books = new Map<string, Picked[]>();
  const conflicts = new Set<string>();
  for (const pick of picks) {
    if (!accepts(pick.target)) continue;
    const { owner, type, id, name, build } = pick.target;
    const entries = books.get(owner);
    if (!entries) {
      books.set(owner, [pick]);
      continue;
    }
    const prior = entries.find(item => item.target.id === id)?.target;
    if (entries[0]!.target.build !== build || (prior && (prior.name !== name || prior.type !== type))) conflicts.add(owner);
    if (!prior) entries.push(pick);
  }
  for (const owner of conflicts) books.delete(owner);
  return books;
}

export function cropLabel(pick: Picked, others: Picked[]) {
  const name = pick.target.name;
  return others.some(other => other !== pick && other.target.name === name) ? name + "（" + pick.crop + "）" : name;
}

export function entryLink(href: string, name: string, current: () => boolean) {
  const link = textLink(href, name);
  link.target = "_blank";
  link.title = t("在新标签页打开", "Open in a new tab");
  link.rel = "noopener noreferrer";
  link.onclick = link.onauxclick = (event: Event) => {
    if (!current() || !link.isConnected || link.origin !== location.origin || link.getAttribute("href") !== href) {
      event.preventDefault();
    }
  };
  return link;
}

export function readFailure(status: HTMLElement, error: unknown, reload: () => void, unavailable: string) {
  if (!temporaryFailure(error)) {
    status.textContent = unavailable;
    return;
  }
  const retry = button(t("重试", "Retry"), () => {
    if (!retry.isConnected) return;
    status.tabIndex = -1;
    status.focus();
    reload();
  }, "text-link");
  status.replaceChildren(t("暂时无法读取。", "Temporarily unavailable. "), retry);
}
