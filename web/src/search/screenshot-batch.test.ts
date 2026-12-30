import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { CropReview } from "./icon-query";
import { mountScreenshotBatch } from "./screenshot-batch";
import { batchScope, localGallery } from "./screenshot-batch-access";

const id = "eldenring";
const build = "entry-release";
const registry = { default: id, datasets: [{
  id, api_prefix: "", available: true, label: "游戏原版", catalog_summary: { illustrated: 2 },
  capabilities: { catalog: true, detail: true, icon_search: true, entry_links: true,
    batch_icon_build: build, indexed_icon_sources: [id] },
}] };
const ready = { profile: "local-full", status: "ready", build_id: "edition", schema_version: "p3-answer-runtime-v1",
  capabilities: { detail: true }, detail: { status: "ready", build_id: build } };

afterEach(() => vi.unstubAllGlobals());

async function batch() {
  const uploaded: string[] = [];
  const fault = { book: false, search: 0 };
  const fetcher = vi.fn<typeof fetch>(async (url, options) => {
    const path = new URL(String(url), location.origin).pathname;
    if (path === "/v1/datasets") return Response.json(registry, { status: fault.book ? 503 : 200 });
    if (path === "/v1/diagnostics") return Response.json(ready);
    if (path !== "/v1/icon-search") throw new Error(path);
    const body = JSON.parse(String(options!.body));
    expect(options).toMatchObject({ mode: "same-origin", redirect: "error", cache: "no-store" });
    expect(body).toMatchObject({ batch_build: build, query: "", limit: 12 });
    uploaded.push(body.rgb[0]);
    return Response.json({ dataset_id: id, build_id: build, cards: [] },
      { status: fault.search === uploaded.length ? 500 : 200 });
  });
  vi.stubGlobal("fetch", fetcher);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: vi.fn(),
  } as unknown as CanvasRenderingContext2D);
  const api = new ApiClient();
  const dialog = document.createElement("dialog");
  dialog.open = true;
  document.body.append(dialog);
  const status = document.createElement("p");
  const review = new CropReview(vi.fn());
  const source = { api, targets: () => [{ id, api, request: {} }], scope: () => id };
  const widget = mountScreenshotBatch(dialog, source, review,
    (_, box) => (box.x ? "B" : "A").repeat(224 * 224 * 4), vi.fn(), status);
  const { panel } = widget;
  dialog.append(status, panel);
  const crops = [0, 64].map(x => {
    const stamp = document.createElement("canvas");
    stamp.width = stamp.height = 64;
    const select = document.createElement("button");
    dialog.append(stamp, select);
    return { box: { x, y: 0, size: 64 }, key: x + ",0,64", name: "选区 " + x, stamp, select };
  });
  widget.sync({ width: 128, height: 128 } as ImageBitmap, crops);
  await vi.waitFor(() => expect(panel.hidden).toBe(false));
  panel.open = true;
  await vi.waitFor(() => expect(panel.querySelectorAll("input")).toHaveLength(2));
  const send = panel.querySelector<HTMLButtonElement>(".button--secondary")!;
  const progress = panel.querySelector<HTMLElement>('[role="status"]')!;
  const checks = () => [...panel.querySelectorAll<HTMLInputElement>("input:enabled")];
  return { uploaded, fault, status, review, widget, panel, send, progress, checks };
}

it("only resends the missed crop and removes zero counts and the send action after completion", async () => {
  const { uploaded, fault, panel, send, progress, checks, widget } = await batch();
  try {
    expect(send.disabled).toBe(true);
    expect(panel.textContent).not.toContain("0 框");
    fault.search = 2;
    checks().forEach(input => input.click());
    expect(panel.textContent).toContain("已选 2 框，发送 2 次");
    expect(uploaded).toEqual([]);
    send.click();
    await vi.waitFor(() => expect(progress.textContent).toContain("已停止（1/2）"));
    expect(document.activeElement).toBe(progress);
    expect(uploaded).toEqual(["A", "B"]);
    expect(send.disabled).toBe(true);
    expect(checks()).toHaveLength(1);
    expect(checks()[0]!.checked).toBe(false);
    checks()[0]!.click();
    expect(progress.textContent).toBe("");
    expect(panel.textContent).toContain("已选 1 框，发送 1 次");
    send.click();
    await vi.waitFor(() => expect(progress.textContent).toBe("已完成 1 次查找。"));
    expect(uploaded).toEqual(["A", "B", "B"]);
    expect(send.hidden).toBe(true);
    expect(panel.textContent).not.toContain("0 框");
    expect(panel.querySelectorAll(".screenshot-batch__view")).toHaveLength(2);
    expect(panel.textContent).toContain("查看 · 无匹配");
    expect(panel.textContent).not.toContain("查看 · 已查");
  } finally { widget.dispose(); }
});

it("announces a failed access check inside the dialog without sending any crop", async () => {
  const { uploaded, fault, panel, send, status, checks, widget } = await batch();
  try {
    checks()[0]!.click();
    fault.book = true;
    send.click();
    await vi.waitFor(() => expect(status.textContent).toContain("未能核对本机图库"));
    expect(document.activeElement).toBe(status);
    expect(panel.open).toBe(false);
    expect(uploaded).toEqual([]);
  } finally { widget.dispose(); }
});

it("checks the library origin and rejects an image embedded in the search settings", () => {
  const api = new ApiClient({ fetcher: vi.fn() });
  expect(localGallery(api, id)).toBe(true);
  for (const healthUrl of ["https://example.org/v1/health", "/datasets/convergence/v1/health", "/v1/health?other"]) {
    expect(localGallery({ datasetId: id, healthUrl }, id)).toBe(false);
  }
  expect(batchScope({ api, targets: () => [{ id, api, request: { rgb: "unexpected" } }], scope: () => id })).toBeUndefined();
});
