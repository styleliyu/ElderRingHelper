import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, EntryDetailResponse, EntryLinks, SkillLinkItem } from "../api/types";
import { entryHash } from "../router";
import { createIconLookup, entryLookupButton, objectLookupButton } from "./icon-lookup";

const owner = "eldenring", build = "detail-1";
const book: DatasetChoice = { id: owner, label: "原版", available: true, capabilities: { detail: true, entry_links: true } };
const skills = ["er:skill:100", "er:skill:801"];
const names = ["狮子斩", "猎犬步法"];
const group = ".icon-lookup__group";
const rows = () => [...document.querySelectorAll<HTMLAnchorElement>(group + " li > a")];
const button = (selector: string) => document.querySelector<HTMLButtonElement>(selector)!;
let controller = new AbortController();

function detail(id: string) {
  const value = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  value.build_id = build;
  value.sections = [];
  Object.assign(value.entry, { entity_id: id, entity_type: "skill", name_zh: names[skills.indexOf(id)] });
  return value;
}

function weapon(skill: string, n: number): SkillLinkItem {
  const id = "er:weapon:" + n;
  return {
    id, entity_type: "weapon", weapon_type: 1, name: "武器" + n, name_en: null,
    bindings: [{
      edge_id: skill + id, weapon_id: id, skill_id: skill, ash_id: "er:gem:" + skill.slice(-3),
      replaceable: true, replacement_basis: "slot", weapon_type: 1,
      slot_role: "compatible_candidate", source_kind: "equipment_binding",
    }],
  };
}

function mount(api: ApiClient, known?: EntryDetailResponse, choice = book) {
  controller.abort();
  controller = new AbortController();
  const trigger = known ? entryLookupButton(api, choice, known, controller.signal)!
    : objectLookupButton(api, [choice], controller.signal);
  document.body.replaceChildren(trigger);
  return trigger;
}

function setup(compatible = 24, builtIn = 0) {
  history.replaceState({ p10Navigation: 7 }, "", "#/home");
  const api = new ApiClient({ mode: "fixture" });
  const suggestions = vi.spyOn(api, "suggestions").mockResolvedValue({
    items: skills.map((id, i) => ({ dataset: owner, type: "skill", id, name: names[i]! })), unavailable: [],
  });
  const load = vi.spyOn(api, "entryDetail").mockImplementation(async id => detail(id));
  const links = vi.spyOn(api, "entryLinks").mockImplementation(async (id, version, filter): Promise<EntryLinks> => {
    const start = Number(filter.cursor ?? 0);
    const total = filter.kind === "ash_compatible" ? compatible : builtIn;
    const items = Array.from({ length: Math.min(total - start, filter.limit) }, (_, i) => weapon(id, start + i));
    return {
      entity_id: id, build_id: version, dataset_id: owner, kind: filter.kind, direction: "in", items, total,
      next_cursor: start + items.length < total ? String(start + items.length) : null, availability: total ? "available" : "empty",
      weapon_types: [],
    };
  });
  return { api, suggestions, links, load };
}

async function pick(count = 4) {
  const input = document.querySelector<HTMLInputElement>("dialog input")!;
  input.value = "private search";
  input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
  await vi.waitFor(() => expect(button(".icon-lookup__option button")).toBeTruthy());
  button(".icon-lookup__option button").click();
  await vi.waitFor(() => expect(rows()).toHaveLength(count));
}

function leave(link: HTMLAnchorElement, ctrlKey = false) {
  document.addEventListener("click", e => e.preventDefault(), { once: true });
  link.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ctrlKey }));
}

afterEach(() => {
  controller.abort();
  history.replaceState(null, "", "#/home");
});

it("rechecks both IDs, expands the local intersection and returns to the exact link without replaying searches", async () => {
  const { api, links, suggestions, load } = setup();
  const storage = vi.spyOn(Storage.prototype, "setItem");
  const open = mount(api);
  const home = document.createElement("div");
  home.className = "wiki-home";
  document.body.append(home);
  home.append(open);
  const pageLink = vi.fn();
  home.onclick = event => { if (event.target instanceof HTMLAnchorElement) pageLink(); };
  open.click();
  await pick();
  button(".icon-lookup__pair-start").click();
  await pick();
  button(group + " button").click();
  expect(rows()).toHaveLength(16);
  const link = rows()[12]!;
  leave(link, true);
  expect(history.state.iconLookup).toBeUndefined();
  leave(link);
  expect(pageLink).not.toHaveBeenCalled();
  expect(history.state.iconLookup).toMatchObject({ id: skills[1], first: skills[0], build, owner, target: "er:weapon:12" });
  expect(JSON.stringify(history.state)).not.toMatch(/private|狮子斩|猎犬步法|武器|#\/|https?:|thumbnail/);
  expect(storage).not.toHaveBeenCalled();
  links.mockClear();
  suggestions.mockClear();
  load.mockClear();
  const trigger = mount(api);
  await vi.waitFor(() => expect(rows()).toHaveLength(16));
  expect(rows()[12]!.href).toBe(link.href);
  expect(document.activeElement).toBe(rows()[12]);
  expect(history.state).toEqual({ p10Navigation: 7 });
  expect(suggestions).not.toHaveBeenCalled();
  expect(load.mock.calls.map(([id]) => id).sort()).toEqual(skills);
  expect(links.mock.calls.map(([, , q]) => q.kind)).toEqual(["ash_compatible", "ash_compatible"]);
  expect(document.querySelector(".icon-lookup__pair a")?.textContent).toBe(names[0]);
  expect(document.querySelector(".icon-lookup__result a")?.textContent).toBe(names[1]);
  document.querySelector("dialog")!.dispatchEvent(new Event("cancel"));
  expect(document.activeElement).toBe(trigger);
  mount(api);
  await Promise.resolve();
  expect(document.querySelector("dialog")).toBeNull();
});

it("uses the mounted entry again and restores its expanded results in one request per kind", async () => {
  const { api, links, load } = setup();
  const known = detail(skills[0]!);
  history.replaceState({ reading: { y: 42 } }, "", entryHash(known.entry.entity_id));
  mount(api, known).click();
  await vi.waitFor(() => expect(rows()).toHaveLength(4));
  button(group + " button").click();
  await vi.waitFor(() => expect(rows()).toHaveLength(16));
  leave(rows()[8]!);
  links.mockClear();
  mount(api, known);
  await vi.waitFor(() => expect(rows()).toHaveLength(16));
  expect(document.activeElement).toBe(rows()[8]);
  expect(links).toHaveBeenCalledTimes(2);
  expect(load).not.toHaveBeenCalled();
  expect(history.state).toEqual({ reading: { y: 42 } });
});

it("restores the same filtered entry on repeated Back, until the reader dismisses it", async () => {
  const { api } = setup();
  const known = detail(skills[0]!);
  const entry = entryHash(known.entry.entity_id);
  const arrive = (visit: number) => {
    history.replaceState({ p10Navigation: visit }, "", entry);
    mount(api, known);
  };
  history.replaceState({ p10Navigation: 42 }, "", entry);
  mount(api, known).click();
  await vi.waitFor(() => expect(rows()).toHaveLength(4));
  const filter = () => document.querySelector<HTMLInputElement>(".relation-filter input")!;
  filter().value = "武器1";
  filter().dispatchEvent(new InputEvent("input"));
  await vi.waitFor(() => expect(rows()[1]?.textContent).toBe("武器10"));
  leave(rows()[1]!);
  mount(api, known);
  await vi.waitFor(() => expect(document.activeElement?.textContent).toBe("武器10"));
  expect(history.state).toEqual({ p10Navigation: 42 });
  arrive(43);
  await Promise.resolve();
  expect(document.querySelector("dialog")).toBeNull();
  arrive(42);
  await vi.waitFor(() => expect(document.activeElement?.textContent).toBe("武器10"));
  expect(filter().value).toBe("武器1");
  expect(history.state).toEqual({ p10Navigation: 42 });
  document.querySelector("dialog")!.dispatchEvent(new Event("cancel"));
  arrive(43);
  arrive(42);
  await Promise.resolve();
  expect(document.querySelector("dialog")).toBeNull();
});

it("keeps filters editable after a related group fails and retries with the latest query", async () => {
  const { api, links } = setup(4, 3);
  const known = detail(skills[0]!);
  const field = () => document.querySelector<HTMLInputElement>(".relation-filter input")!;
  const category = () => document.querySelector<HTMLSelectElement>(".relation-filter select")!;
  const match = () => document.querySelector<HTMLAnchorElement>('[data-kind="ash_compatible"] li > a')!;
  const search = (q: string) => {
    field().value = q;
    field().dispatchEvent(new InputEvent("input"));
  };
  mount(api, known).click();
  await vi.waitFor(() => expect(rows()).toHaveLength(7));
  category().value = "可安装此战灰";
  category().dispatchEvent(new Event("change"));
  search("武器1");
  expect(match().textContent).toBe("武器1");
  leave(match());
  links.mockRejectedValueOnce(new Error("offline"));
  mount(api, known);
  const retry = () => button(".icon-lookup__result > [role=status] button");
  await vi.waitFor(() => expect(retry()).toBeTruthy());
  expect(document.activeElement).toBe(match());
  expect(field().value).toBe("武器1");
  search("无结果");
  expect(match()).toBeNull();
  retry().click();
  await vi.waitFor(() => expect(field()?.value).toBe("无结果"));
  expect(category().value).toBe("可安装此战灰");
  expect(document.activeElement).toBe(field());
  expect(match()).toBeNull();
  expect(document.querySelector(".relation-filter + [role=status]")?.textContent).toContain("没有匹配");
  search("");
  expect(match().textContent).toBe("武器0");
  expect(links).toHaveBeenCalledTimes(6);
});

it("revalidates material names and recipes without persisting the search, quantities or result content", async () => {
  const { api, suggestions, load } = setup();
  const materials = ["蘑菇", "火星蝶"].map((name, i) => ({
    name, id: "er:goods:" + (i + 1), dataset: owner, type: "material",
  }));
  suggestions.mockResolvedValue({ items: materials, unavailable: [] });
  load.mockImplementation(async id => {
    const d = detail(id);
    d.entry.entity_type = "material";
    d.entry.name_zh = materials.find(m => m.id === id)!.name;
    return d;
  });
  const crafts = vi.spyOn(api, "crafting").mockImplementation(async (id, q) => ({
    schema_version: "crafting-links-v1", profile: "local-full", build_id: build, entity_id: id,
    direction: q!.get("direction"), status: "ok", relationship_state: "available", total_links: 1,
    next_cursor: null, is_truncated: false, links: [{
      relation_id: id, recipe_id: "recipe", relation_type: "crafts_into", direction: "outputs",
      material_entity_id: id, source_entity_id: id, product_entity_id: "er:goods:7", target_entity_id: "er:goods:7",
      quantity: 2, output_quantity: 1, product_name_zh: "火焰壶", game_version: "1.17.1",
      source_refs: [{ source_id: "crafts", revision: "v1" }],
    }],
  }));
  mount(api).click();
  await pick(1);
  button(".icon-lookup__pair-start").click();
  await pick(1);
  leave(rows()[0]!);
  expect(JSON.stringify(history.state)).not.toMatch(/蘑菇|火星蝶|火焰壶|recipe|quantity|private|section-crafting/);
  crafts.mockClear();
  mount(api);
  await vi.waitFor(() => expect(rows()[0]?.textContent).toContain("火焰壶"));
  expect(document.querySelector(group)?.textContent).toContain("蘑菇 × 2 + 火星蝶 × 2");
  expect(document.activeElement).toBe(rows()[0]);
  expect(crafts.mock.calls.map(([, q]) => q!.get("direction"))).toEqual(["outputs", "outputs"]);
  button(".icon-lookup__pair button").click();
  expect(rows()).toHaveLength(0);
  expect(history.state.iconLookup).toBeUndefined();
});

it("rereads only the previously shown skill rows with fresh cursors and keeps the next page manual", async () => {
  const { api, links } = setup(170);
  mount(api).click();
  await pick();
  for (let n = 1; n <= 10; n++) {
    button(group + " button").click();
    await vi.waitFor(() => expect(rows()).toHaveLength(4 + 12 * n), { interval: 1 });
  }
  leave(rows()[112]!);
  expect(JSON.stringify(history.state.iconLookup)).not.toContain("cursor");
  links.mockClear();
  mount(api);
  await vi.waitFor(() => expect(document.activeElement).toBe(rows()[112]));
  expect(rows()).toHaveLength(124);
  const requests = links.mock.calls.map(([, , q]) => [q.limit, q.cursor]);
  expect(requests).toEqual([[4, undefined], [100, undefined], [24, "100"]]);
  button(group + " button").click();
  await vi.waitFor(() => expect(rows()).toHaveLength(136));
  expect(links.mock.calls.at(-1)?.[2]).toMatchObject({ cursor: "124", limit: 12 });
});

it("searches beyond the first skill page and returns to the filtered weapon without replaying a name search", async () => {
  const { api, links, suggestions } = setup(170);
  mount(api).click();
  await pick();
  const filter = () => document.querySelector<HTMLInputElement>(".relation-filter input")!;
  const heading = () => document.querySelector('[data-kind="ash_compatible"] strong')?.textContent;
  const more = () => button('[data-kind="ash_compatible"] button');
  const requests = () => links.mock.calls.map(([, , q]) => [q.kind, q.limit, q.cursor]);
  filter().value = "wuqi";
  filter().dispatchEvent(new InputEvent("input", { isComposing: true }));
  expect(links).toHaveBeenCalledTimes(2);
  expect(rows()).toHaveLength(4);
  filter().value = "武器１６";
  filter().dispatchEvent(new CompositionEvent("compositionend"));
  await vi.waitFor(() => expect(heading()).toBe("可安装此战灰 · 11"));
  expect(requests()).toEqual([
    ["built_in", 4, undefined], ["ash_compatible", 4, undefined],
    ["ash_compatible", 100, "4"], ["ash_compatible", 100, "104"],
  ]);
  expect(rows().map(row => row.textContent)).toEqual(["武器16", "武器160", "武器161", "武器162"]);
  more().click();
  expect(rows()).toHaveLength(11);
  expect(more().hidden).toBe(true);
  expect(links).toHaveBeenCalledTimes(4);
  leave(rows()[7]!);
  expect(history.state.iconLookup.target).toBe("er:weapon:166");
  expect(JSON.stringify(history.state)).not.toMatch(/private|cursor|武器166/);
  suggestions.mockClear();
  links.mockClear();
  mount(api);
  await vi.waitFor(() => expect(document.activeElement?.textContent).toBe("武器166"));
  expect(document.activeElement).toBe(rows()[7]);
  expect(filter().value).toBe("武器１６");
  expect(rows()).toHaveLength(11);
  expect(suggestions).not.toHaveBeenCalled();
  expect(requests()).toEqual([
    ["built_in", 4, undefined], ["ash_compatible", 11, undefined],
    ["ash_compatible", 100, "11"], ["ash_compatible", 100, "111"],
  ]);
});

it("cancels a pending return when closed and never appends late results", async () => {
  const { api, links, load } = setup();
  mount(api).click();
  await pick();
  leave(rows()[1]!);
  let complete!: (value: EntryDetailResponse) => void;
  load.mockImplementationOnce(() => new Promise(resolve => { complete = resolve; }));
  links.mockClear();
  const trigger = mount(api);
  await vi.waitFor(() => expect(complete).toBeDefined());
  button("dialog > .icon-lookup__header button").click();
  expect(load.mock.calls.at(-1)?.[2]?.aborted).toBe(true);
  complete(detail(skills[0]!));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(links).not.toHaveBeenCalled();
  expect(document.activeElement).toBe(trigger);
  expect(document.querySelector("dialog")).toBeNull();
  expect(history.state.iconLookup).toBeUndefined();
});

it("does not replay unselected libraries, forged IDs, stale builds or an entry lookup on the home page", async () => {
  const { api, load, links } = setup();
  mount(api).click();
  await pick();
  leave(rows()[0]!);
  const saved = history.state.iconLookup;
  load.mockClear();
  links.mockClear();
  for (const patch of [{ owner: "convergence" }, { entry: true }, { id: "bad" }, { first: saved.id },
    { first: "er:skill:1?query" }, { target: "https://example.invalid/" }, { build: "/bad" }, { size: -1 }]) {
    history.replaceState({ iconLookup: { ...saved, ...patch } }, "");
    mount(api);
    await Promise.resolve();
    expect(document.querySelector("dialog")).toBeNull();
  }
  expect(load).not.toHaveBeenCalled();
  history.replaceState({ iconLookup: saved }, "");
  load.mockResolvedValueOnce({ ...detail(saved.id), build_id: "other" });
  mount(api);
  await vi.waitFor(() => expect(button("[role=status] button")).toBeTruthy());
  expect(links).not.toHaveBeenCalled();
  expect(rows()).toHaveLength(0);
  expect(history.state.iconLookup).toBeUndefined();
});

it("keeps the last provider page across two visits without replaying cursors or modifying the shared client", async () => {
  const { api } = setup();
  const known = detail("er:npc:904660310");
  Object.assign(known.entry, { entity_type: "creature", name_zh: "魔像守卫" });
  const provider = { ...book, capabilities: { detail: true, provided_items: true } };
  const read = vi.spyOn(api, "providedItems").mockImplementation(async (id, version, query) => {
    const start = Number(query.cursor ?? 0);
    const end = Math.min(start + query.limit, 10);
    return {
      entity_id: id, dataset_id: owner, build_id: version, availability: "available",
      total: 10, record_total: 10, methods: { enemy_drop: 10 }, next_cursor: end < 10 ? String(end) : null,
      items: Array.from({ length: end - start }, (_, i) => ({
        entity_id: "er:goods:" + (start + i), entity_type: "material", name: "物品" + i, name_en: null,
        acquisitions: [{
          acquisition_id: "lot:" + (start + i), source_member_id: id, member_id: "er:goods:" + (start + i),
          location: null, location_zh: null, has_conditions: false, method: "enemy_drop",
        }],
      })),
    };
  });
  mount(api, known, provider).click();
  for (const count of [4, 8]) {
    await vi.waitFor(() => expect(rows()).toHaveLength(count));
    button(group + " button").click();
  }
  await vi.waitFor(() => expect(rows()).toHaveLength(10));
  for (const index of [8, 6]) {
    leave(rows()[index]!);
    read.mockClear();
    mount(api, known, provider);
    await vi.waitFor(() => expect(rows()).toHaveLength(10));
    expect(document.activeElement).toBe(rows()[index]);
    expect(api.providedItems).toBe(read);
    expect(read.mock.calls.map(([, , q]) => q)).toEqual([{ limit: 10, cursor: undefined }]);
  }
});

it("never persists a confirmed screenshot lookup", async () => {
  const { api } = setup();
  const lookup = createIconLookup({ root: api, ids: [owner], choices: [book], client: () => api, href: (_, id) => entryHash(id) });
  document.body.append(lookup.panel);
  lookup.choose({ owner, id: skills[0]!, type: "skill", name: names[0]!, build }, lookup.panel);
  await vi.waitFor(() => expect(rows()).toHaveLength(4));
  leave(rows()[0]!);
  expect(history.state).toEqual({ p10Navigation: 7 });
  lookup.dispose();
});
