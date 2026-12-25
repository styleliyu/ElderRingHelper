import type { ApiClient } from "../api/client";
import type { DiagnosticsResponse } from "../api/types";
import { datasetDisplayLabel, isEn, t } from "../i18n";
import { mountFeedbackForm } from "./form";

export function mountFeedbackPage(
  root: HTMLElement, api: ApiClient, searchLink?: string, diagnosticsRequest?: Promise<DiagnosticsResponse>,
): () => void {
  const controller = new AbortController();
  let disposed = false;
  let disposeForm: (() => void) | undefined;
  const status = document.createElement("p"); status.setAttribute("role", "status");
  status.textContent = t("正在检查反馈入口…", "Checking feedback availability…"); root.append(status);
  void (diagnosticsRequest ?? api.diagnostics(controller.signal)).then(diagnostics => {
    if (disposed) return;
    if (diagnostics.capabilities.site_feedback !== true) {
      status.textContent = t("反馈入口暂未开放，请稍后再试。", "Feedback is currently unavailable."); return;
    }
    status.remove();
    const context = document.createElement("p"); context.className = "muted";
    const dsLabel = datasetDisplayLabel(api.datasetId);
    context.textContent = isEn()
      ? `Active dataset: ${dsLabel}. Include an entry link if reporting a specific entry.`
      : `当前资料库：${dsLabel}。如涉及具体词条，可附上词条链接。`;
    root.append(context);
    disposeForm = mountFeedbackForm(root, {
      site: true,
      initialReference: searchLink,
      makePayload: (content, reference_urls, category) => ({ schema_version: 1 as const, feedback_type: "site" as const, category, content, reference_urls }),
      submit: (body, key, signal) => api.siteFeedback(body, key, signal),
    });
  }).catch(() => { if (!disposed) status.textContent = t("暂时无法读取反馈入口，请稍后重试。", "Unable to load feedback form. Please try again later."); });
  return () => { disposed = true; controller.abort(); disposeForm?.(); root.replaceChildren(); };
}
