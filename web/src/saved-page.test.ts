import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { EntrySummaryItem } from "./api/types";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";

const base = "eldenring", mod = "convergence";
const ids = [base, mod];
const item = { kind: "entry", id: "er:weapon:1", label: "短剑", entryType: "weapon" } as const;
const host = document.createElement("section");
const initial = { p10Navigation: 42, atlasOrigin: { hash: "#/search?q=sword" } };
let library: SavedLibrary;
let dispose: (() => void) | undefined;

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  history.replaceState(structuredClone(initial), "", "/ui/?datasets=eldenring,convergence#/saved");
  document.body.append(host);
  library = new SavedLibrary();
  for (const owner of ids) library.set(owner, { ...item, note: "南门 · 不复制整条笔记" }, true);
  library.set(base, savedSearch(new URLSearchParams("q=短剑")), true);
  host.onclick = event => { if (event.target instanceof HTMLAnchorElement) event.preventDefault(); };
});

afterEach(() => {
  dispose?.();
  host.remove();
  host.replaceChildren();
  host.onclick = null;
  localStorage.clear();
  history.replaceState(null, "", "/ui/");
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function mount(api?: Parameters<typeof renderSavedPage>[4], selected = ids, dataset = base) {
  dispose?.();
  dispose = renderSavedPage(host, library, dataset, undefined, api, { selected });
}

const link = (owner = mod) => host.querySelector<HTMLAnchorElement>(
  `[data-dataset="${owner}"][data-entity-id="${item.id}"] .saved-item__link`)!;
const field = (name: string) => host.querySelector<HTMLInputElement>(".saved-" + name)!;
function change(name: string, value: string) {
  field(name).value = value;
  field(name).dispatchEvent(new Event(name === "find" ? "input" : "change", { bubbles: true }));
}
function open() {
  vi.spyOn(link(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 210, 100, 24));
  link().click();
}

it("opens only the active base map and restores the exact link after the registry arrives", async () => {
  const choice = { id: base, available: true, capabilities: { map_routes: true } };
  const show = (owner: string, enabled = true) => {
    dispose?.();
    dispose = renderSavedPage(host, library, owner, undefined, { datasetId: owner }, {
      selected: ids, datasets: Promise.resolve([{ ...choice, capabilities: { map_routes: enabled } }, { ...choice, id: mod }]),
    });
  };
  const map = () => host.querySelector<HTMLAnchorElement>('a[href="#/map?saved=pending"]');
  const before = JSON.stringify(localStorage);
  show(mod);
  await Promise.resolve();
  expect(host.querySelector('a[href^="#/map"]')).toBeNull();
  show(base, false);
  await Promise.resolve();
  expect(map()).toBeNull();
  show(base);
  expect(map()).toBeNull();
  await Promise.resolve();
  expect(host.querySelector('a[href="#/map?saved=all"]')?.textContent).toContain("原版");
  change("source", mod);
  expect(map()).toBeNull();
  change("source", base);
  map()!.click();
  expect(history.state.savedView.key).toBe("#/map?saved=pending");
  show(base);
  await vi.waitFor(() => expect(document.activeElement).toBe(map()));
  expect(field("source").value).toBe(base);
  expect(JSON.stringify(localStorage)).toBe(before);
  library.set(base, { ...item, completed: true }, true);
  show(base);
  await vi.waitFor(() => expect(document.activeElement).toBe(host.querySelector('a[href="#/map?saved=all"]')));
  expect(map()).toBeNull();
});

it("withholds map actions for unavailable rows and never calls a completed item wanted", async () => {
  const datasets = [{ id: base, available: true, capabilities: { map_routes: true } }];
  library.set(base, { ...item, completed: true }, true);
  const api = { datasetId: base, entrySummariesWithMissing: vi.fn().mockResolvedValue({ items: new Map(), missingIds: [item.id] }) };
  dispose = renderSavedPage(host, library, base, undefined, api, { datasets });
  expect(host.querySelector('a[href="#/map?saved=all"]')).toBeTruthy();
  expect(host.querySelector('a[href="#/map?saved=pending"]')).toBeNull();
  await vi.waitFor(() => expect(host.querySelector('a[href^="#/map"]')).toBeNull());
});

it("returns to the same library and row offset with all filters without replaying a batch confirmation", async () => {
  mount();
  const url = location.href;
  const storage = JSON.stringify(localStorage);
  change("source", mod);
  change("type", "weapon");
  change("status", "pending-notes");
  field("notes-only").click();
  change("find", "南门");
  field("batch__toggle").click();
  host.querySelector<HTMLInputElement>(".saved-batch__all input")!.click();
  field("batch__done").click();
  expect(field("batch__confirm").hidden).toBe(false);
  open();
  expect(history.state).toMatchObject(initial);
  const visit = history.state;
  expect(JSON.stringify(history.state)).not.toContain("不复制整条笔记");
  expect(location.href).toBe(url);
  vi.stubGlobal("scrollY", 80);
  const scroll = vi.mocked(window.scrollTo).mockClear();
  mount();
  vi.spyOn(link(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 710, 100, 24));
  await Promise.resolve();
  expect(["find", "source", "type", "status"].map(key => field(key).value)).toEqual(["南门", mod, "weapon", "pending-notes"]);
  expect(field("notes-only").getAttribute("aria-pressed")).toBe("true");
  expect(link(base).closest("li")!.hidden).toBe(true);
  expect(document.activeElement).toBe(link());
  expect(scroll).toHaveBeenCalledWith({ top: 580, behavior: "instant" });
  expect(field("batch__toggle").getAttribute("aria-expanded")).toBe("false");
  expect(host.querySelector(".saved-batch__pick, .saved-undo")).toBeNull();
  expect(JSON.stringify(localStorage)).toBe(storage);
  expect(history.state).toEqual(visit);
  mount();
  await Promise.resolve();
  expect(field("find").value).toBe("南门");
  expect(document.activeElement).toBe(link());
  expect(history.state).toEqual(visit);
});

it("ignores cancelled, redirected or modified clicks and a different navigation, ordered scope or active library", async () => {
  mount();
  change("find", "短剑");
  link().dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ctrlKey: true }));
  link().addEventListener("click", e => e.preventDefault(), { once: true });
  link().click();
  const search = host.querySelector<HTMLAnchorElement>('[data-kind="search"] .saved-item__link')!;
  search.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, metaKey: true }));
  search.target = "_blank";
  search.click();
  search.target = "";
  search.download = "test";
  search.click();
  expect(history.state).toEqual(initial);
  open();
  const prior = history.state;
  expect(prior.savedView).toBeDefined();
  history.replaceState({ ...prior, p10Navigation: 43 }, "");
  mount();
  await Promise.resolve();
  expect(field("find").value).toBe("");
  expect(document.activeElement).toBe(document.body);
  for (const [selected, dataset] of [[[mod, base], base], [ids, mod], [[base], base]] as const) {
    history.replaceState(prior, "");
    mount(undefined, [...selected], dataset);
    await Promise.resolve();
    expect(field("find").value).toBe("");
    expect(document.activeElement).toBe(document.body);
  }
});

it.each([".saved-item__link", ".saved-resume"])("restores the exact search control %s on every visit", async selector => {
  const saved = savedSearch(new URLSearchParams("q=短剑&mode=name&offset=40"));
  for (const owner of ids) library.set(owner, saved, true);
  const search = () => host.querySelector<HTMLAnchorElement>(`li[data-dataset="${mod}"][data-kind="search"] ${selector}`)!;
  mount();
  change("find", "短剑");
  change("type", "search");
  const storage = JSON.stringify(localStorage);
  const scroll = vi.mocked(window.scrollTo).mockClear();
  const write = vi.spyOn(history, "replaceState");
  vi.spyOn(search(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 175, 100, 20));
  search().click();
  const prior = history.state;
  for (let i = 0; i < 2; i++) {
    mount();
    vi.spyOn(search(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 480, 100, 20));
    await Promise.resolve();
    expect(field("find").value).toBe("短剑");
    expect(field("type").value).toBe("search");
    expect(document.activeElement).toBe(search());
    expect(scroll).toHaveBeenLastCalledWith({ top: 305, behavior: "instant" });
    expect(history.state).toEqual(prior);
    expect(JSON.stringify(localStorage)).toBe(storage);
  }
  expect(write).toHaveBeenCalledTimes(1);
  library.set(mod, saved, false);
  mount();
  await Promise.resolve();
  expect(field("type").value).toBe("search");
  expect(document.activeElement).toBe(document.body);
});

it("does not substitute a title if the saved search lost its page position", async () => {
  const saved = savedSearch(new URLSearchParams("q=短剑&mode=name&offset=40"));
  library.set(mod, saved, true);
  mount();
  change("type", "search");
  field("resume").click();
  library.set(mod, { ...saved, position: undefined }, true);
  mount();
  await Promise.resolve();
  expect(field("type").value).toBe("search");
  expect(host.querySelector(".saved-resume")).toBeNull();
  expect(document.activeElement).toBe(document.body);
});

it.each(["find", "source", "type", "status", "notes-only", "reset", "escape", "empty"] as const)(
  "invalidates a previous entry immediately when editing %s even if the same item still matches", async name => {
    mount();
    change("find", name === "notes-only" ? "南门" : "短剑");
    open();
    mount();
    await Promise.resolve();
    expect(document.activeElement).toBe(link());
    const scroll = vi.mocked(window.scrollTo).mockClear();
    if (name === "escape") field("find").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    else if (name === "empty") {
      change("find", "无匹配");
      host.querySelector<HTMLButtonElement>(".saved-empty button")!.click();
    } else if (name === "notes-only" || name === "reset") field(name).click();
    else change(name, { find: "短", source: mod, type: "weapon", status: "pending" }[name]);
    const expected = ["find", "source", "type", "status"].map(key => field(key).value);
    const notes = field("notes-only").getAttribute("aria-pressed");
    mount();
    vi.spyOn(link(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 970, 100, 20));
    await Promise.resolve();
    expect(["find", "source", "type", "status"].map(key => field(key).value)).toEqual(expected);
    expect(field("notes-only").getAttribute("aria-pressed")).toBe(notes);
    expect(document.activeElement).toBe(document.body);
    expect(scroll).not.toHaveBeenCalled();
  },
);

it("keeps the final keystroke with this history entry when leaving before the delayed write", async () => {
  vi.useFakeTimers();
  const shelf = {};
  const navigation = { currentEntry: shelf };
  vi.stubGlobal("navigation", navigation);
  mount();
  open();
  mount();
  await Promise.resolve();
  change("find", "短");
  change("find", "短剑");
  const state = structuredClone(history.state);
  navigation.currentEntry = {};
  history.replaceState({ ...initial, p10Navigation: 43 }, "");
  mount();
  expect(field("find").value).toBe("");
  await vi.advanceTimersByTimeAsync(500);
  navigation.currentEntry = shelf;
  history.replaceState(state, "");
  mount();
  await Promise.resolve();
  expect(field("find").value).toBe("短剑");
  expect(document.activeElement).toBe(document.body);
  link(base).click();
  mount();
  await Promise.resolve();
  expect(document.activeElement).toBe(link(base));
});

it("coalesces typing and never lets a pending edit replace a new link or another visit", async () => {
  vi.useFakeTimers();
  mount();
  open();
  mount();
  await Promise.resolve();
  const write = vi.spyOn(history, "replaceState");
  for (let i = 1; i <= 32; i++) change("find", "a".repeat(i));
  change("find", "短");
  await vi.advanceTimersByTimeAsync(500);
  expect(write.mock.calls.length).toBeLessThanOrEqual(2);
  mount();
  await Promise.resolve();
  expect(field("find").value).toBe("短");
  expect(document.activeElement).toBe(document.body);
  change("find", "短剑");
  link(base).click();
  await vi.advanceTimersByTimeAsync(500);
  mount();
  await Promise.resolve();
  expect(field("find").value).toBe("短剑");
  expect(document.activeElement).toBe(link(base));
  change("find", "a");
  change("find", "b");
  const elsewhere = { p10Navigation: 43, unrelated: "preserve" };
  history.replaceState(elsewhere, "");
  change("find", "c");
  await vi.advanceTimersByTimeAsync(500);
  expect(history.state).toEqual(elsewhere);
});

it("keeps a direct saved URL with a query and no navigation number separate from a subsequent visit", async () => {
  history.replaceState(null, "", "#/saved?section=crafting");
  mount();
  change("find", "南门");
  open();
  const visit = history.state;
  mount();
  await Promise.resolve();
  expect(document.activeElement).toBe(link());
  history.replaceState({ ...visit, p10Navigation: 1 }, "");
  mount();
  await Promise.resolve();
  expect(field("find").value).toBe("");
  expect(document.activeElement).toBe(document.body);
});

it("leaves a delayed search return alone after a user focuses another control", async () => {
  const saved = savedSearch(new URLSearchParams("q=短剑&mode=name&offset=40"));
  library.set(mod, saved, true);
  mount();
  change("type", "search");
  field("resume").click();
  dispose?.();
  dispose = renderSavedPage(host, library, base, undefined, undefined, {
    selected: ids, datasets: Promise.resolve(ids.map(id => ({ id, available: true }))),
  });
  field("find").focus();
  await Promise.resolve();
  await Promise.resolve();
  expect(document.activeElement).toBe(field("find"));
  expect(window.scrollTo).not.toHaveBeenCalled();
});

it("keeps filters after removal without focusing the other library's identical id or replaying undo", async () => {
  mount();
  change("find", "短剑");
  link(base).closest("li")!.querySelector<HTMLButtonElement>(".saved-remove")!.click();
  expect(host.querySelector(".saved-undo")).not.toBeNull();
  open();
  library.set(mod, item, false);
  library.set(base, item, true);
  mount();
  await Promise.resolve();
  expect(field("find").value).toBe("短剑");
  expect(document.activeElement).not.toBe(link(base));
  expect(host.querySelector(".saved-undo")).toBeNull();
  expect(library.has(mod, item)).toBe(false);
});

it("restores a long unfiltered list on a shorter screen and skips a library that became unavailable", async () => {
  mount();
  open();
  const saved = history.state;
  vi.stubGlobal("innerHeight", 200);
  const scroll = vi.mocked(window.scrollTo).mockClear();
  mount();
  vi.spyOn(link(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 2050, 100, 30));
  await Promise.resolve();
  expect(document.activeElement).toBe(link());
  expect(scroll).toHaveBeenCalledExactlyOnceWith({ top: 1880, behavior: "instant" });
  dispose?.();
  history.replaceState(saved, "");
  scroll.mockClear();
  dispose = renderSavedPage(host, library, base, undefined, undefined, {
    selected: ids, datasets: Promise.resolve([{ id: base, available: true }, { id: mod, available: false }]),
  });
  await Promise.resolve();
  await Promise.resolve();
  expect(link().hasAttribute("href")).toBe(false);
  expect(document.activeElement).toBe(document.body);
  expect(scroll).not.toHaveBeenCalled();
  link().click();
  expect(history.state).toEqual(saved);
});

it("does not restore or write the saved view when embedded under a different route", async () => {
  vi.useFakeTimers();
  mount();
  change("find", "短剑");
  open();
  const visit = history.state;
  history.replaceState(visit, "", "#/home");
  mount();
  await Promise.resolve();
  expect(field("find").value).toBe("");
  expect(document.activeElement).toBe(document.body);
  change("find", "南门");
  await vi.advanceTimersByTimeAsync(500);
  link().click();
  expect(history.state).toEqual(visit);
});

it("leaves a newly opened page alone if a delayed render still has the old saved list mounted", async () => {
  mount();
  open();
  const scroll = vi.mocked(window.scrollTo).mockClear();
  mount();
  history.pushState({ p10Navigation: 43 }, "", "#/search");
  await Promise.resolve();
  expect(document.activeElement).toBe(document.body);
  expect(scroll).not.toHaveBeenCalled();
  link().click();
  expect(history.state).toEqual({ p10Navigation: 43 });
});

it.each(["restore", "wheel", "scroll", "focus", "blur", "edit", "dispose"])("handles a delayed translated name and type after %s", async action => {
  const items = new Map<string, EntrySummaryItem>([[item.id, {
    entity_id: item.id, entity_type: "shield", name_zh: "盾剑", name_en: "Guarded sword",
  }]]);
  mount({ forDataset: owner => ({ entrySummaries: async () => owner === mod ? items : new Map() }) });
  await Promise.resolve();
  change("type", "shield");
  change("find", "Guarded");
  open();
  let finish!: (items: Map<string, EntrySummaryItem>) => void;
  const pending = new Promise<Map<string, EntrySummaryItem>>(resolve => { finish = resolve; });
  const scroll = vi.mocked(window.scrollTo).mockClear();
  mount({ forDataset: owner => ({ entrySummaries: async () => owner === mod ? pending : new Map() }) });
  vi.spyOn(link(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 610, 100, 24));
  await Promise.resolve();
  expect(link().closest("li")!.hidden).toBe(true);
  expect(host.querySelector(".saved-empty")?.textContent).not.toContain("没有匹配的收藏");
  expect(host.querySelector(".saved-empty button")).toBeNull();
  // A queued scroll from leaving the entry need not have moved this page.
  if (action === "scroll") vi.stubGlobal("scrollY", 150);
  window.dispatchEvent(new Event("scroll"));
  if (action === "wheel") window.dispatchEvent(new Event("wheel"));
  if (action === "focus" || action === "blur") field("find").focus();
  if (action === "blur") field("find").blur();
  if (action === "edit") change("find", "sword");
  if (action === "dispose") dispose?.();
  finish(items);
  await pending;
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(field("find").value).toBe(action === "edit" ? "sword" : "Guarded");
  expect(field("type").value).toBe("shield");
  if (action === "restore") {
    expect(field("empty").hidden).toBe(true);
    expect(document.activeElement).toBe(link());
    expect(scroll).toHaveBeenCalledWith({ top: 400, behavior: "instant" });
  } else {
    expect(document.activeElement).not.toBe(link());
    expect(scroll).not.toHaveBeenCalled();
  }
});

it.each(["missing", "failed", "unavailable"])("settles a restored name filter when its source is %s", async state => {
  mount();
  change("source", mod);
  change("find", "短剑");
  open();
  library.set(mod, { ...item, label: "武器" }, true);
  const read = vi.fn().mockResolvedValue({ items: new Map(), missingIds: [item.id] });
  if (state === "failed") read.mockRejectedValueOnce(new Error("offline"));
  dispose?.();
  dispose = renderSavedPage(host, library, base, undefined, {
    forDataset: owner => owner === mod ? { entrySummariesWithMissing: read } : {
      entrySummaries: () => new Promise<Map<string, EntrySummaryItem>>(() => {}),
    },
  }, {
    selected: ids, datasets: Promise.resolve([{ id: base, available: true }, { id: mod, available: state !== "unavailable" }]),
  });
  expect(host.querySelector(".saved-empty h2")).toBeNull();
  await vi.waitFor(() => expect(host.querySelector(".saved-empty h2")?.textContent).toBe("没有匹配的收藏"));
  expect(read).toHaveBeenCalledTimes(state === "unavailable" ? 0 : 1);
  if (state === "failed") expect(host.querySelector(".saved-failure button")).not.toBeNull();
  else expect(link().hasAttribute("href")).toBe(false);
});
