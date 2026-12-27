import type { EntryDetailResponse } from "../api/types";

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

export const flowLinkId = (anchor: string, key: string, stops = false) => `flow-${anchor}:${stops ? "stops-" : ""}${key}`;

export function activateQuestStage(stage: HTMLElement): void {
  const quest = stage.closest(".quest-reading");
  if (!quest) return;
  for (const item of quest.querySelectorAll<HTMLElement>(".questline-stage")) {
    const selected = item === stage;
    const panel = item.querySelector<HTMLDetailsElement>(":scope > .quest-step");
    if (panel) panel.open = selected;
    item.classList.toggle("questline-stage--current", selected);
  }
  for (const link of quest.querySelectorAll<HTMLAnchorElement>(".questline-directory a")) {
    if (link.dataset.questAnchor === stage.id) link.setAttribute("aria-current", "step");
    else link.removeAttribute("aria-current");
  }
  quest.querySelector(".quest-flow")?.dispatchEvent(new CustomEvent("quest-stage-change", { detail: stage.id }));
}

export function revealQuestStage(container: HTMLElement, anchor: string): boolean {
  const stage = [...container.querySelectorAll<HTMLElement>(".questline-stage")].find((item) => item.id === anchor);
  if (!stage) return false;
  const disclosure = stage.closest<HTMLDetailsElement>("details[data-section-kind=questline]");
  if (disclosure) disclosure.open = true;
  activateQuestStage(stage);
  stage.focus({ preventScroll: true });
  stage.scrollIntoView({ block: "start", behavior: "instant" });
  return true;
}

export function restoreQuestPosition(container: HTMLElement, response: EntryDetailResponse, position: QuestPosition | null | undefined): boolean {
  if (!position || position.entityId !== response.entry.entity_id || position.buildId !== response.build_id
      || position.profile !== response.profile || position.dataVersion !== (response.data_version ?? null)) return false;
  const disclosure = container.querySelector<HTMLDetailsElement>("details[data-section-kind=questline]");
  if (!disclosure || typeof position.open !== "boolean" || !Number.isFinite(position.scrollY)) return false;
  disclosure.open = position.open;
  if (position.open) {
    const findFocus = () => [...disclosure.querySelectorAll<HTMLElement>("[id]")]
      .find(item => item.id === (position.focusId ?? position.stage));
    let focus = findFocus();
    const stages = [...disclosure.querySelectorAll<HTMLElement>(".questline-stage")];
    const stage = focus?.closest<HTMLElement>(".questline-stage")
      ?? stages.find(item => position.focusId?.startsWith(flowLinkId(item.id, "")))
      ?? stages.find(item => item.id === (focus?.dataset.flowStep ?? position.stage));
    if (stage) activateQuestStage(stage);
    // The selected step creates its location and reward links on demand.
    if (focus?.closest(".quest-flow__stops[hidden]") || (stage && position.focusId?.startsWith(flowLinkId(stage.id, "", true)))) {
      disclosure.querySelector<HTMLButtonElement>('[data-flow-view="stops"]')?.click();
    }
    focus ??= findFocus();
    for (let node = focus?.parentElement; node && node !== disclosure; node = node.parentElement) {
      if (node instanceof HTMLDetailsElement) node.open = true;
    }
    focus?.focus({ preventScroll: true });
  }
  window.scrollTo({ top: Math.max(0, position.scrollY), behavior: "instant" });
  return true;
}
