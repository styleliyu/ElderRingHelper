import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, GuideLink } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash, resolveRoute } from "../router";
import { guideLinks, hydrateGuideLinkThumbnails } from "./guide-links";
import { mountEntryDetailPage } from "./page";

const guide: DatasetChoice = { id: "autumn-guide", label: "秋色指南", scope: "excerpt", available: true };
const weapon = { entity_id: "er:weapon:autumn-guide-branch", entity_type: "weapon", name_zh: "秋枝", name_en: "Branch" };
const skill = { entity_id: "er:skill:autumn-guide-wind", entity_type: "skill", name_zh: "秋风", name_en: "Wind" };
const ash = { entity_id: "er:ash_of_war:autumn-guide-leaf", entity_type: "ash_of_war", name_zh: "落叶", name_en: "Leaf" };
const base: GuideLink = {
  ...skill, kind: "default_skill", direction: "outgoing", source_type: "mod_guide",
  evidence_id: weapon.entity_id, evidence_zh: "获得秋枝时会附带秋风。", evidence_en: "Branch comes with Wind.",
  qualifier_zh: "仅限 1.2 版", qualifier_en: "Version 1.2 only",
};

let dispose: (() => void) | undefined;

async function mount(
  links?: GuideLink[], current = weapon, dataset: DatasetChoice | null = guide, en = false, anchor = "",
) {
  setLocale(en ? "en" : "zh", false);
  const datasetId = dataset?.id ?? "eldenring";
  history.replaceState(null, "", "/ui/?dataset=" + datasetId + "&lang=" + (en ? "en" : "zh") + entryHash(current.entity_id));
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  Object.assign(detail.entry, current, { detail_kind: current.entity_type, aliases: [], description: base.evidence_zh });
  detail.sections = detail.sections.filter(section => section.kind === "overview");
  detail.links = { self: "#", legacy_entity: "#" };
  detail.guide_links = links;
  detail.image = null;
  const api = { datasetId, entryDetail: vi.fn().mockResolvedValue(detail), entrySummaries: vi.fn() };
  const root = document.createElement("main");
  document.body.append(root);
  dispose = mountEntryDetailPage(root, {
    api: api as unknown as ApiClient, guide: dataset ?? undefined, entityId: current.entity_id,
    query: new URLSearchParams(anchor ? { anchor } : {}), navigate: vi.fn(), currentUrl: () => location.href,
  });
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  return { root, api, section: root.querySelector<HTMLElement>('[data-section-kind="guide_links"]') };
}

afterEach(() => {
  dispose?.();
  dispose = undefined;
  vi.unstubAllGlobals();
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

it("presents a default skill with its scope and exact quote, opens the source without reloading", async () => {
  const { root, api, section } = await mount([base]);
  expect(section?.querySelector("h2")?.textContent).toBe("相关词条");
  expect(section?.textContent).not.toContain("游戏参数");
  expect(section?.textContent).toContain("自带战技");
  expect(section?.querySelector("h3 a")?.textContent).toBe("秋风");
  expect(section?.querySelector("article")?.dataset.direction).toBe("outgoing");
  expect(section?.textContent).not.toContain("无法更换");
  expect(section?.textContent).toContain(base.qualifier_zh);
  expect(section?.querySelector("blockquote")?.textContent).toBe(base.evidence_zh);
  expect(section?.querySelector("blockquote")?.lang).toBe("zh-CN");
  const evidence = section!.querySelector("details")!;
  expect(evidence.open).toBe(false);
  evidence.querySelector("summary")!.click();
  expect(evidence.open).toBe(true);
  const target = section!.querySelector<HTMLAnchorElement>("h3 a")!;
  expect(target.hash).toBe(entryHash(skill.entity_id));
  expect(target.search).toBe(location.search);
  const source = section!.querySelector<HTMLAnchorElement>(".guide-link__source")!;
  expect(source.hash).toBe(entryHash(weapon.entity_id) + "?anchor=guide-excerpt");
  const overview = root.querySelector<HTMLElement>(".guide-excerpt")!;
  overview.querySelector<HTMLButtonElement>(".section-collapse-toggle")!.click();
  source.click();
  expect(overview.classList.contains("detail-section--collapsed")).toBe(false);
  expect(document.activeElement).toBe(overview);
  expect(api.entryDetail).toHaveBeenCalledOnce();
  expect(api.entrySummaries).not.toHaveBeenCalled();
  section!.querySelector<HTMLButtonElement>(".section-collapse-toggle")!.click();
  const jump = [...root.querySelectorAll<HTMLButtonElement>(".detail-directory button")].find(b => b.textContent === "相关词条");
  jump!.click();
  expect(document.activeElement).toBe(section);
  expect(section?.classList.contains("detail-section--collapsed")).toBe(false);
});

it("keeps the incoming direction and the actual witness entry in English", async () => {
  const link: GuideLink = { ...base, ...weapon, direction: "incoming", kind: "fixed_skill",
    evidence_en: "Wind is locked to Branch." };
  const { section } = await mount([link], skill, guide, true);
  expect(section?.querySelector("h2")?.textContent).toBe("Related entries");
  expect(section?.querySelector("article")?.dataset.direction).toBe("incoming");
  expect(section?.textContent).toContain("Has this fixed skill");
  expect(section?.textContent).toContain("This skill cannot be replaced.");
  expect(section?.textContent).toContain("Version 1.2 only");
  expect(section?.textContent).not.toMatch(/秋枝|秋风|仅限/);
  expect(section?.querySelector("blockquote")?.textContent).toBe(link.evidence_en);
  const target = section!.querySelector<HTMLAnchorElement>("h3 a")!;
  const source = section!.querySelector<HTMLAnchorElement>(".guide-link__source")!;
  expect(target.textContent).toBe(weapon.name_en);
  expect(source.search).toBe("?dataset=autumn-guide&lang=en");
  expect(resolveRoute(source.hash).route).toMatchObject({ kind: "entry", entityId: weapon.entity_id });
  expect(source.hash).toContain("?anchor=guide-excerpt");
});

it.each(["outgoing", "incoming"] as const)("distinguishes a compatible ash from a related entry, %s", async direction => {
  const other = direction === "outgoing" ? ash : weapon;
  const current = direction === "outgoing" ? weapon : ash;
  const compatible: GuideLink = { ...base, ...other, kind: "compatible_ash", direction,
    evidence_id: ash.entity_id, evidence_zh: "秋枝可装配落叶。", qualifier_zh: null, qualifier_en: null };
  const related: GuideLink = { ...base, ...skill, kind: "related", direction,
    evidence_id: skill.entity_id, evidence_zh: "参看 <img src=x>。" };
  const { section } = await mount([compatible, related], current);
  const [first, second] = section!.querySelectorAll("article");
  expect(first?.querySelector(".guide-link__kind")?.textContent).toBe(direction === "outgoing" ? "可装配战灰" : "可装配此战灰");
  expect(first?.querySelector("h3 a")?.textContent).toBe(other.name_zh);
  expect(first?.textContent).not.toMatch(/固定|自带|适用范围/);
  expect(first?.querySelector<HTMLAnchorElement>(".guide-link__source")?.hash).toContain(entryHash(ash.entity_id));
  expect(second?.textContent).toContain("延伸阅读");
  expect(second?.textContent).not.toMatch(/可装配|自带|固定战技/);
  expect(second?.querySelector("h3 a")?.textContent).toBe("秋风");
  expect(second?.querySelector("details")?.textContent).toContain(direction === "outgoing" ? "秋枝 → 秋风" : "秋风 → 落叶");
  expect(second?.querySelector("blockquote")?.textContent).toBe(related.evidence_zh);
  expect(second?.querySelector("img")).toBeNull();
});

it.each([undefined, []] as (GuideLink[] | undefined)[])("has no empty navigation for a legacy guide", async links => {
  const { root, section } = await mount(links);
  expect(section).toBeNull();
  expect(root.querySelector(".detail-directory")).toBeNull();
});

it("focuses the excerpt when following a copied source URL, even without a return link", async () => {
  const { root, section } = await mount([], weapon, guide, true, "guide-excerpt");
  expect(section).toBeNull();
  expect(document.activeElement).toBe(root.querySelector(".guide-excerpt"));
});

it("uses the equipment as subject for shields and rejects reversed skill assignments", async () => {
  const shield = { entity_id: "er:shield:autumn-guide-wall", entity_type: "shield", name_zh: "白墙", name_en: "Wall" };
  const fixed: GuideLink = { ...base, kind: "fixed_skill", evidence_id: shield.entity_id };
  const { section } = await mount([fixed, { ...fixed, direction: "incoming" }], shield);
  expect(section?.querySelectorAll("article")).toHaveLength(1);
  expect(section?.querySelector("h3 a")?.textContent).toBe("秋风");
  expect(section?.querySelector(".guide-link__kind")?.textContent).toBe("固定战技");
  expect(section?.textContent).toContain("无法更换");
});

it("ignores guide-only data for ordinary datasets", async () => {
  expect((await mount([base], weapon, null)).section).toBeNull();
});

it("drops unsupported, unqualified, off-site and cross-dataset links without hiding the excerpt", async () => {
  const bad = [
    { source_type: "game_parameter" }, { kind: "unregistered" }, { direction: "both" },
    { entity_id: "er:skill:winter-guide-north" }, { entity_id: "javascript:bad()" },
    { evidence_id: "er:skill:autumn-guide-wrong-entry" }, { evidence_en: "" }, { qualifier_en: null },
  ];
  const { root, section } = await mount(bad.map(x => ({ ...base, ...x }) as GuideLink));
  expect(section).toBeNull();
  expect(root.querySelector(".guide-excerpt")?.textContent).toContain(base.evidence_zh);
});

function longGroup(recipes = false) {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  const id = "er:item:autumn-guide-shop";
  Object.assign(detail.entry, { entity_id: id, entity_type: "item", name_zh: "商店", name_en: "Shop" });
  const links: GuideLink[] = Array.from({ length: 8 }, (_, i) => {
    const special = i === 7;
    const type = special && !recipes ? "armor" : "item";
    const entity_id = "er:" + type + ":autumn-guide-product-" + i;
    return {
      ...base, entity_id, entity_type: type, kind: recipes ? "recipe_unlock" : "related", direction: "incoming",
      name_zh: special ? "苍蓝护手" : "材料 " + i, name_en: special ? "Blue Gauntlets" : "Material " + i,
      evidence_id: special ? id : entity_id,
      evidence_zh: i === 0 ? "搭配苍蓝护手" : "核实条目 " + i,
      evidence_en: i === 0 ? "Pairs with Blue Gauntlets" : "Verified entry " + i,
      qualifier_zh: special ? "商店单件售价 15,000 卢恩。" : null,
      qualifier_en: special ? "Sold here for 15,000 runes per piece." : null,
    };
  });
  detail.guide_links = [...links, { ...links[7]! },
    { ...links[7]!, entity_id: "er:armor:winter-guide-same-name", qualifier_zh: "另一资料库" }];
  const show = vi.fn();
  const section = guideLinks(detail, guide.id, show)!;
  const search = section.querySelector<HTMLInputElement>(recipes ? ".guide-recipes__filter" : ".guide-links__filter")!;
  const filter = (value: string) => {
    search.value = value;
    search.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const controller = new AbortController();
  document.body.append(section);
  dispose = () => { controller.abort(); section.remove(); };
  return { section, search, filter, links, show, controller };
}

it("filters all verified shop targets, keeps citation state, and restores an expanded list on Escape", () => {
  const { section, search, filter, links, show } = longGroup();
  const more = section.querySelector<HTMLDetailsElement>(".guide-links__more")!;
  const status = section.querySelector<HTMLElement>(".guide-links__count")!;
  expect(status.hidden).toBe(true);
  expect(status.textContent).toBe("");
  expect(more.querySelector("summary")?.textContent).toBe("更多相关词条");
  expect(section.querySelectorAll(".guide-link")).toHaveLength(8);
  expect(more.querySelectorAll(".guide-link")).toHaveLength(3);
  expect(section.textContent).not.toContain("另一资料库");
  more.open = true;
  const last = more.querySelectorAll(".guide-link")[2]!;
  const evidence = last.querySelector("details")!;
  evidence.open = true;
  filter("苍蓝护手");
  expect(section.querySelectorAll(".guide-link:not([hidden])")).toHaveLength(2);
  expect(status.hidden).toBe(true);
  expect(section.querySelector(".guide-links__cards > .guide-link")).toBe(last);
  filter("ＢＬＵＥ　防具");
  expect(section.querySelector(".guide-links__cards > .guide-link")).toBe(last);
  expect(section.querySelectorAll(".guide-link:not([hidden])")).toHaveLength(1);
  expect(status.textContent).toBe("");
  expect(last.querySelector<HTMLAnchorElement>("h3 a")?.hash).toBe(entryHash(links[7]!.entity_id));
  expect(evidence.open).toBe(true);
  expect(evidence.querySelector("blockquote")?.textContent).toBe(links[7]!.evidence_zh);
  evidence.querySelector<HTMLAnchorElement>("a")!.click();
  expect(show).toHaveBeenCalledOnce();
  filter("15000 苍蓝");
  expect(last.querySelector(".guide-link__match")?.textContent).toContain("15,000");
  filter("冬季");
  expect(status.hidden).toBe(false);
  expect(status.getAttribute("role")).toBe("status");
  expect(status.textContent).toBe("没有匹配的词条");
  expect(section.querySelector(".guide-link:not([hidden])")).toBeNull();
  search.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", isComposing: true }));
  expect(search.value).toBe("冬季");
  search.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(document.activeElement).toBe(search);
  expect(search.value).toBe("");
  expect(more.open).toBe(true);
  expect(more.querySelectorAll(".guide-link")[2]).toBe(last);
  expect(status.hidden).toBe(true);
  expect(evidence.open).toBe(true);
});

it("matches Chinese names in English without switching the visible language or losing results on clear", () => {
  setLocale("en", false);
  const { section, search, filter } = longGroup();
  filter("苍蓝 armor");
  expect(section.querySelector(".guide-links__cards > .guide-link h3 a")?.textContent).toBe("Blue Gauntlets");
  filter("１５，０００");
  expect(section.querySelector(".guide-link__match")?.textContent).toContain("runes");
  expect(section.textContent).not.toMatch(/[\u3400-\u9fff]/);
  section.querySelector<HTMLButtonElement>(".guide-links__clear")!.click();
  expect(document.activeElement).toBe(search);
  expect(section.querySelectorAll(".guide-link:not([hidden])")).toHaveLength(8);
  expect(section.querySelector(".guide-links__count")?.textContent).toBe("");
  expect(section.querySelector(".guide-links__more summary")?.textContent).toBe("More related entries");
  expect(section.querySelector<HTMLDetailsElement>(".guide-links__more")?.open).toBe(false);
  expect(section.querySelector(".guide-link__match")).toBeNull();
});

function iconClient() {
  const thumbnail = { url: "/datasets/autumn-guide/media/test/icon.webp", width: 64, height: 64 };
  const read = vi.fn(async (ids: readonly string[]) => new Map(ids.map(entity_id =>
    [entity_id, { entity_id, image: { thumbnail, detail: thumbnail } }])));
  const api = { datasetId: guide.id, entrySummaries: read } as unknown as ApiClient;
  return { api, read };
}

it("hydrates visible cards once, including an initially folded filter result, without touching citations", async () => {
  vi.stubGlobal("IntersectionObserver", undefined);
  const { section, links, filter, controller } = longGroup();
  const { api, read } = iconClient();
  hydrateGuideLinkThumbnails(section, api, controller.signal, "build-a");
  expect(read).toHaveBeenCalledWith(links.slice(0, 5).map(link => link.entity_id), controller.signal, "build-a");
  filter("苍蓝");
  await vi.waitFor(() => expect(section.querySelector(".guide-links__cards > .guide-link img")).not.toBeNull());
  expect(read.mock.calls[1]?.[0]).toEqual([links[7]!.entity_id]);
  filter("");
  section.querySelector<HTMLDetailsElement>(".guide-links__more")!.open = true;
  await vi.waitFor(() => expect(section.querySelectorAll(".guide-link__target img")).toHaveLength(8));
  expect(read.mock.calls.flatMap(([ids]) => ids)).toEqual([...links.slice(0, 5), links[7]!, ...links.slice(5, 7)].map(row => row.entity_id));
  expect(section.querySelector(".guide-link__source img")).toBeNull();
});

it("observes only eligible target links and ignores offscreen, folded, foreign and disposed entries", async () => {
  let report: (items: { target: Element; isIntersecting: boolean }[]) => void;
  const disconnect = vi.fn();
  const observe = vi.fn();
  vi.stubGlobal("IntersectionObserver", class {
    constructor(callback: typeof report) { report = callback; }
    observe = observe;
    unobserve = vi.fn();
    disconnect = disconnect;
  });
  const { section, links, controller } = longGroup();
  const { api, read } = iconClient();
  hydrateGuideLinkThumbnails(section, { datasetId: "winter-guide", entrySummaries: api.entrySummaries }, controller.signal, "build-a");
  expect(observe).not.toHaveBeenCalled();
  hydrateGuideLinkThumbnails(section, api, controller.signal, "build-a");
  expect(observe).toHaveBeenCalledTimes(8);
  const items = [...section.querySelectorAll(".guide-link__target")];
  report!(items.map((target, i) => ({ target, isIntersecting: i === 0 || i === 7 })));
  expect(read).toHaveBeenCalledWith([links[0]!.entity_id], controller.signal, "build-a");
  controller.abort();
  report!([{ target: items[1]!, isIntersecting: true }]);
  await Promise.resolve();
  expect(read).toHaveBeenCalledOnce();
  expect(disconnect).toHaveBeenCalledOnce();
  expect(section.querySelector("img")).toBeNull();
});

it("tracks the independent recipe filter and reveals icons only for visible products", async () => {
  vi.stubGlobal("IntersectionObserver", undefined);
  const { section, links, filter, controller } = longGroup(true);
  const { api, read } = iconClient();
  hydrateGuideLinkThumbnails(section, api, controller.signal, "recipe");
  expect(section.querySelector(".guide-links__filter")).toBeNull();
  expect(read.mock.calls[0]?.[0]).toEqual(links.slice(0, 6).map(link => link.entity_id));
  filter("Blue");
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  expect(read.mock.calls[1]?.[0]).toEqual([links[7]!.entity_id]);
  expect(section.querySelectorAll(".guide-recipes__product:not([hidden])")).toHaveLength(1);
});
