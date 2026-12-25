import type { ApiClient } from "../api/client";
import { isEn, t } from "../i18n";
import { mountFeedbackForm } from "../feedback/form";

export function mountEntryFeedback(
  root: HTMLElement,
  api: ApiClient,
  entityId: string,
  buildId: string,
  sections: HTMLElement[] = [],
  enabled?: boolean | Promise<boolean>,
): () => void {
  const controller = new AbortController();
  let disposed = false;
  let disposeForm: (() => void) | undefined;
  const shortcuts: HTMLButtonElement[] = [];
  const mount = (): void => {
    const disclosure = document.createElement("details"); disclosure.className = "entry-feedback";
    const summary = document.createElement("summary"); summary.textContent = t("提交词条修正意见", "Suggest a Correction");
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
      shortcut.textContent = isEn() ? `Report issue in ${title}` : `纠正${title}`;
      shortcut.onclick = () => {
        disclosure.open = true;
        const field = disclosure.querySelector<HTMLTextAreaElement>('[name="feedback-content"]');
        if (field && !field.value) field.value = isEn() ? `[${title}]: ` : `「${title}」：`;
        field?.focus();
      };
      section.append(shortcut);
      shortcuts.push(shortcut);
    }
  };
  if (enabled === true) {
    mount();
  } else if (enabled !== false) {
    const capability = enabled ?? Promise.resolve().then(() => api.diagnostics(controller.signal));
    void capability.then(value => {
      if (disposed || !(typeof value === "boolean" ? value : value.capabilities.entry_feedback === true)) return;
      mount();
    }).catch(() => { /* Keep default-off entry corrections hidden. */ });
  }
  return () => { disposed = true; controller.abort(); disposeForm?.(); shortcuts.forEach(button => button.remove()); root.replaceChildren(); };
}
