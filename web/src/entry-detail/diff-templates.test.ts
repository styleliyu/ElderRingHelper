import { afterEach, expect, it } from "vitest";
import { setLocale } from "../i18n";
import {
  citedBaseEntry, extractPublicDiffRows, hasPublicDiffContent, publicDiffCoverage, renderPublicDatasetDiffSection,
} from "./diff-view";
import type { DetailSection } from "../api/types";

const item = (vanilla_value: unknown, mod_value: unknown, field = "passive_effect") => (
  { field, vanilla_value, mod_value }
);
const sectionFor = (diff_items: unknown[]): DetailSection => ({
  kind: "dataset_diff", availability: "available", context: {}, source_refs: [],
  data: { dataset_id: "the-hollow-throne", status: "modified", diff_items },
});
const rows = (diff_items: unknown[]) => extractPublicDiffRows(sectionFor(diff_items));

afterEach(() => { setLocale("zh", false); });

it("only treats the current visible Mod record as a directional reference to a base game entry", () => {
  const owner = "convergence";
  const id = "er:weapon:9060000";
  const ref = { dataset_id: owner, paired_dataset_id: "eldenring", paired_entity_id: id, status: "modified" };
  const section: DetailSection = {
    kind: "dataset_diff", availability: "available", context: {}, source_refs: [], data: ref,
  };
  for (const status of ["modified", "unchanged", "partial"]) {
    expect(citedBaseEntry({ ...section, data: { ...ref, status } }, owner)).toBe(id);
  }
  expect(citedBaseEntry({ ...section, availability: "partial" }, owner)).toBe(id);
  expect(citedBaseEntry({ ...section, availability: "restricted_by_profile" }, owner)).toBeUndefined();
  expect(citedBaseEntry(section, "the-hollow-throne")).toBeUndefined();
  for (const patch of [
    { status: "removed" }, { status: "added" }, { status: "" }, { dataset_id: "eldenring" },
    { paired_dataset_id: owner }, { paired_entity_id: "er:weapon:other" }, { paired_entity_id: id + "?anchor=other" },
  ]) expect(citedBaseEntry({ ...section, data: { ...ref, ...patch } }, owner)).toBeUndefined();
});

it.each(["zh", "en"] as const)("cleans all known legacy effect placeholders before deduplication in %s", lang => {
  setLocale(lang, false);
  for (const status of ["bleed", "poison", "freeze", "disease", "madness", "sleep", "curse"]) {
    const token = "<?" + status + "ATKpwr?>";
    const result = rows([
      item("累积量表（" + token + "）", "大幅累积量表（" + token + "）", "EquipParamWeapon.spEffectMsgId0"),
      item("累积量表", "大幅累积量表"),
      item("Buildup 0", "Buildup 12 (" + token + ")"),
      item(0, 23, "status.bleed"),
    ]);
    expect(result).toHaveLength(3);
    expect(result[0]).toMatchObject({
      label: lang === "zh" ? "被动特效" : "Passive Effect", vanillaDisplay: "累积量表", modDisplay: "大幅累积量表",
    });
    expect(result[1]).toMatchObject({ vanillaDisplay: "Buildup 0", modDisplay: "Buildup 12" });
    expect(result[2]).toMatchObject({ vanillaDisplay: "0", modDisplay: "23" });
  }
});

it.each(["<?bleedATKpwr?>", "效果（<?newATKpwr?>）", "Effect <?unknown?>", "Effect &lt;?unknown?&gt;",
  "Effect <?unfinished", "Effect <?bleedATKpwr?> <?unmapped?>"])(
  "omits unresolved pairs without showing a spurious addition or removal for %s", bad => {
    expect(rows([
      item(bad, "Known"), item("Known", bad), item("First", bad, "description"),
      item(["First"], [bad], "effects"), { ...item("A", "B", "name_en"), delta: bad },
    ])).toEqual([]);
  },
);

it("被动特效的新增说明和移除说明不表示附魔能力改变", () => {
  const longText = "提示第一行\n提示第二行";
  const section = sectionFor([
    item(-1, "可附魔提示", "EquipParamWeapon.spEffectMsgId0"), item(null, "可附魔提示"),
    item(longText, null), item("旧说明", "新说明"), item(0, 1, "isEnhance"),
    item(8123, "未解析原版说明"), item("未解析模组说明", "9123"), item(0, "缺少原文"),
  ]);
  const root = renderPublicDatasetDiffSection(section);
  const cells = Array.from(root.querySelectorAll("tr[data-diff-field]"), tr =>
    Array.from(tr.querySelectorAll("td"), td => td.textContent));
  expect(cells).toEqual([
    ["被动特效", "—", "可附魔提示", "新增说明"], ["被动特效", "旧说明", "新说明", "变更"],
    ["可附魔", "否", "是", "启用"],
  ]);
  const details = root.querySelector('details[data-diff-field="passive_effect"]');
  expect(details?.querySelector("summary .detail-tag")?.textContent).toBe("移除说明");
  expect(details?.textContent).toContain(longText);
});

it("防御弹刀等级只展示双侧武器数值，缺值时保留参数提示", () => {
  const owner = "the-hollow-throne";
  const field = "EquipParamWeapon.guardBaseRepel";
  const section = sectionFor([item(10, 30, field), item(10, 30, "guardBaseRepel"), item(30, 35, "staminaGuardDef")]);
  expect(hasPublicDiffContent(section, owner)).toBe(true);
  expect(hasPublicDiffContent(section, "eldenring")).toBe(false);
  expect(hasPublicDiffContent(section, "convergence")).toBe(false);
  expect(publicDiffCoverage(section, owner)).toBeNull();
  expect(extractPublicDiffRows(section).map(r => [r.label, r.vanillaDisplay, r.modDisplay, r.deltaDisplay])).toEqual([
    ["防御强度", "30", "35", "+5"], ["防御弹刀等级", "10", "30", "+20"],
  ]);
  expect(rows([item(30, 0, "guardBaseRepel")])[0]).toMatchObject({ modDisplay: "0", deltaDisplay: "-30" });
  expect(rows([
    item(10, 30, "Magic.guardBaseRepel"), item(10, 30, "EquipParamWeapon.guardmotionCategory"),
    item(10, null, field), item(-1, 30, field), item(10, 10, field), item(10.5, 30, field),
    item(10, true, field), item("10", 30, field),
  ])).toEqual([]);
  const withNote = sectionFor([item(10, 30, "guardBaseRepel")]);
  withNote.data = { ...withNote.data, coverage_kind: "parameters" };
  expect(hasPublicDiffContent(withNote, owner)).toBe(true);
  expect(publicDiffCoverage(withNote, owner)).toBeNull();
  for (const diff_items of [[], [item(10, null, field)]]) {
    const missing = { ...withNote, data: { ...withNote.data, diff_items } };
    expect(hasPublicDiffContent(missing, owner)).toBe(false);
    expect(publicDiffCoverage(missing, owner)).toContain("尚无逐项数值对照");
    expect(publicDiffCoverage(missing, "eldenring")).toBeNull();
  }
});

it("二次投影只接受已核实的战灰、质变与布尔标签，保留反向开关含义", () => {
  const labeled = [
    item("否", "是", "isEnhance"), item("不可替换战灰", "可替换战灰", "gemMountType"),
    item("是", "否", "disableGemAttr"), item("普通", "血", "defaultWepAttr"),
  ];
  expect(rows(labeled)).toEqual(rows([
    item(0, 1, "isEnhance"), item(0, 2, "gemMountType"), item(0, 1, "disableGemAttr"), item(0, 11, "defaultWepAttr"),
  ]));
  expect(rows(labeled).map(r => [r.canonical, r.deltaDisplay])).toEqual([
    ["isEnhance", "启用"], ["gemMountType", "变更"], ["disableGemAttr", "关闭"], ["defaultWepAttr", "变更"],
  ]);
  expect(rows([
    item("否", "未核实", "isEnhance"), item(0, "否", "disableGemAttr"),
    item("普通", "Bullet#1", "defaultWepAttr"), item("普通", 11, "defaultWepAttr"),
    item("普通", "血", "gemMountType"), item(0, 1, "gemMountType"), item(0, 99, "defaultWepAttr"),
    item("否", "是", "EquipParamWeapon.isEnhance"), item("普通", "血", "EquipParamWeapon.defaultWepAttr"),
  ])).toEqual([]);
});
