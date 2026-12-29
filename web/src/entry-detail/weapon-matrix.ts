import type { ApiClient } from "../api/client";
import { attributes, guardFields, matrixFields, type MatrixRow, type Measure, type WeaponMatrix } from "../api/weapon-matrix";
import type { PanelHistory } from "../entry-reading";
import type { DetailStat } from "../api/types";
import { button } from "../dom";
import { localizeAffinity, t } from "../i18n";
import {
  element, fieldName, growthChart, initialAttribute, matrixCells, matrixTable,
  type Coordinate, type MatrixCell, type MatrixView,
} from "./matrix-table";
import "./weapon-matrix.css";

interface MatrixOptions {
  api: ApiClient;
  id: string;
  build: string;
  version: string;
  title: string;
  initial: Coordinate;
  initialStat: DetailStat;
  shield?: boolean;
  signal: AbortSignal;
  select: (cell: MatrixCell) => void;
  compare?: () => HTMLElement;
  views?: PanelHistory;
}

function matchesStat(data: WeaponMatrix, current: Coordinate, stat: DetailStat, match?: MatrixRow) {
  if (stat.game_version !== data.game_version || stat.context !== data.context) return false;
  if ((stat.affinity != null && stat.affinity !== current.affinity)
    || (stat.upgrade_level != null && stat.upgrade_level !== current.level)) return false;
  if (data.equipment_type === "shield") {
    if (stat.affinity !== current.affinity || stat.upgrade_level !== current.level) return false;
    if (!match) return true;
    const agrees = (value?: number | null, article?: number | null) =>
      value == null || (typeof article === "number" && Math.abs(article - value) <= 1e-7);
    return agrees(match.guard_boost, stat.guard_boost)
      && guardFields.every(key => agrees(match.guard_absorption?.[key], stat.guard_absorption?.[key]));
  }
  if (!match) return true;
  for (const metric of Object.keys(matrixFields) as Measure[]) {
    const source = stat[metric];
    if (!source || Array.isArray(source)) continue;
    for (const [field, value] of Object.entries(match[metric])) {
      if (value !== null && typeof source[field] === "number" && Math.abs(source[field] - value) > 1e-7) return false;
    }
  }
  return true;
}

export function mountWeaponMatrix(section: HTMLElement, options: MatrixOptions) {
  const { signal, api, shield, views } = options;
  const dataset = api.datasetId;
  const active = () => !signal.aborted && api.datasetId === dataset;
  const panel = element("details", undefined, "weapon-matrix");
  const summary = element("summary", shield
    ? t("盾牌防御参数 · 质变与强化", "Shield guard stats · Affinities and upgrades")
    : t("质变与强化数据", "Affinities and upgrades"));
  const body = element("div", undefined, "weapon-matrix__body");
  const status = element("p", undefined, "weapon-matrix__status");
  status.setAttribute("role", "status");
  panel.append(summary, status, body);
  section.append(panel);
  let current = options.initial;
  let previousKey: string | undefined;
  let stat = options.initialStat;
  let data: WeaponMatrix | undefined;
  let loading = false;
  const view: MatrixView = { axis: "affinity", metric: "attack_power", attribute: "strength" };
  let prior = views?.read("matrix");
  let frame: HTMLElement | undefined;
  let fact: MatrixRow["fact_id"] | undefined;
  const extent = (node: HTMLElement) => node.scrollHeight - node.clientHeight || 1;
  const save = () => {
    if (!views || !active() || !panel.isConnected) return;
    if (panel.open && frame) view.position = fact ? [fact, frame.scrollTop / extent(frame), frame.scrollLeft] : undefined;
    views.write("matrix", { ...view, open: panel.open });
  };

  const header = element("div", undefined, "matrix-heading");
  const label = element("strong");
  label.setAttribute("aria-live", "polite");
  header.append(label);
  const focus = (node?: HTMLElement | null) => node?.focus({ preventScroll: true });

  function addControls(data: WeaponMatrix) {
    const controls = element("div", undefined, "matrix-controls");
    const switcher = element("div", undefined, "matrix-views");
    switcher.setAttribute("role", "group");
    switcher.setAttribute("aria-label", t("数据视图", "Data view"));
    const views = [
      ["affinity", t("质变矩阵", "Affinities")], ["level", t("强化表", "Upgrades")], ["growth", t("补正曲线", "Scaling")],
    ] as const;
    for (const [axis, title] of views) {
      if (axis === "affinity" && data.affinities.length <= 1) continue;
      if (axis === "growth" && (shield || data.upgrade_levels.length <= 1)) continue;
      const tab = button(title, () => {
        if (axis === view.axis) return;
        view.axis = axis;
        paint();
        focus(body.querySelector(".matrix-views [aria-pressed=true]"));
      });
      tab.dataset.axis = axis;
      tab.setAttribute("aria-pressed", String(view.axis === axis));
      switcher.append(tab);
    }
    if (switcher.childElementCount > 1) controls.append(switcher);
    if (!shield) {
      const metric = element("select");
      const growth = view.axis === "growth";
      metric.setAttribute("aria-label", growth ? t("补正属性", "Scaling attribute") : t("数值类别", "Measures"));
      const groups: [MatrixView["attribute"] | Measure, string][] = growth ? attributes.map(key => [key, fieldName(key)]) : [
        ["attack_power", t("基础攻击力", "Base attack")], ["scaling_coefficients", t("属性补正", "Scaling")],
        ["requirements", t("能力需求", "Requirements")], ["status_buildup", t("异常积累", "Status buildup")],
      ];
      for (const [key, title] of groups) metric.append(new Option(title, key));
      if (view.axis === "affinity") {
        const targets = element("optgroup");
        targets.label = t("单项对照 · 查看已知最高值", "Compare affinities by stat");
        for (const [key, title] of groups) {
          if (key === "requirements") continue;
          for (const field of matrixFields[key as Measure]) {
            targets.append(new Option(fieldName(field) + " · " + title, key + "." + field));
          }
        }
        metric.append(targets);
      }
      metric.value = growth ? view.attribute : view.axis === "affinity" && view.target
        ? view.metric + "." + view.target : view.metric;
      metric.onchange = () => {
        if (growth) view.attribute = metric.value as MatrixView["attribute"];
        else {
          const [group, field] = metric.value.split(".");
          view.metric = group as Measure;
          view.target = field;
          if (field && frame) frame.scrollTop = frame.scrollLeft = 0;
        }
        paint();
      };
      controls.append(metric);
    }
    if (controls.childElementCount) body.append(controls);
  }

  function paint(pinKey?: string) {
    if (!data || !active()) return;
    const cells = matrixCells(data, current, view);
    const recorded = (key: string) => cells.find(cell => cell.key === key && cell.row?.applicability === "recorded")?.row;
    const key = view.axis === "affinity" ? current.affinity : String(current.level);
    const match = recorded(key);
    if (!matchesStat(data, current, stat, match)) {
      previousKey = undefined;
      frame = undefined;
      body.replaceChildren();
      label.nextSibling?.remove();
      status.textContent = t("配置与正文不一致，已停止对照。", "Stats differ from the article. Comparison paused.");
      return;
    }
    status.textContent = "";
    // Both level views use upgrade keys. Affinity keys form a separate set.
    if (view.pinned && !recorded(view.pinned)) view.pinned = undefined;
    fact = match?.fact_id;
    const position = prior?.axis === view.axis && fact && prior.position?.[0] === fact
      && Number.isFinite(prior.position[1]) && Number.isFinite(prior.position[2]) ? prior.position : undefined;
    prior = undefined;
    const sameAxis = view.axis === body.dataset.axis;
    const keepPosition = key === previousKey || !!position;
    previousKey = key;
    const scroll = sameAxis || keepPosition ? frame : undefined;
    const focused = document.activeElement;
    const control = pinKey ? scroll?.querySelector(`.matrix-pin[data-key="${pinKey}"]`)
      : scroll?.contains(focused) ? focused : null;
    const before = control?.getBoundingClientRect().top;
    const left = scroll?.scrollLeft ?? position?.[2] ?? 0;
    // Switching measures changes row heights when a pinned comparison adds or removes deltas.
    const range = (node: HTMLElement) => keepPosition && !pinKey ? extent(node) : 1;
    const offset = scroll ? scroll.scrollTop / range(scroll) : position?.[1] ?? 0;

    label.textContent = `${options.title} · ${localizeAffinity(current.affinity)} +${current.level}`;
    if (options.compare && match) {
      if (!label.nextSibling) header.append(options.compare());
    } else label.nextSibling?.remove();
    if (scroll && sameAxis) {
      body.querySelectorAll("figure, .matrix-scroll, .matrix-note").forEach(node => node.remove());
    } else {
      body.dataset.axis = view.axis;
      body.replaceChildren(header);
      addControls(data);
    }
    if (view.axis === "growth") body.append(growthChart(cells, view.attribute, current.level));
    const next = matrixTable({
      current, view, cells, shield, choose(cell) {
        if (active()) options.select(cell);
      }, pin(key) {
        view.pinned = view.pinned === key ? undefined : key;
        paint(key);
      },
    });
    frame = next;
    body.append(next);
    next.scrollLeft = left;
    next.scrollTop = offset * range(next);
    const action = control?.matches(".matrix-pin") ? ".matrix-pin" : ".matrix-select";
    const target = control instanceof HTMLButtonElement
      ? next.querySelector<HTMLButtonElement>(`${action}[data-key="${control.dataset.key}"]`)
      : null;
    const selected = next.querySelector<HTMLElement>(".matrix-selected");
    if (target && before !== undefined) {
      // Pinning adds a second line to earlier rows, so the old pixel offset alone can hide the control.
      next.scrollTop += target.getBoundingClientRect().top - before;
      focus(target);
    } else if (selected && !keepPosition) {
      const top = selected.getBoundingClientRect().top - next.getBoundingClientRect().top;
      const headerHeight = next.querySelector("thead")?.clientHeight ?? 0;
      if (top < headerHeight || top + selected.offsetHeight > next.clientHeight) {
        next.scrollTop += top - (next.clientHeight - selected.offsetHeight) / 2;
      }
    }
    if (control && !target) focus(next);
    const note = element("p", [
      data.game_version, t("通用参数", "Shared stats"),
      data.availability === "partial" && t("仅部分数据", "Partial data"),
      t("已收录组合的实机可用性待核实。", "In-game availability unverified."),
    ].filter(Boolean).join(" · "), "matrix-note");
    let help: string | undefined;
    if (shield) {
      help = t("减伤参数可超过 100%，实战减伤尚未核实。",
        "Guard values can exceed 100%. Actual damage reduction unverified.");
    } else if (view.axis === "growth" || view.metric === "scaling_coefficients") {
      help = t("字母为档位，数字为原始系数。「-」档也可有正系数。",
        "Letter grades and raw coefficients. A dash can have a positive coefficient.");
    } else if (view.metric === "attack_power") {
      help = t("基础攻击力不含属性加成。表中保留小数，正文的基础攻击力与武器防御强度向下取整。",
        "Base attack excludes scaling. This table keeps decimals. Articles round down base attack and weapon Guard Boost.");
    }
    if (help) body.append(element("p", help, "matrix-note"));
    body.append(note);
    save();
  }

  async function load() {
    if (loading || !active() || data) return;
    loading = true;
    status.textContent = t("正在读取强化数据…", "Loading upgrades…");
    try {
      const result = await api.weaponMatrix(options.id, options.build, options.version, signal);
      if (!active()) return;
      if (!result.rows.length || (result.equipment_type ?? "weapon") !== (shield ? "shield" : "weapon")) {
        status.textContent = t("当前版本暂无可核对的配置。", "No verified data for this edition.");
        return;
      }
      data = result;
      const count = data.affinities.length;
      const levels = data.upgrade_levels.length;
      view.axis = count > 1 ? "affinity" : "level";
      if (!shield) view.attribute = initialAttribute(data, current);
      if (prior) {
        if (prior.axis === "level" || (!shield && prior.axis === "growth" && levels > 1)) view.axis = prior.axis;
        if (attributes.includes(prior.attribute)) view.attribute = prior.attribute;
        if (Object.hasOwn(matrixFields, prior.metric)) view.metric = prior.metric;
        const target = prior.target;
        if (!shield && count > 1 && view.metric !== "requirements"
          && matrixFields[view.metric].some(field => field === target)) view.target = target;
        if (view.axis === prior.axis && typeof prior.pinned === "string") view.pinned = prior.pinned;
      }
      summary.textContent = count > 1
        ? t("质变矩阵与强化表", "Affinities and upgrades")
        : t("强化表", "Upgrades");
      paint();
    } catch {
      if (!active()) return;
      data = undefined;
      status.replaceChildren(t("强化表读取失败。", "Could not load upgrades. "), button(t("重试", "Retry"), load));
    } finally { loading = false; }
  }
  if (views) {
    body.addEventListener("scrollend", save, true);
    // Navigation can precede the last scroll event, including a click outside this panel.
    document.addEventListener("click", event => {
      if (data && panel.open && event.target instanceof Element && event.target.closest("a[href]")) save();
    }, { capture: true, signal });
  }
  panel.addEventListener("toggle", () => {
    if (panel.open) void load();
    if (data || !panel.open) save();
  }, { signal });
  if (prior?.open === true) panel.open = true;
  return {
    update(next: Coordinate, nextStat: DetailStat) {
      // Keep the original value visible after the article confirms a new affinity.
      if (view.axis === "affinity" && view.target && next.level === current.level && next.affinity !== current.affinity) {
        view.pinned ??= current.affinity;
      }
      current = next;
      stat = nextStat;
      if (data) paint();
    },
  };
}
