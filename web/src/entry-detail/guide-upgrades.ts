import type { ModItemFact } from "../api/types";
import { t } from "../i18n";
import "./guide-upgrades.css";

const TYPES = { Physical: "物理", Magic: "魔力", Fire: "火", Lightning: "雷", Holy: "圣" } as const;
type Damage = keyof typeof TYPES;
type Attack = Partial<Record<Damage, number>>;
const damageTypes = Object.keys(TYPES) as Damage[];

function clean(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

function amount(value: string): number | undefined {
  const n = Number(value);
  return /^(?:0|[1-9]\d*)$/.test(value) && Number.isSafeInteger(n) ? n : undefined;
}

function parseAttack(text: string, english: boolean): Attack | null {
  const result: Attack = {};
  if (text === (english ? "All types 0" : "全属性 0")) {
    for (const type of damageTypes) result[type] = 0;
    return result;
  }
  for (const part of text.split("·")) {
    const match = /^(\S+)\s+(\d+)$/.exec(part.trim());
    if (!match) return null;
    const type = damageTypes.find(key => (english ? key : TYPES[key]) === match[1]);
    const value = amount(match[2]!);
    if (!type || value === undefined || result[type] !== undefined) return null;
    result[type] = value;
  }
  return result;
}

function bilingualAttack(fact: ModItemFact): Attack | null {
  const zh = parseAttack(clean(fact.value_zh), false);
  const en = parseAttack(clean(fact.value_en), true);
  return zh && en && damageTypes.every(key => zh[key] === en[key]) ? zh : null;
}

// These three positions describe different forms. Only the explicitly labelled Lv1 baseline belongs in a Lv1 table.
function firstForm(facts: readonly ModItemFact[]): Attack | null {
  const markers = facts.filter(f => clean(f?.label_zh) === "对应外观" || clean(f?.label_en) === "Illustrated form");
  const marker = markers[0];
  if (markers.length !== 1 || !marker || clean(marker.label_zh) !== "对应外观" || clean(marker.label_en) !== "Illustrated form"
    || clean(marker.value_zh) !== "初阶" || clean(marker.value_en) !== "Lv1") return null;
  const base: Attack = {};
  for (const fact of facts) {
    const zh = clean(fact?.label_zh);
    const en = clean(fact?.label_en);
    if (!zh.includes("初／二／终阶") && !en.includes("Lv1 / Lv2 / MAX")) continue;
    const type = damageTypes.find(key => zh === "基础" + TYPES[key] + "（初／二／终阶）"
      && en === "Base " + key + " (Lv1 / Lv2 / MAX)");
    if (!type || base[type] !== undefined) return null;
    const values = (text: string) => clean(text).split("/").map(s => amount(s.trim()));
    const a = values(fact.value_zh);
    const b = values(fact.value_en);
    if (a.length !== 3 || b.length !== 3 || a.some((v, i) => v === undefined || v !== b[i])) return null;
    base[type] = a[0]!;
  }
  return Object.keys(base).length ? base : null;
}

function records(facts: readonly ModItemFact[]) {
  const values = new Map<number, Attack>();
  const keys = new Set<string>();
  let first: boolean | undefined;
  for (const fact of facts) {
    const key = clean(fact?.label_zh);
    const en = clean(fact?.label_en);
    const base = key === "基础攻击力" && en === "Base attack";
    const match = /^(初阶|强化后)?攻击力 \+(5|10|12|25)$/.exec(key);
    if (!base && !match) {
      if (key === "基础攻击力" || /^(?:初阶|强化后)?攻击力\s*[+＋]/.test(key)
        || en === "Base attack" || /^(?:Lv1 attack|Attack)\s*[+＋]/.test(en)) return null;
      continue;
    }
    const lv1 = match?.[1] === "初阶";
    const level = match ? Number(match[2]) : 0;
    if (match && en !== (lv1 ? "Lv1 attack +" : "Attack +") + level) return null;
    if ((first !== undefined && first !== lv1) || values.has(level)) return null;
    const attack = bilingualAttack(fact);
    if (!attack) return null;
    first = lv1;
    values.set(level, attack);
    keys.add(key);
  }
  if (first) {
    const initial = firstForm(facts);
    if (!initial) return null;
    values.set(0, initial);
  }
  const base = values.get(0);
  if (!base || values.size < 2) return null;
  const levels = [...values.keys()].filter(n => n > 0).sort((a, b) => a - b);
  const types = damageTypes.filter(key => [...values.values()].some(row => row[key] !== undefined));
  return { keys, base, levels, types, values, first };
}

function node<K extends keyof HTMLElementTagNameMap>(name: K, text?: string) {
  const el = document.createElement(name);
  if (text !== undefined) el.textContent = text;
  return el;
}

function cell(value: number | undefined, difference = false) {
  const td = node("td");
  if (value === undefined) {
    td.className = "guide-upgrades__missing";
    td.textContent = t("未列", "Unknown");
  } else {
    td.textContent = difference && value > 0 ? "+" + value : String(value);
    if (difference && value) td.className = value > 0 ? "guide-upgrades__gain" : "guide-upgrades__loss";
  }
  return td;
}

export function guideUpgrades(
  facts: readonly ModItemFact[], kind: string, dataset: string,
): { element: HTMLElement; keys: ReadonlySet<string> } | null {
  if (dataset !== "onimusha-guide" || (kind !== "weapon" && kind !== "shield") || !Array.isArray(facts)) return null;
  const data = records(facts);
  if (!data) return null;
  const { values, types, base } = data;

  const element = node("div");
  element.className = "guide-upgrades";
  const bar = node("div");
  bar.className = "guide-upgrades__bar";
  const title = data.first ? t("初阶攻击力", "Lv1 form attack") : t("攻击力", "Attack power");
  bar.append(node("strong", title));
  const buttons = node("div");
  buttons.className = "guide-upgrades__levels";
  buttons.setAttribute("role", "group");
  buttons.setAttribute("aria-label", t("选择强化档位", "Select upgrade level"));
  const table = node("table");
  table.setAttribute("aria-label", title);
  table.setAttribute("aria-live", "polite");
  table.setAttribute("aria-atomic", "true");
  const header = table.createTHead().insertRow();
  const active = node("th");
  for (const heading of [node("th", t("属性", "Type")), node("th", t("基础", "Base")), active, node("th", t("较基础", "Change"))]) {
    heading.scope = "col";
    header.append(heading);
  }
  const body = table.createTBody();

  function select(level: number) {
    for (const button of buttons.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.level === String(level)));
    }
    active.textContent = "+" + level;
    const selected = values.get(level)!;
    body.replaceChildren();
    for (const key of types) {
      const row = body.insertRow();
      const heading = node("th", t(TYPES[key], key));
      heading.scope = "row";
      const start = base[key];
      const current = selected[key];
      row.append(heading, cell(start), cell(current),
        cell(current === undefined || start === undefined ? undefined : current - start, true));
    }
  }

  if (data.levels.length > 1) {
    for (const level of data.levels) {
      const button = node("button", "+" + level);
      button.type = "button";
      button.dataset.level = String(level);
      button.onclick = () => select(level);
      buttons.append(button);
    }
    bar.append(buttons);
  }
  select(data.levels.at(-1)!);
  element.append(bar, table);
  return { element, keys: data.keys };
}
