import type { ApiClient } from "../api/client";
import { attributes, guardFields, matrixFields, type Measure, type WeaponMatrix } from "../api/weapon-matrix";
import type { PanelHistory } from "../entry-reading";
import type { DetailStat } from "../api/types";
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

function matchesStat(data: WeaponMatrix, current: Coordinate, stat: DetailStat) {
  if (stat.game_version !== data.game_version || stat.context !== data.context) return false;
  const match = data.rows.find(row => row.affinity === current.affinity && row.upgrade_level === current.level);
  if (data.equipment_type === "shield") {
    if (stat.affinity !== current.affinity || stat.upgrade_level !== current.level) return false;
    if (match?.applicability !== "recorded") return true;
    const agrees = (value?: number | null, article?: number | null) =>
      value == null || (typeof article === "number" && Math.abs(article - value) <= 1e-7);
    return agrees(match.guard_boost, stat.guard_boost)
      && guardFields.every(key => agrees(match.guard_absorption?.[key], stat.guard_absorption?.[key]));
  }
  if (!match || match.applicability !== "recorded") return true;
  for (const metric of ["attack_power", "scaling_coefficients", "status_buildup", "requirements"] as const) {
    const source = stat[metric];
    if (!source || Array.isArray(source)) continue;
    for (const [field, value] of Object.entries(match[metric])) {
      if (value !== null && typeof source[field] === "number" && Math.abs(source[field] - value) > 1e-7) return false;
    }
  }
  return true;
}

export function mountWeaponMatrix(section: HTMLElement, options: MatrixOptions) {
  const { signal, id, build, version, api, shield } = options;
  const dataset = api.datasetId;
  const panel = element("details", undefined, "weapon-matrix");
  const summary = element("summary", shield
    ? t("盾牌防御参数 · 质变与强化", "Shield guard stats · Affinities and upgrades")
    : t("质变与强化数据", "Affinity and upgrade data"));
  const body = element("div", undefined, "weapon-matrix__body");
  const status = element("p", undefined, "weapon-matrix__status");
  status.setAttribute("role", "status");
  panel.append(summary, status, body);
  const stats = section.querySelector(":scope > .mechanic-list, :scope > .mechanic-card");
  section.insertBefore(panel, stats);
  let current = options.initial;
  let stat = options.initialStat;
  let data: WeaponMatrix | undefined;
  let loading = false;
  const view: MatrixView = { axis: "affinity", metric: "attack_power", attribute: "strength" };
  const prior = options.views?.read("matrix");
  const save = () => options.views?.write("matrix", { ...view, open: panel.open });

  function paint() {
    if (!data || signal.aborted || api.datasetId !== dataset) return;
    const scroll = body.querySelector<HTMLElement>(".matrix-scroll");
    const offset = scroll ? { left: scroll.scrollLeft, top: scroll.scrollTop } : undefined;
    const focus = document.activeElement;
    const controlKey = focus instanceof HTMLElement && body.contains(focus) ? focus.dataset.key : undefined;
    const controlClass = focus?.classList.contains("matrix-pin") ? ".matrix-pin" : ".matrix-select";
    const sameAxis = view.axis === body.dataset.axis;
    body.dataset.axis = view.axis;
    body.replaceChildren();
    if (!matchesStat(data, current, stat)) {
      status.textContent = t("配置与正文不一致，已停止对照。", "These values do not match the article. Comparison paused.");
      return;
    }
    status.textContent = "";
    const cells = matrixCells(data, current, view);
    if (view.pinned && !cells.some(cell => cell.key === view.pinned && cell.row?.applicability === "recorded")) {
      view.pinned = undefined;
    }
    save();
    const header = element("div", undefined, "matrix-heading");
    const label = element("strong", `${options.title} · ${localizeAffinity(current.affinity)} +${current.level}`);
    label.setAttribute("aria-live", "polite");
    header.append(label);
    if (options.compare && cells.some(cell => cell.affinity === current.affinity && cell.level === current.level
      && cell.row?.applicability === "recorded")) header.append(options.compare());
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
      const button = element("button", title, "button button--quiet");
      button.type = "button";
      button.dataset.axis = axis;
      button.setAttribute("aria-pressed", String(view.axis === axis));
      button.onclick = () => {
        if (axis === view.axis) return;
        view.axis = axis;
        view.pinned = undefined;
        paint();
        body.querySelector<HTMLButtonElement>(".matrix-views [aria-pressed=true]")?.focus({ preventScroll: true });
      };
      switcher.append(button);
    }
    if (switcher.childElementCount > 1) controls.append(switcher);
    if (!shield) {
      const metric = element("select");
      if (view.axis === "growth") {
        metric.setAttribute("aria-label", t("补正属性", "Scaling attribute"));
        for (const field of attributes) metric.append(new Option(fieldName(field), field));
        metric.value = view.attribute;
      } else {
        metric.setAttribute("aria-label", t("数值类别", "Measures"));
        const groups: [Measure, string][] = [
          ["attack_power", t("基础攻击力", "Base attack")], ["scaling_coefficients", t("属性补正", "Scaling")],
          ["requirements", t("能力需求", "Requirements")], ["status_buildup", t("异常积累", "Status buildup")],
        ];
        for (const [key, title] of groups) metric.append(new Option(title, key));
        metric.value = view.metric;
      }
      metric.onchange = () => {
        if (view.axis === "growth") view.attribute = metric.value as MatrixView["attribute"];
        else view.metric = metric.value as Measure;
        paint();
        body.querySelector("select")?.focus({ preventScroll: true });
      };
      controls.append(metric);
    }
    body.append(header);
    if (controls.childElementCount) body.append(controls);
    if (view.axis === "growth") body.append(growthChart(cells, view.attribute, current.level));
    const next = matrixTable({
      current, view, cells, shield, choose: options.select, pin(key) {
        view.pinned = view.pinned === key ? undefined : key;
        paint();
      },
    });
    body.append(next);
    if (sameAxis && offset) {
      next.scrollLeft = offset.left;
      next.scrollTop = offset.top;
    }
    const selected = next.querySelector<HTMLElement>(".matrix-selected");
    if (selected && !controlKey) {
      const top = selected.getBoundingClientRect().top - next.getBoundingClientRect().top;
      const headerHeight = next.querySelector("thead")?.clientHeight ?? 0;
      if (top < headerHeight || top + selected.offsetHeight > next.clientHeight) {
        next.scrollTop += top - (next.clientHeight - selected.offsetHeight) / 2;
      }
    }
    if (controlKey && sameAxis) {
      [...next.querySelectorAll<HTMLButtonElement>(controlClass)]
        .find(item => item.dataset.key === controlKey)?.focus({ preventScroll: true });
    }
    const note = element("p", [
      data.game_version, t("通用参数", "Shared stats"),
      data.availability === "partial" && t("仅部分数据", "Partial data"),
      t("已收录组合的实机可用性待核实。", "In-game availability of recorded combinations is unverified."),
    ].filter(Boolean).join(" · "), "matrix-note");
    const help = element("p", undefined, "matrix-note");
    if (shield) {
      help.textContent = t("减伤参数可超过 100%，实战减伤尚未核实。",
        "Guard parameters can exceed 100%. Actual damage reduction is unverified.");
    } else if (view.axis === "growth" || view.metric === "scaling_coefficients") {
      help.textContent = t("字母表示游戏档位，数字为原始系数。档位为「-」时系数仍可能大于零。",
        "Letters indicate scaling grades. A dash can still have a positive coefficient.");
    } else if (view.metric === "attack_power") {
      help.textContent = t("各伤害类型的基础攻击力，未计入角色属性加成。", "Base attack by damage type, before character bonuses.");
    }
    if (help.textContent) body.append(help);
    body.append(note);
  }

  async function load() {
    if (loading || signal.aborted || data) return;
    loading = true;
    status.textContent = t("正在读取强化数据…", "Loading upgrades…");
    try {
      const result = await api.weaponMatrix(id, build, version, signal);
      if (signal.aborted || api.datasetId !== dataset) return;
      if (!result.rows.length || (result.equipment_type ?? "weapon") !== (shield ? "shield" : "weapon")) {
        status.textContent = t("当前版本暂无可核对的配置。", "No verified data for this edition.");
        return;
      }
      data = result;
      view.axis = data.affinities.length > 1 ? "affinity" : "level";
      if (!shield) view.attribute = initialAttribute(data, current);
      if (prior) {
        if (prior.axis === "level" || (!shield && prior.axis === "growth" && data.upgrade_levels.length > 1)
          || (prior.axis === "affinity" && data.affinities.length > 1)) view.axis = prior.axis;
        if (attributes.includes(prior.attribute)) view.attribute = prior.attribute;
        if (Object.hasOwn(matrixFields, prior.metric)) view.metric = prior.metric;
        if (view.axis === prior.axis && typeof prior.pinned === "string") view.pinned = prior.pinned;
      }
      summary.textContent = data.affinities.length > 1
        ? t(`质变矩阵与强化表 · ${data.affinities.length} 种质变`, `Affinities and upgrades · ${data.affinities.length} affinities`)
        : t(`强化表 · ${data.upgrade_levels.length} 档`, `Upgrades · ${data.upgrade_levels.length} levels`);
      paint();
    } catch {
      if (signal.aborted) return;
      data = undefined;
      const retry = element("button", t("重试", "Retry"), "button button--quiet");
      retry.type = "button";
      retry.onclick = () => void load();
      status.replaceChildren(t("强化表读取失败。", "Could not load upgrade data. "), retry);
    } finally { loading = false; }
  }
  panel.addEventListener("toggle", () => {
    if (panel.open) void load();
    if (data || !panel.open) save();
  }, { signal });
  if (prior?.open === true) panel.open = true;
  return {
    update(next: Coordinate, nextStat: DetailStat) {
      current = next;
      stat = nextStat;
      if (data) paint();
    },
  };
}
