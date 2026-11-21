import type { ApiClient } from "../api/client";
import { mountFeedbackForm } from "./form";

export function mountFeedbackPage(root: HTMLElement, api: ApiClient, searchLink?: string): () => void {
  const controller = new AbortController();
  let disposed = false;
  let disposeForm: (() => void) | undefined;
  const status = document.createElement("p"); status.setAttribute("role", "status");
  status.textContent = "正在检查反馈入口…"; root.append(status);
  void api.diagnostics(controller.signal).then(diagnostics => {
    if (disposed) return;
    if (diagnostics.capabilities.site_feedback !== true) {
      status.textContent = "反馈入口暂未开放，请稍后再试。"; return;
    }
    status.remove();
    const context = document.createElement("p"); context.className = "muted";
    context.textContent = `当前游戏内容：${api.datasetId === "convergence" ? "法魂 Mod" : "游戏原版"}。如涉及具体词条，可附上词条链接。`;
    root.append(context);
    disposeForm = mountFeedbackForm(root, {
      site: true,
      initialReference: searchLink,
      makePayload: (content, reference_urls, category) => ({ schema_version: 1 as const, feedback_type: "site" as const, category, content, reference_urls }),
      submit: (body, key, signal) => api.siteFeedback(body, key, signal),
    });
  }).catch(() => { if (!disposed) status.textContent = "暂时无法读取反馈入口，请稍后重试。"; });
  return () => { disposed = true; controller.abort(); disposeForm?.(); root.replaceChildren(); };
}
