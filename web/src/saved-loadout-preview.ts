import type { DetailStat } from "./api/types";
import { guardFields } from "./api/weapon-matrix";
import { element } from "./dom";
import { fieldName } from "./entry-detail/matrix-table";
import { configLabel, currentConfig } from "./entry-detail/mechanic-configuration";
import { attributeValue, signedBonus, type AttributeEffects } from "./loadout-attributes";
import { readPlayerStats, type PlayerStats } from "./player-stats";
import { handSummary, type EquippedHand } from "./saved-loadout-requirements";

interface Outfit {
  hands: EquippedHand[];
  load: { weight: number; pending: boolean; unknown: boolean; versions: ReadonlySet<string> };
  effects?: AttributeEffects;
}

type Summary = ReturnType<typeof handSummary>;
type Limit = Summary["rows"][number];

function change(before: string, after: string) {
  return before === after ? after : before + " → " + after;
}

function total({ hands, load }: Outfit) {
  if (!load.unknown && Number.isFinite(load.weight) && hands.every(item => item.hand)) return load.weight;
}

function weightChange(before: Outfit, after: Outfit, capacity?: number) {
  if (before.load.pending || after.load.pending) return "正在核对总重量…";
  const current = total(before), next = total(after);
  const values = change(String(current ?? "未知"), String(next ?? "未知"));
  const delta = current == null || next == null ? undefined : Number((next - current).toPrecision(12));
  const difference = delta == null ? "" : delta === 0 ? "（不变）" : "（" + (delta > 0 ? "+" : "") + delta + "）";
  const over = next != null && capacity && next > capacity ? "，超出上限" : "";
  return "总重量 " + values + difference + over;
}

function amount(value: number | undefined, partial: boolean) {
  if (value == null || (partial && !value)) return "未知";
  return (partial ? "≥" : "") + value;
}

function gapChange(before: Summary, after: Summary) {
  if (after.uncertain) return before.uncertain ? undefined : "换装后加成待核";
  const current = before.uncertain ? "未知" : amount(before.gap, before.incomplete || before.unfilled);
  const next = amount(after.gap, after.incomplete || after.unfilled);
  if (current === next) return;
  if (next === "未知") return after.incomplete ? "换装后缺口待核" : "基础属性待填";
  if (current === "未知") return "换装后缺口 " + next + " 点";
  return "属性缺口 " + change(current, next) + " 点";
}

function limitChange(before: Limit, after: Limit) {
  const oldNeed = amount(before.need, before.partial);
  const newNeed = amount(after.need, after.partial);
  const oldGap = amount(before.gap, before.partial);
  const newGap = amount(after.gap, after.partial);
  const gap = oldGap !== newGap && (before.gap || after.gap) ? "（差 " + change(oldGap, newGap) + "）" : "";
  if (oldNeed === newNeed && !gap) return;
  return after.label + " " + change(oldNeed, newNeed) + gap;
}

function scoreChange(before: Limit, after: Limit) {
  if (before.uncertain || after.uncertain || before.bonus == null || after.bonus == null || before.bonus === after.bonus) return;
  if (before.score == null || after.score == null || (before.over && after.over)) {
    return after.label + "加成 " + change(signedBonus(before.bonus), signedBonus(after.bonus));
  }
  return after.label + " " + change(attributeValue(before.score, before.over), attributeValue(after.score, after.over));
}

const defenses = ["guard_boost", ...guardFields] as const;

function shieldStat({ hand }: EquippedHand) {
  if (!hand?.shield || hand.stat?.projection_version !== "p10-equipment-v1") return;
  const { stat, config } = hand;
  const source = currentConfig(config.id, stat);
  if (source && source.level === config.level && source.affinity === config.affinity) return stat;
}

function guardValue(stat: DetailStat, key: typeof defenses[number]) {
  const group = key === "guard_boost" ? "guard_boost" : "guard_absorption";
  const omitted = stat.not_applicable_fields ?? [];
  if (!Array.isArray(omitted) || !omitted.every(field => typeof field === "string")
    || omitted.includes(group) || omitted.includes(group + "." + key)) return;
  const value = key === "guard_boost" ? stat.guard_boost : stat.guard_absorption?.[key];
  if (typeof value === "number" && Number.isFinite(value) && value >= 0) return Number(value.toFixed(5));
}

function shieldChanges(from: EquippedHand, to: EquippedHand, settings: string) {
  if (!from.edition || from.edition !== to.edition) return;
  const before = shieldStat(from), after = shieldStat(to);
  if (!before || !after) return;
  const group = element("span", "saved-loadout__changes");
  for (const key of defenses) {
    const a = guardValue(before, key), b = guardValue(after, key);
    if (a == null || b == null || a === b) continue;
    const boost = key === "guard_boost";
    const name = boost ? "防御强度" : fieldName(key);
    const unit = boost ? "" : "%";
    const delta = signedBonus(Number((b - a).toFixed(5))) + (boost ? "" : " 个百分点");
    group.append(element("span", undefined, name + " " + a + unit + " → " + b + unit + "（" + delta + "）"));
  }
  if (!group.childElementCount) return;
  group.prepend(element("span", "muted", to.slot + " · 盾牌格挡" + (settings ? " · " + settings : "")));
  return group;
}

export function handSwapPreview(
  before: Outfit, after: Outfit, edition?: string, capacity?: number, vacated?: string,
  player: PlayerStats | null = readPlayerStats(),
) {
  const preview = element("span", "saved-loadout__preview");
  const hands = [...before.hands, ...after.hands];
  if (hands.some(item => item.pending) || before.effects?.pending || after.effects?.pending) {
    preview.textContent = "正在核对装备…";
    return preview;
  }
  const editions = new Set([...before.load.versions, ...after.load.versions]);
  if (edition) editions.add(edition);
  for (const item of hands) if (item.edition) editions.add(item.edition);
  if (editions.size > 1) {
    preview.textContent = "装备版本不同，暂不对比";
    return preview;
  }
  const legacy = !before.effects && !after.effects;
  const current = handSummary(before.hands, player, before.effects);
  const next = handSummary(after.hands, player, after.effects);
  const scores: string[] = [];
  const limits: string[] = [];
  for (const [index, row] of next.rows.entries()) {
    const previous = current.rows[index]!;
    const score = scoreChange(previous, row);
    if (score) scores.push(score);
    const limit = limitChange(previous, row);
    if (limit) limits.push(limit);
  }
  if (legacy || vacated) preview.append(element("strong", undefined, vacated ? "换装预览 · 腾出" + vacated : "换装预览"));
  for (const item of after.hands) {
    const from = before.hands.find(other => other.slot === item.slot);
    if (!item.hand || from?.hand === item.hand) continue;
    const setting = configLabel(item.hand.config);
    const previous = from?.hand ? configLabel(from.hand.config) : "未知";
    const settings = !from ? setting : previous !== setting ? change(previous, setting) : "";
    const guard = from && shieldChanges(from, item, settings);
    if (guard) preview.append(guard);
    else if (settings && (item.hand.plan || from?.hand?.plan)) {
      preview.append(element("span", "", item.slot + " · " + settings));
    }
  }
  if (legacy) preview.append(element("span", undefined, weightChange(before, after, capacity)));
  for (const score of scores) preview.append(element("span", undefined, score));
  const gap = gapChange(current, next);
  if (gap) preview.append(element("span", undefined, gap));
  if (limits.length) {
    const partial = current.incomplete || next.incomplete;
    const group = element("span", "saved-loadout__changes");
    group.append(element("span", "muted", partial ? "手槽门槛（部分未知）" : "手槽门槛"));
    for (const text of limits) group.append(element("span", undefined, text));
    preview.append(group);
  }
  preview.hidden = !preview.childElementCount;
  return preview;
}
