import type { DetailSourceReference, EntryDetailResponse, SkillData, WeaponDetailData } from "../api/types";
import { isEn, t } from "../i18n";
import { GAME_BUILD } from "../loadout-source";
import { entryHash } from "../router";
import { currentConfig } from "./mechanic-configuration";

interface ReviewedAction {
  skill: string;
  classification: "dedicated" | "shared";
  replaceable: boolean;
  dlc?: boolean;
  zh: string;
  en: string;
}

// Bilingual input and effect summaries for reviewed default slots.
const actions: Record<string, ReviewedAction> = {
  "er:weapon:9060000": {
    skill: "er:skill:1178", classification: "dedicated", replaceable: false,
    zh: "收刀后接轻攻击或重攻击，拔刀时都会发出光波。",
    en: "After sheathing, a normal or strong attack releases a wave of light.",
  },
  "er:weapon:3000000": {
    skill: "er:skill:106", classification: "shared", replaceable: true,
    zh: "摆好架势后接重攻击，向上挑斩。",
    en: "Follow the stance with a strong attack for an upward cut.",
  },
  "er:weapon:9000000": {
    skill: "er:skill:114", classification: "shared", replaceable: true,
    zh: "收刀后接轻攻击或重攻击，快速拔刀斩。",
    en: "With the blade sheathed, use a normal or strong attack to draw and slash.",
  },
  "er:weapon:3090000": {
    skill: "er:skill:1008", classification: "dedicated", replaceable: false,
    zh: "举剑后暂时提高魔力攻击力，并让剑身附带冻伤效果。强化期间，蓄力攻击能发出光波。",
    en: "Raise the sword to briefly boost magic attack and coat the blade in frost. Charge an attack to release a wave of moonlight.",
  },
  "er:weapon:2140000": {
    skill: "er:skill:1019", classification: "dedicated", replaceable: false,
    zh: "摆好架势后，轻攻击发射魔力彗星，重攻击用火焰横扫前方。",
    en: "From the stance, use a normal attack to cast a comet or a strong attack to sweep flames ahead.",
  },
  "er:weapon:8030000": {
    skill: "er:skill:1175", classification: "dedicated", replaceable: false,
    zh: "上砍后借势翻身后撤，再按重攻击向敌人追击。",
    en: "The rising slash carries you back. Follow with a strong attack to step in and strike again.",
  },
  "er:weapon:9070000": {
    skill: "er:skill:1043", classification: "dedicated", replaceable: false,
    zh: "引下冰雷并挥刀下劈。劈砍结束后，冰雷还会在刀身上保留片刻。",
    en: "Call down ice lightning and strike downward. The lightning lingers on the blade after the cut.",
  },
  "er:weapon:3140000": {
    skill: "er:skill:1014", classification: "dedicated", replaceable: false,
    zh: "向前释放火焰。火焰击中敌人时能吸取生命值。",
    en: "Send flames forward to drain HP from enemies they hit.",
  },
  "er:weapon:4100000": {
    skill: "er:skill:1042", classification: "dedicated", replaceable: false,
    zh: "宣誓后暂时提高所有能力值，效果持续期间也会提高强韧度。",
    en: "Take the oath for a temporary boost to all attributes. Poise also rises while the oath lasts.",
  },
  "er:weapon:18040000": {
    skill: "er:skill:1010", classification: "dedicated", replaceable: false,
    zh: "高举军旗发号施令，提升自己和附近友军的攻击力与防御力。",
    en: "Raise the banner to boost attack and defense for you and nearby allies.",
  },
  "er:weapon:18080000": {
    skill: "er:skill:603", classification: "shared", replaceable: false,
    zh: "举起武器立誓，自己和周围友军都能获得攻击与防御加成。",
    en: "Hold the weapon aloft to grant an attack and defense bonus to yourself and nearby allies.",
  },
  "er:weapon:4020000": {
    skill: "er:skill:1038", classification: "dedicated", replaceable: false,
    zh: "命中后暂时降低敌人的生命值上限，并在一段时间内持续削减生命值。",
    en: "A hit temporarily lowers the target’s maximum HP and continues to drain HP over time.",
  },
  "er:weapon:2060000": {
    skill: "er:skill:1052", classification: "dedicated", replaceable: false,
    zh: "发动战技后，攻击附带圣属性伤害。战技生效期间，重攻击改为双剑连击。",
    en: "The skill adds holy damage to your attacks. While it lasts, a strong attack becomes a two-sword combo.",
  },
  "er:weapon:17500000": {
    skill: "er:skill:5190", classification: "dedicated", replaceable: false, dlc: true,
    zh: "用缠火的矛尖连击。重复输入战技可追击两次，最后一击会让周围地面刺出长矛。",
    en: "Strike with the flaming spear tip. Repeat the skill input for up to two follow-ups. The final thrust sends spears up from the ground.",
  },
  "er:weapon:67520000": {
    skill: "er:skill:5170", classification: "dedicated", replaceable: false, dlc: true,
    zh: "进入架势后，轻攻击连续发出光波，重攻击则旋转挥剑，用火焰横扫周围。",
    en: "From the stance, use a normal attack for waves of light or a strong attack to spin and sweep the area with fire.",
  },
};

function revision(refs: DetailSourceReference[], id: string) {
  const matches = Array.isArray(refs) ? refs.filter(ref => ref?.source_id === id) : [];
  const ref = matches[0];
  if (matches.length === 1 && ref?.kind === "fact" && ref.game_version === GAME_BUILD
    && /^sha256:[a-f0-9]{64}$/.test(ref.revision ?? "")) return ref.revision;
}

export function defaultSkill(detail: EntryDetailResponse) {
  const [section, duplicate] = detail.sections.filter(item => item?.kind === "skill");
  const data = section?.data as SkillData | undefined;
  const slot = data?.active_slot;
  const active = slot?.active_skill;
  if (duplicate || section?.availability !== "available" || slot?.state !== "resolved"
    || slot.capacity !== 1 || slot.active_source !== "default" || !active || !Array.isArray(slot.compatible_candidates)
    || typeof slot.is_replaceable !== "boolean" || !/^er:skill:\d+$/.test(active.entity_id)
    || !Array.isArray(data?.records) || data.records.length !== 1) return;
  const records = [slot.default_skill, active, data.records[0]];
  for (const record of records) {
    if (!record || record.entity_id !== active.entity_id || !record.is_default || !record.is_primary
      || record.slot_role !== "default_active"
      || record.resolution_status !== "resolved" || record.is_replaceable !== slot.is_replaceable
      || (record.binding_kind !== "built_in" && record.binding_kind !== "variant")) return;
  }
  return { slot, active, records, section };
}

function originalSkill(detail: EntryDetailResponse, skillId: string) {
  const skill = defaultSkill(detail);
  if (!skill || skill.section.context?.game_version !== GAME_BUILD || skill.section.context.context !== "shared"
    || skill.active.entity_id !== skillId || skill.slot.compatible_candidates.some(item => item?.entity_id === skillId)) return;
  const source = revision(skill.section.source_refs, "local_regulation");
  if (!source || skill.records.some(record => record?.canonical_target !== skillId || record.binding_kind !== "built_in"
    || record.classification !== skill.active.classification || revision(record.source_refs, "local_regulation") !== source
    || (isEn() ? record.name_en !== skill.active.name_en : record.name_zh !== skill.active.name_zh))) return;
  return { ...skill, source };
}

export function fixedWeaponSkill(detail: EntryDetailResponse, skillId: string | null) {
  const skill = skillId && originalSkill(detail, skillId);
  if (skill && !skill.slot.is_replaceable && !skill.slot.compatible_candidates.length) {
    const name = isEn() ? skill.active.name_en : skill.active.name_zh;
    if (typeof name === "string") return name.trim();
  }
}

export function weaponAction(detail: EntryDetailResponse, skillId: string, memberId: string):
  { text: string; label: string; href: string } | undefined {
  const action = actions[memberId];
  const entry = detail.entry;
  if (!action || action.skill !== skillId || detail.schema_version !== "entry-detail-v1"
    || detail.status !== "found" || detail.profile !== "local-full" || detail.mod_item
    || !detail.build_id?.trim() || !detail.data_version?.trim() || !Array.isArray(detail.sections)
    || entry?.entity_id !== memberId || entry.entity_type !== "weapon" || entry.detail_kind !== "weapon"
    || entry.subcategory !== "weapon" || entry.is_dlc !== (action.dlc ?? false)
    || !["available", "partial"].includes(entry.availability)) return;

  function section(kind: string) {
    const found = detail.sections.filter(item => item?.kind === kind);
    if (found.length === 1) return found[0];
  }
  const weapon = section("weapon");
  const equipment = weapon?.data as WeaponDetailData | undefined;
  if (!weapon || !["available", "partial"].includes(weapon.availability)
    || weapon.context?.game_version !== "1.17.1" || weapon.context.context !== "shared"
    || equipment?.equipment_type !== "weapon" || equipment.detail_kind !== "weapon"
    || equipment.stats?.length !== 1 || equipment.stats[0]?.projection_version !== "p10-equipment-v1"
    || !currentConfig(memberId, equipment.stats[0])) return;

  const skill = originalSkill(detail, skillId);
  const overview = section("overview");
  if (!skill || !overview || !["available", "partial"].includes(overview.availability)
    || skill.slot.is_replaceable !== action.replaceable || skill.active.classification !== action.classification) return;

  const { active, source } = skill;
  const label = isEn() ? active.name_en : active.name_zh;
  const description = isEn() ? active.description_en : active.description;
  if (revision(overview.source_refs, "local_regulation") !== source
    || !revision(overview.source_refs, isEn() ? "local_game_en_text" : "local_game_zh_text")
    || !label?.trim() || !description?.trim() || active.name_zh === "无战技" || active.name_en === "No Skill"
    || skill.records.some(record => (isEn() ? record?.description_en : record?.description) !== description)) return;
  const href = action.classification === "dedicated"
    ? entryHash(memberId) + "?anchor=skill-" + skillId.split(":").at(-1)
    : entryHash(skillId);
  return { text: t(action.zh, action.en), label, href };
}
