import { afterEach, expect, it } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import { setLocale } from "../i18n";
import { decorateGuideInputs } from "./guide-inputs";
import { guideProfile } from "./guide-profile";

const clever = "clever-guide";

function paragraph(text: string): HTMLParagraphElement {
  const p = document.createElement("p");
  p.className = "detail-description";
  p.textContent = text;
  return p;
}

function profile(...facts: [string, string][]): HTMLElement {
  const root = document.createElement("section");
  root.className = "guide-profile";
  const title = document.createElement("h2");
  title.textContent = "Moves";
  root.append(title);
  if (facts.length) {
    const list = document.createElement("dl");
    list.className = "mod-facts";
    for (const [label, value] of facts) {
      const row = document.createElement("div");
      const dt = document.createElement("dt");
      const dd = document.createElement("dd");
      dt.textContent = label;
      dd.textContent = value;
      row.append(dt, dd);
      list.append(row);
    }
    root.append(list);
  }
  return root;
}

function caps(root: ParentNode): (string | null)[] {
  return Array.from(root.querySelectorAll("kbd.guide-input"), el => el.textContent);
}

function equivalents(root: ParentNode): (string | null)[] {
  return Array.from(root.querySelectorAll(".guide-input-pair"), el => el.textContent);
}

afterEach(() => setLocale("zh", false));

it("uses the guide profile's actual detached summary and fact list without decorating the original excerpt", () => {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
  detail.sections = [];
  detail.entry.description = "旧说明按 RT。";
  detail.mod_item = {
    summary_zh: "按住 L2，观察来招。", summary_en: "Hold L2.",
    facts: [{ label_zh: "追击", label_en: "Follow-up", value_zh: "接 R1 或 R2。", value_en: "Use R1 or R2." }],
    sources: [], image_url: null,
  };
  const { overview, intro, excerpt } = guideProfile(detail, clever);
  decorateGuideInputs(overview, intro, clever);
  expect(caps(intro!)).toEqual(["L2"]);
  expect(caps(overview)).toEqual(["R1", "R2"]);
  expect(excerpt.querySelector("p")?.textContent).toBe("旧说明按 RT。");
  expect(caps(excerpt)).toEqual([]);
  expect(overview.querySelectorAll(".guide-input-legend")).toHaveLength(1);
});

it("keeps a detached intro, labels, release timing and charge sequence verbatim", () => {
  const text = "按住 L2 收刀。按 R1 释放重力波，接 R2 瞬移。\n来招将至时松开 L2。";
  const intro = paragraph(text);
  const root = profile(["松开 L2", "准备弹反"], ["重击", "按住 R2 / RT 蓄力。"]);
  const original = root.querySelector(".mod-facts")!.textContent;
  decorateGuideInputs(root, intro, clever);
  expect(intro.textContent).toBe(text);
  expect(caps(intro)).toEqual(["L2", "R1", "R2", "L2"]);
  expect(caps(root)).toEqual(["L2", "R2", "RT"]);
  expect(root.querySelector(".mod-facts")!.textContent).toBe(original);
  expect(equivalents(root)).toEqual(["L2 / LT", "R1 / RB"]);
  expect(root.querySelector("h2 + [role=note]")?.textContent).toContain("默认键位");
  expect(intro.querySelector("kbd")?.title).toContain("PlayStation L2 / Xbox LT");
});

it("keeps the Xbox-only Graceborne combo in its original order and never invents an input chain", () => {
  setLocale("en", false);
  const sequence = "Use heavy, light, light, heavy (RT → RB → RB → RT).";
  const root = profile(["Combo", sequence], ["Skill", "Hold LT and press RB or RT."]);
  decorateGuideInputs(root, null, "graceborne-guide");
  expect(caps(root.querySelector("dd")!)).toEqual(["RT", "RB", "RB", "RT"]);
  expect(root.querySelector("dd")?.textContent).toBe(sequence);
  expect(equivalents(root)).toEqual(["L2 / LT", "R1 / RB", "R2 / RT"]);
  const note = root.querySelector("[role=note]")!;
  expect(note.textContent).toContain("Default controls");
  expect(note.textContent).not.toMatch(/→|hold|press|重击|默认/);
});

it("preserves English face-button words and separate keyboard alternatives without a second legend", () => {
  setLocale("en", false);
  const root = profile(
    ["Right-hand toggle", "Hold Triangle and tap R1, Y and RB on Xbox, or E and left click on PC."],
    ["Jump", "Jump with Cross / A / F, then use a light attack."],
    ["Backstep", "Circle / B / Space. A shield can change the active skill."],
    ["Guard", "Use L1 / LB."],
    ["Skill", "L2 / LT / Shift + right click."],
  );
  const original = root.textContent;
  decorateGuideInputs(root, null, clever);
  expect(root.textContent).toBe(original);
  expect(caps(root)).toEqual(["Triangle", "R1", "Y", "RB", "Cross", "A", "Circle", "B", "L1", "LB", "L2", "LT"]);
  expect(root.querySelector(".guide-input-legend")).toBeNull();
  expect(root.querySelector("kbd")?.title).toContain("Controller defaults");
});

it("labels controller glyphs for speech without replacing their text", () => {
  const root = profile(
    ["切换握法", "按住 △ 接 R1，Xbox 用 Y 接 RB。"],
    ["跳跃", "起跳后在空中再按 × / A。"],
    ["后撤步", "○ / B / 空格。"],
  );
  const body = paragraph("手柄 Y/△。");
  root.append(body);
  const original = root.textContent;
  decorateGuideInputs(root, null, clever);
  expect(caps(root)).toEqual(["△", "R1", "Y", "RB", "×", "A", "○", "B", "Y", "△"]);
  expect(root.textContent).toBe(original);
  expect(Array.from(root.querySelectorAll("kbd[role=img]"), k => k.getAttribute("aria-label")))
    .toEqual(["PlayStation 三角键", "PlayStation 叉键", "PlayStation 圆圈键", "PlayStation 三角键"]);
});

it("does not read item IDs, URLs, upgrade levels, scaling, names or quantities as gamepad instructions", () => {
  const root = profile(
    ["资源 ID", "R1"], ["编号", "LT"], ["Attribute scaling", "Str B · Dex A+"],
    ["版本", "Lv2 · LV2 · +2 · 1.17.1"], ["名称", "Yūki, Y axis, Cross the bridge. Triangle crest."],
    ["数量", "× 3、○、4 × 2、B-"], ["资料", "ID: R2, id=RB, 编号 LT, Lv. L1, skill-R2, 32_LB, L22, ART, RT2."],
    ["备注", "ID [L2]，编号（R2），10 LB，关闭光线追踪 (RT)。"],
    ["来源", "er:weapon:clever-guide-L2 https://example.org/R1?x=LT"],
  );
  const original = root.innerHTML;
  decorateGuideInputs(root, null, clever);
  expect(root.innerHTML).toBe(original);
});

it("recognizes explicit grip inputs and adjacent Chinese text but leaves ordinary letters alone", () => {
  const root = profile(["按键", "按住Y+RB，松开Y。按住△+R1。坐标轴 X 和 Y。"]);
  const original = root.textContent;
  decorateGuideInputs(root, null, clever);
  expect(caps(root)).toEqual(["Y", "RB", "Y", "△", "R1"]);
  expect(root.textContent).toBe(original);
  expect(root.querySelector(".guide-input-legend")).toBeNull();
});

it("does not touch archives, citations, linked items or controller-like text in unrelated datasets", () => {
  const root = profile(["装备", ""]);
  const link = document.createElement("a");
  link.href = "#R2";
  link.textContent = "R2";
  root.querySelector("dd")!.append(link);
  const archive = document.createElement("details");
  archive.append(paragraph("Press L2 and R1."));
  root.append(archive);
  const original = root.innerHTML;
  decorateGuideInputs(root, null, clever);
  expect(root.innerHTML).toBe(original);
  expect(root.querySelector("a")).toBe(link);
  const intro = paragraph("Press RT.");
  for (const id of ["reforged-guide", "onimusha-guide", "age-of-night-guide", "eldenring"]) {
    decorateGuideInputs(root, intro, id);
    expect(caps(intro)).toEqual([]);
    expect(root.innerHTML).toBe(original);
  }
});

it("handles a summary without facts, preserves literal markup, and is idempotent", () => {
  const root = profile();
  const body = paragraph("L2→R1，松开L2。<img src=x> <b>按住</b>");
  root.append(body);
  const original = body.textContent;
  decorateGuideInputs(root, null, clever);
  const once = root.innerHTML;
  decorateGuideInputs(root, null, clever);
  expect(root.innerHTML).toBe(once);
  expect(caps(body)).toEqual(["L2", "R1", "L2"]);
  expect(body.textContent).toBe(original);
  expect(root.querySelector("img, b, kbd kbd")).toBeNull();
  expect(root.querySelectorAll(".guide-input-legend")).toHaveLength(1);
});
