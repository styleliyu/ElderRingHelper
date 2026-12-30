import { element, textLink } from "../dom";
export type ViewStateKind = "loading" | "empty" | "error" | "restricted";

export interface ViewState {
  kind: ViewStateKind;
  title: string;
  message?: string;
  action?: { label: string; href: string };
}

const ICONS: Record<ViewStateKind, string> = {
  loading: "···",
  empty: "○",
  error: "!",
  restricted: "◇",
};

export function createStatePanel(state: ViewState): HTMLElement {
  const panel = element("section", `state-panel state-panel--${state.kind}`);
  panel.dataset.state = state.kind;
  const loading = state.kind === "loading";
  panel.setAttribute("aria-live", state.kind === "error" ? "assertive" : "polite");
  panel.setAttribute("aria-busy", String(loading));

  const icon = element("span", "state-panel__icon", ICONS[state.kind]);
  icon.setAttribute("aria-hidden", "true");

  const copy = element("div");
  copy.append(element("h2", undefined, state.title));
  if (state.message) copy.append(element("p", undefined, state.message));
  if (state.action) copy.append(textLink(state.action.href, state.action.label));

  panel.append(icon, copy);
  return panel;
}
