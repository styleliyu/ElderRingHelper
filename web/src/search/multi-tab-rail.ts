import { t } from "../i18n";
import { button, node } from "./multi-results";

export function mountTabRail(tabs: HTMLElement, compact: HTMLElement, signal: AbortSignal) {
  const rail = node("div", "multi-tab-rail");
  tabs.id = "multi-tabs";
  const choices = tabs.querySelectorAll<HTMLButtonElement>(".multi-tab");
  const last = choices.item(choices.length - 1);
  const hint = tabs.querySelector<HTMLElement>(".multi-nav-hint");
  let selected: HTMLButtonElement | undefined;
  let manual = false;
  let position = 0;

  function arrow(step: -1 | 1): HTMLButtonElement {
    const control = button("multi-tab-scroll", "", () => {
      if (signal.aborted || control.getAttribute("aria-disabled") === "true") return;
      manual = true;
      move(tabs.scrollLeft + step * Math.floor(tabs.clientWidth * .8));
    });
    const direction = step < 0 ? "left" : "right";
    control.id = "multi-tabs-" + direction;
    control.dataset.direction = direction;
    control.title = step < 0 ? t("查看左侧资料库", "Show datasets to the left")
      : t("查看右侧资料库", "Show datasets to the right");
    control.setAttribute("aria-label", control.title);
    control.setAttribute("aria-controls", tabs.id);
    control.hidden = true;
    return control;
  }
  const left = arrow(-1), right = arrow(1);
  rail.append(left, tabs, right, compact);

  const limit = () => Math.max(0, tabs.scrollWidth - tabs.clientWidth);
  function edge(control: HTMLButtonElement, reached: boolean): void {
    control.setAttribute("aria-disabled", String(reached));
    control.tabIndex = reached ? -1 : 0;
  }
  function syncEdges(): void {
    position = tabs.scrollLeft;
    edge(left, position <= 1);
    edge(right, limit() - position <= 1);
  }
  function move(next: number): void {
    tabs.scrollLeft = Math.max(0, Math.min(limit(), next));
    syncEdges();
  }
  function reveal(tab: HTMLButtonElement): void {
    const width = tabs.clientWidth;
    if (!width) return;
    const x = tab.offsetLeft, size = tab.offsetWidth;
    if (x < tabs.scrollLeft || x + size > tabs.scrollLeft + width) move(x - (width - size) / 2);
    else syncEdges();
  }

  function layout(changed = false): void {
    if (signal.aborted) return;
    const focused = document.activeElement;
    // Compare the last tab with the full rail, never with the space left between arrows.
    const desktop = tabs.clientWidth > 0;
    const overflow = desktop && last && last.offsetLeft + last.offsetWidth > rail.clientWidth;
    left.hidden = right.hidden = !overflow;
    if (hint) hint.style.visibility = overflow || hint.scrollWidth > hint.clientWidth ? "hidden" : "";
    if (!overflow) {
      manual = false;
      position = 0;
      if (focused === left || focused === right) {
        (desktop ? selected : compact.querySelector("select"))?.focus({ preventScroll: true });
      }
      return;
    }
    const target = !changed && focused instanceof HTMLButtonElement && tabs.contains(focused) ? focused : selected;
    if (target && !manual) reveal(target);
    else syncEdges();
  }

  tabs.addEventListener("scroll", () => {
    if (Math.abs(tabs.scrollLeft - Math.min(position, limit())) > 1) manual = true;
    syncEdges();
  }, { passive: true, signal });
  tabs.addEventListener("focusin", event => {
    const target = event.target;
    if (target instanceof HTMLButtonElement && target.matches(".multi-tab:focus-visible")) {
      manual = false;
      reveal(target);
    }
  }, { signal });
  tabs.addEventListener("click", event => {
    if (event.target instanceof Element && selected?.contains(event.target)) {
      manual = false;
      reveal(selected);
    }
  }, { signal });

  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(() => layout());
    observer.observe(rail);
    choices.forEach(tab => observer.observe(tab));
    signal.addEventListener("abort", () => observer.disconnect(), { once: true });
  } else {
    const observer = new MutationObserver(() => layout());
    observer.observe(tabs, { childList: true, subtree: true, characterData: true });
    signal.addEventListener("abort", () => observer.disconnect(), { once: true });
    window.addEventListener("resize", () => layout(), { signal });
  }

  function select(tab: HTMLButtonElement): void {
    const changed = selected !== tab;
    selected = tab;
    if (changed) manual = false;
    layout(changed);
  }
  return { rail, select };
}
