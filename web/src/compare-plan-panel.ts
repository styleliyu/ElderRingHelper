import type { EntryDetailResponse } from "./api/types";
import { affinityName, compareGroupForType, comparisonDatasetName, node, scopeLabel, type CompareDatasetChoice } from "./compare-fields";
import {
  PLAN_NAME_LIMIT, PLAN_PREFIX, changedPlanMessage, planKey, planStatus, readComparisonPlans, readPlanDetails,
  removeComparisonPlan, writeComparisonPlan, type ComparisonPlan, type PlanCandidate,
} from "./compare-plans";
import type { CompareSlot } from "./compare-state";
import { datasetReferenceLabel } from "./dataset-selection";
import { button as quietButton, renderNow, statusElement } from "./dom";
import { finishPicker, focusPicker } from "./entry-detail/workshop-picker";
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
  const item = quietButton(label, click);
  item.dataset.action = action;
  return item;
}

function nameInput() {
  const name = node("input", "compare-plan-name");
  name.maxLength = PLAN_NAME_LIMIT;
  name.autocomplete = "off";
  name.setAttribute("aria-label", t("方案名称", "Plan name"));
  return name;
}

function reveal(item: HTMLElement | null) {
  item?.scrollIntoView?.({ block: "nearest" });
}

export function comparisonPlanPanel(options: PlanOptions, run = renderNow) {
  const panel = node("section", "compare-plans");
  panel.hidden = true;
  panel.id = "comparison-plans-" + ++sequence;
  panel.setAttribute("aria-label", t("本机对比方案", "Local comparison plans"));
  const toggle = button("comparison-plans", t("本机方案", "Local plans"), () => open(Boolean(panel.hidden)));
  toggle.setAttribute("aria-controls", panel.id);
  toggle.setAttribute("aria-expanded", "false");
  const warning = node("p", "compare-plan-warning");
  const status = statusElement("p", "compare-plan-status");
  const create = node("form", "compare-plan-form");
  const name = nameInput();
  const submit = node("button", "button button--secondary", t("保存当前方案", "Save current plan"));
  submit.type = "submit";
  submit.dataset.action = "save-comparison";
  create.append(name, submit);
  const hint = statusElement("p", "muted compare-plan-hint");
  const list = node("ul", "compare-plan-list");
  panel.append(warning, create, hint, status, list);

  let state = readComparisonPlans();
  let pending: { request: AbortController; plan: ComparisonPlan; row: HTMLElement } | undefined;
  let editing: HTMLLIElement | undefined;
  let currentKey: string | undefined;
  let draft = false;
  name.oninput = () => { draft = true; };
  const verified = new WeakMap<ComparisonPlan, string[]>();

  function announce(message = "", error = false, row?: Element | null, immediate = true) {
    if (row) row.append(status);
    else list.before(status);
    status.textContent = message;
    status.classList.toggle("compare-plan-warning", error);
    if (error && immediate && panel.contains(document.activeElement)) reveal(status);
  }

  function cancel() {
    if (!pending) return;
    pending.request.abort();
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
      if (!create.hidden) reveal(create);
    } else toggle.focus();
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
    if (stored && candidate.plan && !updated) verified.set(stored, candidate.settings);
    if (key !== currentKey) {
      name.value = stored?.name ?? (candidate.plan ? defaultName(candidate.plan.name) : "");
      draft = false;
      currentKey = key;
    }
    create.hidden = !candidate.plan || state.blocked || Boolean(stored && !updated);
    submit.textContent = updated ? t("更新方案版本", "Update plan version") : t("保存当前方案", "Save current plan");
    hint.textContent = candidate.issue || (stored && !updated ? t("此配置已保存为「" + stored.name + "」。",
      'Already saved as “' + stored.name + '”.') : "");
  }

  function save(plan: ComparisonPlan, input: HTMLInputElement, previous?: ComparisonPlan): boolean {
    const value = input.value.trim();
    const error = !value ? t("请输入方案名称。", "Enter a plan name.")
      : nameTaken(value, previous && planKey(previous)) ? t("已有同名方案，请换一个名称。", "This name is in use. Choose another.")
      : writeComparisonPlan({ ...plan, name: value }, previous);
    if (error) {
      input.focus();
      announce(error, true, input.closest("li"));
      return false;
    }
    refresh();
    announce(currentKey === planKey(plan) ? "" : t("已保存 · ", "Saved · ") + value);
    return true;
  }

  create.onsubmit = event => {
    event.preventDefault();
    if (create.hidden) return;
    const candidate = options.describe();
    if (!candidate.plan) { describe(); return; }
    const existing = state.plans.get(planKey(candidate.plan));
    if (save(candidate.plan, name, existing)) toggle.focus();
  };

  async function restore(plan: ComparisonPlan, row: HTMLElement): Promise<void> {
    if (pending?.row === row) return;
    cancel();
    const request = new AbortController();
    pending = { request, plan, row };
    list.setAttribute("aria-busy", "true");
    announce(t("正在核对方案…", "Checking saved entries…"), false, row);
    const trigger = row.querySelector<HTMLElement>(":focus");
    const result = await readPlanDetails(plan, options.registry, slot => options.read(slot, request.signal));
    run(() => { if (!request.signal.aborted) finishPicker(trigger, settle, reveal); });
    function settle() {
      pending = undefined;
      list.removeAttribute("aria-busy");
      if ("issue" in result) {
        request.abort();
        announce(result.issue + t(" 当前对比未改变。", " Your current comparison is unchanged."), true, row, false);
        return row;
      }
      options.apply(result.plan, result.details);
      if (currentKey === planKey(plan)) {
        hint.textContent = "";
        const info = row.querySelector(".compare-plan-info small");
        if (info) info.textContent = caption(plan);
      }
      const lostSetup = plan.slots.some((slot, side) => slot.setup && !result.plan.slots[side]?.setup);
      announce(lostSetup
        ? t("已按当前版本载入，无法确认的工坊设置已移除。",
          "Loaded current data. Workshop settings that could not be verified were removed.")
        : result.changed
        ? t("资料已更新，显示当前版本。", "The data changed. Showing the current version.")
        : t("已载入 · ", "Loaded · ") + plan.name, false, row);
      return row;
    }
  }

  function endEdit() {
    if (!editing) return;
    const current = state.plans.get(editing.dataset.key!);
    const replacement = current && planRow(current);
    if (replacement) editing.replaceWith(replacement);
    else editing.remove();
    editing = undefined;
    return replacement;
  }

  function edit(row: HTMLLIElement, plan: ComparisonPlan, deleting: boolean) {
    cancel();
    announce();
    endEdit();
    editing = row;
    const form = node("form", "compare-plan-form");
    const field = nameInput();
    field.value = plan.name;
    if (!deleting && draft && create.hidden && currentKey === row.dataset.key) {
      field.value = name.value;
      draft = false;
    }
    if (deleting) form.append(node("span", undefined, t("删除「" + plan.name + "」？", 'Delete “' + plan.name + '”?')));
    else form.append(field);
    const confirm = node("button", "button button--secondary", deleting ? t("确认删除", "Delete plan") : t("确认", "Confirm"));
    confirm.type = "submit";
    confirm.dataset.action = deleting ? "confirm-delete" : "confirm-rename";
    const dismiss = () => {
      const action = deleting ? "delete-plan" : "rename-plan";
      (endEdit()?.querySelector<HTMLButtonElement>('[data-action="' + action + '"]') ?? toggle).focus();
      announce();
    };
    const cancelEdit = button("cancel-edit", t("取消", "Cancel"), dismiss);
    form.append(confirm, cancelEdit);
    form.onsubmit = event => {
      event.preventDefault();
      const index = [...list.children].indexOf(row);
      if (deleting) {
        const error = removeComparisonPlan(plan);
        if (error) { announce(error, true, row); return; }
        refresh();
      } else if (!save(plan, field, plan)) return;
      const next = list.children[index] ?? list.lastElementChild;
      if (deleting) announce(t("已删除 · ", "Deleted · ") + plan.name, false, next);
      (next?.querySelector<HTMLButtonElement>('[data-action="rename-plan"]') ?? toggle).focus();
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

  function caption(plan: ComparisonPlan) {
    const settings = verified.get(plan);
    const labels = plan.slots.map((slot, i) => {
      const choice = options.registry.get(slot.dataset);
      const group = compareGroupForType(slot.type);
      const guide = plan.sources[i]!.guide;
      return [
        choice ? comparisonDatasetName(choice) : datasetReferenceLabel(slot.dataset, i + 1),
        slot.label && !plan.name.includes(slot.label) ? readableEntryText(slot.label, slot.id) : "",
        slot.upgrade != null ? "+" + slot.upgrade : "",
        slot.affinity ? affinityName(slot.affinity) : "",
        !settings && slot.setup?.ash ? t("战灰", "Ash of War") : "",
        !settings && slot.setup?.coating ? t("附魔", "Enchantment") : "",
        !guide && group === "enemy" ? t("形态 ", "Variant ") + ((slot.phase ?? 0) + 1) : "",
        !guide && group === "weapon" ? scopeLabel(slot.context) : "",
        guide ? t("图鉴", "Curated") : "",
      ].filter(Boolean).join(" · ");
    });
    const append = (label: string, setup?: string) => setup && !plan.name.includes(setup) ? label + " · " + setup : label;
    if (settings?.every(Boolean) && plan.slots[0].id === plan.slots[1].id && labels[0] === labels[1]) {
      return settings.every(name => plan.name.includes(name)) ? labels[0]! : append(labels[0]!, settings.join(" ⇄ "));
    }
    return labels.map((label, i) => append(label, settings?.[i])).join(" ⇄ ");
  }

  function planRow(plan: ComparisonPlan) {
    const row = node("li", "compare-plan-row");
    row.dataset.key = planKey(plan);
    const state = planStatus(plan, options.registry);
    const info = node("div", "compare-plan-info");
    info.append(node("strong", undefined, plan.name), node("small", "muted", caption(plan)));
    if (state.issue || state.changed) {
      info.append(node("small", "compare-plan-warning", state.issue || t("资料库版本已变化", "Dataset version changed")));
    }
    const actions = node("div", "compare-plan-actions");
    const load = button("load-plan", state.changed ? t("按当前版本载入", "Load current version") : t("载入", "Load"),
      () => void restore(plan, row));
    load.disabled = Boolean(state.issue);
    const rename = button("rename-plan", t("改名", "Rename"), () => edit(row, plan, false));
    const remove = button("delete-plan", t("删除", "Delete"), () => edit(row, plan, true));
    for (const action of [load, rename, remove]) action.setAttribute("aria-label", action.textContent + " · " + plan.name);
    actions.append(load, rename, remove);
    row.append(info, actions);
    return row;
  }

  function refresh(sync = false) {
    const active = sync ? panel.querySelector<HTMLElement>(":focus") : null;
    const activeKey = active?.closest("li")?.dataset.key;
    state = readComparisonPlans();
    const changed = pending && (pending.request.signal.aborted || state.blocked
      || JSON.stringify(state.plans.get(pending.row.dataset.key!)) !== JSON.stringify(pending.plan));
    if (!sync || changed) cancel();
    if (!sync || panel.hidden) editing = undefined;
    if (!sync || (create.hidden && !draft)) currentKey = undefined;
    if (panel.hidden) return;
    warning.textContent = state.blocked
      ? t("无法读取本机存储。请检查权限，或复制对比链接。", "Browser storage is blocked. Check permissions or copy the comparison link.")
      : state.invalid
        ? t("已跳过 " + state.invalid + " 条无效记录，原记录未覆盖。", "Skipped " + state.invalid + " invalid records without overwriting them.")
        : "";
    describe();
    const duplicate = create.hidden && create.contains(active);
    let target = active;
    list.replaceChildren(...[...state.plans].map(([key, plan]) => {
      if (editing?.dataset.key === key) return editing;
      if (pending?.row.dataset.key === key) return pending.row;
      const row = planRow(plan);
      const action = duplicate && key === currentKey ? "rename-plan" : key === activeKey && active?.dataset.action;
      if (action) target = row.querySelector('[data-action="' + action + '"]');
      return row;
    }));
    if (editing && !list.contains(editing)) list.prepend(editing);
    if (changed) announce(changedPlanMessage(), true, target?.closest("li"), false);
    if (active && !target?.isConnected) toggle.focus();
    else if (duplicate) focusPicker(target);
    else target?.focus({ preventScroll: true });
  }

  const storageChanged = (event: StorageEvent) => {
    if (event.key !== null && !event.key.startsWith(PLAN_PREFIX)) return;
    if (pending && (!event.key || event.key === pending.row.dataset.key)) pending.request.abort();
    run(() => {
      refresh(true);
      if (editing && (!event.key || event.key === editing.dataset.key)) announce(changedPlanMessage(), true, editing, false);
    });
  };
  toggle.onkeydown = panel.onkeydown = event => {
    if (event.key === "Escape" && !event.isComposing && !panel.hidden) {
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
