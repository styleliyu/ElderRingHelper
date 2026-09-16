export type ViewStateKind = "loading" | "empty" | "error" | "restricted";

export interface ViewState {
  kind: ViewStateKind;
  title: string;
  message: string;
  action?: { label: string; href: string };
}

const ICONS: Record<ViewStateKind, string> = {
  loading: "···",
  empty: "○",
  error: "!",
  restricted: "◇",
};

export function createStatePanel(state: ViewState): HTMLElement {
  const panel = document.createElement("section");
  panel.className = `state-panel state-panel--${state.kind}`;
  panel.dataset.state = state.kind;
  panel.setAttribute("aria-live", state.kind === "loading" ? "polite" : "assertive");
  panel.setAttribute("aria-busy", state.kind === "loading" ? "true" : "false");

  const icon = document.createElement("span");
  icon.className = "state-panel__icon";
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = ICONS[state.kind];

  const copy = document.createElement("div");
  const title = document.createElement("h2");
  title.textContent = state.title;
  const message = document.createElement("p");
  message.textContent = state.message;
  copy.append(title, message);

  if (state.action) {
    const link = document.createElement("a");
    link.className = "text-link";
    link.href = state.action.href;
    link.textContent = state.action.label;
    copy.append(link);
  }

  panel.append(icon, copy);
  return panel;
}
