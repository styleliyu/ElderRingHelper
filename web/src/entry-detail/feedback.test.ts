import { describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { mountEntryFeedback } from "./feedback";

async function setup(enabled?: boolean) {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "diagnostics").mockResolvedValue({ capabilities: { entry_feedback: enabled } } as never);
  const root = document.createElement("div");
  document.body.append(root);
  const dispose = mountEntryFeedback(root, api, "er:goods:150", "detail-build");
  await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
  return { api, root, dispose };
}

function send(root: HTMLElement) { root.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }

describe("entry correction feedback", () => {
  it.each([false, undefined])("keeps disabled or old capability hidden: %s", async (enabled) => {
    const { root, dispose } = await setup(enabled);
    expect(root.querySelector("form")).toBeNull();
    dispose();
  });

  it("binds current detail, preserves text and key on retry, creates new key for edits", async () => {
    const { api, root, dispose } = await setup(true);
    const request = vi.spyOn(api, "entryFeedback").mockRejectedValue(new ApiClientError("offline", "network"));
    const content = root.querySelector<HTMLTextAreaElement>("[name=feedback-content]")!;
    content.value = "<script>alert(1)</script> 修改";
    send(root); send(root);
    expect(request).toHaveBeenCalledTimes(1);
    await vi.waitFor(() => expect(root.textContent).toContain("安全重试"));
    expect(content.value).toContain("<script>");
    send(root);
    await vi.waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(request.mock.calls[0]![1]).toBe(request.mock.calls[1]![1]);
    await vi.waitFor(() => expect(content.disabled).toBe(false));
    content.value = "新的说明";
    request.mockResolvedValue({ receipt_id: "<img src=x onerror=alert(1)>", status: "submitted" });
    send(root);
    await vi.waitFor(() => expect(root.textContent).toContain("意见已保存"));
    expect(request.mock.calls[2]![1]).not.toBe(request.mock.calls[1]![1]);
    expect(request.mock.calls[2]![0]).toEqual({ schema_version: 1, entity_id: "er:goods:150", build_id: "detail-build", content: "新的说明", reference_urls: [] });
    expect(root.querySelector("img,script")).toBeNull();
    expect(content.value).toBe("");
    dispose();
  });

  it("validates Unicode length and reference URLs before submitting", async () => {
    const { api, root, dispose } = await setup(true);
    const request = vi.spyOn(api, "entryFeedback").mockResolvedValue({ receipt_id: "receipt", status: "submitted" });
    const content = root.querySelector<HTMLTextAreaElement>("[name=feedback-content]")!;
    const urls = root.querySelector<HTMLTextAreaElement>("[name=feedback-urls]")!;
    content.value = "😀".repeat(4001); send(root);
    expect(request).not.toHaveBeenCalled();
    content.value = "😀".repeat(4000);
    urls.value = "javascript:alert(1)"; send(root);
    expect(request).not.toHaveBeenCalled();
    urls.value = "https://example.invalid/reference";
    send(root);
    await vi.waitFor(() => expect(root.textContent).toContain("意见已保存"));
    expect(request).toHaveBeenCalledTimes(1);
    dispose();
  });

  it.each([429, 503, 404, 409])("keeps a draft after HTTP %s", async (status) => {
    const { api, root, dispose } = await setup(true);
    vi.spyOn(api, "entryFeedback").mockRejectedValue(new ApiClientError("unavailable", "http", status));
    const content = root.querySelector<HTMLTextAreaElement>("textarea")!;
    content.value = "请核对地点"; send(root);
    await vi.waitFor(() => expect(root.textContent).toContain("内容已保留"));
    expect(content.value).toBe("请核对地点");
    dispose();
  });

  it("aborts and discards late results on navigation", async () => {
    const { api, root, dispose } = await setup(true);
    let resolve!: (value: { receipt_id: string; status: "submitted" }) => void;
    const request = vi.spyOn(api, "entryFeedback").mockReturnValue(new Promise((done) => { resolve = done; }));
    root.querySelector<HTMLTextAreaElement>("textarea")!.value = "修改";
    send(root); dispose();
    expect(request.mock.calls[0]![2]!.aborted).toBe(true);
    resolve({ receipt_id: "late", status: "submitted" });
    await Promise.resolve();
    expect(root.textContent).toBe("");
  });

  it("sends an idempotency header and body through the real client transport", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ receipt_id: "r", status: "submitted" })));
    const api = new ApiClient({ fetcher });
    await api.entryFeedback({ schema_version: 1, entity_id: "e", build_id: "b", content: "修改", reference_urls: [] }, "key");
    expect(fetcher.mock.calls[0]![0]).toBe("/v1/entry-feedback");
    expect(fetcher.mock.calls[0]![1].headers["Idempotency-Key"]).toBe("key");
  });
});
