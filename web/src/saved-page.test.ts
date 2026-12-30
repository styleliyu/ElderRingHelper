import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { EntrySummaryItem } from "./api/types";
import type { ApiClient } from "./api/client";
import { setLocale } from "./i18n";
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

async function trialLoadout(p10Navigation: number, equipped = false) {
  localStorage.clear();
  const id = "er:weapon:3000000", build = "current";
  const tryOn = { id: id + "?affinity=heavy&upgrade=12&setup=" + build, build };
  const key = "elden-rag:loadout:v1:eldenring";
  const previous = id + "?affinity=heavy&upgrade=18&setup=" + build;
  if (equipped) localStorage.setItem(key, JSON.stringify({ gear: { right1: previous }, build }));
  const query = new URLSearchParams({ try: tryOn.id, edition: build, mode: "pvp", section: "gear" });
  history.replaceState({ ...initial, p10Navigation }, "", "#/saved?" + query);
  const replace = vi.fn((hash: string) => history.replaceState(history.state, "", hash));
  const context = { game_version: "1.17.1", context: "shared", affinity: "heavy", upgrade_level: 12 };
  const source_refs = [{ kind: "fact", source_id: "local_regulation", game_version: context.game_version,
    revision: "sha256:" + "a".repeat(64) }];
  const entry = { entity_id: id, entity_type: "weapon", detail_kind: "weapon", name_zh: "混种大剑", availability: "available" };
  const api = {
    datasetId: base, localReader: () => api, wearableBatch: async () => ({ items: new Map() }),
    entrySummaries: async () => new Map([[id, entry]]),
    entryDetail: async (_id: string, params: URLSearchParams) => {
      const config = params.get("upgrade_level") === "18" ? { ...context, upgrade_level: 18 } : context;
      return {
        entry, schema_version: "entry-detail-v1", profile: "local-full", status: "found", build_id: build, data_version: "1",
        sections: [{ kind: "weapon", availability: "available", context: config, source_refs, data: {
          detail_kind: "weapon", equipment_type: "weapon", stats: [{
            ...config, source_refs, projection_version: "p10-equipment-v1", weight: 9,
          }],
        } }],
      };
    },
  } as unknown as ApiClient;
  dispose = renderSavedPage(host, library, base, undefined, api, {
    replace, workshopBuild: Promise.resolve(build), tryOn,
    datasets: [{ id: base, available: true, version: context.game_version,
      capabilities: { entry_links: true, weapon_matrix: true, detail: true } }],
  });
  field("find").focus();
  const put = () => host.querySelector<HTMLButtonElement>(".saved-loadout__pick button");
  await vi.waitFor(() => expect(put()?.disabled).toBe(false));
  expect(replace).not.toHaveBeenCalled();
  return { id, previous, key, tryOn, query, replace, put };
}

it.each([["zh", 88, "重量 9", "将替换「"], ["en", 89, "Weight 9", "Replaces "]] as const)(
  "已选装备的重量和换装对象跟随界面语言，预览不会自行装入（%s）", async (locale, nav, weight, action) => {
    setLocale(locale, false);
    try {
      const { previous, key, replace, put } = await trialLoadout(nav, true);
      const hand = host.querySelectorAll<HTMLSelectElement>(".saved-loadout__pick select")[1]!;
      const note = host.querySelector(".saved-loadout__note")!;
      hand.value = "left1";
      hand.dispatchEvent(new Event("change"));
      await vi.waitFor(() => expect(note.textContent).toContain(weight));
      hand.value = "right1";
      hand.dispatchEvent(new Event("change"));
      await vi.waitFor(() => expect(note.textContent).toContain(action));
      expect(note.textContent).toContain("+18");
      expect(put()?.disabled).toBe(false);
      expect(JSON.parse(localStorage.getItem(key)!).gear).toEqual({ right1: previous });
      expect(replace).not.toHaveBeenCalled();
    } finally {
      setLocale("zh", false);
    }
  },
);

it.each([["重试", 81], ["修改负重", 82], ["修改负重再重试", 83]] as const)(
  "成功装入主武器才清掉试装参数，存储中断后%s仍能记录返回位置", async (action, p10Navigation) => {
    const { id, key, tryOn, query, replace, put } = await trialLoadout(p10Navigation);
    const write = vi.spyOn(Storage.prototype, "setItem").mockImplementationOnce(() => { throw new Error("offline"); });
    if (action === "修改负重再重试") write.mockImplementationOnce(() => { throw new Error("offline"); });
    try {
      put()!.click();
      expect(replace).not.toHaveBeenCalled();
      expect(location.hash).toBe("#/saved?" + query);
      if (action !== "重试") {
        const limit = host.querySelector<HTMLInputElement>(".loadout-weight__controls input")!;
        limit.value = "73.6";
        limit.dispatchEvent(new Event("input", { bubbles: true }));
      }
      if (action !== "修改负重") {
        expect(replace).not.toHaveBeenCalled();
        host.querySelector<HTMLButtonElement>(".saved-loadout__message button")!.click();
      }
    } finally {
      write.mockRestore();
    }
    expect(replace).toHaveBeenCalledExactlyOnceWith("#/saved?section=gear&loadout=1");
    expect(JSON.parse(localStorage.getItem(key)!).gear.right1).toBe(tryOn.id);
    if (action !== "重试") expect(JSON.parse(localStorage.getItem(key)!).limit).toBe(73.6);
    const hand = host.querySelector<HTMLAnchorElement>(".saved-loadout__gear > ul a")!;
    expect(hand.textContent).toBe("混种大剑 · 厚重 +12");
    expect(hand.title).toBe("");
    hand.click();
    expect(history.state.savedView.key).toBe("gear:right1:" + id);
  },
);

it.each([["确认", 84], ["失败后重试", 85], ["撤销", 86], ["另一页先保存", 87]] as const)(
  "试装期间主动把另一档强化的同一把剑换到左手，%s", async (action, nav) => {
    const { previous, key, tryOn, query, replace, put } = await trialLoadout(nav, true);
    const [weapon, hand] = host.querySelectorAll<HTMLSelectElement>(".saved-loadout__pick select");
    expect(weapon!.value).toBe(tryOn.id);
    weapon!.value = previous;
    weapon!.dispatchEvent(new Event("change"));
    hand!.value = "left1";
    hand!.dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(put()?.disabled).toBe(false));
    expect(replace).not.toHaveBeenCalled();
    const write = vi.spyOn(Storage.prototype, "setItem");
    if (action !== "确认") write.mockImplementationOnce(() => { throw new Error("offline"); });
    try {
      put()!.click();
      if (action !== "确认") {
        expect(JSON.parse(localStorage.getItem(key)!).gear).toEqual({ right1: previous });
        expect(replace).not.toHaveBeenCalled();
        if (action === "另一页先保存") localStorage.setItem(key, JSON.stringify({ gear: { right2: tryOn.id } }));
        const selector = action === "撤销" ? ".saved-loadout__gear li:not([hidden]) button" : ".saved-loadout__message button";
        host.querySelector<HTMLButtonElement>(selector)!.click();
      }
    } finally {
      write.mockRestore();
    }
    const saved = JSON.parse(localStorage.getItem(key)!).gear;
    if (action === "另一页先保存" || action === "撤销") {
      expect(saved).toEqual(action === "撤销" ? {} : { right2: tryOn.id });
      expect(location.hash).toBe("#/saved?" + query);
      expect(replace).not.toHaveBeenCalled();
    } else {
      expect(saved).toEqual({ left1: previous });
      expect(replace).toHaveBeenCalledExactlyOnceWith("#/saved?section=gear&loadout=1");
    }
  },
);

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

it("corrects offsets as nearby tools finish loading, then yields to the player", async () => {
  mount();
  open();
  mount();
  const box = vi.spyOn(link(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 210, 100, 24));
  await Promise.resolve();
  expect(document.activeElement).toBe(link());
  const scroll = vi.mocked(window.scrollTo).mockClear();
  box.mockReturnValue(new DOMRect(0, 810, 100, 24));
  host.querySelector(".crafting-list-host")!.append(document.createElement("details"));
  await Promise.resolve();
  expect(scroll).toHaveBeenCalledWith({ top: 600, behavior: "instant" });
  field("find").focus();
  host.querySelector(".saved-tools")!.append(document.createElement("details"));
  await Promise.resolve();
  expect(scroll).toHaveBeenCalledOnce();
  expect(document.activeElement).toBe(field("find"));
});

it("finds the same dynamic recipe link after its panel and recipe arrive", async () => {
  function renderMaterial() {
    const link = document.createElement("a");
    link.href = "#/entry/er%3Agoods%3A10";
    link.dataset.saved = "craft:eldenring:" + link.hash;
    host.querySelector(".crafting-list-host")!.append(link);
    return link;
  }
  mount();
  renderMaterial().click();
  mount();
  await Promise.resolve();
  expect(host.querySelector(".crafting-list-host")?.hasAttribute("data-restore")).toBe(true);
  const link = renderMaterial();
  await Promise.resolve();
  expect(document.activeElement).toBe(link);
});

it("remembers the exact attribute row when its nested equipment caption is tapped", async () => {
  function addLinks() {
    return ["strength", "dexterity"].map(attribute => {
      const anchor = document.createElement("a");
      anchor.href = "#/entry/er%3Aweapon%3A1";
      anchor.dataset.saved = "gear:" + attribute + ":er:weapon:1";
      anchor.append(document.createElement("small"));
      host.querySelector(".saved-tools")!.append(anchor);
      return anchor;
    });
  }
  mount();
  const second = addLinks()[1]!;
  host.onclick = event => event.preventDefault();
  second.querySelector("small")!.click();
  expect(history.state.savedView.key).toBe("gear:dexterity:er:weapon:1");
  mount();
  const restored = addLinks()[1]!;
  await Promise.resolve();
  expect(document.activeElement).toBe(restored);
});

it.each([true, false])("ignores a late field change only from the outgoing article (%s)", async outgoing => {
  const anchor = document.createElement("a");
  anchor.href = "#/entry/er%3Aweapon%3A1";
  anchor.dataset.saved = "gear:swap:er:weapon:1";
  mount();
  host.querySelector(".saved-tools")!.append(anchor);
  host.onclick = event => event.preventDefault();
  anchor.click();
  mount();
  const field = document.createElement("input");
  const tools = host.querySelector(".saved-tools")!;
  (outgoing ? document.body : tools).append(field);
  field.dispatchEvent(new Event("change", { bubbles: true }));
  field.remove();
  tools.append(anchor);
  await Promise.resolve();
  expect(document.activeElement === anchor).toBe(outgoing);
});

it("keeps the translated viewport while equipment loads without taking focus from the language switch", async () => {
  const language = document.createElement("button");
  language.className = "lang-toggle";
  document.body.append(language);
  try {
    mount();
    vi.stubGlobal("scrollY", 780);
    setLocale("en", false);
    mount();
    vi.stubGlobal("scrollY", 0);
    language.focus();
    await Promise.resolve();
    const scroll = vi.mocked(window.scrollTo);
    expect(scroll).toHaveBeenLastCalledWith({ top: 780, behavior: "instant" });
    scroll.mockClear();
    vi.stubGlobal("scrollY", 850);
    host.querySelector(".saved-tools")!.append(document.createElement("details"));
    await Promise.resolve();
    expect(scroll).toHaveBeenLastCalledWith({ top: 780, behavior: "instant" });
    expect(document.activeElement).toBe(language);
    scroll.mockClear();
    window.dispatchEvent(new WheelEvent("wheel"));
    host.querySelector(".saved-tools")!.append(document.createElement("details"));
    await Promise.resolve();
    expect(scroll).not.toHaveBeenCalled();
  } finally {
    dispose?.();
    dispose = undefined;
    setLocale("zh", false);
    language.remove();
  }
});

it.each([
  ["gear:right1:er:weapon:9060000", 219, true],
  ["craft:reforged-guide:#/entry/er%3Agoods%3A1", 0, true],
  ["gear:right1:er:weapon:9060000", 0, true],
  ["gear:right1:er:weapon:9060000", 75, false],
] as const)("distinguishes an article scroll clamp from a user scroll while waiting for %s at %i", async (key, y, restore) => {
  const append = () => {
    const control = document.createElement("a");
    control.href = "#/entry/er%3Agoods%3A1";
    control.dataset.saved = key;
    host.querySelector(key.startsWith("gear") ? ".saved-tools" : ".crafting-list-host")!.append(control);
    return control;
  };
  mount();
  append().click();
  vi.stubGlobal("scrollY", 700);
  const height = vi.spyOn(document.documentElement, "scrollHeight", "get").mockReturnValue(innerHeight + (y === 0 ? 0 : 219));
  mount();
  await Promise.resolve();
  vi.stubGlobal("scrollY", y);
  if (key.startsWith("gear") && !y) {
    host.querySelector(".saved-tools")!.append(document.createElement("div"));
    await Promise.resolve();
    height.mockReturnValue(innerHeight + 219);
  }
  window.dispatchEvent(new Event("scroll"));
  const target = append();
  await Promise.resolve();
  expect(document.activeElement === target).toBe(restore);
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
