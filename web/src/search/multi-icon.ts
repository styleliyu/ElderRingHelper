import type { EntryDetailResponse } from "../api/types";
import { t } from "../i18n";
import type { MultiSearchOptions } from "./multi";
import { displayedIcon, entryIconSource } from "./multi-icon-source";
import { parseSearchState, type SearchState } from "./state";

export type MultiIconOptions = Pick<MultiSearchOptions, "api" | "choices" | "entryHref" | "resultActions" | "iconChoices">
  & Partial<Pick<MultiSearchOptions, "library">>;

export function multiIconButton(
  options: MultiIconOptions, state: () => SearchState, pageSignal: AbortSignal,
): HTMLButtonElement {
  return iconTrigger(options, state, pageSignal);
}

export function multiSimilarIconButton(
  options: MultiIconOptions, response: EntryDetailResponse, pageSignal: AbortSignal,
): HTMLButtonElement | null {
  const source = entryIconSource(options, response);
  if (pageSignal.aborted || !source) return null;
  return iconTrigger({ ...options, choices: [...options.choices] }, () => parseSearchState(new URLSearchParams()),
    pageSignal, source);
}

function iconTrigger(
  options: MultiIconOptions, state: () => SearchState, pageSignal: AbortSignal,
  source?: NonNullable<ReturnType<typeof entryIconSource>>,
): HTMLButtonElement {
  const selection = options.api.selectionSignal;
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "button button--secondary icon-trigger multi-icon-trigger";
  trigger.textContent = source ? t("跨库找相似图标", "Find similar icons") : t("以图搜图", "Search by image");
  trigger.title = source ? t("在所选资料库中匹配这张图标", "Match this icon across selected datasets")
    : t("在所选资料库中匹配图标", "Find matching icons in selected datasets");
  trigger.id = "multi-icon-trigger";
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  let failure: HTMLElement | undefined;
  trigger.onclick = async () => {
    if (pageSignal.aborted || selection?.aborted || !trigger.isConnected || trigger.hasAttribute("aria-busy")
      || trigger.getAttribute("aria-expanded") === "true") return;
    trigger.setAttribute("aria-busy", "true");
    failure?.remove();
    // A second press must finish on the trigger before a dialog can appear under it.
    const pending = new AbortController();
    const { signal } = pending;
    const cancel = () => {
      pending.abort();
      trigger.removeAttribute("aria-busy");
    };
    for (const type of ["pointerdown", "keydown", "input", "focusin", "pagehide"]) {
      window.addEventListener(type, cancel, { capture: true, signal });
    }
    pageSignal.addEventListener("abort", cancel, { signal });
    selection?.addEventListener("abort", cancel, { signal });
    try {
      const icon = source ? displayedIcon(trigger, options, source) : undefined;
      const { openMultiIconDialog } = await import("./multi-icon-dialog");
      if (signal.aborted || !trigger.isConnected || document.querySelector("dialog[open]")) return;
      openMultiIconDialog(trigger, options, state(), pageSignal, icon);
    } catch {
      if (signal.aborted || !trigger.isConnected) return;
      failure = document.createElement("p");
      failure.setAttribute("role", "alert");
      failure.textContent = source ? t("无法确认当前图标，请刷新词条后重试。", "Refresh the entry to verify this icon.")
        : t("无法打开搜图工具，请重试。", "Could not open image search. Try again.");
      (trigger.closest(".search-primary") ?? trigger.parentElement)?.append(failure);
    } finally {
      if (!signal.aborted) cancel();
    }
  };
  return trigger;
}
