import type { ApiClient } from "./api/client";
import type { DetailStat, EntryDetailResponse } from "./api/types";
import { profileAmount } from "./compare-basis";
import { button, deferWhilePressed, element, statusElement, textLink } from "./dom";
import { entryHash } from "./router";
import { wearableId } from "./api/wearable-effects";
import { armorPart, excludedLoadoutArmor, loadoutCatalog } from "./loadout-catalog";
import { bonuses, loadoutGear, validWearable } from "./loadout-gear";
import { loadoutDefense, type DefenseSet } from "./loadout-defense";
import { loadoutAttack } from "./loadout-attack";
import { loadoutEffects, resourceRates, variesByOpponent, type EffectEntry } from "./loadout-effects";
import { armorParts, resistanceKeys, workshopAvailable } from "./loadout-source";
import { loadoutWeight } from "./loadout-weight";
import { takeWorkshopStats } from "./player-stats";
import { loadoutOutfits } from "./loadout-outfits";
import { DAMAGE_TYPES, mechanicLabel } from "./entry-detail/entry-summary";
import { toDetailRequestQuery } from "./entry-detail/state";
import { workshopPrefix } from "./entry-detail/workshop-plans";
import { t } from "./i18n";
import { savedSource, type SavedDatasets } from "./saved-context";
import { confirmHandPlan, equipmentId, handPlans, planChoices, readHandPlanKey, syncHandPlanKeys,
  type HandPlan, type LoadoutItem } from "./saved-loadout-plans";
import { handSwapPreview } from "./saved-loadout-preview";
import {
  handLink, handRequirements, loadoutRequirements, type EquippedHand, type HandRequirements,
} from "./saved-loadout-requirements";
import type { SavedRow } from "./saved-row";
import "./saved-loadout.css";

const armor = [...armorParts.keys()];
const hands = ["right1", "right2", "right3", "left1", "left2", "left3"];
const charms = ["charm1", "charm2", "charm3", "charm4"];
const slots = [...hands, ...armor, ...charms];
type Reader = Partial<Pick<ApiClient, "datasetId" | "entryDetail" | "entrySummaries" | "localReader">>;
type Reading = {
  weight?: number; slot?: string; edition?: string; message?: string; pending?: boolean; protection?: DetailStat;
  hand?: HandRequirements;
  wearableStat?: DetailStat;
  build?: string;
};

// Preserve trial inputs in this tab only. Re-read the gear and its effects on return.
const visits = new Map<string | number, {
  build: string; mode: string; metric: string; opened: boolean[]; candidate: string; slot: string;
  weight: ReturnType<typeof loadoutWeight>["draft"];
  attributes: ReturnType<typeof loadoutRequirements>["draft"];
  outfit: ReturnType<typeof loadoutOutfits>["preview"];
}>();

function group(type: string): "weapon" | "armor" | "talisman" | undefined {
  if (type === "weapon" || type === "shield") return "weapon";
  if (type === "armor" || type === "talisman") return type;
}

function armorSlot(detail: EntryDetailResponse, slot: unknown) {
  const values = [slot, detail.entry.subcategory];
  for (const filter of detail.catalog_navigation?.filters ?? []) {
    if (filter.facet === "armor_slots") values.push(filter.value);
  }
  for (const fact of detail.mod_item?.facts ?? []) {
    if (["装备部位", "防具部位", "部位"].includes(fact.label_zh)) values.push(fact.value_zh);
  }
  const aliases = new Map([["chest", "body"], ["头部", "head"], ["身体", "body"], ["上身", "body"],
    ["手部", "arms"], ["腿部", "legs"]]);
  const found = new Set(values.flatMap(value => typeof value === "string" ? [aliases.get(value) ?? value] : [])
    .filter(value => armor.includes(value)));
  if (found.size === 1) return [...found][0];
}

async function readEquipment(
  api: Reader, owner: string, row: LoadoutItem, signal: AbortSignal, includeHand: boolean,
): Promise<Reading> {
  const { id, filterType, plan } = row;
  const type = group(filterType)!;
  const kind = type === "talisman" ? "equipment" : type;
  const query = plan ? toDetailRequestQuery({
    gameVersion: "", context: "shared", affinity: plan.affinity, upgradeLevel: plan.level,
  }) : new URLSearchParams();
  query.set("include", plan?.ash ? "weapon,skill" : kind);
  const detail = await api.entryDetail!<EntryDetailResponse>(id, query, signal);
  if (signal.aborted || api.datasetId !== owner || detail.schema_version !== "entry-detail-v1"
    || detail.status !== "found" || detail.profile !== "local-full" || !detail.build_id?.trim()
    || ("dataset_id" in detail && detail.dataset_id !== owner) || detail.entry?.entity_id !== id
    || detail.entry.entity_type !== filterType || !["available", "partial"].includes(detail.entry.availability)) return {};
  const [section, duplicate] = detail.sections.filter(section => section.kind === kind);
  const data = !duplicate && section && ["available", "partial"].includes(section.availability)
    && section.data?.equipment_type === filterType ? section.data : undefined;
  const confirmed = data?.armor_slot;
  const slot = type !== "armor" ? undefined
    : includeHand && owner === "eldenring" && !detail.mod_item && typeof confirmed === "string" && armor.includes(confirmed)
      ? confirmed : armorSlot(detail, confirmed);
  const readable = detail.mod_item ? detail.mod_item.sources.some(ref => ref.revision && ref.locator && ref.url)
    : data && section?.source_refs?.some(ref => ref.source_id && ref.kind !== "opinion");
  const weight = readable ? profileAmount(detail, { dataset: owner, id }, type, "weight") : undefined;
  const stat: DetailStat | undefined = readable && !detail.mod_item && type === "armor" && detail.entry.detail_kind === "armor"
    && Array.isArray(data?.stats) && data.stats.length === 1 ? data.stats[0] : undefined;
  const protection = stat?.projection_version === "p10-equipment-v1" && section?.context
    && stat.game_version && stat.game_version === section.context.game_version
    && stat.context && stat.context === section.context.context
    && (stat.not_applicable_fields == null || Array.isArray(stat.not_applicable_fields))
    ? stat : undefined;
  const hand = includeHand && type === "weapon" && readable && section && data
    ? handRequirements(detail, section) : undefined;
  if (plan) {
    if (!hand || detail.build_id !== plan.build || hand.config.id !== plan.id
        || hand.config.affinity !== plan.affinity || hand.config.level !== plan.level) return {};
    if (plan.ash || plan.coating) {
      const client = api.localReader?.();
      if (!client || !await confirmHandPlan(client, plan, detail, signal)) return {};
    }
    hand.plan = plan;
  }
  const wearableStat = readable && !detail.mod_item && detail.entry.detail_kind === type && detail.data_version
    && type !== "weapon" && Array.isArray(data?.stats) && data.stats.length === 1
    ? data.stats[0] as DetailStat : undefined;
  return { weight, slot, protection, hand, wearableStat, build: detail.build_id,
    edition: JSON.stringify([detail.build_id, detail.data_version]) };
}

function armorValue(stat: DetailStat | undefined, path: string) {
  const [field, key] = path.split(".");
  if (!stat || !field || stat.not_applicable_fields?.some(value => value === field || value === path)) return;
  const value = key ? (field === "damage_negation" ? stat.damage_negation : stat.resistances)?.[key] : stat.poise;
  if (typeof value === "number" && Number.isFinite(value) && (field !== "poise" || value >= 0)) return value;
}

function field(container: HTMLElement, title: string, control: HTMLSelectElement | HTMLInputElement) {
  const label = element("label", undefined, title);
  label.append(control);
  container.append(label);
}

function place(gear: Map<string, string>, slot: string, id: string) {
  let vacated: string | undefined;
  for (const [previous, current] of gear) {
    if (previous === slot || equipmentId(current) !== equipmentId(id)) continue;
    gear.delete(previous);
    vacated = previous;
  }
  gear.set(slot, id);
  return vacated;
}

export function mountLoadout(
  host: HTMLElement, records: readonly SavedRow[], owner: string, datasets: () => SavedDatasets | undefined,
  api: Reader | undefined, signal: AbortSignal, workshopBuild?: Promise<string | undefined>,
  tryOn?: { id: string; build: string; mode?: "pve" | "pvp" }, openLoadout = false,
  finishTrial?: () => void,
) {
  const panel = element("details", "saved-loadout");
  const summary = element("summary", "saved-loadout__summary", t("装备搭配与负重", "Equipment loadout"));
  panel.hidden = true;
  panel.append(summary);
  host.append(panel);
  const key = "elden-rag:loadout:v1:" + encodeURIComponent(owner);
  const selected = new Map<string, string>();
  const items = new Map<string, LoadoutItem>();
  const readings = new Map<string, Reading & { type: string }>();
  let request = new AbortController();
  let build: string | undefined;
  let plans: Map<string, HandPlan> | undefined;
  let workshopItems: Map<string, LoadoutItem> | undefined;
  let resolving: AbortController | undefined;
  const names = new Map(slots.map((slot, index) => [slot,
    index < 6 ? (index < 3 ? t("右手", "Right hand") : t("左手", "Left hand")) + " " + (index % 3 + 1)
      : index < 10 ? [t("头部", "Head"), t("身体", "Chest"), t("手部", "Arms"), t("腿部", "Legs")][index - 6]!
      : t("护符", "Talisman") + " " + (index - 9)]));
  const picker = element("select");
  const position = element("select");
  const limit = element("input");
  limit.type = "number";
  limit.inputMode = "decimal";
  limit.min = limit.step = "0.1";
  limit.placeholder = t("选填", "Optional");
  const body = element("div", "saved-loadout__body");
  const form = element("div", "saved-loadout__pick");
  const total = element("div", "saved-loadout__total");
  const result = element("output");
  const note = statusElement("span", "saved-loadout__note");
  const message = statusElement("span", "saved-loadout__message");
  const list = element("ul");
  const put = button(t("装入", "Equip"));
  field(form, t("选择装备", "Choose gear"), picker);
  field(form, t("装备部位", "Slot"), position);
  form.append(put);
  field(total, t("负重上限", "Maximum load"), limit);
  total.append(result);
  const defense = element("details", "saved-loadout__armor");
  const heading = t("防具强韧度、减伤与抗性", "Armor protection");
  const table = element("table");
  table.setAttribute("aria-label", heading);
  const header = table.createTHead().insertRow();
  const metric = element("select", "text-select");
  metric.setAttribute("aria-label", t("选择防具防护指标", "Armor stat"));
  for (const [field, keys, suffix] of [["damage_negation", DAMAGE_TYPES, t("减伤率", " Negation")],
    ["resistances", resistanceKeys, t("抗性", " Resistance")]] as const) {
    for (const key of keys) metric.append(new Option(mechanicLabel(key) + suffix, field + "." + key));
  }
  for (const text of [t("防具", "Armor"), t("强韧度", "Poise"), metric]) {
    const th = element("th");
    th.scope = "col";
    th.append(text);
    header.append(th);
  }
  const rows = table.createTBody();
  const subtotal = statusElement("p");
  defense.append(element("summary", undefined, heading), table, subtotal);
  function canReadHands() {
    const choice = datasets()?.find(item => item.id === owner);
    return owner === "eldenring" && api?.datasetId === owner && choice?.available === true
      && !choice.mod_collection && (!choice.release || choice.release.dataset === owner)
      && choice.capabilities?.weapon_matrix === true && choice.capabilities.detail !== false
      && choice.capabilities.catalog_names_only !== true;
  }
  function canReadPlans() {
    const book = datasets()?.find(item => item.id === owner);
    return !!build && canReadHands() && !!api?.entrySummaries && !!api.entryDetail
      && workshopAvailable(book) && book?.capabilities?.detail === true;
  }
  const visit = window.navigation?.currentEntry?.key ?? history.state?.p10Navigation;
  let prior = visits.get(visit);
  let initialSlot = "";
  const panels = () => [...body.querySelectorAll<HTMLDetailsElement>(".loadout-outfits, .saved-loadout__analysis details")];
  const draft = () => gear && weight && build ? {
    build, mode: mode.value, metric: protection.select.value, opened: panels().map(section => section.open),
    candidate: trial ?? picker.value, slot: position.value, weight: weight.draft, attributes: requirements.draft, outfit: outfits?.preview,
  } : undefined;
  signal.addEventListener("abort", () => {
    const state = draft();
    if (visit == null || !panel.open || !state) return;
    visits.set(visit, state);
    if (visits.size > 24) visits.delete(visits.keys().next().value!);
  }, { once: true });
  const requirements = loadoutRequirements(signal, () => panel.open && canReadHands(), showCandidate);
  const planNote = statusElement("small", "muted saved-loadout__plans");
  body.append(form, planNote, note, list, total, defense, message);
  const temporary = t("无法保存到本机，更改仅在本页有效。", "Storage unavailable. Changes last only on this page.");
  const missing = t("重量未知", "Weight unknown");
  const max = () => limit.validity.valid && Number.isSafeInteger(limit.valueAsNumber * 10) ? limit.valueAsNumber : undefined;

  let stored: string | null = null;
  let storedBuild: string | undefined;
  let initialEndurance: number | null | undefined;
  let gear: ReturnType<typeof loadoutGear> | undefined;
  let attack: ReturnType<typeof loadoutAttack> | undefined;
  let outfits: ReturnType<typeof loadoutOutfits> | undefined;
  let comparison: ReadonlyMap<string, string> | undefined;
  let trial: string | undefined;
  let trialOpened = false;
  let commitTrial: (() => void) | undefined;
  let acceptedGear: string | undefined;
  let selectedSlot = false;
  const local = owner === "eldenring" ? api?.localReader?.() : undefined;
  let trialStats = tryOn && local && api && readHandPlanKey(tryOn.id, tryOn.build)
    ? takeWorkshopStats(api, location.hash) : undefined;
  const advanced = () => !!local && canReadPlans();
  const currentKeys = () => [...selected.values(), ...(comparison?.values() ?? []), trial ?? picker.value];
  try {
    const raw = stored = localStorage.getItem(key);
    const saved = raw && raw.length < 8192 ? JSON.parse(raw) : null;
    storedBuild = typeof saved?.build === "string" ? saved.build : undefined;
    const used = new Set<string>();
    for (const slot of slots) {
      const id = saved?.gear?.[slot];
      if (typeof id !== "string" || !id || id.length > 256 || used.has(equipmentId(id))
          || (id.includes("?") && !hands.includes(slot))) continue;
      selected.set(slot, id);
      used.add(equipmentId(id));
    }
    if (typeof saved?.limit === "number" && saved.limit > 0 && Number.isSafeInteger(saved.limit * 10)) {
      limit.value = String(saved.limit);
      initialEndurance = Number.isSafeInteger(saved.manualEndurance) ? saved.manualEndurance : null;
    }
  } catch { message.textContent = temporary; }

  function save(equipped = false) {
    if (signal.aborted) return;
    const pieces = Object.fromEntries(selected);
    const selection = commitTrial && JSON.stringify(pieces);
    if (equipped) acceptedGear = selection;
    if (outfits?.panel.contains(document.activeElement)) outfits.selector.after(message);
    else if (gear) form.before(message);
    try {
      if (localStorage.getItem(key) !== stored) {
        message.textContent = "配装已在另一页更改，刷新可查看。本页试装不会保存。";
        return;
      }
      const next = JSON.stringify({
        gear: pieces, limit: max(), build: gear ? build : undefined,
        manualEndurance: weight?.manualEndurance,
      });
      localStorage.setItem(key, next);
      stored = next;
      storedBuild = gear ? build : undefined;
      message.textContent = "";
    } catch {
      message.replaceChildren(temporary, button(t("重试", "Retry"), () => {
        focusGear();
        save();
      }, "text-link"));
      return;
    }
    if (selection && selection === acceptedGear) {
      commitTrial?.();
      commitTrial = undefined;
    }
  }

  function allowed(row: LoadoutItem) {
    const type = group(row.filterType);
    const fixed = readings.get(row.id)?.slot;
    return type === "weapon" ? hands : type === "talisman" ? charms : fixed ? [fixed] : gear ? [] : armor;
  }

  function equipped(slot: string, id: string) {
    const row = items.get(id);
    const reading = readings.get(id);
    if (gear && !reading?.pending && (reading?.build !== build || !advanced())) return;
    return row?.available && (!row.plan || canReadPlans()) && allowed(row).includes(slot) ? reading : undefined;
  }

  const absent = (id: string) => gear && !id.includes("?") ? pending(id) ? "正在读取装备…" : "当前版本无法读取"
    : !id.includes("?") ? t("已不在当前收藏", "No longer saved")
    : resolving ? t("核对工坊方案中…", "Checking workshop plan…")
    : t("此版本无法确认工坊方案", "Plan unavailable in this edition");

  function equippedHands(gear: ReadonlyMap<string, string>): EquippedHand[] {
    const active: EquippedHand[] = [];
    for (const slot of hands) {
      const id = gear.get(slot);
      if (!id) continue;
      const value = equipped(slot, id);
      active.push({
        slot: names.get(slot)!, name: items.get(id)?.label ?? absent(id),
        hand: value?.hand, edition: value?.edition, pending: pending(id),
      });
    }
    return active;
  }

  function showProtection() {
    rows.replaceChildren();
    const editions = new Set<string>();
    let sum = 0, complete = true, pending = false;
    for (const slot of armor) {
      const id = selected.get(slot);
      if (!id) continue;
      const info = equipped(slot, id);
      const stat = info?.protection;
      pending ||= !!info?.pending;
      const poise = armorValue(stat, "poise");
      const value = armorValue(stat, metric.value);
      if (poise == null) complete = false;
      else {
        sum += poise;
        editions.add(JSON.stringify([info?.edition, stat?.game_version, stat?.context]));
      }
      const row = rows.insertRow();
      const title = element("th");
      title.scope = "row";
      title.append(element("span", "muted", names.get(slot)), items.get(id)?.label ?? t("收藏已移除", "No longer saved"));
      row.append(title);
      const absent = info?.pending ? t("读取中", "Loading") : t("未知", "Unknown");
      row.insertCell().textContent = poise == null ? absent : String(poise);
      row.insertCell().textContent = value == null ? absent : value + (metric.value.startsWith("damage_negation.") ? "%" : t(" 点", ""));
    }
    defense.hidden = !rows.childElementCount;
    subtotal.textContent = defense.hidden || pending ? ""
      : editions.size > 1 ? t("防具版本或条件不同，强韧度不合计。", "Armor versions or contexts differ.")
      : !complete || !Number.isFinite(sum) ? t("强韧度资料不全，暂不合计。", "Some poise values are unavailable.")
      : t(`防具强韧度合计 ${Number(sum.toPrecision(12))}（不含护符等加成）`, `Armor poise ${Number(sum.toPrecision(12))} before bonuses`);
  }
  metric.onchange = showProtection;

  function weigh(gear: ReadonlyMap<string, string>) {
    let totalWeight = 0, known = false, unknown = false, pending = false;
    const versions = new Set<string>();
    for (const [slot, id] of gear) {
      const value = equipped(slot, id);
      if (value?.weight == null) {
        pending ||= !!value?.pending;
        unknown = true;
        continue;
      }
      known = true;
      totalWeight += value.weight;
      if (value.edition) versions.add(value.edition);
    }
    return { weight: Number(totalWeight.toPrecision(12)), known, unknown, pending, versions };
  }

  function calculate() {
    const { weight, known, unknown, pending, versions } = weigh(selected);
    const capacity = max();
    if (!limit.validity.valid || (limit.value && !capacity)) {
      result.value = t("上限须大于零，最多一位小数。", "Enter a positive maximum with at most one decimal.");
    } else if (versions.size > 1) {
      result.value = t("装备资料版本不同，请刷新后重试。", "Versions differ. Reload to try again.");
    } else if (pending) {
      result.value = t("正在核对装备重量…", "Checking weights…");
    } else if (unknown) {
      result.value = (known ? t(`已知重量 ${weight}，`, `Known weight ${weight}. `) : "")
        + t("缺少重量，暂不能合计。", "Missing weights. Total unavailable.");
    } else if (!selected.size) {
      result.value = "";
    } else {
      result.value = t(`总重量 ${weight}`, `Weight ${weight}`);
      if (capacity) {
        const share = (weight / capacity * 100).toFixed(1);
        result.value += t(`　占用 ${share}%`, ` · ${share}% used`);
        if (weight > capacity) result.value += t("　超出上限", " · Over limit");
      }
    }
  }

  const lines = slots.map(slot => {
    const line = element("li");
    const name = element("span");
    const weight = element("span", "saved-loadout__weight");
    const remove = button(t("卸下", "Unequip"), () => {
      if (signal.aborted || !panel.open || (gear && !advanced())) return;
      outfits?.cancel();
      selected.delete(slot);
      selectedSlot = false;
      save();
      render();
      (picker.disabled ? summary : picker).focus();
    }, "text-link");
    line.append(element("span", "muted", names.get(slot)), name, weight, remove);
    list.append(line);
    return { slot, line, name, weight, remove };
  });

  const outfitList = element("div", "saved-loadout__gear");
  const analysis = element("div", "saved-loadout__analysis");
  const bonusesLine = element("div", "saved-loadout__bonuses");
  const mode = element("select", "saved-loadout__mode text-select");
  mode.setAttribute("aria-label", "装备效果适用对象");
  mode.append(new Option("对敌人", "pve"), new Option("对玩家", "pvp"));
  const protection = loadoutDefense();
  const effects = loadoutEffects();
  const defenseTitle = protection.panel.querySelector("summary")!;
  let weight: ReturnType<typeof loadoutWeight> | undefined;
  let catalog: ReturnType<typeof loadoutCatalog>;
  function focusGear() {
    const where = outfits?.panel.contains(document.activeElement) ? outfits.selector : picker.disabled ? summary : picker;
    where.focus({ preventScroll: true });
  }
  const retry = button("重试", () => {
    if (!gear || !advanced()) return;
    focusGear();
    gear.retry();
    for (const [key, info] of readings) if (info.message && !info.pending) readings.delete(key);
    refresh();
  }, "text-link");
  const failure = statusElement("div", "saved-loadout__failure");
  failure.append("部分装备未能读取。", retry);
  failure.hidden = true;
  function pending(id: string) {
    return !!(gear?.resolving.has(id) || gear?.waiting.has(id) || readings.get(id)?.pending
      || (resolving && plans?.has(id) && !workshopItems?.has(id)));
  }

  function verified(id: string) {
    const item = gear?.effects.get(id);
    const info = readings.get(id);
    return info?.build === build && item && validWearable(item, info?.wearableStat, info?.slot) ? item : undefined;
  }

  function check(pieces: ReadonlyMap<string, string>): boolean | string | undefined {
    if (!gear || !advanced()) return false;
    const seen = new Set<string>();
    const editions = new Set<string>();
    const groups = new Map<number, string>();
    for (const [slot, id] of pieces) {
      if (pending(id)) return;
      const row = items.get(id);
      const info = equipped(slot, id);
      if (!row || !info?.edition || info.weight == null || seen.has(equipmentId(id))) return "部分装备或部位无法核对";
      editions.add(info.edition);
      seen.add(equipmentId(id));
      if (hands.includes(slot)) {
        if (!info.hand || (row.plan && (!info.hand.plan || !readHandPlanKey(id, row.plan.build)))) return "无法核对武器或盾牌的质变和强化等级";
        continue;
      }
      const item = verified(id);
      if (!item || item.entity_type !== row.filterType || (item.armor_slot && item.armor_slot !== slot)) {
        return "「" + row.label + "」的" + (armor.includes(slot) ? "部位" : "佩戴限制") + "暂时无法核对";
      }
      if (item.conflict_group) {
        const other = groups.get(item.conflict_group);
        if (other) return t(`「${other}」与「${row.label}」不能同时佩戴`, `${other} and ${row.label} cannot be worn together`);
        groups.set(item.conflict_group, row.label);
      }
    }
    return editions.size > 1 ? "装备版本不一致" : true;
  }

  function snapshot(pieces: ReadonlyMap<string, string>) {
    const entries: EffectEntry[] = [];
    const worn: DefenseSet["armor"][number][] = [];
    let changesByAttacker = false;
    for (const [slot, id] of pieces) {
      if (hands.includes(slot)) continue;
      const info = equipped(slot, id);
      const item = info && verified(id);
      const name = items.get(id)?.label ?? names.get(slot)!;
      const busy = pending(id);
      entries.push({ id, name, item, pending: busy });
      if (armor.includes(slot)) worn.push({
        slot, name, id, protection: item && info?.protection, edition: info?.edition, pending: busy,
      });
      if (item && variesByOpponent(item)) changesByAttacker = true;
    }
    const load = weigh(pieces);
    const bonus = bonuses(entries, mode.value === "pvp");
    const defense = { armor: worn, bonus: bonus.defense };
    return {
      entries, changesByAttacker, defense, hands: equippedHands(pieces), effects: bonus, load,
      weight: { ...load, pending: load.pending || bonus.pending, partial: bonus.partial,
        rate: bonus.rate, endurance: bonus.attributes.endurance ?? 0, curve: gear?.curve },
    };
  }

  function overview(next?: ReadonlyMap<string, string>, vacated?: string) {
    const before = snapshot(selected);
    const after = next && snapshot(next);
    const hasModes = before.changesByAttacker || after?.changesByAttacker;
    mode.hidden = !hasModes;
    defenseTitle.firstChild!.textContent = "装备防护估算" + (hasModes ? mode.value === "pvp" ? " · 对玩家" : " · 对敌人" : "");
    weight?.update(before.weight, after?.weight);
    catalog?.refreshBudget();
    effects.update(before.entries, after?.entries, hasModes ? mode.value === "pvp" ? "pvp" : "pve" : undefined);
    protection.update(before.defense, after?.defense);
    requirements.update(before.hands, before.effects);
    attack?.update(before, after, requirements.read());
    if (after) {
      const changes = handSwapPreview(before, after, undefined, undefined, vacated && names.get(vacated), requirements.read());
      if (!changes.hidden) note.append(changes);
    }
    const percent = (v: number) => {
      const amount = Number(((v - 1) * 100).toFixed(2));
      return (amount > 0 ? "+" : "") + amount + "%";
    };
    bonusesLine.replaceChildren();
    if (!before.effects.pending && !after?.effects.pending) {
      for (const [key, label] of resourceRates) {
        const a = before.effects.resources[key], b = after?.effects.resources[key] ?? a;
        if ((a === b || a === 1 || b === 1)
          && ![before, after].some(set => set && set.entries.filter(row => row.item?.modifiers[key] != null).length > 1)) continue;
        bonusesLine.append(element("span", "", label + " " + percent(a) + (a === b ? "" : " → " + percent(b))));
      }
    }
    if (before.effects.conflict) note.append("这些护符不能同时佩戴，请卸下一件。");
    failure.hidden = !gear?.failed.has("") && !currentKeys().some(id => {
      const info = readings.get(id);
      return gear?.failed.has(id) || (info?.message && !info.pending);
    });
    outfits?.refresh();
  }
  mode.onchange = showCandidate;

  function setCandidate(id?: string) {
    trial = id;
    trialStats = undefined;
    selectedSlot = false;
    initialSlot = position.value = "";
  }

  function choose(item: LoadoutItem, attacker?: "pvp" | "pve") {
    if (!gear || !advanced() || !panel.open || excludedLoadoutArmor(item.id)) return;
    outfits?.cancel();
    if (attacker) mode.value = attacker;
    gear.extra.set(item.id, item);
    setCandidate(item.id);
    refresh();
    (position.disabled ? picker : position).focus({preventScroll: true});
    form.scrollIntoView({ block: "nearest" });
  }

  function openLocal(client: ApiClient, edition: string) {
    const lifetime = request.signal;
    const active = () => !lifetime.aborted && !signal.aborted && panel.open && advanced() && build === edition;
    gear = loadoutGear(client, edition, lifetime, () => { if (active()) refresh(); });
    attack = loadoutAttack(client, edition, lifetime, active);
    if (storedBuild && storedBuild !== edition) {
      selected.clear();
      limit.value = "";
      initialEndurance = undefined;
      message.textContent = "旧版搭配未载入。";
    }
    catalog = loadoutCatalog(api, datasets, edition, lifetime, choose, requested => {
      if (!active()) return;
      const slot = requested ?? armorPart(position.value);
      const without = new Map(selected);
      if (slot) without.delete(slot);
      const maxWeight = check(without) === true ? weight?.maxPiece(snapshot(without).weight) : undefined;
      return {slot, maxWeight};
    }, deferWhilePressed(panel, lifetime).layout);
    if (prior?.build !== edition) prior = undefined;
    outfits = loadoutOutfits({
      build: edition, signal: lifetime, names, active, check,
      current: () => selected, label: key => items.get(key)?.option ?? items.get(key)?.label,
      emptied(receipt) {
        message.textContent ||= receipt;
        (picker.disabled ? summary : picker).focus();
      },
      preview(pieces) {
        if (!active()) return;
        comparison = pieces;
        if (pieces) {
          picker.value = "";
          setCandidate();
          outfits?.selector.after(planNote, failure);
        } else form.before(planNote, failure);
        refresh();
      },
      apply(pieces) {
        if (!active() || check(pieces) !== true) return;
        selected.clear();
        for (const [slot, id] of pieces) selected.set(slot, id);
        comparison = undefined;
        save(true);
        render();
      },
    }, prior?.outfit);
    body.classList.add("saved-loadout__body--full");
    weight ??= loadoutWeight(limit, initialEndurance, prior?.weight);
    for (const event of ["input", "change"]) weight.panel.addEventListener(event, () => catalog?.refreshBudget(), { signal: lifetime });
    outfitList.replaceChildren();
    if (catalog) outfitList.append(catalog);
    outfitList.append(message, planNote, failure, form, note, list, outfits.panel);
    analysis.replaceChildren(weight.panel, bonusesLine, mode, effects.panel, protection.panel, requirements.panel, attack.panel);
    body.replaceChildren(outfitList, analysis);
    if (prior) {
      mode.value = prior.mode;
      protection.select.value = prior.metric;
      trial = prior.candidate || undefined;
      initialSlot = prior.slot;
      requirements.draft = prior.attributes;
      const { opened } = prior;
      panels().forEach((section, i) => section.open = !!opened[i]);
      visits.delete(visit);
      prior = undefined;
    } else if (catalog && !trial && !selected.size && !plans?.size && ![...items.values()].some(item => item.available)) {
      outfits.refresh();
      if (outfits.panel.hidden) {
        catalog.open = true;
        if (window.matchMedia?.("(min-width: 66rem)").matches) requirements.panel.open = true;
      }
    }
  }

  function proposedSwap() {
    const id = picker.value, slot = position.value;
    if (!gear || comparison || !id || !slot || selected.get(slot) === id) return;
    const next = new Map(selected);
    const vacated = place(next, slot, id);
    return { next, vacated, state: check(next) };
  }

  function showCandidate() {
    note.replaceChildren();
    if (signal.aborted || !panel.open) return;
    const id = picker.value, slot = position.value;
    const row = items.get(id);
    const info = readings.get(id);
    const mass = info?.weight == null ? missing : t(`重量 ${info.weight}`, `Weight ${info.weight}`);
    const workshop = () => {
      if (info?.hand?.plan) note.append(handLink(info.hand, t("查看工坊", "Review in workshop")));
    };
    if (gear) {
      if (!advanced()) return;
      const swap = proposedSwap();
      const candidate = swap?.state === true ? swap.next : undefined;
      if (comparison) {
        overview(check(comparison) === true ? comparison : undefined);
        return;
      }
      if (row?.available) {
        const old = selected.get(slot);
        if (pending(id) || (swap && swap.state === undefined)) note.append("正在核对装备…");
        else if (swap && swap.state !== true) note.append(swap.state || "暂时无法装入");
        else if (!allowed(row).length) note.append("暂时无法确认这件装备的部位");
        else if (!slot) note.append("请选择要替换的部位");
        else if (candidate && old) {
          const name = items.get(old)?.label ?? names.get(slot);
          note.append(t(`将替换「${name}」`, `Replaces ${name}`));
        } else if (candidate && info?.weight !== undefined) note.append(mass);
        workshop();
      } else if (trial) note.append(pending(trial) ? "正在读取装备…" : "当前版本无法试装这件装备");
      overview(candidate, swap?.vacated);
      return;
    }
    if (!row?.available || (row.plan && !canReadPlans())) return;
    note.textContent = info?.message ?? mass;
    workshop();
    if (put.disabled || !hands.includes(slot) || !canReadHands() || !info?.hand || !info.edition
      || !allowed(row).includes(slot)) return;
    const next = new Map(selected);
    const vacated = place(next, slot, id);
    const before = { hands: equippedHands(selected), load: weigh(selected) };
    const after = { hands: equippedHands(next), load: weigh(next) };
    note.append(handSwapPreview(before, after, info.edition, max(), vacated && names.get(vacated)));
  }

  function updateAction() {
    const target = selected.get(position.value);
    const row = items.get(picker.value);
    put.disabled = !row?.available || !position.value || position.disabled || target === picker.value
      || (!!row.plan && (!canReadPlans() || !readings.get(picker.value)?.hand?.plan))
      || (!!gear && proposedSwap()?.state !== true);
    put.textContent = target === picker.value ? t("已装入", "Equipped") : target ? t("替换", "Replace") : t("装入", "Equip");
    showCandidate();
  }

  function render() {
    if (signal.aborted || !panel.open) return;
    const showHands = canReadHands();
    for (const { slot, line, name, weight, remove } of lines) {
      const id = selected.get(slot);
      line.hidden = !id;
      if (!id) {
        name.replaceChildren();
        continue;
      }
      const row = items.get(id);
      const info = readings.get(id);
      const label = row?.label ?? absent(id);
      const hand = showHands && hands.includes(slot) ? equipped(slot, id)?.hand : undefined;
      const link = hand ? handLink(hand, row?.option ?? label) : gear && verified(id) ? textLink(entryHash(id), label) : undefined;
      if (link) link.dataset.saved = "gear:" + slot + ":" + equipmentId(id);
      if (!link?.isEqualNode(name.firstChild)) name.replaceChildren(link ?? label);
      weight.textContent = gear && pending(id) ? "读取中" : !row?.available ? t("不可用", "Unavailable")
        : !allowed(row).includes(slot) ? t("部位不符", "Slot mismatch")
        : info?.message ?? (info?.weight == null ? missing : String(info.weight));
      remove.setAttribute("aria-label", t(`卸下${names.get(slot)}的${name.textContent}`, `Unequip ${name.textContent} from ${names.get(slot)}`));
    }
    list.hidden = !selected.size;
    if (!gear) {
      requirements.update(showHands ? equippedHands(selected) : []);
      if (requirements.panel.hidden) requirements.panel.remove();
      else if (!requirements.panel.parentElement) defense.before(requirements.panel);
      showProtection();
    }
    const row = items.get(picker.value);
    const info = readings.get(picker.value);
    const manual = !gear && row?.filterType === "armor" && !info?.slot;
    const before = position.value;
    position.replaceChildren(new Option(manual ? t("手动指定部位", "Choose slot") : t("选择部位", "Select slot"), ""));
    position.disabled = !row || (manual && !!info?.pending) || !allowed(row).length;
    if (row) {
      const choices = allowed(row);
      for (const slot of choices) {
        const id = selected.get(slot);
        const current = id && (items.get(id)?.option ?? items.get(id)?.label ?? absent(id));
        position.append(new Option(names.get(slot)! + (current ? " · " + current : ""), slot));
      }
      const group = gear && verified(row.id)?.conflict_group;
      const matching = group && charms.find(slot => verified(selected.get(slot) ?? "")?.conflict_group === group);
      position.value = matching && !selectedSlot ? matching
        : choices.includes(before) ? before : choices.length === 1 ? choices[0]!
        : choices.find(slot => equipmentId(selected.get(slot) ?? "") === row.id)
          ?? (manual ? "" : choices.find(slot => !selected.has(slot)) ?? "");
      if (initialSlot && choices.includes(initialSlot)) {
        position.value = initialSlot;
        selectedSlot = true;
        initialSlot = "";
      }
    }
    updateAction();
    if (!gear) calculate();
  }

  function inspect(key: string) {
    if (signal.aborted || request.signal.aborted || !panel.open) return;
    const row = items.get(key);
    const registry = datasets();
    const choice = registry?.find(item => item.id === owner);
    if (!row?.available || readings.has(key) || !api?.entryDetail || api.datasetId !== owner
      || (row.plan && !canReadPlans())
      || row.id.length > 256 || !/^[a-z][\w-]*(?::[\w@+.-]+)+$/i.test(row.id) || row.id.includes("..")
      || (registry !== undefined && !choice) || choice?.available === false || choice?.capabilities?.detail === false
      || (choice?.release && choice.release.dataset !== owner)) return;
    const token = { type: row.filterType, message: row.plan ? t("正在核对质变和强化等级…", "Checking settings…")
      : t("正在读取重量…", "Reading weight…"), pending: true };
    readings.set(key, token);
    const reading = readEquipment(api, owner, row, request.signal, canReadHands())
      .catch((): Reading => ({ message: t("重量读取失败", "Weight unavailable") }));
    void reading.then(info => {
      if (signal.aborted || readings.get(key) !== token || api.datasetId !== owner) return;
      if (row.plan && (!info.hand?.plan || !canReadPlans())) {
        info = { message: t("无法核对版本、质变或强化等级", "Unverified edition or settings") };
      }
      readings.set(key, { ...info, type: token.type });
      if (picker.value === key || [...selected.values(), ...(comparison?.values() ?? [])].includes(key)) render();
    });
  }

  function refresh(retryPlans = false) {
    if (signal.aborted) return;
    items.clear();
    for (const row of records) {
      if (row.owner !== owner || row.item.kind !== "entry" || !group(row.filterType) || row.item.id.includes("?")) continue;
      items.set(row.item.id, {
        id: row.item.id, available: row.available, label: row.label, filterType: row.filterType,
      });
    }
    const permitted = canReadPlans();
    const enabled = advanced();
    if (gear && !enabled) {
      panel.open = false;
      panel.hidden = true;
      stop();
      return;
    }
    if (permitted && build) {
      plans ??= handPlans(build);
      if (enabled && syncHandPlanKeys(plans, build, [...selected.values(), ...(comparison?.values() ?? []),
          trial ?? picker.value, !trialOpened && tryOn?.build === build ? tryOn.id : undefined])) {
        resolving?.abort();
        resolving = undefined;
        if (workshopItems) for (const key of workshopItems.keys()) if (!plans.has(key)) workshopItems.delete(key);
        retryPlans = workshopItems?.size !== plans.size;
      }
    }
    const validTrial = tryOn && build === tryOn.build
      && (plans?.has(tryOn.id) || (wearableId(tryOn.id) && !excludedLoadoutArmor(tryOn.id)));
    if (enabled && !trialOpened && (openLoadout || validTrial || prior?.build === build)) {
      trialOpened = true;
      if (validTrial) {
        trial = tryOn.id;
        commitTrial = finishTrial;
        if (tryOn.mode) mode.value = tryOn.mode;
      }
      panel.open = true;
      requestAnimationFrame(() => {
        if (panel.open && !signal.aborted && document.activeElement === document.body && !history.state?.savedView?.key) {
          if (validTrial) summary.focus({ preventScroll: true });
          panel.scrollIntoView({ block: "start" });
        }
      });
    }
    if (enabled && panel.open && !gear && local && build && !request.signal.aborted) openLocal(local, build);
    if (permitted && build && api) {
      if (panel.open && plans?.size && (retryPlans || !workshopItems) && !resolving) {
        const task = resolving = new AbortController();
        const missing = new Map([...plans].filter(([key]) => !workshopItems?.has(key)));
        void planChoices(api, missing, build, task.signal).catch(() => new Map<string, LoadoutItem>()).then(result => {
          if (signal.aborted || task.signal.aborted || resolving !== task) return;
          resolving = undefined;
          if (canReadPlans()) workshopItems = new Map([...(workshopItems ?? []), ...result]);
          refresh();
        });
      }
      for (const [key, row] of workshopItems ?? []) items.set(key, row);
      if (trialStats && panel.open && enabled && validTrial && trial === tryOn.id && workshopItems?.get(trial)?.available) {
        requirements.previewStats(trialStats);
        trialStats = undefined;
      }
    }
    if (gear) {
      for (const [id, row] of gear.extra) items.set(id, row);
      const keys = currentKeys();
      void gear.restore(keys.filter(id => !items.get(id)?.available));
      void gear.inspect(keys);
    }
    for (const [id, reading] of readings) {
      const row = items.get(id);
      if (!row?.available || row.filterType !== reading.type) readings.delete(id);
    }
    const hasPlans = permitted && !!plans?.size;
    panel.hidden = !enabled && !selected.size && !hasPlans && ![...items.values()].some(row => row.available);
    if (panel.hidden || !panel.open) return;
    if (!body.parentElement) panel.append(body);
    const previous = trial ?? picker.value;
    const source = savedSource(owner, datasets()).short;
    const hint = gear ? "武器、盾牌、防具或护符" : hasPlans ? t("从收藏或工坊方案中选择", "Choose saved gear or a workshop plan")
      : t(`从${source}收藏中选择`, `Pick from ${source}`);
    picker.replaceChildren(new Option(hint, ""));
    const incomplete = hasPlans && !resolving && workshopItems?.size !== plans?.size;
    planNote.textContent = !hasPlans || (resolving && comparison) ? "" : resolving ? t("正在核对工坊方案…", "Checking workshop plans…")
      : incomplete ? t("工坊方案暂不可用。", "Workshop plans unavailable.")
      : gear ? "" : t("只按质变和强化等级计算需求，不含附魔或工坊加点。",
        "Requirements use only affinity and upgrade, excluding buffs and saved stats.");
    if (incomplete) {
      planNote.append(button(t("重试", "Retry"), () => {
        focusGear();
        refresh(true);
      }, "text-link"));
    }
    if (hasPlans && workshopItems?.size) {
      const options = element("optgroup");
      options.label = t("工坊方案", "Workshop plans");
      for (const [key, row] of workshopItems) options.append(new Option(row.option, key));
      picker.append(options);
    }
    for (const [type, label] of [["weapon", t("武器与盾牌", "Weapons & shields")],
      ["armor", t("防具", "Armor")], ["talisman", t("护符", "Talismans")]] as const) {
      const options = element("optgroup");
      options.label = label;
      for (const row of items.values()) {
        if (!row.plan && row.available && group(row.filterType) === type && !(gear && excludedLoadoutArmor(row.id))) {
          options.append(new Option(row.label, row.id));
        }
      }
      if (options.childElementCount) picker.append(options);
    }
    picker.disabled = picker.options.length === 1;
    form.hidden = !!gear && picker.disabled;
    if (items.get(previous)?.available) picker.value = previous;
    for (const id of selected.values()) inspect(id);
    if (comparison) for (const id of comparison.values()) inspect(id);
    inspect(picker.value);
    render();
  }

  picker.onchange = () => {
    setCandidate(items.get(picker.value)?.plan ? picker.value : undefined);
    outfits?.cancel();
    if (items.get(picker.value)?.plan && readings.get(picker.value)?.message
        && !readings.get(picker.value)?.pending) readings.delete(picker.value);
    refresh();
  };
  position.onchange = () => { selectedSlot = true; updateAction(); };
  function resetPlans() {
    resolving?.abort();
    resolving = undefined;
    workshopItems = undefined;
    plans = undefined;
  }
  window.addEventListener("storage", event => {
    if (build && (event.key === null || event.key.startsWith(workshopPrefix(build)))) {
      resetPlans();
      refresh();
    } else showCandidate();
  }, { signal });
  void workshopBuild?.then(value => {
    if (signal.aborted || owner !== "eldenring" || !value?.trim() || value !== value.trim()) return;
    build = value;
    refresh();
  }).catch(() => undefined);
  limit.oninput = () => {
    if (!gear) calculate();
    showCandidate();
    if (limit.validity.valid && (!limit.value || max())) save();
  };
  put.onclick = () => {
    const row = items.get(picker.value);
    const slot = position.value;
    if (signal.aborted || !panel.open || put.disabled || !row?.available || !allowed(row).includes(slot)) return;
    if (gear && proposedSwap()?.state !== true) return;
    if (row.plan && (!canReadPlans() || !readings.get(picker.value)?.hand?.plan
        || !readHandPlanKey(picker.value, row.plan.build))) {
      resetPlans();
      refresh();
      return;
    }
    place(selected, slot, picker.value);
    save(true);
    setCandidate();
    picker.value = "";
    refresh();
    picker.focus();
  };
  function stop() {
    resetPlans();
    if (gear && !signal.aborted && advanced()) {
      prior = draft();
      trialOpened = true;
    } else setCandidate();
    gear = undefined;
    catalog = undefined;
    attack = undefined;
    outfits = undefined;
    comparison = undefined;
    picker.value = "";
    readings.clear();
    note.replaceChildren();
    requirements.update([]);
    request.abort();
    body.remove();
  }
  signal.addEventListener("abort", stop, { once: true });
  panel.addEventListener("toggle", () => {
    if (!panel.open) return stop();
    if (request.signal.aborted) request = new AbortController();
    refresh();
  }, { signal });
  return refresh;
}
