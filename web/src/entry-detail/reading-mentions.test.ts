import { foldRepeatedLines } from "./description-lines";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { matchesReadingMentions, type ReadingMention, type ReadingMentions } from "../api/reading-mentions";
import { setLocale } from "../i18n";
import { linkDescription, mountReadingMentions } from "./reading-mentions";

const entity = "er:goods:1";
const target = "er:place:2";
const guide = "age-of-night-guide";
const weapon = "er:weapon:age-of-night-guide-first";
const npc = "er:npc:age-of-night-guide-kale";
const link: ReadingMention = { id: target, text: "圆桌厅堂", language: "zh", start: 3 };
const page = (start = 0): ReadingMentions => ({
  dataset_id: "eldenring", entity_id: entity, build_id: "b1", availability: "available",
  outgoing: [link],
  incoming: {
    total: 22,
    items: Array.from({ length: start ? 2 : 20 }, (_, i) => ({
      id: "er:goods:" + (10 + start + i), name: "物品" + (i + start), name_en: null, entity_type: "item",
    })),
    next_cursor: start ? null : "p2",
  },
});
function context() {
  const sections = document.createElement("div");
  const overview = document.createElement("section");
  overview.dataset.sectionKind = "overview";
  const body = document.createElement("p");
  body.className = "detail-description";
  body.textContent = "  🌙与圆桌厅堂\n圆桌厅堂  ";
  overview.append(body);
  sections.append(overview);
  document.body.replaceChildren(sections);
  const controller = new AbortController();
  const api = new ApiClient();
  const args = { api, sections, entityId: entity, build: "b1", highlight: target,
    signal: controller.signal, attach: (area: HTMLElement) => sections.append(area) };
  return { api, body, sections, args, controller };
}
function guidePage(lang: "zh" | "en"): ReadingMentions {
  return {
    dataset_id: guide, entity_id: weapon, build_id: "b1", availability: "available",
    outgoing: [{ id: npc, text: lang === "zh" ? "咖列" : "Kale", start: 3, language: lang }],
    incoming: { total: 1, next_cursor: null, items: [
      { id: "er:item:age-of-night-guide-first", name: "物品", name_en: "Item", entity_type: "item" },
    ] },
  };
}
beforeEach(() => { setLocale("zh", false); });

describe("in-text mentions", () => {
  it("hides repeated catalog lines without shifting the source of an inline link", () => {
    const { body } = context();
    const text = "能召唤灵魂\n\n能召唤灵魂。\n去圆桌厅堂。\n\n手记";
    body.textContent = text;
    foldRepeatedLines(body, "手记");
    linkDescription(body, [{ ...link, start: text.indexOf(link.text) }], target);
    expect(body.textContent).toBe(text);
    expect(body.querySelector("a")?.textContent).toBe(link.text);
    expect(body.querySelectorAll("span[hidden]")).toHaveLength(2);
    expect(body.querySelector("a")?.closest("[hidden]")).toBeNull();
  });

  it("preserves a unique lead and a linked caption", () => {
    const { body } = context();
    const text = "一句独立的说明\n\n文字\n\n圆桌厅堂";
    body.textContent = text;
    foldRepeatedLines(body, link.text);
    linkDescription(body, [{ ...link, start: text.indexOf(link.text) }], target);
    expect(body.querySelector("[hidden]")).toBeNull();
    expect(body.querySelector("a")?.textContent).toBe(link.text);
  });

  it.each(["\n", "\r\n"])("keeps only the in-paragraph occurrence of a repeated trailing location (%j)", nl => {
    const { body } = context();
    const text = ["制作材料", "", "制作材料。", "去圆桌厅堂。", "后文。", "", "去圆桌厅堂"].join(nl);
    body.textContent = text;
    foldRepeatedLines(body, "手记");
    linkDescription(body, [{ ...link, start: text.indexOf(link.text) }], target);
    expect(body.textContent).toBe(text);
    expect(body.querySelectorAll(".description-repeat[hidden]")).toHaveLength(2);
    expect(body.querySelector("a")?.closest("[hidden]")).toBeNull();
    const visible = body.cloneNode(true) as HTMLElement;
    visible.querySelectorAll("[hidden]").forEach(item => item.remove());
    expect(visible.textContent).toBe(["制作材料。", "去圆桌厅堂。", "后文。"].join(nl));
  });

  it("keeps the last paragraph if the only mention is in a repeated caption", () => {
    const { body } = context();
    const text = "手记\n\n去圆桌厅堂。\n\n去圆桌厅堂";
    body.textContent = text;
    foldRepeatedLines(body, "书");
    linkDescription(body, [{ ...link, start: text.lastIndexOf(link.text) }], target);
    expect(body.querySelector("a")?.textContent).toBe(link.text);
    expect(body.querySelector("[hidden]")).toBeNull();
    expect(body.textContent).toBe(text);
  });

  it("preserves every character including leading whitespace and links the exact UTF-16 span only once", () => {
    const { body } = context();
    const original = body.textContent;
    linkDescription(body, [link], target);
    expect(body.textContent).toBe(original);
    expect(body.querySelectorAll("a")).toHaveLength(1);
    expect(body.querySelector('a[aria-current="location"]')?.getAttribute("href")).toBe("#/entry/er%3Aplace%3A2");
    expect(body.querySelector("button")?.dataset.previewId).toBe(target);
    expect(body.querySelector(".reading-mention-pair > a + button")).toBe(body.querySelector("button"));
    expect(body.firstChild?.textContent).toBe("  🌙与");
    linkDescription(body, [link], null);
    expect(body.querySelectorAll("a")).toHaveLength(1);
  });

  it("leaves mismatched, overlapping and pre-annotated text alone", () => {
    const { body } = context();
    linkDescription(body, [{ ...link, start: 2 }], null);
    expect(body.childElementCount).toBe(0);
    linkDescription(body, [link, { ...link, text: "圆桌", id: "other" }], null);
    expect(body.childElementCount).toBe(0);
    const strong = document.createElement("strong");
    body.append(strong);
    linkDescription(body, [link], null);
    expect(body.lastElementChild).toBe(strong);
  });

  it("distinguishes the short name from a longer name that contains it", () => {
    const { body } = context();
    body.textContent = "圣油脂、附绳圣油脂";
    linkDescription(body, [
      { ...link, id: "long", text: "附绳圣油脂", start: 4 },
      { ...link, id: "short", text: "圣油脂", start: 0 },
    ], null);
    expect([...body.querySelectorAll("a")].map(a => a.textContent)).toEqual(["圣油脂", "附绳圣油脂"]);
  });

  it("only adds the other language when its exact span is present and marks a translated-only backlink", () => {
    setLocale("en", false);
    const { body } = context();
    linkDescription(body, [link], null);
    expect(body.querySelector("a")?.textContent).toBe("圆桌厅堂");
    const other = context().body;
    other.textContent = "Item description";
    linkDescription(other, [link], target);
    expect(other.querySelector("a")).toBeNull();
    expect(other.nextElementSibling?.textContent).toContain("Chinese description");
  });

  it("shows three sources before expanding, reads each cursor once and links back to the description", async () => {
    const { api, sections, args } = context();
    const read = vi.spyOn(api, "readingMentions").mockResolvedValueOnce(page()).mockResolvedValueOnce(page(20));
    await mountReadingMentions(args);
    const nav = sections.querySelector(".reading-mentions__nav")!;
    expect(sections.querySelector(".reading-mentions h2")?.textContent).toBe("其他词条中的提及");
    expect(nav.querySelector("button")?.textContent).toBe("查看全部");
    expect(nav.textContent).toBe("查看全部");
    expect(sections.querySelector<HTMLElement>(".reading-mentions__count")?.hidden).toBe(true);
    expect(sections.querySelectorAll("li")).toHaveLength(3);
    expect(sections.querySelector("li a")?.getAttribute("href")).toBe("#/entry/er%3Agoods%3A10?anchor=section-overview&mention=er%3Agoods%3A1");
    nav.querySelector("button")!.click();
    expect(sections.querySelectorAll("li")).toHaveLength(20);
    nav.querySelectorAll("button")[1]!.click();
    await vi.waitFor(() => expect(sections.querySelectorAll("li")).toHaveLength(2));
    expect(read).toHaveBeenLastCalledWith(entity, "b1", 20, "p2", args.signal);
    nav.querySelector("button")!.click();
    expect(read).toHaveBeenCalledTimes(2);
    expect(sections.querySelectorAll("li")).toHaveLength(20);
    expect(sections.querySelector(".reading-mentions h3")?.textContent).toBe("物品");
    const search = sections.querySelector("input")!;
    search.dispatchEvent(new Event("compositionstart"));
    search.value = "物品21";
    search.dispatchEvent(new Event("input"));
    expect(sections.querySelectorAll("li")).toHaveLength(20);
    search.dispatchEvent(new Event("compositionend"));
    expect(sections.querySelectorAll("li")).toHaveLength(1);
    expect(sections.querySelector(".reading-mentions__count")?.textContent).toBe("找到 1 个来源，共 22 个");
    search.value = "";
    search.dispatchEvent(new Event("input"));
    expect(sections.querySelector<HTMLElement>(".reading-mentions__count")?.hidden).toBe(true);
  });

  it("keeps a description navigable when nothing mentions it in turn", async () => {
    const { api, body, sections, args } = context();
    vi.spyOn(api, "readingMentions").mockResolvedValue({ ...page(), incoming: { total: 0, next_cursor: null, items: [] } });
    await mountReadingMentions(args);
    expect(body.querySelector("a")).not.toBeNull();
    expect(sections.querySelector(".reading-mentions")).toBeNull();
  });

  it("ignores requests that finished after navigation", async () => {
    const { api, sections, args, controller } = context();
    vi.spyOn(api, "readingMentions").mockResolvedValue(page());
    const done = mountReadingMentions(args);
    controller.abort();
    await done;
    expect(sections.querySelector("a")).toBeNull();
  });

  it.each(["zh", "en"] as const)("restores only %s guide cursors in the matching language", async lang => {
    const { api, args, body, sections } = context();
    api.setDataset(guide);
    const write = vi.fn();
    const history = { read: vi.fn().mockReturnValue({ expanded: true, cursors: ["zh-page"], lang: "zh" }), write };
    const read = vi.spyOn(api, "readingMentions").mockResolvedValue(guidePage(lang));
    setLocale(lang, false);
    body.textContent = lang === "zh" ? "🌙与咖列" : "🌙 Kale";
    await mountReadingMentions({ ...args, entityId: weapon, guideSummary: body, history });
    expect(read).toHaveBeenCalledWith(weapon, "b1", 20, lang === "zh" ? "zh-page" : undefined, args.signal);
    expect(write).toHaveBeenCalledWith("mentions", expect.objectContaining({ lang }));
    expect(body.querySelector("a")?.textContent).toBe(lang === "zh" ? "咖列" : "Kale");
    expect(sections.querySelector(".reading-mentions .muted")?.textContent)
      .toContain(lang === "zh" ? "中文概述" : "English summaries");
  });

  it("ignores a late guide reply after switching languages", async () => {
    const { api, args, body, sections } = context();
    api.setDataset(guide);
    vi.spyOn(api, "readingMentions").mockResolvedValue(guidePage("zh"));
    body.textContent = "🌙与咖列";
    const done = mountReadingMentions({ ...args, entityId: weapon, guideSummary: body });
    setLocale("en", false);
    await done;
    expect(sections.querySelector("a, .reading-mentions")).toBeNull();
  });
});

describe("mention transport", () => {
  it.each(["zh", "en"] as const)("requests only the active %s guide language and rejects foreign spans or IDs", async lang => {
    setLocale(lang, false);
    const valid = guidePage(lang);
    const fetcher = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(valid)));
    const api = new ApiClient({ datasetId: guide, fetcher });
    expect((await api.readingMentions(weapon, "b1", 20, "next")).outgoing[0]?.language).toBe(lang);
    expect(fetcher.mock.calls[0]![0]).toBe("/datasets/" + guide + "/v1/entries/" + encodeURIComponent(weapon)
      + "/mentions?limit=20&lang=" + lang + "&cursor=next");
    const ok = (data: ReadingMentions) => matchesReadingMentions(data, guide, weapon, "b1", 20, undefined, lang);
    expect(ok(valid)).toBe(true);
    expect(ok(guidePage(lang === "zh" ? "en" : "zh"))).toBe(false);
    expect(ok({ ...valid, outgoing: [{ ...valid.outgoing[0]!, id: "er:weapon:reforged-guide-first" }] })).toBe(false);
    expect(ok({ ...valid, incoming: { ...valid.incoming, items: [{ ...valid.incoming.items[0]!, id: "er:npc:1" }] } })).toBe(false);
    expect(matchesReadingMentions(valid, guide, weapon, "b1", 20)).toBe(false);
  });

  it("identifies the exact library, edition and center", async () => {
    const fetcher = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(page())));
    const client = new ApiClient({ fetcher });
    expect((await client.readingMentions(entity, "b1", 20)).incoming.total).toBe(22);
    expect(fetcher.mock.calls[0]![0]).toBe("/v1/entries/er%3Agoods%3A1/mentions?limit=20");
    await expect(client.readingMentions(entity, "old", 20)).rejects.toMatchObject({ kind: "invalid-response" });
    expect(matchesReadingMentions(page(), "convergence", entity, "b1", 20)).toBe(false);
    expect(matchesReadingMentions(page(), "eldenring", target, "b1", 20)).toBe(false);
  });

  it("rejects invalid totals, cursor loops, repeated links and self-links", () => {
    const ok = (r: ReadingMentions) => matchesReadingMentions(r, "eldenring", entity, "b1", 20);
    expect(ok({ ...page(), incoming: { ...page().incoming, total: 2 } })).toBe(false);
    expect(ok({ ...page(), outgoing: [link, link] })).toBe(false);
    expect(ok({ ...page(), outgoing: [{ ...link, id: entity }] })).toBe(false);
    expect(ok({ ...page(), outgoing: [{ ...link, start: -1 }] })).toBe(false);
    expect(matchesReadingMentions(page(), "eldenring", entity, "b1", 20, "p2")).toBe(false);
    expect(matchesReadingMentions(page(20), "eldenring", entity, "b1", 20, "p2")).toBe(true);
  });
});
