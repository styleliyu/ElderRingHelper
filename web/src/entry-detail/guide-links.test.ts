import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, GuideLink } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash, resolveRoute } from "../router";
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
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

it("presents a default skill with its scope and exact quote, opens the source without reloading", async () => {
  const { root, api, section } = await mount([base]);
  expect(section?.querySelector("h2")?.textContent).toBe("指南关联");
  expect(section?.textContent).toContain("游戏参数");
  expect(section?.textContent).toContain("自带战技");
  expect(section?.textContent).toContain("秋枝自带秋风");
  expect(section?.textContent).not.toContain("无法更换");
  expect(section?.textContent).toContain(base.qualifier_zh);
  expect(section?.querySelector("blockquote")?.textContent).toBe(base.evidence_zh);
  expect(section?.querySelector("blockquote")?.lang).toBe("zh-CN");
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
  const jump = [...root.querySelectorAll<HTMLButtonElement>(".detail-directory button")].find(b => b.textContent === "指南关联");
  jump!.click();
  expect(document.activeElement).toBe(section);
  expect(section?.classList.contains("detail-section--collapsed")).toBe(false);
});

it("keeps the incoming direction and the actual witness entry in English", async () => {
  const link: GuideLink = { ...base, ...weapon, direction: "incoming", kind: "fixed_skill",
    evidence_en: "Wind is locked to Branch." };
  const { section } = await mount([link], skill, guide, true);
  expect(section?.querySelector("h2")?.textContent).toBe("Guide links");
  expect(section?.textContent).toContain("Fixed skill");
  expect(section?.textContent).toContain("Branch has Wind as a fixed skill");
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
  expect(first?.textContent).toContain("可装配落叶");
  expect(first?.textContent).not.toMatch(/固定|自带|适用范围/);
  expect(first?.querySelector<HTMLAnchorElement>(".guide-link__source")?.hash).toContain(entryHash(ash.entity_id));
  expect(second?.textContent).toContain("仅供延伸阅读");
  expect(second?.textContent).not.toMatch(/可装配|自带|固定战技/);
  expect(second?.querySelector("h3")?.textContent).toContain(direction === "outgoing" ? "秋枝关联到秋风" : "秋风关联到落叶");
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
  expect(section?.querySelector("h3")?.textContent).toBe("白墙的战技固定为秋风，无法更换。");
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
