import type { QuestlineData, QuestStageData, QuestTransitionData } from "./api/types";
import type { branchPlan } from "./entry-detail/quest-branch-choice";
import { questStageAnchor } from "./entry-detail/quest-text";
import { questProse } from "./entry-detail/quest-wording";
import { isEn, localizedName, t } from "./i18n";

type Route = { target: JournalStep; edge: QuestTransitionData };
export type JournalPlan = ReturnType<typeof branchPlan>;

export interface JournalStep {
  id: string;
  order: number;
  name: string;
  data: QuestStageData;
  routes: Route[];
  incoming: Set<QuestTransitionData["transition_type"]>;
}

export function journalSteps(quest: QuestlineData, rendered?: ReadonlySet<string>): JournalStep[] {
  if (!Array.isArray(quest.stages) || !quest.stages.length) return [];
  const visible = new Map<string, JournalStep>();
  for (const stage of quest.stages) {
    const id = questStageAnchor(stage.stage_id);
    if (rendered && !rendered.has(id)) continue;
    if (!stage.stage_id?.startsWith(quest.quest_id + ":stage:") || visible.has(stage.stage_id)
        || !/^[a-z0-9._:-]+$/.test(stage.stage_id) || !Number.isSafeInteger(stage.display_order)
        || stage.display_order < 0) return [];
    const name = localizedName(stage.title_zh, stage.title_en, "", "");
    visible.set(stage.stage_id, {
      id, order: stage.display_order, data: stage,
      name: !isEn() && stage.title_zh ? questProse(stage, "title", name) : name, routes: [], incoming: new Set(),
    });
  }
  for (const step of visible.values()) {
    if (!Array.isArray(step.data.transitions)) continue;
    for (const edge of step.data.transitions) {
      const target = edge?.to_stage_id && visible.get(edge.to_stage_id);
      if (!target || target === step || edge.from_stage_id !== step.data.stage_id
          || !["normal", "optional", "exclusive", "failure"].includes(edge.transition_type)
          || !Array.isArray(edge.condition_ids)
          || !edge.condition_ids.every(id => typeof id === "string" && id.trim() && Array.isArray(step.data.conditions)
            && step.data.conditions.some(condition => condition?.condition_id === id))) continue;
      step.routes.push({ target, edge });
      target.incoming.add(edge.transition_type);
    }
  }
  return [...visible.values()].sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
}

// A checked destination can also be a later step on another branch.
function rulesOutPath(start: JournalStep, end: JournalStep) {
  const seen = new Set([start]);
  for (const step of seen) {
    // A hidden destination or unresolved condition leaves the path uncertain.
    const edges = step.data.transitions;
    if (!Array.isArray(edges)) return false;
    const outgoing = edges.filter(edge => edge?.transition_type !== "terminal" && edge?.to_stage_id !== step.data.stage_id);
    if (outgoing.length !== step.routes.length) return false;
    for (const { target } of step.routes) {
      if (target === end) return false;
      seen.add(target);
    }
  }
  return true;
}

export function checkedConflict(step: JournalStep, done: ReadonlyMap<string, number>) {
  const checked = new Map<string, Set<JournalStep>>();
  for (const { target, edge } of step.routes) {
    const group = edge.branch_group;
    if (edge.transition_type !== "exclusive" || typeof group !== "string"
        || !group.trim() || !done.has(target.id)) continue;
    const targets = checked.get(group) ?? new Set<JournalStep>();
    if (targets.has(target)) continue;
    for (const other of targets) {
      if (rulesOutPath(other, target) && rulesOutPath(target, other)) return true;
    }
    targets.add(target);
    checked.set(group, targets);
  }
  return false;
}

function outside(step: JournalStep, plan?: JournalPlan) {
  return plan?.other.has(step.id) || plan?.unresolved.has(step.id);
}

// Look only down the unchosen side of a recorded decision. A shared destination
// or a later merge cannot be evidence of completing the other choice.
export function routeConflict(step: JournalStep, done: ReadonlyMap<string, number>, plan?: JournalPlan) {
  if (checkedConflict(step, done)) return true;
  if (!plan) return false;
  const branches = new Set<JournalStep>();
  for (const choice of plan.selected) {
    if (choice.from !== step) continue;
    for (const { target } of step.routes) {
      if (target !== choice.target && plan.other.has(target.id)) branches.add(target);
    }
  }
  for (const branch of branches) {
    if (done.has(branch.id)) return true;
    for (const { target } of branch.routes) if (plan.other.has(target.id)) branches.add(target);
  }
  return false;
}

export function stepAlert(step: JournalStep, done: ReadonlyMap<string, number>, plan?: JournalPlan): string {
  if (checkedConflict(step, done)) return t("多个去向已勾，核对互斥选择", "Several destinations checked · Review choice");
  if (plan?.other.has(step.id)) return done.has(step.id) ? "另一条路线已勾" : "另一条路线";
  if (plan && routeConflict(step, done, plan)) return "勾选与所选路线不一致";
  if (plan?.unresolved.has(step.id)) return plan.selected.some(choice => choice.from === step)
    ? "前面的分支待选" : "路线待选";
  const kinds = new Set(step.routes.map(route => route.edge.transition_type));
  const alerts: string[] = [];
  const selected = plan?.selected.some(choice => choice.from === step);
  if (kinds.has("exclusive") && !selected) alerts.push(t("互斥选择", "Exclusive choice"));
  if (kinds.has("failure")) alerts.push(t("失败风险", "Failure risk"));
  if (step.data.script_verification_status === "conflicted") alerts.push(t("资料有分歧", "Sources disagree"));
  if (alerts.length) return alerts.join(" · ");
  if (selected) return "";
  if (kinds.has("optional")) return t("可选分支", "Optional path");
  if (step.routes.length > 1) return t("分歧", "Choice");
  if (step.data.warning_zh?.trim() || step.data.warning_en?.trim()) return t("有提醒", "Warning");
  return "";
}

export function branchLabel(step: JournalStep, plan?: JournalPlan) {
  if (outside(step, plan) || plan?.chosen.has(step.id) || plan?.selected.some(choice => choice.target === step)) return "";
  if (step.incoming.size !== 1) return "";
  if (step.incoming.has("exclusive")) return t("互斥分支", "Exclusive path");
  if (step.incoming.has("failure")) return t("失败分支", "Failure path");
  if (step.incoming.has("optional")) return t("可选步骤", "Optional step");
  return "";
}

export function journalPending(steps: JournalStep[], done: ReadonlyMap<string, number>, plan: JournalPlan) {
  const selected = new Set(plan.selected.filter(choice => !outside(choice.from, plan)).map(choice => choice.target));
  return new Set(steps.filter(step => {
    if (done.has(step.id) || outside(step, plan)) return false;
    if (selected.has(step)) return true;
    if (!step.incoming.size) return step === steps[0];
    return step.incoming.has("normal");
  }));
}

export function questTargets(steps: JournalStep[], done: ReadonlyMap<string, number>, resume?: string, plan?: JournalPlan) {
  const visible = new Map(steps.map(step => [step.id, step]));
  const lastId = [...done.keys()].reverse().find(id => visible.has(id));
  const last = lastId ? visible.get(lastId) : undefined;
  const pinned = resume && !done.has(resume) ? visible.get(resume) : undefined;
  const conflict = steps.find(step => routeConflict(step, done, plan))
    ?? steps.find(step => plan?.other.has(step.id) && done.has(step.id));
  const targets: { step: JournalStep; title: string }[] = [];
  const add = (step: JournalStep, label: string) => {
    if (!targets.some(target => target.step === step)) {
      targets.push({ step, title: label + t(` · 第 ${step.order} 步`, ` · Step ${step.order}`) });
    }
  };
  if (pinned) add(pinned, outside(pinned, plan) ? "书签" : t("继续阅读", "Resume"));
  if (conflict) add(conflict, "核对路线");
  else if (!pinned || outside(pinned, plan)) {
    const picked = plan?.selected.find(choice => !outside(choice.from, plan) && !outside(choice.target, plan)
      && !done.has(choice.target.id) && visible.get(choice.target.id) === choice.target);
    if (picked && (!last || picked.from === last || picked.time > (done.get(last.id) ?? 0))) {
      add(picked.target, "所选路线");
    } else if (last && !outside(last, plan) && last.data.script_verification_status !== "conflicted") {
      const route = last.routes[0];
      if (plan?.forks.has(last.id) && !plan.selected.some(choice => choice.from === last)) {
        add(last, "选择路线");
      } else if (last.data.transitions?.length === 1 && route?.edge.transition_type === "normal"
        && !route.edge.condition_ids.length && !done.has(route.target.id) && !outside(route.target, plan)) {
        add(route.target, t("下个未勾步骤", "Next unchecked"));
      }
    }
  }
  if (last) add(last, t("上次勾选", "Last completed"));
  if (!targets.length && plan?.selected[0]) add(plan.selected[0].from, "回看选择");
  return targets;
}
