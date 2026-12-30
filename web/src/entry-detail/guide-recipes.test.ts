import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, GuideLink } from "../api/types";
import type { CheckedRecipe } from "../crafting-list-store";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { guideProfile } from "./guide-profile";
import { guideLinks } from "./guide-links";
import { checkedGuideRecipe } from "./guide-link-data";
import { recipeCalculator } from "./guide-recipes";
import { mountEntryDetailPage } from "./page";

const dataset: DatasetChoice = { id: "autumn-guide", label: "秋色", scope: "excerpt", available: true };
const arrow = { entity_id: "er:consumable:autumn-guide-arrow", entity_type: "consumable", name_zh: "秋箭", name_en: "Autumn Arrow" };
const branch = { entity_id: "er:material:autumn-guide-branch", entity_type: "material", name_zh: "银枝", name_en: "Silver Branch" };
const feather = { entity_id: "er:material:autumn-guide-feather", entity_type: "material", name_zh: "羽毛", name_en: "Feather" };
const book = { entity_id: "er:item:autumn-guide-cookbook-1", entity_type: "item", name_zh: "制作笔记【1】", name_en: "Cookbook [1]" };
const first: GuideLink = {
  ...branch, kind: "crafting_ingredient", direction: "outgoing", source_type: "mod_guide",
  evidence_id: arrow.entity_id, evidence_zh: "秋箭 ×50 ← 银枝 ×2 + 羽毛 ×3",
  evidence_en: "Autumn Arrow ×50 ← Silver Branch ×2 + Feather ×3",
  qualifier_zh: "×2", qualifier_en: "×2", recipe: { output_quantity: 50, ingredient_quantity: 2 },
};
const second: GuideLink = {
  ...first, ...feather, qualifier_zh: "×3", qualifier_en: "×3", recipe: { output_quantity: 50, ingredient_quantity: 3 },
};
const unlock: GuideLink = {
  ...book, kind: "recipe_unlock", direction: "outgoing", source_type: "mod_guide",
  evidence_id: arrow.entity_id, evidence_zh: "取得制作笔记【1】后解锁。", evidence_en: "Unlock with Cookbook [1].",
  qualifier_zh: null, qualifier_en: null,
};

function detailFor(links: GuideLink[], current = arrow) {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  Object.assign(detail.entry, current, { detail_kind: current.entity_type, aliases: [], description: first.evidence_zh });
  detail.sections = detail.sections.filter(section => section.kind === "overview");
  detail.links = { self: "#", legacy_entity: "#" };
  detail.guide_links = links;
  detail.image = null;
  return detail;
}

function render(links: GuideLink[], current = arrow) {
  const showExcerpt = vi.fn();
  const section = guideLinks(detailFor(links, current), dataset.id, showExcerpt)!;
  document.body.append(section);
  return { section, showExcerpt };
}

function enter(input: HTMLInputElement, value: string) {
  input.value = value;
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  dispose = undefined;
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

it("rounds up from a target, preserves the order in the citation and links to the cookbook", () => {
  history.replaceState(null, "", "/ui/?dataset=autumn-guide&datasets=eldenring,autumn-guide" + entryHash(arrow.entity_id));
  const { section, showExcerpt } = render([second, first, unlock, first]);
  expect(section.querySelector("h2")?.textContent).toBe("制作配方");
  expect(section.querySelector(".guide-recipe__yield strong")?.textContent).toBe("×50");
  const input = section.querySelector("input")!;
  const result = section.querySelector(".guide-recipe__result")!;
  const totals = () => [...section.querySelectorAll(".guide-recipe__total")].map(cell => cell.textContent);
  expect(input.value).toBe("50");
  expect(totals()).toEqual(["×2", "×3"]);
  enter(input, "51");
  expect(result.textContent).toBe("需要 2 批 · 实际产出 100 · 多出 49");
  expect(totals()).toEqual(["×4", "×6"]);
  enter(input, "100");
  expect(result.textContent).toBe("需要 2 批 · 实际产出 100");
  enter(input, "101");
  expect(totals()).toEqual(["×6", "×9"]);
  section.querySelector<HTMLButtonElement>(".guide-recipe__toolbar button")!.click();
  expect(input.value).toBe("50");
  expect(document.activeElement).toBe(input);
  const links = [...section.querySelectorAll<HTMLAnchorElement>(".guide-recipe__link")];
  expect(links.map(a => a.hash)).toEqual([branch, feather, book].map(x => entryHash(x.entity_id)));
  expect(links.every(a => a.search === location.search)).toBe(true);
  expect(section.querySelectorAll(".guide-link__evidence")).toHaveLength(2);
  const source = section.querySelector("details")!;
  expect(source.open).toBe(false);
  source.querySelector("summary")!.click();
  expect(source.querySelector("blockquote")?.textContent).toBe(first.evidence_zh);
  source.querySelector("a")!.click();
  expect(showExcerpt).toHaveBeenCalledOnce();
});

it("omits only the exact recipe row covered by a complete calculator", () => {
  const detail = detailFor([first, second]);
  const fact = { label_zh: "制作配方", label_en: "Recipe", value_zh: first.evidence_zh, value_en: first.evidence_en };
  detail.mod_item = {
    ...detail.mod_item, facts: [fact], summary_zh: "说明", summary_en: "Notes", sources: [],
  };
  const row = () => guideProfile(detail, dataset.id).overview.querySelector(".mod-facts dd")?.textContent;
  expect(row()).toBeUndefined();
  fact.value_zh += "。";
  expect(row()).toBe(fact.value_zh);
  fact.value_zh = first.evidence_zh;
  detail.guide_links = [first];
  expect(row()).toBe(fact.value_zh);
});

it("copies a localized shopping list and explains a denied clipboard", async () => {
  const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error("denied"));
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  setLocale("en", false);
  const { section } = render([first, second, unlock]);
  expect(section.textContent).not.toMatch(/秋箭|羽毛|银枝|笔记/);
  const copy = section.querySelector<HTMLButtonElement>(".guide-recipe__footer button")!;
  const status = section.querySelector(".guide-recipe__footer small")!;
  expect(section.querySelector(".guide-recipe__result")?.textContent).toBe("1 batch · Makes 50");
  enter(section.querySelector("input")!, "149");
  expect(section.querySelector(".guide-recipe__result")?.textContent).toBe("3 batches · Makes 150 · 1 extra");
  copy.click();
  await vi.waitFor(() => expect(status.textContent).toBe("Ingredients copied"));
  expect(writeText).toHaveBeenCalledWith("Autumn Arrow ×150 · 3 batches\nSilver Branch ×6\nFeather ×9");
  copy.click();
  await vi.waitFor(() => expect(status.textContent).toContain("manually"));
});

it.each(["success", "denied", "edit"])("ignores a delayed clipboard result after a later %s with the same list", async scenario => {
  let finish!: () => void;
  const writeText = vi.fn().mockImplementationOnce(() => new Promise<void>((resolve, reject) => {
    finish = scenario === "denied" ? resolve : () => reject(new Error("denied"));
  }));
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  const { section } = render([first, second]);
  const copy = section.querySelector<HTMLButtonElement>(".guide-recipe__footer button")!;
  const status = section.querySelector(".guide-recipe__footer small")!;
  copy.click();
  if (scenario === "edit") {
    const input = section.querySelector("input")!;
    enter(input, "51");
    enter(input, "50");
  } else {
    if (scenario === "denied") writeText.mockRejectedValueOnce(new Error("denied"));
    else writeText.mockResolvedValueOnce(undefined);
    copy.click();
    await vi.waitFor(() => expect(status.textContent).toContain(scenario === "denied" ? "手动复制" : "已复制"));
    expect(writeText.mock.calls[1]).toEqual(writeText.mock.calls[0]);
  }
  const latest = status.textContent;
  finish();
  await Promise.resolve();
  expect(status.textContent).toBe(latest);
});

it("clears stale totals and disables copying on invalid or unsafe inputs", () => {
  const { section } = render([first, second]);
  const input = section.querySelector("input")!;
  const copy = section.querySelector<HTMLButtonElement>(".guide-recipe__footer button")!;
  for (const value of ["", "0", "-1", "1.5", "1e2", "9007199254740991", "9007199254740992"]) {
    enter(input, value);
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(copy.disabled).toBe(true);
    expect(section.querySelector(".guide-recipe__total")?.textContent).toBe("—");
  }
  enter(input, "1");
  expect(copy.disabled).toBe(false);
  expect(section.querySelector(".guide-recipe__result")?.textContent).toBe("需要 1 批 · 实际产出 50 · 多出 49");
});

it.each(["guide", "game"])("restores only the inventory switch for the same visit, build and product (%s)", mode => {
  const detail = detailFor([first, second]);
  const guide = checkedGuideRecipe(detail, dataset.id)!;
  const recipe: CheckedRecipe = mode === "guide" ? guide : {
    entry: { ...detail.entry, entity_id: "er:goods:8" }, dataset: "eldenring", build_id: "test",
    recipeId: "8", requiresNote: false, rows: [{ link: branch, input: 2, output: 50 }],
  };
  const mount = (view = recipe) => {
    const panel = recipeCalculator(view);
    document.body.replaceChildren(panel);
    return panel.querySelector<HTMLInputElement>(".guide-recipe__subtract input")!;
  };
  history.replaceState({ p10Navigation: 971 }, "");
  const toggle = mount();
  expect(toggle.checked).toBe(false);
  toggle.click();
  enter(document.querySelector(".guide-recipe__target input")!, "73");
  enter(document.querySelector(".guide-recipe__inventory input")!, "31");
  expect(mount().checked).toBe(true);
  expect(document.querySelector<HTMLInputElement>(".guide-recipe__target input")!.value).toBe("50");
  expect(document.querySelector<HTMLInputElement>(".guide-recipe__inventory input")!.value).toBe("");
  expect(history.state).toEqual({ p10Navigation: 971 });
  expect(mount({ ...guide, dataset: "other", build_id: recipe.build_id, entry: recipe.entry }).checked).toBe(false);
  expect(mount({ ...recipe, build_id: "other" }).checked).toBe(false);
  expect(mount({ ...recipe, entry: { ...recipe.entry, entity_id: "other" } }).checked).toBe(false);
  history.replaceState({ p10Navigation: 972 }, "");
  expect(mount().checked).toBe(false);
  history.replaceState({ p10Navigation: 971 }, "");
  const restored = mount();
  expect(restored.checked).toBe(true);
  restored.click();
  expect(mount().checked).toBe(false);
});

it("optionally subtracts inventory without changing the recipe or copying items already on hand", () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  const { section } = render([first, second]);
  const toggle = section.querySelector<HTMLInputElement>('input[type="checkbox"]')!;
  const copy = section.querySelector<HTMLButtonElement>(".guide-recipe__footer button")!;
  const [silver, feathers] = section.querySelectorAll<HTMLInputElement>(".guide-recipe__inventory input");
  expect(silver!.disabled).toBe(true);
  enter(section.querySelector("input")!, "70");
  toggle.click();
  expect(silver!.disabled).toBe(false);
  expect(silver!.getAttribute("aria-label")).toBe("已有银枝");
  enter(silver!, "6");
  enter(feathers!, "2");
  expect(section.querySelector(".guide-recipe__total")?.textContent).toBe("×4");
  expect([...section.querySelectorAll(".guide-recipe__inventory span")].map(el => el.textContent)).toEqual(["已备齐", "尚缺 ×4"]);
  copy.click();
  expect(writeText).toHaveBeenCalledWith("秋箭 ×100 · 需要 2 批 · 尚缺材料\n羽毛 ×4");
  enter(feathers!, "6");
  expect(copy.disabled).toBe(true);
  expect(section.querySelector(".guide-recipe__footer small")?.textContent).toBe("材料已备齐");
  enter(feathers!, "-1");
  expect(feathers!.getAttribute("aria-invalid")).toBe("true");
  expect(copy.disabled).toBe(true);
  enter(feathers!, "");
  expect(copy.disabled).toBe(false);
  toggle.click();
  copy.click();
  expect(writeText).toHaveBeenLastCalledWith("秋箭 ×100 · 需要 2 批\n银枝 ×4\n羽毛 ×6");
});

it("exposes cited targets without computing from missing, conflicting or partial amounts", () => {
  const cases: GuideLink[][] = [
    [first], [first, { ...second, recipe: null }],
    [first, { ...second, recipe: { output_quantity: 50, ingredient_quantity: -3 } }],
    [first, { ...second, recipe: { output_quantity: 40, ingredient_quantity: 3 } }],
    [first, { ...second, qualifier_zh: "×4" }],
    [first, { ...second, evidence_en: "Autumn Arrow ×50 ← Silver Branch ×3 + Feather ×3" }],
    [first, second, { ...first, name_zh: "木枝" }],
    [first, second, { ...first, evidence_en: "" }],
    [first, second, { ...first, entity_id: "er:material:winter-guide-branch" }],
  ];
  for (const links of cases) {
    const { section } = render(links);
    expect(section.querySelector(".guide-recipes__incomplete")?.textContent).toBe("材料或数量待确认，暂不估算。");
    expect(section.querySelector("table, input, button")).toBeNull();
    expect(section.querySelector("blockquote")?.textContent).toBe(first.evidence_zh);
    expect(section.querySelector(".guide-recipe__link")?.textContent).toBe(branch.name_zh);
  }
});

it("excludes unsupported endpoints, unverified witnesses and a cookbook with a numeric edge", () => {
  const links: GuideLink[] = [
    { ...first, entity_type: "weapon", entity_id: "er:weapon:autumn-guide-bow" },
    { ...first, evidence_id: first.entity_id }, { ...unlock, ...branch },
    { ...unlock, recipe: first.recipe }, { ...first, entity_id: "er:material:winter-guide-branch" },
  ];
  expect(guideLinks(detailFor(links), dataset.id, vi.fn())).toBeNull();
  expect(guideLinks(detailFor([first, second]), "winter-guide", vi.fn())).toBeNull();
});

it("keeps separate breakdown options in related reading even beside an actual recipe", () => {
  const option: GuideLink = { ...first, kind: "related", recipe: null, evidence_zh: "银枝 ×1 → 秋箭 ×9",
    evidence_en: "Silver Branch ×1 → Autumn Arrow ×9", qualifier_en: null, qualifier_zh: null, evidence_id: branch.entity_id };
  expect(render([option]).section.querySelector(".guide-recipes")).toBeNull();
  const { section } = render([first, option, second]);
  expect(section.querySelectorAll("tbody tr:not([hidden])")).toHaveLength(2);
  expect(section.querySelector(".guide-link blockquote")?.textContent).toBe(option.evidence_zh);
});

it("filters a large number of incoming recipes by either language and jumps to the selected recipe", () => {
  setLocale("en", false);
  const links: GuideLink[] = Array.from({ length: 11 }, (_, i) => ({
    ...first, ...arrow, direction: "incoming", entity_id: arrow.entity_id + "-" + i, evidence_id: arrow.entity_id + "-" + i,
    name_zh: arrow.name_zh + i, name_en: arrow.name_en + i,
    evidence_zh: first.evidence_zh.replace(arrow.name_zh, arrow.name_zh + i),
    evidence_en: first.evidence_en.replace(arrow.name_en, arrow.name_en + i),
  }));
  const { section } = render(links, branch);
  const visible = () => [...section.querySelectorAll(".guide-recipes__product:not([hidden])")];
  expect(section.querySelector("h2")?.textContent).toBe("Used to craft");
  expect(visible()).toHaveLength(6);
  const more = section.querySelector<HTMLButtonElement>(".guide-recipes__more")!;
  expect(more.textContent).toBe("Show more items");
  const status = section.querySelector<HTMLElement>(".guide-recipes__count")!;
  expect(status.hidden).toBe(true);
  expect(status.textContent).toBe("");
  more.click();
  expect(visible()).toHaveLength(11);
  expect(more.getAttribute("aria-expanded")).toBe("true");
  expect(document.activeElement).toBe(visible()[6]!.querySelector("a"));
  more.scrollIntoView = vi.fn();
  more.focus();
  more.click();
  expect(more.scrollIntoView).toHaveBeenCalledWith({ block: "center", behavior: "instant" });
  expect(visible()).toHaveLength(6);
  more.dispatchEvent(new MouseEvent("click", { detail: 1 }));
  expect(document.activeElement).toBe(visible()[6]!.querySelector("a"));
  vi.stubGlobal("scrollY", 2000);
  vi.stubGlobal("scrollTo", vi.fn());
  more.getBoundingClientRect = () => new DOMRect(0, more.getAttribute("aria-expanded") === "true" ? 312 : -1240, 95, 44);
  more.focus();
  more.click();
  expect(window.scrollTo).toHaveBeenCalledWith({ top: 448, behavior: "instant" });
  expect(document.activeElement).toBe(more);
  expect(visible()).toHaveLength(6);
  const input = section.querySelector("input")!;
  enter(input, "秋箭９");
  expect(more.hidden).toBe(true);
  expect(visible()).toHaveLength(1);
  const target = visible()[0]!.querySelector<HTMLAnchorElement>(".guide-recipe__link")!;
  expect(target.hash).toBe(entryHash(arrow.entity_id + "-9") + "?anchor=section-guide-links");
  expect(target.textContent).toBe("Autumn Arrow9");
  expect(visible()[0]!.querySelector(".guide-recipes__ratio")?.textContent).toBe("Uses ×2 · Makes ×50 per batch");
  enter(input, "ARROW8");
  expect(visible()[0]!.textContent).toContain("Autumn Arrow8");
  enter(input, "missing");
  expect(visible()).toHaveLength(0);
  expect(status.textContent).toBe("No matching items.");
  expect(status.hidden).toBe(false);
  enter(input, "");
  expect(status.hidden).toBe(true);
  expect(visible()).toHaveLength(6);
});

it("lists cookbook unlocks and uncertain reverse matches without assuming any quantities", () => {
  const unlocked: GuideLink = { ...unlock, ...arrow, direction: "incoming" };
  const { section } = render([unlocked], book);
  expect(section.querySelector("h2")?.textContent).toBe("解锁配方");
  expect(section.querySelector(".guide-recipe__link")?.textContent).toBe(arrow.name_zh);
  expect(section.querySelector(".guide-recipes__ratio, table")).toBeNull();
  const incoming: GuideLink = { ...first, ...arrow, direction: "incoming" };
  const conflict = render([incoming, { ...incoming, recipe: null }], branch).section;
  expect(conflict.querySelectorAll(".guide-recipe__link")).toHaveLength(1);
  expect(conflict.querySelector(".guide-recipes__ratio")).toBeNull();
  const mismatch = render([{ ...incoming, evidence_en: incoming.evidence_en.replace("Feather ×3", "Feather ×2") }], branch);
  expect(mismatch.section.querySelector(".guide-recipes__ratio")).toBeNull();
});

it("hydrates verified material thumbnails for this build only, never citing an image as evidence", async () => {
  const detail = detailFor([first, second, unlock]);
  const thumb = { url: "/datasets/autumn-guide/media/entry-images/ei-1234567890abcdef/thumb/10000.webp", width: 80, height: 80 };
  const summary = { entity_id: branch.entity_id, image: { thumbnail: thumb, detail: thumb } };
  const api = {
    datasetId: dataset.id, entryDetail: vi.fn().mockResolvedValue(detail),
    entrySummaries: vi.fn().mockResolvedValue(new Map([[branch.entity_id, summary]])),
  };
  const root = document.createElement("main");
  document.body.append(root);
  dispose = mountEntryDetailPage(root, {
    api: api as unknown as ApiClient, entityId: arrow.entity_id,
    guide: { ...dataset, mod_collection: { items: 4, with_facts: 4, illustrated: 1 } },
    query: new URLSearchParams({ anchor: "section-guide-links" }), navigate: vi.fn(), currentUrl: () => location.href,
  });
  await vi.waitFor(() => expect(root.querySelector(".guide-recipe__link img")?.getAttribute("src")).toBe(thumb.url));
  expect(root.querySelectorAll(".guide-links img")).toHaveLength(1);
  expect(root.querySelector(".guide-link__evidence img")).toBeNull();
  expect(document.activeElement).toBe(root.querySelector(".guide-links"));
  expect(api.entrySummaries).toHaveBeenCalledWith(
    [branch.entity_id, feather.entity_id, book.entity_id], expect.any(AbortSignal), detail.build_id,
  );
});
