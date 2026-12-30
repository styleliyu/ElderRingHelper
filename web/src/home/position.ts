import { originQuery } from "../atlas-navigation";

const dialog = "dialog, [role=dialog]";
const homeEntries = ":is(.wiki-home__intro, .wiki-home__recent, .wiki-home__collection-resume, .wiki-home__pairs,"
  + " .wiki-home__directory, .wiki-home__topics, .mod-mechanics-shelf) a[href]:not([target]), "
  + ".wiki-home__tools > button";
export const visitKeys = new WeakMap<HTMLAnchorElement, string>();

function homeKey(target: HTMLElement) {
  if (target instanceof HTMLAnchorElement) {
    const source = target.closest(".mechanics-directory") ? "m:" : "";
    return target.dataset.homePairKey ?? visitKeys.get(target) ?? source + originQuery(target.search) + target.hash;
  }
  return target.matches(".icon-trigger") ? "image" : target.matches(".icon-lookup-trigger") ? "lookup" : target.tagName;
}

// Keep unsubmitted text out of addresses, history state and browser storage.
const drafts = new Map<number, { scope: string; value: string; start: number; end: number }>();
let nextDraft = Date.now();
function keepDraft(input: HTMLInputElement) {
  drafts.delete(history.state?.homeDraft);
  if (!input.value) return;
  const id = ++nextDraft;
  drafts.set(id, {
    scope: originQuery(location.search), value: input.value.slice(0, input.maxLength),
    start: input.selectionStart ?? 0, end: input.selectionEnd ?? 0,
  });
  if (drafts.size > 12) drafts.delete(drafts.keys().next().value!);
  return id;
}

export function saveHome(target: HTMLElement, input: HTMLInputElement) {
  const homeView = { key: homeKey(target), top: target.getBoundingClientRect().top };
  const homeResume = target.closest<HTMLElement>("[data-resume]")?.dataset.resume ?? history.state?.homeResume;
  history.replaceState({ ...history.state, homeView, homeResume, homeScroll: undefined, homeDraft: keepDraft(input) }, "");
}

export function rememberHome(root: HTMLElement) {
  const input = root.querySelector<HTMLInputElement>(".wiki-home__query [name=query]");
  if (!input || !location.hash.startsWith("#/home")) return;
  history.replaceState({ ...history.state, homeView: undefined, homeScroll: scrollY, homeDraft: keepDraft(input) }, "");
}

export function homePosition(home: HTMLElement, input: HTMLInputElement, signal: AbortSignal) {
  home.addEventListener("click", event => {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey) return;
    if (!(event.target instanceof Element) || event.target.closest(dialog)) return;
    const entry = event.target.closest<HTMLElement>(homeEntries + ", .search-bar > .suggestions a[href]:not([target])");
    if (entry) saveHome(entry.closest(".suggestions") ? input : entry, input);
  }, { signal });

  const draft = drafts.get(history.state?.homeDraft);
  if (draft?.scope === originQuery(location.search)) {
    input.value = draft.value;
    input.setSelectionRange(draft.start, draft.end);
  }
  const view = history.state?.homeView, position = history.state?.homeScroll;
  const byKey = Number.isFinite(view?.top) && typeof view?.key === "string";
  if (!byKey && !Number.isFinite(position)) return;
  let stopped = false;
  let lastY: number;
  for (const type of ["pointerdown", "touchstart", "wheel", "keydown"]) {
    addEventListener(type, () => { stopped = true; }, { capture: true, passive: true, signal });
  }
  addEventListener("scroll", () => {
    if (scrollY === lastY) return;
    stopped = true;
    if (history.state?.homeView === view && history.state?.homeScroll === position) {
      history.replaceState({ ...history.state, homeView: undefined, homeScroll: undefined }, "");
    }
  }, { signal });
  const restore = () => {
    if (stopped || signal.aborted || !home.isConnected) return;
    if (!byKey) {
      if (scrollY !== position) scrollTo({ top: position, behavior: "instant" });
      lastY = scrollY;
      return;
    }
    const target = [...home.querySelectorAll<HTMLElement>(homeEntries + ", .wiki-home__query :is(input, button)")]
      .find(el => !el.closest(dialog + ", [hidden], [inert]") && homeKey(el) === view.key);
    if (target) {
      const active = document.activeElement;
      if (active === document.body) target.focus({ preventScroll: true });
      else if (active !== target && !(target.closest(".wiki-home__tools") && active?.closest(dialog))) return;
      const header = home.closest(".app-shell")?.querySelector<HTMLElement>(".site-header");
      const inset = header && getComputedStyle(header).position === "sticky" ? header.offsetHeight : 0;
      const rect = target.getBoundingClientRect();
      const top = Math.max(inset, Math.min(view.top, innerHeight - rect.height));
      const shift = rect.top - top;
      if (Math.abs(shift) > 1) scrollTo({ top: Math.max(0, scrollY + shift), behavior: "instant" });
    }
    lastY = scrollY;
  };
  queueMicrotask(restore);
  return restore;
}
