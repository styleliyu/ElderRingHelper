import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import { fixtureEntryDetail } from "./api/fixtures";
import type { DatasetChoice, EntryDetailResponse, GuideLink } from "./api/types";
import { mountCraftingList } from "./crafting-list";
import { CRAFTING_PREFIX, readList } from "./crafting-list-store";
import { guideLinks } from "./entry-detail/guide-links";
import { setLocale } from "./i18n";
import { entryHash } from "./router";

const autumn = "autumn-guide";
const winter = "winter-guide";
const choices: DatasetChoice[] = [
  { id: autumn, label: "秋季 · Mod 图鉴", label_en: "Autumn · Mod Compendium", available: true, scope: "excerpt" },
  { id: winter, label: "冬季 · Mod 图鉴", label_en: "Winter · Mod Compendium", available: true, scope: "excerpt" },
];

function recipe(
  type: "arrow" | "dart", dataset = autumn, build = "first", input = type === "arrow" ? 3 : 4,
): EntryDetailResponse {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  const arrow = type === "arrow";
  const name_zh = arrow ? "秋箭" : "飞镖";
  const name_en = arrow ? "Arrow" : "Dart";
  const entity_id = "er:consumable:" + dataset + "-" + type;
  const output = arrow ? 10 : 5;
  Object.assign(detail.entry, { entity_id, entity_type: "consumable", detail_kind: "consumable", name_zh, name_en });
  const branch: GuideLink = {
    entity_id: "er:material:" + dataset + "-branch", entity_type: "material", name_zh: "银枝", name_en: "Branch",
    kind: "crafting_ingredient", source_type: "mod_guide", direction: "outgoing", evidence_id: entity_id,
    evidence_zh: `${name_zh} ×${output} ← 银枝 ×${input}` + (arrow ? "" : " + 羽毛 ×1"),
    evidence_en: `${name_en} ×${output} ← Branch ×${input}` + (arrow ? "" : " + Feather ×1"),
    recipe: { output_quantity: output, ingredient_quantity: input }, qualifier_zh: "×" + input, qualifier_en: "×" + input,
  };
  detail.guide_links = [branch];
  if (!arrow) detail.guide_links.push({
    ...branch, entity_id: "er:material:" + dataset + "-feather", name_zh: "羽毛", name_en: "Feather",
    qualifier_zh: "×1", qualifier_en: "×1", recipe: { output_quantity: output, ingredient_quantity: 1 },
  });
  detail.build_id = build;
  return detail;
}

function enter(input: HTMLInputElement, value: string) {
  input.value = value;
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

function add(detail: EntryDetailResponse, target: string, dataset = autumn, stock?: string) {
  const section = guideLinks(detail, dataset, vi.fn())!;
  document.body.append(section);
  enter(section.querySelector(".guide-recipe__target input")!, target);
  if (stock) {
    section.querySelector<HTMLInputElement>('input[type="checkbox"]')!.click();
    enter(section.querySelector(".guide-recipe__inventory input")!, stock);
  }
  section.querySelector<HTMLButtonElement>(".guide-recipe__add")!.click();
  return section;
}

const cleanups: (() => void)[] = [];
function mount(details: EntryDetailResponse[], ids = [autumn], resolve?: (id: string) => Promise<EntryDetailResponse>,
  parent?: HTMLElement) {
  const read = vi.fn(async (dataset: string, id: string, signal: AbortSignal) => {
    if (signal.aborted || !id.includes(":" + dataset + "-")) throw new Error("invalid call");
    if (resolve) return resolve(id);
    const item = details.find(row => row.entry.entity_id === id);
    if (!item) throw new Error("item unavailable");
    return item;
  });
  const client = (datasetId: string) => ({
    datasetId, forDataset: client,
    entryDetail: (id: string, _: URLSearchParams, signal: AbortSignal) => read(datasetId, id, signal),
  });
  const host = document.createElement("div");
  parent?.append(host);
  const dispose = mountCraftingList(host, client("eldenring") as unknown as ApiClient, ids, choices);
  if (!parent) document.body.append(host);
  cleanups.push(dispose);
  return { host, read, dispose };
}

function click(root: ParentNode, selector: string) {
  root.querySelector<HTMLButtonElement>(selector)!.click();
}

afterEach(() => {
  for (const dispose of cleanups.splice(0)) dispose();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/#/search");
  setLocale("zh", false);
});

it("shows no empty list, then merges shared ingredients once and persists destination and stock edits", async () => {
  const arrow = recipe("arrow"), dart = recipe("dart");
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  history.replaceState(null, "", "/ui/?dataset=autumn-guide&datasets=eldenring,autumn-guide#/saved?section=crafting");
  const { host, read } = mount([arrow, dart]);
  expect(host.hidden).toBe(true);
  expect(read).not.toHaveBeenCalled();
  const view = add(arrow, "16", autumn, "5").querySelector<HTMLAnchorElement>(".guide-recipe__list a")!;
  expect(view.hash).toBe("#/saved?section=crafting");
  expect(view.search).toBe(location.search);
  add(dart, "11");
  await vi.waitFor(() => expect(host.querySelectorAll(".crafting-product")).toHaveLength(2));
  expect(host.querySelector(".crafting-list__title")?.textContent).toBe("制作清单");
  expect(host.querySelector("h3")?.textContent).toBe("秋季");
  expect([...host.querySelectorAll<HTMLInputElement>(".crafting-product__target")].map(field => field.value))
    .toEqual(["16", "11"]);
  expect(host.querySelectorAll("tbody tr")).toHaveLength(2);
  const quantities = (type: string) => [...host.querySelectorAll(".crafting-material__" + type)].map(cell => cell.textContent);
  expect(quantities("total")).toEqual(["18", "3"]);
  expect(quantities("missing")).toEqual(["13", "3"]);
  const product = host.querySelector<HTMLAnchorElement>(".crafting-product a")!;
  expect(product.hash).toBe(entryHash(arrow.entry.entity_id) + "?anchor=section-guide-links");
  expect(new URL(product.href).searchParams.get("datasets")).toBe("eldenring,autumn-guide");
  const calls = read.mock.calls.length;
  enter(host.querySelector(".crafting-product__target")!, "1");
  expect(quantities("missing")).toEqual(["10", "3"]);
  enter(host.querySelector(".crafting-material__stock")!, "15");
  expect(quantities("missing")).toEqual(["0", "3"]);
  expect(read).toHaveBeenCalledTimes(calls);
  expect(readList(autumn)?.products[0]?.target).toBe(1);
  expect(readList(autumn)?.stock[0]?.quantity).toBe(15);
  click(host, ".crafting-list__copy");
  expect(writeText).toHaveBeenCalledWith("秋季 · 尚缺材料\n羽毛 ×3");
  const again = guideLinks(arrow, autumn, vi.fn())!;
  expect(again.querySelector<HTMLInputElement>(".guide-recipe__target input")!.value).toBe("1");
  expect(again.querySelector<HTMLInputElement>(".guide-recipe__inventory input")!.value).toBe("15");
  expect(again.querySelector<HTMLButtonElement>(".guide-recipe__add")!.disabled).toBe(true);
});

it("updates a target instead of duplicating its recipe, and never totals bad inputs", async () => {
  const arrow = recipe("arrow"), dart = recipe("dart");
  add(arrow, "15");
  add(arrow, "30");
  add(dart, "10");
  expect(readList(autumn)?.products.map(item => item.target)).toEqual([30, 10]);
  const { host } = mount([arrow, dart]);
  await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
  const target = host.querySelector<HTMLInputElement>(".crafting-product__target")!;
  const stock = host.querySelector<HTMLInputElement>(".crafting-material__stock")!;
  const copy = host.querySelector<HTMLButtonElement>(".crafting-list__copy")!;
  enter(target, "0");
  expect(copy.disabled).toBe(true);
  expect(target.getAttribute("aria-invalid")).toBe("true");
  expect(host.querySelector(".crafting-material__missing")?.textContent).toBe("—");
  expect(readList(autumn)?.products[0]?.target).toBe(30);
  enter(target, "20");
  enter(stock, "-2");
  expect(stock.getAttribute("aria-invalid")).toBe("true");
  expect(copy.disabled).toBe(true);
  enter(stock, "");
  expect(copy.disabled).toBe(false);
  expect(host.querySelector(".crafting-material__missing")?.textContent).toBe("14");
});

it("preserves valid sibling edits when removing an unfinished target", async () => {
  const arrow = recipe("arrow"), dart = recipe("dart");
  add(arrow, "3");
  add(dart, "5");
  const { host } = mount([arrow, dart]);
  await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
  const targets = host.querySelectorAll<HTMLInputElement>(".crafting-product__target");
  enter(targets[0]!, "");
  enter(targets[1]!, "13");
  enter(host.querySelector(".crafting-material__stock")!, "7");
  expect(host.querySelector(".crafting-material__missing")?.textContent).toBe("—");
  expect(host.querySelector<HTMLButtonElement>(".crafting-list__copy")!.disabled).toBe(true);
  expect(readList(autumn)?.products.map(item => item.target)).toEqual([3, 13]);
  click(host, ".crafting-list__remove");
  click(host, ".crafting-list__confirm");
  expect(host.querySelector<HTMLInputElement>(".crafting-product__target")!.value).toBe("13");
  expect(host.querySelector<HTMLInputElement>(".crafting-material__stock")!.value).toBe("7");
  expect(host.querySelector(".crafting-material__missing")?.textContent).toBe("5");
});

it("focuses the crafting section after the saved page has been attached to the document", async () => {
  const arrow = recipe("arrow");
  add(arrow, "5");
  history.replaceState(null, "", "/ui/?dataset=autumn-guide#/saved?section=crafting");
  const { host } = mount([arrow]);
  await Promise.resolve();
  expect(document.activeElement).toBe(host.querySelector(".crafting-list__title"));
  expect(host.querySelector<HTMLDetailsElement>(".crafting-list-panel")?.open).toBe(true);
});

it("keeps the list folded on a regular saved visit and preserves the player’s choice on recheck", async () => {
  const arrow = recipe("arrow");
  add(arrow, "5");
  history.replaceState(null, "", "/ui/?dataset=autumn-guide#/saved");
  const saved = document.createElement("div");
  document.body.append(saved);
  saved.innerHTML = '<button class="saved-backup__summary">备份与导入</button><div class="saved-empty--initial"></div>';
  const { host } = mount([arrow], [autumn], undefined, saved);
  await vi.waitFor(() => expect(host.querySelector(".crafting-list__refresh")).not.toBeNull());
  const panel = () => host.querySelector<HTMLDetailsElement>(".crafting-list-panel")!;
  expect(panel().open).toBe(false);
  panel().open = true;
  host.querySelector<HTMLButtonElement>(".crafting-list__refresh")!.focus();
  click(host, ".crafting-list__refresh");
  await vi.waitFor(() => expect(host.querySelector(".crafting-product__target")).not.toBeNull());
  expect(panel().open).toBe(true);
  expect(document.activeElement).toBe(host.querySelector(".crafting-list__title"));
  click(host, ".crafting-list__clear");
  click(host, ".crafting-list__confirm");
  expect(host.hidden).toBe(true);
  expect(document.activeElement).toBe(saved.querySelector(".saved-backup__summary"));
});

it("restores the open stock plan through missing recipes, only for that visit and library", async () => {
  const arrow = recipe("arrow"), dart = recipe("dart", winter);
  add(arrow, "10");
  add(dart, "10", winter);
  history.replaceState({ p10Navigation: 73 }, "", "/ui/?dataset=autumn-guide#/saved?section=crafting");
  const recipes = [arrow, dart];
  const { host, dispose } = mount(recipes, [autumn, winter]);
  const opened = (panel: HTMLElement) => [...panel.querySelectorAll<HTMLDetailsElement>(".crafting-order")].map(row => row.open);
  await vi.waitFor(() => expect(opened(host)).toEqual([false, false]));
  const order = host.querySelector<HTMLDetailsElement>(".crafting-order")!;
  order.open = true;
  order.dispatchEvent(new Event("toggle"));
  recipes.shift();
  click(host, ".crafting-list__refresh");
  await vi.waitFor(() => expect(host.textContent).toContain("当前无法核实"));
  expect(opened(host)).toEqual([false]);
  recipes.push(arrow);
  click(host, ".crafting-list__refresh");
  await vi.waitFor(() => expect(opened(host)).toEqual([true, false]));
  dispose();
  history.replaceState({ p10Navigation: 74 }, "");
  const next = mount(recipes, [autumn, winter]);
  await vi.waitFor(() => expect(opened(next.host)).toEqual([false, false]));
});

it("does not steal restored row focus from the saved page when the list mounts late", async () => {
  const arrow = recipe("arrow");
  add(arrow, "5");
  history.replaceState(null, "", "/ui/?dataset=autumn-guide#/saved?section=crafting");
  const row = document.createElement("button");
  document.body.append(row);
  row.focus();
  const { host } = mount([arrow]);
  await vi.waitFor(() => expect(host.querySelector(".crafting-product")).not.toBeNull());
  expect(host.querySelector<HTMLDetailsElement>(".crafting-list-panel")!.open).toBe(true);
  expect(document.activeElement).toBe(row);
});

it("stops when two individually safe material counts exceed the safe integer range together", async () => {
  const arrow = recipe("arrow", autumn, "first", 4_600_000_000_000_000);
  const dart = recipe("dart", autumn, "first", 4_600_000_000_000_000);
  add(arrow, "1");
  add(dart, "1");
  const { host } = mount([arrow, dart]);
  await vi.waitFor(() => expect(host.querySelector(".crafting-list__status")?.textContent).toContain("合计数量过大"));
  expect(host.querySelector<HTMLButtonElement>(".crafting-list__copy")!.disabled).toBe(true);
  expect(host.querySelector(".crafting-material__total")?.textContent).toBe("—");
});

it("offers selectable text when copying is denied, and clears that text when stock is sufficient", async () => {
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: vi.fn().mockRejectedValue(new Error("denied")) } });
  const arrow = recipe("arrow");
  add(arrow, "10");
  const { host } = mount([arrow]);
  await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
  click(host, ".crafting-list__copy");
  const manual = host.querySelector("textarea")!;
  await vi.waitFor(() => expect(manual.hidden).toBe(false));
  expect(manual.value).toBe("秋季 · 尚缺材料\n银枝 ×3");
  expect(manual.selectionEnd).toBe(manual.value.length);
  enter(host.querySelector(".crafting-material__stock")!, "3");
  expect(manual.hidden).toBe(true);
  expect(host.querySelector<HTMLButtonElement>(".crafting-list__copy")!.disabled).toBe(true);
  expect(host.querySelector(".crafting-list__status")?.textContent).toBe("材料已备齐");
});

it("does not steal focus for delayed clipboard denial or replace a newer successful copy", async () => {
  let deny!: () => void;
  const writeText = vi.fn(() => new Promise<void>((_, reject) => { deny = reject; }));
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  const arrow = recipe("arrow");
  add(arrow, "10");
  const { host } = mount([arrow]);
  await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
  const target = host.querySelector<HTMLInputElement>(".crafting-product__target")!;
  const manual = host.querySelector("textarea")!;
  const copy = host.querySelector<HTMLButtonElement>(".crafting-list__copy")!;
  copy.focus();
  copy.click();
  target.focus();
  deny();
  await vi.waitFor(() => expect(manual.hidden).toBe(false));
  expect(document.activeElement).toBe(target);
  copy.click();
  writeText.mockResolvedValueOnce(undefined);
  copy.click();
  await vi.waitFor(() => expect(host.querySelector(".crafting-list__status")?.textContent).toContain("已复制"));
  deny();
  await Promise.resolve();
  expect(manual.hidden).toBe(true);
  expect(host.querySelector(".crafting-list__status")?.textContent).toContain("已复制");
});

it("isolates selected libraries even for identical recipe names, versions and material slugs", async () => {
  setLocale("en", false);
  const first = recipe("arrow"), other = recipe("arrow", winter);
  add(first, "20", autumn, "2");
  add(other, "10", winter);
  const limited = mount([first, other], [winter, "eldenring", winter]);
  await vi.waitFor(() => expect(limited.host.querySelector(".crafting-material__missing")?.textContent).toBe("3"));
  expect(limited.read).toHaveBeenCalledOnce();
  expect(limited.read.mock.calls[0]?.[0]).toBe(winter);
  limited.dispose();
  const { host } = mount([first, other], [autumn, winter]);
  await vi.waitFor(() => expect(host.querySelectorAll("table")).toHaveLength(2));
  expect(host.textContent).not.toMatch(/秋季|冬季|银枝|清空/);
  expect([...host.querySelectorAll(".crafting-material__missing")].map(el => el.textContent)).toEqual(["4", "3"]);
  click(host, ".crafting-list__clear");
  expect(readList(autumn)?.products).toHaveLength(1);
  click(host, ".crafting-list__cancel");
  click(host, ".crafting-list__clear");
  click(host, ".crafting-list__confirm");
  expect(readList(autumn)?.products).toHaveLength(0);
  expect(readList(winter)?.products).toHaveLength(1);
});

it("requires confirmation of the reloaded recipe after a build change and excludes old inventory", async () => {
  add(recipe("arrow"), "15", autumn, "4");
  const current = recipe("arrow", autumn, "second", 5);
  const detail = guideLinks(current, autumn, vi.fn())!;
  expect(detail.querySelector<HTMLButtonElement>(".guide-recipe__add")?.disabled).toBe(true);
  expect(detail.querySelector(".guide-recipe__list")?.textContent).toContain("配方有变，请到清单确认。");
  const { host, read } = mount([current]);
  await vi.waitFor(() => expect(host.querySelector(".crafting-product__notice")?.textContent).toContain("银枝 ×5"));
  expect(host.querySelector("table")).toBeNull();
  expect(readList(autumn)?.products[0]?.build_id).toBe("first");
  click(host, ".crafting-list__apply");
  expect(readList(autumn)?.products[0]?.build_id).toBe("second");
  expect(readList(autumn)?.stock).toEqual([]);
  expect(host.querySelector(".crafting-material__missing")?.textContent).toBe("10");
  expect(read).toHaveBeenCalledOnce();
});

it("does not compute from altered stored formula data, even with a matching build", async () => {
  const current = recipe("arrow");
  add(current, "10");
  const changed = readList(autumn)!;
  changed.products[0]!.formula = JSON.stringify([10, [current.guide_links![0]!.entity_id, 999]]);
  localStorage.setItem(CRAFTING_PREFIX + autumn, JSON.stringify(changed));
  const { host } = mount([current]);
  await vi.waitFor(() => expect(host.querySelector(".crafting-list__apply")).not.toBeNull());
  expect(host.textContent).not.toContain("999");
  expect(host.querySelector("table")).toBeNull();
  click(host, ".crafting-list__apply");
  expect(host.querySelector(".crafting-material__missing")?.textContent).toBe("3");
});

it("rejects a response from a different library and protects newer local edits from a stale page", async () => {
  const arrow = recipe("arrow");
  add(arrow, "10");
  const stalePage = guideLinks(arrow, autumn, vi.fn())!;
  enter(stalePage.querySelector(".guide-recipe__target input")!, "50");
  add(arrow, "30");
  click(stalePage, ".guide-recipe__add");
  expect(stalePage.querySelector(".guide-recipe__list")?.textContent).toContain("清单已更改");
  expect(readList(autumn)?.products[0]?.target).toBe(30);
  const { host } = mount([], [autumn], async () => recipe("arrow", winter));
  await vi.waitFor(() => expect(host.textContent).toContain("当前无法核实"));
  expect(host.querySelector("table, .crafting-list__apply")).toBeNull();
});

it("blocks totals during a mixed build and after missing, unrelated or incomplete details", async () => {
  const arrow = recipe("arrow"), dart = recipe("dart");
  add(arrow, "10");
  add(dart, "10");
  const current = [arrow, recipe("dart", autumn, "next")];
  const { host } = mount(current);
  await vi.waitFor(() => expect(host.textContent).toContain("读取过程中"));
  expect(host.querySelector("table, .crafting-list__apply")).toBeNull();
  current[1] = recipe("dart");
  current[1].guide_links!.pop();
  click(host, ".crafting-list__refresh");
  await vi.waitFor(() => expect(host.textContent).toContain("当前无法核实"));
  expect(host.querySelector("table, .crafting-list__apply")).toBeNull();
  const second = host.querySelectorAll(".crafting-product")[1]!;
  click(host, ".crafting-list__clear");
  expect(host.querySelector(".crafting-list__heading .crafting-list__confirm")).not.toBeNull();
  click(second, ".crafting-list__remove");
  expect(host.querySelectorAll(".crafting-list__confirm")).toHaveLength(1);
  expect(host.querySelector(".crafting-list__heading .crafting-list__clear")).not.toBeNull();
  expect(second.querySelector(".crafting-list__cancel")).toBe(document.activeElement);
  document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(second.querySelector(".crafting-list__confirm")).toBeNull();
  click(second, ".crafting-list__remove");
  click(second, ".crafting-list__confirm");
  expect(host.querySelector(".crafting-material__missing")?.textContent).toBe("3");
  click(host, ".crafting-list__clear");
  click(host, ".crafting-list__confirm");
  expect(host.hidden).toBe(true);
  expect(localStorage.getItem(CRAFTING_PREFIX + autumn)).toBeNull();
});

it("refreshes on another tab's storage changes and aborts work on disposal", async () => {
  const arrow = recipe("arrow");
  add(arrow, "10");
  let release!: (detail: EntryDetailResponse) => void;
  const { host, read, dispose } = mount([], [autumn], () => new Promise(resolve => { release = resolve; }));
  const signal = read.mock.calls[0]![2];
  const key = CRAFTING_PREFIX + autumn;
  const raw = localStorage.getItem(key)!;
  localStorage.removeItem(key);
  window.dispatchEvent(new StorageEvent("storage", { key }));
  expect(signal.aborted).toBe(true);
  expect(host.hidden).toBe(true);
  localStorage.setItem(key, raw);
  window.dispatchEvent(new StorageEvent("storage", { key }));
  expect(host.hidden).toBe(false);
  dispose();
  expect(read.mock.calls[1]![2].aborted).toBe(true);
  release(arrow);
  await Promise.resolve();
  expect(host.childElementCount).toBe(0);
});

it("keeps the single calculator usable with blocked storage and omits non-fixed recipes", () => {
  const arrow = recipe("arrow");
  const alternative = structuredClone(arrow);
  alternative.guide_links![0]!.kind = "related";
  expect(guideLinks(alternative, autumn, vi.fn())?.querySelector(".guide-recipe__add")).toBeNull();
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); });
  const failed = add(arrow, "30");
  expect(failed.querySelector(".guide-recipe__list")?.textContent).toContain("无法保存");
  expect(failed.querySelector(".guide-recipe__total")?.textContent).toBe("×9");
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("denied"); });
  const blocked = add(arrow, "50");
  expect(blocked.querySelector(".guide-recipe__list")?.textContent).toContain("不可用");
  expect(blocked.querySelector(".guide-recipe__total")?.textContent).toBe("×15");
  expect(mount([arrow]).host.hidden).toBe(true);
});
