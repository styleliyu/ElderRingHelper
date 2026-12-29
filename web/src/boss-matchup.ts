import { matrixFields } from "./api/weapon-matrix";
import { formLabel, formScopeNotes, formTable, saveForm, selectedForm, type BossForm } from "./boss-forms";
import { button, element } from "./dom";
import { DAMAGE_TYPES } from "./entry-detail/entry-summary";
import { MECHANIC_LABELS_ZH } from "./i18n";

function lowerValues(row: BossForm, keys: readonly string[]) {
  const numbers = keys.flatMap(key => {
    const item = row.values.get(key)!;
    return item.order === 0 && item.value !== null ? [item.value] : [];
  });
  const levels = [...new Set(numbers)].sort((a, b) => a - b);
  // With two levels only the lower one qualifies. A uniform group has no lower tier.
  const low = levels.slice(0, -1).slice(0, 2);
  return keys.filter(key => {
    const item = row.values.get(key)!;
    return item.order === 0 && item.value !== null && low.includes(item.value);
  });
}

function sharedLow(left: BossForm, right: BossForm, group: "damage" | "status") {
  if (!left[group].complete || !right[group].complete) return { keys: [], text: "资料不足" };
  const keys = group === "damage" ? DAMAGE_TYPES : matrixFields.status_buildup;
  const a = lowerValues(left, keys);
  const b = lowerValues(right, keys);
  const both = a.filter(key => b.includes(key));
  return { keys: both, text: both.map(key => MECHANIC_LABELS_ZH[key]).join("、") || "无共同项" };
}

function comparison(left: BossForm, right: BossForm) {
  const panel = element("div", "boss-forms");
  const { table, metric } = formTable([left, right], "基础抗性");
  const scope = element("p", "boss-resistances__note", formScopeNotes([left, right]));
  if (left.baseOnly || right.baseOnly) {
    for (const key of left.values.keys()) metric(key, false);
    panel.append(scope, table);
    return panel;
  }
  const damage = sharedLow(left, right, "damage");
  const status = sharedLow(left, right, "status");
  const summary = element("p", "boss-forms__common");
  summary.setAttribute("role", "status");
  summary.append(element("strong", undefined, "两侧都较低"),
    element("span", undefined, "减免 · " + damage.text),
    element("span", undefined, "初始阈值 · " + status.text));
  const rule = element("p", "boss-resistances__note",
    "两侧分别取同类可比较数值中最低的两档，保留并列，排除最高档。高亮项在两侧都入选。缺项时只列原值。");
  const low = new Set([...damage.keys, ...status.keys]);
  for (const key of left.values.keys()) metric(key, low.has(key));
  panel.append(summary, rule, table, scope);
  return panel;
}

export function bossMatchup(rows: BossForm[], build: string, query: URLSearchParams, remember: () => void) {
  if (rows.length < 2) return;
  const panel = element("details", "boss-matchup");
  const summary = element("summary");
  const controls = element("div", "boss-matchup__controls");
  const content = element("div");
  panel.append(summary, controls, content);
  const members = new Map(rows.map(row => [row.id, row]));
  const cells = new Map<BossForm, HTMLElement>();
  const sides = [0, 1] as const;
  const labels = ["左侧", "右侧"] as const;
  const requested = ["boss1", "boss2", "variant1", "variant2"].some(key => query.has(key));
  const chosen = [selectedForm(rows, build, query, "boss1"), selectedForm(rows, build, query, "boss2")];
  let invalid = requested && (chosen.some((row, i) => !row && (query.has("boss" + (i + 1))
    || query.has("variant" + (i + 1)))) || (!!chosen[0] && chosen[0] === chosen[1]));
  if (invalid) chosen.fill(undefined);
  panel.open = requested && (invalid || query.get("matchup") !== "closed");
  let visible = rows;
  let returnRow: BossForm | undefined;

  const selectors = labels.map((label, side) => {
    const field = element("label");
    const select = element("select");
    select.onchange = () => choose(side, members.get(select.value));
    field.append(element("span", undefined, label), select);
    controls.append(field);
    return select;
  });

  function refreshChoices() {
    for (const side of sides) {
      const select = selectors[side]!;
      const current = chosen[side];
      const other = chosen[1 - side];
      select.replaceChildren(new Option(current ? "移除选择" : "选择记录", ""));
      if (current && !visible.includes(current)) {
        select.append(new Option(formLabel(current) + "（筛选外）", current.id));
      }
      for (const row of visible) {
        if (row !== other) select.append(new Option(formLabel(row), row.id));
      }
      select.value = current?.id ?? "";
    }
  }

  function render() {
    const [left, right] = chosen;
    const names = chosen.flatMap(row => row ? [formLabel(row)] : []);
    summary.replaceChildren(element("span", undefined, "抗性对照"));
    if (names.length) summary.append(element("small", undefined, names.join("  /  ")));
    if (left && right) {
      content.replaceChildren(comparison(left, right));
    } else {
      const note = invalid ? "无法确认原对照的记录，请重新选择。" : "可从下方列表加入两条不同记录，包括同一敌人的不同形态。";
      content.replaceChildren(element("p", "boss-resistances__note", note));
    }
  }
  render();

  function choose(side: number, row?: BossForm, fromRow?: BossForm) {
    if (row && (chosen.includes(row) || !visible.includes(row))) return;
    const originalTop = fromRow && cells.get(fromRow)?.getBoundingClientRect().top;
    invalid = false;
    chosen[side] = row;
    refreshChoices();
    for (const [item, host] of cells) updateCell(host, item);
    render();
    if (fromRow && chosen[0] && chosen[1]) {
      returnRow = fromRow;
      panel.open = true;
      summary.focus({ preventScroll: true });
      panel.scrollIntoView?.({ block: "start" });
    } else if (fromRow) {
      const cell = cells.get(fromRow);
      cell?.querySelector<HTMLElement>("button, select")?.focus({ preventScroll: true });
      if (cell && originalTop != null) window.scrollBy({ top: cell.getBoundingClientRect().top - originalTop, behavior: "instant" });
    }
    remember();
  }

  function updateCell(host: HTMLElement, row: BossForm) {
    const index = chosen.indexOf(row);
    const label = formLabel(row);
    host.closest("tr")?.classList.toggle("boss-matchup__chosen", index >= 0);
    if (index === -1 && chosen[0] && chosen[1]) {
      const replace = element("select", "boss-matchup__replace");
      replace.setAttribute("aria-label", label + " · 替换对照");
      const prompt = new Option("替换", "", true, true);
      prompt.disabled = true;
      replace.append(prompt);
      for (const i of sides) replace.append(new Option(labels[i] + " · " + formLabel(chosen[i]!), String(i)));
      replace.onchange = () => {
        if (replace.value === "0" || replace.value === "1") choose(Number(replace.value), row, row);
      };
      host.replaceChildren(replace);
      return;
    }
    const add = index < 0;
    const pick = button(add ? "＋ 加入" : labels[index] + " ×", () =>
      choose(add ? (chosen[0] ? 1 : 0) : index, add ? row : undefined, row), "text-link boss-matchup__pick");
    pick.setAttribute("aria-label", (add ? "加入对照" : "移除" + labels[index]) + " · " + label);
    pick.setAttribute("aria-pressed", String(!add));
    host.replaceChildren(pick);
  }

  panel.ontoggle = () => {
    if (!panel.open && returnRow) {
      const control = cells.get(returnRow)?.querySelector<HTMLElement>("button, select");
      returnRow = undefined;
      control?.focus({ preventScroll: true });
      control?.scrollIntoView?.({ block: "nearest" });
    }
    remember();
  };
  function filter(matches: BossForm[]) {
    visible = matches;
    cells.clear();
    refreshChoices();
  }
  function attach(host: HTMLElement, row: BossForm) {
    cells.set(row, host);
    updateCell(host, row);
  }
  function save(params: URLSearchParams) {
    if (!chosen[0] && !chosen[1]) return;
    if (chosen[0]) saveForm(params, build, "boss1", chosen[0]);
    if (chosen[1]) saveForm(params, build, "boss2", chosen[1]);
    if (!panel.open) params.set("matchup", "closed");
  }
  return { panel, save, filter, attach };
}
