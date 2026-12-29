import type { EntryDetailResponse, EntryIdentity } from "../api/types";
import { t } from "../i18n";
import { stepLink } from "./quest-reward-index";

export interface QuestPosition {
  entityId: string;
  buildId: string;
  dataVersion: string | null;
  profile: string;
  open: boolean;
  stage: string | null;
  focusId: string | null;
  scrollY: number;
}

export function activateQuestStage(stage: HTMLElement): void {
  const quest = stage.closest(".quest-reading");
  if (!quest) return;
  for (const item of quest.querySelectorAll<HTMLElement>(".questline-stage")) {
    const selected = item === stage;
    item.classList.toggle("questline-stage--current", selected);
    item.ariaCurrent = selected ? "step" : null;
  }
}

export function revealQuestStage(container: HTMLElement, anchor: string, origin?: { source: HTMLElement; entry: EntryIdentity }): boolean {
  const stage = [...container.querySelectorAll<HTMLElement>(".questline-stage")].find((item) => item.id === anchor);
  if (!stage) return false;
  const disclosure = stage.closest<HTMLDetailsElement>("details[data-section-kind=questline]");
  if (disclosure) disclosure.open = true;
  activateQuestStage(stage);
  const quest = stage.closest(".quest-reading");
  quest?.querySelector(".quest-origin")?.remove();
  const backLink = origin && [...stage.querySelectorAll<HTMLElement>("[data-quest-anchor]")]
    .some(link => link.dataset.questAnchor === origin.source.id);
  if (origin && !backLink && origin.source !== stage && quest?.contains(origin.source)) {
    const order = origin.source.querySelector(".quest-step__index")?.textContent;
    if (order) {
      const back = stepLink(origin.entry, origin.source, t(`↖ 返回第 ${order} 步`, `↖ Back to step ${order}`));
      back.classList.add("quest-origin");
      stage.querySelector(".quest-step__body")?.append(back);
    }
  }
  stage.focus({ preventScroll: true });
  stage.scrollIntoView({ block: "start", behavior: "instant" });
  return true;
}

function legacyStage(stages: HTMLElement[], focusId: string | null) {
  if (typeof focusId !== "string" || !focusId) return;
  // Old history entries could focus a diagram control while the viewport showed another step.
  return stages.find(stage => focusId === "route-" + stage.id || focusId === "stops-" + stage.id
    || focusId.startsWith(`flow-${stage.id}:`));
}

export function restoreQuestPosition(container: HTMLElement, response: EntryDetailResponse, position: QuestPosition | null | undefined): boolean {
  if (!position || position.entityId !== response.entry.entity_id || position.buildId !== response.build_id
      || position.profile !== response.profile || position.dataVersion !== (response.data_version ?? null)) return false;
  const disclosure = container.querySelector<HTMLDetailsElement>("details[data-section-kind=questline]");
  if (!disclosure || typeof position.open !== "boolean" || !Number.isFinite(position.scrollY)) return false;
  disclosure.open = position.open;
  let focus: HTMLElement | undefined;
  if (position.open) {
    focus = [...disclosure.querySelectorAll<HTMLElement>("[id]")].find(item => item.id === position.focusId);
    const stages = [...disclosure.querySelectorAll<HTMLElement>(".questline-stage")];
    const stage = focus?.closest<HTMLElement>(".questline-stage")
      ?? legacyStage(stages, position.focusId)
      ?? stages.find(item => item.id === position.stage);
    if (stage) activateQuestStage(stage);
    if (!focus || focus.classList.contains("questline-stage__heading")) focus = stage;
    if (focus?.closest(".quest-step__notes")) {
      const toggle = focus.closest(".quest-reading")?.querySelector<HTMLInputElement>("input.quest-notes-toggle");
      if (toggle) toggle.checked = true;
    }
    for (let node = focus?.parentElement; node && node !== disclosure; node = node.parentElement) {
      if (node instanceof HTMLDetailsElement) node.open = true;
    }
  }
  window.scrollTo({ top: Math.max(0, position.scrollY), behavior: "instant" });
  focus?.focus({ preventScroll: true });
  if (focus instanceof HTMLAnchorElement) {
    const hidden = focus.getBoundingClientRect().top < parseFloat(getComputedStyle(disclosure).scrollMarginTop);
    focus.scrollIntoView?.({ block: hidden ? "center" : "nearest", behavior: "instant" });
  } else if (position.focusId && focus?.classList.contains("questline-stage")) {
    focus.scrollIntoView?.({ block: "start", behavior: "instant" });
  }
  return true;
}
