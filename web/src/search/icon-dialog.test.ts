import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { iconSearchButton, matchesImageHeader, squareCrop } from "./icon-dialog";
import { mountSearchPage } from "./page";

it("keeps a square inside the source for reverse drags and edge overflow", () => {
  expect(squareCrop({ x: 110, y: 20 }, { x: -100, y: 120 }, 150, 100))
    .toEqual({ x: 10, y: 0, size: 100 });
  expect(squareCrop({ x: 80, y: 60 }, { x: 50, y: 50 }, 100, 100))
    .toEqual({ x: 50, y: 30, size: 30 });
});

it("does not send any image when opening the chooser or dropping a non-image", async () => {
  const search = vi.fn();
  const trigger = iconSearchButton(search, "eldenring", () => ({}));
  document.body.append(trigger);
  try {
    trigger.click();
    const dialog = trigger.nextElementSibling as HTMLDialogElement;
    const event = new Event("drop", { cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { files: [new File(["bad"], "test.txt", { type: "text/plain" })] } });
    dialog.dispatchEvent(event);
    expect(dialog.querySelector("[role=status]")?.textContent).toContain("无法读取");
    expect(search).not.toHaveBeenCalled();
    dialog.dispatchEvent(new Event("close"));
  } finally { trigger.remove(); }
});

it("uses only the source entity for similar icons and aborts on close", async () => {
  const search = vi.fn().mockResolvedValue({ dataset_id: "eldenring", cards: [] });
  const trigger = iconSearchButton(search, "eldenring", () => ({ entity_id: "one" }), true);
  document.body.append(trigger);
  try {
    trigger.click();
    const dialog = trigger.nextElementSibling as HTMLDialogElement;
    expect(dialog.querySelector("input[type=file]")).toBeNull();
    expect(dialog.querySelector<HTMLInputElement>(".icon-query input")?.value).toBe("");
    expect(JSON.stringify(search.mock.calls[0]![0])).toBe('{"entity_id":"one"}');
    dialog.dispatchEvent(new Event("close"));
    expect(search.mock.calls[0]![1].aborted).toBe(true);
  } finally { trigger.remove(); }
});

it("refines a similar icon by text alone and cancels back to cached results without sending pixels", async () => {
  const card = { match: "strong", thumbnail: "/media/entry-images/thumb/2.webp", entries: [
    { id: "er:weapon:102", type: "weapon", name: "匕首" },
  ] };
  const data = { dataset_id: "eldenring", build_id: "base", cards: [card] };
  const search = vi.fn().mockResolvedValueOnce(data).mockResolvedValueOnce({ ...data, cards: [] })
    .mockReturnValueOnce(new Promise(() => {}));
  const trigger = iconSearchButton(search, "eldenring", () => ({ entity_id: "er:weapon:100" }), true);
  document.body.append(trigger);
  trigger.click();
  const dialog = trigger.nextElementSibling as HTMLDialogElement;
  const input = dialog.querySelector<HTMLInputElement>(".icon-query input")!;
  try {
    await vi.waitFor(() => expect(dialog.textContent).toContain("匕首"));
    input.value = "  only in this dialog  ";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", isComposing: true }));
    expect(search).toHaveBeenCalledOnce();
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    expect(search.mock.calls[1]?.[0]).toEqual({
      entity_id: "er:weapon:100", query: "only in this dialog", limit: 12, offset: 0,
    });
    await vi.waitFor(() => expect(dialog.textContent).toContain("没有同时匹配"));
    expect(dialog.textContent).not.toContain("匕首");
    input.value = "致命一击";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(search.mock.calls[2]?.[1].aborted).toBe(true);
    expect(search).toHaveBeenCalledTimes(3);
    expect(dialog.textContent).toContain("匕首");
    expect(input.value).toBe("");
  } finally {
    dialog.dispatchEvent(new Event("close"));
    trigger.remove();
  }
});

it("requires matching signatures for all three image formats", () => {
  const png = Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10);
  const jpeg = Uint8Array.of(255, 216, 255);
  const webp = Uint8Array.of(82, 73, 70, 70, 0, 0, 0, 0, 87, 69, 66, 80);
  expect(matchesImageHeader("image/png", png)).toBe(true);
  expect(matchesImageHeader("image/jpeg", jpeg)).toBe(true);
  expect(matchesImageHeader("image/webp", webp)).toBe(true);
  expect(matchesImageHeader("image/webp", webp.slice(0, 11))).toBe(false);
  expect(matchesImageHeader("image/png", jpeg)).toBe(false);
  expect(matchesImageHeader("image/svg+xml", png)).toBe(false);
});

it("rejects a selection above 2 MiB before reading it", () => {
  const trigger = iconSearchButton(vi.fn(), "eldenring", () => ({}));
  document.body.append(trigger);
  try {
    trigger.click();
    const dialog = trigger.nextElementSibling as HTMLDialogElement;
    const event = new Event("drop", { cancelable: true });
    const file = { type: "image/png", size: 2097153, slice: vi.fn() };
    Object.defineProperty(event, "dataTransfer", { value: { files: [file] } });
    dialog.dispatchEvent(event);
    expect(file.slice).not.toHaveBeenCalled();
    expect(dialog.querySelector("[role=status]")?.textContent).toContain("无法读取");
    dialog.dispatchEvent(new Event("close"));
  } finally { trigger.remove(); }
});

describe("upload dialog lifetime", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  const image = (width = 4096) => ({ width, height: width, close: vi.fn() });
  it.each(["cancel", "pagehide", "abort"])("cleans up a dialog outside its form on %s", reason => {
    const page = new AbortController();
    const suggestions = vi.fn().mockReturnValue(new Promise(() => {}));
    const form = document.createElement("form");
    const trigger = iconSearchButton(vi.fn(), "eldenring", () => ({}), false, page.signal, { api: { suggestions } });
    form.append(trigger);
    document.body.append(form);
    try {
      trigger.click();
      const dialog = document.querySelector<HTMLDialogElement>("dialog.icon-dialog[open]")!;
      expect(form.contains(dialog)).toBe(false);
      const input = dialog.querySelector<HTMLInputElement>(".icon-lookup__line input")!;
      input.value = "pending";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      const pending = suggestions.mock.calls[0]?.[2] as AbortSignal;
      expect(pending.aborted).toBe(false);
      if (reason === "abort") {
        form.remove();
        page.abort();
      } else if (reason === "pagehide") window.dispatchEvent(new Event("pagehide"));
      else dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
      expect(pending.aborted).toBe(true);
      expect(dialog.isConnected).toBe(false);
      expect(trigger.getAttribute("aria-expanded")).toBe("false");
      if (reason !== "abort") {
        trigger.click();
        const reopened = document.querySelector<HTMLDialogElement>("dialog.icon-dialog[open]")!;
        expect(reopened.querySelector<HTMLInputElement>(".icon-lookup__line input")?.value).toBe("");
        dialog.dispatchEvent(new Event("close"));
        expect(reopened.isConnected).toBe(true);
        page.abort();
        expect(reopened.isConnected).toBe(false);
      }
    } finally {
      page.abort();
      form.remove();
    }
  });

  function drop(dialog: HTMLDialogElement): void {
    const header = Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10);
    const file = { type: "image/png", size: 128, slice: () => ({ arrayBuffer: async () => header.buffer }) };
    const event = new Event("drop", { cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { files: [file] } });
    dialog.dispatchEvent(event);
  }

  async function setup() {
    const decode = vi.fn();
    vi.stubGlobal("createImageBitmap", decode);
    const drawImage = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage, fillRect: vi.fn(), strokeRect: vi.fn(),
      getImageData: () => ({ data: new Uint8ClampedArray(224 * 224 * 4) }),
    } as unknown as CanvasRenderingContext2D);
    const root = document.createElement("main"); document.body.append(root);
    const api = new ApiClient({ mode: "fixture" });
    const search = vi.spyOn(api, "iconSearch").mockReturnValue(new Promise(() => {}));
    const dispose = mountSearchPage(root, {
      api, iconAvailable: Promise.resolve(true), query: new URLSearchParams("q=blade"),
      navigate: vi.fn(), currentUrl: () => "",
    });
    await vi.waitFor(() => expect(root.querySelector(".icon-trigger")).not.toBeNull());
    const open = () => {
      root.querySelector<HTMLButtonElement>(".icon-trigger")!.click();
      const dialog = root.querySelector<HTMLDialogElement>(".icon-dialog")!;
      return { dialog, canvas: dialog.querySelector("canvas")!, send: dialog.querySelector<HTMLButtonElement>("canvas+button")! };
    };
    return { decode, drawImage, search, open, dispose, remove: () => { dispose(); root.remove(); } };
  }

  it("combines only a confirmed crop and its independent text, replacing rather than merging shared icon entries", async () => {
    const view = await setup();
    const url = location.href;
    try {
      const first = { id: "er:weapon:1", type: "weapon", name: "短剑" };
      const second = { id: "er:weapon:2", type: "weapon", name: "长剑" };
      const response = (...entries: typeof first[]) => ({ dataset_id: "eldenring", build_id: "base", cards: [
        { match: "strong", thumbnail: "/media/entry-images/thumb/2.webp", entries },
      ] });
      view.search.mockResolvedValueOnce(response(first, second)).mockResolvedValueOnce(response(second));
      view.decode.mockResolvedValue(image(128));
      const { dialog, canvas, send } = view.open();
      const panel = dialog.querySelector<HTMLElement>(".icon-query")!;
      const text = panel.querySelector("input")!;
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      expect(panel.hidden).toBe(true);
      send.click();
      await vi.waitFor(() => expect(dialog.querySelectorAll(".visual-entry")).toHaveLength(2));
      const original = view.search.mock.calls[0]![0] as Record<string, unknown>;
      expect(original).toMatchObject({ rgb: expect.any(String), query: "", offset: 0, limit: 12 });
      expect(text.maxLength).toBe(200);
      expect(text.value).toBe("");
      text.value = "  thrusting slash  ";
      text.dispatchEvent(new Event("input", { bubbles: true }));
      expect(view.search).toHaveBeenCalledOnce();
      panel.querySelector("button")!.click();
      await vi.waitFor(() => expect(dialog.querySelectorAll(".visual-entry")).toHaveLength(1));
      expect(view.search.mock.calls[1]?.[0]).toEqual({ ...original, query: "thrusting slash" });
      expect(dialog.querySelector(".visual-card")?.textContent).toContain("长剑");
      expect(dialog.querySelector(".visual-card")?.textContent).not.toContain("短剑");
      expect(location.href).toBe(url);
      expect(JSON.stringify([localStorage, sessionStorage])).not.toContain("thrusting slash");
      text.value = "";
      text.dispatchEvent(new Event("input"));
      expect(dialog.querySelectorAll(".visual-entry")).toHaveLength(2);
      expect(view.search).toHaveBeenCalledTimes(2);
      text.value = "strike";
      text.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "-" }));
      expect(view.search.mock.calls[2]?.[1]?.aborted).toBe(true);
      expect(panel.hidden).toBe(true);
      expect(text.value).toBe("");
      expect(dialog.querySelector(".visual-entry")).toBeNull();
    } finally { view.remove(); }
  });

  it("aborts an upload and releases the bitmap and full-size canvas when leaving the search page", async () => {
    const view = await setup();
    try {
      const bitmap = image();
      view.decode.mockResolvedValue(bitmap);
      const { dialog, canvas, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      expect(canvas.width).toBe(4096);
      send.click();
      const signal = view.search.mock.calls[0]![1]!;
      view.dispose();
      expect(signal.aborted).toBe(true);
      expect(dialog.isConnected).toBe(false);
      expect([canvas.width, canvas.height]).toEqual([0, 0]);
      dialog.dispatchEvent(new Event("close"));
      expect(bitmap.close).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

  it("discards a late decode after close without changing a newly opened dialog", async () => {
    const view = await setup();
    try {
      let finish!: (bitmap: ReturnType<typeof image>) => void;
      const late = image(), current = image(160);
      view.decode.mockReturnValueOnce(new Promise(resolve => { finish = resolve; })).mockResolvedValue(current);
      const first = view.open();
      drop(first.dialog);
      await vi.waitFor(() => expect(view.decode).toHaveBeenCalledOnce());
      first.dialog.dispatchEvent(new Event("close"));
      const second = view.open();
      drop(second.dialog);
      await vi.waitFor(() => expect(second.canvas.width).toBe(160));
      finish(late);
      await vi.waitFor(() => expect(late.close).toHaveBeenCalledOnce());
      expect(view.drawImage).toHaveBeenCalledOnce();
      expect(current.close).not.toHaveBeenCalled();
      expect(second.send.disabled).toBe(false);
      second.dialog.dispatchEvent(new Event("close"));
      expect(current.close).toHaveBeenCalledOnce();
      expect(second.canvas.width).toBe(0);
      expect(view.search).not.toHaveBeenCalled();
    } finally { view.remove(); }
  });

  it("resizes around the centre, moves inside a wide image and restores it without sending", async () => {
    const view = await setup();
    try {
      const bitmap = { ...image(1200), height: 1024 };
      view.decode.mockResolvedValue(bitmap);
      const { dialog, canvas, send } = view.open();
      drop(dialog);
      const tools = dialog.querySelector<HTMLElement>(".icon-crop-tools")!;
      const [shrink, grow, restore] = Array.from(tools.querySelectorAll("button"));
      await vi.waitFor(() => expect(tools.hidden).toBe(false));
      expect(grow!.disabled).toBe(true);
      expect(restore!.disabled).toBe(true);
      shrink!.click();
      expect(tools.querySelector("output")!.value).toBe("973 × 973");
      expect(grow!.disabled).toBe(false);
      expect(view.search).not.toHaveBeenCalled();
      send.click();
      expect(view.drawImage).toHaveBeenLastCalledWith(bitmap, 113.5, 25.5, 973, 973, 0, 0, 224, 224);
      canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp" }));
      expect(view.search.mock.calls[0]?.[1]?.aborted).toBe(true);
      send.click();
      expect(view.drawImage).toHaveBeenLastCalledWith(bitmap, 113.5, 0, 973, 973, 0, 0, 224, 224);
      restore!.click();
      expect(restore!.disabled).toBe(true);
      send.click();
      expect(view.drawImage).toHaveBeenLastCalledWith(bitmap, 88, 0, 1024, 1024, 0, 0, 224, 224);
      canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "Home" }));
      expect(view.search.mock.calls[2]?.[1]?.aborted).toBe(false);
    } finally { view.remove(); }
  });

  it("keeps the preview across viewport changes and clears it when the document enters the back-forward cache", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const view = await setup();
    try {
      const bitmap = image(512);
      view.decode.mockResolvedValue(bitmap);
      const first = view.open();
      drop(first.dialog);
      await vi.waitFor(() => expect(first.send.disabled).toBe(false));
      window.dispatchEvent(new Event("resize"));
      document.dispatchEvent(new Event("fullscreenchange"));
      expect(first.canvas.width).toBe(512);
      expect(bitmap.close).not.toHaveBeenCalled();
      first.send.click();
      window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
      expect(view.search.mock.calls[0]?.[1]?.aborted).toBe(true);
      expect(first.dialog.isConnected).toBe(false);
      expect(bitmap.close).toHaveBeenCalledOnce();
      expect(first.canvas.width).toBe(0);
      window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
      const second = view.open();
      expect(second.dialog).not.toBe(first.dialog);
      expect(second.canvas.hidden).toBe(true);
      expect(second.send.disabled).toBe(true);
      second.dialog.dispatchEvent(new Event("close"));
      expect(bitmap.close).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

  it("remembers at most four crops per open image, never sends on selection and releases all previews", async () => {
    const view = await setup();
    try {
      const first = image(200), second = image(160);
      view.decode.mockResolvedValueOnce(first).mockResolvedValueOnce(second);
      const { dialog, canvas, send } = view.open();
      drop(dialog);
      const slots = dialog.querySelector<HTMLElement>(".icon-crop-saved")!;
      await vi.waitFor(() => expect(slots.hidden).toBe(false));
      const keep = slots.querySelector("button")!;
      for (let n = 0; n < 4; n++) {
        keep.click();
        expect(keep.disabled).toBe(true);
        canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "-" }));
      }
      const stamps = [...slots.querySelectorAll("canvas")];
      expect(stamps).toHaveLength(4);
      expect(keep.disabled).toBe(true);
      const slot = slots.querySelector<HTMLButtonElement>("[aria-pressed]")!;
      slot.click();
      expect(slot.getAttribute("aria-pressed")).toBe("true");
      expect(view.search).not.toHaveBeenCalled();
      send.click();
      expect(view.drawImage).toHaveBeenLastCalledWith(first, 0, 0, 200, 200, 0, 0, 224, 224);
      drop(dialog);
      await vi.waitFor(() => expect(canvas.width).toBe(160));
      expect(first.close).toHaveBeenCalledOnce();
      expect(view.search.mock.calls[0]?.[1]?.aborted).toBe(true);
      expect(stamps.every(stamp => stamp.width === 0 && stamp.height === 0 && !stamp.isConnected)).toBe(true);
      keep.click();
      const stamp = slots.querySelector("canvas")!;
      dialog.dispatchEvent(new Event("cancel"));
      expect(stamp.width).toBe(0);
      expect(second.close).toHaveBeenCalledOnce();
      expect(view.search).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

  it("keeps the confirmed crop, request filters and candidates on failure and retries with the same payload", async () => {
    const view = await setup();
    try {
      view.decode.mockResolvedValue(image(128));
      const data = { dataset_id: "eldenring", build_id: "test", cards: [{
        thumbnail: "/media/entry-images/ei-0123456789abcdef/thumb/00010.webp", match: "possible",
        entries: [{ id: "er:weapon:100", type: "weapon", name: "示例剑" }],
      }] };
      view.search.mockResolvedValueOnce(data).mockRejectedValueOnce(new Error()).mockResolvedValueOnce(data);
      const { dialog, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      send.click();
      await vi.waitFor(() => expect(dialog.querySelector(".visual-card")).not.toBeNull());
      const previous = dialog.querySelector(".visual-card");
      send.click();
      await vi.waitFor(() => expect(dialog.textContent).toContain("已保留上次结果"));
      expect(dialog.querySelector(".visual-card")).toBe(previous);
      dialog.querySelector<HTMLButtonElement>("[role=status] button")!.click();
      await vi.waitFor(() => expect(dialog.textContent).not.toContain("已保留上次结果"));
      expect(view.search).toHaveBeenCalledTimes(3);
      expect(view.search.mock.calls[2]?.[0]).toEqual(view.search.mock.calls[0]?.[0]);
      expect(view.decode).toHaveBeenCalledOnce();
      const invalid = image(8);
      view.decode.mockResolvedValueOnce(invalid);
      drop(dialog);
      await vi.waitFor(() => expect(dialog.textContent).toContain("已保留原图和选区"));
      expect(invalid.close).toHaveBeenCalledOnce();
      expect(dialog.querySelector("canvas")?.width).toBe(128);
      expect(dialog.querySelector(".visual-card")?.textContent).toContain("示例剑");
      expect(send.disabled).toBe(false);
    } finally { view.remove(); }
  });

  it("releases a failed preview, allows retrying the selection and retries matching without decoding again", async () => {
    const view = await setup();
    try {
      const failed = image(), valid = image(160);
      view.decode.mockResolvedValueOnce(failed).mockResolvedValue(valid);
      view.drawImage.mockImplementationOnce(() => { throw new Error("preview failed"); });
      view.search.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ dataset_id: "eldenring", cards: [] });
      const { dialog, canvas, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(dialog.textContent).toContain("无法读取图片"));
      expect(failed.close).toHaveBeenCalledOnce();
      expect(canvas.width).toBe(0);
      expect(send.disabled).toBe(true);
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      send.click();
      await vi.waitFor(() => expect(dialog.textContent).toContain("图标检索暂不可用"));
      send.click();
      await vi.waitFor(() => expect(dialog.textContent).toContain("没有找到足够相似的图标"));
      expect(view.decode).toHaveBeenCalledTimes(2);
      expect(view.search).toHaveBeenCalledTimes(2);
      view.dispose();
      expect(valid.close).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });
});
