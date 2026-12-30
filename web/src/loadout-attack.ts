import type { ApiClient } from "./api/client";
import { enchantmentGroup } from "./api/enchantment-medium";
import { attributes, matrixFields, type Attribute } from "./api/weapon-matrix";
import { button, element, textLink } from "./dom";
import { mechanicLabel } from "./entry-detail/entry-summary";
import { configLabel, currentConfig } from "./entry-detail/mechanic-configuration";
import { fixedBonus, projectCoating, spellCost } from "./entry-detail/weapon-coating";
import type { readWorkshopConditions } from "./entry-detail/weapon-effects";
import { attackAttributes, singleHandAttack } from "./entry-detail/workshop-attack";
import { castingAttributes, castingEstimate } from "./entry-detail/workshop-casting";
import { loadWeaponTools } from "./entry-detail/workshop-plans";
import { estimateStatus, type StatusEstimate } from "./entry-detail/workshop-status";
import { displayEntryNames } from "./i18n";
import { attributeValue, equippedAttribute, signedBonus, type AttributeEffects } from "./loadout-attributes";
import type { PlayerStats } from "./player-stats";
import { datasetHref, entryHash } from "./router";
import { handLink, handWeapon, type EquippedHand, type HandRequirements } from "./saved-loadout-requirements";
import { floorDisplayedStat } from "./stat-display";
import "./loadout-attack.css";

interface Outfit {
  hands: EquippedHand[];
  effects: AttributeEffects;
}

interface Reading {
  controller: AbortController;
  pending: boolean;
  failed?: boolean;
  row?: NonNullable<Awaited<ReturnType<typeof readWorkshopConditions>>>["row"];
}

const labels = { attack: "攻击力", sorcery: "魔法补正", incantation: "祷告补正", both: "魔法与祷告补正" };

interface Estimate {
  metric?: keyof typeof labels;
  value: number | string;
  coated?: number;
  status?: StatusEstimate;
}

function source(item: EquippedHand, build: string) {
  const hand = item.hand;
  const detail = handWeapon(hand);
  if (!hand?.stat || !detail || item.pending || detail.build_id !== build
      || detail.entry.entity_id !== hand.config.id || (hand.plan && (hand.plan.build !== build
        || hand.plan.id !== hand.config.id || hand.plan.level !== hand.config.level || hand.plan.affinity !== hand.config.affinity))
      || item.edition !== JSON.stringify([build, detail.data_version])) return;
  const config = currentConfig(hand.config.id, hand.stat);
  if (config && config.affinity === hand.config.affinity && config.level === hand.config.level) return detail;
}

function handPoints(hand: HandRequirements, effects: AttributeEffects, player: PlayerStats, fields: readonly Attribute[]) {
  const points: PlayerStats = {};
  for (const key of attributes) {
    const need = hand.needs[key];
    if (need == null) return "需求待核";
    if (!need && !fields.includes(key)) continue;
    const { over, uncertain, score } = equippedAttribute(key, player, effects);
    if (uncertain) return "加成待核";
    if (score == null) return "待填" + mechanicLabel(key);
    if (score < need) return mechanicLabel(key) + "不足";
    if (over && fields.includes(key)) return mechanicLabel(key) + "超出范围";
    points[key] = score;
  }
  return points;
}

function attackTotal(values?: Record<string, number | null> | null) {
  let total = 0;
  for (const key of matrixFields.attack_power) {
    const value = values?.[key];
    if (value == null || !Number.isFinite(value) || value < 0) return;
    total += floorDisplayedStat(value);
  }
  return Number.isSafeInteger(total) ? total : undefined;
}

function estimate(item: EquippedHand | undefined, effects: AttributeEffects, player: PlayerStats | null,
  readings: ReadonlyMap<HandRequirements, Reading>, build: string, coating?: Coating): Estimate {
  if (!item) return { value: "—" };
  if (item.pending || effects.pending) return { value: "读取中" };
  const hand = item.hand;
  if (!hand?.stat) return { value: "待核" };
  if (!handWeapon(hand)) return { value: "—" };
  if (!source(item, build)) return { value: "待核" };
  if (effects.partial) return { value: "加成待核" };
  if (!player) return { value: "待填属性" };
  const data = readings.get(hand);
  if (data?.pending) return { value: "读取中" };
  const row = data?.row;
  if (!row) return { value: data?.failed ? "读取失败" : "暂无估算" };
  const stat = hand.stat;
  if (row.sorcery || row.incantation) {
    const metric = row.sorcery ? (row.incantation ? "both" : "sorcery") : "incantation";
    const fields = castingAttributes(stat, row);
    if (!fields.length) return { metric, value: "暂无估算" };
    const points = handPoints(hand, effects, player, fields);
    return { metric, value: typeof points === "string" ? points : castingEstimate(stat, row, points)?.value ?? "暂无估算" };
  }

  const result: Estimate = { metric: "attack", value: "暂无估算" };
  const fields = attackAttributes(stat, row.attack_scaling);
  if (fields) {
    const points = handPoints(hand, effects, player, fields);
    if (typeof points === "string") result.value = points;
    else {
      const attack = singleHandAttack(stat, row.attack_scaling, points);
      const total = attackTotal(attack?.attack);
      if (attack && total != null) {
        result.value = total;
        if (coating?.hand === hand && coating.bonus?.key === "attack_power") {
          const projected = projectCoating({ ...stat, attack_power: attack.attack }, coating.link);
          const coated = attackTotal(projected?.adjusted.attack_power);
          if (coated != null && coated - total === coating.bonus.amount) result.coated = coated;
        }
      }
    }
  }
  if (row.status_scaling) {
    const points = handPoints(hand, effects, player, ["arcane"]);
    if (typeof points !== "string") result.status = estimateStatus(stat, row.status_scaling, points, false);
  }
  return result;
}

function weaponLabel(item: EquippedHand, source: string, previous?: EquippedHand) {
  const prefix = previous ? "→\u00a0" : "";
  if (!item.hand) return prefix + item.name;
  const config = configLabel(item.hand.config);
  const name = item.name + " · " + config;
  const label = previous?.hand?.config.id === item.hand.config.id ? config : name;
  const link = handLink(item.hand, prefix + label, source);
  if (previous) link.setAttribute("aria-label", name);
  return link;
}

function difference(a: number | string, b: number | string) {
  if (typeof a !== "number" || typeof b !== "number") return element("td", "muted", "—");
  const delta = b - a;
  return element("td", delta > 0 ? "is-up" : delta < 0 ? "is-down" : "muted", signedBonus(delta));
}

function comparable(a: Estimate["metric"], b: Estimate["metric"]) {
  if (!a || !b) return false;
  if (a === b) return true;
  return a !== "attack" && b !== "attack" && (a === "both" || b === "both");
}

function appendValues(row: HTMLTableRowElement, current: number | string, next?: number | string, compare = true) {
  row.insertCell().textContent = String(current);
  if (next === undefined) return;
  row.insertCell().textContent = String(next);
  row.append(compare ? difference(current, next) : element("td", "muted", "—"));
}

const spellFields = ["intelligence", "faith", "arcane"] as const;

function selection(item: EquippedHand | undefined, outfit: Outfit, readings: ReadonlyMap<HandRequirements, Reading>, build: string) {
  const hand = item?.hand;
  const id = hand?.plan?.coating;
  if (!item || !hand || !id || !source(item, build)) return;
  const group = enchantmentGroup(id);
  const row = readings.get(hand)?.row;
  if (!group || !row?.can_enchant || row.member_id !== hand.config.id) return;
  const link = row.links.find(entry => entry.id === id);
  if (!link) return;
  return { hand, link, group, cost: spellCost(link), bonus: fixedBonus(link), effects: outfit.effects };
}

type Coating = NonNullable<ReturnType<typeof selection>>;

function sameCoating(a: Coating, b: Coating) {
  const left = a.link.coating, right = b.link.coating;
  return a.link.id === b.link.id && a.link.name === b.link.name && a.link.name_en === b.link.name_en
    && left?.field === right?.field && left?.amount === right?.amount
    && left?.seconds === right?.seconds && left?.effect === right?.effect
    && a.cost?.fp === b.cost?.fp && a.cost?.slots === b.cost?.slots
    && spellFields.every(key => a.cost?.requirements[key] === b.cost?.requirements[key]);
}

function appendGrease(caption: HTMLElement, { link, bonus }: Coating) {
  const coating = link.coating;
  const effect = typeof coating?.effect === "string" ? coating.effect.trim() : "";
  if (bonus) {
    const field = mechanicLabel(bonus.field);
    const label = bonus.key === "attack_power" ? field + "攻击力"
      : (effect ? "" : field) + "基础累积";
    caption.append(element("span", undefined, label + " +" + bonus.amount));
  }
  const seconds = coating?.seconds;
  if (seconds != null && Number.isFinite(seconds) && seconds > 0 && seconds <= Number.MAX_SAFE_INTEGER) {
    caption.append(element("span", undefined, "持续 " + seconds + " 秒"));
  }
  if (effect) caption.append(element("span", "muted", effect));
}

function appendCoating(rows: HTMLTableSectionElement, player: PlayerStats | null, swapping: boolean,
  from?: Coating, to?: Coating) {
  const choice = from ?? to;
  if (!choice) return;
  const { link, group, cost } = choice;
  const prefix = !swapping || (from && to) ? "" : from ? "当前" : "换装后";
  const cell = rows.insertRow().insertCell();
  cell.colSpan = swapping ? 4 : 2;
  cell.className = "loadout-attack__coating";
  const caption = element("div");
  const target = textLink(datasetHref("eldenring", entryHash(link.id)), displayEntryNames(link.name, link.name_en).primary);
  target.dataset.saved = "gear:" + choice.hand.config.id + ":" + link.id;
  caption.append(element("span", "muted", prefix + "附魔"), target);
  cell.append(caption);
  if (group === "grease" || group === "drawstring") return appendGrease(caption, choice);
  const school = group === "sorcery" ? "魔法" : "祷告";
  caption.append(element("span", "muted", "需" + school + "触媒与右手武器"));
  if (!cost) {
    caption.append(element("span", "muted", "施法需求未知"));
    return;
  }
  caption.append(element("span", undefined, "专注值 " + cost.fp), element("span", undefined, "记忆格 " + cost.slots));
  for (const key of spellFields) {
    const need = cost.requirements[key];
    if (!need) continue;
    const row = rows.insertRow();
    const label = element("th", "muted", "施法需" + mechanicLabel(key) + " " + need);
    label.scope = "row";
    row.append(label);
    const scoreCell = (side?: Coating) => {
      const value = row.insertCell();
      const { score, over, uncertain } = equippedAttribute(key, player, side?.effects);
      if (!side || uncertain || score == null) {
        value.textContent = !side ? "—" : side.effects.pending ? "读取中" : uncertain ? "待核" : "待填";
        return "—";
      }
      value.textContent = attributeValue(score, over);
      if (score < need) value.append(element("small", "is-down", "差 " + (need - score)));
      return over ? "—" : score;
    };
    const previous = scoreCell(from);
    if (swapping) {
      const next = scoreCell(to);
      row.append(difference(previous, next));
    }
  }
}

export function loadoutAttack(api: ApiClient, build: string, signal: AbortSignal, active: () => boolean) {
  const panel = element("details", "loadout-attack");
  const title = element("summary", undefined, "单手攻击与施法估算");
  const content = element("div");
  panel.hidden = true;
  panel.append(title, content);
  const readings = new Map<HandRequirements, Reading>();
  let state: { before: Outfit; after?: Outfit; player: PlayerStats | null } | undefined;
  const live = () => !signal.aborted && api.datasetId === "eldenring" && active();
  const visible = () => live() && panel.open && !panel.hidden && panel.isConnected;
  const retry = button("重试", () => {
    if (!visible()) return;
    for (const [hand, data] of readings) if (data.failed) readings.delete(hand);
    title.focus({ preventScroll: true });
    refresh();
  }, "text-link");

  function clear() {
    for (const data of readings.values()) data.controller.abort();
    readings.clear();
    content.replaceChildren();
  }

  function draw() {
    content.replaceChildren();
    if (!state || !visible()) return;
    const { before, after, player } = state;
    const hasCoating = [...before.hands, ...(after?.hands ?? [])].some(item => item.hand?.plan?.coating && source(item, build));
    if (!player && !hasCoating) {
      content.append(element("p", "muted", "请在「角色属性与装备需求」填写基础属性。"));
      return;
    }
    const table = element("table");
    table.setAttribute("aria-label", "单手攻击力、施法补正、异常累积估算与附魔效果及需求");
    const head = table.createTHead().insertRow();
    for (const name of ["武器", "当前", ...(after ? ["换装后", "变化"] : [])]) {
      const th = element("th", undefined, name);
      th.scope = "col";
      head.append(th);
    }
    const slots = new Set([...before.hands, ...(after?.hands ?? [])].map(item => item.slot));
    for (const slot of slots) {
      const a = before.hands.find(item => item.slot === slot);
      const b = after?.hands.find(item => item.slot === slot);
      if (!handWeapon(a?.hand) && !handWeapon(b?.hand)) continue;
      const first = selection(a, before, readings, build);
      const second = after && selection(b, after, readings, build);
      const previous = estimate(a, before.effects, player, readings, build, first);
      const next = after && estimate(b, after.effects, player, readings, build, second);
      const measures = [...new Set([previous.metric, next?.metric])].flatMap(metric =>
        metric ? [metric === "attack" && (first || second) ? "未附魔攻击力" : labels[metric]] : []);
      const rows = table.createTBody();
      const row = rows.insertRow();
      const th = element("th");
      th.scope = "row";
      th.append(element("small", "muted", measures.length ? slot + " " + measures.join(" → ") : slot));
      if (a) th.append(weaponLabel(a, "attack"));
      const left = a?.hand?.config, right = b?.hand?.config;
      if (b && (!left || !right || left.id !== right.id || left.affinity !== right.affinity || left.level !== right.level)) {
        th.append(a ? " " : "", weaponLabel(b, "swap", a));
      }
      row.append(th);
      appendValues(row, previous.value, next?.value, comparable(previous.metric, next?.metric));
      for (const channel of ["bleed", "poison", "sleep", "madness"] as const) {
        const from = previous.status?.[channel], to = next?.status?.[channel];
        if (!from && !to) continue;
        const status = rows.insertRow();
        const label = element("th", "muted", mechanicLabel(channel) + "累积");
        label.scope = "row";
        status.append(label);
        appendValues(status, from?.value ?? "—", next ? to?.value ?? "—" : undefined);
      }
      if (first && second && sameCoating(first, second)) appendCoating(rows, player, true, first, second);
      else {
        if (first) appendCoating(rows, player, !!after, first);
        if (second) appendCoating(rows, player, true, undefined, second);
      }
      if (previous.coated != null || next?.coated != null) {
        const coated = rows.insertRow();
        const label = element("th", undefined, "涂抹后攻击力");
        label.scope = "row";
        coated.append(label);
        appendValues(coated, previous.coated ?? "—", next ? next.coated ?? "—" : undefined);
      }
    }
    content.append(table);
    if ([...readings.values()].some(data => data.failed)) content.append(retry);
    content.append(element("p", "muted", "计入防具与护符的常驻属性加成，不计伤害倍率和敌方防御。"));
  }

  async function request(hand: HandRequirements, detail: NonNullable<ReturnType<typeof handWeapon>>) {
    const data: Reading = { controller: new AbortController(), pending: true };
    readings.set(hand, data);
    const current = () => !data.controller.signal.aborted && readings.get(hand) === data && visible();
    try {
      const { readWorkshopConditions } = await loadWeaponTools();
      if (!current()) return;
      const response = await readWorkshopConditions(api, detail, data.controller.signal);
      if (current() && response && response.stat === hand.stat) data.row = response.row;
    } catch {
      data.failed = true;
    } finally {
      if (current()) {
        data.pending = false;
        draw();
      } else if (readings.get(hand) === data) {
        readings.delete(hand);
      }
    }
  }

  function refresh() {
    if (!visible() || !state) return clear();
    const { before, after } = state;
    const hands = [...before.hands, ...(after?.hands ?? [])];
    if (new Set(hands.flatMap(item => item.edition ? [item.edition] : [])).size > 1) {
      clear();
      content.append(element("p", "muted", "装备版本不同，暂不对比。"));
      return;
    }
    const wanted = new Set<HandRequirements>();
    for (const item of hands) {
      const detail = source(item, build);
      if (!item.hand || !detail) continue;
      wanted.add(item.hand);
      if (!readings.has(item.hand)) void request(item.hand, detail);
    }
    for (const [hand, data] of readings) {
      if (wanted.has(hand)) continue;
      data.controller.abort();
      readings.delete(hand);
    }
    draw();
  }

  panel.addEventListener("toggle", refresh, { signal });
  signal.addEventListener("abort", () => { state = undefined; clear(); }, { once: true });
  return {
    panel,
    update(before: Outfit, after: Outfit | undefined, player: PlayerStats | null) {
      panel.hidden = !live() || ![...before.hands, ...(after?.hands ?? [])].some(item => source(item, build));
      if (!before.hands.length && !after?.hands.length) panel.open = false;
      state = panel.hidden ? undefined : { before, after, player };
      refresh();
    },
  };
}
