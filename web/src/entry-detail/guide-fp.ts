import type { EntryDetailResponse, ModItem, ModItemFact } from "../api/types";
import { t } from "../i18n";
import "./guide-fp.css";

const WIKI = "https://err.fandom.com/wiki/";
// The weapon's description can omit the hold, follow-up or summon described on the skill card.
const COMPLEX_SKILLS = new Set([
  "Stone Fortress", "Flamelost Upheaval", "Charge Forth", "White Shadow's Lure", "Spinning Staff", "Repeating Thrust",
]);
const EXTRA_ACTION = /多段|连招|起手|追加(?:施放|消耗|攻击)|可接.{0,3}追击|连续快速|可衔接|长按|按住|持续(?:施法|施放|消耗|扣除)|召唤|召出|无法重复施放|反复扣除/u;
const EXTRA_ACTION_EN = /\b(?:combo cost|follow[- ]up attack|initial cost|channe(?:l|ll)(?:ed|ing)|hold to|summons?|summoning)\b/iu;
const EXTRA_COST = /(?:消耗|耗费|扣除|需要|支付).{0,12}(?:专注值|FP)|(?:专注值|FP).{0,6}(?:消耗|扣除)|\b(?:FP cost|(?:costs?|spends?|drains?) [\d. ]*FP|FP per (?:second|tick|hit))\b/iu;
const COST_FIELD = /FP|专注值|消耗|起手|多段|追加|连招|持续|召唤|\b(?:cost|costs|summon|upkeep|combo|follow[- ]up)\b/iu;

function paired(facts: ModItemFact[], zh: string, en: string): ModItemFact | undefined {
  const rows = facts.filter(row => row.label_zh === zh || row.label_en === en);
  return rows.length === 1 && rows[0]?.label_zh === zh && rows[0].label_en === en ? rows[0] : undefined;
}

function datedRevision(revision: string): boolean {
  if (typeof revision !== "string" || !/^\d{4}-\d{2}-\d{2} · r[1-9]\d*$/u.test(revision)) return false;
  const day = revision.slice(0, 10);
  return Number.isFinite(Date.parse(day)) && new Date(day).toISOString().slice(0, 10) === day;
}

function sourced(item: ModItem, name: string, kind: string): boolean {
  if (!Array.isArray(item.sources) || !item.sources.every(s => s && typeof s.locator === "string")) return false;
  const boxes = item.sources.filter(s => /infobox/i.test(s.locator));
  const source = boxes[0];
  if (boxes.length !== 1 || !source || !datedRevision(source.revision)) return false;
  const owner = source.locator.split(" · ")[1];
  if (!owner || source.url !== WIKI + owner.replaceAll(" ", "_")) return false;
  const prefix = "ERR Wiki · " + owner + " · ";
  if (kind === "skill") {
    const equipped = paired(item.facts, "自带此战技", "Equipped by default");
    if (!equipped?.value_en.split(", ").includes(owner) || COMPLEX_SKILLS.has(name)) return false;
    const tables = item.sources.filter(s => s.url === WIKI + "Skills" || s.locator.endsWith(" · PvE"));
    if (source.locator === prefix + "Weapon infobox · Unique Skill") {
      return tables.length === 0 && equipped.value_en === owner;
    }
    const table = tables[0];
    return source.locator === prefix + "Weapon infobox" && tables.length === 1
      && table?.url === WIKI + "Skills" && table.locator === "ERR Wiki · Skills · " + name + " · PvE"
      && datedRevision(table.revision);
  }
  if (owner !== name) return false;
  if (kind === "weapon" || kind === "shield") {
    const skill = paired(item.facts, "战技", "Skill");
    return !!skill && !COMPLEX_SKILLS.has(skill.value_en)
      && source.locator === prefix + "Weapon infobox · Acquisition · Information";
  }
  return source.locator === prefix + "Spell infobox · Acquisition · Information"
    || source.locator === prefix + "Spell infobox · Acquisition · Usage";
}

function listedCost(detail: EntryDetailResponse, dataset: string) {
  const { entry, mod_item: item, data_version: version } = detail;
  if (dataset !== "reforged-guide" || detail.status !== "found" || !entry || entry.subcategory !== "mod_guide"
    || !("verification_status" in entry) || entry.verification_status !== "reviewed" || entry.availability !== "available"
    || typeof version !== "string" || !/^sha256:[0-9a-f]{64}$/.test(version) || detail.build_id !== "p5-" + version.slice(7, 23)
    || !item || !Array.isArray(item.facts) || !Array.isArray(detail.sections)) return;
  const overview = detail.sections.filter(section => section?.kind === "overview");
  if (overview.length !== 1 || overview[0]?.availability !== "available") return;
  const { entity_type: kind, name_en: name } = entry;
  if (!["weapon", "shield", "skill", "incantation", "sorcery"].includes(kind) || entry.detail_kind !== kind
    || typeof name !== "string" || !name.trim() || typeof entry.name_zh !== "string" || !entry.name_zh.trim()) return;
  const slug = name.toLowerCase().replaceAll("'", "").replace(/[^a-z0-9]+/g, "-");
  if (entry.entity_id !== "er:" + kind + ":reforged-guide-" + (kind === "skill" ? "skill-" : "") + slug) return;
  const facts = item.facts;
  if (!facts.every(row => row && [row.label_zh, row.label_en, row.value_zh, row.value_en]
    .every(text => typeof text === "string" && text && text.trim() === text))) return;
  const armament = kind === "weapon" || kind === "shield";
  const cost = armament ? paired(facts, "战技消耗 FP", "Skill FP cost") : paired(facts, "消耗 FP", "FP cost");
  if (!cost || cost.value_en !== cost.value_zh || !/^[1-9]\d*$/.test(cost.value_zh)) return;
  const fp = Number(cost.value_zh);
  if (!Number.isSafeInteger(fp) || detail.mod_stats?.fp_cost !== fp) return;
  const refund = paired(facts, "命中回蓝", "FP on hit");
  if (facts.some(row => row !== cost && (
    (row !== refund && COST_FIELD.test(row.label_zh + " " + row.label_en))
    || EXTRA_COST.test(row.value_zh) || EXTRA_COST.test(row.value_en)
  ))) return;
  if (![item.summary_zh, item.summary_en].every(text => typeof text === "string" && text.trim()
    && !EXTRA_ACTION.test(text) && !EXTRA_ACTION_EN.test(text) && !EXTRA_COST.test(text))
    || !sourced(item, name, kind)) return;
  return { fp, spell: kind === "sorcery" || kind === "incantation" };
}

let nextId = 0;

export function guideFp(detail: EntryDetailResponse, dataset: string): HTMLElement | null {
  const cost = listedCost(detail, dataset);
  if (!cost) return null;
  const { fp, spell } = cost;
  const panel = document.createElement("details");
  panel.className = "guide-fp";
  const summary = document.createElement("summary");
  const title = spell ? t("估算施法次数", "Estimate spell casts") : t("估算战技次数", "Estimate skill uses");
  summary.textContent = title + t(" · 每次 " + fp + " FP", " · " + fp + " FP each");
  const controls = document.createElement("div");
  controls.className = "guide-fp__controls";
  const label = document.createElement("label");
  const input = document.createElement("input");
  input.id = "guide-fp-" + ++nextId;
  input.type = "text";
  input.inputMode = "numeric";
  input.autocomplete = "off";
  label.htmlFor = input.id;
  label.textContent = t("当前 FP", "Current FP");
  const clear = document.createElement("button");
  clear.type = "button";
  clear.textContent = t("清空", "Clear");
  clear.disabled = true;
  const output = document.createElement("output");
  output.htmlFor.add(input.id);
  output.setAttribute("role", "status");
  output.setAttribute("aria-atomic", "true");
  const note = document.createElement("p");
  note.id = input.id + "-note";
  input.setAttribute("aria-describedby", note.id);
  note.textContent = t(
    "仅按重铸标示消耗计算，未计入低强化减免、回蓝、精力或冷却。",
    "Uses the listed Reforged cost. Excludes low-upgrade discounts, FP recovery, stamina and cooldowns.",
  );

  function calculate(): void {
    const raw = input.value.trim();
    clear.disabled = !input.value;
    input.removeAttribute("aria-invalid");
    if (!raw) {
      output.textContent = "";
      return;
    }
    const budget = Number(raw.normalize("NFKC"));
    if (!/^[0-9０-９]+$/u.test(raw) || !Number.isSafeInteger(budget)) {
      input.setAttribute("aria-invalid", "true");
      output.textContent = t("请输入 0 或正整数。", "Enter zero or a positive whole number.");
      return;
    }
    const left = budget % fp;
    const uses = (budget - left) / fp;
    const missing = fp - left;
    const unit = spell ? (uses === 1 ? "cast" : "casts") : (uses === 1 ? "use" : "uses");
    output.textContent = t(
      "最多 " + uses + " 次 · 剩余 " + left + " FP · 再用一次还差 " + missing + " FP",
      "Up to " + uses + " " + unit + " · " + left + " FP left · " + missing + " FP short of one more",
    );
  }
  input.oninput = calculate;
  clear.onclick = () => {
    input.value = "";
    calculate();
    input.focus({ preventScroll: true });
  };
  controls.append(label, input, clear);
  panel.append(summary, controls, output, note);
  return panel;
}
