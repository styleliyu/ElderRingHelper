import type { EnemyStat } from "./api/types";
import { matrixFields } from "./api/weapon-matrix";
import { element, textLink } from "./dom";
import { checkedEnemyEncounter, encounterCaption, ENEMY_PHASES } from "./entry-detail/enemy-phase";
import { enemyStatusDisabled, enemyThreshold } from "./entry-detail/enemy-values";
import { DAMAGE_TYPES } from "./entry-detail/entry-summary";
import { publicSourceUrl } from "./entry-detail/source-links";
import { MECHANIC_LABELS_ZH } from "./i18n";
import { entryHash } from "./router";

export interface BossResistanceRow {
  entry_id: string;
  name: string;
  stat: EnemyStat;
}

export interface BossResistanceResponse {
  dataset_id: string;
  build_id: string;
  rows: BossResistanceRow[];
}

const STATUS_TYPES = matrixFields.status_buildup;
const version = "1.17.1";
export const searchKey = (value: string) => value.normalize("NFKC").replace(/[\s“”「」"·]/gu, "").toLowerCase();

function measurements(stat: EnemyStat) {
  const evidence = stat.source_refs.some(ref => ref.kind === "fact" && ref.game_version === version
    && ref.source_id !== "local_regulation" && ref.source_id !== "local_original_game" && publicSourceUrl(ref.url));
  const values = new Map<string, { order: number; value: number | null; text: string; disabled?: boolean }>();
  for (const key of [...DAMAGE_TYPES, ...STATUS_TYPES]) {
    const status = STATUS_TYPES.some(item => item === key);
    const value = status ? enemyThreshold(stat, key, evidence) : stat.damage_negation[key];
    if (status && enemyStatusDisabled(stat, key) && value !== "immune") {
      const threshold = typeof value === "number" && Number.isFinite(value) ? value : null;
      values.set(key, { order: 1, value: threshold, text: threshold == null ? "—" : String(threshold), disabled: true });
    } else if (typeof value === "number" && Number.isFinite(value)) {
      values.set(key, { order: 0, value, text: status ? value + " 点" : (value > 0 ? "+" : "") + value + "%" });
    } else if (value === "immune" || value === "unverified") {
      values.set(key, { order: value === "immune" ? 1 : 2, value: null, text: value === "immune" ? "免疫" : "免疫待核实" });
    } else {
      values.set(key, { order: 3, value: null, text: status ? "—" : "暂无数据" });
    }
  }
  return values;
}

interface Minimum {
  text: string;
  keys: string[];
  complete: boolean;
  allEqual: boolean;
}

function minimum(values: ReturnType<typeof measurements>, keys: readonly string[]): Minimum {
  const numeric = keys.filter(key => values.get(key)!.order === 0);
  const complete = keys.every(key => values.get(key)!.order <= 1);
  if (!numeric.length) {
    const immune = complete && !keys.some(key => values.get(key)!.disabled);
    return { text: immune ? "全部免疫" : "暂无可比较数值", keys: [], complete, allEqual: false };
  }
  const min = Math.min(...numeric.map(key => values.get(key)!.value!));
  const tied = numeric.filter(key => values.get(key)!.value === min);
  const allEqual = complete && tied.length === numeric.length;
  const label = tied.length === keys.length ? "全部" : tied.map(key => MECHANIC_LABELS_ZH[key]).join("、");
  const text = label + " " + values.get(tied[0]!)!.text;
  // Missing values can conceal a lower threshold. Uniform values give no advantage.
  return { text, keys: complete && !allEqual ? tied : [], complete, allEqual };
}

function commonMinimum(items: Minimum[]): Pick<Minimum, "keys" | "text"> {
  if (items.some(item => !item.complete)) return { keys: [], text: "资料不足" };
  const keys = items[0]!.keys.filter(key => items.every(item => item.keys.includes(key)));
  return { keys, text: keys.map(key => MECHANIC_LABELS_ZH[key]).join("、") || "无共同项" };
}

export function bossRows(data: BossResistanceResponse, memberType: "boss" | "creature" = "boss") {
  if (data.dataset_id !== "eldenring" || !data.build_id || !/^[A-Za-z0-9._-]{1,96}$/.test(data.build_id)) return [];
  const occurrences = new Map<string, number>();
  for (const { stat } of data.rows) {
    const id = stat.encounter?.member_id;
    if (id) occurrences.set(id, (occurrences.get(id) ?? 0) + 1);
  }
  const rows = data.rows.flatMap(({ entry_id, name, stat }) => {
    const member = checkedEnemyEncounter(stat, version);
    if (member?.member_type !== memberType || !/^er:npc:[0-9]+$/.test(entry_id)
      || stat.value_scope !== "npc_base" || stat.cycle != null || stat.multiplayer != null) return [];
    const title = member.name_zh?.trim() || name;
    const phase = stat.phase && Object.hasOwn(ENEMY_PHASES, stat.phase) ? ENEMY_PHASES[stat.phase]![0] : "";
    const form = phase.split(" · ").filter(part => part && !searchKey(title).includes(searchKey(part))).join(" · ");
    const query = new URLSearchParams({ anchor: "section-enemy", enemy: member.member_id, edition: data.build_id });
    const repeated = occurrences.get(member.member_id)! > 1;
    if (repeated) {
      if (memberType !== "creature" || !/^npc:[0-9]+$/.test(stat.variant_id)) return [];
      const sameMember = data.rows.filter(other => other.stat.encounter?.member_id === member.member_id);
      if (sameMember.some(other => other.entry_id !== entry_id)
        || sameMember.filter(other => other.stat.variant_id === stat.variant_id).length !== 1) return [];
      query.set("variant", stat.variant_id);
    }
    const id = repeated ? member.member_id + "/" + stat.variant_id : member.member_id;
    const values = measurements(stat);
    const baseOnly = stat.limitations.includes("equipped_defences_unverified");
    return [{ id, repeated, baseOnly, article: entry_id, name, member, title, form, phase, stat,
      values, damage: minimum(values, DAMAGE_TYPES), status: minimum(values, STATUS_TYPES),
      href: entryHash(entry_id) + "?" + query }];
  });
  return rows.map(row => {
    const siblings = rows.filter(other => other.article === row.article);
    // Use the entire article before applying the player's name or metric filters.
    const distinctForms = siblings.length > 1 && siblings.every(other => other.phase && !other.baseOnly)
      && new Set(siblings.map(other => other.stat.phase)).size === siblings.length
      && data.rows.filter(other => other.entry_id === row.article).length === siblings.length;
    const common = distinctForms ? {
      damage: commonMinimum(siblings.map(other => other.damage)),
      status: commonMinimum(siblings.map(other => other.status)),
    } : null;
    const sameTitle = rows.filter(other => other.title === row.title && other.form === row.form);
    const stats = sameTitle.map(other => other.stat);
    const describe = (item: typeof row) => [item.form, encounterCaption(item.stat, stats)].filter(Boolean).join(" · ");
    const key = describe(row);
    const ids = sameTitle.filter(other => describe(other) === key).map(other => other.id).sort();
    const ordinal = ids.length > 1 ? String(ids.indexOf(row.id) + 1) : "";
    const record = ordinal && key.endsWith("记录") ? key + " " + ordinal
      : [key, ordinal && "记录 " + ordinal].filter(Boolean).join(" · ");
    const sub = [record, row.baseOnly && "仅基础值"].filter(Boolean).join(" · ");
    const search = searchKey([row.title, sub, row.name, row.phase, row.member.is_dlc === false ? "本体" : ""].join(" "));
    return { ...row, sub, search, common };
  });
}

export type BossForm = ReturnType<typeof bossRows>[number];

type Position = "forms" | "boss1" | "boss2";
const variantKey = (position: Position) => "variant" + (position === "forms" ? "" : position.slice(-1));

export function selectedForm(rows: BossForm[], build: string, query: URLSearchParams, position: Position) {
  const variants = query.getAll(variantKey(position));
  if (query.getAll("edition").length !== 1 || query.get("edition") !== build
    || query.getAll(position).length !== 1 || variants.length > 1 || variants[0] === "") return;
  const candidates = rows.filter(row => row.member.member_id === query.get(position)
    && (variants.length ? row.stat.variant_id === variants[0] : !row.repeated));
  if (candidates.length === 1) return candidates[0];
}

export function saveForm(params: URLSearchParams, build: string, position: Position, row: BossForm) {
  params.set("edition", build);
  params.set(position, row.member.member_id);
  if (row.repeated) params.set(variantKey(position), row.stat.variant_id);
}

export function matchesMinimum(row: BossForm, key: string, mode: string) {
  if (mode && row.baseOnly) return false;
  const group = STATUS_TYPES.some(item => item === key) ? "status" : "damage";
  if (mode === "common") return row.common?.[group].keys.includes(key) ?? false;
  if (mode === "lowest") return row[group].keys.includes(key);
  return true;
}

export function formLabel(row: BossForm) {
  return [row.title, row.sub].filter(Boolean).join(" · ");
}

export function restoreControl(control: HTMLElement | null | undefined, top?: number) {
  if (!control?.isConnected || top == null) return;
  control.focus({ preventScroll: true });
  const offset = control.getBoundingClientRect().top - top;
  if (offset) window.scrollBy({ top: offset, behavior: "instant" });
}

function formHeading(row: BossForm, selected: boolean) {
  const th = element("th");
  th.scope = "col";
  const link = textLink(row.href, formLabel(row));
  if (selected) {
    th.className = "boss-forms__selected";
    link.setAttribute("aria-current", "true");
  }
  const basis = row.member.basis === "phase_record" ? "阶段记录" : "血条记录";
  const scope = [row.member.is_dlc === false && !row.sub.includes("本体") && "本体", basis, row.stat.hp_shared && "共用血量"];
  th.append(link, element("small", undefined, scope.filter(Boolean).join(" · ")));
  return th;
}

export function formTable(forms: BossForm[], caption: string, selected?: BossForm) {
  const table = element("table");
  table.createCaption().textContent = caption + " · PvE v" + version;
  const header = table.createTHead().insertRow();
  const heading = element("th", undefined, "项目");
  heading.scope = "col";
  header.append(heading, ...forms.map(row => formHeading(row, row === selected)));
  const body = table.createTBody();
  function line(label: string, cells: string[], active = false) {
    const tr = body.insertRow();
    if (active) tr.className = "boss-forms__selected";
    const th = element("th", undefined, label);
    th.scope = "row";
    tr.append(th, ...cells.map(value => element("td", undefined, value)));
  }
  function metric(key: string, active: boolean) {
    const suffix = STATUS_TYPES.some(item => item === key) ? "阈值" : "减免";
    line(MECHANIC_LABELS_ZH[key] + suffix, forms.map(row => row.values.get(key)!.text), active);
  }
  return { table, line, metric };
}

export function formScopeNotes(forms: BossForm[]) {
  const notes: string[] = [];
  if (forms.some(row => row.baseOnly)) notes.push("仅基础值的记录未计入装备与变化效果，不用于判断弱点。");
  if (forms.some(row => row.member.instance_count && row.member.instance_count > 1)) {
    notes.push("共用记录无法区分具体场次。");
  }
  notes.push("周目、联机、重复触发与战斗修正未核实。");
  return notes.join("");
}

export function bossForms(forms: BossForm[], selected: BossForm, field: string) {
  const panel = element("div", "boss-forms");
  const multiple = forms.length > 1;
  const baseOnly = forms.some(row => row.baseOnly);
  if (forms.length > 2) forms = [selected, ...forms.filter(other => other !== selected)];
  const { table, line, metric } = formTable(forms, multiple ? "同词条记录对照" : "基础抗性", selected);
  if (selected.common) {
    const summary = element("p", "boss-forms__common");
    summary.append(element("strong", undefined, "各形态共同最低"),
      element("span", undefined, "减免 · " + selected.common.damage.text),
      element("span", undefined, "初始阈值 · " + selected.common.status.text));
    panel.append(summary);
  }
  if (!baseOnly) {
    line("最低减免", forms.map(row => row.damage.text));
    line("最低初始阈值", forms.map(row => row.status.text));
  }

  let differences = false;
  let complete = true;
  for (const key of selected.values.keys()) {
    const readings = forms.map(row => row.values.get(key)!);
    const cells = readings.map(reading => reading.text);
    const different = new Set(cells).size > 1;
    if (different) differences = true;
    if (readings.some(reading => reading.order > 1)) complete = false;
    const special = readings.some(reading => reading.order === 1 || reading.order === 2);
    if (!baseOnly && key !== field && !different && !special) continue;
    metric(key, key === field);
  }
  if (forms.length > 2) {
    const scroller = element("div", "boss-forms__scroll");
    table.style.setProperty("--records", String(forms.length));
    scroller.addEventListener("focusin", event => {
      if (event.target instanceof HTMLAnchorElement && event.target.matches(":focus-visible")) {
        event.target.scrollIntoView?.({ block: "nearest", inline: "nearest", behavior: "instant" });
      }
    });
    scroller.append(table);
    panel.append(scroller);
  } else panel.append(table);
  const notes: string[] = [];
  if (multiple && !differences && complete) notes.push("基础减免与初始阈值相同。");
  if (multiple && !selected.common) notes.push("形态未能逐一确认，仅分列记录。");
  else if (multiple && forms.some(row => row.member.basis !== "phase_record")) {
    notes.push("同词条记录可能来自不同战斗。");
  }
  if (!complete && !baseOnly) notes.push("最低值只看已知数值，资料不全的类别不参与弱点筛选。");
  if (!baseOnly && forms.some(row => row.damage.allEqual || row.status.allEqual)) {
    notes.push("同类数值全部相同时不列为弱点。");
  }
  notes.push(formScopeNotes(forms));
  panel.append(element("p", "boss-resistances__note", notes.join("")));
  return panel;
}
