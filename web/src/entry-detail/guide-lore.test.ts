import { afterEach, expect, it } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, GuideLink } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { guideLore, withoutGuideLore } from "./guide-lore";

const dataset = "age-of-night-guide";
const prefix = "er:item:age-of-night-guide-";
const notes = {
  entity_id: prefix + "scroll-notes-on-the-fragments", entity_type: "item",
  name_zh: "卷轴：碎片手记", name_en: "Scroll: Notes on the Fragments",
};
const seal = {
  entity_id: prefix + "scroll-order-of-closure", entity_type: "item",
  name_zh: "卷轴：封门令", name_en: "Scroll: Order of Closure",
};
const edge: GuideLink = {
  ...seal, kind: "related", source_type: "mod_guide", direction: "outgoing",
  evidence_id: seal.entity_id, evidence_zh: "封印需要收集碎片。", evidence_en: "Gather the shards to break the seal.",
  qualifier_zh: "同主题 · 碎片与封印", qualifier_en: "Same topic · Shards and seals",
};

function model(links: GuideLink[] = [edge]): EntryDetailResponse {
  const base = fixtureEntryDetail("er:weapon:dark-moon-greatsword")!;
  return { ...base, entry: { ...base.entry, ...notes, detail_kind: "item" }, guide_links: links };
}

afterEach(() => {
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/#/search");
  setLocale("zh", false);
});

it("links scrolls by reviewed subject, retains the selected libraries and keeps citations folded", () => {
  history.replaceState(null, "", "/ui/?dataset=age-of-night-guide&datasets=eldenring,age-of-night-guide" + entryHash(notes.entity_id));
  const nav = guideLore(model(), dataset)!;
  document.body.append(nav);
  expect(nav.getAttribute("aria-label")).toBe("同主题卷轴");
  expect(nav.querySelector("h4")?.textContent).toBe("碎片与封印");
  expect(nav.querySelector("ol")).toBeNull();
  expect(nav.textContent).not.toMatch(/上卷|下卷|下一卷|上一卷|获取地点/);
  const target = nav.querySelector<HTMLAnchorElement>(".guide-lore__target")!;
  expect(target.hash).toBe(entryHash(seal.entity_id));
  expect(target.search).toBe(location.search);
  expect(target.textContent).toBe(seal.name_zh);
  const evidence = nav.querySelector("details")!;
  expect(evidence.open).toBe(false);
  evidence.querySelector("summary")!.click();
  expect(evidence.open).toBe(true);
  expect(evidence.querySelector("blockquote")?.textContent).toBe(edge.evidence_zh);
  const source = evidence.querySelector("a")!;
  expect(source.search).toBe(location.search);
  expect(source.hash).toBe(entryHash(seal.entity_id) + "?anchor=guide-excerpt");
});

it("uses the English witness on incoming links, including when the excerpt belongs to the open entry", () => {
  setLocale("en", false);
  history.replaceState(null, "", "/ui/?dataset=age-of-night-guide&datasets=age-of-night-guide,graceborne-guide&lang=en#/search");
  const detail = model([{ ...edge, ...notes, direction: "incoming" }]);
  Object.assign(detail.entry, seal);
  const nav = guideLore(detail, dataset)!;
  expect(nav.textContent).toContain("Shards and seals");
  expect(nav.textContent).not.toMatch(/碎片|同主题|顺序|previous|next/i);
  expect(nav.querySelector("blockquote")?.lang).toBe("en");
  expect(nav.querySelector("blockquote")?.textContent).toBe(edge.evidence_en);
  const target = nav.querySelector<HTMLAnchorElement>(".guide-lore__target")!;
  const source = nav.querySelector<HTMLAnchorElement>(".guide-lore__source")!;
  expect(target.hash).toBe(entryHash(notes.entity_id));
  expect(target.search).toBe(location.search);
  expect(source.textContent).toContain(seal.name_en);
  expect(source.hash).toBe(entryHash(seal.entity_id) + "?anchor=guide-excerpt");
});

it("renders a target once, preserves distinct citations and leaves unrelated guide links untouched", () => {
  const other: GuideLink = { ...edge, qualifier_zh: "卷轴主题", qualifier_en: "Subject",
    entity_type: "location", entity_id: "er:location:age-of-night-guide-leyndell", evidence_id: notes.entity_id };
  const second = { ...edge, evidence_id: notes.entity_id, evidence_zh: "碎片手记提到封印。" };
  const detail = model([edge, { ...edge }, second, other]);
  const nav = guideLore(detail, dataset)!;
  expect(nav.querySelectorAll(".guide-lore__target")).toHaveLength(1);
  expect(nav.querySelectorAll("blockquote")).toHaveLength(2);
  const rest = withoutGuideLore(detail, dataset);
  expect(rest.guide_links).toEqual([other]);
  expect(rest.entry).toBe(detail.entry);
  expect(detail.guide_links).toHaveLength(4);
});

it("supports the two scrolls without a Scroll prefix and never interprets quoted markup", () => {
  const merchant = { ...edge, entity_id: prefix + "scroll-travellers-guidance", name_en: "Traveller's Guidance",
    name_zh: "旅人的指引", evidence_id: prefix + "scroll-keykeepers-scroll", evidence_zh: "<img src=x>" };
  const detail = model([merchant]);
  Object.assign(detail.entry, { entity_id: merchant.evidence_id, name_zh: "守钥人的卷轴", name_en: "Keykeeper's Scroll" });
  const nav = guideLore(detail, dataset)!;
  expect(nav.querySelector("img")).toBeNull();
  expect(nav.querySelector("blockquote")?.textContent).toBe("<img src=x>");
});

it.each([
  { qualifier_en: null }, { qualifier_zh: "同主题 · " }, { qualifier_en: "Subject" },
  { source_type: "other" }, { kind: "default_skill" }, { entity_type: "weapon" },
  { direction: "sideways" }, { evidence_en: "" }, { evidence_id: prefix + "scroll-lorettas-oath" },
  { entity_id: "er:item:other-guide-scroll-order-of-closure" }, { entity_id: prefix + "scroll-bogus" },
  { name_en: "Somber Smithing Stone" }, { name_zh: "" }, { ...notes, evidence_id: notes.entity_id },
])("keeps invalid and unrelated claims out of the reading menu %j", patch => {
  const data = model([{ ...edge, ...patch } as GuideLink]);
  expect(guideLore(data, dataset)).toBeNull();
  expect(withoutGuideLore(data, dataset)).toBe(data);
});

it("leaves unrelated datasets, unsupported entries and unlinked scrolls alone", () => {
  expect(guideLore(model(), "graceborne-guide")).toBeNull();
  expect(guideLore(model([]), dataset)).toBeNull();
  const original = model();
  delete original.guide_links;
  expect(guideLore(original, dataset)).toBeNull();
  const wrong = model();
  wrong.entry.entity_type = "weapon";
  expect(guideLore(wrong, dataset)).toBeNull();
  const missing = model();
  missing.entry.name_en = null;
  expect(guideLore(missing, dataset)).toBeNull();
});
