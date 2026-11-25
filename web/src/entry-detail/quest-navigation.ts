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

export function revealQuestStage(container: HTMLElement, anchor: string): boolean {
  const stage = [...container.querySelectorAll<HTMLElement>(".questline-stage")].find((item) => item.id === anchor);
  if (!stage) return false;
  const disclosure = stage.closest<HTMLDetailsElement>("details[data-section-kind=questline]");
  if (disclosure) disclosure.open = true;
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
    const focus = [...disclosure.querySelectorAll<HTMLElement>("[id]")].find((item) => item.id === (position.focusId ?? position.stage));
    focus?.focus({ preventScroll: true });
  }
  window.scrollTo({ top: Math.max(0, position.scrollY), behavior: "instant" });
  return true;
}
