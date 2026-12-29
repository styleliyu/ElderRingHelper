import type { ApiClient } from "../api/client";
import { enchantmentGroup } from "../api/enchantment-medium";
import type { DetailStat, EntryDetailResponse } from "../api/types";
import { attributes, matchesMatrix, type MatrixRow } from "../api/weapon-matrix";
import { button, element, textLink } from "../dom";
import { displayEntryNames } from "../i18n";
import type { PlayerStats } from "../player-stats";
import type { CatalogResponse } from "../search/catalog";
import { floorDisplayedStat } from "../stat-display";
import { mechanicLabel } from "./entry-summary";
import { weaponHref } from "./mechanic-configuration";
import { sameEdition } from "./mechanic-connections";
import { spellCost, type EffectLink } from "./weapon-coating";
import { readWorkshopConditions, selectedWeapon } from "./weapon-effects";
import { castingAttributes, castingBonus } from "./workshop-casting";
import "./workshop-catalyst.css";

type Catalog = CatalogResponse & { dataset_id?: string; build_id: string };
type Choice = Catalog["items"][number];
type Catalyst = NonNullable<Awaited<ReturnType<typeof readWorkshopConditions>>>;
type School = "sorcery" | "incantation";

// The vanilla catalog groups types 57 and 61 without per-item hints. These
// 1.17.1 members have explicit left-hand and casting flags. Recheck on selection.
const dual = "er:weapon:33510000";
const tools = {
  sorcery: new Set([
    33000000, 33040000, 33050000, 33060000, 33090000, 33120000, 33130000, 33170000, 33180000, 33190000,
    33200000, 33210000, 33230000, 33240000, 33250000, 33260000, 33270000, 33280000, 33510000, 33520000,
  ].map(id => "er:weapon:" + id)),
  incantation: new Set([
    34000000, 34010000, 34020000, 34030000, 34040000, 34060000, 34070000, 34080000,
    34090000, 34500000, 34510000, 34520000, 33510000,
  ].map(id => "er:weapon:" + id)),
};

async function candidates(api: ApiClient, build: string, school: School, signal: AbortSignal) {
  const page = await api.catalog<Catalog>({
    types: ["weapon"], weapon_types: ["57", "61"], scope: "all", limit: 50, name_only: true,
  }, signal);
  if (page.build_id !== build || (page.dataset_id !== undefined && page.dataset_id !== "eldenring")
    || page.offset !== 0 || page.limit !== 50 || !Array.isArray(page.items) || page.items.length !== page.total
    || page.total > 50 || new Set(page.items.map(item => item.id)).size !== page.total) return [];
  return page.items.filter(item => tools[school].has(item.id) && item.type === "weapon" && !item.mod_item
    && item.types?.length === 1 && item.types[0] === "weapon" && item.name?.trim()
    && (item.equipment_hint?.weapon_type == null || item.equipment_hint.weapon_type === (tools.sorcery.has(item.id) ? 57 : 61)));
}

async function readCatalyst(api: ApiClient, owner: EntryDetailResponse, item: Choice, cell: MatrixRow, signal: AbortSignal) {
  const query = new URLSearchParams({
    include: "weapon", context: "shared", affinity: cell.affinity, upgrade_level: String(cell.upgrade_level),
  });
  const detail = await api.entryDetail<EntryDetailResponse>(item.id, query, signal);
  if (signal.aborted || api.datasetId !== "eldenring" || !sameEdition(detail, owner, item.id)
    || detail.entry.name_zh !== item.name || detail.entry.name_en !== item.name_en) return;
  const stat = selectedWeapon(detail, detail)?.stat;
  if (!stat || stat.affinity !== cell.affinity || stat.upgrade_level !== cell.upgrade_level
    || !stat.requirements || Array.isArray(stat.requirements)) return;
  const needs = stat.requirements;
  if (!attributes.every(key => needs[key] === cell.requirements[key]
    && stat.scaling_coefficients?.[key] === cell.scaling_coefficients[key])) return;
  const current = await readWorkshopConditions(api, detail, signal);
  if (current && current.row.member_id === item.id && current.row.sorcery === tools.sorcery.has(item.id)
    && current.row.incantation === tools.incantation.has(item.id)) return current;
}

function requirements(stat: DetailStat): PlayerStats | undefined {
  if (!stat.requirements || Array.isArray(stat.requirements)) return;
  const needs: PlayerStats = {};
  for (const key of attributes) {
    const value = stat.requirements[key];
    if (stat.not_applicable_fields?.some(name => name === "requirements" || name === "requirements." + key)
      || typeof value !== "number" || !Number.isSafeInteger(value) || value < 0 || value > 99) return;
    needs[key] = value;
  }
  return needs;
}

function requirementHint(right: DetailStat, left: DetailStat, spell: EffectLink, points: PlayerStats | null) {
  const cost = spellCost(spell);
  if (!cost) return "法术需求暂不明确";
  const weapon = requirements(right), tool = requirements(left);
  if (!weapon || !tool) return "装备需求暂不明确";
  const missing: string[] = [];
  for (const key of attributes) {
    const casting = key === "strength" || key === "dexterity" ? 0 : cost.requirements[key];
    const need = Math.max(casting, weapon[key]!, tool[key]!);
    const value = points?.[key];
    if (value !== undefined && (!Number.isSafeInteger(value) || value < 1 || value > 99)) return "请核对「我的属性」";
    if ((value ?? 0) < need) {
      missing.push(mechanicLabel(key) + (value ? "差 " + (need - value) : "需 " + need));
    }
  }
  return missing.length ? "「我的属性」" + missing.join("、") : "";
}

function estimate(right: DetailStat, left: Catalyst, spell: EffectLink, points: PlayerStats | null,
  twoHanded: boolean, uncoatedTotal?: number) {
  if (twoHanded) return "取消双手共持后可用左手触媒估算附魔";
  const hint = requirementHint(right, left.stat, spell, points);
  if (hint) return hint;
  const scaling = castingAttributes(left.stat, left.row);
  const attribute = spell.spell_bonus?.attribute;
  if (attribute && scaling.length > 1) return "这件触媒有多项施法补正，暂不估算附魔";
  if (attribute && scaling.length && scaling[0] !== attribute) return "触媒的补正属性与法术不符，暂不估算";
  if (attribute && !points?.[attribute]) return "请在「我的属性」填写" + mechanicLabel(attribute);
  const bonus = castingBonus(left.stat, left.row, points, spell);
  if (!bonus) return "暂时无法估算这项附魔";
  const { field, key, amount } = bonus;
  const label = mechanicLabel(field) + (key === "attack_power" ? "攻击" : "累积");
  const base = right[key]?.[field];
  const extra = label + "估算 +" + amount;
  if (key === "attack_power" && uncoatedTotal != null) {
    return extra + " · 右手攻击合计 " + uncoatedTotal + " → " + (uncoatedTotal + amount);
  }
  if (right.not_applicable_fields?.some(name => name === key || name === key + "." + field)
    || typeof base !== "number" || !Number.isFinite(base) || base < 0 || base > Number.MAX_SAFE_INTEGER - amount) return extra;
  return extra + " · 右手基础合计 " + (floorDisplayedStat(base) + amount);
}

export function workshopCatalyst(
  api: ApiClient, weapon: EntryDetailResponse, stat: DetailStat, spell: EffectLink, signal: AbortSignal,
  onRequirements?: (needs?: PlayerStats) => void,
  memory?: Map<string, { id: string; level: number }>,
) {
  const school = enchantmentGroup(spell.id);
  if (signal.aborted || api.datasetId !== "eldenring" || (school !== "sorcery" && school !== "incantation")
    || !spell.spell_bonus || !spellCost(spell) || selectedWeapon(weapon, weapon)?.stat !== stat) return;
  const local = api.localReader?.();
  if (!local || local.datasetId !== "eldenring") return;
  const panel = element("div", "workshop-catalyst");
  const tool = element("select");
  tool.setAttribute("aria-label", "左手施法触媒");
  const level = element("select");
  level.setAttribute("aria-label", "触媒强化等级");
  level.hidden = true;
  const result = element("div", "workshop-catalyst__result muted");
  result.setAttribute("role", "status");
  panel.append(element("span", "stat-toolbar__label", "触媒"), tool, level, result);
  let points: PlayerStats | null = null;
  let twoHanded = false;
  let choices: Choice[] = [];
  let rows: MatrixRow[] = [];
  let current: Catalyst | undefined;
  let uncoatedTotal: number | undefined;
  let pending: AbortController | undefined;
  const active = () => !signal.aborted && api.datasetId === "eldenring" && local.datasetId === "eldenring";
  signal.addEventListener("abort", () => {
    pending?.abort();
    panel.remove();
  }, { once: true });

  function render() {
    if (!active() || !current) return;
    const href = weaponHref({ id: tool.value, affinity: "standard", level: Number(level.value) });
    result.replaceChildren(estimate(stat, current, spell, points, twoHanded, uncoatedTotal), textLink(href, "触媒词条"));
  }

  const choose = async (reload: boolean, prior?: number): Promise<void> => {
    if (!active()) return;
    pending?.abort();
    const request = pending = new AbortController();
    const live = () => active() && !request.signal.aborted;
    current = undefined;
    memory?.delete(school);
    result.replaceChildren();
    onRequirements?.();
    if (reload) {
      rows = [];
      level.hidden = true;
      level.replaceChildren();
    }
    const item = choices.find(option => option.id === tool.value);
    if (!item || !live()) return;
    result.textContent = "正在读取触媒…";
    try {
      if (reload) {
        const matrix = await local.weaponMatrix(item.id, weapon.build_id, "1.17.1", request.signal);
        if (!live()) return;
        if (!matchesMatrix(matrix, "eldenring", item.id, weapon.build_id, "1.17.1")
          || matrix.equipment_type === "shield") throw new Error();
        rows = matrix.rows.filter(row => row.member_id === item.id && row.applicability === "recorded"
          && row.affinity === "standard").sort((a, b) => a.upgrade_level - b.upgrade_level);
        if (!rows.length) throw new Error();
        level.replaceChildren(...rows.map(row => new Option("+" + row.upgrade_level, String(row.upgrade_level))));
        if (prior != null) level.value = String(prior);
        level.hidden = false;
        level.disabled = rows.length === 1;
      }
      const cell = rows.find(row => String(row.upgrade_level) === level.value);
      if (!cell) throw new Error();
      const selected = await readCatalyst(local, weapon, item, cell, request.signal);
      if (!live()) return;
      const needs = selected && requirements(selected.stat);
      if (!selected || !needs) throw new Error();
      current = selected;
      memory?.set(school, { id: item.id, level: cell.upgrade_level });
      onRequirements?.(needs);
      render();
    } catch {
      if (live()) result.replaceChildren("暂时无法读取这件触媒", button("重试", () => void choose(!rows.length), "text-link"));
    }
  };

  const load = async (): Promise<void> => {
    if (!active()) return;
    tool.disabled = true;
    tool.replaceChildren(new Option("正在读取…", ""));
    result.replaceChildren();
    try {
      const options = await candidates(local, weapon.build_id, school, signal);
      if (!active()) return;
      if (!options.length) throw new Error();
      choices = options;
      tool.replaceChildren(new Option(school === "sorcery" ? "选择法杖" : "选择圣印记或兼用法杖", ""),
        ...choices.map(item => new Option(displayEntryNames(item.name, item.name_en).primary
          + (item.id === dual ? "（魔法与祷告）" : ""), item.id)));
      tool.disabled = false;
      const prior = memory?.get(school);
      if (prior && choices.some(item => item.id === prior.id)) {
        tool.value = prior.id;
        void choose(true, prior.level);
      }
    } catch {
      if (!active()) return;
      tool.replaceChildren(new Option("暂无可选触媒", ""));
      result.append(button("重新读取", () => void load(), "text-link"));
    }
  };
  tool.onchange = () => void choose(true);
  level.onchange = () => void choose(false);
  void load();
  return {
    panel,
    update(next: PlayerStats | null, bothHands: boolean, total?: number) {
      uncoatedTotal = total;
      points = next;
      twoHanded = bothHands;
      render();
    },
  };
}
