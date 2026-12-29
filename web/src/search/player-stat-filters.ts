import type { NumericCondition } from "../api/types";
import { attributes } from "../api/weapon-matrix";
import { button, element } from "../dom";
import { readPlayerStats, type PlayerStats } from "../player-stats";
import { MAX_NUMERIC_CONDITIONS, numericCaption, numericCondition } from "./numeric-editor";
import type { SearchState } from "./state";

export interface PlayerFilterAccess {
  access?: Promise<{ weapon_matrix?: boolean }>;
  signal: AbortSignal;
  active: () => boolean;
  workshop?: PlayerStats;
}

interface Editor {
  fields: (types?: string[]) => string[];
  reserved: () => string | undefined;
  add: (condition: NumericCondition) => HTMLElement;
  apply: () => void;
  validate: () => boolean;
  refresh: () => void;
}

const requests = new WeakMap<HTMLFormElement, (types: string[]) => NumericCondition[]>();

export function withPlayerFilters(form: HTMLFormElement, state: SearchState): SearchState {
  if (state.visual || (state.category && state.category !== "weapons")
    || !state.entityTypes.every(type => ["weapon", "shield", "ammo"].includes(type))) return state;
  const conditions = requests.get(form)?.(state.entityTypes);
  if (!conditions?.length) return state;
  const existing = state.catalogFilters?.numeric_conditions ?? [];
  return { ...state, catalogFilters: { ...state.catalogFilters, numeric_conditions: [...existing, ...conditions] } };
}

export function playerStatFilters(form: HTMLFormElement, rows: HTMLElement, grant: PlayerFilterAccess, editor: Editor) {
  const control = element("div", "player-stat-filters");
  const action = button("载入本机属性", undefined, "text-link");
  const note = element("p", "muted");
  note.setAttribute("role", "status");
  control.append(action, note);
  let enabled = false;
  let workshop = grant.workshop;
  if (workshop) {
    const cancel = () => { workshop = undefined; };
    for (const type of ["input", "change", "reset", "submit"]) {
      form.addEventListener(type, cancel, { capture: true, signal: grant.signal });
    }
  }
  const localRows = () => [...rows.querySelectorAll<HTMLElement>("[data-player-stat]")];
  // Only the last explicitly applied values may accompany another facet change or page request.
  const applied = new WeakMap<HTMLElement, { condition: NumericCondition; caption: string }>();

  function supported(types?: string[]) {
    const fields = new Set(enabled && !grant.signal.aborted && grant.active() ? editor.fields(types) : []);
    return attributes.some(key => fields.has("requirements." + key)) ? fields : undefined;
  }

  function sync() {
    const fields = supported();
    if (!fields) control.remove();
    else if (!control.parentElement) rows.before(control);
    if (workshop && fields) {
      const points = workshop;
      queueMicrotask(() => {
        if (workshop !== points || !form.isConnected || !supported() || rows.childElementCount) return;
        workshop = undefined;
        if (Object.keys(points).some(key => !fields.has("requirements." + key))) {
          note.textContent = "当前目录缺少部分需求，未套用工坊点数。";
          return;
        }
        if (load(fields, points)) apply(fields, localRows());
      });
    }
    for (const row of localRows()) {
      const field = row.querySelector<HTMLSelectElement>("[name=numeric_field]")!.value;
      const previous = applied.get(row)?.condition.field;
      if (!fields || (field && !fields.has(field)) || (previous && !fields.has(previous))) row.remove();
    }
    const current = localRows();
    const pending = current.filter(row => row.dataset.playerStat === "draft");
    action.textContent = pending.length ? "应用属性上限" : current.length ? "补充本机属性" : "载入本机属性";
    note.textContent = pending.some(row => applied.has(row)) ? "修改待应用，当前筛选仍使用上次确认的条件。"
      : pending.length ? "可逐条修改或删除。应用后仅在本页筛选，不写入链接或收藏。"
      : current.length ? "已应用本机条件，仅在本页有效。" : "";
    return fields;
  }

  function load(fields: Set<string>, saved = readPlayerStats()) {
    const occupied = new Set([...rows.querySelectorAll<HTMLSelectElement>("[name=numeric_field]")].map(input => input.value));
    const reserved = editor.reserved();
    if (reserved) occupied.add(reserved);
    const conditions: NumericCondition[] = [];
    for (const key of attributes) {
      const field = "requirements." + key;
      const upper = saved?.[key];
      if (upper == null || upper < 1 || upper > 99 || !fields.has(field) || occupied.has(field)) continue;
      conditions.push({ field, operator: "between", value: 0, upper });
    }
    if (!conditions.length) {
      note.textContent = saved ? "没有可补充的需求上限，已选条件保持不变。" : "尚未读取到已保存的角色属性。";
      return;
    }
    if (rows.childElementCount + conditions.length > MAX_NUMERIC_CONDITIONS) {
      note.textContent = "数值条件最多 20 条，请先移除部分条件。";
      return;
    }
    for (const condition of conditions) {
      const row = editor.add(condition);
      row.dataset.playerStat = "draft";
      for (const input of row.querySelectorAll("input, select")) input.setAttribute("autocomplete", "off");
    }
    sync();
    return editor.validate();
  }

  function apply(fields: Set<string>, draft: HTMLElement[]) {
    if (!editor.validate()) {
      rows.querySelector<HTMLElement>("[aria-invalid=true]")?.focus();
      return;
    }
    for (const row of draft) {
      const condition = numericCondition(row);
      const caption = numericCaption(row);
      if (!condition || !caption || !fields.has(condition.field)) continue;
      applied.set(row, { condition, caption });
      row.dataset.playerStat = "applied";
    }
    editor.apply();
  }

  action.onclick = () => {
    workshop = undefined;
    const fields = sync();
    if (!fields) return;
    const draft = localRows().filter(row => row.dataset.playerStat === "draft");
    if (!draft.length) load(fields);
    else apply(fields, draft);
  };

  void grant.access?.then(caps => {
    if (caps?.weapon_matrix !== true || grant.signal.aborted || !grant.active()) return;
    enabled = true;
    requests.set(form, types => {
      const fields = supported(types);
      return localRows().flatMap(row => {
        const condition = applied.get(row)?.condition;
        return condition && fields?.has(condition.field) ? [condition] : [];
      });
    });
    sync();
  }, () => undefined);
  grant.signal.addEventListener("abort", () => {
    requests.delete(form);
    if (enabled) editor.refresh();
  }, { once: true });

  return {
    sync,
    applied: (row: HTMLElement) => applied.get(row)?.caption,
    edit(target: HTMLElement) {
      const row = target.closest<HTMLElement>("[data-player-stat]");
      if (!row || !rows.contains(row)) return false;
      row.dataset.playerStat = "draft";
      sync();
      editor.validate();
      return true;
    },
  };
}
