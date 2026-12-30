import { t } from "../i18n";

function focusableControls(panel: HTMLElement): HTMLElement[] {
  return [...panel.querySelectorAll<HTMLElement>("button, input, select, summary, a[href]")]
    .filter(node => !node.matches(":disabled, input[type=hidden], [tabindex='-1']")
      && !node.closest("[hidden], [inert]")
      && (!node.closest("details:not([open])") || node.matches("details:not([open]) > summary"))
      && !node.matches("input[type=radio]:not(:checked)"));
}

/** Use one form for the desktop sidebar and the mobile filter sheet. */
export function mountFilterPanel(
  workspace: HTMLElement,
  form: HTMLFormElement,
  results: HTMLElement,
): () => void {
  const primary = form.querySelector<HTMLElement>(".search-primary")!;
  const panel = form.querySelector<HTMLElement>(".search-filters")!;
  const close = panel.querySelector<HTMLButtonElement>(".filter-close")!;
  const selected = form.querySelector<HTMLElement>(".selected-filters")!;
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "filter-orb";
  toggle.setAttribute("aria-controls", panel.id);
  toggle.setAttribute("aria-expanded", "false");
  const updateCount = (): void => {
    const count = selected.childElementCount;
    toggle.textContent = count ? `${t("筛选", "Filters")} (${count})` : t("筛选", "Filters");
  };
  const observer = new MutationObserver(updateCount);
  observer.observe(selected, { childList: true });
  updateCount();
  primary.querySelector(".search-options")!.append(toggle);
  function placeFilters(): void {
    const inSheet = workspace.classList.contains("filters-open");
    const showInline = !inSheet && window.matchMedia?.("(max-width: 57.999rem)").matches;
    if (selected.parentElement === (showInline ? primary : panel)) return;
    const focused = selected.querySelector<HTMLElement>(":focus");
    if (showInline) primary.append(selected);
    else close.parentElement!.after(selected);
    focused?.focus({ preventScroll: true });
  }
  placeFilters();
  const backdrop = document.createElement("div");
  backdrop.className = "filter-backdrop";
  backdrop.hidden = true;
  workspace.append(backdrop);

  let previousOverflow = "";
  const background = new Set<HTMLElement>();
  function deactivateBackground(): void {
    const shell = workspace.closest(".app-shell");
    const candidates = [
      primary, results, ...workspace.querySelectorAll<HTMLElement>(":scope > :not(form, .filter-backdrop)"),
      ...shell?.querySelectorAll<HTMLElement>(".site-header, .atlas-heading, .page-title, .site-footer, .settings-trigger") ?? [],
    ];
    for (const node of candidates) {
      if (!node.inert && !node.contains(panel)) {
        node.inert = true;
        background.add(node);
      }
    }
  }
  function dismiss(restoreFocus = true): void {
    if (!workspace.classList.contains("filters-open")) return;
    workspace.classList.remove("filters-open");
    backdrop.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
    panel.removeAttribute("role");
    panel.removeAttribute("aria-modal");
    document.body.style.overflow = previousOverflow;
    for (const node of background) node.inert = false;
    background.clear();
    placeFilters();
    if (restoreFocus) {
      const message = panel.querySelector(".numeric-message:not([hidden])");
      if (message) {
        const alert = primary.querySelector<HTMLElement>(".form-error")!;
        alert.textContent = message.textContent;
        alert.hidden = false;
      }
      toggle.focus({ preventScroll: true });
    }
  }
  const invalidStat = () => panel.querySelector<HTMLElement>(".numeric-row [aria-invalid=true]");
  function focusError(input: HTMLElement) {
    input.parentElement?.scrollIntoView?.({ block: "center", behavior: "instant" });
    input.focus({ preventScroll: true });
  }
  toggle.onclick = () => {
    if (workspace.classList.contains("filters-open")) return;
    previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    workspace.classList.add("filters-open");
    placeFilters();
    backdrop.hidden = false;
    toggle.setAttribute("aria-expanded", "true");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
    deactivateBackground();
    panel.scrollTop = 0;
    const invalid = invalidStat();
    if (invalid) focusError(invalid);
    else close.focus({ preventScroll: true });
  };
  backdrop.onclick = () => dismiss();
  close.onclick = () => {
    const invalid = invalidStat();
    if (invalid) focusError(invalid);
    else dismiss();
  };
  function onSubmit(event: SubmitEvent): void {
    const invalid = invalidStat();
    if (event.target !== form || !invalid) return;
    event.preventDefault();
    if (toggle.getClientRects().length && backdrop.hidden) toggle.click();
    else focusError(invalid);
  }
  function guardDraft(event: MouseEvent) {
    if (!(event.target instanceof Element && event.target.closest("button[data-category]")) || !invalidStat()) return;
    event.stopPropagation();
    toggle.click();
  }
  primary.addEventListener("click", guardDraft, true);
  workspace.addEventListener("submit", onSubmit);
  const onResize = (): void => {
    if (window.matchMedia?.("(min-width: 58rem)").matches) dismiss(false);
    placeFilters();
  };
  const onKeydown = (event: KeyboardEvent): void => {
    if (event.isComposing || event.defaultPrevented) return;
    if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey
      && !form.closest("[inert]") && !document.querySelector("dialog[open], [aria-modal=true]")
      && !(event.target instanceof Element && event.target.closest("input, textarea, select, [contenteditable]"))) {
      event.preventDefault();
      const query = form.querySelector<HTMLInputElement>("[name=query]")!;
      query.focus();
      query.select();
      return;
    }
    if (!workspace.classList.contains("filters-open")) return;
    if (event.key === "Escape") {
      event.preventDefault();
      dismiss();
    }
    if (event.key === "Tab") {
      const controls = focusableControls(panel);
      const first = controls[0], last = controls.at(-1);
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    }
  };
  window.addEventListener("resize", onResize);
  document.addEventListener("keydown", onKeydown);
  return () => {
    dismiss(false);
    observer.disconnect();
    primary.removeEventListener("click", guardDraft, true);
    workspace.removeEventListener("submit", onSubmit);
    window.removeEventListener("resize", onResize);
    document.removeEventListener("keydown", onKeydown);
    backdrop.remove();
    toggle.remove();
    close.onclick = null;
  };
}
