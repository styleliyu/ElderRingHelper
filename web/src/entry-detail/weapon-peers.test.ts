import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { DatasetChoice, DetailStat, EntryDetailResponse } from "../api/types";
import { rememberReading } from "../entry-reading";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { weaponPeers } from "./weapon-peers";

const base: DatasetChoice = { id: "eldenring", label: "游戏原版", available: true, version: "1.17.1" };
const source = { id: "er:weapon:9060000", name: "名刀月隐", name_en: "Moonveil", type: "weapon" };
const other = { id: "er:weapon:9040000", name: "尸山血海", name_en: "Rivers of Blood", type: "weapon" };
const regular = { id: "er:weapon:9000000", name: "打刀", name_en: "Uchigatana", type: "weapon" };
const catalogRow = (item = source, type = "13") => ({
  build_id: "b", items: [item], total: 1, facets: { weapon_types: [{ value: type, count: 1 }] },
});
const rows = (items: (typeof source)[], total = items.length, offset = 0) => ({ items, total, offset, build_id: "b" });
function detail(item = source, level = 0, cap = 10, affinity = "standard", updates: Partial<DetailStat> = {}): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1", status: "found", profile: "local-full", data_version: "data", build_id: "b",
    entry: { entity_id: item.id, name_zh: item.name, name_en: item.name_en, entity_type: item.type, detail_kind: item.type,
      subcategory: item.type, aliases: [], is_dlc: false, availability: "available" },
    links: { self: "", legacy_entity: "" },
    sections: [{
      kind: "weapon", availability: "available", context: {}, source_refs: [],
      data: { available_upgrade_levels: Array.from({ length: cap + 1 }, (_, i) => i),
        available_affinities: [affinity], stats: [{ affinity, upgrade_level: level, context: "shared", weight: 5,
          projection_version: "p", game_version: "1.17.1", attack_power: { physical: 125.9, holy: 0, magic: null },
          source_refs: [{ source_id: "game", revision: "r" }], ...updates }] },
    }],
  };
}
function mount(current = detail(), book = base, params = "") {
  const catalog = vi.fn().mockResolvedValueOnce(catalogRow()).mockResolvedValueOnce(rows([source, other, regular]));
  const entryDetail = vi.fn().mockResolvedValue(detail(other));
  const api = { datasetId: book.id, catalog, entryDetail };
  const controller = new AbortController();
  const query = new URLSearchParams(params);
  const panel = weaponPeers({ api: api as unknown as ApiClient, detail: current, book, query, signal: controller.signal,
    selected: [book.id, "convergence"] }) as HTMLDetailsElement;
  if (panel) document.body.append(panel);
  const open = async () => {
    panel.open = true;
    await vi.waitFor(() => expect(panel.querySelector(".weapon-peers__item")).toBeTruthy());
  };
  return { panel, open, catalog, entryDetail, query, api, controller };
}
const find = <T extends HTMLElement = HTMLButtonElement>(selector: string) => document.querySelector<T>(selector)!;
const item = ".weapon-peers__item";
const pick = ".weapon-peers__item > button";
const compare = ".weapon-peers__compare";
const href = () => new URL(find<HTMLAnchorElement>(compare).href);
const slots = () => new URLSearchParams(href().hash.split("?")[1]);
afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

it("looks up a weapon type only on expansion and loads no peer details until selected", async () => {
  const { catalog, entryDetail, open } = mount();
  expect(catalog).not.toHaveBeenCalled();
  await open();
  expect(catalog.mock.calls[0]![0]).toEqual({ exact_names: [source.name, source.name_en], types: ["weapon"], scope: "all", limit: 100 });
  expect(catalog.mock.calls[1]![0]).toMatchObject({ types: ["weapon"], weapon_types: ["13"], offset: 0 });
  expect(find("summary").textContent).toContain("刀");
  expect(document.querySelectorAll(item)).toHaveLength(2);
  expect(find(".weapon-peers__list").textContent).not.toContain(source.name);
  const url = new URL(find<HTMLAnchorElement>(".weapon-peers__read").href);
  expect(url.searchParams.get("datasets")).toBe("eldenring,convergence");
  expect(url.hash).toBe("#/entry/er%3Aweapon%3A9040000");
  expect(entryDetail).not.toHaveBeenCalled();
});

it.each(["article", "settings", "interrupted", "changed library"])("finds a returning peer across verified pages (%s)", async mode => {
  const address = location.href;
  const state = history.state;
  history.replaceState({}, "", "/ui/" + entryHash(source.id));
  const first = mount();
  const reading = () => rememberReading(document.body, base.id, detail(), history, location);
  let position = reading();
  const selector = mode === "article" ? ".weapon-peers__read" : ".weapon-peers__links .text-link";
  try {
    await first.open();
    if (mode !== "article") find(pick).click();
    await vi.waitFor(() => expect(find(selector)).toBeTruthy());
    find(selector).focus();
    position.save();
    position.dispose();
    first.controller.abort();
    first.panel.remove();

    setLocale("en", false);
    position = reading();
    const next = mount();
    next.catalog.mockReset().mockResolvedValueOnce(catalogRow()).mockImplementationOnce(async () => {
      if (mode === "interrupted") window.dispatchEvent(new Event("wheel"));
      if (mode === "changed library") history.replaceState({}, "", "/ui/?dataset=convergence" + entryHash(source.id));
      return rows([source, { ...regular, name_en: other.name_en }], 4);
    }).mockResolvedValueOnce(rows([other], 4, 2));
    await vi.waitFor(() => expect(find(item)).toBeTruthy());
    expect(next.panel.open).toBe(true);
    if (mode === "interrupted" || mode === "changed library") {
      expect(document.activeElement).toBe(document.body);
      expect(next.catalog).toHaveBeenCalledTimes(2);
    } else {
      await vi.waitFor(() => expect(document.activeElement).toBe(next.panel.querySelector(".weapon-peers__item:last-child " + selector)));
      expect(next.catalog).toHaveBeenCalledTimes(3);
      expect(next.catalog.mock.calls[2]![0]).toMatchObject({ offset: 2, sort: "name_en_asc" });
      expect(find(".weapon-peers__footer button")).toBeTruthy();
    }
    expect(next.entryDetail).toHaveBeenCalledTimes(mode === "settings" ? 1 : 0);
    next.controller.abort();
  } finally {
    position.dispose();
    history.replaceState(state, "", address);
  }
});

it("includes only the verified current class when one name belongs to several weapon types", async () => {
  const { open, catalog } = mount();
  const otherName = { ...other, name: source.name };
  catalog.mockReset()
    .mockResolvedValueOnce({ ...rows([otherName, source]), facets: { weapon_types: [{ value: "13", count: 1 }, { value: "3", count: 1 }] } })
    .mockResolvedValueOnce(rows([source])).mockResolvedValueOnce(rows([otherName])).mockResolvedValueOnce(rows([source, regular]));
  await open();
  expect(catalog.mock.calls[1]![0].exact_names).toContain(source.name);
  expect(catalog.mock.calls[2]![0].weapon_types).toEqual(["3"]);
  expect(catalog.mock.calls[3]![0].weapon_types).toEqual(["13"]);
  expect(find(item).textContent).toContain("打刀");
});

it("ignores a namesake's hint and uses a confirmed hint from the current article", async () => {
  const current = detail();
  current.same_name_configurations = [
    { entity_id: other.id, name: source.name, hint: { weapon_type: 3 } },
    { entity_id: source.id, name: source.name, hint: { weapon_type: 13 } },
  ];
  const { open, catalog } = mount(current);
  catalog.mockReset().mockResolvedValueOnce(rows([other, source]));
  await open();
  expect(catalog).toHaveBeenCalledOnce();
  expect(catalog.mock.calls[0]![0].weapon_types).toEqual(["13"]);
});

it("uses the same integer attack in the same-level preview as the main article", async () => {
  const { open, entryDetail } = mount();
  entryDetail.mockResolvedValue(detail(other, 0, 10, "standard", { attack_power: { physical: 100 * 1.13 } }));
  await open();
  find(pick).click();
  await vi.waitFor(() => expect(find(compare)).toBeTruthy());
  expect(find("table").textContent).toContain("物理125113");
});

it("keeps both selected libraries, current context and proven settings in links while distinguishing zero from missing", async () => {
  setLocale("en", false);
  const { open, entryDetail } = mount(detail(source, 5), base, "context=pvp&upgrade=5&affinity=standard");
  entryDetail.mockResolvedValue(detail(other, 5, 10, "standard", { weight: 0, attack_power: { physical: 101.9, magic: 0 } }));
  await open();
  find(pick).click();
  await vi.waitFor(() => expect(find(compare)).toBeTruthy());
  expect(entryDetail).toHaveBeenCalledOnce();
  const [id, request] = entryDetail.mock.calls[0]!;
  expect(id).toBe(other.id);
  expect(Object.fromEntries(request)).toEqual({ include: "weapon", context: "pvp", upgrade_level: "5", affinity: "standard" });
  expect(find("table").textContent).toContain("125");
  expect(find("table").textContent).not.toContain("125.9");
  expect(find("table").textContent).toContain("Unknown");
  expect(find("table").textContent).toContain("0");
  expect(href().searchParams.get("datasets")).toBe("eldenring,convergence");
  expect(href().searchParams.get("lang")).toBe("en");
  expect(slots().get("l")).toBe(source.id);
  expect(slots().get("r")).toBe(other.id);
  for (const prefix of ["l", "r"]) {
    expect(slots().get(prefix + "_context")).toBe("pvp");
    expect(slots().get(prefix + "_upgrade")).toBe("5");
    expect(slots().get(prefix + "_affinity")).toBe("standard");
  }
  expect(find<HTMLAnchorElement>(".weapon-peers__links a").href).toContain("context=pvp&upgrade=5&affinity=standard");
});

it.each(["cap", "level", "affinity", "evidence", "projection", "absent"])(
  "never sets the right configuration or shows a stat table on a %s mismatch", async kind => {
    const { open, entryDetail } = mount(detail(source, 5));
    const target = detail(other, kind === "level" ? 0 : 5, kind === "cap" ? 25 : 10, kind === "affinity" ? "cold" : "standard",
      kind === "evidence" ? { source_refs: [] } : kind === "projection" ? { projection_version: "different" } : {});
    if (kind === "absent") target.sections = [];
    entryDetail.mockResolvedValue(target);
    await open();
    find(pick).click();
    await vi.waitFor(() => expect(find(compare)).toBeTruthy());
    expect(find(compare).textContent).toContain("分别选档");
    expect(find("table")).toBeNull();
    expect(slots().get("l_upgrade")).toBe("5");
    expect(slots().has("r_upgrade")).toBe(false);
    expect(slots().has("r_affinity")).toBe(false);
    expect(slots().has("r_context")).toBe(false);
    if (kind === "cap") expect(find(".weapon-peers__selection").textContent).toContain("+10 / +25");
  },
);

it("invalidates stale choices on a matrix change and rechecks both current and peer details on demand", async () => {
  const { open, entryDetail, query, panel } = mount();
  await open();
  find(pick).click();
  await vi.waitFor(() => expect(find(compare)).toBeTruthy());
  query.set("upgrade", "3");
  query.set("affinity", "cold");
  panel.dispatchEvent(new Event("weapon-configuration"));
  expect(find(compare)).toBeNull();
  expect(find(".weapon-peers__intro").textContent).toContain("+3");
  expect(entryDetail).toHaveBeenCalledOnce();
  entryDetail.mockResolvedValueOnce(detail(source, 3, 10, "cold")).mockResolvedValueOnce(detail(other, 3, 10, "cold"));
  find(pick).click();
  await vi.waitFor(() => expect(find(compare)).toBeTruthy());
  expect(entryDetail.mock.calls.slice(1).map(call => call[0])).toEqual([source.id, other.id]);
  expect(slots().get("r_affinity")).toBe("cold");
  expect(slots().get("r_upgrade")).toBe("3");
});

it("does not read the old target after a new choice or an aborted page", async () => {
  const { open, entryDetail, controller } = mount();
  entryDetail.mockImplementation(() => new Promise(() => {}));
  await open();
  const buttons = document.querySelectorAll<HTMLButtonElement>(pick);
  buttons[0]!.click();
  buttons[1]!.click();
  expect(entryDetail.mock.calls[0]![2].aborted).toBe(true);
  expect(entryDetail.mock.calls[1]![2].aborted).toBe(false);
  controller.abort();
  expect(entryDetail.mock.calls[1]![2].aborted).toBe(true);
  expect(find(compare)).toBeNull();
});

it("rejects changed or duplicate catalog pages and permits retry without deleting earlier candidates", async () => {
  const { catalog, open } = mount();
  catalog.mockReset().mockResolvedValueOnce(catalogRow()).mockResolvedValueOnce(rows([source, other], 3))
    .mockResolvedValueOnce({ ...rows([regular], 3, 2), build_id: "new" })
    .mockResolvedValueOnce(rows([other], 3, 2)).mockResolvedValueOnce(rows([regular], 3, 2));
  await open();
  const more = ".weapon-peers__footer button";
  for (let index = 0; index < 2; index++) {
    find(more).click();
    await vi.waitFor(() => expect(find(more)?.textContent).toBe("重试"));
    expect(document.querySelectorAll(item)).toHaveLength(1);
  }
  find(more).click();
  await vi.waitFor(() => expect(document.querySelectorAll(item)).toHaveLength(2));
  expect(catalog.mock.calls.at(-1)![0].offset).toBe(2);
});

it("rejects mismatched target builds before enabling a comparison, then retries just the failed selection", async () => {
  const { entryDetail, catalog, open } = mount();
  entryDetail.mockResolvedValueOnce({ ...detail(other), build_id: "new" });
  await open();
  find(pick).click();
  await vi.waitFor(() => expect(find(".weapon-peers__selection button")).toBeTruthy());
  expect(find(compare)).toBeNull();
  find(".weapon-peers__selection button").click();
  await vi.waitFor(() => expect(find(compare)).toBeTruthy());
  expect(catalog).toHaveBeenCalledTimes(2);
  expect(entryDetail).toHaveBeenCalledTimes(2);
});

it("does not accept a typed page whose facet count shows an ignored filter", async () => {
  const { panel, catalog } = mount();
  catalog.mockReset().mockResolvedValueOnce(catalogRow()).mockResolvedValueOnce({
    ...rows([source, other]), facets: { weapon_types: [{ value: "13", count: 1 }, { value: "7", count: 1 }] },
  });
  panel.open = true;
  await vi.waitFor(() => expect(find(".weapon-peers__footer").textContent).toContain("未能核对"));
  expect(find(item)).toBeNull();
});

it("never assigns a type from an exact-name result that does not contain the current identity", async () => {
  const { panel, catalog } = mount();
  catalog.mockReset().mockResolvedValueOnce(catalogRow({ ...source, id: other.id }));
  panel.open = true;
  await vi.waitFor(() => expect(find(".weapon-peers__footer").textContent).toContain("未能从当前版本确认"));
  expect(catalog).toHaveBeenCalledOnce();
  expect(find(item)).toBeNull();
});

it("compares guide articles as notes without inferring levels from their names", async () => {
  const guide: DatasetChoice = { id: "onimusha-guide", label: "鬼武者", available: true, scope: "excerpt",
    mod_collection: { items: 7, illustrated: 7, with_facts: 7 } };
  const a = { ...source, id: "er:weapon:onimusha-guide-buraitou", name: "舞雷刀" };
  const b = { ...other, id: "er:weapon:onimusha-guide-buraitou-2", name: "舞雷刀二阶" };
  const current = detail(a);
  current.sections = [];
  const { open, catalog, entryDetail } = mount(current, guide, "upgrade=5");
  catalog.mockReset().mockResolvedValueOnce(catalogRow(a)).mockResolvedValueOnce(rows([a, b]));
  await open();
  find(pick).click();
  await vi.waitFor(() => expect(find(compare)).toBeTruthy());
  expect(slots().has("l_upgrade")).toBe(false);
  expect(slots().has("r_upgrade")).toBe(false);
  expect(slots().get("r_ds")).toBe(guide.id);
  expect(href().searchParams.get("dataset")).toBe(guide.id);
  expect(entryDetail).not.toHaveBeenCalled();
});

it("uses the shield catalog for shields and omits unrelated or unavailable entries", async () => {
  expect(mount(detail({ ...source, type: "spell" })).panel).toBeUndefined();
  expect(mount(detail(), { ...base, available: false }).panel).toBeUndefined();
  const current = { ...source, type: "shield" };
  const { catalog, open } = mount(detail(current));
  catalog.mockReset().mockResolvedValueOnce(catalogRow(current, "65")).mockResolvedValueOnce(rows([current, { ...other, type: "shield" }]));
  await open();
  expect(catalog.mock.calls[1]![0]).toMatchObject({ types: ["shield"], weapon_types: ["65"] });
  expect(find("summary").textContent).toContain("小盾");
});
