import { ApiClientError, type ApiClient } from "../api/client";

function node<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string): HTMLElementTagNameMap[K] {
  const result = document.createElement(tag);
  if (text) result.textContent = text;
  return result;
}

export function mountEntryFeedback(root: HTMLElement, api: ApiClient, entityId: string, buildId: string): () => void {
  const controller = new AbortController();
  let disposed = false;
  let pending = false;
  let lastPayload = "";
  let key = "";
  void Promise.resolve().then(() => api.diagnostics(controller.signal)).then((diagnostics) => {
    if (disposed || diagnostics.capabilities.entry_feedback !== true) return;
    const disclosure = node("details");
    disclosure.className = "entry-feedback";
    disclosure.append(node("summary", "提交词条修正意见"));
    const form = node("form");
    form.append(node("p", "说明哪里有误、建议怎样修正，可附上参考链接。请勿填写姓名、邮箱或其他个人信息。意见将在审核后处理。"));
    const label = node("label", "修正说明");
    label.className = "field";
    const content = node("textarea");
    content.name = "feedback-content";
    content.required = true;
    content.rows = 5;
    content.maxLength = 8000; // JS counts UTF-16; the API counts Unicode code points.
    label.append(content);
    const urlLabel = node("label", "参考链接（可选，每行一条，最多三条）");
    urlLabel.className = "field";
    const urls = node("textarea");
    urls.name = "feedback-urls";
    urls.rows = 3;
    urls.maxLength = 4096;
    urlLabel.append(urls);
    const submit = node("button", "提交意见");
    submit.type = "submit";
    submit.className = "button button--secondary";
    const status = node("p");
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    form.append(label, urlLabel, submit, status);
    disclosure.append(form);
    root.append(disclosure);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (pending || disposed) return;
      const references = urls.value.split(/\r?\n/).map((v) => v.trim()).filter(Boolean);
      if (!content.value.trim() || [...content.value].length > 4000 || references.length > 3
          || references.reduce((total, url) => total + [...url].length, 0) > 2048) {
        status.textContent = "请填写 1–4000 字的说明；链接最多三条、合计不超过 2048 字。";
        return;
      }
      try {
        for (const value of references) {
          const url = new URL(value);
          if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) throw new Error();
        }
      } catch {
        status.textContent = "参考链接需为完整的 HTTP 或 HTTPS 地址。";
        return;
      }
      const body = { schema_version: 1 as const, entity_id: entityId, build_id: buildId,
        content: content.value, reference_urls: references };
      const serialized = JSON.stringify(body);
      if (new TextEncoder().encode(serialized).byteLength > 16384) {
        status.textContent = "说明与链接合计过长，请缩短后提交。";
        return;
      }
      if (serialized !== lastPayload) {
        key = [...crypto.getRandomValues(new Uint8Array(24))].map((v) => v.toString(16).padStart(2, "0")).join("");
        lastPayload = serialized;
      }
      pending = true;
      submit.disabled = content.disabled = urls.disabled = true;
      status.textContent = "正在保存意见…";
      try {
        const receipt = await api.entryFeedback(body, key, controller.signal);
        if (disposed) return;
        if (receipt.status !== "submitted" || typeof receipt.receipt_id !== "string" || !receipt.receipt_id) {
          throw new Error("invalid receipt");
        }
        content.value = urls.value = "";
        lastPayload = "";
        status.textContent = `意见已保存，回执：${receipt.receipt_id}。审核后再决定如何修正词条。`;
      } catch (error) {
        if (disposed) return;
        const code = error instanceof ApiClientError ? error.status : undefined;
        status.textContent = code === 429 ? "提交较频繁，请稍后重试。内容已保留。"
          : code === 409 ? "资料版本或提交内容已变化，请重新打开词条后核对。内容已保留。"
          : code === 404 ? "修正提交暂未开放。内容已保留，可复制保存。"
          : "暂时无法确认保存结果。内容已保留，点击提交可安全重试。";
      } finally {
        pending = false;
        submit.disabled = content.disabled = urls.disabled = false;
      }
    });
  }).catch(() => { /* Missing capabilities keep the default-off form hidden. */ });
  return () => { disposed = true; controller.abort(); root.replaceChildren(); };
}
