import { button, element, textLink } from "../dom";
import { AFFINITY_LABELS_ZH, localizeAffinity } from "../i18n";
import { entryHash } from "../router";
import { enchantmentGroup } from "../api/enchantment-medium";
import type { Config } from "./mechanic-configuration";
import { attributes } from "../api/weapon-matrix";
import type { PlayerStats } from "../player-stats";
import { fieldName } from "./matrix-table";

export interface WorkshopPlan extends Config {
  ash: string;
  coating: string;
}

function valid(plan: WorkshopPlan) {
  return typeof plan.affinity === "string" && Object.hasOwn(AFFINITY_LABELS_ZH, plan.affinity)
    && Number.isSafeInteger(plan.level) && plan.level >= 0 && plan.level <= 25
    && typeof plan.ash === "string" && (!plan.ash || /^er:gem:[1-9]\d{0,9}$/.test(plan.ash))
    && typeof plan.coating === "string" && (!plan.coating || !!enchantmentGroup(plan.coating));
}

export function requestedPlan(params: URLSearchParams | undefined, build: string, config: Config) {
  if (!params || !build || params.get("setup") !== build || params.get("affinity") !== config.affinity
    || params.get("upgrade") !== String(config.level)
    || ["setup", "ash", "coating", "affinity", "upgrade"].some(key => params.getAll(key).length > 1)) return;
  const plan = { ...config, ash: params.get("ash") ?? "", coating: params.get("coating") ?? "" };
  return valid(plan) ? plan : undefined;
}

export function planQuery(plan: WorkshopPlan, build: string) {
  const query = new URLSearchParams({ affinity: plan.affinity, upgrade: String(plan.level), setup: build });
  if (plan.ash) query.set("ash", plan.ash);
  if (plan.coating) query.set("coating", plan.coating);
  return query;
}

export interface SavedPlan extends WorkshopPlan { title: string; points?: PlayerStats }

interface LocalPlanOptions {
  points: () => PlayerStats | null | undefined;
  apply: (plan: SavedPlan) => void;
  tryOn?: (plan: WorkshopPlan, points?: PlayerStats) => void;
}

function validPoints(value: unknown): value is PlayerStats {
  if (!value || typeof value !== "object" || Array.isArray(value) || !Object.keys(value).length) return false;
  return Object.entries(value).every(([name, amount]) => attributes.some(key => key === name)
    && Number.isInteger(amount) && amount >= 1 && amount <= 99);
}

export const planProfile = (points?: PlayerStats) => attributes.filter(key => points?.[key] !== undefined)
  .map(key => fieldName(key) + " " + points![key]).join(" · ");

export const workshopPrefix = (build: string) => "elden-rag:workshop:v1:" + build + ":";

export function savedPlans(build: string, id: string): SavedPlan[] {
  const value = JSON.parse(localStorage.getItem(workshopPrefix(build) + id) ?? "[]");
  return Array.isArray(value) ? value.filter(item => item?.id === id && typeof item.title === "string" && valid(item)
    && (item.points === undefined || validPoints(item.points))) : [];
}

export function workshopPlans(panel: HTMLElement, id: string, build: string, read: () => WorkshopPlan | undefined,
  local?: LocalPlanOptions) {
  const key = workshopPrefix(build) + id;
  const box = element("details", "workshop-extra workshop-plans");
  const rows = element("div");
  const note = element("small", "muted");
  note.role = "status";
  const link = (plan: WorkshopPlan) => entryHash(id) + "?" + planQuery(plan, build) + "&anchor=section-weapon";
  const same = (left: SavedPlan, right: SavedPlan) =>
    link(left) === link(right) && attributes.every(key => left.points?.[key] === right.points?.[key]);
  const load = () => savedPlans(build, id);
  function write(plans: SavedPlan[]) {
    if (plans.length) localStorage.setItem(key, JSON.stringify(plans));
    else localStorage.removeItem(key);
    draw();
  }
  function draw() {
    rows.replaceChildren();
    for (const item of load()) {
      const line = element("div");
      const remove = button("删除", () => {
        try {
          write(load().filter(row => !same(row, item)));
          note.textContent = "已删除";
          save.focus({ preventScroll: true });
        } catch { note.textContent = "未能删除"; }
      }, "text-link");
      const stats = planProfile(item.points);
      remove.setAttribute("aria-label", ["删除", item.title, stats].join(" "));
      const open = local ? button(item.title, () => { note.textContent = ""; local.apply(item); }, "text-link")
        : textLink(link(item), item.title);
      if (stats) open.append(element("small", "muted", stats));
      line.append(open);
      if (local?.tryOn) {
        const tryOn = button("试装", () => local.tryOn?.(item, item.points), "text-link");
        tryOn.setAttribute("aria-label", "在配装中试用" + item.title);
        line.append(tryOn);
      }
      line.append(remove);
      rows.append(line);
    }
  }
  const save = button(local ? "保存配置与已填属性" : "存下当前配置", () => {
    const current = read();
    if (!current || !valid(current) || panel.closest('[aria-busy="true"]')) {
      note.textContent = "当前配置尚未就绪";
      return;
    }
    const points = local?.points();
    if (local && points === undefined) {
      note.textContent = "请先修正属性点数";
      return;
    }
    const title = [localizeAffinity(current.affinity) + " +" + current.level,
      panel.querySelector(".workshop-ash")?.textContent, panel.querySelector(".workshop-coating")?.textContent]
      .filter(Boolean).join(" · ");
    try {
      const plan = { ...current, title, points: points ?? undefined };
      const others = load().filter(row => !same(row, plan));
      write([plan, ...others]);
      note.textContent = "已保存到本机";
    } catch { note.textContent = "未能保存到本机"; }
  }, "text-link");
  box.append(element("summary", "", "试配方案"));
  if (local?.tryOn) box.append(button("试装当前配置", () => {
    const plan = read();
    if (!plan || !valid(plan) || panel.closest('[aria-busy="true"]')) {
      note.textContent = "当前配置尚未就绪";
      return;
    }
    const points = local.points();
    if (points === undefined) {
      note.textContent = "请先修正属性点数";
      return;
    }
    local.tryOn?.(plan, points ?? undefined);
  }, "text-link"));
  box.append(save, note, rows);
  const ready = (plan?: WorkshopPlan) => {
    for (const action of box.querySelectorAll<HTMLButtonElement>(":scope > button")) {
      action.disabled = !plan || !valid(plan);
    }
    if (note.textContent === "当前配置尚未就绪" || note.textContent === "已保存到本机") note.textContent = "";
  };
  ready(read());
  box.ontoggle = () => {
    note.textContent = "";
    if (box.open) {
      try { draw(); } catch { note.textContent = "无法读取本机方案"; }
    }
  };
  (panel.querySelector(".workshop-attributes") ?? panel.querySelector(".stat-toolbar"))!.after(box);
  return ready;
}
