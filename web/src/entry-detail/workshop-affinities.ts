import type { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import { enchantmentCount, enchantmentGroup } from "../api/enchantment-medium";
import { matchesMatrix, matrixFields, type WeaponMatrix, type MatrixRow } from "../api/weapon-matrix";
import { button, element as el, statusElement } from "../dom";
import type { PanelHistory } from "../entry-reading";
import type { PlayerStats } from "../player-stats";
import { floorDisplayedStat } from "../stat-display";
import { affinityTitle, fieldName } from "./matrix-table";
import type { Config } from "./mechanic-configuration";
import { projectCoating, type EffectLink } from "./weapon-coating";
import { attackAttributes, attackEstimate, strengthLimit, strengthRequirement, type AttackScaling } from "./workshop-attack";
import { validAshList, type WorkshopAsh } from "./workshop-plans";
import { focusPicker } from "./workshop-picker";
import "./workshop-affinities.css";

export type AffinityCompatibility = "compatible" | "blocked" | "unknown";

interface AffinityOption {
  fact_id: string;
  affinity: string;
  source_revision: string;
  attack_scaling: AttackScaling | null;
  two_hand_eligible?: boolean | null;
  can_enchant?: boolean;
  ashes: WorkshopAsh[] | null;
  media: string[];
}

export interface WorkshopSelection {
  config: Config;
  stat: DetailStat;
  revision: string;
  points: PlayerStats | null;
  twoHanded?: boolean;
  displayed?: DetailStat["attack_power"];
  ash?: WorkshopAsh;
  coating?: EffectLink;
}

function consistent(row: MatrixRow, stat: DetailStat) {
  return (["attack_power", "requirements", "scaling_coefficients"] as const).every(group => {
    const values = stat[group];
    return !Array.isArray(values) && matrixFields[group].every(key => {
      const value = values?.[key], expected = row[group][key];
      if (stat.not_applicable_fields?.some(item => item === group || item === group + "." + key)) return expected == null;
      return expected == null ? value == null : typeof value === "number" && Math.abs(value - expected) <= 1e-7;
    });
  });
}

function readOptions(raw: unknown, build: string, current: WorkshopSelection, available: string[]) {
  const { matrix, options } = (raw ?? {}) as { matrix: WeaponMatrix; options: AffinityOption[] };
  const { config, stat, revision } = current;
  if (stat.game_version !== "1.17.1" || stat.context !== "shared" || stat.affinity !== config.affinity
      || stat.upgrade_level !== config.level || !matchesMatrix(matrix, "eldenring", config.id, build, "1.17.1")
      || matrix.equipment_type !== "weapon"
      || matrix.upgrade_levels.length !== 1 || matrix.upgrade_levels[0] !== config.level
      || !Array.isArray(options) || options.length !== matrix.rows.length
      || new Set(options.map(option => option?.fact_id)).size !== options.length) return;
  const rows = [];
  for (const row of matrix.rows) {
    const option = options.find(item => item?.fact_id === row.fact_id);
    if (!option || option.affinity !== row.affinity || option.source_revision !== revision
        || row.applicability !== "recorded" || row.member_id !== config.id || !available.includes(row.affinity)
        || !Array.isArray(option.media) || option.media.length > enchantmentCount
        || (option.can_enchant !== undefined && typeof option.can_enchant !== "boolean")
        || (option.can_enchant === false && option.media.length > 0)
        || !option.media.every(id => typeof id === "string" && enchantmentGroup(id))
        || new Set(option.media).size !== option.media.length
        || (option.ashes != null && !validAshList(option.ashes))) return;
    const detail: DetailStat = {
      ...row, projection_version: stat.projection_version, game_version: matrix.game_version, context: matrix.context,
    };
    rows.push({ row, detail, fields: attackAttributes(detail, option.attack_scaling), option });
  }
  const selected = rows.find(item => item.row.affinity === config.affinity);
  if (selected && consistent(selected.row, stat)) return rows;
}

type Options = NonNullable<ReturnType<typeof readOptions>>;

function compatibility(option: AffinityOption, { ash, coating }: WorkshopSelection): AffinityCompatibility {
  if (coating && option.can_enchant === false) return "blocked";
  if (ash) {
    if (!option.ashes) return "unknown";
    const match = option.ashes.find(item => item.id === ash.id);
    if (!match) return "blocked";
    if (match.skill_id !== ash.skill_id) return "unknown";
  }
  return coating && !option.media.includes(coating.id) ? "unknown" : "compatible";
}

function attackFor({ detail, option, row, fields }: Options[number], state: WorkshopSelection) {
  const { points, coating, twoHanded = false } = state;
  if (twoHanded && option.two_hand_eligible !== true) return "双手攻击力待确认";
  if (!fields) return "暂无攻击力估算";
  const limit = strengthLimit(detail, option.attack_scaling, twoHanded);
  if (twoHanded && fields.includes("strength") && (points?.strength ?? 0) > limit) {
    return "双手力气估算至 " + limit + " 点";
  }
  const estimate = attackEstimate(detail, option.attack_scaling, points, twoHanded);
  if (!estimate) {
    if (!points || !Object.keys(points).length) return "填写属性后可比较攻击力";
    const missing = [];
    for (const key of matrixFields.requirements) {
      const required = row.requirements[key] ?? 0;
      const minimum = key === "strength" ? strengthRequirement(required, twoHanded) : required;
      const value = points[key];
      if (value != null && value < minimum) return "未达到武器需求";
      if (value == null && (minimum || fields.includes(key))) missing.push(fieldName(key));
    }
    return missing.length ? "待填" + missing.join("、") : "暂无攻击力估算";
  }
  const coated = projectCoating({ ...detail, attack_power: estimate.attack }, coating);
  const values = coated?.adjusted.attack_power ?? estimate.attack;
  let total = 0;
  const channels: string[] = [];
  for (const key of matrixFields.attack_power) {
    const value = floorDisplayedStat(values[key]!);
    if (row.affinity === state.config.affinity) {
      const shown = state.displayed?.[key];
      if (shown == null || floorDisplayedStat(shown) !== value) return "当前攻击力待核实";
    }
    total += value;
    if (value) channels.push(fieldName(key) + " " + value);
  }
  return { total, channels };
}

export function workshopAffinities(host: HTMLElement, api: ApiClient, build: string, available: string[],
  signal: AbortSignal, select: (affinity: string) => void,
  onCompatibility?: (compatibility: ReadonlyMap<string, AffinityCompatibility>) => void, views?: PanelHistory) {
  const panel = el("details", "workshop-extra workshop-affinities");
  panel.open = views?.read("workshopAffinities") === true;
  const title = el("summary", undefined, "同级质变对照");
  const status = statusElement("small", "muted");
  const list = el("div");
  panel.hidden = true;
  panel.append(title, status, list);
  const toolbar = host.querySelector(":scope > .stat-toolbar");
  if (toolbar) toolbar.after(panel);
  else host.append(panel);
  let current: WorkshopSelection | undefined;
  let rows: Options | undefined;
  let pending: AbortController | undefined;
  let requested = "";
  const active = () => !signal.aborted && api.datasetId === "eldenring";
  const loading = "正在核对同级质变…";
  const reset = (hold = false) => {
    pending?.abort();
    pending = undefined;
    rows = undefined;
    status.textContent = hold ? loading : "";
    list.inert = hold;
    if (!hold) {
      requested = "";
      list.replaceChildren();
    }
    onCompatibility?.(new Map());
  };
  function draw() {
    const state = current;
    if (!active() || !state || !rows) return;
    const states = new Map<string, AffinityCompatibility>();
    for (const key of available) states.set(key, "unknown");
    for (const { option } of rows) {
      const result = compatibility(option, state);
      const conflict = result === "blocked" && option.affinity === state.config.affinity;
      states.set(option.affinity, conflict ? "unknown" : result);
    }
    onCompatibility?.(states);
    list.inert = false;
    list.replaceChildren();
    if (!panel.open) {
      status.textContent = "";
      return;
    }
    const choices = rows.filter(item => states.get(item.row.affinity) === "compatible");
    const groups = new Map<string, HTMLElement>();
    let target: HTMLElement | undefined;
    const ranked = choices.flatMap(item => {
      const { affinity, scaling_coefficients } = item.row;
      const name = affinityTitle(affinity, scaling_coefficients);
      const own = affinity === state.config.affinity;
      const label = own ? el("strong", undefined, name) : button(name, () => {
        if (!active() || current !== state || !panel.open || panel.closest('[aria-busy="true"]')) return;
        requested = affinity;
        title.focus({ preventScroll: true });
        select(affinity);
      }, "text-link");
      if (!own) label.setAttribute("aria-label", "切换为" + name);
      if (requested === affinity) {
        if (own) label.tabIndex = -1;
        target = label;
      }
      const result = attackFor(item, state);
      if (typeof result !== "string") return [{ ...result, own, label }];
      if (own) label.append("（当前）");
      let group = groups.get(result);
      if (!group) {
        group = el("div", "workshop-affinities__choices");
        group.append(el("small", "muted", result));
        groups.set(result, group);
      }
      group.append(label);
      return [];
    });
    const base = ranked.find(item => item.own);
    const selection = [state.ash && "战灰", state.coating && "附魔"].filter(Boolean).join("和");
    const grip = state.twoHanded ? "双手" : "单手";
    status.textContent = [
      "+" + state.config.level,
      selection && choices.length + " 种可保留" + selection,
      ranked.length && grip + "攻击力估算" + (base ? "" : "（当前攻击力未知）"),
      ranked.length && state.coating && ["sorcery", "incantation"].includes(enchantmentGroup(state.coating.id) ?? "") && "未计法术增伤",
    ].filter(Boolean).join(" · ");
    for (const item of ranked.sort((a, b) => b.total - a.total)) {
      const line = el("div", "workshop-affinities__row");
      const delta = base ? item.total - base.total : undefined;
      const diff = delta == null ? "" : (delta > 0 ? "+" : "") + delta;
      line.append(item.label, el("span", undefined, String(item.total)),
        el("span", delta != null && delta > 0 ? "is-higher" : "muted", item.own ? "当前" : diff),
        el("small", "muted", item.channels.join(" · ")));
      list.append(line);
    }
    list.append(...groups.values());
    if (target && document.activeElement === title) focusPicker(target);
    requested = "";
    for (const key of ["blocked", "unknown"] as const) {
      const names = available.filter(value => states.get(value) === key).map(value => affinityTitle(value));
      if (names.length) list.append(el("small", "muted",
        (key === "blocked" ? (state.ash && state.coating ? "无法同时保留" : "无法保留") + selection : "暂未核实")
          + "　" + names.join("、")));
    }
  }
  async function open() {
    if (!active() || !current || pending || !panel.open) return;
    if (rows) return draw();
    const request = pending = new AbortController();
    status.textContent = loading;
    if (!list.inert) list.replaceChildren();
    const { id, level } = current.config;
    try {
      const raw = await api.affinityOptions(id, level, request.signal);
      if (!active() || request.signal.aborted || !current || !panel.open) return;
      rows = readOptions(raw, build, current, available);
    } catch {
      if (!active() || request.signal.aborted || !panel.open) return;
    } finally {
      if (pending === request) pending = undefined;
    }
    if (rows) draw();
    else {
      requested = "";
      onCompatibility?.(new Map());
      status.textContent = "同级质变暂不可用。";
      list.inert = false;
      list.replaceChildren(button("重试", () => { title.focus(); void open(); }, "text-link"));
    }
  }
  panel.ontoggle = () => {
    if (active()) views?.write("workshopAffinities", panel.open);
    if (panel.open) void open();
    else if (!rows) reset();
  };
  signal.addEventListener("abort", () => reset(), { once: true });
  return (state?: WorkshopSelection | null) => {
    // Null bridges the detail and effect requests. Undefined withdraws the comparison.
    if (!active() || !state || !current || current.revision !== state.revision || current.stat !== state.stat
        || state.config.id !== current.config.id || state.config.level !== current.config.level
        || state.config.affinity !== current.config.affinity) reset(state !== undefined && active() && panel.open && !panel.hidden);
    current = state ?? undefined;
    if (state === null) return;
    panel.hidden = !state || !active();
    if (rows) draw();
    else if (state && panel.open && (list.inert || !list.childElementCount)) void open();
  };
}
