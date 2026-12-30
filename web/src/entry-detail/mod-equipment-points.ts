import { attributes, type Attribute } from "../api/weapon-matrix";
import { button, element, statusElement } from "../dom";
import { mechanicLabel } from "./entry-summary";

export type Needs = Partial<Record<Attribute, number>>;
const drafts = new Map<string, Needs>();

export function modPoints(scope: string, records: Needs[], change: () => void) {
  const keys = attributes.filter(key => records.some(row => (row[key] ?? 0) > 0));
  if (!keys.length) return;
  const points = { ...drafts.get(scope) };
  const root = element("details", "workshop-extra mod-points");
  const summary = element("summary");
  const status = statusElement("span", "muted");
  summary.append("检查装备需求", status);
  const fields = element("div", "mod-points__fields");
  const controls = keys.map(key => {
    const field = element("label");
    const input = element("input");
    input.autocomplete = "off";
    input.inputMode = "numeric";
    input.value = points[key]?.toString() ?? "";
    input.oninput = () => {
      const text = input.value.trim();
      const valid = /^\d{1,4}$/.test(text);
      if (valid) points[key] = Number(text);
      else delete points[key];
      input.setAttribute("aria-invalid", String(!valid && !!text));
      drafts.set(scope, points);
      if (drafts.size > 24) drafts.delete(drafts.keys().next().value!);
      change();
    };
    const note = element("small");
    field.append(mechanicLabel(key) ?? key, input, note);
    fields.append(field);
    return { key, input, note };
  });
  const reset = button("清空", () => {
    for (const key of attributes) delete points[key];
    drafts.delete(scope);
    for (const { input } of controls) {
      input.value = "";
      input.removeAttribute("aria-invalid");
    }
    controls[0]?.input.focus({ preventScroll: true });
    change();
  }, "text-link");
  const hint = element("div", "mod-points__hint");
  hint.append("同版本装备共用，刷新后清空", reset);
  root.append(summary, fields, hint);

  function score(needs: Needs) {
    let gap = 0;
    let complete = true;
    for (const key of attributes) {
      const need = needs[key];
      const entered = points[key];
      if (need === 0) continue;
      if (need === undefined || entered === undefined) complete = false;
      else gap += Math.max(need - entered, 0);
    }
    return { gap, complete, entered: keys.some(key => points[key] !== undefined) };
  }

  function update(needs: Needs) {
    for (const { key, input, note } of controls) {
      const need = needs[key];
      const value = points[key];
      if (input.getAttribute("aria-invalid") === "true") note.textContent = "填 0 至 9999 的整数";
      else if (need === undefined) note.textContent = "未列出";
      else if (value === undefined) note.textContent = need ? "需 " + need : "无需求";
      else note.textContent = value < need ? "差 " + (need - value) : "已满足";
      note.classList.toggle("mod-points__short", need !== undefined && value !== undefined && value < need);
    }
    const { entered, complete, gap } = score(needs);
    status.textContent = !entered ? "" : !Object.keys(needs).length ? "需求未知"
      : gap ? (complete ? "还差 " : "至少差 ") + gap + " 点"
      : complete ? "满足需求" : controls.some(({ key }) => needs[key] && points[key] === undefined)
        ? "请补全属性" : "已知需求均满足";
  }
  return { root, update, score };
}
