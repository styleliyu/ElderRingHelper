import type { DatasetChoice } from "../api/types";
import { resolveRoute } from "../router";
import type { PairTarget } from "./icon-pair";
import type { LookupTarget } from "./icon-lookup";
import { ownsEntry } from "./multi-icon-source";
import { MAX_OBJECTS } from "./object-selection";
import { canLookupTarget } from "./reverse-links";

export interface LookupView extends Omit<PairTarget, "name"> {
  first?: string;
  additional?: string[];
  picked?: true;
  recipe?: string;
  entry: boolean;
  target: string;
  group: number;
  index: number;
  size: number;
  kind?: string;
  filter?: string;
  category?: string;
  relation?: string;
  top: number;
  scrollable?: boolean;
}

function destination(link: HTMLAnchorElement) {
  const route = resolveRoute(link.hash).route;
  return route.kind === "entry" ? route.entityId : undefined;
}

const groups = (result: HTMLElement) => [...result.querySelectorAll<HTMLElement>(".icon-lookup__group")];
const validTarget = (owner: string, id: string) =>
  typeof id === "string" && ownsEntry(owner, id, id.split(":")[1] ?? "");
const version = (value: unknown) => typeof value === "string" && /^[A-Za-z0-9._:-]{1,128}$/.test(value);
const recipeId = (value: unknown) => typeof value === "string" && /^er:recipe:[1-9]\d{0,9}$/.test(value);

function validSelection({ owner, type, id, first, additional, entry, picked, target, recipe }: LookupView) {
  if (first === undefined) return additional === undefined && picked === undefined;
  if (entry || owner.endsWith("-guide") || first === id || !["skill", "material"].includes(type)
    || !ownsEntry(owner, first, type)) return false;
  if (additional !== undefined && (!Array.isArray(additional) || !additional.length || additional.length > MAX_OBJECTS - 2)) return false;
  const keys = [first, ...(additional ?? []), id];
  if (picked !== undefined && (picked !== true || recipe !== undefined || !keys.includes(target))) return false;
  if (additional === undefined) return true;
  const format = type === "material" ? /^er:goods:[1-9]\d{0,19}$/ : /^er:skill:[1-9]\d{0,19}$/;
  return new Set(keys).size === keys.length && keys.every(key => ownsEntry(owner, key, type) && format.test(key));
}

export function rememberLookup(
  result: HTMLElement, item: PairTarget, previous: string[], entry: boolean, selection?: HTMLElement,
) {
  const { owner, type, id, build, revision } = item;
  if (!version(build) || (revision != null && !version(revision))) return;
  const remember = (event: MouseEvent) => {
    if (!result.isConnected || result.hidden || event.defaultPrevented || event.button
      || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const link = event.target instanceof Element && event.target.closest("a");
    const section = link && link.closest<HTMLElement>(".icon-lookup__group, .object-selection");
    if (!link || !section || link.target || link.origin !== location.origin || link.pathname !== location.pathname) return;
    const target = destination(link);
    if (!target || !validTarget(owner, target)) return;
    const picked = section === selection;
    if (picked && target !== id && !previous.includes(target)) return;
    const origin = picked ? groups(result)[0] : section;
    const recipe = link.closest("li")?.dataset.recipe;
    const dialog = link.closest("dialog");
    const iconLookup: LookupView = {
      owner, type, id, build, revision, first: previous[0], entry, target,
      additional: previous.length > 1 ? previous.slice(1) : undefined,
      picked: picked ? true : undefined,
      recipe: recipeId(recipe) ? recipe : undefined,
      filter: result.querySelector<HTMLInputElement>(".relation-filter input")?.value.slice(0, 80),
      category: result.querySelector<HTMLSelectElement>(".relation-filter select")?.value,
      relation: previous.length || origin?.dataset.kind ? undefined : origin?.dataset.relation,
      group: picked ? 0 : groups(result).indexOf(section), index: [...section.querySelectorAll("a")].indexOf(link),
      size: origin?.querySelectorAll("li").length ?? 0, kind: origin?.dataset.kind, top: link.getBoundingClientRect().top,
      scrollable: !!dialog && dialog.scrollHeight > dialog.clientHeight,
    };
    try { history.replaceState({ ...history.state, iconLookup }, ""); } catch { /* Navigation still works. */ }
  };
  result.onclick = remember;
  if (selection) selection.onclick = remember;
}

export function takeLookup(choices: DatasetChoice[], source?: LookupTarget, previous?: LookupView): LookupView | undefined {
  const view: LookupView | undefined = history.state?.iconLookup ?? previous;
  if (!view) return;
  if (view !== previous) {
    const state = { ...history.state };
    delete state.iconLookup;
    try { history.replaceState(state, ""); } catch { return; }
  }
  const { owner, type, id, build, target } = view;
  if (view.entry !== !!source || (source && (source.id !== id || source.build !== build || source.type !== type))
    || !canLookupTarget(choices.find(book => book.id === owner), type) || !ownsEntry(owner, id, type)
    || !validSelection(view) || (view.recipe !== undefined && !recipeId(view.recipe))
    || !version(build) || (view.revision != null && !version(view.revision)) || !validTarget(owner, target)
    || ![view.size, view.group, view.index].every(n => Number.isSafeInteger(n) && n >= 0) || !Number.isFinite(view.top)) return;
  return view;
}

export function refocusLookup(result: HTMLElement, view: LookupView) {
  const sections = groups(result);
  const section = view.picked ? result.parentElement?.querySelector<HTMLElement>(".object-selection")
    : view.kind ? sections.find(s => s.dataset.kind === view.kind)
    : view.relation ? sections.find(s => s.dataset.relation === view.relation) : sections[view.group];
  if (!section) return;
  if (section.hidden) return;
  const link = view.recipe
    ? [...section.querySelectorAll<HTMLAnchorElement>("li[data-recipe] a")].find(a =>
      a.closest("li")?.dataset.recipe === view.recipe && destination(a) === view.target)
    : section.querySelectorAll("a")[view.index];
  // The article reader may have focused this link while another group was still loading.
  if (!link || destination(link) !== view.target || (document.activeElement !== result && document.activeElement !== link)) return;
  const fold = link.closest("details");
  if (fold) fold.open = true;
  link.focus({ preventScroll: true });
  const dialog = result.closest("dialog");
  if (dialog) dialog.scrollTop += link.getBoundingClientRect().top - view.top;
  link.scrollIntoView?.({ block: "nearest" });
}
