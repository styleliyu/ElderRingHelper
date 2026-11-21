import { ApiClientError } from "../api/client";

export type FeedbackCategory = "problem" | "suggestion" | "data";
export interface FeedbackReceipt { receipt_id: string; status: "submitted" }
export interface FeedbackFields { content: string; reference_urls: string[] }

function node<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string): HTMLElementTagNameMap[K] {
  const result = document.createElement(tag);
  if (text) result.textContent = text;
  return result;
}

export function mountFeedbackForm<T extends FeedbackFields>(root: HTMLElement, options: {
  site?: boolean;
  initialReference?: string;
  makePayload: (content: string, urls: string[], category: FeedbackCategory) => T;
  submit: (body: T, key: string, signal: AbortSignal) => Promise<FeedbackReceipt>;
}): () => void {
  const controller = new AbortController();
  let disposed = false, pending = false, lastPayload = "", key = "";
  const form = node("form"); form.className = "feedback-form";
  form.append(node("p", options.site
    ? "可以反馈网站问题、提出建议，或补充资料线索。请勿填写姓名、邮箱或其他个人信息。"
    : "说明哪里有误、建议怎样修正，可附上参考链接。请勿填写姓名、邮箱或其他个人信息。意见将在审核后处理。"));
  const category = node("select"); category.name = "feedback-category";
  if (options.site) {
    const label = node("label", "反馈类型"); label.className = "field";
    for (const [value, text] of [["problem", "网站问题"], ["suggestion", "功能建议"], ["data", "资料问题"]]) {
      const option = node("option", text); option.value = value!; category.append(option);
    }
    label.append(category); form.append(label);
  }
  const label = node("label", options.site ? "反馈内容" : "修正说明"); label.className = "field";
  const content = node("textarea"); content.name = "feedback-content";
  content.required = true; content.rows = 5; content.maxLength = 8000;
  label.append(content);
  const urlLabel = node("label", "参考链接（可选，每行一条，最多三条）"); urlLabel.className = "field";
  const urls = node("textarea"); urls.name = "feedback-urls"; urls.rows = 3; urls.maxLength = 4096;
  if (options.initialReference) urls.value = options.initialReference;
  urlLabel.append(urls);
  const submit = node("button", options.site ? "提交反馈" : "提交意见");
  submit.type = "submit"; submit.className = "button button--secondary";
  const status = node("p"); status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
  form.append(label, urlLabel, submit, status); root.append(form);
  form.addEventListener("submit", async event => {
    event.preventDefault(); if (pending || disposed) return;
    const references = urls.value.split(/\r?\n/).map(v => v.trim()).filter(Boolean);
    if (!content.value.trim() || [...content.value].length > 4000 || references.length > 3
        || references.reduce((total, url) => total + [...url].length, 0) > 2048) {
      status.textContent = "请填写 1–4000 字的说明；链接最多三条、合计不超过 2048 字。"; return;
    }
    try {
      for (const value of references) {
        const url = new URL(value);
        if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) throw new Error();
      }
    } catch { status.textContent = "参考链接需为完整的 HTTP 或 HTTPS 地址。"; return; }
    const selected = options.site ? category.value : "data";
    if (!["problem", "suggestion", "data"].includes(selected)) return;
    const body = options.makePayload(content.value, references, selected as FeedbackCategory);
    const serialized = JSON.stringify(body);
    if (new TextEncoder().encode(serialized).byteLength > 16384) {
      status.textContent = "说明与链接合计过长，请缩短后提交。"; return;
    }
    if (serialized !== lastPayload) {
      key = [...crypto.getRandomValues(new Uint8Array(24))].map(v => v.toString(16).padStart(2, "0")).join("");
      lastPayload = serialized;
    }
    pending = true; submit.disabled = content.disabled = urls.disabled = category.disabled = true;
    status.textContent = "正在保存意见…";
    try {
      const receipt = await options.submit(body, key, controller.signal);
      if (disposed) return;
      if (receipt.status !== "submitted" || typeof receipt.receipt_id !== "string" || !receipt.receipt_id) throw new Error("invalid receipt");
      content.value = urls.value = ""; lastPayload = "";
      status.textContent = options.site ? `反馈已保存，回执：${receipt.receipt_id}。感谢提供线索。`
        : `意见已保存，回执：${receipt.receipt_id}。审核后再决定如何修正词条。`;
    } catch (error) {
      if (disposed) return;
      const code = error instanceof ApiClientError ? error.status : undefined;
      status.textContent = code === 429 ? "提交较频繁，请稍后重试。内容已保留。"
        : code === 409 ? options.site ? "提交内容已变化，请重新提交。内容已保留。" : "资料版本或提交内容已变化，请重新打开词条后核对。内容已保留。"
        : code === 404 ? "修正提交暂未开放。内容已保留，可复制保存。"
        : "暂时无法确认保存结果。内容已保留，点击提交可安全重试。";
    } finally {
      pending = false; submit.disabled = content.disabled = urls.disabled = category.disabled = false;
    }
  });
  return () => { disposed = true; controller.abort(); form.remove(); };
}
