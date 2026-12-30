import { railControls } from "./categories";
import { node } from "./multi-results";

export function mountTabRail(tabs: HTMLElement, compact: HTMLElement, signal: AbortSignal) {
  const rail = node("div", "multi-tab-rail");
  tabs.id = "multi-tabs";
  const choices = tabs.querySelectorAll<HTMLButtonElement>(".multi-tab");
  const last = choices.item(choices.length - 1);
  const hint = tabs.querySelector<HTMLElement>(".multi-nav-hint");
  let selected: HTMLButtonElement | undefined;
  let manual = false;
  const { left, right, syncEdges, move, reset } = railControls(tabs, { signal, manual: () => { manual = true; } });
  rail.append(left, tabs, right, compact);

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
    // Measure natural labels before making the scrolling tabs equal in width.
    const previous = tabs.scrollLeft;
    tabs.style.removeProperty("--tab-width");
    const desktop = tabs.clientWidth > 0;
    const overflow = desktop && last && last.offsetLeft + last.offsetWidth > rail.clientWidth;
    left.hidden = right.hidden = !overflow;
    if (hint) hint.style.visibility = overflow || hint.scrollWidth > hint.clientWidth ? "hidden" : "";
    if (!overflow) {
      manual = false;
      reset();
      if (focused === left || focused === right) {
        (desktop ? selected : compact.querySelector("select"))?.focus({ preventScroll: true });
      }
      return;
    }
    const widest = Math.max(...Array.from(choices, tab => tab.offsetWidth));
    const slots = Math.max(1, Math.floor(tabs.clientWidth / widest));
    tabs.style.setProperty("--tab-width", 100 / slots + "%");
    if (manual) move(previous);
    const target = !changed && focused instanceof HTMLButtonElement && tabs.contains(focused) ? focused : selected;
    if (target && !manual) reveal(target);
    else syncEdges();
  }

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
