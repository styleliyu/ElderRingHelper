import { ApiClientError } from "../api/client";
import { isEn, t } from "../i18n";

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
    ? t(
      "可以反馈网站问题、提出建议，或补充资料线索。请勿填写姓名、邮箱或其他个人信息。",
      "Report site issues, suggest improvements, or share data leads. Do not include your name, email, or personal information.",
    )
    : t(
      "说明哪里有误、建议怎样修正，可附上参考链接。请勿填写姓名、邮箱或其他个人信息。意见将在审核后处理。",
      "Describe what is inaccurate and how to fix it, with optional reference URLs. Do not include personal information. Submissions are reviewed before changes are applied.",
    )));
  const category = node("select"); category.name = "feedback-category";
  if (options.site) {
    const label = node("label", t("反馈类型", "Feedback Type")); label.className = "field";
    for (const [value, text] of [
      ["problem", t("网站问题", "Site Issue")],
      ["suggestion", t("功能建议", "Feature Suggestion")],
      ["data", t("资料问题", "Data Issue")],
    ]) {
      const option = node("option", text); option.value = value!; category.append(option);
    }
    label.append(category); form.append(label);
  }
  const label = node("label", options.site ? t("反馈内容", "Details") : t("修正说明", "Correction Details")); label.className = "field";
  const content = node("textarea"); content.name = "feedback-content";
  content.required = true; content.rows = 5; content.maxLength = 8000;
  label.append(content);
  const urlLabel = node("label", t("参考链接（可选，每行一条，最多三条）", "Reference URLs (optional, one per line, up to 3)")); urlLabel.className = "field";
  const urls = node("textarea"); urls.name = "feedback-urls"; urls.rows = 3; urls.maxLength = 4096;
  if (options.initialReference) urls.value = options.initialReference;
  urlLabel.append(urls);
  const submit = node("button", options.site ? t("提交反馈", "Submit Feedback") : t("提交意见", "Submit Correction"));
  submit.type = "submit"; submit.className = "button button--secondary";
  const status = node("p"); status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
  form.append(label, urlLabel, submit, status); root.append(form);
  form.addEventListener("submit", async event => {
    event.preventDefault(); if (pending || disposed) return;
    const references = urls.value.split(/\r?\n/).map(v => v.trim()).filter(Boolean);
    if (!content.value.trim() || [...content.value].length > 4000 || references.length > 3
        || references.reduce((total, url) => total + [...url].length, 0) > 2048) {
      status.textContent = t(
        "请填写 1–4000 字的说明；链接最多三条、合计不超过 2048 字。",
        "Enter 1–4000 characters; up to 3 reference links totaling at most 2048 characters.",
      ); return;
    }
    try {
      for (const value of references) {
        const url = new URL(value);
        if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) throw new Error();
      }
    } catch { status.textContent = t("参考链接需为完整的 HTTP 或 HTTPS 地址。", "Reference links must be valid HTTP or HTTPS URLs."); return; }
    const selected = options.site ? category.value : "data";
    if (!["problem", "suggestion", "data"].includes(selected)) return;
    const body = options.makePayload(content.value, references, selected as FeedbackCategory);
    const serialized = JSON.stringify(body);
    if (new TextEncoder().encode(serialized).byteLength > 16384) {
      status.textContent = t("说明与链接合计过长，请缩短后提交。", "Submission is too large. Please shorten your text or links."); return;
    }
    if (serialized !== lastPayload) {
      key = [...crypto.getRandomValues(new Uint8Array(24))].map(v => v.toString(16).padStart(2, "0")).join("");
      lastPayload = serialized;
    }
    pending = true; submit.disabled = content.disabled = urls.disabled = category.disabled = true;
    status.textContent = t("正在保存意见…", "Submitting…");
    try {
      const receipt = await options.submit(body, key, controller.signal);
      if (disposed) return;
      if (receipt.status !== "submitted" || typeof receipt.receipt_id !== "string" || !receipt.receipt_id) throw new Error("invalid receipt");
      content.value = urls.value = ""; lastPayload = "";
      status.textContent = options.site
        ? (isEn() ? `Feedback saved (receipt: ${receipt.receipt_id}). Thank you!` : `反馈已保存，回执：${receipt.receipt_id}。感谢提供线索。`)
        : (isEn() ? `Correction saved (receipt: ${receipt.receipt_id}). It will be reviewed before updating the entry.` : `意见已保存，回执：${receipt.receipt_id}。审核后再决定如何修正词条。`);
    } catch (error) {
      if (disposed) return;
      const code = error instanceof ApiClientError ? error.status : undefined;
      status.textContent = code === 429
        ? t("提交较频繁，请稍后重试。内容已保留。", "Too many submissions. Please try again later; your draft is kept.")
        : code === 409
          ? options.site
            ? t("提交内容已变化，请重新提交。内容已保留。", "Submission changed. Please submit again; your draft is kept.")
            : t("资料版本或提交内容已变化，请重新打开词条后核对。内容已保留。", "The entry build changed. Reopen the entry to verify; your draft is kept.")
          : code === 404
            ? t("修正提交暂未开放。内容已保留，可复制保存。", "Corrections are currently unavailable. Your draft is preserved.")
            : t("暂时无法确认保存结果。内容已保留，点击提交可安全重试。", "Could not confirm submission. Your draft is preserved; you may retry safely.");
    } finally {
      pending = false; submit.disabled = content.disabled = urls.disabled = category.disabled = false;
    }
  });
  return () => { disposed = true; controller.abort(); form.remove(); };
}
