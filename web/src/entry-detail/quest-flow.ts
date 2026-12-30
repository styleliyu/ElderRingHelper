import { element as node } from "../dom";
import type {
  EntryIdentity, QuestEntityLink, QuestEvidence, QuestlineData, QuestStageData, QuestTransitionData,
} from "../api/types";
import { isEn, localizedName, t } from "../i18n";
import { entryHash } from "../router";
import { hasQuestTrackerMapping } from "./acquisition-view";
import { rewardLink, stepLink, trackerItem } from "./quest-reward-index";
import { canTrace, registerQuestLines } from "./quest-lines";
import { describeQuestChoices } from "./quest-consequences";
import { showTrackerRegion } from "./quest-regions";
import { questStageAnchor } from "./quest-text";

type Kind = QuestTransitionData["transition_type"];
interface Route {
  edge: QuestTransitionData;
  target?: Step;
  group?: number;
}
interface Step {
  data: QuestStageData;
  article: HTMLElement;
  sources: Set<Step>;
  routes: Route[];
}

function localized(zh?: string | null, en?: string | null) {
  return localizedName(zh, en, "", "");
}

const kinds = {
  normal: ["后续", "Next"], optional: ["可选", "Optional"], exclusive: ["互斥", "Exclusive"],
  failure: ["失败", "Failure"], terminal: ["终点", "End"],
} as const;
function kindName({ edge, group }: Route) {
  const label = kinds[edge.transition_type][isEn() ? 1 : 0];
  return group ? label + t(` · 第 ${group} 组`, ` · Group ${group}`) : label;
}
const risk = (kind: Kind) => kind === "exclusive" || kind === "failure";
const isChoice = (step: Step) => step.routes.length > 1
  || step.routes.some(({ edge }) => risk(edge.transition_type) || edge.transition_type === "optional");

function name(link: QuestEntityLink) {
  return localized(link.name_zh, link.name_en);
}

function validPlace(link: QuestEntityLink) {
  return link.role === "location" && Boolean(name(link)) && /^(?:er|demo):(?:place|location):[A-Za-z0-9_.:-]+$/.test(link.entity_id);
}

function trackerField(fields: QuestEvidence[], path: string) {
  return fields.some(field => field.field_path === path && field.level === "reviewed_derivation"
    && hasQuestTrackerMapping(field.source_refs));
}

function hasGuideRegion(stage: QuestStageData) {
  return stage.locations.some(validPlace) && trackerField(stage.field_evidence, "location_entity_ids");
}

export function questLocations(stage: QuestStageData) {
  const guide = hasGuideRegion(stage);
  return stage.locations.filter(link => validPlace(link) && (!guide || showTrackerRegion(stage.stage_id, link.entity_id)));
}

function hasGuideItems(stage: QuestStageData) {
  return stage.rewards.some(item => rewardLink(item) && trackerItem(item));
}

export function questLocationHeading(stage: QuestStageData, fallback = t("本步地点", "Locations at this step")) {
  return hasGuideRegion(stage) ? t("攻略关联地区", "Guide region") : fallback;
}

export function questRewardHeading(stage: QuestStageData) {
  if (stage.rewards.length && !stage.rewards.some(rewardLink)) return t("物品待确认", "Unconfirmed items");
  return hasGuideItems(stage) ? t("关联物品", "Related items") : t("奖励", "Rewards");
}

function visibleSteps(shell: HTMLElement, data: QuestlineData) {
  const rendered = new Map([...shell.querySelectorAll<HTMLElement>(".questline-stage")].map(el => [el.id, el]));
  const nodes = new Map<string, Step>();
  const sorted = [...data.stages].sort((a, b) => a.display_order - b.display_order || a.stage_id.localeCompare(b.stage_id));
  const ids = sorted.map(stage => stage.stage_id);
  for (const stage of sorted) {
    const article = rendered.get(questStageAnchor(stage.stage_id));
    if (!article || !stage.stage_id.startsWith(data.quest_id + ":stage:")
        || ids.indexOf(stage.stage_id) !== ids.lastIndexOf(stage.stage_id)) continue;
    nodes.set(stage.stage_id, { data: stage, article, sources: new Set(), routes: [] });
  }
  for (const step of nodes.values()) {
    for (const edge of step.data.transitions) {
      if (edge.from_stage_id !== step.data.stage_id || !Object.hasOwn(kinds, edge.transition_type)) continue;
      if (edge.transition_type === "terminal") {
        if (edge.to_stage_id == null) step.routes.push({ edge });
        continue;
      }
      const target = edge.to_stage_id && nodes.get(edge.to_stage_id);
      if (!target) continue;
      step.routes.push({ edge, target });
      if (target !== step) target.sources.add(step);
    }
    const groups = new Map<string, number>();
    for (const { edge } of step.routes) {
      if (edge.transition_type === "exclusive" && edge.branch_group && !groups.has(edge.branch_group)) {
        groups.set(edge.branch_group, groups.size + 1);
      }
    }
    if (groups.size > 1) {
      for (const route of step.routes) {
        if (route.edge.transition_type === "exclusive") route.group = groups.get(route.edge.branch_group ?? "");
      }
    }
  }
  return [...nodes.values()];
}

function appendItemChecks(step: Step, entry: EntryIdentity) {
  if (!step.data.rewards.some(rewardLink)) return;
  const links = node("nav", "quest-step__checks");
  const seen = new Set([step]);
  let target = step;
  while (target.sources.size === 1) {
    const [source] = target.sources;
    if (!source || seen.has(source)) break;
    const incoming = source.routes.filter(route => route.target === target);
    if (incoming.length !== 1 || incoming[0]!.edge.transition_type !== "normal") break;
    const edge = incoming[0]!.edge;
    if (!edge.condition_ids.every(id => source.data.conditions.some(condition => condition.condition_id === id))) break;
    const warnings = new Set(source.routes.filter(route =>
      route.target && route.target !== source && route.target !== target && risk(route.edge.transition_type),
    ).map(kindName));
    if (warnings.size) {
      const order = source.data.display_order;
      const label = t(`回看第 ${order} 步的提醒`, `Step ${order} · ${[...warnings].join(" / ")}`);
      links.prepend(stepLink(entry, source.article, label));
    }
    if (isChoice(source)) break;
    seen.add(source);
    target = source;
  }
  if (links.childElementCount) {
    const label = t("回看前序", "Review earlier steps");
    links.setAttribute("aria-label", label);
    if (isEn()) links.prepend(node("span", "muted", label));
    step.article.querySelector(".quest-step__content")?.append(links);
  }
}

// The generated return anchors differ by step. Compare the actual text and link destinations.
function warningContent(note: Element) {
  const copy = note.cloneNode(true) as Element;
  for (const link of copy.querySelectorAll("a.questline-link")) link.removeAttribute("id");
  return copy;
}

function sharedWarning(step: Step) {
  const routes = step.routes;
  if (routes.length < 2 || !routes.every(route => route.edge.transition_type === "exclusive"
    && route.target && route.target !== step && route.target.sources.size === 1)) return;
  if (new Set(routes.map(route => route.edge.branch_group)).size !== 1) return;
  const targets = new Set(routes.map(route => route.target));
  if (targets.size !== routes.length) return;
  const warnings = routes.map(route => route.target?.article.querySelector(".quest-step__content > .quest-step__warning"));
  const first = warnings[0];
  const branches = step.article.querySelector(".quest-branches");
  if (!first || !branches) return;
  const content = warningContent(first);
  if (!warnings.slice(1).every(note => note && content.isEqualNode(warningContent(note)))) return;
  branches.prepend(first);
  for (const note of warnings.slice(1)) note?.remove();
}

// Keep a warning that doubles as the instruction in the main text.
function stepDetails(step: Step) {
  const content = step.article.querySelector(".quest-step__content");
  if (!content) return;
  const action = content.querySelector(":scope > p:not(.quest-step__warning)");
  const warning = content.querySelector(":scope > .quest-step__warning");
  if (warning && action) {
    const note = node("details", "quest-caution");
    note.open = true;
    note.append(node("summary", "", t("注意事项", "Caution")), warning);
    action.after(note);
  }
  const conditions = content.querySelector(".quest-conditions");
  const title = conditions?.querySelector("h4");
  if (conditions && title) {
    const panel = node("details", "quest-conditions");
    const summary = node("summary", "questline-block");
    summary.append(title);
    panel.append(summary, ...conditions.children);
    conditions.replaceWith(panel);
  }
}

// A failure ending may follow a complete, separate route in reading order.
function terminalForks(steps: Step[]) {
  const starts = new Map<Step, Step>();
  for (const [i, fork] of steps.entries()) {
    const start = steps[i + 1];
    const end = fork.routes.find(r => r.edge.transition_type === "failure")?.target;
    if (!start || !end || steps.indexOf(end) <= i + 1 || fork.routes.length !== 2
        || !fork.routes.some(r => r.target === start && r.edge.transition_type === "normal")) continue;
    const path = steps.slice(i + 1, steps.indexOf(end));
    if (path.every((s, j) => s.sources.size === 1 && s.sources.has(steps[i + j]!)
        && s.routes.length === 1 && (j === path.length - 1
          ? s.routes[0]!.edge.transition_type === "terminal"
          : s.routes[0]!.edge.transition_type === "normal" && s.routes[0]!.target === path[j + 1]))) {
      starts.set(start, fork);
      starts.set(end, fork);
    }
  }
  return starts;
}

// Keep consecutive optional steps indented while the same shortcut bypasses them.
function hasLaterJoin(fork: Step, step: Step) {
  const exits = new Set(fork.routes.map(r => r.target).filter(t => t && t.data.display_order > step.data.display_order));
  let current = step;
  while (exits.size) {
    if (current.routes.some(r => r.target && exits.has(r.target))) return true;
    const next = current.routes[0]?.target;
    if (current.routes.length !== 1 || !next || next.data.display_order <= current.data.display_order
        || current.routes[0]?.edge.transition_type !== "normal") break;
    current = next;
  }
  return false;
}

function arrangeBranches(steps: Step[], entry: EntryIdentity) {
  // Each path contains the first step of each enclosing alternative. A join
  // returns to the deepest level shared by all its incoming paths.
  const paths = new Map<Step, Step[]>();
  const children = new Map<Step, Step[]>();
  const endings = terminalForks(steps);
  for (const [index, step] of steps.entries()) {
    const previous = steps[index - 1];
    const fork = endings.get(step);
    const sources = fork ? [fork] : [...step.sources];
    const first = sources[0];
    let path: Step[] = [];
    if (first && sources.every(source => paths.has(source))) {
      const base = paths.get(first)!;
      if (sources.length > 1) {
        for (const start of base) {
          if (sources.some(source => paths.get(source)![path.length] !== start)) break;
          path.push(start);
        }
        const preceding = previous && paths.get(previous);
        if (previous && preceding && step.sources.has(previous) && preceding.length === base.length + 1
            && path.length === base.length && hasLaterJoin(first, step)) path = preceding;
      } else {
        const edges = first.routes.filter(route => route.target === step);
        const branch = fork || edges.every(({ edge }) => edge.transition_type !== "normal");
        const siblings = children.get(first) ?? [];
        const precedingBranch = previous && paths.get(previous)?.[base.length];
        // Don't draw across unrelated rows, backwards jumps or the same target twice.
        if (branch && (first === previous || (precedingBranch && siblings.includes(precedingBranch)))) {
          path = [...base, step];
          siblings.push(step);
          children.set(first, siblings);
        } else if (first === previous) {
          path = base;
        } else if (previous && branch && step.routes.some(r => r.target === steps[index + 1]
            && r.target?.sources.has(previous))) {
          path = [...paths.get(previous)!, step];
        }
      }
    }
    paths.set(step, path);
    if (previous) previous.article.classList.toggle("questline-stage--continues",
      step.sources.has(previous) && paths.get(previous)?.length === path.length);
    if (path.length) {
      step.article.classList.add("questline-stage--branch");
      step.article.style.setProperty("--quest-depth", String(path.length));
    }
  }
  const rows = steps.map(step => ({
    article: step.article,
    depth: paths.get(step)!.length,
    childCount: children.get(step)?.length ?? 0,
    sources: [...step.sources].map(source => steps.indexOf(source)),
  }));
  for (const [index, row] of rows.entries()) {
    for (const source of row.sources) {
      const earlier = steps[source];
      if (!earlier || canTrace(rows, source, index)) continue;
      const order = earlier.data.display_order;
      const label = row.sources.length > 1 ? `也可从第 ${order} 步到达` : `从第 ${order} 步分出`;
      const link = stepLink(entry, earlier.article, t(label, `From step ${order}`));
      row.article.querySelector(".questline-stage__heading")?.append(link);
    }
  }
  registerQuestLines(rows);
}

export function mountQuestFlow(shell: HTMLElement, entry: EntryIdentity, data: QuestlineData) {
  if (shell.dataset.questId || !data.quest_id?.trim()) return;
  const steps = visibleSteps(shell, data);
  if (!steps.length) return;
  shell.dataset.questId = data.quest_id;
  const self = entryHash(entry.entity_id);
  for (const paragraph of shell.querySelectorAll("p.questline-block")) {
    const seen = new Set([self]);
    for (const link of paragraph.querySelectorAll<HTMLAnchorElement>("a.questline-link")) {
      if (seen.has(link.hash)) link.replaceWith(...link.childNodes);
      else seen.add(link.hash);
    }
  }
  const stages = new Map(steps.map(step => [step.data.stage_id, step]));
  const choices = steps.filter(step => step.routes.some(({ target, edge }) =>
    target && target !== step && risk(edge.transition_type)));
  if (choices.length) {
    const heading = t("关键分歧", "Decisions");
    const jumps = node("nav", "quest-decisions-nav", heading);
    jumps.setAttribute("aria-label", heading);
    for (const step of choices) {
      const n = step.data.display_order;
      const link = stepLink(entry, step.article, t(`第 ${n} 步`, `Step ${n}`));
      const title = step.article.querySelector(".quest-step__title")?.textContent;
      if (title) link.setAttribute("aria-label", link.textContent + " · " + title);
      jumps.append(link);
    }
    shell.querySelector(".questline-heading")?.append(jumps);
  }
  for (const [index, step] of steps.entries()) {
    if (index && !step.sources.size) {
      step.article.classList.add("questline-stage--aside");
      step.article.querySelector(".questline-stage__heading")?.append(
        node("small", "quest-step__separate", t("补充", "Separate record")),
      );
    } else if (step.data.script_verification_status !== "conflicted" && step.sources.size) {
      const end = step.routes.length === 1 && step.routes[0]?.edge.transition_type === "terminal"
        && !step.article.querySelector(".quest-branches");
      const join = step.sources.size > 1 && [...step.sources].every(s => s.data.display_order < step.data.display_order);
      if (end || join) step.article.querySelector(".questline-stage__heading")?.append(
        node("small", "quest-step__landmark", end ? t("结束", "End") : t("汇合", "Rejoin")),
      );
    }
    sharedWarning(step);
    describeQuestChoices(step.article, step.data, stages);
    appendItemChecks(step, entry);
  }
  for (const step of steps) stepDetails(step);
  arrangeBranches(steps, entry);
}
