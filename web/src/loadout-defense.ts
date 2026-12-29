import type { DetailStat } from "./api/types";
import { element } from "./dom";
import { DAMAGE_TYPES, mechanicLabel } from "./entry-detail/entry-summary";
import "./loadout-defense.css";

type ArmorPiece = {
  slot: string;
  id: string;
  name: string;
  protection?: DetailStat;
  edition?: string;
  pending?: boolean;
};

export interface DefenseSet {
  armor: readonly ArmorPiece[];
  edition?: string;
  bonus?: {
    negation?: Record<string, number>;
    resistances?: Record<string, number>;
    poiseFactor?: number;
    partial?: boolean;
    excludedEffects?: string[];
    pending?: boolean;
  };
}

const parts = new Map([["head", "头部"], ["body", "身体"], ["arms", "手部"], ["legs", "腿部"]]);
const resistanceGroups = [
  ["免疫力", "poison", "scarlet_rot"], ["健壮度", "bleed", "frost"],
  ["理智度", "sleep", "madness"], ["抗死度", "death_blight"],
] as const;
const resistances = resistanceGroups.flatMap(([, first, second]) => second ? [first, second] : [first]);
const measures = ["poise", ...DAMAGE_TYPES, ...resistances];
const negation = (key: string) => DAMAGE_TYPES.some(type => type === key);
const name = (key: string) => key === "poise" ? "强韧度" : key === "death_blight" ? "咒死" : mechanicLabel(key)!;

function revision(piece: ArmorPiece) {
  const stat = piece.protection;
  if (!parts.has(piece.slot) || piece.pending || !piece.edition || !/^er:protector:[1-9]\d{0,9}$/.test(piece.id)
    || stat?.projection_version !== "p10-equipment-v1" || stat.game_version !== "1.17.1"
    || stat.context !== "shared" || stat.upgrade_level != null || stat.affinity != null
    || !Array.isArray(stat.source_refs)) return;
  const sources = stat.source_refs.filter(ref => ref?.source_id === "local_regulation");
  const ref = sources[0];
  if (sources.length === 1 && ref?.game_version === stat.game_version && (ref.kind == null || ref.kind === "fact")
    && typeof ref.revision === "string" && /^sha256:[0-9a-f]{64}$/.test(ref.revision)) return ref.revision;
}

export function intrinsic(stat: DetailStat, key: string) {
  const group = key === "poise" ? "poise" : negation(key) ? "damage_negation" : "resistances";
  const omitted = stat.not_applicable_fields;
  if (omitted != null && (!Array.isArray(omitted) || omitted.some(item =>
    typeof item !== "string" || item === group || item === group + "." + key))) return;
  const value = group === "poise" ? stat.poise : stat[group]?.[key];
  if (typeof value !== "number" || !Number.isFinite(value)) return;
  if (group === "damage_negation" ? value <= 100 : Number.isSafeInteger(value) && value >= 0) return value;
}

// p10 displays each armor cut as a percentage. Compose the remaining fractions
// before rounding. Resistances are equipment points, without character stats.
function total(set: DefenseSet, key: string) {
  const cut = negation(key);
  let value = cut ? 1 : 0;
  for (const piece of set.armor) {
    const item = piece.protection && intrinsic(piece.protection, key);
    if (item == null) return;
    value = cut ? value * (1 - item / 100) : value + item;
  }
  const bonus = set.bonus;
  if (cut) {
    const factor = bonus?.negation?.[key] ?? 1;
    if (!Number.isFinite(factor) || factor < 0) return;
    value = (1 - value * factor) * 100;
  } else if (key === "poise") {
    const factor = bonus?.poiseFactor ?? 1;
    if (!Number.isFinite(factor) || factor < 0) return;
    value *= factor;
  } else {
    const points = bonus?.resistances?.[key] ?? 0;
    if (!Number.isSafeInteger(points)) return;
    value += points;
  }
  if (Number.isFinite(value)) return Math.round(value * 10) / 10;
}

function protection(set: DefenseSet) {
  const editions = new Set<string>();
  const revisions = new Set<string>();
  const slots = new Set<string>();
  const ids = new Set<string>();
  if (set.edition) editions.add(set.edition);
  let complete = true;
  for (const item of set.armor) {
    const hash = revision(item);
    if (!hash || slots.has(item.slot) || ids.has(item.id)) complete = false;
    if (hash) revisions.add(hash);
    if (item.edition) editions.add(item.edition);
    slots.add(item.slot);
    ids.add(item.id);
  }
  const pending = set.armor.some(piece => piece.pending) || set.bonus?.pending;
  const conflict = editions.size > 1 || revisions.size > 1;
  const values = new Map<string, number | undefined>();
  if (complete && !pending && !conflict) {
    for (const key of measures) values.set(key, total(set, key));
  }
  return { editions, revisions, pending, conflict, values };
}

function display(key: string, value?: number) {
  return value == null ? "—" : negation(key) ? value.toFixed(1) + "%" : String(value);
}

function header(row: HTMLTableRowElement, title: string, scope: "row" | "col") {
  const th = element("th", undefined, title);
  th.scope = scope;
  row.append(th);
  return th;
}

function breakdown() {
  const panel = element("details", "loadout-defense__parts");
  const table = element("table");
  const head = table.createTHead().insertRow();
  const rows = table.createTBody();
  const select = element("select");
  select.setAttribute("aria-label", "逐件对照的防护属性");
  for (const key of measures.slice(1)) {
    select.append(new Option(name(key) + (negation(key) ? "减伤" : "抗性"), key));
  }
  header(head, "防具", "col");
  header(head, "强韧度", "col");
  header(head, "", "col").append(select);
  panel.append(element("summary", undefined, "逐件查看"), table);
  function update(current: DefenseSet, next?: DefenseSet) {
    rows.replaceChildren();
    const add = (piece: ArmorPiece, preview: boolean) => {
      const row = rows.insertRow();
      const title = header(row, "", "row");
      title.append(element("small", "muted", preview ? "换入" : parts.get(piece.slot)), piece.name);
      const stat = revision(piece) ? piece.protection : undefined;
      for (const key of ["poise", select.value]) {
        row.insertCell().textContent = piece.pending ? "读取中" : display(key, stat && intrinsic(stat, key));
      }
    };
    for (const piece of current.armor) add(piece, false);
    for (const piece of next?.armor ?? []) {
      if (!current.armor.some(item => item.slot === piece.slot && item.id === piece.id)) add(piece, true);
    }
    panel.hidden = !rows.childElementCount;
    select.onchange = () => update(current, next);
  }
  return { panel, update };
}

export function loadoutDefense() {
  const panel = element("details", "loadout-defense");
  const summary = element("summary", undefined, "装备防护估算");
  const hint = element("span", "loadout-defense__hint muted");
  summary.append(hint);
  const grid = element("div", "loadout-defense__grid");
  const note = element("p", "muted");
  const pieces = breakdown();
  panel.append(summary, grid, note, pieces.panel);
  panel.hidden = true;

  function update(current: DefenseSet, next?: DefenseSet) {
    const show = (set: DefenseSet) => set.armor.length || set.bonus?.poiseFactor !== undefined
      || Object.keys(set.bonus?.negation ?? {}).length || Object.keys(set.bonus?.resistances ?? {}).length;
    panel.hidden = !show(current) && !(next && show(next));
    grid.replaceChildren();
    pieces.update(current, next);
    hint.textContent = note.textContent = "";
    if (panel.hidden) return;
    const from = protection(current);
    const to = next && protection(next);
    const conflict = from.conflict || to?.conflict || (to && (
      new Set([...from.editions, ...to.editions]).size > 1 || new Set([...from.revisions, ...to.revisions]).size > 1));
    if (conflict) {
      hint.textContent = "装备资料版本不同，无法合计";
      return;
    }
    const pending = from.pending || to?.pending;
    const partial = current.bonus?.partial || next?.bonus?.partial;
    const highlights: { label: string; changed: boolean }[] = [];
    const physical = ["physical", "strike", "slash", "pierce"];
    const sharedPhysical = physical.every(k => from.values.get(k) === from.values.get("physical")
      && to?.values.get(k) === to?.values.get("physical"));
    const section = (title: string) => {
      const table = element("table");
      const head = table.createTHead().insertRow();
      for (const text of [title, "当前", ...(to ? ["换装后", "变化"] : [])]) header(head, text, "col");
      grid.append(table);
      return table.createTBody();
    };
    const row = (body: HTMLTableSectionElement, key: string, title = name(key), desc?: string) => {
      const line = body.insertRow();
      const label = header(line, title, "row");
      if (desc) label.append(element("small", "muted", desc));
      const a = from.values.get(key);
      const b = to?.values.get(key);
      const repeated = sharedPhysical && key !== "physical" && physical.includes(key);
      if (!repeated && (a || b) && a != null && (!to || b != null)) {
        const text = title + (negation(key) ? "减伤 " : " ") + display(key, a);
        highlights.push({ label: to && a !== b ? text + " → " + display(key, b) : text, changed: !!to && a !== b });
      }
      line.insertCell().textContent = display(key, a);
      if (!to) return;
      line.insertCell().textContent = display(key, b);
      const delta = line.insertCell();
      const diff = a == null || b == null ? undefined : Math.round((b - a) * 10) / 10;
      delta.textContent = diff == null ? "—" : (diff > 0 ? "+" : "") + diff;
      delta.className = diff ? (diff > 0 ? "is-up" : "is-down") : "muted";
    };
    const damage = section("减伤率");
    const resistance = section("装备点数");
    row(resistance, "poise");
    for (const key of DAMAGE_TYPES) row(damage, key);
    for (const [label, first, second] of resistanceGroups) {
      if (second && [from, to].some(state => state && state.values.get(first) !== state.values.get(second))) {
        row(resistance, first, name(first) + "抗性");
        row(resistance, second, name(second) + "抗性");
      } else {
        row(resistance, first, label, second ? name(first) + "、" + name(second) : name(first));
      }
    }
    const incomplete = !pending && [from, to].some(state => state && measures.some(key => state.values.get(key) == null));
    if (pending) hint.textContent = "正在读取防护…";
    else {
      const changes = highlights.filter(item => item.changed);
      for (const item of (changes.length ? changes : highlights).slice(0, 2)) {
        hint.append(element("span", undefined, item.label));
      }
      if (incomplete || partial) hint.append(element("span", undefined, incomplete ? "部分资料不足" : "仅计已核实效果"));
      const skipped = [...new Set([...(current.bonus?.excludedEffects ?? []), ...(next?.bonus?.excludedEffects ?? [])])];
      if (skipped.length) {
        const label = skipped.length === 1 ? skipped[0] : skipped[0] + "等 " + skipped.length + " 件装备";
        hint.append(element("span", undefined, "未计入" + label + "的特殊效果"));
      }
    }
    note.textContent = ["按剩余伤害比例相乘估算减伤", to && "变化以百分点计", "抵抗力不含角色基础值",
      incomplete && "— 表示资料不足"].filter(Boolean).join("，") + "。";
  }
  return { panel, update };
}
