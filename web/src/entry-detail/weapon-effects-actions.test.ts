import { afterEach, describe, expect, it } from "vitest";

import type { DetailSection, EntryDetailResponse, SkillRecord, WeaponSkillSlot } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { hasDetailContent, renderDetailSection } from "./registry";
import { fixedWeaponSkill, weaponAction } from "./weapon-effects-actions";

const game = "exe 2.7.1.0; Steam build 25080141";
const regulation = { source_id: "local_regulation", kind: "fact" as const, game_version: game, revision: "sha256:" + "a".repeat(64) };
const parameter = { ...regulation, game_version: "1.17.1", revision: "sha256:" + "b".repeat(64) };

function sample(weapon = "9060000", id = "1178", dedicated = true, replaceable = !dedicated) {
  const member = "er:weapon:" + weapon;
  const skill = "er:skill:" + id;
  const record: SkillRecord = {
    entity_id: skill, name_zh: "测试战技", name_en: "Training skill",
    description: "测试说明", description_en: "Training description",
    classification: dedicated ? "dedicated" : "shared", binding_kind: "built_in",
    is_primary: true, slot_role: "default_active", is_default: true, is_replaceable: replaceable,
    resolution_status: "resolved", canonical_target: skill, linked_weapons: [], reference_values: [],
    source_refs: [{ ...regulation }],
  };
  const slot: WeaponSkillSlot = {
    capacity: 1, state: "resolved", active_source: "default", is_replaceable: replaceable,
    default_skill: structuredClone(record), active_skill: structuredClone(record), compatible_candidates: [],
  };
  const section: DetailSection = {
    kind: "skill", availability: "available", context: { context: "shared", game_version: game },
    data: { records: [record], active_slot: slot }, source_refs: [{ ...regulation }],
  };
  const overview: DetailSection = {
    kind: "overview", availability: "available", context: { context: "shared", game_version: game },
    source_refs: [{ ...regulation }, { ...regulation, source_id: "local_game_zh_text" },
      { ...regulation, source_id: "local_game_en_text" }],
  };
  const equipment: DetailSection = {
    kind: "weapon", availability: "available", context: { game_version: "1.17.1", context: "shared" },
    source_refs: [parameter], data: { equipment_type: "weapon", detail_kind: "weapon", stats: [{
      context: "shared", game_version: "1.17.1", projection_version: "p10-equipment-v1",
      affinity: "standard", upgrade_level: 0, source_refs: [parameter],
    }] },
  };
  const detail: EntryDetailResponse = {
    schema_version: "entry-detail-v1", status: "found", profile: "local-full", build_id: "local", data_version: "verified",
    links: { self: "", legacy_entity: "" },
    entry: { entity_id: member, entity_type: "weapon", detail_kind: "weapon", subcategory: "weapon",
      name_zh: "测试武器", name_en: "Training weapon", is_dlc: false, availability: "available", aliases: [] },
    sections: [overview, equipment, section],
  };
  return { detail, member, skill, slot, record, section, overview, equipment };
}

afterEach(() => setLocale("zh", false));

describe("reviewed weapon actions", () => {
  it("reports a locked default only for a resolved matching skill and verified binding", () => {
    const { detail, skill, slot, record } = sample();
    expect(fixedWeaponSkill(detail, skill)).toBe("测试战技");
    setLocale("en", false);
    expect(fixedWeaponSkill(detail, skill)).toBe("Training skill");
    expect(fixedWeaponSkill(detail, null)).toBeUndefined();
    expect(fixedWeaponSkill(detail, "er:skill:114")).toBeUndefined();
    const editable = sample("3000000", "106", false);
    expect(fixedWeaponSkill(editable.detail, editable.skill)).toBeUndefined();
    slot.compatible_candidates.push(editable.record);
    expect(fixedWeaponSkill(detail, skill)).toBeUndefined();
    slot.compatible_candidates.pop();
    record.is_replaceable = true;
    expect(fixedWeaponSkill(detail, skill)).toBeUndefined();
    record.is_replaceable = false;
    record.source_refs = [];
    expect(fixedWeaponSkill(detail, skill)).toBeUndefined();
  });

  it.each([
    ["9060000", "1178", "光波", "wave of light"],
    ["3090000", "1008", "蓄力", "frost"],
    ["2140000", "1019", "火焰", "comet"],
    ["8030000", "1175", "追击", "strike again"],
    ["9070000", "1043", "冰雷", "ice lightning"],
    ["3140000", "1014", "吸取", "drain HP"],
    ["4100000", "1042", "强韧度", "Poise"],
    ["18040000", "1010", "友军", "nearby allies"],
    ["4020000", "1038", "生命值上限", "maximum HP"],
    ["2060000", "1052", "战技生效期间", "two-sword combo"],
    ["17500000", "5190", "追击两次", "two follow-ups"],
    ["67520000", "5170", "光波", "waves of light"],
  ] as const)("links the summary to a visible default skill on %s", (weapon, id, zh, en) => {
    const { detail, member, skill, section } = sample(weapon, id);
    if (weapon === "17500000" || weapon === "67520000") {
      expect(weaponAction(detail, skill, member)).toBeUndefined();
      detail.entry.is_dlc = true;
    }
    for (const locale of ["zh", "en"] as const) {
      setLocale(locale, false);
      const result = weaponAction(detail, skill, member)!;
      expect(result.href).toBe(entryHash(member) + "?anchor=skill-" + id);
      expect(result.text).toContain(locale === "en" ? en : zh);
      expect(result.text).not.toMatch(/可附魔|可涂油|buffable|grease/i);
      expect(result.label).toBe(locale === "en" ? "Training skill" : "测试战技");
      if (locale === "en") expect(result.text).not.toMatch(/[\u3400-\u9fff]/);
      expect(hasDetailContent(section, detail.entry, detail.sections)).toBe(true);
      const content = renderDetailSection(section, detail.entry, detail.sections);
      expect(content.querySelectorAll(".skill-slot #skill-" + id)).toHaveLength(1);
    }
  });

  it.each([
    ["3000000", "106", true, "上挑", "upward cut"],
    ["9000000", "114", true, "拔刀", "sheathed"],
    ["18080000", "603", false, "防御", "defense"],
  ] as const)("links a shared skill to its entry on %s independently of replaceability", (weapon, id, swap, zh, en) => {
    const { detail, skill, member } = sample(weapon, id, false, swap);
    const result = weaponAction(detail, skill, member)!;
    expect(result.href).toBe(entryHash(skill));
    expect(result.text).toContain(zh);
    setLocale("en", false);
    expect(weaponAction(detail, skill, member)?.text).toContain(en);
  });

  it("rejects a mismatched selected member, another skill and an unreviewed holder of the same skill", () => {
    const { detail, skill, member } = sample("3000000", "106", false);
    expect(weaponAction(detail, skill, "er:weapon:9000000")).toBeUndefined();
    expect(weaponAction(detail, "er:skill:114", member)).toBeUndefined();
    detail.entry.entity_id = "er:weapon:777";
    expect(weaponAction(detail, skill, detail.entry.entity_id)).toBeUndefined();
  });

  it.each<[string, (s: ReturnType<typeof sample>) => void]>([
    ["missing build", s => { s.detail.build_id = ""; }],
    ["missing data version", s => { s.detail.data_version = ""; }],
    ["hidden weapon", s => { s.detail.entry.availability = "no_data"; }],
    ["different edition", s => { s.detail.entry.is_dlc = true; }],
    ["wrong stat version", s => { s.equipment.context.game_version = game; }],
    ["missing stat", s => { s.equipment.data!.stats = []; }],
    ["wrong executable", s => { s.section.context.game_version = "other"; }],
    ["wrong context", s => { s.section.context.context = "pvp"; }],
    ["partial skill", s => { s.section.availability = "partial"; }],
    ["missing skill section", s => { s.detail.sections.pop(); }],
    ["ambiguous skill section", s => { s.detail.sections.push(s.section); }],
    ["wrong active", s => { s.slot.active_skill!.entity_id = "er:skill:10"; }],
    ["hidden No Skill", s => { s.slot.active_skill!.name_en = "No Skill"; }],
    ["no default", s => { s.slot.default_skill = null; }],
    ["compatible only", s => { s.slot.default_skill!.binding_kind = "ash_compatible"; }],
    ["duplicate anchor", s => { s.slot.compatible_candidates.push(s.record); }],
    ["unresolved", s => { s.slot.state = "unresolved"; }],
    ["changed classification", s => { s.record.classification = "shared"; }],
    ["other canonical target", s => { s.record.canonical_target = "er:skill:114"; }],
    ["different source", s => { s.overview.source_refs[0]!.revision = parameter.revision; }],
    ["unverified binding", s => { s.slot.active_skill!.source_refs[0]!.kind = "opinion"; }],
    ["missing source", s => { s.section.source_refs = []; }],
    ["contradictory metadata", s => { s.record.description = "冲突"; }],
  ])("omits the action for %s", (_, change) => {
    const value = sample();
    change(value);
    expect(weaponAction(value.detail, value.skill, value.member)).toBeUndefined();
  });

  it("requires the visible description and local text source in the current language", () => {
    const { detail, skill, member, slot, overview } = sample();
    overview.source_refs = overview.source_refs.filter(ref => ref.source_id !== "local_game_en_text");
    expect(weaponAction(detail, skill, member)).toBeDefined();
    slot.active_skill!.description = "";
    expect(weaponAction(detail, skill, member)).toBeUndefined();
    setLocale("en", false);
    expect(weaponAction(detail, skill, member)).toBeUndefined();
  });
});
