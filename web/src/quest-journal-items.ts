import type { ApiClient } from "./api/client";
import { validRewardPath } from "./api/quest-places";
import type { QuestlineData, QuestRewardData, RewardBranch, RewardStep } from "./api/types";
import { count, fields, optional, text } from "./api/wiki-validation";
import { element, textLink } from "./dom";
import { rewardLink, trackerItem } from "./entry-detail/quest-reward-index";
import { localizedName, t } from "./i18n";
import { routeConflict, stepAlert, type JournalPlan, type JournalStep } from "./quest-journal-steps";

interface Item extends RewardStep {
  entity_id: string;
  scope: QuestlineData["scope"];
  name: string;
  name_en: string | null;
  relation: "reward" | "guide_item";
  checks: NonNullable<RewardStep["checks"]>;
}

interface Group {
  items: Item[];
  earlier: Map<JournalStep, Set<string>>;
}

type Groups = Map<JournalStep, Group>;
type Choice = Omit<RewardBranch, "stage_id">;
const itemId = /^er:(?:weapon|protector|accessory|goods|gem):[0-9]+$/;

function reference(reward: QuestRewardData) {
  if (!Array.isArray(reward?.field_evidence)) return;
  const member = rewardLink(reward)?.entity_id;
  if (!member || !itemId.test(member)) return;
  const tracked = trackerItem(reward);
  for (const path of ["entity_id", "mapping_status"]) {
    const [field, duplicate] = reward.field_evidence.filter(entry => entry.field_path === path);
    if (!field?.source_refs?.length || duplicate) return;
    if (tracked) {
      if (field.level !== "reviewed_derivation"
        || !field.source_refs.some(ref => ref.kind === "fact" && ref.source_id === "er_quest_tracker")) return;
    } else if (field.level !== "guide" || field.source_refs.length !== 1
      || field.source_refs[0]?.kind !== "fact" || !field.source_refs[0].source_id.startsWith("acquisition_review:er:")) return;
  }
  return { member, relation: tracked ? "guide_item" : "reward", amount: tracked ? null : reward.amount ?? null };
}

function validChoice(choice: Choice) {
  return (choice.evidence_level === "guide" || choice.evidence_level === "reviewed_derivation")
    && ["exclusive", "failure", "optional"].includes(choice.kind) && optional(choice.label_zh) && optional(choice.label_en);
}

function validRow(row: Item) {
  if (!row || !text(row.entity_id, 192) || !itemId.test(row.entity_id) || !text(row.reward_id, 192)
    || !itemId.test(row.reward_id) || row.entity_id.split(":")[1] !== row.reward_id.split(":")[1]
    || !text(row.name) || !optional(row.name_en) || (row.scope !== "base_game" && row.scope !== "dlc")
    || !text(row.character_id, 192) || !text(row.quest_id, 192) || !text(row.stage_id, 192) || !count(row.display_order)
    || !row.stage_id.startsWith(row.quest_id + ":stage:") || !Array.isArray(row.checks) || !validRewardPath(row)
    || !Array.isArray(row.branches) || !row.branches.every(branch =>
      fields(branch, ["stage_id", "kind", "label_zh", "label_en", "evidence_level"])
      && text(branch.stage_id, 192) && branch.stage_id.startsWith(row.quest_id + ":stage:")
      && branch.stage_id !== row.stage_id && validChoice(branch))
    || !row.checks.every(check => check.alternatives.every(validChoice))) return false;
  if (row.relation === "guide_item") return row.evidence_level === "reviewed_derivation" && row.amount === null;
  return row.relation === "reward" && row.evidence_level === "guide"
    && (row.amount === null || (count(row.amount) && row.amount > 0));
}

function directory(value: unknown, build: string): Item[] {
  if (!fields(value, ["dataset_id", "build_id", "availability", "total", "items"])
    || value.dataset_id !== "eldenring" || value.build_id !== build || value.availability !== "available"
    || !Array.isArray(value.items) || !value.items.length || value.items.length !== value.total) return [];
  const seen = new Set<string>();
  for (const row of value.items) {
    if (!validRow(row)) return [];
    const key = row.stage_id + "/" + row.reward_id;
    if (seen.has(key)) return [];
    seen.add(key);
  }
  return value.items;
}

function choiceName(choice: Choice) {
  const kind = choice.kind === "failure" ? t("失败分支", "Failure branch")
    : choice.kind === "exclusive" ? t("互斥选择", "Exclusive choice") : t("可选分支", "Optional path");
  return [kind, localizedName(choice.label_zh, choice.label_en, "", "")].filter(Boolean).join(" · ");
}

function choicesLabel(choices: Choice[]) {
  const counts = new Map<string, number>();
  for (const choice of choices) {
    const label = choiceName(choice);
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  return [...counts].map(([label, n]) => n === 1 ? label : label + t(`（${n} 条）`, ` (${n})`)).join(" / ");
}

function visiblePredecessors(steps: JournalStep[]) {
  const previous = new Map<JournalStep, JournalStep | null>();
  for (const source of steps) {
    for (const { edge, target } of source.routes) {
      previous.set(target, !previous.has(target) && edge.transition_type === "normal" ? source : null);
    }
  }
  return (target: JournalStep) => {
    const chain = new Set<JournalStep>();
    let prior = previous.get(target);
    while (prior && prior !== target && !chain.has(prior)) {
      chain.add(prior);
      if (prior.data.transitions.length !== 1) break;
      prior = previous.get(prior);
    }
    return chain;
  };
}

function reminders(group: Group, item: Item, stages: Map<string, JournalStep>, target: JournalStep, chain: Set<JournalStep>) {
  const add = (step: JournalStep, label: string) => {
    const labels = group.earlier.get(step) ?? new Set<string>();
    labels.add(label);
    group.earlier.set(step, labels);
  };
  for (const id of new Set(item.branches.map(branch => branch.stage_id))) {
    const source = stages.get(id);
    if (!source) continue;
    const branches = item.branches.filter(branch => branch.stage_id === id
      && source.routes.some(route => route.target === target && route.edge.transition_type === branch.kind));
    if (branches.length) add(source, choicesLabel(branches));
  }
  for (const check of item.checks) {
    const source = stages.get(check.stage_id);
    if (!source || !chain.has(source) || source.order !== check.display_order) continue;
    if (check.has_warning && (source.data.warning_zh?.trim() || source.data.warning_en?.trim())) {
      add(source, t("有提醒", "Warning"));
    }
    const choices = check.alternatives.filter(choice =>
      source.routes.some(route => route.edge.transition_type === choice.kind && route.target !== target));
    if (choices.length) add(source, t("另有", "Also has a ") + choicesLabel(choices));
  }
}

// Share a single request within this journal, only after a visible saved step has a mapped item.
export function journalItemReader(
  api: Partial<Pick<ApiClient, "questItems">>, build: string, signal: AbortSignal, available: () => boolean,
) {
  let request: Promise<Item[]> | undefined;
  return async (actor: string, quest: QuestlineData, steps: JournalStep[]): Promise<Groups> => {
    const groups: Groups = new Map();
    if (!available() || !api.questItems) return groups;
    const stages = new Map(steps.map(step => [step.data.stage_id, step]));
    const refs = new Map(steps.map(step => [step, (step.data.rewards ?? []).map(reference)]));
    if (![...refs.values()].some(rows => rows.some(Boolean))) return groups;
    request ??= api.questItems(signal).then(value => directory(value, build));
    const rows = await request;
    if (!available()) return groups;
    const predecessors = visiblePredecessors(steps);
    for (const item of rows) {
      if (item.character_id !== actor || item.quest_id !== quest.quest_id || item.scope !== quest.scope) continue;
      const step = stages.get(item.stage_id);
      if (!step || step.order !== item.display_order || step.data.script_verification_status !== item.script_verification_status) continue;
      const [ref, duplicate] = refs.get(step)!.filter(row => row?.member === item.reward_id);
      if (!ref || duplicate || ref.relation !== item.relation || ref.amount !== item.amount) continue;
      const group: Group = groups.get(step) ?? { items: [], earlier: new Map() };
      group.items.push(item);
      reminders(group, item, stages, step, predecessors(step));
      groups.set(step, group);
    }
    return groups;
  };
}

interface Review {
  body: HTMLElement;
  name: string;
  steps: JournalStep[];
  done: ReadonlyMap<string, number>;
  plan: JournalPlan;
  decisions: ReadonlySet<JournalStep>;
  unchecked: ReadonlySet<JournalStep>;
  reviewLinks: Map<JournalStep, HTMLAnchorElement>;
  reviewLink(step: JournalStep): HTMLAnchorElement;
  stepHref(step: JournalStep): string;
}

function itemStep(view: Review, step: JournalStep, group: Group, link: HTMLAnchorElement) {
  const block = element("div", "quest-journal__item-step");
  const description = [link.ariaLabel];
  if (view.unchecked.has(step)) {
    link.prepend(t("未勾 · ", "Unchecked · "));
    description.push(t("未勾", "Unchecked"));
  }
  for (const relation of ["reward", "guide_item"] as const) {
    const labels = group.items.filter(item => item.relation === relation).map(item => {
      const name = localizedName(item.name, item.name_en, "", "");
      return relation === "reward" && item.amount && item.amount > 1 ? name + " × " + item.amount : name;
    });
    if (!labels.length) continue;
    const kind = relation === "reward" ? t("支线奖励", "Reviewed reward") : t("相关物品", "Tracker link");
    const line = kind + " · " + labels.join(t("、", ", "));
    description.push(line);
    link.append(element("span", "quest-journal__item-name", line));
  }
  link.ariaLabel = description.join(" · ");
  block.append(link);
  for (const [prior, labels] of group.earlier) {
    if (routeConflict(prior, view.done, view.plan) || view.plan.other.has(prior.id)
      || view.plan.unresolved.has(prior.id)) labels.add(stepAlert(prior, view.done, view.plan));
    const order = t(`回看第 ${prior.order} 步`, `Earlier step ${prior.order}`);
    const back = textLink(view.stepHref(prior), [order, ...labels].join(" · "));
    back.ariaLabel = [view.name, prior.name, back.textContent].filter(Boolean).join(" · ");
    block.append(back);
  }
  return block;
}

export function showJournalItems(view: Review, groups: Groups) {
  const existing = view.body.querySelector<HTMLDetailsElement>(".quest-journal__review");
  const panel = existing ?? element("details", "quest-journal__review");
  const summary = panel.querySelector("summary") ?? element("summary");
  const list = panel.querySelector<HTMLElement>(".quest-journal__steps") ?? element("div", "quest-journal__steps");
  const oldTools = panel.querySelector(".quest-journal__item-tools");
  const previous = oldTools?.querySelector("select");
  const tools = element("div", "quest-journal__item-tools");
  const rows = new Map<JournalStep, HTMLElement>();
  const focus = view.steps.find(step => view.reviewLinks.get(step) === document.activeElement);
  const choosing = previous === document.activeElement;
  const top = choosing || focus ? document.activeElement?.getBoundingClientRect().top : undefined;
  for (const step of view.steps) {
    const group = groups.get(step);
    const link = group ? view.reviewLink(step) : view.reviewLinks.get(step) ?? view.reviewLink(step);
    view.reviewLinks.set(step, link);
    rows.set(step, group ? itemStep(view, step, group, link) : link);
  }
  const filter = element("select");
  filter.ariaLabel = view.name + " · " + t("筛选步骤", "Filter steps");
  const filters = new Map<string, ReadonlySet<JournalStep>>();
  function addFilter(key: string, label: string, steps: ReadonlySet<JournalStep>) {
    if (!steps.size) return;
    filters.set(key, steps);
    filter.add(new Option(label, key));
  }
  const others = new Set(view.steps.filter(step => view.plan.other.has(step.id) || view.plan.unresolved.has(step.id)));
  const itemSteps = new Set(groups.keys());
  const pendingItems = new Set([...itemSteps].filter(step => view.unchecked.has(step)));
  if (view.unchecked.size < rows.size) addFilter("pending", "未勾步骤", view.unchecked);
  if (view.decisions.size < rows.size) addFilter("decisions", "选择与提醒", view.decisions);
  addFilter("all", t("全部记录", "All records"), new Set(view.steps));
  addFilter("branches", "分支回看", others);
  if (itemSteps.size > pendingItems.size) addFilter("items", "物品线索", itemSteps);
  addFilter("unchecked", "物品线索（未勾）", pendingItems);
  if (previous && filters.has(previous.value)) filter.value = previous.value;
  else if (view.unchecked.size === rows.size) filter.value = "all";
  const apply = () => {
    const steps = filters.get(filter.value);
    for (const [step, row] of rows) row.hidden = !!steps && !steps.has(step);
  };
  filter.onchange = apply;
  apply();
  if (filter.length > 1) tools.append(filter);
  if (groups.size) tools.append(element("small", "muted", t(
    "勾选只记进度，物品请在游戏内确认。", "Checks track steps only. Confirm items in game.",
  )));
  summary.textContent = t("回看步骤", "Review steps")
    + (view.unchecked.size ? t(` · 未勾 ${view.unchecked.size} 步`, ` · ${view.unchecked.size} unchecked`) : "");
  if (existing) {
    // Moving every existing link through a fragment briefly empties the list and clamps scrollY.
    view.steps.forEach((step, i) => {
      if (groups.has(step)) list.children[i]?.replaceWith(rows.get(step)!);
    });
    oldTools?.replaceWith(tools);
  } else {
    list.append(...rows.values());
    panel.append(summary, tools, list);
    view.body.append(panel);
  }
  const target = choosing ? filter : focus && view.reviewLinks.get(focus);
  if (target) {
    target.focus({ preventScroll: true });
    if (top !== undefined && top >= 0 && top < innerHeight) {
      window.scrollBy({ top: target.getBoundingClientRect().top - top, behavior: "instant" });
    }
  }
}
