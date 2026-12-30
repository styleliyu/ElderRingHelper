import { afterEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { button, enableGroupNavigation, node } from "./multi-results";
import { mountTabRail } from "./multi-tab-rail";

function setup({ observer = true, initial = 7 } = {}) {
  const controller = new AbortController();
  let resize!: () => void;
  const observe = vi.fn(), disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", observer ? class {
    constructor(callback: () => void) { resize = callback; }
    observe = observe;
    disconnect = disconnect;
  } : undefined);
  const tabs = node("div", "multi-tabs");
  const compact = node("div", "multi-switcher");
  const picker = node("select", "multi-source");
  compact.append(picker);
  const panels = node("section", "multi-groups");
  const select = vi.fn((index: number) => {
    choices.forEach((tab, i) => tab.setAttribute("aria-pressed", String(i === index)));
    handle.select(choices[index]!);
  });
  const choices = Array.from({ length: 11 }, (_, i) => {
    const tab = button("multi-tab", String(i), () => select(i));
    tabs.append(tab);
    return tab;
  });
  enableGroupNavigation(tabs, panels);
  const hint = tabs.querySelector<HTMLElement>(".multi-nav-hint")!;
  const handle = mountTabRail(tabs, compact, controller.signal);
  const { rail } = handle;
  const left = rail.querySelector<HTMLButtonElement>("#multi-tabs-left")!;
  const right = rail.querySelector<HTMLButtonElement>("#multi-tabs-right")!;
  document.body.append(rail, panels);
  let width = 860, desktop = true, x = 0;
  const widths = Array<number>(choices.length).fill(100);
  widths[0] = 40;
  const start = (i: number) => widths.slice(0, i).reduce((sum, value) => sum + value, 0);
  const content = () => start(widths.length);
  Object.defineProperty(rail, "clientWidth", { get: () => width });
  Object.defineProperties(tabs, {
    clientWidth: { get: () => desktop ? width - (left.hidden ? 0 : 74) : 0 },
    scrollWidth: { get: () => Math.max(tabs.clientWidth, content()) },
    scrollLeft: {
      get: () => x = Math.min(x, tabs.scrollWidth - tabs.clientWidth),
      set: (value: number) => { x = value; },
    },
  });
  Object.defineProperties(hint, {
    clientWidth: { get: () => Math.max(0, tabs.clientWidth - content()) },
    scrollWidth: { value: 205 },
  });
  choices.forEach((tab, i) => Object.defineProperties(tab, {
    offsetLeft: { get: () => start(i) }, offsetWidth: { get: () => widths[i] },
  }));
  function measure(next = width, shown = desktop) {
    width = next;
    desktop = shown;
    if (observer) resize();
    else window.dispatchEvent(new Event("resize"));
  }
  const visible = (i: number) => start(i) >= tabs.scrollLeft && start(i + 1) <= tabs.scrollLeft + tabs.clientWidth;
  select(initial);
  return { left, right, picker, hint, choices, tabs, select, widths, measure, visible, observe, disconnect, controller };
}

afterEach(() => {
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  setLocale("zh", false);
});

describe("desktop dataset navigation", () => {
  it("keeps a bookmarked dataset visible after preceding counts and labels change", () => {
    const { left, right, tabs, choices, widths, observe, measure, visible, select } = setup();
    expect(left.hidden || right.hidden).toBe(false);
    expect(observe).toHaveBeenCalledWith(choices[3]);
    expect(tabs.scrollLeft).toBe(0);
    expect(visible(7)).toBe(true);
    widths[3] = 222;
    widths[6] = 168;
    expect(visible(7)).toBe(false);
    measure();
    expect(visible(7)).toBe(true);
    tabs.dispatchEvent(new Event("scroll"));
    measure(475);
    expect(visible(7)).toBe(true);
    expect(select).toHaveBeenCalledOnce();
    expect(document.activeElement).toBe(document.body);
  });

  it("preserves horizontal browsing during late updates, until the reader picks a new dataset", () => {
    setLocale("en", false);
    const { left, right, tabs, choices, widths, measure, visible, select } = setup({ initial: 0 });
    measure(420);
    expect(left.getAttribute("aria-disabled")).toBe("true");
    expect(tabs.style.getPropertyValue("--tab-width")).toBe(100 / 3 + "%");
    expect(left.tabIndex).toBe(-1);
    expect(right.getAttribute("aria-label")).toContain("right");
    expect(right.getAttribute("aria-controls")).toBe(tabs.id);
    right.click();
    const manual = tabs.scrollLeft;
    expect(manual).toBeGreaterThan(0);
    widths[2] = 180;
    measure();
    expect(tabs.style.getPropertyValue("--tab-width")).toBe("100%");
    expect(tabs.scrollLeft).toBe(manual);
    expect(visible(0)).toBe(false);
    right.click();
    right.click();
    expect(right.getAttribute("aria-disabled")).toBe("true");
    expect(visible(10)).toBe(true);
    left.click();
    expect(right.tabIndex).toBe(0);
    expect(select).toHaveBeenCalledOnce();
    tabs.scrollLeft = 31;
    tabs.dispatchEvent(new Event("scroll"));
    widths[1] = 190;
    measure();
    expect(tabs.scrollLeft).toBe(31);
    choices[8]!.click();
    expect(visible(8)).toBe(true);
    tabs.scrollLeft = 0;
    tabs.dispatchEvent(new Event("scroll"));
    widths[2] = 105;
    measure();
    expect(tabs.scrollLeft).toBe(0);
    choices[8]!.click();
    expect(visible(8)).toBe(true);
  });

  it("reveals keyboard focus without selecting it, and keeps mobile Escape routed to the picker", () => {
    const { tabs, choices, measure, visible, widths, picker, left, right, select } = setup({ initial: 0 });
    measure(420);
    choices[0]!.focus();
    choices[0]!.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true }));
    expect(document.activeElement).toBe(choices[10]);
    expect(visible(10)).toBe(true);
    widths[4] = 225;
    measure();
    expect(visible(10)).toBe(true);
    expect(select).toHaveBeenCalledOnce();
    right.focus();
    measure(360, false);
    expect(left.hidden && right.hidden).toBe(true);
    expect(document.activeElement).toBe(picker);
    tabs.style.display = "none";
    const panels = document.querySelector(".multi-groups")!;
    const action = button("", "entry", vi.fn());
    panels.append(action);
    action.focus();
    action.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(document.activeElement).toBe(picker);
    measure(450, true);
    expect(visible(0)).toBe(true);
  });

  it("does not reserve space for arrows or show a sliced hint, and releases observers on teardown", () => {
    const { tabs, left, right, hint, measure, choices, disconnect, controller } = setup({ initial: 10 });
    right.focus();
    measure(1042);
    expect(left.hidden && right.hidden).toBe(true);
    expect(tabs.style.getPropertyValue("--tab-width")).toBe("");
    expect(hint.style.visibility).toBe("hidden");
    expect(document.activeElement).toBe(choices[10]);
    measure(1330);
    expect(hint.style.visibility).toBe("");
    expect(tabs.scrollLeft).toBe(0);
    controller.abort();
    measure(540);
    expect(disconnect).toHaveBeenCalledOnce();
    expect(left.hidden && right.hidden).toBe(true);
  });

  it("responds to label changes without a ResizeObserver", async () => {
    const { choices, widths, visible, controller } = setup({ observer: false });
    widths[3] = 220;
    choices[3]!.textContent = "Longer dataset label · 11804";
    await Promise.resolve();
    expect(visible(7)).toBe(true);
    controller.abort();
  });
});
