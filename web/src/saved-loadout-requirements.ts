import type { DetailSection, DetailStat, EntryDetailResponse, WeaponDetailData } from "./api/types";
import { attributes, type Attribute } from "./api/weapon-matrix";
import { element, statusElement, textLink } from "./dom";
import { mechanicLabel } from "./entry-detail/entry-summary";
import { configLabel, currentConfig, sharedEquipmentContext, weaponHref, type Config } from "./entry-detail/mechanic-configuration";
import { attributeValue, equippedAttribute, loadoutAttributes, trialPoints, type AttributeEffects } from "./loadout-attributes";
import { equipmentSection, matchingSources } from "./loadout-source";
import type { PlayerStats } from "./player-stats";
import { datasetHref } from "./router";
import type { HandPlan } from "./saved-loadout-plans";

export interface HandRequirements {
  config: Config;
  needs: PlayerStats;
  shield?: boolean;
  plan?: HandPlan;
  stat?: DetailStat;
}

const weapons = new WeakMap<HandRequirements, EntryDetailResponse>();

export function handWeapon(hand?: HandRequirements) {
  return hand && weapons.get(hand);
}

export interface EquippedHand {
  slot: string;
  name: string;
  hand?: HandRequirements;
  edition?: string;
  pending?: boolean;
}

export function confirmedHand(detail: EntryDetailResponse, kind?: "weapon" | "shield", owner?: EntryDetailResponse) {
  const section = equipmentSection(detail, "weapon");
  if (!section || (kind && detail.entry.entity_type !== kind)
    || (owner && (owner.entry.entity_id !== detail.entry.entity_id || owner.build_id !== detail.build_id
      || owner.data_version !== detail.data_version))) return;
  return handRequirements(detail, section);
}

// The loadout's existing detail request has already checked the owner, item and unique section.
export function handRequirements(detail: EntryDetailResponse, section: DetailSection):
  (HandRequirements & { stat: DetailStat; section: DetailSection }) | undefined {
  const data = section.data as WeaponDetailData | undefined;
  const type = detail.entry.entity_type;
  if (detail.mod_item || typeof detail.data_version !== "string" || !detail.data_version.trim()
    || (type !== "weapon" && type !== "shield") || detail.entry.detail_kind !== type
    || section.kind !== "weapon" || data?.detail_kind !== type || data.equipment_type !== type
    || !Array.isArray(data.stats) || data.stats.length !== 1) return;
  const stat = data.stats[0];
  const context = section.context;
  if (stat?.projection_version !== "p10-equipment-v1" || typeof stat.affinity !== "string"
    || !matchingSources(section, stat).length || !stat.source_refs?.every(ref => !!ref)
    || !context || !sharedEquipmentContext(context.context, data.available_contexts) || context.game_version !== stat.game_version
    || context.affinity !== stat.affinity || context.upgrade_level !== stat.upgrade_level) return;
  const config = currentConfig(detail.entry.entity_id, stat);
  if (!config || (data.supports_affinity === false && config.affinity !== "standard")
    || (data.available_contexts != null && (!Array.isArray(data.available_contexts)
      || !data.available_contexts.includes("shared")))
    || (data.available_affinities != null && (!Array.isArray(data.available_affinities)
      || !data.available_affinities.includes(config.affinity)))
    || (data.available_upgrade_levels != null && (!Array.isArray(data.available_upgrade_levels)
      || !data.available_upgrade_levels.includes(config.level)))) return;

  const needs: PlayerStats = {};
  const values = stat.requirements;
  const omitted = stat.not_applicable_fields ?? [];
  if (values && typeof values === "object" && !Array.isArray(values) && Array.isArray(omitted)
    && omitted.every(field => typeof field === "string") && !omitted.includes("requirements")) {
    for (const key of attributes) {
      const value = values[key];
      if (!omitted.includes("requirements." + key) && typeof value === "number"
        && Number.isSafeInteger(value) && value >= 0 && value <= 99) needs[key] = value;
    }
  }
  const hand = { config, needs, stat, section, shield: type === "shield" };
  if (type === "weapon") weapons.set(hand, detail);
  return hand;
}

export function handLink(hand: HandRequirements, name: string, source = "preview") {
  const target = weaponHref(hand.config, hand.plan?.build, hand.plan);
  const link = textLink(datasetHref("eldenring", target), name);
  link.dataset.saved = "gear:" + source + ":" + hand.config.id;
  const label = configLabel(hand.config);
  if (!name.includes(label)) link.title = name + " · " + label;
  return link;
}

function threshold(key: Attribute, hands: EquippedHand[], player: PlayerStats | null, effects?: AttributeEffects) {
  const known = hands.flatMap(item => {
    const need = item.hand?.needs[key];
    return need === undefined ? [] : [need];
  });
  // An empty loadout has no requirements. An occupied slot with no evidence is unknown.
  const need = known.length ? Math.max(...known) : hands.length ? undefined : 0;
  const partial = known.length !== hands.length;
  const attribute = equippedAttribute(key, player, effects);
  const gap = need === 0 && !partial ? 0 : need != null && attribute.score != null && !attribute.uncertain
    ? Math.max(0, need - attribute.score) : undefined;
  const leaders = need ? hands.filter(item => item.hand?.needs[key] === need) : [];
  return { key, label: mechanicLabel(key) ?? key, need, partial, ...attribute, gap, leaders };
}

export function handSummary(hands: EquippedHand[], player: PlayerStats | null, effects?: AttributeEffects) {
  const rows = attributes.map(key => threshold(key, hands, player, effects));
  const incomplete = rows.some(row => row.partial);
  const unfilled = rows.some(row => row.need && row.score == null);
  const uncertain = rows.some(row => row.need && row.uncertain);
  const gap = rows.reduce((total, row) => row.gap == null ? total : total + row.gap, 0);
  return { rows, incomplete, unfilled, uncertain, gap };
}

function detailsTable(rows: ReturnType<typeof threshold>[]) {
  const table = element("table");
  table.setAttribute("aria-label", "武器与盾牌所需属性和当前差额");
  const header = table.createTHead().insertRow();
  for (const label of ["属性", "所需", "当前", "尚缺", "需求最高的装备"]) {
    const cell = element("th", undefined, label);
    cell.scope = "col";
    header.append(cell);
  }
  const body = table.createTBody();
  for (const { key, label, need, partial, score, over, uncertain, gap, leaders } of rows) {
    const row = body.insertRow();
    const title = element("th", undefined, label);
    title.scope = "row";
    row.append(title);
    row.insertCell().textContent = need ? (partial ? "≥" : "") + need : "未知";
    row.insertCell().textContent = uncertain ? "待核" : score == null ? "未填" : attributeValue(score, over);
    const delta = row.insertCell();
    delta.textContent = gap ? (partial ? "≥" : "") + gap : partial || uncertain ? "待核" : gap === 0 ? "已达" : "未填";
    if (gap) delta.className = "is-short";
    const sources = row.insertCell();
    for (const { hand, name, slot } of leaders) {
      if (!hand) continue;
      const link = handLink(hand, name, key);
      link.append(element("small", "muted", slot + " · " + configLabel(hand.config)));
      sources.append(link);
    }
    if (!sources.childElementCount) sources.textContent = "未知";
  }
  return table;
}

export function loadoutRequirements(signal: AbortSignal, permitted: () => boolean, changed?: () => void) {
  const panel = element("details", "saved-loadout__requirements");
  const summary = element("summary");
  const heading = "角色属性与装备需求";
  const title = document.createTextNode(heading);
  const status = statusElement("span");
  summary.append(title, status);
  const body = element("div");
  const results = element("div");
  panel.append(summary, body);
  panel.hidden = true;
  let hands: EquippedHand[] = [];
  let effects: AttributeEffects | undefined;
  let fields: ReturnType<typeof loadoutAttributes> | undefined;
  let draft: ReturnType<typeof loadoutAttributes>["draft"];
  let pendingStats: PlayerStats | undefined;
  let canPreview = true;
  let trialEditor = false;

  function discard() {
    draft = undefined;
    if (fields || pendingStats) canPreview = false;
    pendingStats = undefined;
    trialEditor = false;
    fields?.dispose();
    fields = undefined;
    hands = [];
    effects = undefined;
    panel.hidden = true;
    title.data = heading;
    status.textContent = "";
    results.replaceChildren();
    body.replaceChildren();
  }

  function active() {
    if (!signal.aborted && permitted()) return true;
    discard();
    return false;
  }

  function render() {
    if (!active()) return;
    results.replaceChildren();
    status.textContent = "";
    panel.hidden = !effects && !hands.length && !pendingStats && !trialEditor;
    if (panel.hidden) {
      body.replaceChildren();
      return;
    }
    if (!fields) fields = loadoutAttributes(() => {
      // An edit or reset takes precedence over a late workshop response.
      canPreview = false;
      pendingStats = undefined;
      render();
      if (active()) changed?.();
    }, active, draft);
    draft = undefined;
    if (pendingStats) {
      fields.previewStats(pendingStats);
      pendingStats = undefined;
      trialEditor = fields.fromTrial;
    }
    if (!body.childElementCount) {
      fields.reload();
      body.append(fields.editor, results);
    }
    fields.update(effects);
    title.data = fields.fromTrial && !panel.open ? heading + " · 来自试装" : heading;
    if (effects?.pending) {
      status.textContent = "正在核对装备加成…";
      return;
    }
    if (!hands.length) {
      status.textContent = effects?.partial ? "部分加成待核" : "";
      return;
    }
    if (hands.some(item => item.pending)) {
      status.textContent = "正在读取装备…";
      return;
    }
    const editions = new Set(hands.flatMap(item => item.hand && item.edition ? [item.edition] : []));
    if (editions.size > 1) {
      status.textContent = "装备版本不同，请刷新后重试";
      return;
    }
    if (!hands.some(item => item.hand && Object.keys(item.hand.needs).length)) {
      status.textContent = "无法核对装备需求";
      return;
    }
    const { rows: allRows, incomplete, unfilled, uncertain, gap } = handSummary(hands, fields.read(), effects);
    const rows = allRows.filter(row => row.partial || row.need);
    const verdict = uncertain ? "部分加成待核" : gap ? (incomplete || unfilled ? "至少还差 " : "还差 ") + gap + " 点"
      : incomplete ? "部分需求未知" : unfilled ? "基础属性待填" : rows.length ? "已满足需求" : "无属性要求";
    const limits = rows.flatMap(row => row.need ? [row.label + (row.partial ? " ≥" : " ") + row.need] : []);
    status.textContent = panel.open ? verdict : [...limits, verdict].join(" · ");
    if (!panel.open) return;
    if (rows.length) results.append(detailsTable(rows));
    const missing = hands.filter(item => attributes.some(key => item.hand?.needs[key] == null));
    const note = missing.length ? missing.map(item => item.slot).join("、") + "资料不全，「≥」表示已知下限。" : "";
    if (rows.length) results.append(element("p", "muted loadout-attributes__note",
      note + "按单手需求试算，仅计常驻属性加成。"));
  }
  signal.addEventListener("abort", discard, { once: true });
  panel.addEventListener("toggle", render, { signal });
  window.addEventListener("storage", () => {
    if (!active()) return;
    const reloaded = fields?.reload();
    render();
    if (reloaded) changed?.();
  }, { signal });
  return {
    panel,
    get draft() { return fields?.draft ?? draft; },
    set draft(value) { draft = value; },
    read: () => active() && !panel.hidden && !pendingStats ? fields?.read() ?? null : null,
    previewStats(points: PlayerStats): void {
      if (!active() || !canPreview) return;
      canPreview = false;
      pendingStats = trialPoints(points);
    },
    update(next: EquippedHand[], modifiers?: AttributeEffects) {
      hands = next;
      effects = modifiers;
      render();
    },
  };
}
