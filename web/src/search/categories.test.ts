import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { CATEGORIES, createCategories } from "./categories";

afterEach(() => {
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  setLocale("zh", false);
});

it("lets the initial resize observation measure the rail after metadata arrives", () => {
  let measure!: () => void;
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { measure = callback; }
    observe() {}
  });
  const { quick, sync } = createCategories("all");
  document.body.append(quick);
  const read = vi.fn(() => 320);
  Object.defineProperty(quick, "clientWidth", { get: read });
  sync({ all: 6, weapons: 3 });
  expect(read).not.toHaveBeenCalled();
  measure();
  expect(read).toHaveBeenCalled();
});

function mount(selected = "all", multiple = false) {
  let measure!: () => void;
  const disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { measure = callback; }
    observe() {}
    disconnect = disconnect;
  });
  const { quick: rail, field, sync } = createCategories(selected, multiple);
  const strip = rail.querySelector<HTMLElement>(".category-quick")!;
  const left = rail.querySelector<HTMLButtonElement>('[data-direction="left"]')!;
  const right = rail.querySelector<HTMLButtonElement>('[data-direction="right"]')!;
  const button = (id: string) => strip.querySelector<HTMLButtonElement>(`[data-category="${id}"]`)!;
  const radio = (id: string) => field.querySelector<HTMLInputElement>(`input[value="${id}"]`)!;
  const visible = () => [...strip.querySelectorAll<HTMLButtonElement>("button:not([hidden])")];
  let width = 320;
  Object.defineProperty(rail, "clientWidth", { get: () => rail.isConnected ? width : 0 });
  Object.defineProperties(strip, {
    clientWidth: { get: () => rail.clientWidth - (left.hidden ? 0 : 88) },
    scrollWidth: { get: () => Math.max(strip.clientWidth, visible().length * 64) },
  });
  for (const item of visible()) Object.defineProperties(item, {
    offsetLeft: { get: () => visible().indexOf(item) * 64 },
    offsetWidth: { value: 64 },
  });
  const resize = (next: number) => { width = next; measure(); };
  const center = (id: string) => button(id).offsetLeft + 32 - strip.scrollLeft;
  const form = document.createElement("form");
  form.append(rail, field);
  field.onchange = () => sync();
  sync();
  document.body.append(form);
  measure();
  return { form, field, strip, left, right, button, radio, sync, center, resize, disconnect };
}

it.each([false, true])("centers the bookmarked choice on mount and any subsequent sidebar selection (multi=%s)", multiple => {
  const { strip, button, radio, center, resize, form, disconnect } = mount("spells", multiple);
  expect(center("spells")).toBe(strip.clientWidth / 2);
  expect(button("spells").getAttribute("aria-pressed")).toBe("true");
  resize(420);
  expect(center("spells")).toBe(strip.clientWidth / 2);
  radio("talismans").click();
  expect(center("talismans")).toBe(strip.clientWidth / 2);
  button("spirits").click();
  expect(radio("spirits").checked).toBe(true);
  expect(center("spirits")).toBe(strip.clientWidth / 2);
  form.remove();
  resize(0);
  expect(disconnect).toHaveBeenCalledOnce();
});

it.each(["zh", "en"] as const)("keeps category names free of collection totals in the sidebar and rail (%s)", lang => {
  setLocale(lang, false);
  const { field, radio, button, sync } = mount();
  sync({ all: 411, weapons: 390, arts: 21, armor: 0 }, { weapon: 390, skill: 21 });
  expect(field.querySelector("legend")?.textContent).toBe(lang === "zh" ? "分类" : "Categories");
  expect(field.querySelector("small, .category-count")).toBeNull();
  for (const [id, zh, en] of [["all", "全部", "All"], ["weapons", "武器", "Weapons"], ["arts", "战技", "Skill"]] as const) {
    const name = lang === "zh" ? zh : en;
    const label = radio(id).labels?.[0]?.textContent;
    expect(label).toBe(name);
    expect(radio(id).getAttribute("aria-label") ?? label).toBe(name);
    expect(button(id).getAttribute("aria-label") ?? button(id).textContent).toBe(name);
  }
  expect(radio("armor").disabled).toBe(true);
  expect(button("armor").hidden).toBe(true);
});

it("reveals both ends without changing filters or undoing a swipe on a late count update", () => {
  setLocale("en", false);
  const { strip, left, right, sync, radio, button } = mount("all", true);
  expect(right.getAttribute("aria-controls")).toBe(strip.id);
  expect(right.getAttribute("aria-label")).toContain("right");
  expect(left.getAttribute("aria-disabled")).toBe("true");
  expect(right.hidden).toBe(false);
  right.click();
  const position = strip.scrollLeft;
  expect(position).toBeGreaterThan(0);
  sync({ all: 100, weapons: 50 });
  expect(strip.scrollLeft).toBe(position);
  expect(left.getAttribute("aria-disabled")).toBe("false");
  for (let i = 0; i < 5; i++) right.click();
  expect(strip.scrollLeft + strip.clientWidth).toBe(strip.scrollWidth);
  expect(right.tabIndex).toBe(-1);
  expect(right.getAttribute("aria-disabled")).toBe("true");
  left.click();
  expect(strip.scrollLeft + strip.clientWidth).toBeLessThan(strip.scrollWidth);
  strip.scrollLeft = 0;
  strip.dispatchEvent(new Event("scroll"));
  expect(left.tabIndex).toBe(-1);
  expect(button("all").getAttribute("aria-pressed")).toBe("true");
  expect(radio("all").checked).toBe(true);
});

it("preserves keyboard focus, skips absent categories and leaves browser shortcuts untouched", () => {
  const { button, strip, sync, radio } = mount();
  const key = (value: string, altKey = false) => document.activeElement!.dispatchEvent(
    new KeyboardEvent("keydown", { key: value, bubbles: true, cancelable: true, altKey }),
  );
  sync({ classes: 0 });
  button("all").focus();
  expect(key("ArrowRight")).toBe(false);
  expect(document.activeElement).toBe(button("weapons"));
  key("End");
  expect(document.activeElement).toBe(button("mechanics"));
  expect(strip.scrollLeft + strip.clientWidth).toBe(strip.scrollWidth);
  expect(key("ArrowLeft", true)).toBe(true);
  expect(document.activeElement).toBe(button("mechanics"));
  sync({ classes: 0, mechanics: 0 });
  expect(document.activeElement).toBe(button("all"));
  expect(radio("all").checked).toBe(true);
  key("ArrowLeft");
  expect(document.activeElement).toBe(button("items"));
  key("Home");
  expect(strip.scrollLeft).toBe(0);
});

it("hides scroll controls when all visible categories fit, retaining an empty bookmarked category", () => {
  const { left, right, button, sync, resize } = mount("mechanics");
  const counts = Object.fromEntries(CATEGORIES.map(([id]) => [id, id === "weapons" ? 1 : 0]));
  sync(counts);
  expect(button("mechanics").hidden).toBe(false);
  expect(button("classes").hidden).toBe(true);
  expect(left.hidden && right.hidden).toBe(true);
  resize(160);
  expect(right.hidden).toBe(false);
  expect(right.getAttribute("aria-disabled")).toBe("true");
});
