import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { mountRandomEntry } from "./random-entry";

describe("random exploration", () => {
  it("excludes current entry and prevents concurrent clicks", async () => {
    const api = new ApiClient({ mode: "fixture" });
    let resolve!: (value: { status: "found"; entity_id: string; build_id: string }) => void;
    const request = vi.spyOn(api, "randomEntry").mockReturnValue(new Promise((r) => { resolve = r; }));
    const host = document.createElement("div");
    const navigate = vi.fn();
    const dispose = mountRandomEntry(host, api, "current", navigate);
    host.querySelector("button")!.click();
    host.querySelector("button")!.click();
    expect(request).toHaveBeenCalledTimes(1);
    expect(request.mock.calls[0]![0]).toBe("current");
    resolve({ status: "found", entity_id: "outside-search-page", build_id: "b" });
    await vi.waitFor(() => expect(navigate).toHaveBeenCalledWith("outside-search-page"));
    dispose();
  });
  it("ignores a result after leaving the page", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "randomEntry").mockResolvedValue({ status: "found", entity_id: "old", build_id: "b" });
    const host = document.createElement("div");
    const navigate = vi.fn();
    const dispose = mountRandomEntry(host, api, undefined, navigate);
    host.querySelector("button")!.click();
    dispose();
    await Promise.resolve();
    expect(navigate).not.toHaveBeenCalled();
  });
  it("announces empty and failure, allowing retry", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "randomEntry").mockResolvedValueOnce({ status: "empty", entity_id: null, build_id: "b" })
      .mockRejectedValueOnce(new Error("unavailable"));
    const host = document.createElement("div");
    const dispose = mountRandomEntry(host, api, undefined, vi.fn());
    const button = host.querySelector("button")!;
    button.click();
    await vi.waitFor(() => expect(host.textContent).toContain("暂无其他"));
    button.click();
    await vi.waitFor(() => expect(host.textContent).toContain("请重试"));
    expect(button.disabled).toBe(false);
    dispose();
  });
});
