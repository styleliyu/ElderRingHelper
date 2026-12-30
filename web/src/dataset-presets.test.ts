import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { renderDatasetPicker, selectedDatasets } from "./datasets";
import { setLocale } from "./i18n";
import { resolveRoute } from "./router";

const key = "elden-rag:dataset-presets:v1";
const all = [
  "eldenring", "convergence", "the-hollow-throne", "reforged-guide", "graceborne-guide",
  "clever-guide", "onimusha-guide", "golden-age-guide", "erte-guide", "age-of-night-guide",
];
const saved = [
  { name: "Private build", ids: [...all].reverse() },
  { name: "Private pair", ids: ["eldenring", "onimusha-guide"] },
];
const choices = all.map(id => ({ id, label: id, available: true }));
const host = document.createElement("div");
let dispose: (() => void) | undefined;

beforeEach(() => {
  history.replaceState(null, "", "/atlas/ui/?dataset=eldenring&token=private&datasets=eldenring,unused#/search?q=private&per=12");
  localStorage.setItem("elden-rag:saved:v1:eldenring:entry:er:weapon:1", "Private note");
  localStorage.setItem("elden-rag:datasets:v1", JSON.stringify(["convergence"]));
  document.body.append(host);
});
afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.remove();
  host.replaceChildren();
  localStorage.clear();
  history.replaceState(null, "", "/ui/#/search");
  setLocale("zh", false);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function mount(rows = saved) {
  localStorage.setItem(key, JSON.stringify(rows));
  const change = vi.fn();
  dispose = renderDatasetPicker(host, [...choices, { id: "offline", label: "离线库", available: false }], ["convergence"], change);
  const button = (part: string) => host.querySelector<HTMLButtonElement>(".dataset-" + part)!;
  button("picker__trigger").click();
  button("presets__toggle").click();
  const copy = [...host.querySelectorAll<HTMLButtonElement>(".dataset-presets__copy")];
  return { button, copy, change };
}

it("shares all ten saved members in their original order without altering the draft or leaking local data", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  const { button, copy, change } = mount();
  const url = location.href;
  const storage = JSON.stringify(localStorage);
  const name = host.querySelector<HTMLInputElement>(".dataset-presets__name")!;
  name.value = "Unfinished";
  expect(copy[0]!.getAttribute("aria-label")).toContain("复制组合链接");
  expect(copy[0]!.title).toContain("不含组合名、搜索、收藏或笔记");
  copy[0]!.click();
  await Promise.resolve();
  expect(writeText).toHaveBeenCalledOnce();
  const link = new URL(writeText.mock.calls[0]![0]);
  expect(link.origin).toBe(location.origin);
  expect(link.pathname).toBe("/atlas/ui/");
  expect(Object.fromEntries(link.searchParams)).toEqual({ dataset: "age-of-night-guide", datasets: saved[0]!.ids.join(",") });
  expect(selectedDatasets(link.searchParams, choices)).toEqual(saved[0]!.ids);
  expect(resolveRoute(link.hash).route.kind).toBe("search");
  expect(link.hash).toBe("#/search");
  expect(link.href).not.toMatch(/private|token|unused|unfinished|saved|per=/i);
  expect(host.querySelector(".dataset-presets__copy-status")?.textContent).toContain("已复制");
  expect(location.href).toBe(url);
  expect(JSON.stringify(localStorage)).toBe(storage);
  expect(name.value).toBe("Unfinished");
  expect(change).not.toHaveBeenCalled();
  button("picker__apply").click();
  expect(change).toHaveBeenCalledExactlyOnceWith(["convergence"]);
});

it("selects a read-only link on clipboard failure and restores keyboard focus before continuing a rename", async () => {
  setLocale("en", false);
  const writeText = vi.fn().mockRejectedValue(new Error("Unavailable"));
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  const { copy, change, button } = mount();
  button("presets__edit").click();
  const name = host.querySelector<HTMLInputElement>(".dataset-presets__name")!;
  name.value = "Renamed";
  const share = copy[1]!;
  share.focus();
  share.click();
  await Promise.resolve();
  const field = host.querySelector<HTMLInputElement>(".dataset-presets__manual")!;
  expect(field.readOnly).toBe(true);
  expect(document.activeElement).toBe(field);
  expect(field.selectionStart).toBe(0);
  expect(field.selectionEnd).toBe(field.value.length);
  const link = new URL(field.value);
  expect(link.href).toBe(writeText.mock.calls[0]![0]);
  expect(Object.fromEntries(link.searchParams)).toEqual({ dataset: "eldenring", datasets: saved[1]!.ids.join(","), lang: "en" });
  expect(link.hash).toBe("#/search");
  expect(host.textContent).toContain("Copy the link below manually");
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
  expect(document.activeElement).toBe(share);
  expect(host.querySelector(".dataset-presets__manual")).toBeNull();
  expect(host.querySelector("dialog")!.open).toBe(true);
  expect(name.value).toBe("Renamed");
  button("presets__save").click();
  expect(JSON.parse(localStorage.getItem(key)!)).toEqual([{ ...saved[0], name: "Renamed" }, saved[1]]);
  expect(change).not.toHaveBeenCalled();
});

it("disables missing or offline combinations without truncating and still offers manual copy for valid ones", () => {
  vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
  const rows = [{ name: "离线", ids: ["eldenring", "offline"] }, { name: "缺失", ids: ["missing", "convergence"] }, saved[1]!];
  const { copy, change } = mount(rows);
  expect(copy.map(button => button.disabled)).toEqual([true, true, false]);
  copy[0]!.click();
  copy[1]!.click();
  expect(host.textContent).toContain("缺少资料库");
  expect(host.textContent).toContain("暂不可用");
  expect(host.querySelector(".dataset-presets__manual")).toBeNull();
  copy[2]!.click();
  expect(host.querySelector<HTMLInputElement>(".dataset-presets__manual")?.value).toContain("datasets=eldenring%2Conimusha-guide");
  expect(JSON.parse(localStorage.getItem(key)!)).toEqual(rows);
  expect(change).not.toHaveBeenCalled();
});

it("ignores a delayed clipboard failure after switching presets or closing the picker", async () => {
  const reject: (() => void)[] = [];
  const writeText = vi.fn(() => new Promise<void>((_, fail) => reject.push(() => fail(new Error("blocked")))));
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  const { copy, button } = mount();
  copy[0]!.click();
  copy[1]!.click();
  reject[0]!();
  await Promise.resolve();
  expect(host.querySelector(".dataset-presets__manual")).toBeNull();
  button("picker__cancel").click();
  reject[1]!();
  await Promise.resolve();
  expect(document.activeElement).toBe(button("picker__trigger"));
  expect(host.querySelector(".dataset-presets__share")).toBeNull();
});

const many = [
  { name: "Weapons · unavailable", ids: ["offline", "reforged-guide"] },
  { name: "Weapons · THT", ids: ["the-hollow-throne", "reforged-guide", "eldenring"] },
  { name: "Weapons · base", ids: ["eldenring", "reforged-guide"] },
  { name: "Playthrough", ids: ["age-of-night-guide", "erte-guide"] },
  { name: "探索路线", ids: ["golden-age-guide", "onimusha-guide"] },
];

function findPresets() {
  const view = mount(many);
  const filter = host.querySelector<HTMLInputElement>(".dataset-presets__filter")!;
  const search = (term: string) => {
    filter.value = term;
    filter.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const shown = () => [...host.querySelectorAll<HTMLElement>(".dataset-presets__row:not([hidden])")];
  const keydown = (key: string, isComposing = false) => document.activeElement!.dispatchEvent(
    new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, isComposing }),
  );
  return { ...view, filter, search, shown, keydown };
}

it("lets the first preset scroll into view below the editor and filter on short screens", () => {
  const focus = vi.spyOn(HTMLButtonElement.prototype, "focus");
  const { button } = mount(many.slice(1));
  const first = button("presets__use");
  expect(document.activeElement).toBe(first);
  const at = focus.mock.contexts.lastIndexOf(first);
  expect(at).toBeGreaterThanOrEqual(0);
  expect(focus.mock.calls[at]?.[0]?.preventScroll).not.toBe(true);
});

it("offers member and preset search only when the expanded list has enough combinations", () => {
  mount();
  expect(host.querySelector<HTMLElement>(".dataset-presets__search")!.hidden).toBe(true);
  dispose?.();
  const { filter, search, shown, keydown, button, change } = findPresets();
  expect(host.querySelector<HTMLElement>(".dataset-presets__search")!.hidden).toBe(false);
  const results = button("presets__results");
  expect(results.getAttribute("role")).toBe("status");
  expect(results.hidden).toBe(true);
  expect(results.textContent).toBe("");
  keydown("/");
  expect(document.activeElement).toBe(filter);
  search("探索路线");
  expect(shown().length).toBe(1);
  expect(shown()[0]!.textContent).toContain("探索路线");
  expect(results.hidden).toBe(true);
  expect(results.textContent).toBe("");
  search("ERR THT");
  expect(shown().length).toBe(1);
  expect(shown()[0]!.textContent).toContain(many[1]!.name);
  keydown("Enter", true);
  keydown("Escape", true);
  expect(filter.value).toBe("ERR THT");
  keydown("Enter");
  expect(host.querySelector<HTMLElement>(".dataset-presets__panel")!.hidden).toBe(true);
  expect(change).not.toHaveBeenCalled();
  expect(button("picker__notice").textContent).toContain(many[1]!.name);
  expect(JSON.parse(localStorage.getItem(key)!)).toEqual(many);
  button("picker__apply").click();
  expect(change).toHaveBeenCalledExactlyOnceWith(many[1]!.ids);
});

it("navigates only usable matching presets while keeping offline warnings and layered Escape", () => {
  setLocale("en", false);
  const { filter, search, shown, keydown, button, change } = findPresets();
  filter.focus();
  search("Weapons");
  const rows = shown();
  expect(rows).toHaveLength(3);
  expect(rows[0]!.textContent).toContain("Unavailable");
  expect(button("presets__results").hidden).toBe(true);
  expect(button("presets__results").textContent).toBe("");
  keydown("ArrowDown");
  expect(document.activeElement).toBe(rows[1]!.querySelector(".dataset-presets__use"));
  keydown("ArrowUp");
  expect(document.activeElement).toBe(rows[2]!.querySelector(".dataset-presets__use"));
  keydown("Home");
  expect(document.activeElement).toBe(rows[1]!.querySelector(".dataset-presets__use"));
  keydown("Escape");
  expect(filter.value).toBe("");
  expect(shown()).toHaveLength(many.length);
  expect(document.activeElement).toBe(filter);
  search("offline");
  keydown("Enter");
  expect(document.activeElement).toBe(filter);
  search("No such preset");
  expect(shown()).toHaveLength(0);
  expect(button("presets__results").hidden).toBe(false);
  expect(button("presets__results").textContent).toBe("No match");
  keydown("Escape");
  expect(button("presets__results").hidden).toBe(true);
  expect(button("presets__results").textContent).toBe("");
  expect(shown()).toHaveLength(many.length);
  expect(document.activeElement).toBe(filter);
  keydown("Escape");
  expect(document.activeElement).toBe(button("presets__toggle"));
  expect(host.querySelector("dialog")!.open).toBe(true);
  expect(change).not.toHaveBeenCalled();
});

it("removes only the targeted filtered preset and undoes the removal in original order", () => {
  const { search, shown, button } = findPresets();
  search("playthrough");
  const row = shown()[0]!;
  row.querySelector<HTMLButtonElement>(".dataset-presets__edit")!.click();
  button("presets__remove").click();
  expect(JSON.parse(localStorage.getItem(key)!)).toEqual(many.filter(preset => preset !== many[3]));
  expect(document.activeElement).toBe(button("presets__undo"));
  button("presets__undo").click();
  expect(JSON.parse(localStorage.getItem(key)!)).toEqual(many);
  expect(shown()).toHaveLength(many.length);
});
