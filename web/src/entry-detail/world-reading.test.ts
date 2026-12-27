import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { DatasetChoice, DetailSection, EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { addNameLookup } from "./name-lookup";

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
  await vi.waitFor(() => expect(find(".world-reading table")).toBeTruthy());
  expect(api.datasetId).toBe(base.id);
  expect(targetDetail).toHaveBeenCalledWith(guideId, new URLSearchParams(), expect.any(AbortSignal));
  const text = fullText();
  expect(text).toContain("图鉴未标明默认槽位");
  for (const value of ["名刀月隐的正文", "雷属性攻击", "击败守卫", "引雷", "可强化", "灵巧 12"]) expect(text).toContain(value);
  expect(text).not.toMatch(/拼接词|sqlite3|onimusha-guide-build/);
  const targetLink = new URL(find<HTMLAnchorElement>("thead th:last-child a").href);
  expect(targetLink.searchParams.get("dataset")).toBe(guide.id);
  expect(targetLink.searchParams.get("datasets")).toBe(base.id + "," + guide.id);
  find(back).click();
  expect(document.activeElement).toBe(trigger);
  expect(find(".world-reading")).toBeNull();
});

it("reads the base game from a guide in English with both selected libraries intact", async () => {
  setLocale("en", false);
  const { source, target } = pair();
  const { open, targetDetail } = mount(target, guide, [base], [guide.id, base.id]);
  targetDetail.mockResolvedValue(source);
  open();
  find(suggestion).click();
  await vi.waitFor(() => expect(fullText()).toContain("Defeat the guard"));
  expect(find(".world-reading__bar").textContent).toContain("Replaces");
  expect(fullText()).toContain("Upgradable");
  expect(fullText()).not.toContain("雷属性攻击");
  const href = new URL(find<HTMLAnchorElement>("thead th:last-child a").href);
  expect(href.searchParams.get("lang")).toBe("en");
  expect(href.searchParams.get("datasets")).toBe(guide.id + "," + base.id);
  expect(href.searchParams.get("dataset")).toBe(base.id);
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
  find(".world-reading__manual .same-name-lookup__footer button").click();
  await vi.waitFor(() => expect(find(".world-reading__manual").textContent).toContain("雷斩刀"));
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
