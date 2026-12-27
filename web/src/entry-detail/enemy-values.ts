import type { EnemyStat } from "../api/types";
import { ENEMY_PHASE_LABELS_EN, isEn, t } from "../i18n";
import type { EnemyColumn, EnemyComparison } from "./enemy-compare";

const DAMAGE = ["physical", "strike", "slash", "pierce", "magic", "fire", "lightning", "holy"];
const STATUS = ["bleed", "frost", "poison", "scarlet_rot", "sleep", "madness", "death_blight"];

const ENEMY_PHASES: Record<string, [string, string?]> = {
  boss_phase_1: ["第一阶段"], boss_phase_2: ["第二阶段"], beast_clergyman: ["野兽祭司"],
  black_blade: ["黑剑玛利喀斯"], blade_of_miquella: ["第一阶段 · 米凯拉的锋刃"], goddess_of_rot: ["第二阶段 · 腐败女神"],
  first_elden_lord_phase_1: ["第一阶段 · 葛孚雷"], hoarah_loux: ["第二阶段 · 荷莱·露"],
  first_elden_lord_phase_2: ["黄金幻影 · 葛孚雷"],
  god_devouring_serpent: ["噬神大蛇", "God-Devouring Serpent"],
  lord_of_blasphemy: ["亵渎君王拉卡德", "Rykard, Lord of Blasphemy"],
  starscourge: ["碎星拉塔恩", "Starscourge Radahn"],
  promised_consort: ["约定之王拉塔恩", "Promised Consort Radahn"],
  consort_of_miquella: ["米凯拉的王拉塔恩", "Radahn, Consort of Miquella"],
  lord_of_blood: ["鲜血君王蒙格", "Mohg, Lord of Blood"], the_omen: ["恶兆之子蒙格", "Mohg, the Omen"],
  impaler: ["穿刺者梅瑟莫", "Messmer the Impaler"], base_serpent: ["恶之蛇梅瑟莫", "Base Serpent Messmer"],
};

export function enemyPhase(stat: EnemyStat): string | undefined {
  if (!stat.phase || !Object.hasOwn(ENEMY_PHASES, stat.phase)) return;
  const names = ENEMY_PHASES[stat.phase]!;
  return isEn() ? names[1] ?? ENEMY_PHASE_LABELS_EN[stat.phase] : names[0];
}

interface Measure {
  key: string;
  label: string;
  shown: string;
  value: number | null;
  unit: "hp" | "points" | "percent";
}

interface Group {
  title: string;
  rows: Measure[];
  notes: string[];
}

export interface EnemyRecord {
  stat: EnemyStat;
  column: EnemyColumn;
  base: Group;
  damage: Group;
  resistance: Group;
}

function cycle(stat: EnemyStat): number | null {
  return stat.cycle != null && Number.isSafeInteger(stat.cycle) && stat.cycle >= 0
    && !stat.limitations.includes("cycle_unverified") ? stat.cycle : null;
}

function mode(stat: EnemyStat) {
  if (!stat.limitations.includes("multiplayer_unverified")) {
    switch (stat.multiplayer) {
      case "single_player": case "solo": return "solo";
      case "coop": case "co_op": return "coop";
      case "multiplayer": return "multiplayer";
    }
  }
  return null;
}

export function enemyCycle(stat: EnemyStat): string {
  const value = cycle(stat);
  return value == null ? t("周目未核实", "Cycle unverified") : t("周目 ", "Cycle ") + value;
}

export function enemyMode(stat: EnemyStat): string {
  switch (mode(stat)) {
    case "solo": return t("单人", "Solo");
    case "coop": return t("合作", "Co-op");
    case "multiplayer": return t("联机", "Multiplayer");
    default: return t("联机条件未核实", "Multiplayer unverified");
  }
}

function signed(value: number): string {
  return (value > 0 ? "+" : "") + value;
}

// Single-record and pinned views must give the same meaning to missing values,
// numeric thresholds and separately verified immunity.
export function enemyValues(
  stat: EnemyStat, column: EnemyColumn, immunityEvidence: boolean, label: (key: string) => string | undefined,
): EnemyRecord {
  const missing = t("暂无数据", "N/A");
  const points = t(" 点", " pts");
  const base: Group = {
    title: t("基础数值", "Base Stats"),
    rows: [
      { key: "hp", label: t("基础血量", "Base HP"), unit: "hp", value: stat.hp,
        shown: stat.hp == null ? missing : stat.hp + " HP" },
      { key: "stance", label: t("基础架势", "Base Stance"), unit: "points", value: stat.stance,
        shown: stat.stance == null ? missing : stat.stance + points },
    ],
    notes: [],
  };
  const damage: Group = {
    title: t("伤害减免", "Damage Negation"),
    rows: DAMAGE.map(key => {
      const n = stat.damage_negation[key];
      const value = n != null && Number.isFinite(n) ? n : null;
      return { key, label: label(key)!, unit: "percent", value, shown: value == null ? missing : signed(value) + "%" };
    }),
    notes: [t("正值减少所受伤害，负值增加所受伤害。",
      "Positive values reduce incoming damage. Negative values increase it.")],
  };
  const resistance: Group = {
    title: t("基础异常抗性阈值", "Base Status Thresholds"),
    rows: STATUS.map(key => {
      const item = stat.resistances[key];
      const value = item?.state === "known" && item.threshold != null
        && Number.isFinite(item.threshold) && item.threshold >= 0 ? item.threshold : null;
      let shown = value == null ? missing : value + points;
      if (item?.state === "immune" && item.threshold === null) {
        shown = immunityEvidence && !stat.limitations.includes("immunity_unverified")
          ? t("免疫", "Immune") : t("免疫待核实", "Immunity unverified");
      }
      return { key, label: label(key)!, unit: "points", value, shown };
    }),
    notes: [],
  };
  if (resistance.rows.some(row => row.value === 999)) resistance.notes.push(t(
    "数值 999 保留为阈值。免疫状态需要单独依据。", "999 is a threshold. Immunity requires separate evidence.",
  ));
  if (stat.limitations.includes("repeat_proc_unverified")) resistance.notes.push(t(
    "再次触发所需的累积值尚未核实。", "Thresholds for repeat triggers are unverified.",
  ));
  return { stat, column, base, damage, resistance };
}

function comparisonLimits(a: EnemyStat, b: EnemyStat): string[] {
  const left = a.encounter;
  const right = b.encounter;
  const reasons: string[] = [];
  // The checked member, base record and a single linked instance are required
  // together. An identical phase caption, area or parameter value proves none of them.
  if (left?.basis === "phase_record" && right?.basis === "phase_record") {
    reasons.push(t("已核对各阶段的基础参数，转阶段时的修正尚未核实。",
      "The phase records confirm base stats. Transition modifiers are unverified."));
  } else if (!left || !right || left.game_version !== right.game_version || left.member_id !== right.member_id
    || left.member_type !== right.member_type || left.is_dlc == null || left.is_dlc !== right.is_dlc
    || left.basis !== "healthbar" || right.basis !== "healthbar"
    || left.instance_count !== 1 || right.instance_count !== 1
    || !/^npc:[0-9]+$/.test(a.variant_id) || a.variant_id !== b.variant_id) {
    reasons.push(t("无法确认两组参数属于同一次遭遇中的同一对象。",
      "The records do not establish the same enemy in the same encounter."));
  } else if (!a.phase || !b.phase || a.phase === b.phase
    || !Object.hasOwn(ENEMY_PHASES, a.phase) || !Object.hasOwn(ENEMY_PHASES, b.phase)) {
    reasons.push(t("两条记录未明确区分阶段。", "The records do not identify distinct phases."));
  } else if (a.regions.length !== 1 || !a.regions[0]?.trim() || b.regions.length !== 1
    || a.regions[0] !== b.regions[0]
    || [...a.limitations, ...b.limitations].some(flag => ![
      "cycle_unverified", "multiplayer_unverified", "repeat_proc_unverified", "immunity_unverified",
    ].includes(flag))) {
    reasons.push(t("区域或战斗修正条件尚未核对一致。", "Area and combat modifiers are not confirmed to match."));
  }
  const unknownCycle = cycle(a) == null || cycle(b) == null;
  const unknownMode = !mode(a) || !mode(b) || mode(a) === "multiplayer" || mode(b) === "multiplayer";
  if (unknownCycle && unknownMode) {
    reasons.push(t("周目与参与条件尚未核实。", "Cycle and play mode are unverified."));
  } else {
    if (unknownCycle) reasons.push(t("周目尚未核实。", "Cycle unverified."));
    else if (cycle(a) !== cycle(b)) reasons.push(t("两边的周目不同。", "The cycles differ."));
    if (unknownMode) reasons.push(t("参与条件尚未核实。", "Play mode unverified."));
    else if (mode(a) !== mode(b)) reasons.push(t("两边的参与条件不同。", "The play modes differ."));
  }
  return reasons;
}

function difference(a: Measure, b: Measure): string | undefined {
  if (a.key !== b.key || a.unit !== b.unit || a.value == null || b.value == null) return;
  const delta = b.value - a.value;
  if (!Number.isFinite(delta)) return;
  const unit = a.unit === "percent" ? t(" 个百分点", " pp") : a.unit === "hp" ? " HP" : t(" 点", " pts");
  return signed(Number(delta.toPrecision(12))) + unit;
}

export function compareEnemyValues(base: EnemyRecord, active: EnemyRecord): EnemyComparison {
  const reasons = comparisonLimits(base.stat, active.stat);
  const shared = base.stat.hp_shared || active.stat.hp_shared;
  const groups = (["base", "damage", "resistance"] as const).map(kind => ({
    title: base[kind].title,
    notes: [...new Set([...base[kind].notes, ...active[kind].notes])],
    rows: base[kind].rows.map(left => {
      const right = active[kind].rows.find(row => row.key === left.key)!;
      return {
        key: left.key, label: left.label, baseline: left.shown, current: right.shown,
        delta: reasons.length || (shared && left.key === "hp") ? undefined : difference(left, right),
      };
    }),
  }));
  if (shared) {
    const side = base.stat.hp_shared && active.stat.hp_shared ? t("两边", "Both columns show ")
      : base.stat.hp_shared ? t("基准列", "The baseline shows ") : t("当前列", "The current column shows ");
    groups[0]!.notes.push(side + t("显示的是共用血量基础值，不代表进入该阶段时的剩余血量。",
      "base HP for a shared health bar. Remaining HP at the transition is unknown."));
  }
  if (!reasons.length) groups[0]!.notes.push(t(
    "差值按当前值减去基准值。缺少可比数值的项目以横线表示。",
    "Change is current minus baseline. A dash marks values that cannot be compared.",
  ));
  return { baseline: base.column, current: active.column, reasons, groups };
}
