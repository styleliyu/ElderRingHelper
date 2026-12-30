import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { DatasetChoice, DetailSection, EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { addNameLookup } from "./name-lookup";
import { readTogether } from "./world-reading-view";

const base: DatasetChoice = { id: "eldenring", label: "原版", label_en: "Base game", version: "1.17.1", available: true };
const mod: DatasetChoice = { id: "convergence", label: "法魂", label_en: "Convergence", version: "3.0.2", available: true };
const guide: DatasetChoice = { id: "onimusha-guide", label: "鬼武者", label_en: "Onimusha",
  version: "10-guide-2026-12-26.5", scope: "excerpt", available: true,
  mod_collection: { items: 1, illustrated: 0, with_facts: 1 } };
const id = "er:weapon:9060000";
const guideId = "er:weapon:onimusha-guide-buraitou";
const same = { id, name: "名刀月隐", name_en: "Moonveil", type: "weapon" };
const section = (kind: string, data: Record<string, unknown>): DetailSection =>
  ({ kind, data, availability: "available", source_refs: [], context: {} });
function article(dataset: DatasetChoice, entity = id, name = same.name, en = same.name_en): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1", status: "found", profile: "local-full", build_id: dataset.id + "-build",
    entry: { entity_id: entity, entity_type: "weapon", name_zh: name, name_en: en,
      availability: "available", subcategory: "weapon", detail_kind: "weapon", is_dlc: false, aliases: [],
      description: name + "的正文" },
    sections: [section("overview", {})], links: { self: "", legacy_entity: "" },
  };
}
function pair() {
  const source = article(base);
  const target = article(guide, guideId, "雷斩刀", "Buraitou");
  source.replacements = [{ dataset: guide.id, entity_id: guideId, name: "雷斩刀", name_en: "Buraitou",
    version: guide.version!, direction: "replaced_by" }];
  target.replacements = [{ dataset: base.id, entity_id: id, name: same.name, name_en: same.name_en,
    version: guide.version!, direction: "replaces" }];
  const fact = (label_zh: string, label_en: string, value_zh: string, value_en: string) =>
    ({ label_zh, label_en, value_zh, value_en });
  target.entry.description = "检索拼接词不展示";
  target.mod_item = { summary_zh: "雷属性攻击", summary_en: "Lightning attacks", sources: [],
    facts: [
      fact("武器类型", "Weapon type", "刀", "Katana"),
      fact("获取方式", "Acquisition", "击败守卫", "Defeat the guard"),
      fact("战技", "Skill", "引雷", "Thunder"),
      fact("整包改动", "Changes", "可强化", "Upgradable"),
      fact("装备要求", "Requirements", "灵巧 12", "Dexterity 12"),
      fact("整包改动", "Changes", "内部 local.sqlite3", "internal local.sqlite3"),
    ] };
  return { source, target };
}

const find = <T extends HTMLElement = HTMLButtonElement>(selector: string) => document.querySelector<T>(selector)!;
const read = ".world-reading__open";
const suggestion = ".world-reading__suggestions " + read;
const namesake = ".same-name-lookup__group " + read;
const manual = ".world-reading__manual " + read;
const back = ".world-reading__bar button";
const relation = () => find(".world-reading__bar [role=status]").textContent;
const fullText = () => find(".world-reading").textContent ?? "";
function mount(source = article(base), current = base, targets = [mod], selected = [current.id]) {
  const catalog = vi.fn().mockResolvedValue({ items: [], total: 0 });
  const targetDetail = vi.fn().mockResolvedValue(article(targets[0]!));
  const sourceDetail = vi.fn();
  const datasetComparisons = vi.fn();
  const forDataset = vi.fn((datasetId: string) => ({ datasetId, catalog, entryDetail: targetDetail }));
  const api = { datasetId: current.id, forDataset, entryDetail: sourceDetail, datasetComparisons };
  const root = document.createElement("div");
  document.body.append(root);
  const scope = new AbortController();
  const query = new URLSearchParams();
  addNameLookup(root, source.entry, api as unknown as ApiClient, [current, ...targets], selected, scope.signal,
    () => ({ detail: source, query: new URLSearchParams(query) }));
  const open = () => find(".same-name-trigger").click();
  const exact = () => catalog.mockResolvedValue({ items: [same], total: 1, build_id: mod.id + "-build" });
  return { scope, query, api, open, exact, catalog, targetDetail, sourceDetail, datasetComparisons };
}

afterEach(() => {
  vi.useRealTimers();
  find("dialog .same-name-lookup__heading button")?.click();
  document.body.replaceChildren();
  setLocale("zh", false);
});

it("opens a verified replacement without changing the article, then restores the picker and focus", async () => {
  const { source, target } = pair();
  const { open, targetDetail, api } = mount(source, base, [guide]);
  targetDetail.mockResolvedValue(target);
  open();
  expect(targetDetail).not.toHaveBeenCalled();
  expect(find(suggestion).closest(".world-reading__suggestion")?.textContent).toContain("由此词条替换");
  const trigger = find(suggestion);
  trigger.click();
  expect(relation()).toBe("");
  await vi.waitFor(() => expect(find(".world-reading table")).toBeTruthy());
  expect(relation()).toBe("右侧替换左侧");
  expect(api.datasetId).toBe(base.id);
  expect(targetDetail).toHaveBeenCalledWith(guideId, new URLSearchParams(), expect.any(AbortSignal));
  const text = fullText();
  expect(text).toContain("图鉴未标明默认槽位");
  for (const value of ["名刀月隐的正文", "雷属性攻击", "击败守卫", "引雷", "可强化", "灵巧 12"]) expect(text).toContain(value);
  expect(text).not.toMatch(/拼接词|sqlite3|onimusha-guide-build/);
  const targetLink = new URL(find<HTMLAnchorElement>("thead th:last-child a").href);
  expect(find("thead th:last-child small").textContent).toBe("鬼武者 · v10");
  expect(find("thead").outerHTML).not.toContain("2026-12-26");
  expect(find("tbody tr:first-child td:last-child").textContent).toBe("武器 · 刀");
  expect(targetLink.searchParams.get("dataset")).toBe(guide.id);
  expect(targetLink.searchParams.get("datasets")).toBe(base.id + "," + guide.id);
  find(back).click();
  expect(document.activeElement).toBe(trigger);
  expect(find(".world-reading")).toBeNull();
});

it("finds the right reverse link among several replacements and keeps both selected libraries in English", async () => {
  setLocale("en", false);
  const { source, target } = pair();
  source.replacements!.unshift({ ...source.replacements![0]!, entity_id: "er:weapon:onimusha-guide-other" });
  const { open, targetDetail } = mount(target, guide, [base], [guide.id, base.id]);
  targetDetail.mockResolvedValue(source);
  open();
  find(suggestion).click();
  await vi.waitFor(() => expect(fullText()).toContain("Defeat the guard"));
  expect(relation()).toBe("Left replaces right");
  expect(fullText()).toContain("Upgradable");
  expect(fullText()).not.toContain("雷属性攻击");
  const href = new URL(find<HTMLAnchorElement>("thead th:last-child a").href);
  expect(href.searchParams.get("lang")).toBe("en");
  expect(href.searchParams.get("datasets")).toBe(guide.id + "," + base.id);
  expect(href.searchParams.get("dataset")).toBe(base.id);
  find(".world-reading__bar button[aria-pressed]").click();
  expect(relation()).toBe("Right replaces left");
  const swapped = new URL(find<HTMLAnchorElement>("thead th:last-child a").href);
  expect(swapped.searchParams.get("dataset")).toBe(guide.id);
  expect(swapped.searchParams.get("datasets")).toBe(guide.id + "," + base.id);
  expect(targetDetail).toHaveBeenCalledOnce();
});

it.each(["withdrawn", "revision", "other entry", "reversed", "conflicting", "restricted"])(
  "withholds a replacement and rechecks it on retry when destination evidence changes (%s)", async change => {
    const { source, target } = pair();
    const link = target.replacements![0]!;
    const stale = structuredClone(target);
    const revision = { ...link, version: "10-guide-2026-12-26.6" };
    if (change === "withdrawn") delete stale.replacements;
    if (change === "revision") stale.replacements = [revision];
    if (change === "other entry") stale.replacements = [{ ...link, entity_id: "er:weapon:1" }];
    if (change === "reversed") stale.replacements = [{ ...link, direction: "replaced_by" }];
    if (change === "conflicting") stale.replacements = [link, revision];
    if (change === "restricted") stale.entry.availability = "restricted_by_profile";
    const { open, targetDetail, api } = mount(source, base, [guide]);
    targetDetail.mockResolvedValueOnce(stale).mockResolvedValue(target);
    open();
    const trigger = find(suggestion);
    trigger.click();
    await vi.waitFor(() => expect(find(".world-reading button, .world-reading table")).toBeTruthy());
    expect(find(".world-reading table")).toBeNull();
    expect(relation()).toBe("");
    expect(fullText()).toContain("未能核对替换关系");
    expect(api.datasetId).toBe(base.id);
    find(".world-reading button").click();
    await vi.waitFor(() => expect(fullText()).toContain("雷属性攻击"));
    expect(relation()).toBe("右侧替换左侧");
    expect(targetDetail).toHaveBeenCalledTimes(2);
    find(back).click();
    expect(document.activeElement).toBe(trigger);
  },
);

it("rejects a different guide replacement on the base entry but still allows a manual pick", async () => {
  const { source, target } = pair();
  const link = source.replacements![0]!;
  source.replacements = [{ ...link, entity_id: "er:weapon:onimusha-guide-other" }];
  const { open, targetDetail, catalog, api } = mount(target, guide, [base]);
  targetDetail.mockResolvedValue(source);
  open();
  find(suggestion).click();
  await vi.waitFor(() => expect(find(".world-reading button, .world-reading table")).toBeTruthy());
  expect(find(".world-reading table")).toBeNull();
  expect(find(".world-reading__bar").textContent).not.toContain("替换此原版词条");
  find(back).click();
  catalog.mockResolvedValue({ items: [same], total: 1, build_id: source.build_id });
  find<HTMLInputElement>(".world-reading__search input").value = same.name;
  find(".world-reading__search button").click();
  await vi.waitFor(() => expect(find(manual)).toBeTruthy());
  find(manual).click();
  await vi.waitFor(() => expect(find(".world-reading table")).toBeTruthy());
  expect(find(".world-reading__bar").textContent).toContain("手选并读 · 未确认对应关系");
  expect(api.datasetId).toBe(guide.id);
});

it("rejects a replacement withdrawn from the source when refetching the selected upgrade", async () => {
  const { source, target } = pair();
  const weapon = (upgrade_level: number) => section("weapon", { stats: [{ upgrade_level }] });
  source.sections.push(weapon(0));
  const { open, query, targetDetail, sourceDetail } = mount(source, base, [guide]);
  query.set("upgrade", "4");
  sourceDetail.mockResolvedValue({ ...source, sections: [weapon(4)], replacements: [] });
  targetDetail.mockResolvedValue(target);
  open();
  find(suggestion).click();
  await vi.waitFor(() => expect(find(".world-reading button, .world-reading table")).toBeTruthy());
  expect(sourceDetail).toHaveBeenCalledOnce();
  expect(find(".world-reading table")).toBeNull();
  expect(fullText()).toContain("未能核对替换关系");
});

it("marks a name-only match before opening and distinguishes undisclosed fields from missing ones", async () => {
  const limited = { ...guide, capabilities: { catalog_names_only: true } };
  const { open, catalog, targetDetail } = mount(pair().source, base, [limited]);
  const target = article(limited, guideId);
  target.mod_item = pair().target.mod_item;
  catalog.mockResolvedValue({ items: [{ ...same, id: guideId }], total: 1, build_id: target.build_id });
  targetDetail.mockResolvedValue(target);
  open();
  await vi.waitFor(() => expect(find(namesake)).toBeTruthy());
  expect(find(suggestion)).toBeNull();
  expect(find(namesake).getAttribute("aria-label")).toContain("仅名称与分类");
  expect(find(".world-reading__search input").getAttribute("aria-label")).toBe("输入中文名或英文名");
  find(namesake).click();
  await vi.waitFor(() => expect(find(".world-reading table")).toBeTruthy());
  expect(find("thead th:last-child").textContent).toContain("仅名称与分类");
  expect(find("thead th:last-child a").title).toBe("打开目录条目");
  expect(find("thead th:nth-child(2) a").title).toBe("打开词条");
  expect(fullText()).toContain("名刀月隐的正文");
  expect(fullText()).toContain("未公开");
  expect(fullText()).not.toMatch(/未收录|雷属性攻击|击败守卫|并排对比/);
  expect(find("tbody tr:first-child td:last-child").textContent).toBe("武器");
});

it("respects a name-only source when manually choosing a full guide in English", async () => {
  setLocale("en", false);
  const limited: DatasetChoice = { ...guide, id: "golden-age-guide", label_en: "Golden Age",
    capabilities: { catalog_names_only: true }, mod_collection: undefined };
  const { open, catalog, targetDetail } = mount(article(limited), limited, [
    { ...limited, id: "erte-guide" }, guide,
  ]);
  const { target } = pair();
  targetDetail.mockResolvedValue(target);
  open();
  const select = find<HTMLSelectElement>(".world-reading__search select");
  const input = find<HTMLInputElement>(".world-reading__search input");
  expect(input.placeholder).toBe("Chinese or English name");
  select.value = guide.id;
  select.dispatchEvent(new Event("change"));
  expect(input.placeholder).toContain("alias");
  input.value = "Buraitou";
  catalog.mockResolvedValueOnce({ items: [{ ...same, id: guideId, name_en: input.value }], total: 1, build_id: target.build_id });
  find(".world-reading__search button").click();
  await vi.waitFor(() => expect(find(manual)).toBeTruthy());
  find(manual).click();
  await vi.waitFor(() => expect(fullText()).toContain("Defeat the guard"));
  expect(find("thead th:nth-child(2)").textContent).toContain("Names & categories only");
  expect(find("thead th:nth-child(2) a").title).toBe("Open catalog entry");
  expect(find("thead th:last-child a").title).toBe("Open entry");
  expect(fullText()).toContain("Not public");
  expect(fullText()).not.toMatch(/Not recorded|Compare|正文/);
});

it("does not offer a replacement for a stale edition, unavailable library or a library outside the selection", () => {
  const { source } = pair();
  const { open, api } = mount(source, base, [{ ...guide, version: "11" }, mod, { ...base, id: "offline", available: false }],
    [base.id, guide.id, "offline"]);
  open();
  expect(find(suggestion)).toBeNull();
  expect([...document.querySelectorAll("select option")].map(item => item.getAttribute("value"))).toEqual([guide.id]);
  expect(api.forDataset).toHaveBeenCalledExactlyOnceWith(guide.id);
});

it("rechecks a live weapon selection and carries only that side's configuration through both links", async () => {
  const source = article(base);
  const weapon = (level: number) => section("weapon", { available_upgrade_levels: [0, 10, 25],
    stats: [{ upgrade_level: level, affinity: "heavy", context: "shared", weight: 0 }] });
  source.sections.push(weapon(0));
  const { open, exact, query, sourceDetail, targetDetail } = mount(source);
  query.set("upgrade", "10");
  query.set("affinity", "heavy");
  query.set("context", "pvp");
  sourceDetail.mockResolvedValue({ ...source, sections: [source.sections[0], weapon(10)] });
  exact();
  open();
  await vi.waitFor(() => expect(find(namesake)).toBeTruthy());
  expect(find<HTMLAnchorElement>(".same-name-lookup__match a.button").href).toContain("l_upgrade=10");
  find(namesake).click();
  await vi.waitFor(() => expect(fullText()).toContain("+10"));
  expect(fullText()).toContain("重量 · 0");
  expect(find(".world-reading__bar").textContent).toContain("同名并读");
  expect(sourceDetail.mock.calls[0]![1].get("upgrade_level")).toBe("10");
  expect(targetDetail.mock.calls[0]![1].size).toBe(0);
  const original = find<HTMLAnchorElement>("thead th:nth-child(2) a").href;
  expect(original).toContain("context=pvp&upgrade=10&affinity=heavy");
  expect(find<HTMLAnchorElement>("thead th:last-child a").href).not.toContain("upgrade");
  const href = find<HTMLAnchorElement>(".world-reading__footer a").href;
  expect(href).toContain("l_context=pvp");
  expect(href).toContain("l_affinity=heavy");
  expect(href).not.toMatch(/r_(?:upgrade|context|affinity)/);
});

it("withholds mismatched current stats, and allows retry without discarding the source article", async () => {
  const source = article(base);
  source.sections.push(section("weapon", { stats: [{ upgrade_level: 0 }] }));
  const { open, exact, query, sourceDetail } = mount(source);
  query.set("upgrade", "3");
  sourceDetail.mockResolvedValueOnce(source).mockResolvedValueOnce({ ...source,
    sections: [section("weapon", { stats: [{ upgrade_level: 3 }] })] });
  exact();
  open();
  await vi.waitFor(() => expect(find(namesake)).toBeTruthy());
  find(namesake).click();
  await vi.waitFor(() => expect(fullText()).toContain("未能核对"));
  expect(find(".world-reading table")).toBeNull();
  find(".world-reading button").click();
  await vi.waitFor(() => expect(fullText()).toContain("+3"));
});

it("links only the confirmed default skill and shows public acquisition and recorded differences for the exact pair", async () => {
  const source = article(base);
  const target = article(mod);
  const skill = { entity_id: "er:skill:7", name_zh: "隙间月影", slot_role: "default_active", is_default: true, resolution_status: "resolved" };
  source.sections.push(
    section("skill", { records: [{ ...skill, name_zh: "可装候选", slot_role: "compatible_candidate" }, skill] }),
    section("acquisition", { records: [{ acquisition_type: "boss_reward", region_zh: "盖利德", location_zh: "坑道" }] }),
  );
  target.sections.push(
    section("skill", { records: [{ ...skill, name_zh: "错误战技", is_default: false }] }),
    section("dataset_diff", { dataset_id: mod.id, paired_dataset_id: base.id, paired_entity_id: id, status: "modified",
      diff_items: [{ field: "weight", vanilla_value: 4, mod_value: 5, delta: "+1" }] }),
  );
  const { open, exact, targetDetail } = mount(source);
  targetDetail.mockResolvedValue(target);
  exact();
  open();
  await vi.waitFor(() => expect(find(namesake)).toBeTruthy());
  find(namesake).click();
  await vi.waitFor(() => expect(fullText()).toContain("自带 · 隙间月影"));
  expect(fullText()).toContain("盖利德");
  expect(fullText()).toContain("坑道");
  expect(fullText()).not.toMatch(/错误战技|可装候选|\+1/);
  expect(find(".world-reading__recorded").textContent).toContain("4 → 5");
  expect(find<HTMLAnchorElement>("tbody a").href).toContain("er%3Askill%3A7");
});

function acquisitionCells(left: object[], right: object[]) {
  const side = (choice: DatasetChoice, records: object[]) => {
    const detail = article(choice);
    detail.sections.push(section("acquisition", { records }));
    return { choice, detail };
  };
  const view = readTogether(side(base, left), side(mod, right), [base.id, mod.id], new URLSearchParams());
  const row = [...view.querySelectorAll("tr")].find(tr => ["获取", "How to obtain"].includes(tr.cells[0]!.textContent));
  return [...row!.querySelectorAll("td")].map(cell => [...cell.querySelectorAll("p")].map(p => p.textContent));
}

it.each(["zh", "en"] as const)("keeps dialogue, region and exact location certainty separate for each library (%s)", locale => {
  setLocale(locale, false);
  const reward = { acquisition_type: "quest_reward", region: "Caelid", region_zh: "盖利德" };
  const [left, right] = acquisitionCells([
    { ...reward, acquisition_id: "er-ap:1:2:" + id, via_dialogue: true, location: "Caelid :: Sample - m60_47_41 (region unconfirmed)" },
    { acquisition_id: "er-ap:3:4:" + id, acquisition_type: "chest", region: "Liurnia", region_zh: "湖之利耶尼亚",
      location: "Liurnia :: Sample - m10_01" },
  ], [
    { ...reward, via_dialogue: "true", location: "North Gate", location_zh: "北门" },
    { acquisition_type: "merchant", requirements: [{ currency: "runes", quantity: 500 }] },
  ]);
  expect(left).toEqual(locale === "zh" ? [
    "对话奖励 · 盖利德（区域待确认） · 具体位置待确认。",
    "宝箱 · 湖之利耶尼亚 · 具体位置待确认。",
  ] : [
    "Dialogue reward · Caelid (region unconfirmed) · Exact location unconfirmed.",
    "Chest · Liurnia · Exact location unconfirmed.",
  ]);
  expect(right).toEqual(locale === "zh" ? [
    "任务奖励 · 盖利德 · 北门", "商人购买 · 商人与出售地点待确认。",
  ] : [
    "Quest Reward · Caelid · North Gate", "Merchant · Merchant and location unconfirmed.",
  ]);
});

it.each(["zh", "en"] as const)("keeps base quest regions as guide clues and hides internal place text (%s)", locale => {
  setLocale(locale, false);
  const quest = { acquisition_type: "quest_reward", acquisition_id: "er:quest-acquisition:demo",
    region: "Lake District", region_zh: "湖区", source_entity_id: "er:npc:20",
    source_refs: [{ source_id: "er_quest_tracker", kind: "fact" }, { source_id: "p9_full_mapping", kind: "fact" }] };
  const [left, right] = acquisitionCells([quest, { ...quest, region: null, region_zh: null }], [
    quest,
    { ...quest, location: "West Gate", location_zh: "西门（区域待确认）" },
    { acquisition_type: "pickup", via_dialogue: true, region: "local.sqlite3", location: "er:goods:99" },
  ]);
  expect(left).toEqual(locale === "zh" ? [
    "支线获取线索 · 攻略关联地区 · 湖区",
    "支线获取线索 · 地点待核实",
  ] : [
    "Quest clues · Guide region · Lake District",
    "Quest clues · Location unconfirmed",
  ]);
  expect(right).toEqual(locale === "zh" ? [
    "任务奖励 · 湖区 · 具体位置待确认。", "任务奖励 · 湖区（区域待确认） · 西门", "拾取 · 具体位置待确认。",
  ] : [
    "Quest Reward · Lake District · Exact location unconfirmed.",
    "Quest Reward · Lake District (region unconfirmed) · West Gate", "Pickup · Exact location unconfirmed.",
  ]);
});

it.each(["zh", "en"] as const)("shows %s manual search states and opens a single page without a count row", async locale => {
  setLocale(locale, false);
  const { open, catalog, targetDetail } = mount();
  open();
  const status = find(".world-reading__search [role=status]");
  const input = find<HTMLInputElement>(".world-reading__search input");
  const search = find(".world-reading__search button");
  input.value = "Moon";
  search.click();
  expect(status.textContent).toBe(locale === "zh" ? "查找中…" : "Searching…");
  await vi.waitFor(() => expect(status.textContent).toBe(locale === "zh"
    ? "未找到，请缩短名称重试。" : "No matches. Try a shorter query."));
  expect(find(manual)).toBeNull();
  catalog.mockResolvedValueOnce({ items: [same], total: 1, build_id: mod.id + "-build" });
  search.click();
  await vi.waitFor(() => expect(find(manual)).toBeTruthy());
  expect(status.matches(":empty")).toBe(true);
  expect(find(".world-reading__manual").getAttribute("aria-live")).toBe("polite");
  expect(find(".world-reading__manual .same-name-lookup__footer")).toBeNull();
  expect(find(".world-reading__manual strong").textContent).toBe(locale === "zh" ? same.name : same.name_en);
  expect(targetDetail).not.toHaveBeenCalled();
  find(manual).click();
  await vi.waitFor(() => expect(find(".world-reading table")).toBeTruthy());
  expect(find(".world-reading__bar").textContent).toContain(locale === "zh" ? "手选并读" : "Manual pick");
  find(back).click();
  expect(document.activeElement).toBe(find(manual));
  expect(status.matches(":empty")).toBe(true);
});

it("manually picks a different name, pages within the chosen library and preserves the results on return", async () => {
  const { open, catalog, targetDetail } = mount(article(base), base, [mod, guide]);
  open();
  const select = find<HTMLSelectElement>(".world-reading__search select");
  select.value = guide.id;
  select.dispatchEvent(new Event("change"));
  const input = find<HTMLInputElement>(".world-reading__search input");
  input.value = "  雷斩  ";
  const first = Array.from({ length: 6 }, (_, index) => ({ ...same, id: "er:weapon:onimusha-guide-" + index }));
  const build = guide.id + "-build";
  catalog.mockResolvedValueOnce({ items: first, total: 7, build_id: build })
    .mockResolvedValueOnce({ items: [{ ...same, id: guideId, name: "雷斩刀" }], offset: 6, total: 7, build_id: build });
  find(".world-reading__search button").click();
  await vi.waitFor(() => expect(find(manual)).toBeTruthy());
  const position = find(".world-reading__search [role=status]");
  const pager = ".world-reading__manual .same-name-lookup__footer button";
  expect(position.textContent).toBe("1–6 / 7");
  expect(find(pager).textContent).toBe("下一页");
  find(pager).click();
  await vi.waitFor(() => expect(find(".world-reading__manual").textContent).toContain("雷斩刀"));
  expect(position.textContent).toBe("7–7 / 7");
  expect(find(pager).textContent).toBe("上一页");
  expect(document.activeElement).toBe(find(manual));
  expect(catalog).toHaveBeenLastCalledWith({ query: "雷斩", name_only: true, limit: 6, offset: 6 }, expect.any(AbortSignal));
  expect(targetDetail).not.toHaveBeenCalled();
  targetDetail.mockResolvedValue(pair().target);
  find(manual).click();
  await vi.waitFor(() => expect(fullText()).toContain("雷属性攻击"));
  expect(find(".world-reading__bar").textContent).toContain("手选并读");
  find(back).click();
  expect(input.value).toBe("  雷斩  ");
  expect(select.value).toBe(guide.id);
  expect(find(".world-reading__manual").textContent).toContain("雷斩刀");
  expect(position.textContent).toBe("7–7 / 7");
  expect(document.activeElement).toBe(find(manual));
  catalog.mockResolvedValueOnce({ items: first, total: 7, offset: 0, build_id: build });
  find(pager).click();
  await vi.waitFor(() => expect(position.textContent).toBe("1–6 / 7"));
  expect(catalog).toHaveBeenLastCalledWith({ query: "雷斩", name_only: true, limit: 6, offset: 0 }, expect.any(AbortSignal));
  expect(document.querySelectorAll(manual)).toHaveLength(6);
  expect(document.activeElement).toBe(find(manual));
});

it.each(["replacement", "wheel"])("updates a slow manual page without taking focus after %s", async action => {
  const { source, target } = pair();
  const { open, catalog, targetDetail } = mount(source, base, [guide]);
  targetDetail.mockResolvedValue(target);
  open();
  find<HTMLInputElement>(".world-reading__search input").value = "刀";
  const items = Array.from({ length: 6 }, (_, i) => ({ ...same, id: guideId + i }));
  const page = { total: 7, build_id: target.build_id };
  let finish!: () => void;
  catalog.mockResolvedValueOnce({ ...page, items }).mockImplementationOnce(() => new Promise(resolve => {
    finish = () => resolve({ ...page, offset: 6, items: [{ ...same, id: guideId, name: "雷斩刀" }] });
  }));
  find(".world-reading__search button").click();
  await vi.waitFor(() => expect(find(manual)).toBeTruthy());
  const next = find(".world-reading__manual .same-name-lookup__footer button");
  next.focus();
  next.click();
  if (action === "replacement") {
    find(suggestion).click();
    await vi.waitFor(() => expect(find(".world-reading table")).toBeTruthy());
    find(back).click();
    expect(document.activeElement).toBe(find(suggestion));
  } else window.dispatchEvent(new WheelEvent("wheel"));
  const focused = document.activeElement;
  finish();
  await vi.waitFor(() => expect(find(".world-reading__manual").textContent).toContain("雷斩刀"));
  expect(document.activeElement).toBe(focused);
});

it.each(["build", "entry", "library"])("rejects an invalid %s identity when opening an exact-name candidate", async bad => {
  const { open, exact, targetDetail, api } = mount();
  const target = article(mod);
  if (bad === "build") target.build_id = "different";
  if (bad === "entry") target.entry.entity_id = "er:weapon:2";
  targetDetail.mockResolvedValue(target);
  exact();
  open();
  await vi.waitFor(() => expect(find(namesake)).toBeTruthy());
  if (bad === "library") api.forDataset.mockImplementationOnce(() => ({ datasetId: base.id, catalog: vi.fn(), entryDetail: targetDetail }));
  find(namesake).click();
  await vi.waitFor(() => expect(fullText()).toContain("未能核对"));
  expect(find("table")).toBeNull();
  if (bad === "library") expect(targetDetail).not.toHaveBeenCalled();
});

it("cancels an in-flight read when going back or leaving the article, ignoring stale responses", async () => {
  const { open, exact, targetDetail, scope } = mount();
  let late: (detail: EntryDetailResponse) => void = () => {};
  targetDetail.mockImplementation(() => new Promise(resolve => { late = resolve; }));
  exact();
  open();
  await vi.waitFor(() => expect(find(namesake)).toBeTruthy());
  find(namesake).click();
  find(back).click();
  expect(targetDetail.mock.calls[0]![2].aborted).toBe(true);
  late(article(mod));
  await Promise.resolve();
  expect(find(".world-reading")).toBeNull();
  find(namesake).click();
  scope.abort();
  expect(targetDetail.mock.calls[1]![2].aborted).toBe(true);
  expect(find("dialog")).toBeNull();
});

it("accepts verified edition pairs when enabled without guessing from matching IDs", async () => {
  const eligible = (choice: DatasetChoice): DatasetChoice => ({ ...choice, capabilities: { dataset_comparison: true },
    release: { game: "eldenring", dataset: choice.id, release: choice.version! } });
  const { open, datasetComparisons } = mount(article(base), eligible(base), [eligible(mod)]);
  const side = (choice: DatasetChoice) => ({ dataset_id: choice.id, entity_id: id, release: choice.version, ...same });
  datasetComparisons.mockResolvedValue({ dataset_id: base.id, entity_id: id,
    items: [{ original: side(base), target: side(mod), status: "matched", fields: [] }] });
  open();
  await vi.waitFor(() => expect(find(suggestion)).toBeTruthy());
  expect(find(".world-reading__suggestions").textContent).toContain("已核对版本");
  expect(datasetComparisons).toHaveBeenCalledExactlyOnceWith(id, expect.any(AbortSignal));
});

it("offers the article's own directed link when the comparison service is unavailable", async () => {
  const source = article(mod, "er:weapon:7800", "改名的刀", "Changed sword");
  source.sections.push(section("dataset_diff", { dataset_id: mod.id, paired_dataset_id: base.id,
    paired_entity_id: id, paired_name_zh: same.name, paired_name_en: same.name_en, status: "modified",
    coverage_kind: "description", diff_items: [] }));
  const { open, targetDetail, datasetComparisons } = mount(source, mod, [base]);
  open();
  expect(datasetComparisons).not.toHaveBeenCalled();
  expect(find(".world-reading__suggestions").textContent).toContain("本篇标明的原版词条");
  find(suggestion).click();
  await vi.waitFor(() => expect(fullText()).toContain("词条说明与原版不同"));
  expect(targetDetail.mock.calls[0]![0]).toBe(id);
});

it("omits restricted text, inapplicable fields and changes that refer to another base entry", async () => {
  const target = article(mod);
  target.entry.description = "未公开的正文";
  target.sections = [
    { ...section("overview", {}), availability: "restricted_by_profile" },
    section("weapon", { stats: [{ upgrade_level: 0, weight: 99, not_applicable_fields: ["weight"] }] }),
    section("dataset_diff", { dataset_id: mod.id, paired_dataset_id: base.id, paired_entity_id: "er:weapon:1",
      status: "modified", diff_items: [{ field: "weight", vanilla_value: 4, mod_value: 9 }] }),
  ];
  const { open, exact, targetDetail } = mount();
  targetDetail.mockResolvedValue(target);
  exact();
  open();
  await vi.waitFor(() => expect(find(namesake)).toBeTruthy());
  find(namesake).click();
  await vi.waitFor(() => expect(find(".world-reading table")).toBeTruthy());
  expect(fullText()).not.toMatch(/未公开|99|4 → 9/);
  expect(find(".world-reading__recorded")).toBeNull();
});

it("ignores a stale manual search and refuses page data from another library", async () => {
  const { open, catalog, targetDetail } = mount(article(base), base, [mod, guide]);
  open();
  const input = find<HTMLInputElement>(".world-reading__search input");
  const submit = find(".world-reading__search button");
  const select = find<HTMLSelectElement>(".world-reading__search select");
  let done: (page: unknown) => void = () => {};
  catalog.mockImplementationOnce(() => new Promise(resolve => { done = resolve; }));
  input.value = "月隐";
  submit.click();
  const pending = catalog.mock.calls.at(-1)![1];
  select.value = guide.id;
  select.dispatchEvent(new Event("change"));
  expect(pending.aborted).toBe(true);
  done({ total: 1, items: [same] });
  catalog.mockResolvedValueOnce({ total: 1, dataset_id: mod.id, items: [same] });
  submit.click();
  await vi.waitFor(() => expect(find(".world-reading__search p").textContent).toContain("未能核对"));
  expect(find(manual)).toBeNull();
  expect(targetDetail).not.toHaveBeenCalled();
});

it("allows a fresh attempt after a detail request timed out even if the transport ignored cancellation", async () => {
  vi.useFakeTimers();
  const { source } = pair();
  const { open, targetDetail } = mount(source, base, [guide]);
  targetDetail.mockImplementationOnce(() => new Promise(() => {})).mockResolvedValueOnce(pair().target);
  open();
  find(suggestion).click();
  await vi.advanceTimersByTimeAsync(10000);
  expect(targetDetail.mock.calls[0]![2].aborted).toBe(true);
  expect(fullText()).toContain("未能核对");
  find(".world-reading button").click();
  await vi.advanceTimersByTimeAsync(0);
  expect(fullText()).toContain("雷属性攻击");
});

const switcher = ".world-reading__bar select";
function chooseTarget(index: number) {
  const select = find<HTMLSelectElement>(switcher);
  select.focus();
  select.selectedIndex = index;
  select.dispatchEvent(new Event("change"));
  return select;
}

it("switches directly from a verified replacement to a late namesake, preserving the source settings and the chosen row", async () => {
  const { source, target } = pair();
  const { open, catalog, targetDetail, query, api } = mount(source, base, [guide, mod]);
  query.set("upgrade", "9");
  query.set("affinity", "standard");
  let arrive!: () => void;
  const other = article(mod, id, "月隐", "Moonveil");
  catalog.mockResolvedValueOnce({ items: [], total: 0 }).mockImplementationOnce(() => new Promise(resolve => {
    arrive = () => resolve({ items: [{ ...same, name: "月隐" }], total: 1, build_id: other.build_id });
  }));
  targetDetail.mockResolvedValueOnce(target).mockResolvedValueOnce(other);
  open();
  const original = location.href;
  find(suggestion).click();
  await vi.waitFor(() => expect(relation()).toBe("右侧替换左侧"));
  expect(find(switcher).hidden).toBe(true);
  const focus = document.activeElement;
  arrive();
  await vi.waitFor(() => expect(find(switcher).hidden).toBe(false));
  expect(document.activeElement).toBe(focus);
  expect(targetDetail).toHaveBeenCalledOnce();
  const select = chooseTarget(1);
  expect(select.selectedOptions[0]?.textContent).toMatch(/ · 月隐$/);
  expect(find(".world-reading table")).toBeNull();
  expect(relation()).toBe("");
  await vi.waitFor(() => expect(fullText()).toContain("月隐的正文"));
  expect(relation()).toBe("同名并读 · 未确认对应关系 · 中文名不同");
  expect(document.activeElement).toBe(select);
  expect(api.datasetId).toBe(base.id);
  expect(location.href).toBe(original);
  const compare = find<HTMLAnchorElement>(".world-reading__footer a").href;
  expect(compare).toContain("l_upgrade=9");
  expect(compare).toContain("l_affinity=standard");
  expect(compare).toContain("r_ds=convergence");
  expect(compare).not.toContain("r_upgrade");
  find(back).click();
  expect(document.activeElement).toBe(find(namesake));
  expect(catalog).toHaveBeenCalledTimes(2);
});

it("does not let a late target overwrite the latest same-ID library, steal focus or show stale errors", async () => {
  setLocale("en", false);
  const other = { ...mod, id: "the-hollow-throne", label_en: "Throne" };
  const { open, catalog, targetDetail } = mount(article(base), base, [mod, other]);
  let complete!: () => void;
  const first = article(mod);
  first.entry.description = "stale target";
  const last = article(other, id, same.name, "Other spelling");
  catalog.mockResolvedValueOnce({ items: [same], total: 1, build_id: first.build_id })
    .mockResolvedValueOnce({ items: [{ ...same, name_en: "Other spelling" }], total: 1, build_id: last.build_id });
  targetDetail.mockImplementationOnce(() => new Promise(resolve => { complete = () => resolve(first); }))
    .mockResolvedValueOnce(last);
  open();
  await vi.waitFor(() => expect(document.querySelectorAll(namesake)).toHaveLength(2));
  find(namesake).click();
  chooseTarget(1);
  expect(targetDetail.mock.calls[0]![2].aborted).toBe(true);
  find(back).focus();
  complete();
  await vi.waitFor(() => expect(find(".world-reading__bar span").textContent).toContain("English names differ"));
  expect(find<HTMLAnchorElement>("thead th:last-child a").href).toContain("dataset=the-hollow-throne");
  expect(fullText()).not.toMatch(/stale target|Retry/);
  expect(document.activeElement).toBe(find(back));
  find(back).click();
  expect(document.activeElement).toBe(document.querySelectorAll(namesake)[1]);
});

it("searches the selected libraries once by type, pages each independently and switches manual picks in English", async () => {
  setLocale("en", false);
  const { open, catalog, targetDetail, api } = mount(article(base), base, [mod, guide, { ...mod, id: "excluded" }],
    [base.id, mod.id, guide.id]);
  open();
  const select = find<HTMLSelectElement>(".world-reading__search select");
  select.value = ":type";
  select.dispatchEvent(new Event("change"));
  expect(select.selectedOptions[0]?.text).toContain("Weapon");
  const input = find<HTMLInputElement>(".world-reading__search input");
  input.value = "blade";
  const first = article(mod, id, "刀", "Long blade");
  const second = article(guide, guideId, "短刀", "Short blade");
  const page = { build_id: first.build_id, dataset_id: mod.id, total: 7 };
  catalog.mockResolvedValueOnce({ ...page, items: Array.from({ length: 6 }, (_, i) => ({ ...same, id: id + i })) })
    .mockResolvedValueOnce({ total: 1, build_id: second.build_id, items: [{ ...same, id: guideId, name_en: "Short blade" }] })
    .mockResolvedValueOnce({ ...page, offset: 6, items: [{ ...same, name_en: "Long blade" }] });
  find(".world-reading__search button").click();
  await vi.waitFor(() => expect(document.querySelectorAll(manual)).toHaveLength(7));
  expect(catalog.mock.calls.slice(2).map(call => call[0])).toEqual(Array(2).fill({
    query: "blade", name_only: true, limit: 6, offset: 0, types: ["weapon"],
  }));
  expect(api.forDataset).not.toHaveBeenCalledWith("excluded");
  const kept = document.querySelectorAll(manual)[6]!;
  find(".world-reading__manual .same-name-lookup__footer button").click();
  await vi.waitFor(() => expect(document.querySelectorAll(manual)).toHaveLength(2));
  expect(document.querySelectorAll(manual)[1]).toBe(kept);
  expect(targetDetail).not.toHaveBeenCalled();
  targetDetail.mockResolvedValueOnce(first).mockResolvedValueOnce(second);
  find(manual).click();
  await vi.waitFor(() => expect(find("thead th:last-child a")?.textContent).toBe("Long blade"));
  chooseTarget(1);
  await vi.waitFor(() => expect(find("thead th:last-child a")?.textContent).toBe("Short blade"));
  expect(find(".world-reading__bar span").textContent).toContain("Manual pick · identity unconfirmed");
  find(back).click();
  expect(document.activeElement).toBe(kept);
  expect(input.value).toBe("blade");
  expect(select.value).toBe(":type");
  expect(catalog).toHaveBeenCalledTimes(5);
});

it("limits parallel manual searches, aborts queued work on input and isolates stale or private matches", async () => {
  const limited = { ...guide, capabilities: { catalog_names_only: true } };
  const targets = [mod, limited, { ...mod, id: "third" }, { ...mod, id: "fourth" }];
  const { open, catalog, targetDetail } = mount(article(base), base, targets);
  open();
  await vi.waitFor(() => expect(catalog).toHaveBeenCalledTimes(4));
  const select = find<HTMLSelectElement>(".world-reading__search select");
  select.value = "";
  select.dispatchEvent(new Event("change"));
  const input = find<HTMLInputElement>(".world-reading__search input");
  input.value = "hidden";
  catalog.mockImplementation(() => new Promise(() => {}));
  find(".world-reading__search button").click();
  expect(catalog).toHaveBeenCalledTimes(7);
  input.dispatchEvent(new Event("input"));
  expect(catalog.mock.calls.slice(4).every(call => call[1].aborted)).toBe(true);
  const page = { items: [same], total: 1, build_id: "ok" };
  catalog.mockResolvedValueOnce({ ...page, dataset_id: limited.id })
    .mockResolvedValueOnce({ ...page, items: [{ ...same, id: guideId, disambiguation_hint: "hidden" }] })
    .mockResolvedValueOnce({ ...page, build_id: "" })
    .mockResolvedValueOnce({ ...page, items: [{ ...same, name: "hidden" }] });
  find(".world-reading__search button").click();
  await vi.waitFor(() => expect(document.querySelectorAll(manual)).toHaveLength(1));
  expect(catalog).toHaveBeenCalledTimes(11);
  expect(find(manual).closest(".world-reading__library")).toBe(document.querySelectorAll(".world-reading__library")[3]);
  expect(targetDetail).not.toHaveBeenCalled();
});

it.each(["name", "dataset", "source version"])("rejects a stale %s despite a matching ID and build", async bad => {
  const source = article(base);
  const { open, exact, targetDetail, query, sourceDetail } = mount(source);
  const target = article(mod);
  if (bad === "name") Object.assign(target.entry, { name_zh: "其他武器", name_en: "Different weapon" });
  if (bad === "dataset") Object.assign(target, { dataset_id: base.id });
  if (bad === "source version") {
    source.data_version = "revision.1";
    source.sections.push(section("weapon", { stats: [{ upgrade_level: 0 }] }));
    query.set("upgrade", "8");
    sourceDetail.mockResolvedValue({ ...source, data_version: "revision.2", sections: [section("weapon", { stats: [{ upgrade_level: 8 }] })] });
  }
  exact();
  targetDetail.mockResolvedValue(target);
  open();
  await vi.waitFor(() => expect(find(namesake)).toBeTruthy());
  find(namesake).click();
  await vi.waitFor(() => expect(fullText()).toContain("未能核对"));
  expect(find(".world-reading table")).toBeNull();
});

it("keeps retries inside the same request limit without reloading successful libraries", async () => {
  const targets = [mod, guide, { ...mod, id: "third" }, { ...mod, id: "fourth" }];
  const { open, catalog, scope } = mount(article(base), base, targets);
  open();
  await vi.waitFor(() => expect(catalog).toHaveBeenCalledTimes(4));
  const select = find<HTMLSelectElement>(".world-reading__search select");
  select.value = "";
  select.dispatchEvent(new Event("change"));
  find<HTMLInputElement>(".world-reading__search input").value = "月";
  let finish!: () => void;
  catalog.mockRejectedValueOnce(new Error("offline"))
    .mockImplementationOnce(() => new Promise(resolve => { finish = () => resolve({ items: [], total: 0 }); }))
    .mockImplementationOnce(() => new Promise(() => {}))
    .mockImplementationOnce(() => new Promise(() => {}))
    .mockResolvedValueOnce({ items: [same], total: 1, build_id: "retry" });
  find(".world-reading__search button").click();
  await vi.waitFor(() => expect(catalog).toHaveBeenCalledTimes(8));
  const retry = find(".world-reading__library button");
  expect(retry.textContent).toBe("重试");
  retry.click();
  expect(catalog).toHaveBeenCalledTimes(8);
  finish();
  await vi.waitFor(() => expect(find(manual)).toBeTruthy());
  expect(catalog).toHaveBeenCalledTimes(9);
  expect(find(manual).getAttribute("aria-label")).toContain("法魂");
  scope.abort();
  expect(catalog.mock.calls[6]![1].aborted).toBe(true);
  expect(catalog.mock.calls[7]![1].aborted).toBe(true);
});
