import { isQuestPlaceId } from "../api/quest-places";
import type {
  DatasetChoice, EntryDetailResponse, EntryIdentity, QuestEvidence, QuestlineData, QuestStageData, QuestTransitionData,
} from "../api/types";
import { element, textLink } from "../dom";
import { isEn } from "../i18n";
import { journalSteps, type JournalStep } from "../quest-journal-steps";
import { entryHash } from "../router";
import { questLocations } from "./quest-flow";
import { guideClue } from "./quest-itinerary-clues";
import { restoreQuestStops, type QuestPosition } from "./quest-navigation";
import { questProgressKey, questProgressPrefix } from "./quest-progress";
import { stepLink } from "./quest-reward-index";
import { questRouteLabel } from "./quest-wording";
import "./quest-itinerary.css";

interface Place {
  name: string;
  id?: string;
  basis: "攻略地区" | "会面线索" | "正文提及" | "提示提及";
}

interface Stop {
  step: JournalStep;
  row: HTMLElement;
  places: Place[];
  incoming: number;
  previous: Leg[];
  next: Leg[];
}

interface Leg {
  edge: QuestTransitionData;
  from: Stop;
  to: Stop;
}

function supported(evidence: QuestEvidence[], field: string) {
  return evidence.some(item => item.field_path === field && ["guide", "reviewed_derivation", "game_script"].includes(item.level)
    && Array.isArray(item.source_refs) && item.source_refs.some(ref => ref.kind === "fact" && ref.source_id));
}

function stagePlaces(stage: QuestStageData, row: HTMLElement, actor: string) {
  const places: Place[] = [];
  const linkedAction: Place[] = [];
  const fields = stage.field_evidence;
  const content = row.querySelector(".quest-step__content");
  if (!content || !Array.isArray(fields)) return places;
  if (supported(fields, "location_entity_ids")) {
    for (const location of questLocations(stage)) {
      const id = location.entity_id;
      if (location.role !== "location" || !isQuestPlaceId(id)) continue;
      const name = location.name_zh?.trim() || location.name_en?.trim();
      if (name && !places.some(item => item.id === id)) places.push({ id, name, basis: "攻略地区" });
    }
  }

  // Only reuse links already emitted by questTextFragment after its range and overlap checks.
  function body(field: "next" | "hint" | "recap" | "warning") {
    const path = `${field}_zh` as const;
    const block = content?.querySelector(`p.quest-step__${field}`);
    if (!block || !stage[path]?.trim() || !supported(fields, path)) return "";
    for (const link of block.querySelectorAll<HTMLAnchorElement>("a.questline-link")) {
      const name = link.textContent?.trim();
      const match = stage.mentions?.find(item => item.field_path === path && item.mapping_status === "mapped"
        && item.label === name && isQuestPlaceId(item.entity_id) && entryHash(item.entity_id) === link.hash);
      if (!name || !match?.entity_id || places.some(place => place.id === match.entity_id)) continue;
      const linked: Place = { name, id: match.entity_id, basis: field === "hint" ? "提示提及" : "正文提及" };
      places.push(linked);
      if (field === "next") linkedAction.push(linked);
    }
    return block.textContent ?? "";
  }
  const action = body("next"), hint = body("hint");
  body("recap");
  body("warning");
  const cue = guideClue(stage, actor, action, hint);
  if (!cue) return places;
  // Change the description only when the linked span is the exact occurrence
  // in the meeting instruction. An editorial cue never supplies a link.
  const linked = linkedAction.find(item => item.name === cue.place);
  if (linked && cue.meeting && action.indexOf(cue.place) === action.lastIndexOf(cue.place)) {
    linked.basis = "会面线索";
  } else if (!places.some(item => item.name === cue.place)) {
    const basis = cue.meeting ? "会面线索" : action.includes(cue.place) ? "正文提及" : "提示提及";
    places.push({ name: cue.place, basis });
  }
  return places;
}

function connect(stops: Map<JournalStep, Stop>) {
  const ids = new Set<string>(), duplicate = new Set<string>();
  const targets = new Map([...stops].map(([step, stop]) => [step.data.stage_id, stop]));
  for (const step of stops.keys()) {
    for (const edge of step.data.transitions ?? []) {
      const target = edge?.to_stage_id && targets.get(edge.to_stage_id);
      if (target) target.incoming++;
      if (!edge?.transition_id) continue;
      if (ids.has(edge.transition_id)) duplicate.add(edge.transition_id);
      ids.add(edge.transition_id);
    }
  }
  for (const [step, from] of stops) {
    if (step.data.script_verification_status === "conflicted") continue;
    for (const { target, edge } of step.routes) {
      const to = stops.get(target);
      if (!to || target.order <= step.order || target.data.script_verification_status === "conflicted"
        || !edge.transition_id || duplicate.has(edge.transition_id)
        || !Array.isArray(edge.field_evidence) || !["from_stage_id", "to_stage_id", "transition_type"]
          .every(path => supported(edge.field_evidence, path))) continue;
      const leg = { edge, from, to };
      from.next.push(leg);
      to.previous.push(leg);
    }
  }
}

function plain({ from, to, edge }: Leg) {
  return edge.transition_type === "normal" && !edge.condition_ids.length && !edge.branch_group
    && from.step.data.transitions.length === 1 && to.incoming === 1;
}

// Missing stops may be crossed only on a single unconditional path. A branch
// or merge is always a boundary, even when just one side has a known location.
function neighbour(first: Leg, direction: "previous" | "next") {
  const destination = (leg: Leg) => direction === "previous" ? leg.from : leg.to;
  let stop = destination(first);
  if (stop.places.length) return stop;
  if (!plain(first)) return;
  while (!stop.places.length) {
    const next = stop[direction][0];
    if (!next || !plain(next)) return;
    stop = destination(next);
  }
  return stop;
}

function routeChoice({ from, edge }: Leg, target: Stop) {
  const routes = [...from.row.querySelectorAll<HTMLElement>(".quest-branch[data-quest-transition]")];
  const option = routes.find(item => item.dataset.questTransition === edge.transition_id);
  const group = routes.filter(item => from.step.routes.some(route =>
    route.edge.transition_id === item.dataset.questTransition && route.edge.branch_group === edge.branch_group));
  const choice = edge.transition_type !== "normal" || from.step.data.transitions.length > 1;
  const name = choice && edge.label_zh && supported(edge.field_evidence, "label_zh")
    ? questRouteLabel(edge, edge.label_zh).split(/[：；]/u)[0] : undefined;
  return () => {
    const state = option?.hasAttribute("data-route-selected") ? "已选"
      : option && group.some(item => item.hasAttribute("data-route-selected")) ? "另一路"
      : target.row.dataset.questRoute === "other" ? "另一路"
      : target.row.dataset.questRoute === "chosen" ? "已选" : "";
    return [state, name].filter(Boolean).join(" · ");
  };
}

function itinerary(stop: Stop, entry: EntryIdentity) {
  const panel = element("details", "quest-itinerary");
  const summary = element("summary", undefined, "行踪线索");
  summary.id = stop.row.id + "-itinerary";
  const list = element("div", "quest-itinerary__stops");
  const jumps = new Map<HTMLAnchorElement, string>();
  const choices: Array<() => void> = [];
  let directStop = false;
  const add = (target: Stop, label: string, routes?: Leg[]) => {
    const line = element("div", "quest-itinerary__stop");
    const direction = element("span", "quest-itinerary__direction", label);
    if (routes) {
      const jump = stepLink(entry, target.row, `第 ${target.step.order} 步`);
      jump.id = `${summary.id}-step-${list.childElementCount}`;
      jump.setAttribute("aria-label", [label, jump.textContent, target.step.name].join(" · "));
      // A closed disclosure isn't a visible way back from another step.
      delete jump.dataset.questAnchor;
      jumps.set(jump, target.row.id);
      direction.append(jump);
    }
    line.append(direction);
    const values = element("span", "quest-itinerary__values");
    if (routes) {
      const labels = routes.map(leg => routeChoice(leg, target));
      const selected = element("span", "quest-itinerary__choice");
      choices.push(() => {
        selected.textContent = [...new Set(labels.map(read => read()).filter(Boolean))].join(" / ");
        selected.hidden = !selected.textContent;
      });
      values.append(selected);
    }
    for (const place of target.places) {
      const part = element("span", "quest-itinerary__place");
      if (place.id) {
        const link = textLink(entryHash(place.id), place.name, "questline-link");
        link.id = `${summary.id}-place-${list.childElementCount}-${values.childElementCount}`;
        part.append(link);
      } else part.append(place.name);
      part.append(element("small", "muted", place.basis));
      values.append(part);
    }
    line.append(values);
    list.append(line);
  };
  const adjacent = (side: "previous" | "next") => {
    const destinations = new Map<Stop, Leg[]>();
    for (const leg of stop[side]) {
      const target = neighbour(leg, side);
      if (!target) continue;
      const routes = destinations.get(target) ?? [];
      routes.push(leg);
      destinations.set(target, routes);
    }
    for (const [target, routes] of [...destinations].sort(([a], [b]) => a.step.order - b.step.order)) {
      const leg = routes[0]!;
      const direct = target === leg.from || target === leg.to;
      directStop ||= direct;
      const label = side === "previous" ? stop.incoming > 1 ? "来自" : direct ? "上一步" : "前一处"
        : leg.edge.transition_type === "failure" ? "中断" : leg.edge.transition_type === "exclusive" ? "分支"
        : leg.edge.transition_type === "optional" ? "可选" : "下一处";
      add(target, label, routes);
    }
  };
  adjacent("previous");
  if (stop.places.length) add(stop, "本步");
  adjacent("next");
  if (!jumps.size || (!directStop && !stop.places.length && jumps.size === 1)) return;
  panel.append(summary, list);
  const update = () => { for (const mark of choices) mark(); };
  panel.addEventListener("toggle", () => {
    for (const [link, id] of jumps) {
      if (panel.open) link.dataset.questAnchor = id;
      else delete link.dataset.questAnchor;
    }
    if (panel.open) update();
  });
  const body = stop.row.querySelector(".quest-step__body");
  if (!body) return;
  let refs = body.querySelector(".quest-step__references");
  if (!refs) {
    refs = element("div", "quest-step__references");
    body.append(refs);
  }
  refs.insertBefore(panel, refs.querySelector(":scope > .questline-evidence"));
  return () => { if (panel.open) update(); };
}

export function mountQuestItinerary(
  root: HTMLElement, detail: EntryDetailResponse, book: DatasetChoice, saved?: QuestPosition["panels"],
) {
  if (isEn() || book.capabilities?.quest_places !== true || detail.mod_item) return;
  const section = root.matches(".quest-reading") ? root : root.querySelector<HTMLElement>(".quest-reading");
  if (!section?.dataset.questId || section.querySelector(".quest-itinerary")) return;
  const prefix = questProgressPrefix(book);
  const [source, duplicate] = detail.sections.filter(s => s.kind === "questline" && s.data?.quest_id === section.dataset.questId);
  if (!prefix || !source || duplicate || !questProgressKey(prefix, detail, source)) return;
  const rows = [...section.querySelectorAll<HTMLElement>(".questline-stages > .questline-stage")];
  const rendered = new Map(rows.map(row => [row.id, row]));
  if (!rows.length || rendered.size !== rows.length) return;
  const quest = source.data as unknown as QuestlineData;
  const steps = journalSteps(quest, new Set(rendered.keys()));
  if (steps.length !== rows.length || steps.length !== quest.stages.length) return;
  const stops = new Map<JournalStep, Stop>();
  for (const step of steps) {
    const row = rendered.get(step.id)!;
    const places = stagePlaces(step.data, row, detail.entry.entity_id);
    stops.set(step, { step, row, places, incoming: 0, previous: [], next: [] });
  }
  connect(stops);
  const updates = [...stops.values()].map(stop => itinerary(stop, detail.entry));
  if (!updates.some(Boolean)) return;
  restoreQuestStops(section, saved);
  section.addEventListener("click", event => {
    if (event.target instanceof Element && event.target.closest(".quest-route-pick")) {
      for (const update of updates) update?.();
    }
  });
}
