import type { ApiClient } from "../api/client";
import { mountFeedbackForm } from "../feedback/form";

export function mountEntryFeedback(root: HTMLElement, api: ApiClient, entityId: string, buildId: string, sections: HTMLElement[] = []): () => void {
  const controller = new AbortController();
  let disposed = false;
  let disposeForm: (() => void) | undefined;
  const shortcuts: HTMLButtonElement[] = [];
  void Promise.resolve().then(() => api.diagnostics(controller.signal)).then(diagnostics => {
    if (disposed || diagnostics.capabilities.entry_feedback !== true) return;
    const disclosure = document.createElement("details"); disclosure.className = "entry-feedback";
    const summary = document.createElement("summary"); summary.textContent = "提交词条修正意见";
    disclosure.append(summary); root.append(disclosure);
    disposeForm = mountFeedbackForm(disclosure, {
      makePayload: (content, reference_urls) => ({ schema_version: 1 as const, entity_id: entityId, build_id: buildId, content, reference_urls }),
      submit: (body, key, signal) => api.entryFeedback(body, key, signal),
    });
    for (const section of sections) {
      const title = section.querySelector("h2")?.textContent;
      if (!title) continue;
      const shortcut = document.createElement("button");
      shortcut.className = "button button--quiet correction-shortcut";
      shortcut.type = "button";
      shortcut.textContent = `纠正${title}`;
      shortcut.onclick = () => {
        disclosure.open = true;
        const field = disclosure.querySelector<HTMLTextAreaElement>('[name="feedback-content"]');
        if (field && !field.value) field.value = `「${title}」：`;
        field?.focus();
      };
      section.append(shortcut);
      shortcuts.push(shortcut);
    }
  }).catch(() => { /* Keep default-off entry corrections hidden. */ });
  return () => { disposed = true; controller.abort(); disposeForm?.(); shortcuts.forEach(button => button.remove()); root.replaceChildren(); };
}
