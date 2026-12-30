import type { EntryIdentity, QuestTransitionData } from "../api/types";
import { button } from "../dom";
import type { JournalStep } from "../quest-journal-steps";
import { stepLink } from "./quest-reward-index";
import "./quest-branch-choice.css";

type Route = JournalStep["routes"][number];
type Selected = Route & { from: JournalStep; time: number };
type Group = { from: JournalStep; routes: Route[] };

function groupsFor(steps: JournalStep[]) {
  const ids = new Set<string>();
  const duplicate = new Set<string>();
  for (const step of steps) {
    if (!Array.isArray(step.data.transitions)) continue;
    for (const edge of step.data.transitions) {
      const id = edge?.transition_id;
      if (!id || typeof id !== "string") continue;
      if (ids.has(id)) duplicate.add(id);
      ids.add(id);
    }
  }
  const groups: Group[] = [];
  for (const from of steps) {
    const edges = from.data.transitions;
    if (!Array.isArray(edges) || edges.length < 2 || from.data.script_verification_status === "conflicted") continue;
    const add = (candidates: QuestTransitionData[]) => {
      if (candidates.length < 2 || candidates.some(({ transition_id: id }) =>
        !ids.has(id) || duplicate.has(id) || id !== id.trim())) return;
      const routes = from.routes.filter(({ edge }) => candidates.includes(edge));
      if (routes.length === candidates.length) groups.push({ from, routes });
    };
    const exclusive = new Map<string, QuestTransitionData[]>();
    for (const edge of edges) {
      const id = edge?.branch_group;
      if (edge?.transition_type !== "exclusive" || typeof id !== "string" || !id.trim()) continue;
      const options = exclusive.get(id) ?? [];
      options.push(edge);
      exclusive.set(id, options);
    }
    for (const group of exclusive.values()) add(group);
    const safe = edges.filter(edge => edge?.transition_type !== "failure");
    if (safe.every(edge => edge?.transition_type === "optional" || edge?.transition_type === "normal")
      && safe.some(edge => edge.transition_type === "optional")
      && safe.some(edge => edge.transition_type === "normal")) add(safe);
  }
  return groups;
}

// Different actions can enter the same step. Only distinct destinations divide the timeline.
function pathsFor({ from, routes }: Group) {
  const paths = new Map<JournalStep, Set<JournalStep>>();
  for (const { target } of routes) {
    if (paths.has(target)) continue;
    const path = new Set([target]);
    for (const step of path) {
      if (step === from || step.data.script_verification_status === "conflicted"
          || !Array.isArray(step.data.transitions)) return;
      for (const edge of step.data.transitions) {
        if (!edge || edge.transition_type === "terminal" || edge.transition_type === "failure"
            || edge.to_stage_id === step.data.stage_id) continue;
        const onward = step.routes.find(route => route.edge === edge);
        if (!onward) return;
        path.add(onward.target);
      }
    }
    paths.set(target, path);
  }
  const union = new Set([...paths.values()].flatMap(path => [...path]));
  const distinct = new Map<JournalStep, Set<JournalStep>>();
  for (const step of union) {
    const starts = new Set([...paths.keys()].filter(start => paths.get(start)!.has(step)));
    if (starts.size !== paths.size) distinct.set(step, starts);
  }
  return distinct;
}

export function branchPlan(steps: JournalStep[], choices: ReadonlyMap<string, number>) {
  const selected: Selected[] = [];
  const bypassedBy = new Map<string, JournalStep>();
  const chosen = new Set<string>(), other = new Set<string>(), unresolved = new Set<string>();
  const groups = groupsFor(steps).map(group => ({ ...group, paths: pathsFor(group) }));
  const forks = new Set(groups.map(group => group.from.id));
  // An upstream bypass takes precedence over a plan saved inside the bypassed branch.
  const depth = (group: Group) => groups.filter(parent => parent.paths?.has(group.from)).length;
  for (const group of groups.sort((a, b) => depth(a) - depth(b))) {
    const { from, routes, paths } = group;
    if (other.has(from.id)) continue;
    const picks = routes.filter(({ edge }) => choices.has(edge.transition_id));
    const pick = picks.length === 1 ? picks[0] : undefined;
    if (pick) selected.push({ ...pick, from, time: choices.get(pick.edge.transition_id)! });
    if (!paths) continue;
    for (const [step, starts] of paths) {
      if (!pick) unresolved.add(step.id);
      else if (!starts.has(pick.target)) {
        if (!other.has(step.id)) bypassedBy.set(step.id, from);
        other.add(step.id);
      }
      else if (starts.size === 1 || step === pick.target) chosen.add(step.id);
    }
  }
  for (const id of other) unresolved.delete(id);
  for (const id of chosen) if (other.has(id) || unresolved.has(id)) chosen.delete(id);
  selected.sort((a, b) => b.time - a.time);
  return { selected, chosen, other, unresolved, forks, bypassedBy };
}

export type RouteChange = { id: string; group: string[]; remove: boolean };

export function mountBranchChoices(
  entry: EntryIdentity, steps: JournalStep[], rows: HTMLElement[], choose: (stage: HTMLElement, change: RouteChange) => void,
) {
  const articles = new Map(rows.map(stage => [stage.id, stage]));
  const controls: Array<(choices: ReadonlyMap<string, number>, other: Set<string>) => void> = [];
  for (const { from, routes } of groupsFor(steps)) {
    const stage = articles.get(from.id);
    if (!stage) continue;
    const options = [...stage.querySelectorAll<HTMLElement>(".quest-branches li.quest-branch")];
    const found = routes.flatMap(({ target, edge }) => {
      const id = edge.transition_id;
      const [option, duplicate] = options.filter(item => item.dataset.questTransition === id);
      const link = option?.querySelector<HTMLAnchorElement>(":scope > a[data-quest-anchor]");
      if (!option || duplicate || option.dataset.kind !== edge.transition_type || !link
          || link.dataset.questAnchor !== target.id) return [];
      return [{ option, id, name: link.textContent?.trim() || target.name }];
    });
    if (found.length !== routes.length) continue;
    const group = found.map(item => item.id);
    for (const { option, id, name } of found) {
      const control = button("", () => {
        if (stage.isConnected && stage.contains(control) && option.dataset.questTransition === id) {
          choose(stage, { id, group, remove: control.getAttribute("aria-pressed") === "true" });
        }
      }, "text-link quest-route-pick");
      control.id = stage.id + "-pick-" + id;
      control.dataset.routeChoice = id;
      option.append(control);
      controls.push((choices, other) => {
        const pressed = choices.has(id) && group.every(key => key === id || !choices.has(key));
        const text = pressed ? "撤回" : group.some(key => choices.has(key)) ? "改选" : "选这条";
        control.textContent = text;
        control.setAttribute("aria-pressed", String(pressed));
        control.setAttribute("aria-label", text + "路线 · " + name);
        control.hidden = other.has(from.id);
        control.title = "只记录打算走的路线";
        option.toggleAttribute("data-route-selected", pressed && !other.has(from.id));
      });
    }
  }
  return (choices: ReadonlyMap<string, number>) => {
    const plan = branchPlan(steps, choices);
    for (const paint of controls) paint(choices, plan.other);
    for (const stage of rows) {
      const origin = plan.bypassedBy.get(stage.id);
      const previous = stage.querySelector<HTMLElement>(".quest-route-back");
      if (previous && previous.dataset.questAnchor !== origin?.id) previous.remove();
      if (origin && plan.forks.has(stage.id) && previous?.dataset.questAnchor !== origin.id) {
        const source = articles.get(origin.id);
        if (source) {
          const back = stepLink(entry, source, `另一路 · 回第 ${origin.order} 步改选`);
          back.classList.add("quest-route-back");
          stage.querySelector(".quest-branches")?.prepend(back);
        }
      }
      if (plan.chosen.has(stage.id)) stage.dataset.questRoute = "chosen";
      else if (plan.other.has(stage.id)) stage.dataset.questRoute = "other";
      else delete stage.dataset.questRoute;
    }
    return plan;
  };
}
