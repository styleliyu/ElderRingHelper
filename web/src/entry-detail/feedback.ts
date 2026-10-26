import type { ApiClient } from "../api/client";
import { mountFeedbackForm } from "../feedback/form";

export function mountEntryFeedback(root: HTMLElement, api: ApiClient, entityId: string, buildId: string): () => void {
  const controller = new AbortController();
  let disposed = false;
  let disposeForm: (() => void) | undefined;
  void Promise.resolve().then(() => api.diagnostics(controller.signal)).then(diagnostics => {
    if (disposed || diagnostics.capabilities.entry_feedback !== true) return;
    const disclosure = document.createElement("details"); disclosure.className = "entry-feedback";
    const summary = document.createElement("summary"); summary.textContent = "提交词条修正意见";
    disclosure.append(summary); root.append(disclosure);
    disposeForm = mountFeedbackForm(disclosure, {
      makePayload: (content, reference_urls) => ({ schema_version: 1 as const, entity_id: entityId, build_id: buildId, content, reference_urls }),
      submit: (body, key, signal) => api.entryFeedback(body, key, signal),
    });
  }).catch(() => { /* Keep default-off entry corrections hidden. */ });
  return () => { disposed = true; controller.abort(); disposeForm?.(); root.replaceChildren(); };
}
