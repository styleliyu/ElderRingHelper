import type { EntryDetailResponse } from "./api/types";
import { affinityName, compareGroupForType, comparisonDatasetName, node, type CompareDatasetChoice } from "./compare-fields";
import {
  PLAN_NAME_LIMIT, PLAN_PREFIX, planKey, planStatus, readComparisonPlans, readPlanDetails,
  removeComparisonPlan, writeComparisonPlan, type ComparisonPlan, type PlanCandidate,
} from "./compare-plans";
import type { CompareSlot } from "./compare-state";
import { datasetReferenceLabel } from "./dataset-selection";
import { t } from "./i18n";
import { readableEntryText } from "./saved-label";

interface PlanOptions {
  registry: ReadonlyMap<string, CompareDatasetChoice>;
  describe: () => PlanCandidate;
  read: (slot: CompareSlot, signal: AbortSignal) => Promise<EntryDetailResponse>;
  apply: (plan: ComparisonPlan, details: [EntryDetailResponse, EntryDetailResponse]) => void;
}

let sequence = 0;

function button(action: string, label: string, click: () => void) {
  const item = node("button", "button button--quiet", label);
  item.type = "button";
  item.dataset.action = action;
  item.onclick = click;
  return item;
}

function nameInput() {
  const name = node("input", "compare-plan-name");
  name.maxLength = PLAN_NAME_LIMIT;
  name.autocomplete = "off";
  name.setAttribute("aria-label", t("方案名称", "Plan name"));
  return name;
}

export function comparisonPlanPanel(options: PlanOptions) {
  const panel = node("section", "compare-plans");
  panel.hidden = true;
  panel.id = "comparison-plans-" + ++sequence;
  panel.setAttribute("aria-label", t("本机对比方案", "Local comparison plans"));
  const toggle = button("comparison-plans", t("本机方案", "Local plans"), () => open(Boolean(panel.hidden)));
  toggle.setAttribute("aria-controls", panel.id);
  toggle.setAttribute("aria-expanded", "false");
  const help = node("p", "muted", t("仅保存在此浏览器。打开时读取当前版本的资料。",
    "Saved in this browser only. Plans open with the current dataset versions."));
  const warning = node("p", "compare-plan-warning");
  const status = node("p", "compare-plan-status");
  status.setAttribute("role", "status");
  const create = node("form", "compare-plan-form");
  const name = nameInput();
  const submit = node("button", "button button--secondary", t("保存当前方案", "Save current plan"));
  submit.type = "submit";
  submit.dataset.action = "save-comparison";
  create.append(name, submit);
  const hint = node("p", "muted compare-plan-hint");
  const list = node("ul", "compare-plan-list");
  panel.append(help, warning, create, hint, status, list);

  let state = readComparisonPlans();
  let pending: AbortController | undefined;
  let editing: string | undefined;
  let currentKey: string | undefined;

  function announce(message = "", error = false) {
    status.textContent = message;
    status.classList.toggle("compare-plan-warning", error);
  }

  function cancel() {
    if (!pending) return;
    pending.abort();
    pending = undefined;
    list.removeAttribute("aria-busy");
    announce();
  }

  function open(show: boolean) {
    cancel();
    toggle.setAttribute("aria-expanded", String(show));
    panel.hidden = !show;
    if (show) {
      announce();
      refresh();
    } else {
      toggle.focus({ preventScroll: true });
    }
  }

  function nameTaken(value: string, except = "") {
    const normalized = value.toLowerCase();
    return [...state.plans].some(([key, plan]) => key !== except && plan.name.toLowerCase() === normalized);
  }

  function defaultName(value: string) {
    if (!nameTaken(value)) return value;
    for (let i = 2; ; i++) {
      const suffix = " (" + i + ")";
      const candidate = value.slice(0, PLAN_NAME_LIMIT - suffix.length) + suffix;
      if (!nameTaken(candidate)) return candidate;
    }
  }

  function describe() {
    if (panel.hidden) return;
    const candidate = options.describe();
    const key = candidate.plan && planKey(candidate.plan);
    const stored = key ? state.plans.get(key) : undefined;
    const updated = stored && candidate.plan && JSON.stringify(stored.sources) !== JSON.stringify(candidate.plan.sources);
    if (key !== currentKey) {
      name.value = stored?.name ?? (candidate.plan ? defaultName(candidate.plan.name) : "");
      currentKey = key;
    }
    create.hidden = !candidate.plan || state.blocked || Boolean(stored && !updated);
    submit.textContent = updated ? t("更新方案版本", "Update plan version") : t("保存当前方案", "Save current plan");
    hint.textContent = candidate.issue || (stored && !updated ? t("此配置已保存为「" + stored.name + "」。",
      'Already saved as “' + stored.name + '”.') : "");
  }

  function save(plan: ComparisonPlan, title: string, previous?: ComparisonPlan): boolean {
    const value = title.trim();
    if (!value) { announce(t("请输入方案名称。", "Enter a plan name."), true); return false; }
    if (nameTaken(value, previous && planKey(previous))) {
      announce(t("已有同名方案，请换一个名称。", "This name is in use. Choose another."), true);
      return false;
    }
    const error = writeComparisonPlan({ ...plan, name: value }, previous);
    if (error) { announce(error, true); return false; }
    refresh();
    announce(t("已保存 · ", "Saved · ") + value);
    return true;
  }

  create.onsubmit = event => {
    event.preventDefault();
    if (create.hidden) return;
    const candidate = options.describe();
    if (!candidate.plan) { describe(); return; }
    const existing = state.plans.get(planKey(candidate.plan));
    if (save(candidate.plan, name.value, existing)) toggle.focus({ preventScroll: true });
  };

  async function restore(plan: ComparisonPlan): Promise<void> {
    cancel();
    const request = new AbortController();
    pending = request;
    list.setAttribute("aria-busy", "true");
    announce(t("正在核对方案…", "Checking saved entries…"));
    const result = await readPlanDetails(plan, options.registry, slot => options.read(slot, request.signal));
    if (request.signal.aborted) return;
    pending = undefined;
    list.removeAttribute("aria-busy");
    if ("issue" in result) {
      request.abort();
      announce(result.issue + t(" 当前对比未改变。", " Your current comparison is unchanged."), true);
      return;
    }
    options.apply(result.plan, result.details);
    const lostSetup = plan.slots.some((slot, side) => slot.setup && !result.plan.slots[side]?.setup);
    announce(lostSetup
      ? t("已按当前资料载入。未能核实的工坊设置已移除。",
        "Loaded current data. Workshop settings that could not be verified were removed.")
      : result.changed
      ? t("资料版本已变化，显示的是当前数据。", "The data changed. Showing the current version.")
      : t("已载入 · ", "Loaded · ") + plan.name);
  }

  function edit(row: HTMLLIElement, plan: ComparisonPlan, deleting: boolean) {
    cancel();
    announce();
    if (editing) {
      const prior = [...list.children].find(item => (item as HTMLElement).dataset.key === editing);
      const original = state.plans.get(editing);
      if (original) prior?.replaceWith(planRow(original));
    }
    editing = planKey(plan);
    const form = node("form", "compare-plan-form");
    const field = nameInput();
    field.value = plan.name;
    if (deleting) form.append(node("span", undefined, t("删除「" + plan.name + "」？", 'Delete “' + plan.name + '”?')));
    else form.append(field);
    const confirm = node("button", "button button--secondary", deleting ? t("确认删除", "Delete plan") : t("确认", "Confirm"));
    confirm.type = "submit";
    confirm.dataset.action = deleting ? "confirm-delete" : "confirm-rename";
    const dismiss = () => {
      editing = undefined;
      const replacement = planRow(plan);
      row.replaceWith(replacement);
      replacement.querySelector<HTMLButtonElement>('[data-action="' + (deleting ? "delete-plan" : "rename-plan") + '"]')?.focus();
      announce();
    };
    const cancelEdit = button("cancel-edit", t("取消", "Cancel"), dismiss);
    form.append(confirm, cancelEdit);
    form.onsubmit = event => {
      event.preventDefault();
      if (deleting) {
        const error = removeComparisonPlan(plan);
        if (error) { announce(error, true); return; }
        refresh();
        announce(t("已删除 · ", "Deleted · ") + plan.name);
      } else if (!save(plan, field.value, plan)) return;
      toggle.focus({ preventScroll: true });
    };
    form.onkeydown = event => {
      if (event.key !== "Escape" || event.isComposing) return;
      event.preventDefault();
      event.stopPropagation();
      dismiss();
    };
    row.replaceChildren(form);
    if (deleting) cancelEdit.focus();
    else { field.focus(); field.select(); }
  }

  function planRow(plan: ComparisonPlan) {
    const row = node("li", "compare-plan-row");
    row.dataset.key = planKey(plan);
    const state = planStatus(plan, options.registry);
    const info = node("div", "compare-plan-info");
    info.append(node("strong", undefined, plan.name));
    const labels = plan.slots.map((slot, i) => {
      const choice = options.registry.get(slot.dataset);
      const group = compareGroupForType(slot.type);
      const guide = plan.sources[i]!.guide;
      return [
        choice ? comparisonDatasetName(choice) : datasetReferenceLabel(slot.dataset, i + 1),
        slot.label && !plan.name.includes(slot.label) ? readableEntryText(slot.label, slot.id) : "",
        slot.upgrade != null ? "+" + slot.upgrade : "",
        slot.affinity ? affinityName(slot.affinity) : "",
        slot.setup?.ash ? t("战灰", "Ash of War") : "",
        slot.setup?.coating ? t("附魔", "Enchantment") : "",
        !guide && group === "enemy" ? t("形态 ", "Variant ") + ((slot.phase ?? 0) + 1) : "",
        !guide && group === "weapon" ? (slot.context === "shared" ? t("通用", "Shared") : slot.context === "pvp" ? "PvP" : "PvE") : "",
        guide ? t("图鉴", "Curated") : "",
      ].filter(Boolean).join(" · ");
    });
    info.append(node("small", "muted", labels.join(" ⇄ ")));
    if (state.issue || state.changed) {
      info.append(node("small", "compare-plan-warning", state.issue || t("资料库版本已变化", "Dataset version changed")));
    }
    const actions = node("div", "compare-plan-actions");
    const load = button("load-plan", state.changed ? t("按当前版本载入", "Load current version") : t("载入", "Load"),
      () => void restore(plan));
    load.disabled = Boolean(state.issue);
    const rename = button("rename-plan", t("改名", "Rename"), () => edit(row, plan, false));
    const remove = button("delete-plan", t("删除", "Delete"), () => edit(row, plan, true));
    for (const action of [load, rename, remove]) action.setAttribute("aria-label", action.textContent + " · " + plan.name);
    actions.append(load, rename, remove);
    row.append(info, actions);
    return row;
  }

  function refresh() {
    cancel();
    editing = undefined;
    currentKey = undefined;
    state = readComparisonPlans();
    if (panel.hidden) return;
    warning.textContent = state.blocked
      ? t("无法读取本机存储。请检查浏览器权限，或复制对比链接。", "Browser storage is blocked. Check permissions or copy the comparison link.")
      : state.invalid
        ? t("已跳过 " + state.invalid + " 条无效记录，原记录未覆盖。", "Skipped " + state.invalid + " invalid records without overwriting them.")
        : "";
    describe();
    list.replaceChildren(...[...state.plans.values()].map(planRow));
  }

  const storageChanged = (event: StorageEvent) => {
    if (event.key === null || event.key.startsWith(PLAN_PREFIX)) refresh();
  };
  panel.onkeydown = event => {
    if (event.key === "Escape" && !event.isComposing) {
      event.preventDefault();
      open(false);
    }
  };
  window.addEventListener("storage", storageChanged);
  return {
    toggle, panel, describe,
    changing: () => { cancel(); announce(); },
    dispose: () => { cancel(); window.removeEventListener("storage", storageChanged); },
  };
}
