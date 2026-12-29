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
