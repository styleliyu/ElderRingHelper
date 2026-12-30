import { afterEach, describe, expect, it } from "vitest";
import type { ModItemFact } from "../api/types";
import { setLocale } from "../i18n";
import { renderCatalogItem } from "./catalog";
import { appendModPreview } from "./catalog-view";

function fact(label: string, value: string): ModItemFact {
  return { label_zh: label, label_en: label, value_zh: value, value_en: value };
}

afterEach(() => {
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

const replacement: ModItemFact = {
  label_zh: "初阶替换位置", label_en: "Lv1 replaces", value_zh: "名刀月隐", value_en: "Moonveil",
};

describe("matched guide facts", () => {
  it.each(["zh", "en"] as const)("does not substitute a count for a usable source version (%s)", lang => {
    setLocale(lang, false);
    const version = { label_zh: "资料依据", label_en: "Source", value_zh: "资料涵盖 4 个版本", value_en: "4 cited versions" };
    const row = renderCatalogItem({
      id: "er:mechanic:age-of-night-guide-scrolls", type: "mechanic", dlc: null, name: "故事卷轴", name_en: "Story scrolls",
      mod_item: { summary_zh: "先找九卷故事", summary_en: "Find nine scrolls", facts: [version], source_version: version },
    }, undefined, undefined, "age-of-night-guide");
    expect(row.querySelector(".catalog-source-version")).toBeNull();
    expect(row.textContent).not.toContain(lang === "zh" ? version.value_zh : version.value_en);
    expect(row.textContent).toContain(lang === "zh" ? "先找九卷故事" : "Find nine scrolls");
  });

  it("does not repeat the version badge as the only quick fact", () => {
    const version = { label_zh: "版本", label_en: "Version", value_zh: "Alpha 0.2", value_en: "Alpha 0.2" };
    const row = renderCatalogItem({
      id: "er:weapon:demo-guide-crescent", type: "weapon", dlc: null, name: "残月", name_en: "Crescent",
      mod_item: { summary_zh: "雾岛", summary_en: "Mist Island", facts: [version], source_version: version },
    }, undefined, undefined, "demo-guide");
    expect(row.textContent?.match(/Alpha 0\.2/g)).toHaveLength(1);
    expect(row.querySelector(".catalog-summary")).not.toBeNull();
  });

  it.each(["zh", "en"] as const)("identifies an unversioned reply without presenting its date as a patch (%s)", lang => {
    setLocale(lang, false);
    const source = { label_zh: "资料依据", label_en: "Source", value_zh: "2026-12-13 作者回复 · 未标版号",
      value_en: "Author reply 2026-12-13 · no patch stated" };
    const version = { ...source, label_zh: "版本", label_en: "Version" };
    for (const item of [{ source_version: source }, {}, { source_version: source, matched_fact: version }]) {
      const row = renderCatalogItem({
        id: "er:mechanic:erte-guide-shield", type: "mechanic", dlc: null, name: "格挡", name_en: "Guard",
        mod_item: { summary_zh: "按住防御", summary_en: "Hold block", facts: [version], ...item },
      }, undefined, undefined, "erte-guide");
      const label = row.querySelectorAll(".catalog-source-version, .catalog-matched-fact dd");
      expect(label).toHaveLength(1);
      expect(label[0]?.textContent).toBe(lang === "zh" ? "未注明版本" : "Version not specified");
      expect(row.outerHTML).not.toContain("2026-12-13");
    }
    expect(source.value_zh).toContain("2026-12-13");
  });

  it.each(["zh", "en"] as const)("combines equivalent log ranges but keeps their uncertainty and conflicts (%s)", lang => {
    setLocale(lang, false);
    const version = { label_zh: "版本", label_en: "Version", value_zh: "33.0 → 35.1 · 日志记录，后续未核",
      value_en: "33.0 → 35.1 · patch notes, later changes unverified" };
    const source = { label_zh: "资料依据", label_en: "Source", value_zh: "日志 33.0→35.1，后续未核",
      value_en: "33.0→35.1 notes · later unverified" };
    const card = (matched: boolean) => renderCatalogItem({
      id: "er:mechanic:erte-guide-shield", type: "mechanic", dlc: null, name: "格挡", name_en: "Guard",
      mod_item: { summary_zh: "按住防御", summary_en: "Hold block", facts: [version],
        source_version: source, matched_fact: matched ? version : undefined },
    }, undefined, undefined, "erte-guide");
    for (const matched of [false, true]) {
      const node = card(matched);
      expect(node.textContent?.match(/33\.0→35\.1/g)).toHaveLength(1);
      expect(node.textContent).toContain(lang === "zh" ? "后续未核" : "later unverified");
    }
    source.value_zh = "日志 35.2，后续未核";
    source.value_en = "35.2 notes · later unverified";
    const conflict = card(true);
    expect(conflict.querySelector(".catalog-source-version")?.textContent).toContain("35.2");
    expect(conflict.querySelector(".catalog-matched-fact")?.textContent).toContain("33.0→35.1");
  });

  it.each([false, true])("keeps a multi-version range once with differing slash spacing, matched %s", matched => {
    const version = fact("Version", "Alpha 0.1 / 0.2");
    const source = fact("Version", "Alpha 0.1/0.2");
    const row = renderCatalogItem({
      id: "er:mechanic:graceborne-guide-visceral-attack", type: "mechanic", dlc: null,
      name: "内脏暴击", name_en: "Visceral Attack",
      mod_item: { summary_zh: "近身处决", summary_en: "", facts: [version], source_version: source,
        matched_fact: matched ? version : undefined },
    }, undefined, undefined, "graceborne-guide");
    expect(row.textContent?.match(/0\.1\s*\/\s*0\.2/g)).toHaveLength(1);
    expect(!!row.querySelector(".catalog-matched-fact")).toBe(matched);
    expect(!!row.querySelector(".catalog-source-version")).toBe(!matched);
  });

  it("keeps a historical source note beside the type without replacing the matched fact", () => {
    const source = {
      label_zh: "资料依据", label_en: "Source", value_zh: "日志 1.2，后续未核", value_en: "1.2 notes · later unverified",
    };
    const item = {
      id: "er:weapon:demo-guide-crescent", type: "weapon" as const, dlc: null, name: "残月", name_en: "Crescent",
      mod_item: { summary_zh: "雾岛", summary_en: "Mist Island", facts: [], matched_fact: replacement, source_version: source },
    };
    for (const locale of ["zh", "en"] as const) {
      setLocale(locale, false);
      const row = renderCatalogItem(item, undefined, undefined, "demo-guide");
      expect(row.querySelector(".catalog-source-version")?.textContent).toBe(locale === "en" ? source.value_en : source.value_zh);
      expect(row.querySelector(".catalog-matched-fact")?.textContent).toContain(locale === "en" ? "Moonveil" : "名刀月隐");
      expect(renderCatalogItem(item, undefined, undefined, "eldenring").querySelector(".catalog-source-version")).toBeNull();
    }
  });

  it("explains a cross-language replacement even when the ordinary facts and summary cover other topics", () => {
    history.replaceState(null, "", "/ui/?dataset=onimusha-guide#/search?q=Moonveil");
    const row = renderCatalogItem({
      id: "er:weapon:onimusha-guide-buraitou", type: "weapon", dlc: null, name: "舞雷刀", name_en: "Buraitou",
      mod_item: {
        summary_zh: "在盖尔坑道击败熔岩土龙。", summary_en: "Defeat the Magma Wyrm.",
        facts: [fact("Type", "Katana"), fact("FP cost", "25")], matched_fact: replacement,
      },
    }, undefined, undefined, "onimusha-guide");
    expect(row.querySelector(".catalog-matched-fact dt")?.textContent).toBe("匹配 · 初阶替换位置");
    expect(row.querySelector(".catalog-matched-fact dd")?.textContent).toBe("名刀月隐");
    expect(row.querySelector('dd[lang="en"] mark')?.textContent).toBe("Moonveil");
    expect(row.querySelector(".catalog-facts, .catalog-summary")).toBeNull();
    const link = row.querySelector<HTMLAnchorElement>(".result-link")!;
    expect(link.title).toBe("初阶替换位置 · 名刀月隐 · Moonveil");
    expect(link.getAttribute("aria-description")).toBe(link.title);
  });

  it("keeps the English match visible beside a disambiguation hint without repeating the summary", () => {
    setLocale("en", false);
    history.replaceState(null, "", "/ui/?datasets=eldenring,onimusha-guide&lang=en#/search?q=moonVEIL");
    const card = document.createElement("div");
    const hint = document.createElement("span");
    hint.className = "catalog-result-hint";
    hint.textContent = "Katana";
    card.append(hint);
    appendModPreview(card, {
      summary_zh: "初阶替换名刀月隐。", summary_en: "Replaces Moonveil at Lv1.",
      facts: [replacement, fact("Skill", "Shiden")], matched_fact: replacement,
    });
    expect(card.querySelector("dt")?.textContent).toBe("Match · Lv1 replaces");
    expect(card.querySelector("mark")?.textContent).toBe("Moonveil");
    expect(card.querySelectorAll("dd")).toHaveLength(1);
    expect(card.textContent?.match(/Moonveil/g)).toHaveLength(1);
    expect(card.textContent).toContain("Katana");
    expect(card.textContent).not.toMatch(/初阶|月隐|Shiden/);
  });

  it("shows the matched part of a long fact, keeping the entire original on the card title", () => {
    history.replaceState(null, "", "/ui/#/search?q=" + encodeURIComponent("宝箱【2】"));
    const card = document.createElement("div");
    const value = "沿着山壁往前走，经过木桥后朝南边悬崖下方的洞窟前进，在宝箱【2】旁取得。<img src=x>";
    appendModPreview(card, {
      summary_zh: value, summary_en: "", facts: [], matched_fact: fact("获取方式", value),
    });
    const match = card.querySelector(".catalog-matched-fact")!;
    const description = match.querySelector("dd")!;
    expect(description.textContent).toMatch(/^…/);
    expect(description.querySelector("mark")?.textContent).toBe("宝箱【2】");
    expect(description.title).toBe(value);
    expect(match.getAttribute("title")).toContain(value);
    expect(card.querySelector(".catalog-summary, img")).toBeNull();
  });

  it.each([
    ["上位者的智慧", "商店", "向蒙格温王朝庙洞内的商人购买上位者的智慧。", "蒙格温王朝"],
    ["三首野兽锁链刃", "兑换方式", "用格拉迪乌斯的追忆向恩雅兑换三首野兽锁链刃。", "格拉迪乌斯的追忆"],
    ["体术", "原配战技", "体术的原配战技为Endure。", "Endure"],
  ])("keeps the actionable part of a fact on an exact title search for %s", (name, label, value, expected) => {
    history.replaceState(null, "", "/ui/#/search?q=" + encodeURIComponent(name));
    const card = document.createElement("div");
    appendModPreview(card, { summary_zh: "", summary_en: "", facts: [], matched_fact: fact(label, value) }, [name]);
    expect(card.querySelector("dt")?.textContent).toBe(label);
    const detail = card.querySelector("dd")!;
    expect(detail.title).toBe(value);
    expect(detail.textContent).toBe(name === "体术" ? expected : value);
    expect(detail.textContent).toContain(expected);
    expect(detail.querySelector("mark")).toBeNull();
  });

  it("does not repeat an alias already shown in the entry title and leaves old previews intact on empty matches", () => {
    const card = document.createElement("div");
    appendModPreview(card, {
      summary_zh: "已有摘要", summary_en: "", facts: [], matched_fact: replacement,
    }, ["Ｍｏｏｎｖｅｉｌ"]);
    expect(card.querySelectorAll("dd")).toHaveLength(1);
    const empty = document.createElement("div");
    appendModPreview(empty, {
      summary_zh: "已有摘要", summary_en: "", facts: [fact("Weight", "7")], matched_fact: fact("Type", "  "),
    });
    expect(empty.querySelector(".catalog-matched-fact")).toBeNull();
    expect(empty.querySelector(".catalog-summary")?.textContent).toBe("已有摘要");
    expect(empty.querySelector("dd")?.textContent).toBe("7");
  });
});

describe("compact mod catalog previews", () => {
  it("pairs one useful route with the summary and separates its label from the value", () => {
    setLocale("en");
    const card = document.createElement("div");
    const summary = "This blade changes from white to blue.";
    appendModPreview(card, {
      summary_en: summary, summary_zh: "",
      facts: [
        fact("Form", "White and blue blades"),
        fact("Moveset", "Long sweeping slashes"),
        fact("Weight", "7"),
        fact("Acquisition", "Twin Maiden Husks"),
      ],
    });
    expect(card.querySelectorAll("dl > div")).toHaveLength(1);
    expect(card.querySelector("dt")?.textContent).toBe("Acquisition");
    expect(card.querySelector("dd")?.textContent).toBe("Twin Maiden Husks");
    expect(card.querySelector(".catalog-summary")?.textContent).toBe(summary);
  });

  it("uses a different fact when the summary already gives the route in a different order", () => {
    setLocale("en");
    const card = document.createElement("div");
    appendModPreview(card, {
      summary_en: "In Limgrave, buy this from the merchant for 120 runes.", summary_zh: "",
      facts: [fact("Acquisition", "Merchant in Limgrave"), fact("Weight", "12")],
    });
    expect(card.querySelector(".catalog-facts")?.textContent).toBe("Weight 12");
  });

  it("keeps two independently labelled equal numbers when the title replaces the summary", () => {
    const card = document.createElement("div");
    const fp = { ...fact("FP cost", "1"), label_zh: "消耗专注值" };
    appendModPreview(card, {
      summary_zh: "魔法剑", summary_en: "",
      facts: [fp, fp, { ...fact("Memory slots", "1"), label_zh: "记忆空格" }, fact("Version", "2")],
    }, ["魔法剑"]);
    expect(card.querySelector(".catalog-summary")).toBeNull();
    expect([...card.querySelectorAll("dl > div")].map(row => row.textContent)).toEqual([
      "消耗专注值 1", "记忆空格 1",
    ]);
  });

  it("keeps a disambiguation line and a summary without adding another row of facts", () => {
    const card = document.createElement("div");
    const hint = document.createElement("p");
    hint.className = "catalog-result-hint";
    hint.textContent = "单手剑";
    card.append(hint);
    appendModPreview(card, {
      summary_zh: "跳跃攻击使敌人失去平衡。", summary_en: "",
      facts: [fact("Skill", "Endure")],
    });
    expect(card.querySelector("dl")).toBeNull();
    expect(card.children).toHaveLength(2);
    expect(card.textContent).toBe("单手剑跳跃攻击使敌人失去平衡。");
  });
});
