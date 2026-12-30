import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, EntryDetailResponse, ModItem, ModItemFact } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { entryEdition, shareUrl } from "./entry-controls";
import { guideProfile } from "./guide-profile";
import { mountEntryDetailPage } from "./page";

const dataset: DatasetChoice = { id: "autumn-guide", label: "秋色", label_en: "Autumn", scope: "excerpt", available: true };
const entityId = "er:weapon:autumn-guide-branch";
const item: ModItem = {
  summary_zh: "重击后接翻滚可拉开距离。", summary_en: "Roll after a heavy attack to disengage.",
  facts: [
    { label_zh: "战技", label_en: "Skill", value_zh: "秋风", value_en: "Autumn Wind" },
    { label_zh: "消耗", label_en: "FP cost", value_zh: "0", value_en: "0" },
  ],
  sources: [{ url: "https://docs.example.org/branch", revision: "1.4", locator: "Autumn branch" }],
  image_url: "https://docs.example.org/branch/art",
};

function entry(): EntryDetailResponse {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
  detail.entry = {
    ...detail.entry, entity_id: entityId, name_zh: "秋枝", name_en: "Branch",
    aliases: ["秋枝", "Ｂｒａｎｃｈ", "冬枝", "冬·枝", "枝条"],
    description: "旧版秋枝的战技为秋风。",
  };
  detail.image = {
    thumbnail: { url: "/datasets/autumn-guide/media/mod/thumb.webp", width: 320, height: 180 },
    detail: { url: "/datasets/autumn-guide/media/mod/detail.webp", width: 1280, height: 720 },
  };
  detail.sections = [
    { kind: "overview", availability: "available", data: {}, context: {},
      source_refs: [{ source_id: "private", url: "https://docs.example.org/guide", revision: "1.2" }] },
    { kind: "evidence", availability: "available", context: {}, source_refs: [], data: { items: [
      { language: "en", owner_entity_id: entityId, text: "Branch\n\nThe original skill was Autumn Wind." },
    ] } },
  ];
  detail.links = { self: "#", legacy_entity: "#" };
  detail.guide_links = [{
    kind: "related", direction: "outgoing", entity_id: "er:skill:autumn-guide-wind", entity_type: "skill",
    name_zh: "秋风", name_en: "Autumn Wind", source_type: "mod_guide", evidence_id: entityId,
    evidence_zh: "旧版秋枝的战技为秋风。", evidence_en: "The original skill was Autumn Wind.",
    qualifier_zh: null, qualifier_en: null,
  }];
  detail.mod_item = structuredClone(item);
  return detail;
}

let dispose: (() => void) | undefined;
it("renders public fields only at matching language offsets and keeps a verified skill link", () => {
  const detail = entry();
  delete detail.mod_item;
  const intro = "🌙月色。";
  const text = intro + " 拾取后使用。 秋风 重量 3.5 属性 火 获取 捡取。";
  detail.entry.description = text;
  detail.guide_layout = { zh: { intro_end: intro.length, note_ends: [text.indexOf(" 秋风"), text.indexOf(" 重量")], rows: [
    [text.indexOf("重量"), text.indexOf(" 3.5"), text.indexOf(" 属性")],
    [text.indexOf("属性"), text.indexOf(" 火"), text.indexOf(" 获取")],
    [text.indexOf("获取"), text.indexOf(" 捡取"), text.length],
  ] } };
  detail.guide_links![0] = {
    ...detail.guide_links![0]!, kind: "default_skill", evidence_zh: "秋风", evidence_en: "Autumn Wind",
  };
  const { overview } = guideProfile(detail, dataset.id);
  expect(texts(overview, ".detail-description")).toEqual([intro, "拾取后使用。"]);
  expect(texts(overview, "dd")).toEqual(["秋风", "3.5", "火", "捡取。"]);
  expect(overview.querySelector("dd a")?.getAttribute("href")).toBe(entryHash(detail.guide_links![0]!.entity_id));
  setLocale("en", false);
  expect(guideProfile(detail, dataset.id).overview.querySelector("dl")).toBeNull();
});

it("reads UTF-16 field ranges without losing decimals, author punctuation or a final single character", () => {
  const detail = entry();
  delete detail.mod_item;
  const text = "Moon 🌙. Base weight 3.0 Skill notes Wait... Bonus 🌠. Uses 0";
  detail.sections[1]!.data = { items: [{ language: "en", owner_entity_id: entityId, text }] };
  detail.guide_layout = { en: { intro_end: 8, note_ends: [], rows: [
    [9, 20, 24], [25, 36, 44], [45, 50, 54], [55, 59, 61],
  ] } };
  setLocale("en", false);
  const { overview } = guideProfile(detail, dataset.id);
  expect(texts(overview, ".detail-description")).toEqual(["Moon 🌙."]);
  expect(texts(overview, "dt")).toEqual(["Base weight", "Skill notes", "Bonus", "Uses"]);
  expect(texts(overview, "dd")).toEqual(["3.0", "Wait...", "🌠.", "0"]);
  expect(texts(overview, ".detail-description, dt, dd").join(" ")).toBe(text);
});

function publicQuotes(zh: string[], en: string[]) {
  const detail = entry();
  delete detail.mod_item;
  const paragraph = (intro: string, notes: string[]) => {
    let text = intro;
    const note_ends = notes.map(note => (text += " " + note).length);
    return { text, layout: { intro_end: intro.length, note_ends, rows: [] } };
  };
  const chinese = paragraph("🌙月色。", zh);
  const english = paragraph("Moonlight.", en);
  detail.entry.description = chinese.text;
  detail.sections[1]!.data = { items: [
    { language: "en", owner_entity_id: entityId, text: english.text },
  ] };
  detail.guide_layout = { zh: chinese.layout, en: english.layout };
  detail.guide_links![0] = {
    ...detail.guide_links![0]!, kind: "fixed_skill", evidence_zh: "秋风", evidence_en: "Autumn Wind",
  };
  return detail;
}

it("links a single verified skill anywhere in the notes without a field table, in either language", () => {
  const detail = publicQuotes(["夜🌙", "秋风", "沿路走。"], ["Autumn Wind", "Night 🌙", "Follow the path."]);
  const zh = guideProfile(detail, dataset.id).overview;
  expect(texts(zh, ".detail-description")).toEqual(["🌙月色。", "夜🌙", "沿路走。"]);
  expect(texts(zh, "dt, dd a")).toEqual(["固定战技", "秋风"]);
  setLocale("en", false);
  const en = guideProfile(detail, dataset.id).overview;
  expect(texts(en, ".detail-description")).toEqual(["Moonlight.", "Night 🌙", "Follow the path."]);
  expect(texts(en, "dt, dd a")).toEqual(["Fixed skill", "Autumn Wind"]);
  expect(en.querySelector("dd a")?.getAttribute("href")).toBe(entryHash(detail.guide_links![0]!.entity_id));
});

it.each(["duplicate", "qualified", "other owner", "different translation", "second skill", "shared quote"])(
  "keeps all notes as prose when a skill cannot be attributed unambiguously (%s)", reason => {
    const notes = reason === "duplicate" ? ["秋风", "沿路走。", "秋风"] : ["沿路走。", "秋风"];
    const detail = publicQuotes(notes, ["Autumn Wind"]);
    const link = detail.guide_links![0]!;
    switch (reason) {
      case "qualified": link.qualifier_zh = "一阶"; link.qualifier_en = "First tier"; break;
      case "other owner": link.evidence_id = link.entity_id; break;
      case "different translation": link.evidence_en = "A different skill"; break;
      case "second skill":
        detail.guide_links!.push({
          ...link, kind: "default_skill", entity_id: "er:skill:autumn-guide-other",
          evidence_zh: "沿路走。", evidence_en: "Follow the path.", qualifier_zh: "一阶", qualifier_en: "First tier",
        });
        break;
      case "shared quote":
        detail.guide_links!.push({ ...link, kind: "related", entity_id: "er:skill:autumn-guide-other" });
        break;
    }
    const { overview } = guideProfile(detail, dataset.id);
    expect(texts(overview, ".detail-description")).toEqual(["🌙月色。", ...notes]);
    expect(overview.querySelector("dl")).toBeNull();
  },
);

it.each([
  ["legacy pairs", [[7, 9], [15, 17]]],
  ["mixed tuples", [[7, 9, 14], [15, 17]]],
  ["extra coordinate", [[7, 9, 14, 15], [15, 17, 23]]],
  ["stale first start", [[8, 9, 14], [15, 17, 23]]],
  ["missing separator", [[7, 9, 13], [14, 17, 23]]],
  ["gap between rows", [[7, 9, 14], [16, 17, 23]]],
  ["overlapping rows", [[7, 9, 14], [10, 17, 23]]],
  ["split inside a label", [[7, 9, 14], [15, 16, 23]]],
  ["empty value", [[7, 9, 14], [15, 17, 18]]],
  ["truncated last value", [[7, 9, 14], [15, 17, 19]]],
  ["end beyond the body", [[7, 9, 14], [15, 17, 24]]],
  ["unconsumed text after notes", []],
])("keeps the complete public guide paragraph for %s", (_, rows) => {
  const detail = entry();
  delete detail.mod_item;
  detail.entry.description = "说明。 秋风 重量 3.0. 获取 去 小屋.";
  detail.guide_layout = { zh: { intro_end: 3, note_ends: [6], rows: rows as [number, number, number][] } };
  const { overview } = guideProfile(detail, dataset.id);
  expect(texts(overview, ".detail-description")).toEqual([detail.entry.description]);
  expect(overview.querySelector("dl")).toBeNull();
});

async function mount(detail: EntryDetailResponse, guide: DatasetChoice | null = dataset, anchor = "") {
  const api = { datasetId: guide?.id ?? "eldenring", entryDetail: vi.fn().mockResolvedValue(detail) };
  const root = document.createElement("main");
  document.body.append(root);
  dispose = mountEntryDetailPage(root, {
    api: api as unknown as ApiClient, guide: guide ?? undefined, entityId,
    query: new URLSearchParams({ anchor }), navigate: vi.fn(), currentUrl: () => location.href,
    entryFeedbackEnabled: false,
  });
  await vi.waitFor(() => expect(root.querySelector("h1")).not.toBeNull());
  return root;
}

afterEach(() => {
  dispose?.();
  setLocale("zh", false);
  vi.unstubAllGlobals();
  history.replaceState(null, "", "/ui/#/search");
});

it("shows the wide artwork and player summary, and reopens the exact cited excerpt on request", async () => {
  const root = await mount(entry());
  const rich = root.querySelector(".entry-heading--wide")!;
  expect(rich.querySelector("img")?.getAttribute("src")).toBe("/datasets/autumn-guide/media/mod/detail.webp");
  expect(rich.querySelector(".detail-description")?.textContent).toBe(item.summary_zh);
  const aliases = rich.querySelector<HTMLDetailsElement>(".entry-aliases")!;
  expect(aliases.open).toBe(false);
  expect(aliases.textContent).toContain("冬枝、枝条");
  expect(aliases.textContent).not.toMatch(/冬·枝|Ｂｒａｎｃｈ|秋枝/);
  expect([...root.querySelectorAll(".mod-facts dd")].map(node => node.textContent)).toEqual(["秋风", "0"]);
  const archive = root.querySelector<HTMLDetailsElement>("#guide-excerpt")!;
  expect(archive.open).toBe(false);
  expect(archive.textContent).toContain("旧版秋枝的战技为秋风。");
  expect(archive.querySelector("a")?.href).toBe("https://docs.example.org/guide");
  const sources = root.querySelector<HTMLDetailsElement>(".guide-profile > .guide-sources")!;
  expect(sources.open).toBe(false);
  expect([...sources.querySelectorAll("a")].map(link => link.href)).toEqual([item.sources[0]!.url, item.image_url]);
  root.querySelector<HTMLButtonElement>(".guide-profile .section-collapse-toggle")!.click();
  root.querySelector<HTMLAnchorElement>(".guide-link__source")!.click();
  expect(archive.open).toBe(true);
  expect(document.activeElement).toBe(archive);
  expect(root.querySelector(".guide-profile")?.classList.contains("detail-section--collapsed")).toBe(false);
  rich.querySelector("img")!.dispatchEvent(new Event("error"));
  expect(root.querySelector(".entry-picture")).toBeNull();
  expect(root.querySelector(".entry-heading--illustrated")).toBeNull();
  expect(root.querySelector(".mod-facts")).not.toBeNull();
});

it("uses English facts and opens the original English passage for a copied quote", async () => {
  setLocale("en", false);
  const root = await mount(entry(), dataset, "guide-excerpt");
  expect(root.querySelector(".entry-heading .detail-description")?.textContent).toBe(item.summary_en);
  expect(root.querySelector(".mod-facts")?.textContent).toContain("SkillAutumn Wind");
  expect(root.querySelector(".mod-facts")?.textContent).not.toMatch(/战技|消耗|秋风/);
  const archive = root.querySelector<HTMLDetailsElement>("details.guide-excerpt")!;
  expect(archive.open).toBe(true);
  expect(archive.querySelector("p")?.textContent).toBe("The original skill was Autumn Wind.");
  expect(document.activeElement).toBe(archive);
});

it("merges identical excerpts and links while keeping source URLs local to the correct item", async () => {
  const detail = entry();
  detail.entry.description = item.summary_zh;
  detail.image = null;
  const mod = detail.mod_item!;
  mod.facts.push(item.facts[0]!, { ...item.facts[1]!, value_zh: " " });
  mod.sources.push(item.sources[0]!, { url: "javascript:alert(1)", revision: "private", locator: "" },
    { url: "https://docs.example.org/guide", revision: "1.2", locator: "D:/local-path" });
  const root = await mount(detail);
  expect(root.querySelectorAll(".detail-description")).toHaveLength(1);
  expect(root.querySelectorAll(".mod-facts dd")).toHaveLength(2);
  expect(root.querySelectorAll(".guide-sources a")).toHaveLength(2);
  expect(root.querySelector(".guide-excerpt")?.textContent).toContain(item.summary_zh);
  expect(root.textContent).not.toMatch(/private|local-path|配图/);
});

it("omits the Mod panel from ordinary entries and ignores empty facts", async () => {
  const detail = entry();
  detail.mod_item!.facts = [];
  const root = await mount(detail, null);
  expect(root.querySelector(".mod-facts, .guide-sources, .guide-links, .guide-excerpt")).toBeNull();
  expect(root.textContent).not.toContain(item.summary_zh);
});

it("copies only the active dataset, language and shareable entry controls even after a change", async () => {
  const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error("denied"));
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  setLocale("en", false);
  const root = await mount(entry());
  history.replaceState(null, "", "/ui/?dataset=autumn-guide&other=private" + entryHash(entityId)
    + "?affinity=keen&upgrade=10&anchor=guide-excerpt&extra=private");
  const button = root.querySelector<HTMLButtonElement>(".entry-share button")!;
  button.click();
  await vi.waitFor(() => expect(root.querySelector(".entry-share [role=status]")?.textContent).toBe("Link copied"));
  const copied = new URL(writeText.mock.calls[0]![0]);
  expect(copied.search).toBe("?dataset=autumn-guide&lang=en");
  expect(copied.hash).toBe(entryHash(entityId) + "?upgrade=10&affinity=keen&anchor=guide-excerpt");
  button.click();
  await vi.waitFor(() => expect(root.querySelector(".entry-share [role=status]")?.textContent).toContain("address bar"));
});

it("keeps the player instructions separate from the generated retrieval text", async () => {
  const detail = entry();
  const quote = detail.guide_links![0]!.evidence_zh;
  detail.entry.description = item.summary_zh + " " + quote + " 战技 秋风. 消耗 0.";
  detail.mod_item!.facts.push(
    { label_zh: "能力需求", label_en: "Requirements", value_zh: "力气 12", value_en: "STR 12" },
    { label_zh: "获取方式", label_en: "Acquisition", value_zh: "渡口商人", value_en: "Merchant at the ford" },
  );
  detail.mod_item!.sources[0]!.locator = "00:09 · 获取路线";
  const root = await mount(detail, {
    ...dataset, label: "秋色 · Mod 图鉴", version: "26.2-guide-2026-12-26.1",
    mod_collection: { items: 3, with_facts: 2, illustrated: 1 },
  });
  expect(root.querySelector(".detail-tag--dataset")?.textContent).toBe("秋色");
  expect(root.querySelector(".entry-edition")?.textContent).toBe("v26.2");
  expect(root.querySelector(".entry-heading")?.textContent).not.toContain("2026-12-26");
  expect(root.querySelector(".entry-heading .detail-description")?.textContent).toBe(item.summary_zh);
  expect(root.querySelector("#guide-excerpt .detail-description")?.textContent).toBe(quote);
  expect(root.textContent).not.toContain("战技 秋风. 消耗 0.");
  expect(root.querySelector(".guide-sources")?.textContent).toContain("00:09 · 获取路线");
  expect([...root.querySelectorAll(".mod-facts dt")].map(el => el.textContent)).toEqual(["获取方式", "能力需求", "战技", "消耗"]);
  expect(root.querySelector<HTMLAnchorElement>(".mod-fact__target")?.hash).toBe(entryHash("er:skill:autumn-guide-wind"));
});

it("omits the archive and ambiguous fact links when no unique reference can be cited", async () => {
  const detail = entry();
  detail.entry.description = item.summary_zh + " 战技 秋风. 消耗 0.";
  const link = detail.guide_links![0]!;
  detail.guide_links = [link, link, { ...link, entity_id: "er:skill:autumn-guide-another" }];
  const root = await mount(detail);
  expect(root.querySelectorAll(".guide-link")).toHaveLength(2);
  expect(root.querySelector("details.guide-excerpt, .mod-fact__target")).toBeNull();
  expect(root.querySelector(".entry-heading .detail-description")?.textContent).toBe(item.summary_zh);
  expect(root.textContent).not.toContain("战技 秋风. 消耗 0.");
});

it.each(["zh", "en"] as const)("leaves date-only revisions out of the entry heading (%s)", async locale => {
  setLocale(locale, false);
  const guide = { ...dataset, version: "guide-2026-12-26.3" };
  const root = await mount(entry(), guide);
  expect(root.querySelector(".entry-edition")).toBeNull();
  expect(root.querySelector(".entry-heading")?.textContent).not.toContain("2026-12-26");
  expect(guide.version).toBe("guide-2026-12-26.3");
});

it("distinguishes data editions, game releases, and unbound versions", () => {
  expect(entryEdition({ ...dataset, version: "alpha-guide-2026-12-26.3" })).toBe("Alpha");
  expect(entryEdition({ ...dataset, version: "guide-2026-12-26" })).toBeNull();
  expect(entryEdition({ ...dataset, id: "eldenring", version: "1.17.1" })).toBe("v1.17.1");
  expect(entryEdition({ ...dataset, id: "convergence", version: "convergence-3.0.2.0/regulation-11711000" })).toBe("v3.0.2.0");
  expect(entryEdition({ ...dataset, release: { game: "eldenring", dataset: "other", release: "1.2" } })).toBeNull();
  expect(entryEdition({ ...dataset, version: "D:/private/path" })).toBeNull();
  const copied = new URL(shareUrl(dataset.id, entityId, entryHash(entityId) + "?upgrade_level=7&anchor=section-weapon"));
  expect(copied.hash).toBe(entryHash(entityId) + "?upgrade=7&anchor=section-weapon");
});

it("shares the selected libraries and owner without unrelated page state", () => {
  const source = "/ui/?dataset=autumn-guide&datasets=eldenring,autumn-guide,convergence&unused=hidden"
    + entryHash(entityId) + "?anchor=section-overview&other=hidden";
  const item = new URL(shareUrl(dataset.id, entityId, source));
  expect(item.searchParams.get("dataset")).toBe(dataset.id);
  expect(item.searchParams.get("datasets")).toBe("eldenring,autumn-guide,convergence");
  expect(item.hash).toBe(entryHash(entityId) + "?anchor=section-overview");
  expect(item.href).not.toContain("hidden");
  const base = new URL(shareUrl("eldenring", "er:weapon:1",
    "/ui/?datasets=autumn-guide,eldenring" + entryHash("er:weapon:1")));
  expect(base.searchParams.get("dataset")).toBe("eldenring");
  expect(base.searchParams.get("datasets")).toBe("autumn-guide,eldenring");
});

it("copies the linked relationship or both compatible skills, bound to the original edition", () => {
  const weapon = "er:weapon:10000000";
  const hero = "er:npc:110600";
  const copy = (id: string, params: URLSearchParams, owner = "eldenring") => {
    const url = shareUrl(owner, id, "/ui/?dataset=" + owner + entryHash(id) + "?" + params);
    return new URLSearchParams(new URL(url).hash.split("?")[1]);
  };
  const relation = new URLSearchParams({ anchor: "section-relations", relation: "rel:a:serves:b", edition: "p5-a" });
  const pair = new URLSearchParams({ anchor: "section-skill", edition: "p5-a", upgrade: "9" });
  pair.append("skill", "er:skill:100");
  pair.append("skill", "er:skill:801");
  expect(copy(hero, relation).get("relation")).toBe("rel:a:serves:b");
  expect(copy(weapon, pair).getAll("skill")).toEqual(pair.getAll("skill"));
  expect(copy(weapon, pair).get("upgrade")).toBe("9");
  for (const [id, params] of [[weapon, pair], [hero, relation]] as const) {
    expect(copy(id, params, "autumn-guide").has("edition")).toBe(false);
    for (const field of ["edition", "anchor", params.has("skill") ? "skill" : "relation"]) {
      const invalid = new URLSearchParams(params);
      invalid.append(field, invalid.get(field)!);
      expect(copy(id, invalid).has("edition")).toBe(false);
      invalid.delete(field);
      expect(copy(id, invalid).has("edition")).toBe(false);
    }
  }
  pair.set("record", "unrelated");
  expect(copy(weapon, pair).has("skill")).toBe(false);
});

it("shares an individual acquisition only with its edition on the original article", () => {
  const id = "er:weapon:9000000";
  const record = "er-ap:original-7";
  const param = new URLSearchParams({ anchor: "section-acquisition", record, edition: "p5-sample", term: "private" });
  const copy = (query: URLSearchParams, owner = "eldenring", target = id) => {
    const url = shareUrl(owner, target, "/ui/?dataset=" + owner + entryHash(id) + "?" + query);
    return new URLSearchParams(new URL(url).hash.split("?")[1]);
  };
  const exact = copy(param);
  expect(exact.get("record")).toBe(record);
  expect(exact.get("edition")).toBe("p5-sample");
  expect(exact.has("term")).toBe(false);
  expect(copy(param, "convergence").has("record")).toBe(false);
  expect(copy(param, "eldenring", "er:weapon:1").has("edition")).toBe(false);
  for (const field of ["record", "edition"]) {
    const duplicate = new URLSearchParams(param);
    duplicate.append(field, "invalid");
    expect(copy(duplicate).has("record")).toBe(false);
    duplicate.delete(field);
    expect(copy(duplicate).has("edition")).toBe(false);
  }
  param.set("anchor", "section-overview");
  param.set("mention", "er:place:11100");
  expect(copy(param).get("mention")).toBe("er:place:11100");
  expect(copy(param).has("record")).toBe(false);
  param.append("mention", "er:place:22200");
  expect(copy(param).has("mention")).toBe(false);
  param.set("mention", "er:place:11100");
  param.set("anchor", "section-weapon");
  expect(copy(param).has("mention")).toBe(false);
});

it("hydrates only the verified related entry icon for the active detail build", async () => {
  const detail = entry();
  const target = detail.guide_links![0]!;
  const summary = { entity_id: target.entity_id, image: detail.image };
  const api = {
    datasetId: dataset.id, entryDetail: vi.fn().mockResolvedValue(detail),
    entrySummaries: vi.fn().mockResolvedValue(new Map([[target.entity_id, summary]])),
  };
  const compareEntry = vi.fn(() => document.createElement("button"));
  const root = document.createElement("main");
  document.body.append(root);
  dispose = mountEntryDetailPage(root, {
    api: api as unknown as ApiClient, entityId, guide: { ...dataset, mod_collection: { items: 2, with_facts: 2, illustrated: 2 } },
    compareEntry, query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => location.href,
  });
  await vi.waitFor(() => expect(root.querySelector(".guide-link__target img")).not.toBeNull());
  expect(compareEntry).toHaveBeenCalledWith(entityId, "秋枝", "weapon");
  expect(api.entrySummaries).toHaveBeenCalledWith([target.entity_id], expect.any(AbortSignal), detail.build_id);
  expect(root.querySelector(".guide-link__source img")).toBeNull();
  expect(root.querySelector(".mod-fact__target img")).toBeNull();
});

function fact(label_zh: string, label_en: string, value_zh: string, value_en = value_zh): ModItemFact {
  return { label_zh, label_en, value_zh, value_en };
}

function sample(guide: string, facts: ModItemFact[], kind: EntryDetailResponse["entry"]["entity_type"] = "weapon") {
  const detail = entry();
  detail.entry.entity_type = kind;
  detail.entry.entity_id = "er:" + kind + ":" + guide + "-sample";
  detail.image = null;
  detail.guide_links = [];
  detail.mod_item!.facts = facts;
  return detail;
}

function texts(root: ParentNode, selector: string) {
  return [...root.querySelectorAll(selector)].map(el => el.textContent);
}

it.each(["zh", "en"] as const)("keeps ERTE reply dates in the source and the applicable patch in the article (%s)", locale => {
  setLocale(locale, false);
  const dataset = "erte-guide";
  const reply = fact("版本", "Version", "2026-12-13 作者回复 · 未标版号", "Author reply 2026-12-13 · patch unspecified");
  const detail = sample(dataset, [reply]);
  const source = detail.mod_item!.sources[0]!;
  source.revision = "BelgerMod · 13 Dec 2026 · no patch number in reply";
  const show = () => guideProfile(detail, dataset).overview;
  const first = show();
  expect(texts(first, ".mod-facts dd")).toEqual([locale === "zh" ? "未注明版本" : "Version not specified"]);
  expect(first.querySelector(".guide-sources")?.textContent).toContain(source.revision);
  expect(first.querySelector<HTMLDetailsElement>(".guide-sources")?.open).toBe(false);
  const patch = fact("版本", "Version", "31.2 · 日志记录，后续未核", "31.2 · Changelog, later patches not checked");
  const location = fact("地点", "Location", "波尼监牢", "Bonny Gaol");
  for (const note of [
    fact("路线依据", "Route note", "地点见作者 2026-12-13 回复，未注明游戏补丁。", "Location from the author’s 2026-12-13 reply. Patch unspecified."),
    fact("地点依据", "Location note", "地点见作者 2026-12-13 的答复，未标版号。", "Location from the author’s 2026-12-13 reply. Patch unspecified."),
  ]) {
    detail.mod_item!.facts = [patch, location, note];
    const overview = show();
    expect(texts(overview, ".mod-facts dd")).toEqual(locale === "zh"
      ? [location.value_zh, patch.value_zh] : [location.value_en, patch.value_en]);
    expect(overview.querySelector(".guide-sources")?.textContent).toContain(source.revision);
    note.value_zh += "夜间无法进入。";
    note.value_en += " Closed at night.";
    expect(show().querySelector(".mod-facts")?.textContent).toContain(locale === "zh" ? note.value_zh : note.value_en);
  }
  detail.mod_item!.facts = [reply];
  source.revision = "BelgerMod · 12 Dec 2026 · no patch number in reply";
  expect(show().querySelector(".mod-facts")?.textContent).toContain("2026-12-13");
  source.revision = "BelgerMod · 13 Dec 2026 · no patch number in reply";
  source.url = "file:///inventory";
  expect(show().querySelector(".mod-facts")?.textContent).toContain("2026-12-13");
});

it("pairs each verified shop's location with its own price and keeps the seller links in both languages", () => {
  const facts = [
    fact("商店货源 1", "Shop 1", "晨星出售，限购 2，单价 30 卢恩。", "Sold by Dawn, stock 2 at 30 runes each."),
    fact("商人位置 1", "Merchant location 1", "在桥头。", "By the bridge."),
    fact("商店货源 2", "Shop 2", "晚星出售，不限量，单价 50 卢恩。", "Sold by Eve, unlimited at 50 runes each."),
    fact("商人位置 2", "Merchant location 2", "向东入山。", "East in the hills."),
    fact("商店版本", "Inventory version", "重铸 7.1 商店清单。", "Reforged 7.1 shop inventory."),
  ];
  const data = sample("reforged-guide", facts, "item");
  Object.assign(data, { profile: "local-full", data_version: "1", schema_version: "entry-detail-v1", build_id: "b" });
  Object.assign(data.entry, { subcategory: "mod_guide", availability: "available" });
  const shops = ["Dawn", "Eve"];
  data.mod_item!.sources = shops.map(name => ({ url: "https://err.fandom.com/wiki/Merchants#" + name,
    locator: "ERR Wiki · Merchants · " + name + " · inventory 7.1", revision: "2026-01-01 · r1" }));
  data.guide_links = shops.map((name, index) => ({
    kind: "related", direction: "outgoing", entity_id: "er:npc:reforged-guide-merchant-" + name.toLowerCase(),
    entity_type: "npc", name_zh: index ? "晚星" : "晨星", name_en: name, source_type: "mod_guide",
    evidence_id: data.entry.entity_id, evidence_zh: facts[2 * index]!.value_zh, evidence_en: facts[2 * index]!.value_en,
    qualifier_zh: null, qualifier_en: null,
  }));
  const render = () => {
    const profile = guideProfile(data, "reforged-guide");
    expect([...profile.shownSellers]).toEqual(data.guide_links);
    expect(profile.overview.querySelector("dt#section-guide-links + dd .mod-fact__target")).not.toBeNull();
    return profile.overview;
  };
  for (const lang of ["zh", "en"] as const) {
    setLocale(lang, false);
    const view = render();
    expect(texts(view, "dt")).toEqual(lang === "zh" ? ["商店货源", "商店版本"] : ["Shop", "Inventory version"]);
    const key = lang === "zh" ? "value_zh" : "value_en";
    expect(texts(view, ".mod-fact--series dd")).toEqual([facts[0]![key] + facts[1]![key], facts[2]![key] + facts[3]![key]]);
    expect([...view.querySelectorAll("dd a")].map(a => a.getAttribute("href")))
      .toEqual(data.guide_links.map(link => entryHash(link.entity_id)));
  }
  facts[1]!.label_zh = "商人位置 3";
  expect(texts(render(), ".mod-fact__place")).toEqual(["East in the hills."]);
  expect(render().textContent).toContain("By the bridge.");
});

it("reads alternative recipes one per line without removing quantities or ordered step labels", () => {
  const data = sample("reforged-guide", [
    fact("可选原料 1", "Alternative inputs 1", "露珠 ×1 → 水 ×2 · 花 ×3 → 水 ×4"),
    fact("可选原料 2", "Alternative inputs 2", "冰 ×2 → 水 ×5"),
    fact("单独分解 1", "Breakdown option 1", "水 ×1 → 露珠 ×1"),
    fact("单独分解 2", "Breakdown option 2", "水 ×2 → 霜 ×3"),
    fact("第 1 个死根", "First root", "第一步"), fact("第 2 个死根", "Second root", "第二步"),
    fact("2 星效果", "2 stars", "倒地时触发"),
  ], "material");
  const { overview } = guideProfile(data, "reforged-guide");
  expect(texts(overview, "dt")).toEqual(["可选原料", "单独分解", "第 1 个死根", "第 2 个死根", "2 星效果"]);
  expect(texts(overview, ".mod-fact--series dd")).toEqual([
    "露珠 ×1 → 水 ×2", "花 ×3 → 水 ×4", "冰 ×2 → 水 ×5", "水 ×1 → 露珠 ×1", "水 ×2 → 霜 ×3",
  ]);
});

it("presents Raizan MAX attack values in upgrade order, separately from guard and skill costs", () => {
  const facts = [
    fact("武器类型", "Type", "刀"), fact("战技", "Skill", "紫电"), fact("消耗专注值", "FP cost", "25"),
    fact("装备对应", "Variant", "替换铁陨石刀"), fact("强化", "Upgrade", "失色锻造石 +10"),
    fact("基础攻击力", "Base attack", "物理 125 · 雷 125"), fact("强化后攻击力 +10", "Attack +10", "物理 306 · 雷 306"),
    fact("战灰", "Ash of War", "固定使用紫电"), fact("攻击力 +5", "Attack +5", "物理 215 · 雷 215"),
    fact("防御减伤率", "Guarded damage negation", "物理 50%"), fact("防御强度（基础／+10）", "Guard boost", "30 / 33"),
    fact("能力加成", "Attribute scaling", "基础 E"), fact("适用版本", "Version", "鬼武者 10"),
  ];
  const original = structuredClone(facts);
  const { overview } = guideProfile(sample("onimusha-guide", facts), "onimusha-guide");
  expect(texts(overview, "h3")).toEqual(["装备与招式", "攻击与强化", "防御与抗性"]);
  expect(texts(overview, "[data-group=attack] dd")).toEqual([
    "失色锻造石 +10", "物理 125 · 雷 125", "物理 215 · 雷 215", "物理 306 · 雷 306", "基础 E",
  ]);
  expect(texts(overview, "[data-group=defense] dt")).toEqual(["防御减伤率", "防御强度（基础／+10）"]);
  expect(texts(overview, "dt").slice(-1)).toEqual(["适用版本"]);
  expect(overview.querySelectorAll("dd")).toHaveLength(facts.length);
  expect(overview.querySelector("img, .mod-fact__fp-note, .guide-sources[open]")).toBeNull();
  expect(facts).toEqual(original);
});

it("sorts English shield defense independently of +12 and +25 attack values", () => {
  setLocale("en", false);
  const detail = sample("onimusha-guide", [
    fact("武器类型", "Type", "Medium Shield"), fact("战技", "Skill", "No Skill"),
    fact("防御强度 +25", "Guard boost +25", "59"), fact("基础攻击力", "Base attack", "Physical 75"),
    fact("防御强度", "Guard boost", "48"), fact("攻击力 +25", "Attack +25", "Physical 183"),
    fact("物理减伤率", "Physical negation", "86%"), fact("攻击力 +12", "Attack +12", "Physical 127"),
    fact("原版替换位置", "Replaces in base game", "Marred Wooden Shield"),
  ], "shield");
  const { overview } = guideProfile(detail, "onimusha-guide");
  expect(overview.querySelector<HTMLElement>(".mod-fact-book")?.lang).toBe("en");
  expect(texts(overview, "h3")).toEqual(["Equipment & skills", "Attack & upgrades", "Defense & resistances"]);
  expect(texts(overview, "[data-group=attack] dd")).toEqual(["Physical 75", "Physical 127", "Physical 183"]);
  expect(texts(overview, "[data-group=defense] dd")).toEqual(["86%", "48", "59"]);
  expect(texts(overview, ".mod-fact--long dt")).toContain("Replaces in base game");
});

it("keeps Silverfang's merchant and starting class together without mistaking guard controls for defense stats", () => {
  const detail = sample("clever-guide", [
    fact("招式类型", "Moveset", "剑术与魔力大剑"), fact("获取方式", "Acquisition", "铁匠伊吉或伊吉的铃珠"),
    fact("开局出身", "Starting class", "囚犯"), fact("特殊效果", "Special effect", "副手召唤魔力大剑"),
    fact("商人位置", "Merchant location", "通往城寨的道路赐福旁"), fact("双手防御", "Two-handed guard", "向前架剑撞击"),
    fact("变招", "Transition", "普通攻击后转入大剑攻击"), fact("适用版本", "Version", "整包 26.2，动作参照独立版。"),
  ]);
  const { overview } = guideProfile(detail, "clever-guide");
  expect(texts(overview, "[data-group=route] dt")).toEqual(["获取方式", "商人位置", "开局出身"]);
  expect(texts(overview, "[data-group=use] dt")).toEqual(["招式类型", "特殊效果", "双手防御", "变招"]);
  expect(texts(overview, ".mod-fact--version dd")).toEqual(["整包 26.2，动作参照独立版。"]);
});

it("pairs short acquisition and gear facts, then keeps the entire moveset in author order", () => {
  const moves = ["单手", "双手共持", "连段", "佯攻", "绕背", "格挡与腾跃", "掷镖后换刀", "烟雾弹"];
  const facts = [
    fact("招式类型", "Type", "手里剑与大刀"), fact("获取方式", "Acquisition", "购入"),
    ...moves.map((name, i) => fact(name, "Move " + i, "按 RB 后接轻击")),
    fact("商人位置", "Location", "教堂"), fact("适用版本", "Version", "动作参照独立版"),
    fact("同版参数表", "Stats", "26.2 · 仅限能力需求与重量"),
    fact("能力需求", "Requirements", "力气 16"), fact("重量", "Weight", "7.5"),
  ];
  const { overview } = guideProfile(sample("clever-guide", facts), "clever-guide");
  expect(overview.querySelector(".mod-fact-book--wide")).not.toBeNull();
  expect(texts(overview, ".mod-fact-pair h3")).toEqual(["获取与位置", "基础属性"]);
  expect(texts(overview, "[data-group=gear] dt")).toEqual(["能力需求", "招式类型", "重量"]);
  expect(texts(overview, "[data-group=moves] dt")).toEqual(moves);
  expect(overview.querySelectorAll("[data-group=moves] .guide-input")).toHaveLength(moves.length);
  expect(overview.querySelectorAll("dd")).toHaveLength(facts.length);
});

it("gives ungrouped controls enough width without expanding compact guide entries", () => {
  const facts = [
    fact("获取", "Acquisition", "商店"), fact("要求", "Requirements", "灵巧 16"),
    fact("消耗", "Cost", "10"), fact("伤害", "Damage", "物理"),
    fact("战技", "Skill", "双手持握后按 LT 接 RB 或 RT"), fact("操作", "Controls", "跑动轻击"),
    fact("连招", "Combo", "重击、轻击、轻击、重击"), fact("版本", "Version", "Alpha 0.2"),
  ];
  const render = (rows: ModItemFact[]) => guideProfile(sample("graceborne-guide", rows), "graceborne-guide").overview;
  const long = render(facts);
  expect(long.querySelector(".mod-fact-book--wide")).not.toBeNull();
  expect(long.querySelectorAll(".mod-fact-group")).toHaveLength(1);
  expect(long.querySelectorAll("dd")).toHaveLength(facts.length);
  expect(render(facts.slice(0, 4)).querySelector(".mod-fact-book--wide")).toBeNull();
});

it("keeps a remembrance exchange together and separates past fixes from current controls", () => {
  const facts = [
    fact("追忆来源", "Boss", "首领"), fact("兑换方式", "Trade", "向恩雅兑换"),
    fact("所需追忆", "Required", "追忆"), fact("战技", "Skill", "炽焰爪"),
    fact("普通攻击", "Normal attack", "1.3.2 已修复挥击时无法命中的问题。", "Fixed in 1.3.2."),
    fact("武器类型", "Weapon type", "特大剑"), fact("交易修复", "Exchange fix", "1.5.0 已修复无法兑换的问题。"),
    fact("适用版本", "Version", "1.5.0"),
  ];
  const detail = sample("age-of-night-guide", facts);
  const { overview } = guideProfile(detail, "age-of-night-guide");
  expect(texts(overview, "[data-group=route] dt")).toEqual(["追忆来源", "兑换方式", "所需追忆"]);
  expect(texts(overview, "[data-group=version] dt")).toEqual(["普通攻击", "交易修复", "适用版本"]);
  setLocale("en", false);
  expect(texts(guideProfile(detail, "age-of-night-guide").overview, "[data-group=version] dt"))
    .toEqual(["Normal attack", "Exchange fix", "Version"]);
});

it("keeps quest choices in source order and outside combat details", () => {
  const detail = sample("onimusha-guide", [
    fact("佩戴效果", "Effect", "提升祷告威力"), fact("重量", "Weight", "1.0"),
    fact("先取玄武戒指", "First ring", "第一步"), fact("沿途对话", "Along the way", "第二步"),
    fact("金色召唤符", "Gold sign", "分支一"), fact("红色召唤符", "Red sign", "分支二"),
    fact("适用版本", "Version", "鬼武者 10"),
  ], "talisman");
  const { overview } = guideProfile(detail, "onimusha-guide");
  expect(texts(overview, "[data-group=steps] dd")).toEqual(["第一步", "第二步", "分支一", "分支二"]);
  expect(texts(overview, "[data-group=use] dt")).toEqual(["重量", "佩戴效果"]);
});

it("keeps short Graceborne entries compact, removing only verbatim summary sentences", () => {
  const detail = sample("graceborne-guide", [
    fact("版本", "Version", "Alpha 0.1"), fact("形态", "Form", "短斧／长柄战斧"),
    fact("获取", "Acquisition", "猎人商店"), fact("操作", "Controls", "挥斧后翻滚"),
    fact("消耗", "Cost", "0"), fact("其他条件", "Other conditions", "挥斧后翻滚"),
  ]);
  detail.mod_item!.summary_zh = "短斧可以变形。挥斧后翻滚。";
  const { overview, intro } = guideProfile(detail, "graceborne-guide");
  expect(intro?.textContent).toBe(detail.mod_item!.summary_zh);
  expect(overview.querySelector("h3, .mod-fact__fp-note")).toBeNull();
  expect(texts(overview, "dt")).toEqual(["获取", "形态", "消耗", "其他条件", "版本"]);
  expect(texts(overview, "dd")).toContain("0");
});

it("places one Reforged scale note beside both unmodified summoning costs", () => {
  const detail = sample("reforged-guide", [
    fact("获取方式", "Acquisition", "宝箱"), fact("召唤消耗 FP", "Summon FP", "340"),
    fact("激怒消耗 FP", "Spirit Fury FP", "680"), fact("骨灰编号", "Spirit ash ID", "365000"),
    fact("召唤数量", "Spirits", "1"),
  ], "spirit_ash");
  const { overview } = guideProfile(detail, "reforged-guide");
  const notes = overview.querySelectorAll(".mod-fact__fp-note");
  expect(notes).toHaveLength(1);
  expect(notes[0]?.textContent).toContain("50 FP 对应 500 FP");
  expect(texts(notes[0]!.previousElementSibling!, "dd")).toEqual(["宝箱", "340", "680"]);
  expect(texts(notes[0]!.nextElementSibling!, "dd")).toEqual(["1"]);
  expect(overview.textContent).not.toMatch(/骨灰编号|365000/);
  const wiki = notes[0]!.querySelector<HTMLAnchorElement>("a")!;
  expect(wiki.host).toBe("err.fandom.com");
  expect(wiki.rel).toContain("noopener");
  expect(wiki.target).toBe("_blank");
  expect(guideProfile(detail, "clever-guide").overview.querySelector(".mod-fact__fp-note")).toBeNull();
});

it("links the inline FP note to the verified mechanic in English and keeps costs beside skills", () => {
  setLocale("en", false);
  const detail = sample("reforged-guide", [
    fact("武器类型", "Armament type", "Curved Greatsword"), fact("重量", "Weight", "12.5"),
    fact("战技", "Skill", "Lion’s Flame"), fact("获取方式", "How to obtain", "Defeat Azash"),
    fact("能力需求", "Requirements", "Str 27 · Dex 13"), fact("基础攻击力", "Base attack power", "Physical 71 · Fire 35"),
    fact("能力补正", "Attribute scaling", "Str B · Dex D"), fact("战技消耗 FP", "Skill FP cost", "460"),
    fact("宿命补正", "Fated scaling", "Str C"), fact("宿命效果", "Fated effects", "Fire"),
  ]);
  const mechanic = "er:mechanic:reforged-guide-fp-and-stamina";
  detail.guide_links = [{
    ...entry().guide_links![0]!, entity_type: "mechanic", entity_id: mechanic, evidence_id: detail.entry.entity_id,
    name_zh: "重铸的 FP 与精力", name_en: "FP and Stamina in Reforged",
  }];
  const { overview } = guideProfile(detail, "reforged-guide");
  const note = overview.querySelector(".mod-fact__fp-note")!;
  expect(note.querySelector<HTMLAnchorElement>("a")?.hash).toBe(entryHash(mechanic));
  expect(note.textContent).toContain("upgrade level");
  expect(texts(note.previousElementSibling!, "dd").slice(-2)).toEqual(["Lion’s Flame", "460"]);
  expect(texts(overview, "[data-group=affinity] dt")).toEqual(["Fated scaling", "Fated effects"]);
});

it("keeps complete Fated values in one place and never hides extra guidance", () => {
  const detail = sample("reforged-guide", [
    fact("武器类型", "Armament type", "斧", "Axe"),
    fact("宿命补正", "Fated scaling", "力气 D · 灵巧 D- · 信仰 C", "Strength D · Dexterity D- · Faith C"),
    fact("宿命属性", "Fated elements", "雷", "Lightning"),
    fact("宿命异常", "Fated status", "冻伤 · 发狂", "Frostbite · Madness"),
  ]);
  detail.mod_item!.summary_zh = "宿命质变后的补正为力气 D · 灵巧 D- · 信仰 C。雷属性 · 可累积冻伤、发狂。";
  detail.mod_item!.summary_en = "Fated scaling is Strength D · Dexterity D- · Faith C. Lightning damage · frostbite, madness buildup.";
  detail.entry.description = detail.mod_item!.summary_zh;
  const zh = guideProfile(detail, "reforged-guide");
  expect(zh.intro).toBeNull();
  expect(zh.overview.querySelector(".detail-description")).toBeNull();
  expect(texts(zh.overview, "dd")).toEqual(["斧", "力气 D · 灵巧 D- · 信仰 C", "雷", "冻伤 · 发狂"]);
  setLocale("en", false);
  expect(guideProfile(detail, "reforged-guide").intro).toBeNull();
  detail.mod_item!.summary_en += " Keep a second weapon handy.";
  expect(guideProfile(detail, "reforged-guide").intro?.textContent).toContain("Keep a second weapon handy.");
});

it("keeps a clickable recipe and acquisition when the entire cookbook intro repeats them", () => {
  const detail = sample("reforged-guide", [
    fact("获取方式", "How to obtain", "击败敌人后拾取"),
    fact("新增或调整配方", "Recipes", "古龙岩飞刀", "Gravel Stone Dart"),
  ], "item");
  detail.mod_item!.summary_zh = "解锁古龙岩飞刀的制作配方。";
  const recipe = "er:consumable:reforged-guide-gravel-stone-dart";
  detail.guide_links = [{
    ...entry().guide_links![0]!, entity_type: "consumable", entity_id: recipe, evidence_id: detail.entry.entity_id,
    name_zh: "古龙岩飞刀", name_en: "Gravel Stone Dart",
  }];
  const { intro, overview } = guideProfile(detail, "reforged-guide");
  expect(intro).toBeNull();
  expect(texts(overview, "dd")).toEqual(["击败敌人后拾取", "古龙岩飞刀"]);
  expect(overview.querySelector<HTMLAnchorElement>(".mod-fact__target")?.hash).toBe(entryHash(recipe));
});

it("keeps author notes about disputed locations and attack tables next to those values", () => {
  const detail = sample("onimusha-guide", [
    fact("武器类型", "Type", "刀"), fact("获取方式", "Acquisition", "交付"), fact("战技", "Skill", "紫电"),
    fact("初阶攻击力 +10", "Attack +10", "300"), fact("基础物理（初／二／终阶）", "Base physical", "100 / 120 / 130"),
    fact("初阶攻击力 +5", "Attack +5", "210"), fact("适用版本", "Version", "鬼武者 10"),
    fact("地点依据", "Location note", "地点段落中武器名有误"), fact("二阶数值出处", "Second stage source", "取自基础行"),
  ]);
  const { overview } = guideProfile(detail, "onimusha-guide");
  expect(texts(overview, "[data-group=route] dt")).toEqual(["获取方式", "地点依据"]);
  expect(texts(overview, "[data-group=attack] dt")).toEqual([
    "基础物理（初／二／终阶）", "二阶数值出处", "初阶攻击力 +5", "初阶攻击力 +10",
  ]);
});

it("separates pack stats from standalone controls and preserves the scope in either language", () => {
  const facts = [
    fact("适用版本", "Version", "动作参照独立版 v1.01。整包按键可能有差异。", "Moves from standalone v1.01. Pack inputs can differ."),
    fact("同版参数表", "Same-release parameters", "26.2 · 仅限能力需求与重量", "26.2 · Requirements and weight only"),
    fact("重量", "Weight", "7.5"), fact("能力需求", "Requirements", "力气 16", "Strength 16"),
  ];
  const detail = sample("clever-guide", facts);
  const original = structuredClone(facts);
  const { overview } = guideProfile(detail, "clever-guide");
  expect(texts(overview, ".mod-fact--version dd")).toEqual([
    "仅能力需求和重量按 26.2 核对。", "动作参照独立版 v1.01。整包按键可能有差异。",
  ]);
  expect(texts(overview, ".mod-fact--version dt")).toEqual(["装备数值", "适用版本"]);
  expect(overview.textContent).not.toContain("参数表");
  setLocale("en", false);
  const en = guideProfile(detail, "clever-guide").overview;
  expect(texts(en, ".mod-fact--version dd")).toEqual([
    "Only requirements and weight were checked against 26.2.", "Moves from standalone v1.01. Pack inputs can differ.",
  ]);
  expect(texts(en, "dd").slice(0, 2)).toEqual(["Strength 16", "7.5"]);
  expect(facts).toEqual(original);
});

it("keeps a weight-only note narrow and never rewrites mismatched bilingual scope", () => {
  const marker = fact("同版参数表", "Same-release parameters", "1.5.0 · 仅限重量", "1.5.0 · Weight only");
  const detail = sample("age-of-night-guide", [
    marker, fact("重量", "Weight", "2.5"), fact("资料版本", "Source version", "黑夜时代 1.4.3 / 1.5.0", "The Age of Night 1.4.3 / 1.5.0"),
  ], "talisman");
  const render = () => texts(guideProfile(detail, "age-of-night-guide").overview, ".mod-fact--version dd");
  expect(render()).toEqual(["仅重量按 1.5.0 核对。", "黑夜时代 1.4.3 / 1.5.0"]);
  setLocale("en", false);
  expect(render()).toEqual(["Only weight was checked against 1.5.0.", "The Age of Night 1.4.3 / 1.5.0"]);
  marker.value_en = "1.4.3 · Weight only";
  expect(render()[0]).toBe(marker.value_en);
});

it("hides internal IDs while preserving item ranks, gameplay numbers and unnumbered patch notes", () => {
  const detail = sample("reforged-guide", [
    fact("骨灰编号", "Spirit ash ID", "365000"), fact("内部记录", "Raw ID", "7542"),
    fact("说明", "Data", "EquipParamGoods.csv"), fact("校验", "SHA256", "c".repeat(64)),
    fact("奖励", "Reward", "125000 卢恩", "125000 runes"),
    fact("版次区别", "Patch history", "未编号日志记载了修复。", "An unnumbered patch mentions this fix."),
    fact("强化材料", "Upgrade", "血石碎片【1】", "Blood Stone Shard [1]"),
  ], "spirit_ash");
  const render = () => texts(guideProfile(detail, "reforged-guide").overview, "dd");
  expect(render()).toEqual(["125000 卢恩", "未编号日志记载了修复。", "血石碎片【1】"]);
  setLocale("en", false);
  expect(render()).toEqual(["125000 runes", "An unnumbered patch mentions this fix.", "Blood Stone Shard [1]"]);
});

it("removes the covered menu credit without removing another citation on the same page", () => {
  const detail = entry();
  const url = "https://www.nexusmods.com/eldenring/mods/1928?tab=files";
  const record = {
    url, revision: "clever-guide · 26.2 · local item identity and icon only",
    locator: "Native menu atlas · 01_common · WeaponName.csv",
  };
  detail.entry.entity_id = "er:weapon:clever-guide-silverfang";
  detail.entry.description = detail.mod_item!.summary_zh;
  detail.mod_item!.sources = [record];
  detail.mod_item!.image_url = url;
  detail.sections[0]!.source_refs = [{ source_id: "internal", url, revision: record.revision }];
  const render = (shown: boolean) => guideProfile(detail, "clever-guide", shown).overview;
  expect(render(true).querySelector(".guide-sources")).toBeNull();
  const fallback = render(false).querySelector<HTMLAnchorElement>(".guide-sources a")!;
  expect(fallback.href).toBe(url);
  expect(fallback.textContent).toContain("配图");
  expect(fallback.textContent).not.toMatch(/Native|atlas|csv|local|clever-guide/);
  detail.mod_item!.sources.push({ url, revision: "Clever 26.2", locator: "获取与商人" });
  const guide = render(true);
  expect(guide.querySelectorAll(".guide-sources a")).toHaveLength(1);
  expect(guide.querySelector(".guide-sources")!.textContent).toContain("获取与商人 · Clever 26.2");
  expect(guide.querySelector(".guide-sources")!.textContent).not.toContain("配图");
});
