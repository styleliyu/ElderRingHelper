import type {
  EntryIdentity, QuestConditionData, QuestEntityLink, QuestEvidence, QuestlineData, QuestRewardData, QuestStageData, QuestTransitionData,
} from "../api/types";
import { isEn, t } from "../i18n";
import { entryHash } from "../router";
import { activateQuestStage, flowLinkId } from "./quest-navigation";
import { questStageAnchor } from "./quest-text";
import "./quest-flow.css";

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
  places: QuestEntityLink[];
  rank: number;
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string, text?: string) {
  const out = document.createElement(tag);
  out.className = cls;
  if (text) out.textContent = text;
  return out;
}

function control(text: string, action: () => void, cls = "quest-flow__control") {
  const button = node("button", cls, text);
  button.type = "button";
  button.onclick = action;
  return button;
}

function localized(zh?: string | null, en?: string | null) {
  return (isEn() ? en?.trim() || zh?.trim() : zh?.trim() || en?.trim()) || "";
}

function title(step: Step) {
  return localized(step.data.title_zh, step.data.title_en) || t("未命名步骤", "Untitled step");
}

function numbered(step: Step) {
  return `${step.data.display_order}. ${title(step)}`;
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
const warning = (step: Step) => localized(step.data.warning_zh, step.data.warning_en);
const isChoice = (step: Step) => step.routes.length > 1
  || step.routes.some(({ edge }) => risk(edge.transition_type) || edge.transition_type === "optional");

function name(link: QuestEntityLink) {
  return localized(link.name_zh, link.name_en);
}

function validLink(link: QuestEntityLink, role: "location" | "reward") {
  return link.role === role && Boolean(name(link)) && /^(?:er|demo):[a-z0-9_-]+:[a-z0-9_.:-]+$/i.test(link.entity_id)
    && (role === "location" ? /^(?:er|demo):(?:place|location):/.test(link.entity_id)
      : !/^(?:er|demo):(?:npc|character|place|location):/.test(link.entity_id));
}

function rewardLink(reward: QuestRewardData) {
  return reward.mapping_status === "mapped" && reward.entity && validLink(reward.entity, "reward") ? reward.entity : undefined;
}

function visibleSteps(shell: HTMLElement, data: QuestlineData) {
  const rendered = new Map([...shell.querySelectorAll<HTMLElement>(".questline-stage")].map(el => [el.id, el]));
  const nodes = new Map<string, Step>();
  const sorted = [...data.stages].sort((a, b) => a.display_order - b.display_order || a.stage_id.localeCompare(b.stage_id));
  for (const stage of sorted) {
    const article = rendered.get(questStageAnchor(stage.stage_id));
    if (!article || nodes.has(stage.stage_id)) continue;
    const places = stage.locations.filter(item => validLink(item, "location"));
    nodes.set(stage.stage_id, { data: stage, article, sources: new Set(), routes: [], places, rank: -1 });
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

// Layout only. Order breaks ties, never creates a link across missing or disconnected stages.
function layers(steps: Step[]): Step[][][] {
  const parts: Step[][][] = [];
  const unvisited = new Set(steps);
  for (const root of steps) {
    if (!unvisited.delete(root)) continue;
    const component = [root];
    for (const item of component) {
      for (const target of [...item.sources, ...item.routes.map(route => route.target)]) {
        if (target && unvisited.delete(target)) component.push(target);
      }
    }
    const rows: Step[][] = [];
    const remaining = new Set(component.sort((a, b) => a.data.display_order - b.data.display_order));
    while (remaining.size) {
      const row = [...remaining].filter(item => ![...item.sources].some(prior => remaining.has(prior)));
      // A cycle has no root. Its return edge stays visible as an explicit reference.
      if (!row.length) row.push(remaining.values().next().value!);
      for (const item of row) {
        remaining.delete(item);
        item.rank = rows.length;
      }
      rows.push(row);
    }
    parts.push(rows);
  }
  return parts;
}

function wires(row: Step[], next: Step[]) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("viewBox", "0 0 100 30");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.classList.add("quest-flow__wires");
  const spot = (index: number, count: number) => (index + .5) * 100 / count;
  row.forEach((step, i) => {
    for (const { edge, target } of step.routes) {
      if (!target || !next.includes(target)) continue;
      const from = spot(i, row.length);
      const to = spot(next.indexOf(target), next.length);
      const connector = document.createElementNS(ns, "path");
      connector.setAttribute("d", `M${from} 0 C${from} 19 ${to} 11 ${to} 29 M${to - .8} 24 L${to} 29 L${to + .8} 24`);
      connector.setAttribute("vector-effect", "non-scaling-stroke");
      connector.setAttribute("data-flow-kind", edge.transition_type);
      svg.append(connector);
    }
  });
  return svg;
}

function evidence(items: QuestEvidence[], stage: QuestStageData) {
  if (stage.script_verification_status === "conflicted") return t("资料有分歧", "Conflicting sources");
  if (items.some(item => item.level === "reviewed_derivation")) return t("审核推断", "Reviewed inference");
  const backed = items.filter(item => item.source_refs?.some(ref => ref.source_id));
  if (stage.script_verification_status !== "unverified" && backed.some(item => item.level === "game_script"
    && item.source_refs?.some(ref => ref.source_id && ref.kind !== "opinion"))) return t("有脚本依据", "Script evidence");
  if (backed.some(item => item.level === "guide")) return t("攻略记录", "Guide");
  return t("依据待确认", "Unverified");
}

function short(text: string) {
  const chars = Array.from(text);
  return chars.length > 108 ? chars.slice(0, 107).join("") + "…" : text;
}

function placeNames(step: Step) {
  return step.places.map(name).join(t("、", ", "));
}

function rewardNames(step: Step) {
  return step.data.rewards.flatMap(item => {
    const entity = rewardLink(item);
    return entity ? [name(entity)] : [];
  }).join(t("、", ", "));
}

function visit(step: Step) {
  activateQuestStage(step.article);
}

function shape(step: Step, useItinerary: boolean) {
  const card = control("", () => visit(step), "quest-flow__node");
  card.dataset.flowStep = step.article.id;
  card.id = (useItinerary ? "stops-" : "route-") + step.article.id;
  card.setAttribute("aria-controls", step.article.id);
  const labels = node("span", "quest-flow__labels");
  const badge = (text: string, key?: string) => {
    const label = node("span", "quest-flow__badge", text);
    if (key) label.dataset.flowKind = key;
    labels.append(label);
  };
  card.append(node("span", "quest-flow__title", numbered(step)));
  if (warning(step)) badge(t("有提示", "Caution"), "warning");
  if (step.data.script_verification_status === "conflicted") badge(t("资料分歧", "Conflicting sources"), "warning");
  if (useItinerary) {
    const place = placeNames(step);
    badge(place || t("地点未记录", "Location unknown"));
    const risks = step.routes.filter(({ edge }) => risk(edge.transition_type)).map(kindName);
    for (const label of new Set(risks)) badge(label, "warning");
    const rewards = rewardNames(step);
    if (rewards) badge(rewards, "reward");
  } else {
    if ([...step.sources].filter(source => source.rank < step.rank).length > 1) badge(t("合流", "Merge"), "merge");
    if (step.data.rewards.some(rewardLink)) badge(t("奖励", "Reward"), "reward");
    if (!step.routes.length) badge(t("后续未知", "Next unknown"));
    for (const route of step.routes) {
      const { target } = route;
      const destination = !target ? "" : target === step ? t(" · 本步", " · Here")
        : ` ${target.rank <= step.rank ? "↩" : "→"} ${target.data.display_order}`;
      badge(kindName(route) + destination, route.edge.transition_type);
    }
  }
  card.append(labels);
  return card;
}

function drawRoute(parts: Step[][][]) {
  const route = node("div", "quest-flow__route");
  for (const [index, rows] of parts.entries()) {
    const component = node("div", "quest-flow__component");
    if (index) component.append(node("p", "quest-flow__separate", t("独立记录 · 未收录衔接步骤", "Separate record · No connection recorded")));
    for (const [i, row] of rows.entries()) {
      const group = node("div", "quest-flow__row");
      group.style.setProperty("--count", String(row.length));
      if (row.length > 3) group.classList.add("quest-flow__row--many");
      for (const step of row) group.append(shape(step, false));
      component.append(group);
      const next = rows[i + 1];
      if (next && row.length <= 3 && next.length <= 3) component.append(wires(row, next));
    }
    route.append(component);
  }
  return route;
}

function addEntry(parent: HTMLElement, entity: QuestEntityLink, key: string, suffix = "") {
  const link = node("a", "questline-link", name(entity) + suffix);
  link.href = entryHash(entity.entity_id);
  link.dataset.flowKey = key;
  parent.append(link);
}

function assets(step: Step) {
  const area = node("div", "quest-flow__assets");
  const { data } = step;
  if (step.places.length) {
    const line = node("div", "quest-flow__line");
    line.append(node("span", "muted", t("本步地点", "Location")));
    step.places.forEach((place, i) => addEntry(line, place, "place-" + i));
    line.append(node("small", "muted", evidence(data.field_evidence.filter(item => item.field_path === "location_entity_ids"), data)));
    area.append(line);
  }
  for (const [i, reward] of data.rewards.entries()) {
    const entity = rewardLink(reward);
    const line = node("div", "quest-flow__line");
    line.append(node("span", "muted", t("奖励", "Reward")));
    if (entity) {
      addEntry(line, entity, "reward-" + i, reward.amount != null && reward.amount > 1 ? " × " + reward.amount : "");
      const fields = reward.field_evidence.filter(item => ["entity_id", "mapping_status"].includes(item.field_path));
      line.append(node("small", "muted", evidence(fields, data)));
    } else {
      const label = localized(reward.name_zh, reward.name_en);
      line.append(node("span", "muted", [label, t("对应物品待确认", "Item unconfirmed")].filter(Boolean).join(" · ")));
    }
    area.append(line);
  }
  return area;
}

function conditionLine(stage: QuestStageData, condition?: QuestConditionData, branch = false) {
  const text = localized(condition?.summary_zh, condition?.summary_en);
  const line = node("p", "quest-flow__condition");
  if (text && condition) {
    const label = condition.condition_type === "guide_instruction" ? t("攻略提示", "Guide note")
      : branch ? t("条件", "Condition") : t("前置", "Prerequisite");
    line.append(label + " · " + short(text), node("small", "muted", " · " + evidence(condition.field_evidence, stage)));
  } else if (branch) line.textContent = t("分支条件尚未核实", "Branch condition unverified");
  return line;
}

function inspect(step: Step, entry: EntryIdentity, select: (target: Step) => void) {
  const panel = node("section", "quest-flow__inspector");
  panel.dataset.flowOrigin = step.article.id;
  const heading = node("h4", "quest-flow__heading", numbered(step));
  heading.setAttribute("aria-live", "polite");
  const jump = node("a", "quest-flow__jump text-link", t("阅读本步正文 ↓", "Read full step ↓"));
  jump.dataset.questAnchor = step.article.id;
  jump.href = entryHash(entry.entity_id) + "?anchor=" + encodeURIComponent(step.article.id);
  panel.append(heading, jump);
  if (step.sources.size) {
    const inputs = node("div", "quest-flow__line");
    inputs.append(node("span", "muted", t("前序步骤", "Preceding steps")));
    for (const source of step.sources) {
      const label = `← ${numbered(source)}`;
      const place = placeNames(source);
      inputs.append(control(place ? `${label} · ${place}` : label, () => select(source), "quest-flow__walk"));
    }
    panel.append(inputs);
  }
  const { data, routes } = step;
  if (data.script_verification_status === "conflicted") {
    panel.append(node("p", "quest-flow__danger", t("资料有分歧，触发条件待核实。", "Sources disagree about this step.")));
  }
  if (warning(step)) panel.append(node("p", "quest-flow__danger", t("提示 · ", "Note · ") + short(warning(step))));
  const used = new Set(routes.flatMap(route => route.edge.condition_ids));
  for (const condition of data.conditions) {
    if (condition.condition_type === "guide_instruction" || used.has(condition.condition_id)) continue;
    const line = conditionLine(data, condition);
    if (line.textContent) panel.append(line);
  }
  const items = assets(step);
  if (items.childElementCount) panel.append(items);
  const outcomes = node("div", "quest-flow__outcomes");
  if (!routes.length) outcomes.append(node("p", "muted", t("后续走向尚无记录。", "No follow-up documented.")));
  if (routes.some(route => risk(route.edge.transition_type))) {
    outcomes.append(node("p", "quest-flow__danger",
      t("选择可能影响其他路线或奖励，补救办法尚未核实。", "Choices may affect other paths or rewards. Recovery is unverified.")));
  }
  for (const route of routes) {
    const { edge, target } = route;
    const option = node("div", "quest-flow__option");
    option.dataset.flowKind = edge.transition_type;
    const basis = evidence(edge.field_evidence, data);
    option.append(node("strong", "quest-flow__kind", kindName(route)), node("small", "muted", basis));
    const action = localized(edge.label_zh, edge.label_en);
    if (action) option.append(node("p", "quest-flow__action", short(action)));
    else if (risk(edge.transition_type)) option.append(node("p", "muted", t("触发动作未记录", "Trigger unknown")));
    for (const id of new Set(edge.condition_ids)) {
      const condition = data.conditions.find(item => item.condition_id === id);
      option.append(conditionLine(data, condition, true));
    }
    if (target === step) option.append(node("p", "muted", t("仍在本步", "Stay on this step")));
    else if (target) {
      const label = `→ ${numbered(target)}`;
      const place = placeNames(target);
      const next = control(place ? `${label} · ${place}` : label, () => select(target), "quest-flow__walk");
      next.dataset.flowTarget = target.article.id;
      const rewards = rewardNames(target);
      if (rewards) option.append(node("p", "quest-flow__preview",
        t("下一步记录的奖励 · ", "Rewards listed for the next step · ") + rewards));
      option.append(next);
    }
    outcomes.append(option);
  }
  panel.append(outcomes);
  return panel;
}

export function mountQuestFlow(shell: HTMLElement, entry: EntryIdentity, data: QuestlineData) {
  if (shell.querySelector(".quest-flow")) return;
  const steps = visibleSteps(shell, data);
  if (!steps.length) return;
  const flow = node("section", "quest-flow");
  const toolbar = node("div", "quest-flow__toolbar");
  const body = node("div", "quest-flow__body");
  const viewport = node("div", "quest-flow__viewport");
  const parts = layers(steps);
  const route = drawRoute(parts);
  const stops = node("div", "quest-flow__stops");
  const showStops = steps.some(step => step.places.length || step.data.rewards.length);
  const decisions = steps.filter(isChoice);
  let current: Step | undefined;
  let itinerary = false;
  const routeBtn = control(t("流程图", "Flow"), () => view(false));
  const stopsBtn = control(t("行踪与奖励", "Locations & rewards"), () => view(true));
  routeBtn.dataset.flowView = "route";
  stopsBtn.dataset.flowView = "stops";
  toolbar.append(routeBtn);
  if (showStops) {
    toolbar.append(stopsBtn);
    stops.append(node("p", "quest-flow__note", t("按步骤列出有记录的地点。具体站位以步骤说明为准。",
      "Locations are recorded by step. Check the step for the exact position.")));
    for (const step of steps) stops.append(shape(step, true));
  }
  if (decisions.length) {
    const cycle = control(t(`跳到选择 · ${decisions.length}`, `Decision points · ${decisions.length}`), () => {
      view(false);
      select(decisions.find(step => step.data.display_order > (current?.data.display_order ?? -1)) ?? decisions[0]!);
    });
    cycle.dataset.flowView = "decisions";
    toolbar.append(cycle);
  }
  viewport.append(route, stops);
  body.append(viewport);
  flow.append(toolbar, body);
  const before = shell.querySelector(".questline-directory, .questline-stages");
  if (before) before.before(flow);
  else shell.append(flow);

  function focusCurrent(focus: boolean) {
    const selected = (itinerary ? stops : route).querySelector<HTMLElement>('[aria-current="step"]');
    if (!selected) return;
    if (focus) selected.focus({ preventScroll: true });
    const viewportRect = viewport.getBoundingClientRect();
    const rect = selected.getBoundingClientRect();
    if (rect.top < viewportRect.top || rect.bottom > viewportRect.bottom) {
      viewport.scrollTop += rect.top - viewportRect.top - (viewportRect.height - rect.height) / 2;
    }
  }

  function markReturnLinks() {
    if (!current) return;
    for (const link of body.querySelectorAll<HTMLAnchorElement>("a[data-flow-key]")) {
      link.id = flowLinkId(current.article.id, link.dataset.flowKey!, itinerary);
    }
  }

  function view(useStops: boolean) {
    itinerary = useStops;
    route.hidden = itinerary;
    stops.hidden = !itinerary;
    routeBtn.setAttribute("aria-pressed", String(!itinerary));
    stopsBtn.setAttribute("aria-pressed", String(itinerary));
    markReturnLinks();
    focusCurrent(false);
  }

  function select(step: Step) {
    visit(step);
    focusCurrent(true);
  }

  function sync(anchor: string) {
    const step = steps.find(item => item.article.id === anchor);
    if (!step || current === step) return;
    current = step;
    for (const target of viewport.querySelectorAll<HTMLElement>("[data-flow-step]")) {
      if (target.dataset.flowStep === anchor) target.setAttribute("aria-current", "step");
      else target.removeAttribute("aria-current");
    }
    const old = body.querySelector(".quest-flow__inspector");
    const next = inspect(step, entry, select);
    if (old) old.replaceWith(next);
    else body.append(next);
    markReturnLinks();
    focusCurrent(false);
  }

  flow.addEventListener("quest-stage-change", event => sync((event as CustomEvent<string>).detail));
  for (const step of steps) {
    const back = control(t("↑ 在流程图中查看", "↑ Show in flow"), () => {
      view(false);
      select(step);
      flow.scrollIntoView?.({ block: "start", behavior: "instant" });
    }, "quest-flow__return");
    step.article.querySelector(".quest-step__content")?.append(back);
  }
  view(false);
  const initial = steps.find(step => step.article.querySelector(".quest-step[open]")) ?? steps[0]!;
  sync(initial.article.id);
}
