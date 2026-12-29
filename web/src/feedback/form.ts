import { ApiClientError } from "../api/client";
import { element } from "../dom";
import { isEn, t } from "../i18n";

export type FeedbackCategory = "problem" | "suggestion" | "data";
export interface FeedbackReceipt { receipt_id: string; status: "submitted" }
export interface FeedbackFields { content: string; reference_urls: string[] }

export function mountFeedbackForm<T extends FeedbackFields>(root: HTMLElement, options: {
  site?: boolean;
  initialReference?: string;
  makePayload: (content: string, urls: string[], category: FeedbackCategory) => T;
  submit: (body: T, key: string, signal: AbortSignal) => Promise<FeedbackReceipt>;
}): () => void {
  const controller = new AbortController();
  let disposed = false, pending = false, lastPayload = "", key = "";
  const form = element("form", "feedback-form");
  const category = element("select");
  category.name = "feedback-category";
  if (options.site) {
    const label = element("label", "field", t("反馈类型", "Feedback Type"));
    for (const [value, text] of [
      ["problem", t("网站问题", "Site Issue")],
      ["suggestion", t("功能建议", "Feature Suggestion")],
      ["data", t("资料问题", "Data Issue")],
    ]) {
      category.add(new Option(text, value));
    }
    label.append(category);
    form.append(label);
  } else {
    form.append(element("span", "muted", t(
      "修正意见需审核。请勿填写姓名、邮箱等个人信息。",
      "Corrections are reviewed before publication. Do not include personal information.",
    )));
  }
  const label = element("label", "field", options.site ? t("反馈内容（最多 4000 字）", "Details (up to 4000 characters)") : t("修正说明（最多 4000 字）", "Correction Details (up to 4000 characters)"));
  const content = element("textarea");
  content.name = "feedback-content";
  content.required = true;
  content.rows = 5;
  content.maxLength = 8000;
  const updateHint = () => {
    content.placeholder = category.value === "problem"
      ? t("在哪个页面遇到了什么问题？", "Where did the issue occur? What did you do?")
      : category.value === "suggestion"
        ? t("希望改进哪项功能？", "What would you improve, and when would you use it?")
        : t("请说明哪条资料有误，建议如何修正。", "Name the entry and explain what needs correcting.");
  };
  category.addEventListener("change", updateHint);
  updateHint();
  label.append(content);
  const urlLabel = element("label", "field", t("参考链接（可选，每行一条，最多三条）", "Reference URLs (optional, one per line, up to 3)"));
  const urls = element("textarea");
  urls.name = "feedback-urls";
  urls.rows = 2;
  urls.maxLength = 4096;
  urls.inputMode = "url";
  urls.spellcheck = false;
  if (options.initialReference) urls.value = options.initialReference;
  urlLabel.append(urls);
  const submit = element("button", "button button--primary", options.site ? t("提交反馈", "Submit Feedback") : t("提交意见", "Submit Correction"));
  submit.type = "submit";
  const status = element("span");
  status.setAttribute("role", "status");
  form.append(label, urlLabel, submit, status);
  root.append(form);
  const invalid = (field: HTMLTextAreaElement, message: string) => {
    form.querySelector("[aria-invalid]")?.removeAttribute("aria-invalid");
    field.after(status);
    status.textContent = message;
    field.setAttribute("aria-invalid", "true");
    field.focus();
  };
  form.addEventListener("input", event => {
    const problem = form.querySelector("[aria-invalid]");
    if (problem && event.target !== problem) return;
    problem?.removeAttribute("aria-invalid");
    status.textContent = "";
    if (status.parentElement !== form) form.append(status);
  });
  form.addEventListener("submit", async event => {
    event.preventDefault(); if (pending || disposed) return;
    const references = urls.value.split(/\r?\n/).map(v => v.trim()).filter(Boolean);
    if (!content.value.trim() || [...content.value].length > 4000) {
      return invalid(content, t("请填写 1–4000 字的说明。", "Enter 1–4000 characters."));
    }
    if (references.length > 3 || references.reduce((total, url) => total + [...url].length, 0) > 2048) {
      return invalid(urls, t("链接最多三条，合计不超过 2048 字。", "Include up to three links totaling at most 2048 characters."));
    }
    try {
      for (const value of references) {
        const url = new URL(value);
        if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) throw new Error();
      }
    } catch {
      return invalid(urls, t("请填写完整的 http:// 或 https:// 链接，不能包含账号和密码。", "Use full HTTP or HTTPS links without credentials."));
    }
    const selected = options.site ? category.value : "data";
    if (!["problem", "suggestion", "data"].includes(selected)) return;
    const body = options.makePayload(content.value, references, selected as FeedbackCategory);
    const serialized = JSON.stringify(body);
    if (new TextEncoder().encode(serialized).byteLength > 16384) {
      return invalid(content, t("内容过长，请缩短说明或链接。", "Please shorten your text or links."));
    }
    if (serialized !== lastPayload) {
      key = [...crypto.getRandomValues(new Uint8Array(24))].map(v => v.toString(16).padStart(2, "0")).join("");
      lastPayload = serialized;
    }
    const returnFocus = document.activeElement === submit;
    pending = true; submit.disabled = content.disabled = urls.disabled = category.disabled = true;
    status.textContent = t("正在提交…", "Submitting…");
    try {
      const receipt = await options.submit(body, key, controller.signal);
      if (disposed) return;
      if (receipt.status !== "submitted" || typeof receipt.receipt_id !== "string" || !receipt.receipt_id) throw new Error("invalid receipt");
      content.value = urls.value = ""; lastPayload = "";
      status.textContent = options.site
        ? (isEn() ? `Feedback saved (receipt: ${receipt.receipt_id}). Thank you!` : `反馈已保存。回执号 ${receipt.receipt_id}`)
        : (isEn() ? `Correction saved (receipt: ${receipt.receipt_id}). It will be reviewed before updating the entry.` : `意见已保存，待审核。回执号 ${receipt.receipt_id}`);
    } catch (error) {
      if (disposed) return;
      const code = error instanceof ApiClientError ? error.status : undefined;
      status.textContent = code === 429
        ? t("内容已保留。提交过于频繁，请稍后重试。", "Too many submissions. Please try again later; your draft is kept.")
        : code === 409
          ? options.site
            ? t("内容已保留，请核对后重新提交。", "Submission changed. Please submit again; your draft is kept.")
            : t("词条或意见有变，内容已保留。请先复制意见，再重新打开词条核对。", "The entry build changed. Reopen the entry to verify; your draft is kept.")
          : code === 404
            ? t("暂不接受提交。内容已保留，请复制保存。", "Corrections are currently unavailable. Your draft is preserved.")
            : t("未能确认提交结果。内容已保留，可安全重试。", "Could not confirm submission. Your draft is preserved; you may retry safely.");
    } finally {
      pending = false; submit.disabled = content.disabled = urls.disabled = category.disabled = false;
      if (!disposed && returnFocus && document.activeElement === document.body) submit.focus();
    }
  });
  return () => { disposed = true; controller.abort(); form.remove(); };
}
