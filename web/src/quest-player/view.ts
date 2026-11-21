import type { DetailSection, EntryDetailResponse, QuestlineData, QuestStageData } from "../api/types";
import { renderQuestStage } from "../entry-detail/registry";
import { questStageAnchor } from "../entry-detail/quest-text";
import { ProgressStore } from "./storage";
import { candidates, conditionKey, conflicts, type SpoilerLevel, type StageStatus, type ConditionStatus } from "./state";

function node<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string): HTMLElementTagNameMap[K] {
  const result = document.createElement(tag);
  if (text !== undefined) result.textContent = text;
  if (tag === "button") result.className = "button button--quiet";
  return result;
}
function choice<T extends string>(label: string, values: readonly (readonly [T, string])[], selected: T, change: (value: T) => void, name: string): HTMLLabelElement {
  const wrapper = node("label", label); wrapper.className = "field";
  const select = node("select"); select.name = name;
  for (const [value, text] of values) { const option = node("option", text); option.value = value; select.append(option); }
  select.value = selected; select.addEventListener("change", () => change(select.value as T)); wrapper.append(select); return wrapper;
}

/** Only construct allowed DOM. A folded original Wiki is never mounted behind this view. */
export function mountQuestPlayer(root: HTMLElement, section: DetailSection, response: EntryDetailResponse, fingerprint: string, dataset = "eldenring"): () => void {
  const quest = section.data as unknown as QuestlineData;
  const ordered = [...quest.stages].sort((a, b) => a.display_order - b.display_order || a.stage_id.localeCompare(b.stage_id));
  let slot = "1", confirmingReset = false, disposed = false;
  const createStore = () => new ProgressStore({ profile: response.profile, quest: quest.quest_id,
    version: response.data_version || response.build_id || null, fingerprint, slot,
    ...(dataset !== "eldenring" ? { dataset } : {}) }, quest);
  let store = createStore();
  const number = (id: string): number => ordered.findIndex(stage => stage.stage_id === id) + 1;
  const draw = (focusName?: string): void => {
    if (disposed) return;
    const shell = node("details"); shell.className = "detail-section quest-player"; shell.dataset.sectionKind = "questline";
    shell.open = root.querySelector<HTMLDetailsElement>("details")?.open ?? false;
    shell.append(node("summary", "角色支线 · 手动进度"));
    shell.append(node("p", "手动记录支线进度，自动保存在当前浏览器。"));
    const controls = node("div"); controls.className = "quest-player-controls";
    controls.append(choice("本地记录槽", [["1", "记录 1"], ["2", "记录 2"], ["3", "记录 3"]], slot, value => {
      slot = value; store = createStore(); confirmingReset = false; draw("slot");
    }, "slot"));
    controls.append(choice<SpoilerLevel>("提示等级", [["low", "低提示 · 隐藏原文"], ["stage", "揭示当前与已完成阶段"], ["full", "完整流程 · 揭示全部剧情"]], store.state.spoiler, value => {
      store.update(state => { state.spoiler = value; }); draw("spoiler");
    }, "spoiler"));
    controls.append(choice("主动选择当前阶段", [["", "尚未选择"], ...ordered.map(stage => [stage.stage_id, `阶段 ${number(stage.stage_id)}`] as const)], store.state.current ?? "", value => {
      store.update(state => { state.current = value || null; }); draw("current");
    }, "current"));
    shell.append(controls);
    const status = node("p", store.message || (store.temporary ? "临时模式：刷新后进度不保留。" : "进度保存在此浏览器。"));
    status.setAttribute("role", "status"); shell.append(status);
    for (const message of conflicts(quest, store.state)) { const warning = node("p", message); warning.setAttribute("role", "alert"); shell.append(warning); }
    const actions = node("div"); actions.className = "detail-control-actions";
    const undo = node("button", "撤销上次修改"); undo.type = "button"; undo.disabled = !store.canUndo; undo.name = "undo";
    undo.addEventListener("click", () => { store.undo(); draw("undo"); }); actions.append(undo);
    const reset = node("button", confirmingReset ? "确认重置当前记录" : "重置当前记录"); reset.type = "button"; reset.name = "reset";
    reset.addEventListener("click", () => {
      if (!confirmingReset) { confirmingReset = true; draw("reset"); return; }
      store.reset(); confirmingReset = false; draw("reset");
    }); actions.append(reset);
    if (confirmingReset) {
      const cancel = node("button", "取消重置"); cancel.type = "button";
      cancel.addEventListener("click", () => { confirmingReset = false; draw("reset"); }); actions.append(cancel);
    }
    shell.append(actions);
    if (store.blocked) {
      controls.querySelectorAll("select:not([name=slot])").forEach(select => { (select as HTMLSelectElement).disabled = true; });
      root.replaceChildren(shell); root.querySelector<HTMLElement>(`[name="${focusName ?? ""}"]`)?.focus(); return;
    }
    const current = ordered.find(stage => stage.stage_id === store.state.current);
    if (current) {
      const currentHeading = node("h3", `当前阶段 ${number(current.stage_id)} · 手动确认`);
      currentHeading.tabIndex = -1;
      const resume = node("button", "回到当前阶段"); resume.type = "button";
      resume.className = "button button--quiet";
      resume.onclick = () => {
        const target = document.getElementById(questStageAnchor(current.stage_id)) ?? currentHeading;
        target.focus({ preventScroll: true });
        target.scrollIntoView({ block: "start" });
      };
      controls.append(resume);
      shell.append(currentHeading);
      shell.append(choice<StageStatus>("阶段状态", [["unknown", "未知"], ["not_completed", "未完成"], ["completed", "已完成"]], store.state.stages[current.stage_id] ?? "unknown", value => {
        store.update(state => { state.stages[current.stage_id] = value; }); draw("stage-status");
      }, "stage-status"));
      current.conditions.forEach((condition, index) => {
        const key = conditionKey(current.stage_id, condition.condition_id);
        shell.append(choice<ConditionStatus>(`条件 ${index + 1}`, [["unknown", "待确认"], ["not_met", "未满足"], ["met", "已满足"]], store.state.conditions[key] ?? "unknown", value => {
          store.update(state => { state.conditions[key] = value; }); draw(`condition-${index}`);
        }, `condition-${index}`));
      });
      const types = { normal: "后续步骤", optional: "可选分支", exclusive: "互斥分支", failure: "失败分支", terminal: "终止分支" };
      for (const [index, candidate] of candidates(quest, store.state).entries()) {
        const { edge } = candidate;
        const row = node("div"); row.className = "quest-player-candidate";
        row.append(node("p", `${types[edge.transition_type]} ${index + 1} · ${candidate.status === "ready" ? "根据手动记录可继续" : candidate.status === "blocked" ? "条件未满足" : "仍需确认"}`));
        if (["optional", "exclusive", "failure"].includes(edge.transition_type)) {
          const label = node("label"); const input = node("input"); input.type = "checkbox"; input.name = `branch-${index}`;
          input.checked = store.state.branches[edge.transition_id] === true;
          input.addEventListener("change", () => { store.update(state => { state.branches[edge.transition_id] = input.checked; }); draw(input.name); });
          label.append(input, " 我确认选择此分支（可撤销）"); row.append(label);
        }
        if (edge.to_stage_id && ordered.some(stage => stage.stage_id === edge.to_stage_id)) {
          const go = node("button", `主动选择阶段 ${number(edge.to_stage_id)}`); go.type = "button";
          go.addEventListener("click", () => { store.update(state => { state.current = edge.to_stage_id!; }); draw("current"); }); row.append(go);
        }
        shell.append(row);
      }
      if (conflicts(quest, store.state).length) {
        // Keep choices available for correction while recommendations remain paused.
        current.transitions.filter(edge => edge.transition_type === "exclusive").forEach((edge, index) => {
          const label = node("label"); const checkbox = node("input"); checkbox.type = "checkbox"; checkbox.checked = !!store.state.branches[edge.transition_id];
          checkbox.name = `conflict-${index}`;
          checkbox.addEventListener("change", () => { store.update(state => { state.branches[edge.transition_id] = checkbox.checked; }); draw("current"); });
          label.append(checkbox, `互斥选择 ${index + 1}`); shell.append(label);
        });
      }
      if (!current.transitions.length) shell.append(node("p", "没有已收录的后续分支。不会按阶段排序推测下一步。"));
    }
    if (store.state.spoiler === "stage") {
      for (const stage of ordered.filter(stage => stage.stage_id === store.state.current || store.state.stages[stage.stage_id] === "completed")) {
        if (store.state.revealed.includes(stage.stage_id)) continue;
        const reveal = node("button", `主动揭示阶段 ${number(stage.stage_id)} 原文（可能提及后续剧情）`); reveal.type = "button";
        reveal.addEventListener("click", () => { store.update(state => { state.revealed.push(stage.stage_id); }); draw("current"); }); shell.append(reveal);
      }
    }
    const visible = ordered.filter(stage => store.state.spoiler === "full" || store.state.spoiler === "stage"
      && store.state.revealed.includes(stage.stage_id) && (stage.stage_id === store.state.current || store.state.stages[stage.stage_id] === "completed"));
    if (store.state.spoiler === "low") shell.append(node("p", "原文、地点、奖励与分支说明已隐藏。了解条件含义前，请主动选择揭示当前阶段。"));
    if (visible.length) {
      const directory = node("nav"); directory.className = "questline-directory"; directory.setAttribute("aria-label", "已揭示阶段目录");
      const list = node("ol"); list.className = "questline-stages";
      const allowed = new Set(visible.map(stage => stage.stage_id));
      const filtered: QuestStageData[] = visible.map(stage => ({ ...stage, transitions: stage.transitions.filter(edge => !edge.to_stage_id || allowed.has(edge.to_stage_id)) }));
      const map = new Map(filtered.map(stage => [stage.stage_id, stage]));
      for (const stage of filtered) {
        const card = renderQuestStage(stage, response.entry, map);
        const button = node("button", `${number(stage.stage_id)}. ${stage.title_zh ?? stage.title_en ?? "阶段"}`); button.type = "button";
        if (stage.stage_id === current?.stage_id) {
          button.setAttribute("aria-current", "step");
          card.classList.add("questline-stage--current");
        }
        button.addEventListener("click", () => { card.scrollIntoView({ block: "start" }); card.focus(); }); directory.append(button); list.append(card);
      }
      shell.append(directory, list);
    }
    root.replaceChildren(shell);
    if (focusName) root.querySelector<HTMLElement>(`[name="${focusName}"]`)?.focus();
  };
  draw();
  const changed = (event: StorageEvent): void => {
    if (event.key !== store.key && event.key !== null) return;
    store.blocked = true; store.message = "其他页面已更改此进度，请刷新复核；本页未覆盖记录。"; draw();
  };
  window.addEventListener("storage", changed);
  return () => { disposed = true; window.removeEventListener("storage", changed); };
}
