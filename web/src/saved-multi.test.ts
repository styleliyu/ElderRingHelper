import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiClient } from "./api/client";
import { setLocale } from "./i18n";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";

const selected = ["eldenring", "reforged-guide"];
const datasets = [
  { id: "eldenring", label: "游戏原版", available: true },
  { id: "reforged-guide", label: "法环重铸 · 玩法指南", label_en: "Reforged", available: true,
    scope: "excerpt" as const, version: "guide-2026-12-25.3", mod_collection: { items: 2, illustrated: 1, with_facts: 2 } },
];
const item = { kind: "entry", id: "er:weapon:1", label: "短剑", entryType: "weapon" } as const;
let host: HTMLElement;
let library: SavedLibrary;
let dispose: (() => void) | undefined;

beforeEach(() => {
  history.replaceState(null, "", "/ui/?datasets=eldenring,reforged-guide#/saved");
  host = document.createElement("section");
  document.body.append(host);
  library = new SavedLibrary();
});
afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.remove();
  window.localStorage.clear();
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

function change(selector: string, value: string): void {
  const field = host.querySelector<HTMLInputElement | HTMLSelectElement>(selector)!;
  field.value = value;
  field.dispatchEvent(new Event(field.tagName === "INPUT" ? "input" : "change", { bubbles: true }));
}

function ownerRow(owner: string): HTMLLIElement {
  return host.querySelector<HTMLLIElement>(`li[data-dataset="${owner}"]`)!;
}

function target(row: HTMLElement): URL {
  return new URL(row.querySelector<HTMLAnchorElement>(".saved-item__link")!.href);
}

it("keeps equal IDs, icons, compare actions, filtering and undo separate across sources", async () => {
  for (const owner of selected) library.set(owner, item, true);
  const requests: string[] = [];
  const api = new ApiClient({ fetcher: async (url, init) => {
    requests.push(String(url));
    expect(JSON.parse(String(init?.body)).entity_ids).toEqual([item.id]);
    const mod = String(url).includes("/datasets/reforged-guide/");
    return new Response(JSON.stringify({
      schema_version: "entry-summary-v1", dataset_id: mod ? "reforged-guide" : "eldenring",
      build_id: mod ? "m1" : "b2", missing_ids: [], items: [{
        entity_id: item.id, entity_type: mod ? "shield" : "weapon", name_zh: "短剑",
        name_en: mod ? "Reforged blade" : "Shortsword",
        image: mod ? null : { thumbnail: { url: "/media/base.webp", width: 80, height: 90 } },
        mod_item: mod ? { summary_zh: "格挡会反弹投射物", summary_en: "Deflect projectiles", facts: [] } : null,
      }],
    }));
  } });
  const compared = vi.fn();
  dispose = renderSavedPage(host, library, "eldenring", undefined, api, {
    selected, datasets,
    compareForDataset: owner => (id, label) => {
      const button = document.createElement("button");
      button.className = "compare-toggle";
      button.onclick = () => compared(owner, id, label);
      return button;
    },
  });
  await vi.waitFor(() => expect(host.textContent).toContain("格挡会反弹投射物"));
  expect(requests).toEqual(["/v1/entries/summary", "/datasets/reforged-guide/v1/entries/summary"]);
  const base = ownerRow("eldenring");
  const mod = ownerRow("reforged-guide");
  expect(base.querySelector("img")?.getAttribute("src")).toBe("/media/base.webp");
  expect(mod.querySelector(".entry-thumbnail")).toBeNull();
  expect(mod.querySelector(".saved-item__source")?.textContent).toBe("法环重铸");
  expect(mod.querySelector(".saved-item__type")?.textContent).toBe("盾牌");
  expect(target(mod).searchParams.get("dataset")).toBe("reforged-guide");
  expect(target(mod).searchParams.get("datasets")).toBe(selected.join(","));
  expect(target(base).hash).toBe(target(mod).hash);
  mod.querySelector<HTMLButtonElement>(".compare-toggle")!.click();
  expect(compared).toHaveBeenCalledWith("reforged-guide", item.id, item.label);
  change(".saved-source", "reforged-guide");
  expect(base.hidden).toBe(true);
  change(".saved-source", "");
  change(".saved-type", "weapon");
  expect(mod.hidden).toBe(true);
  change(".saved-type", "");
  change(".saved-find", "REFORGED BLADE");
  expect([mod.hidden, base.hidden]).toEqual([false, true]);
  change(".saved-find", "投射物");
  expect([mod.hidden, base.hidden]).toEqual([false, true]);
  mod.querySelector<HTMLButtonElement>(".saved-remove")!.click();
  expect(library.has("reforged-guide", item)).toBe(false);
  expect(library.has("eldenring", item)).toBe(true);
  expect(document.activeElement).toBe(host.querySelector(".saved-undo"));
  host.querySelector<HTMLButtonElement>(".saved-undo")!.click();
  expect(library.has("reforged-guide", item)).toBe(true);
  expect(target(ownerRow("reforged-guide")).searchParams.get("dataset")).toBe("reforged-guide");
});

it("restores the original selection and sort of a saved filter, separately from the same single-library filter", () => {
  const query = new URLSearchParams("type=weapon&sort=name_en_desc&page.eldenring=2&cursor=stale&offset=10");
  const multi = savedSearch(query, [...selected, selected[1]!, "wrong/format"]);
  const single = savedSearch(query);
  expect(multi.id).toContain("datasets=eldenring%2Creforged-guide");
  expect(multi.id).not.toMatch(/page|cursor|offset|wrong/);
  expect(multi.id).not.toBe(single.id);
  library.set("eldenring", multi, true);
  library.set("eldenring", single, true);
  setLocale("en", false);
  dispose = renderSavedPage(host, new SavedLibrary(), "reforged-guide", undefined, undefined, { selected, datasets });
  const links = [...host.querySelectorAll("li")].map(target);
  const multiUrl = links.find(url => url.searchParams.has("datasets"))!;
  const singleUrl = links.find(url => !url.searchParams.has("datasets"))!;
  expect(multiUrl.searchParams.get("datasets")).toBe(selected.join(","));
  expect(multiUrl.searchParams.get("lang")).toBe("en");
  expect(multiUrl.hash).toBe("#/search?type=weapon&sort=name_en_desc");
  expect(singleUrl.hash).toBe(multiUrl.hash);
  expect(singleUrl.searchParams.has("dataset")).toBe(false);
  expect(host.textContent).toContain("Reforged");
  expect(host.textContent).toContain("Saved filters");
  expect(host.textContent).toContain("English name ↓");
  expect(host.querySelector(".saved-item__link")?.textContent).toBe("Weapon");
  expect(library.list("eldenring")[0]?.label).toBe("武器");
  expect(savedSearch(new URLSearchParams("q=blade&sort=name_asc"), selected).id).not.toContain("sort=");
});

it("distinguishes two identically named filters by their actual criteria", () => {
  const query = new URLSearchParams("type=weapon&weapon_types=13&effects=bleed&acquisition_types=merchant");
  query.append("numeric", JSON.stringify({ field: "weight", operator: "between", value: 3, upper: 7 }));
  const first = savedSearch(query);
  query.set("effects", "frost");
  const second = savedSearch(query);
  expect(first.label).toBe(second.label);
  library.set("eldenring", first, true);
  library.set("eldenring", second, true);
  dispose = renderSavedPage(host, library, "eldenring");
  expect(host.textContent).toContain("重量 3–7");
  expect(host.textContent).toContain("购买");
  change(".saved-find", "出血");
  const visible = host.querySelectorAll<HTMLElement>("li:not([hidden])");
  expect(visible).toHaveLength(1);
  expect(target(visible[0]!).hash).toContain("effects=bleed");
});

it("renders healthy sources and retries only a failing summary without losing local links", async () => {
  for (const id of selected) library.set(id, item, true);
  const base = vi.fn().mockResolvedValue({ items: new Map(), missingIds: [item.id] });
  const mod = vi.fn().mockRejectedValueOnce(new Error("timeout")).mockResolvedValue({
    items: new Map([[item.id, { entity_id: item.id, name_zh: "新译名", entity_type: "weapon" }]]), missingIds: [],
  });
  dispose = renderSavedPage(host, library, "eldenring", undefined, {
    forDataset: id => ({ entrySummariesWithMissing: id === "eldenring" ? base : mod }),
  }, { selected, datasets });
  await vi.waitFor(() => expect(host.querySelector(".saved-failure")).not.toBeNull());
  expect(ownerRow("eldenring").querySelector("a")?.hasAttribute("href")).toBe(false);
  expect(target(ownerRow("reforged-guide")).searchParams.get("dataset")).toBe("reforged-guide");
  host.querySelector<HTMLButtonElement>(".saved-failure button")!.click();
  await vi.waitFor(() => expect(host.textContent).toContain("新译名"));
  expect(base).toHaveBeenCalledTimes(1);
  expect(mod).toHaveBeenCalledTimes(2);
  expect(host.querySelector(".saved-failure")).toBeNull();
});

it("skips unavailable libraries and leaves legacy excerpts outside comparison", async () => {
  const selected = ["eldenring", "legacy-guide", "withdrawn"];
  for (const owner of selected) library.set(owner, item, true);
  const forDataset = vi.fn(() => ({}));
  dispose = renderSavedPage(host, library, "eldenring", undefined, { forDataset }, {
    selected, datasets: Promise.resolve([
      { id: "eldenring", available: false },
      { id: "legacy-guide", scope: "excerpt", available: true },
    ]),
    compareForDataset: () => () => document.createElement("button"),
  });
  await Promise.resolve();
  expect(forDataset.mock.calls).toEqual([["legacy-guide"]]);
  expect(ownerRow("eldenring").querySelector("a")?.hasAttribute("href")).toBe(false);
  expect(ownerRow("withdrawn").querySelector("a")?.hasAttribute("href")).toBe(false);
  expect(ownerRow("legacy-guide").querySelector("a")?.hasAttribute("href")).toBe(true);
  expect(ownerRow("legacy-guide").querySelectorAll("button")).toHaveLength(1);
  expect(library.has("withdrawn", item)).toBe(true);
});

it("does not apply a late summary from a disposed collection", async () => {
  library.set("eldenring", item, true);
  let resolve!: (summaries: Map<string, typeof summary>) => void;
  const summary = { entity_id: item.id, name_zh: "迟到的摘要", entity_type: "weapon" };
  const entries = new Promise<Map<string, typeof summary>>(done => { resolve = done; });
  const load = vi.fn(() => entries);
  const leave = renderSavedPage(host, library, "eldenring", undefined, { entrySummaries: load });
  leave();
  resolve(new Map([[item.id, summary]]));
  await Promise.resolve();
  expect(host.textContent).not.toContain("迟到的摘要");
});

it("keeps missing library identities out of the player controls, including old raw entry labels", () => {
  const unknown = ["lost-library-one", "lost-library-two"];
  const old = { ...item, label: item.id, entryType: "legacy_row_key" };
  for (const owner of unknown) library.set(owner, old, true);
  dispose = renderSavedPage(host, library, unknown[0]!, undefined, undefined, { selected: unknown, datasets: [] });
  host.querySelector<HTMLButtonElement>(".saved-batch__toggle")!.click();
  for (const [i, owner] of unknown.entries()) {
    const row = ownerRow(owner);
    expect(row.dataset.entityId).toBe(old.id);
    expect(row.querySelector(".saved-item__source")?.textContent).toContain(String(i + 1));
    expect(row.querySelector(".saved-item__link")?.textContent).toBe("未命名词条");
    expect(row.querySelector(".saved-item__link")?.hasAttribute("href")).toBe(false);
    expect(row.querySelector(".saved-item__type")?.textContent).toBe("未分类");
    expect(row.textContent).toContain("资料库暂不可用");
    expect(library.list(owner)).toEqual([old]);
  }
  const playerLabels = [...host.querySelectorAll("[aria-label], [title]")]
    .flatMap(element => [element.getAttribute("aria-label"), element.getAttribute("title")]).join(" ");
  expect(host.textContent + playerLabels).not.toMatch(/lost-library|er:weapon:1|legacy_row_key/);
});

it.each([
  ["guide-2026-12-25.3", "法环重铸"],
  ["notes-2026-12-25.3", "法环重铸"],
  ["2.3.4.1-guide-2026-12-25.3", "法环重铸 · 2.3.4.1"],
  ["alpha-guide-2026-12-25.3", "法环重铸 · Alpha"],
])("recovers an English-only entry and shows only the player release for %s", async (version, title) => {
  const old = { ...item, label: item.id };
  const owner = "reforged-guide";
  library.set(owner, old, true);
  const lookup = vi.fn().mockResolvedValue(new Map([[item.id, { entity_id: item.id, entity_type: "weapon",
    name_zh: item.id, name_en: "Sword of Night" }]]));
  const choices = datasets.map(choice => choice.id === owner ? { ...choice, version } : choice);
  dispose = renderSavedPage(host, library, owner, undefined, { entrySummaries: lookup }, { datasets: choices, selected });
  const row = ownerRow(owner);
  await vi.waitFor(() => expect(row.querySelector(".saved-item__link")?.textContent).toBe("Sword of Night"));
  expect(row.querySelector(".saved-item__link")?.getAttribute("title")).toBeNull();
  expect(row.querySelector(".saved-item__source")?.getAttribute("title")).toBe(title);
  expect(row.outerHTML).not.toMatch(/(?:guide|notes)-2026|2026-12-25/);
  expect(target(row).searchParams.get("dataset")).toBe(owner);
  expect(target(row).hash).toContain(encodeURIComponent(old.id));
  expect(library.list(owner)).toEqual([old]);
});
