import { describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { mountFeedbackPage } from "./page";
import { createApp } from "../app";

async function setup(enabled = true) {
  const api = new ApiClient({ mode: "fixture", datasetId: "convergence" });
  vi.spyOn(api, "diagnostics").mockResolvedValue({ capabilities: { site_feedback: enabled } } as never);
  const root = document.createElement("div"); document.body.append(root);
  const dispose = mountFeedbackPage(root, api);
  await vi.waitFor(() => expect(root.textContent).not.toContain("正在加载反馈表单"));
  return { api, root, dispose };
}
function send(root: HTMLElement) { root.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }

describe("site feedback", () => {
  it("opens from homepage and entry navigation", async () => {
    for (const hash of ["#/search", "#/entry/er%3Agoods%3A150"]) {
      history.replaceState(null, "", hash);
      const root = document.createElement("div"); document.body.append(root);
      const api = new ApiClient({ mode: "fixture" });
      const dispose = createApp(root, { api });
      expect(root.querySelector<HTMLAnchorElement>('nav a[href="#/feedback"]')?.textContent).toBe("反馈");
      dispose();
    }
    history.replaceState(null, "", "#/feedback");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    expect(root.querySelector("h1")?.textContent).toBe("反馈与建议"); dispose();
  });
  it("shares safe retries and preserves category and text on failure", async () => {
    const { root, api, dispose } = await setup();
    const request = vi.spyOn(api, "siteFeedback").mockRejectedValueOnce(new ApiClientError("network", "network"))
      .mockResolvedValue({ receipt_id: "receipt", status: "submitted" });
    expect(root.textContent).toContain("请勿填写姓名、邮箱等个人信息");
    const text = root.querySelector<HTMLTextAreaElement>('[name="feedback-content"]')!;
    const category = root.querySelector<HTMLSelectElement>('[name="feedback-category"]')!;
    text.value = "希望改进筛选"; category.value = "suggestion"; send(root);
    await vi.waitFor(() => expect(root.textContent).toContain("内容已保留"));
    expect(text.value).toBe("希望改进筛选"); expect(category.value).toBe("suggestion"); send(root);
    await vi.waitFor(() => expect(root.textContent).toContain("反馈已保存"));
    expect(request.mock.calls[0]![1]).toBe(request.mock.calls[1]![1]);
    expect(request.mock.calls[0]![0]).toEqual({ schema_version: 1, feedback_type: "site", category: "suggestion", content: "希望改进筛选", reference_urls: [] });
    expect(root.textContent).toContain("法魂 Mod"); expect(text.value).toBe(""); dispose();
  });
  it.each(["wheel", "pointerdown", "keydown"])("leaves the reader in place after %s during a delayed submission", async event => {
    const { root, api, dispose } = await setup();
    vi.spyOn(api, "siteFeedback").mockRejectedValue(new ApiClientError("offline", "network"));
    const submit = root.querySelector("button")!;
    const status = root.querySelector<HTMLElement>("[role=status]")!;
    status.scrollIntoView = vi.fn();
    try {
      root.querySelector("textarea")!.value = "保留内容";
      submit.focus();
      send(root);
      expect(submit.disabled).toBe(true);
      // jsdom keeps focus on a disabled control. Match the browser's reset to body.
      const temporary = document.createElement("button");
      root.append(temporary);
      temporary.focus();
      temporary.remove();
      expect(document.activeElement).toBe(document.body);
      window.dispatchEvent(new Event(event));
      await vi.waitFor(() => expect(status.textContent).toContain("内容已保留"));
      expect(document.activeElement).not.toBe(submit);
      expect(status.scrollIntoView).not.toHaveBeenCalled();
    } finally { dispose(); }
  });
  it("restores a failed submission only on its own visit and forgets it on success", async () => {
    const currentEntry = { key: "failed-feedback" };
    vi.stubGlobal("navigation", { currentEntry });
    const scroll = vi.fn();
    vi.stubGlobal("scrollTo", scroll);
    const text = (root: HTMLElement) => root.querySelector<HTMLTextAreaElement>("[name=feedback-content]")!;
    try {
      const first = await setup();
      const failure = vi.spyOn(first.api, "siteFeedback").mockRejectedValue(new Error("offline"));
      text(first.root).value = "原文有误，请看说明";
      first.root.querySelector<HTMLSelectElement>("select")!.value = "data";
      send(first.root);
      await vi.waitFor(() => expect(first.root.textContent).toContain("可安全重试"));
      first.root.querySelector("button")!.focus();
      vi.stubGlobal("scrollY", 264);
      first.dispose();
      vi.stubGlobal("scrollY", 0);
      expect(JSON.stringify([history.state, localStorage, sessionStorage])).not.toContain("原文有误");
      currentEntry.key = "another-visit";
      const other = await setup();
      expect(text(other.root).value).toBe("");
      expect(scroll).not.toHaveBeenCalled();
      other.dispose();
      currentEntry.key = "failed-feedback";
      const retry = await setup();
      expect(text(retry.root).value).toBe("原文有误，请看说明");
      expect(retry.root.textContent).toContain("可安全重试");
      expect(scroll).toHaveBeenCalledExactlyOnceWith({ top: 264, behavior: "instant" });
      expect(document.activeElement).toBe(retry.root.querySelector("button"));
      expect(retry.root.querySelector("select")!.value).toBe("data");
      const success = vi.spyOn(retry.api, "siteFeedback").mockResolvedValue({ receipt_id: "ok", status: "submitted" });
      send(retry.root);
      await vi.waitFor(() => expect(text(retry.root).value).toBe(""));
      expect(success.mock.calls[0]![1]).toBe(failure.mock.calls[0]![1]);
      retry.dispose();
      const after = await setup();
      expect(text(after.root).value).toBe("");
      expect(after.root.textContent).not.toContain("可安全重试");
      expect(scroll).toHaveBeenCalledTimes(1);
      after.dispose();
    } finally { vi.unstubAllGlobals(); }
  });
  it("keeps disabled inbox closed and prevents malformed links", async () => {
    const disabled = await setup(false); expect(disabled.root.querySelector("form")).toBeNull(); disabled.dispose();
    const { root, api, dispose } = await setup(); const request = vi.spyOn(api, "siteFeedback");
    root.querySelector<HTMLTextAreaElement>('[name="feedback-content"]')!.value = "资料问题";
    const urls = root.querySelector<HTMLTextAreaElement>('[name="feedback-urls"]')!;
    urls.value = "javascript:alert(1)";
    send(root);
    expect(request).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(urls);
    expect(urls.getAttribute("aria-invalid")).toBe("true");
    urls.dispatchEvent(new Event("input", { bubbles: true }));
    expect(urls.hasAttribute("aria-invalid")).toBe(false);
    for (const malformed of ["https:localhost", "http:///localhost", "https://localhost/a b", "https://localhost/a\tb"]) {
      urls.value = malformed;
      send(root);
      expect(request).not.toHaveBeenCalled();
      expect(urls.getAttribute("aria-invalid")).toBe("true");
      expect(document.activeElement).toBe(urls);
    }
    dispose();
  });
  it("rechecks feedback availability after a loading failure and focuses an empty required note", async () => {
    const api = new ApiClient({ mode: "fixture" });
    const read = vi.spyOn(api, "diagnostics").mockResolvedValue({ capabilities: { site_feedback: true } } as never);
    const root = document.body.appendChild(document.createElement("section"));
    const dispose = mountFeedbackPage(root, api, undefined, Promise.reject(new Error("offline")));
    await vi.waitFor(() => expect(root.textContent).toContain("加载失败"));
    expect(root.querySelector("form")).toBeNull();
    root.querySelector("button")!.click();
    await vi.waitFor(() => expect(root.querySelector("form")).not.toBeNull());
    expect(read).toHaveBeenCalledOnce();
    root.querySelector("form")!.requestSubmit();
    expect(document.activeElement).toBe(root.querySelector('[name=feedback-content][aria-invalid=true]'));
    expect(root.querySelector("[role=status]")?.textContent).toContain("1–4000");
    dispose();
    root.remove();
  });
  it.each([403, 413, 422])("keeps input and avoids blind retry advice after HTTP %s", async status => {
    const { root, api, dispose } = await setup();
    vi.spyOn(api, "siteFeedback").mockRejectedValue(new ApiClientError("", "http", status));
    const field = root.querySelector<HTMLTextAreaElement>("[name=feedback-content]")!;
    field.value = "资料建议";
    send(root);
    await vi.waitFor(() => expect(root.textContent).toContain("内容已保留"));
    expect(root.textContent).not.toContain("安全重试");
    expect(field.value).toBe("资料建议");
    dispose();
  });
  it("posts to the selected dataset inbox with an idempotency key", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ receipt_id: "receipt", status: "submitted" }), { status: 201 }));
    const api = new ApiClient({ datasetId: "convergence", fetcher });
    await api.siteFeedback({ schema_version: 1, feedback_type: "site", category: "data", content: "请核对说明", reference_urls: [] }, "a".repeat(24));
    expect(fetcher.mock.calls[0]![0]).toBe("/datasets/convergence/v1/site-feedback");
    expect(new Headers(fetcher.mock.calls[0]![1]?.headers).get("Idempotency-Key")).toBe("a".repeat(24));
  });
});
