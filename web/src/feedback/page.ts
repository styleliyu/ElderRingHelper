import type { ApiClient } from "../api/client";
import type { DiagnosticsResponse } from "../api/types";
import { button, element, statusElement } from "../dom";
import { datasetDisplayLabel, isEn, t } from "../i18n";
import { mountFeedbackForm } from "./form";

export function mountFeedbackPage(
  root: HTMLElement, api: ApiClient, searchLink?: string, diagnosticsRequest?: Promise<DiagnosticsResponse>,
): () => void {
  const controller = new AbortController();
  let disposeForm: (() => void) | undefined;
  const status = statusElement("p");
  root.append(status);
  async function load(request = api.diagnostics(controller.signal)) {
    status.textContent = t("正在加载反馈表单…", "Checking feedback availability…");
    let diagnostics: DiagnosticsResponse;
    try {
      diagnostics = await request;
    } catch {
      if (controller.signal.aborted) return;
      status.textContent = t("反馈表单加载失败。", "Unable to load feedback form.");
      const retry = button(t("重试", "Retry"), () => { retry.remove(); void load(); }, "button button--secondary");
      root.append(retry);
      return;
    }
    if (controller.signal.aborted) return;
    if (diagnostics.capabilities?.site_feedback !== true) {
      status.textContent = t("暂不接受反馈，请稍后再试。", "Feedback is currently unavailable.");
      return;
    }
    status.remove();
    const context = element("p", "muted");
    const dsLabel = datasetDisplayLabel(api.datasetId);
    context.textContent = isEn()
      ? `Library: ${dsLabel}. Do not include your name, email or other personal information.`
      : `${dsLabel} · 请勿填写姓名、邮箱等个人信息。`;
    root.append(context);
    disposeForm = mountFeedbackForm(root, {
      owner: api.datasetId,
      site: true,
      initialReference: searchLink,
      makePayload: (content, reference_urls, category) => ({ schema_version: 1 as const, feedback_type: "site" as const, category, content, reference_urls }),
      submit: (body, key, signal) => api.siteFeedback(body, key, signal),
    });
  }
  void load(diagnosticsRequest);
  return () => { controller.abort(); disposeForm?.(); root.replaceChildren(); };
}
