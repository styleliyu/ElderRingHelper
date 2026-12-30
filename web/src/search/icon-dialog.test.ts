import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import { entryHash } from "../router";
import { encodeSelection, iconSearchButton, matchesImageHeader, squareCrop } from "./icon-dialog";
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

it.each(["foreign", "blank"])("does not send a similar icon from a %s source edition", mode => {
  const source = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  if (mode === "foreign") Object.assign(source, { dataset_id: "convergence" });
  else source.build_id = " ";
  const search = vi.fn();
  const controller = new AbortController();
  const trigger = iconSearchButton(search, "eldenring", () => ({ entity_id: source.entry.entity_id }), true,
    controller.signal, { api: new ApiClient({ mode: "fixture" }), source });
  document.body.append(trigger);
  try {
    trigger.click();
    expect(search).not.toHaveBeenCalled();
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
  } finally { controller.abort(); trigger.remove(); }
});

it.each(["fetch", "body"])("discards a cancelled %s after switching away and back to the same library", async stage => {
  let finish!: () => void;
  const pending = new Promise<void>(resolve => { finish = resolve; });
  let active: AbortSignal | undefined;
  const api = new ApiClient({ fetcher: async (_, init) => {
    active = init!.signal!;
    const response = new Response(JSON.stringify({ dataset_id: "eldenring", build_id: "v1", cards: [] }));
    if (stage === "fetch") await pending;
    else {
      const read = response.json.bind(response);
      response.json = async () => { await pending; return read(); };
    }
    return response;
  } });
  const page = new AbortController();
  const trigger = iconSearchButton(api.iconSearch.bind(api), "eldenring", () => ({ entity_id: "er:weapon:101" }),
    true, page.signal, { api });
  document.body.append(trigger);
  try {
    trigger.click();
    const dialog = trigger.nextElementSibling as HTMLDialogElement;
    await Promise.resolve();
    api.setDataset("convergence");
    api.setDataset("eldenring");
    expect(active?.aborted).toBe(true);
    finish();
    await vi.waitFor(() => expect(dialog.querySelector('[aria-busy="true"]')).toBeNull());
    expect(dialog.isConnected).toBe(false);
    expect(dialog.textContent).not.toContain("重试");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
  } finally { finish(); page.abort(); trigger.remove(); }
});

it("offers a retry after a real timeout and accepts a verified empty response", async () => {
  const search = vi.fn().mockRejectedValueOnce(new ApiClientError("timeout", "timeout"))
    .mockResolvedValueOnce({ dataset_id: "eldenring", build_id: "v1", cards: [] });
  const trigger = iconSearchButton(search, "eldenring", () => ({ entity_id: "er:weapon:100" }), true);
  document.body.append(trigger);
  trigger.click();
  const dialog = trigger.nextElementSibling as HTMLDialogElement;
  try {
    await vi.waitFor(() => expect(dialog.textContent).toContain("重试"));
    dialog.querySelector<HTMLButtonElement>("[role=status] button")!.click();
    await vi.waitFor(() => expect(dialog.textContent).toContain("没有找到足够相似的图标"));
    expect(search.mock.calls.map(([body]) => body)).toEqual([{ entity_id: "er:weapon:100" }, { entity_id: "er:weapon:100" }]);
  } finally { dialog.dispatchEvent(new Event("close")); trigger.remove(); }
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
    const apply = dialog.querySelector<HTMLButtonElement>(".icon-refine button")!;
    input.dispatchEvent(new CompositionEvent("compositionstart"));
    input.value = "bisi";
    input.dispatchEvent(new InputEvent("input", { isComposing: true }));
    expect(apply.disabled).toBe(true);
    input.value = "匕首";
    input.dispatchEvent(new InputEvent("input", { isComposing: true }));
    input.dispatchEvent(new CompositionEvent("compositionend"));
    expect(apply.disabled).toBe(false);
    expect(search).toHaveBeenCalledOnce();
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

it("waits for confirmation when clearing a similar-icon query with no original response", async () => {
  const search = vi.fn().mockReturnValue(new Promise(() => {}));
  const trigger = iconSearchButton(search, "eldenring", () => ({ entity_id: "one" }), true);
  document.body.append(trigger);
  trigger.click();
  const dialog = trigger.nextElementSibling as HTMLDialogElement;
  try {
    const input = dialog.querySelector<HTMLInputElement>(".icon-query input")!;
    input.value = "blade";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(search).toHaveBeenCalledTimes(2);
    dialog.querySelector<HTMLButtonElement>("[role=status] button")!.click();
    expect(search).toHaveBeenCalledTimes(3);
    expect(search.mock.calls[2]?.[0]).toEqual({ entity_id: "one" });
  } finally {
    dialog.dispatchEvent(new Event("close"));
    trigger.remove();
  }
});

it("keeps focus in a similar-icon dialog when a successful retry removes its button", async () => {
  const search = vi.fn().mockRejectedValueOnce(new Error()).mockResolvedValueOnce({ dataset_id: "eldenring", cards: [] });
  const trigger = iconSearchButton(search, "eldenring", () => ({ entity_id: "one" }), true);
  document.body.append(trigger);
  trigger.click();
  const dialog = trigger.nextElementSibling as HTMLDialogElement;
  try {
    await vi.waitFor(() => expect(dialog.querySelector("[role=status] button")).not.toBeNull());
    const retry = dialog.querySelector<HTMLButtonElement>("[role=status] button")!;
    retry.focus();
    retry.click();
    await vi.waitFor(() => expect(dialog.querySelector("section")?.getAttribute("aria-busy")).toBe("false"));
    expect(retry.isConnected).toBe(false);
    expect(document.activeElement).toBe(dialog.querySelector(".icon-refine summary"));
    expect(search).toHaveBeenCalledTimes(2);
    expect(search.mock.calls[1]![0]).toEqual({ entity_id: "one" });
  } finally {
    dialog.dispatchEvent(new Event("close"));
    trigger.remove();
  }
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
    return { api, decode, drawImage, search, open, dispose, remove: () => { dispose(); root.remove(); } };
  }

  it("isolates only whole pixels inside a fractional box before resampling and rejects less than 16", async () => {
    const view = await setup();
    try {
      const bitmap = image(64) as unknown as ImageBitmap;
      encodeSelection(bitmap, { x: 3.25, y: 7.75, size: 17 });
      expect(view.drawImage).toHaveBeenCalledTimes(2);
      expect(view.drawImage).toHaveBeenNthCalledWith(1, bitmap, 4, 8, 16, 16, 0, 0, 16, 16);
      const clip = view.drawImage.mock.calls[1]![0];
      expect(clip).toBeInstanceOf(HTMLCanvasElement);
      expect(view.drawImage).toHaveBeenLastCalledWith(clip, 0, 0, 224, 224);
      expect(clip.width).toBe(0);
      expect(() => encodeSelection(bitmap, { x: 2.5, y: 0, size: 16 })).toThrow();
      expect(view.drawImage).toHaveBeenCalledTimes(2);
    } finally { view.remove(); }
  });

  it("can send a 16px crop from an odd-width source without taking a neighbouring pixel", async () => {
    const view = await setup();
    try {
      const bitmap = { ...image(16), width: 17 };
      view.decode.mockResolvedValue(bitmap);
      const { dialog, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      send.click();
      expect(view.drawImage).toHaveBeenCalledWith(bitmap, 0, 0, 16, 16, 0, 0, 16, 16);
      expect(view.search).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

  it("shows and sends the same whole pixels for a drag, blocking undersized selections", async () => {
    const view = await setup();
    try {
      const bitmap = image(64);
      view.decode.mockResolvedValue(bitmap);
      const { dialog, canvas, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      canvas.getBoundingClientRect = () => new DOMRect(0, 0, 256, 256);
      canvas.setPointerCapture = vi.fn();
      canvas.hasPointerCapture = () => true;
      const drag = (size: number) => {
        canvas.onpointerdown!({ button: 0, clientX: 13, clientY: 31 } as PointerEvent);
        canvas.onpointermove!({ clientX: 13 + size * 4, clientY: 31 + size * 4 } as PointerEvent);
        canvas.onpointerup!({} as PointerEvent);
      };
      for (const size of [15, 16]) {
        drag(size);
        expect(send.disabled).toBe(true);
        send.click();
        expect(view.search).not.toHaveBeenCalled();
      }
      drag(17);
      expect(dialog.querySelector("output")!.value).toBe("16 × 16");
      expect(send.disabled).toBe(false);
      send.click();
      expect(view.drawImage).toHaveBeenCalledWith(bitmap, 4, 8, 16, 16, 0, 0, 16, 16);
      expect(view.search).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

  it("suspends every old submission until the latest replacement settles, including after a stale decode", async () => {
    const view = await setup();
    try {
      const original = image(128), stale = image(64);
      let finish!: () => void, fail!: () => void;
      view.decode.mockResolvedValueOnce(original)
        .mockReturnValueOnce(new Promise(done => { finish = () => done(stale); }))
        .mockReturnValueOnce(new Promise((_, reject) => { fail = () => reject(new Error()); }));
      const { dialog, send, canvas } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      send.click();
      const input = dialog.querySelector<HTMLInputElement>(".icon-query input")!;
      drop(dialog);
      expect(send.disabled).toBe(true);
      expect(view.search.mock.calls[0]?.[1]?.aborted).toBe(true);
      await vi.waitFor(() => expect(view.decode).toHaveBeenCalledTimes(2));
      drop(dialog);
      await vi.waitFor(() => expect(view.decode).toHaveBeenCalledTimes(3));
      finish();
      await vi.waitFor(() => expect(stale.close).toHaveBeenCalledOnce());
      expect(send.disabled).toBe(true);
      canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "-" }));
      input.value = "sword";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      send.click();
      expect(view.search).toHaveBeenCalledOnce();
      fail();
      await vi.waitFor(() => expect(dialog.textContent).toContain("已保留原图和选区"));
      expect(canvas.width).toBe(128);
      expect(send.disabled).toBe(false);
      send.click();
      expect(view.search).toHaveBeenCalledTimes(2);
      expect(view.search.mock.calls[1]?.[0]).toMatchObject({query: ""});
    } finally { view.remove(); }
  });

  it("blocks retry of the old file while reading a dropped replacement and clears the picker name", async () => {
    const view = await setup();
    try {
      const { dialog, send } = view.open();
      const picker = dialog.querySelector<HTMLInputElement>('input[type="file"]')!;
      Object.defineProperty(picker, "value", { writable: true, value: "A.png" });
      view.decode.mockResolvedValueOnce(image(128)).mockReturnValueOnce(new Promise(() => {}));
      view.search.mockRejectedValueOnce(new Error());
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      expect(picker.value).toBe("");
      send.click();
      const retry = await vi.waitFor(() => {
        const button = dialog.querySelector<HTMLButtonElement>("[role=status] button");
        expect(button).not.toBeNull();
        return button!;
      });
      retry.focus();
      drop(dialog);
      expect(document.activeElement).toBe(picker);
      retry.click();
      expect(view.search).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

  it.each([
    { dataset_id: "eldenring" },
    { dataset_id: "eldenring", build_id: "  " },
    { dataset_id: "eldenring", build_id: 1 },
    { dataset_id: "convergence", build_id: "base" },
    { build_id: "base" },
  ])("rejects an unverified empty crop response %j before saving it", async fields => {
    const view = await setup();
    try {
      view.decode.mockResolvedValue(image(128));
      view.search.mockResolvedValueOnce({ ...fields, cards: [] })
        .mockResolvedValueOnce({ dataset_id: "eldenring", build_id: "base", cards: [] });
      const { dialog, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      dialog.querySelector<HTMLButtonElement>(".icon-crop-saved button")!.click();
      send.click();
      await vi.waitFor(() => expect(dialog.querySelector('[aria-busy="true"]')).toBeNull());
      expect(dialog.textContent).toContain("图标检索暂不可用");
      expect(dialog.textContent).not.toContain("没有找到足够相似");
      const saved = dialog.querySelector(".icon-crop-saved [aria-pressed]")!;
      expect(saved.textContent).toContain("未查");
      dialog.querySelector<HTMLButtonElement>("[role=status] button")!.click();
      await vi.waitFor(() => expect(saved.textContent).toContain("已查 · 无匹配"));
      expect(view.search.mock.calls[1]![0]).toEqual(view.search.mock.calls[0]![0]);
      expect(view.decode).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

  it("keeps the verified image fallback when an empty text refinement lacks its edition", async () => {
    const view = await setup();
    try {
      view.decode.mockResolvedValue(image(128));
      view.search.mockResolvedValueOnce({ dataset_id: "eldenring", build_id: "base", cards: [{
        match: "strong", thumbnail: "/media/entry-images/thumb/1.webp",
        entries: [{ id: "er:weapon:100", type: "weapon", name: "旧剑" }],
      }] }).mockResolvedValueOnce({ dataset_id: "eldenring", cards: [] });
      const { dialog, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      send.click();
      await vi.waitFor(() => expect(dialog.querySelector(".visual-card")).not.toBeNull());
      const input = dialog.querySelector<HTMLInputElement>(".icon-query input")!;
      input.value = "blade";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      await vi.waitFor(() => expect(dialog.querySelector('[aria-busy="true"]')).toBeNull());
      expect(dialog.textContent).toContain("图标检索暂不可用");
      expect(dialog.textContent).not.toContain("没有同时匹配");
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
      expect(dialog.querySelector(".visual-card")?.textContent).toContain("旧剑");
      expect(view.search).toHaveBeenCalledTimes(2);
    } finally { view.remove(); }
  });

  it.each(["pending", "changed"])("clears %s filters without resending, then accepts explicit confirmation", async mode => {
    const view = await setup();
    try {
      view.decode.mockResolvedValue(image(128));
      if (mode === "changed") for (const build_id of ["v1", "v2"]) {
        view.search.mockResolvedValueOnce({ dataset_id: "eldenring", build_id, cards: [] });
      }
      const { dialog, send } = view.open();
      const input = dialog.querySelector<HTMLInputElement>(".icon-query input")!;
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      send.click();
      await Promise.resolve();
      input.value = "blade";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      await Promise.resolve();
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
      expect(view.search.mock.calls[1]?.[1]?.aborted).toBe(true);
      expect(input.value).toBe("");
      expect(view.search).toHaveBeenCalledTimes(2);
      send.click();
      expect(view.search).toHaveBeenCalledTimes(3);
      expect(view.search.mock.calls[2]?.[0]).toEqual(view.search.mock.calls[0]?.[0]);
    } finally { view.remove(); }
  });

  it.each([true, false])("ignores a late response to previous filters (success = %s)", async success => {
    const view = await setup();
    const page = new AbortController();
    let scope = "one", finish!: () => void;
    const trigger = iconSearchButton(view.api.iconSearch.bind(view.api), "eldenring", () => ({ scope }),
      false, page.signal, { api: view.api });
    document.body.append(trigger);
    try {
      view.decode.mockResolvedValue(image(128));
      view.search.mockReturnValueOnce(new Promise((resolve, reject) => {
        finish = () => success ? resolve({ dataset_id: "eldenring", build_id: "old", cards: [] }) : reject(new Error());
      }));
      trigger.click();
      const dialog = trigger.nextElementSibling as HTMLDialogElement;
      const send = dialog.querySelector<HTMLButtonElement>(".icon-editor > button")!;
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      send.click();
      scope = "two";
      finish();
      await vi.waitFor(() => expect(dialog.querySelector('[aria-busy="true"]')).toBeNull());
      expect(dialog.textContent).not.toMatch(/重试|没有找到足够相似/);
      expect(dialog.querySelector<HTMLElement>(".icon-query")?.hidden).toBe(true);
      expect(view.search).toHaveBeenCalledOnce();
    } finally { page.abort(); trigger.remove(); view.remove(); }
  });

  it("never submits a crop to a changed client even without page disposal", async () => {
    const view = await setup();
    try {
      view.decode.mockResolvedValue(image(128));
      const { dialog, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      view.api.setDataset("convergence");
      send.click();
      expect(view.search).not.toHaveBeenCalled();
      expect(dialog.isConnected).toBe(false);
    } finally { view.remove(); }
  });

  it.each([true, false])("discards a late reply after client mutation (success = %s)", async ok => {
    const view = await setup();
    try {
      view.decode.mockResolvedValue(image(128));
      let settle!: () => void;
      view.search.mockReturnValueOnce(new Promise((resolve, reject) => {
        settle = () => ok ? resolve({ dataset_id: "eldenring", cards: [] }) : reject(new Error());
      }));
      const { dialog, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      send.click();
      view.api.setDataset("convergence");
      settle();
      await vi.waitFor(() => expect(dialog.isConnected).toBe(false));
      expect(view.search).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

  it("shows the result area on confirmation without pulling the reader back on a late failure", async () => {
    const view = await setup();
    try {
      let fail!: () => void;
      view.search.mockReturnValueOnce(new Promise((_, reject) => { fail = () => reject(new Error()); }));
      view.decode.mockResolvedValue(image(128));
      const { dialog, send } = view.open();
      const panel = dialog.querySelector<HTMLElement>(".icon-query")!;
      const scroll = panel.scrollIntoView = vi.fn();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      expect(scroll).not.toHaveBeenCalled();
      send.click();
      expect(document.activeElement).toBe(panel);
      expect(scroll).toHaveBeenCalledWith({ block: "start", behavior: "instant" });
      const input = panel.querySelector("input")!;
      input.focus();
      dialog.scrollTop = 120;
      fail();
      await vi.waitFor(() => expect(dialog.textContent).toContain("图标检索暂不可用"));
      expect(scroll).toHaveBeenCalledOnce();
      expect(document.activeElement).toBe(input);
      expect(dialog.scrollTop).toBe(120);
      input.value = "剑";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      expect(document.activeElement).toBe(input);
      expect(scroll).toHaveBeenCalledOnce();
    } finally { view.remove(); }
  });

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

  it("keeps the crop anchored during a drag and repeated odd-pixel resizes", async () => {
    const view = await setup();
    try {
      const bitmap = image(512);
      view.decode.mockResolvedValue(bitmap);
      const { dialog, canvas, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      const preview = dialog.querySelector<HTMLCanvasElement>(".icon-preview")!;
      expect(preview.hidden).toBe(true);
      canvas.getBoundingClientRect = () => new DOMRect(0, 0, 512, 512);
      canvas.setPointerCapture = vi.fn();
      canvas.hasPointerCapture = () => true;
      canvas.onpointerdown!({ button: 0, clientX: 240, clientY: 240 } as PointerEvent);
      canvas.onpointermove!({ clientX: 245, clientY: 245 } as PointerEvent);
      expect(send.disabled).toBe(true);
      canvas.getBoundingClientRect = () => new DOMRect(0, 32, 512, 512);
      canvas.onpointermove!({ clientX: 340, clientY: 340 } as PointerEvent);
      canvas.onpointerup!({} as PointerEvent);
      for (let i = 0; i < 12; i++) {
        for (const key of ["-", "+"]) canvas.dispatchEvent(new KeyboardEvent("keydown", { key }));
      }
      expect(preview.hidden).toBe(false);
      expect(view.drawImage).toHaveBeenLastCalledWith(bitmap, 240, 240, 100, 100, 0, 0, 224, 224);
      expect(view.search).not.toHaveBeenCalled();
      send.click();
      expect(view.drawImage).toHaveBeenNthCalledWith(view.drawImage.mock.calls.length - 1,
        bitmap, 240, 240, 100, 100, 0, 0, 100, 100);
      dialog.dispatchEvent(new Event("cancel"));
      expect(preview.width).toBe(0);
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
      expect(view.drawImage).toHaveBeenNthCalledWith(view.drawImage.mock.calls.length - 1,
        bitmap, 114, 26, 973, 973, 0, 0, 973, 973);
      canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp" }));
      expect(view.search.mock.calls[0]?.[1]?.aborted).toBe(true);
      send.click();
      expect(view.drawImage).toHaveBeenNthCalledWith(view.drawImage.mock.calls.length - 1,
        bitmap, 114, 0, 973, 973, 0, 0, 973, 973);
      restore!.click();
      expect(restore!.disabled).toBe(true);
      send.click();
      expect(view.drawImage).toHaveBeenNthCalledWith(view.drawImage.mock.calls.length - 1,
        bitmap, 88, 0, 1024, 1024, 0, 0, 1024, 1024);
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
      expect(view.drawImage).toHaveBeenNthCalledWith(view.drawImage.mock.calls.length - 1,
        first, 0, 0, 200, 200, 0, 0, 200, 200);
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

  it("revisits a picked shared entry, its text filter and original matches without sending another crop", async () => {
    const view = await setup();
    try {
      view.decode.mockResolvedValue(image(128));
      const first = { id: "er:weapon:31", type: "weapon", name: "短剑" };
      const second = { ...first, id: "er:weapon:32", name: "长剑" };
      const data = (...entries: typeof first[]) => ({ dataset_id: "eldenring", build_id: "one", cards: [
        { match: "strong", thumbnail: "/media/entry-images/thumb/2.webp", entries },
      ] });
      view.search.mockResolvedValueOnce(data(first)).mockResolvedValueOnce(data(first, second))
        .mockResolvedValueOnce({ dataset_id: "eldenring", build_id: "one", cards: [] });
      const { dialog, canvas, send } = view.open();
      const input = dialog.querySelector<HTMLInputElement>(".icon-query input")!;
      const keep = dialog.querySelector<HTMLButtonElement>(".icon-crop-saved button")!;
      const next = dialog.querySelector<HTMLButtonElement>(".icon-crop-review button")!;
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      keep.click();
      canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "-" }));
      keep.click();
      const saved = dialog.querySelectorAll<HTMLButtonElement>(".icon-crop-saved [aria-pressed]");
      const firstSlot = saved[0]!, secondSlot = saved[1]!;
      secondSlot.click();
      send.click();
      await vi.waitFor(() => expect(secondSlot.textContent).toContain("已查"));
      expect(secondSlot.textContent).not.toContain("选定");
      input.value = "剑";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      await vi.waitFor(() => expect(secondSlot.textContent).toContain("同图多项"));
      const pick = (id = second.id) => dialog.querySelector<HTMLButtonElement>(
        '.visual-shared a.visual-entry[href="' + entryHash(id) + '"] + .icon-crop-pick',
      )!;
      expect(dialog.querySelectorAll(".visual-shared .icon-crop-pick")).toHaveLength(2);
      expect(pick().getAttribute("aria-pressed")).toBe("false");
      pick().click();
      expect(pick(first.id).getAttribute("aria-pressed")).toBe("false");
      expect(secondSlot.getAttribute("aria-label")).toContain("长剑");
      expect(secondSlot.textContent).toContain("已选定");
      dialog.querySelector<HTMLButtonElement>(".icon-query .icon-crop-review button:last-child")!.click();
      expect(document.activeElement).toBe(secondSlot);
      secondSlot.click();
      expect(document.activeElement).toBe(dialog.querySelector(".icon-query"));
      expect(firstSlot.textContent).toContain("未查");
      next.click();
      expect(document.activeElement).toBe(canvas);
      expect(firstSlot.getAttribute("aria-pressed")).toBe("true");
      expect(input.value).toBe("");
      expect(dialog.querySelector(".visual-grid")).toBeNull();
      expect(view.search).toHaveBeenCalledTimes(2);
      send.click();
      await vi.waitFor(() => expect(firstSlot.textContent).toContain("无匹配"));
      expect(next.disabled).toBe(true);
      const samples = () => view.drawImage.mock.calls.filter(args => args.length === 5 && args[3] === 224).length;
      const before = samples();
      secondSlot.click();
      expect(input.value).toBe("剑");
      expect(pick(first.id).getAttribute("aria-pressed")).toBe("false");
      expect(pick().getAttribute("aria-pressed")).toBe("true");
      expect(pick().closest("details")?.open).toBe(true);
      pick().click();
      expect(secondSlot.textContent).toContain("同图多项");
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
      expect(dialog.querySelectorAll(".visual-entry")).toHaveLength(1);
      expect(dialog.querySelector(".visual-entry")?.textContent).toContain("短剑");
      expect(samples()).toBe(before);
      expect(view.search).toHaveBeenCalledTimes(3);
      expect(JSON.stringify([localStorage, sessionStorage])).not.toContain("er:weapon:32");
    } finally { view.remove(); }
  });

  it("keeps a hand-adjusted pick for review, without saving or sending unconfirmed neighbours", async () => {
    const view = await setup();
    try {
      view.decode.mockResolvedValue(image(120));
      view.search.mockResolvedValueOnce({ dataset_id: "eldenring", build_id: "base", cards: [{
        match: "possible", thumbnail: "/media/entry-images/thumb/2.webp",
        entries: [{ id: "er:weapon:4", name: "手动框", type: "weapon" }],
      }] });
      const { dialog, canvas, send } = view.open();
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      const adjust = () => canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "-" }));
      adjust();
      send.click();
      const slots = dialog.querySelector<HTMLElement>(".icon-crop-saved")!;
      const pick = () => dialog.querySelector<HTMLButtonElement>(".icon-crop-pick")!;
      await vi.waitFor(() => expect(pick()).toBeTruthy());
      expect(slots.querySelector("canvas")).toBeNull();
      pick().click();
      expect(document.activeElement).not.toBe(canvas);
      expect(slots.querySelectorAll("canvas")).toHaveLength(1);
      adjust();
      expect(pick()).toBeNull();
      slots.querySelector<HTMLButtonElement>("[aria-pressed]")!.click();
      expect(pick().getAttribute("aria-pressed")).toBe("true");
      expect(dialog.querySelector("output")?.value).toBe("114 × 114");
      expect(view.search).toHaveBeenCalledOnce();
      const saved = slots.querySelector("canvas")!;
      for (let n = 1; n < 4; n++) {
        adjust();
        slots.querySelector("button")!.click();
      }
      adjust();
      view.search.mockResolvedValueOnce({ dataset_id: "eldenring", build_id: "base", cards: [{
        match: "possible", thumbnail: "/media/entry-images/thumb/3.webp",
        entries: [{ id: "er:weapon:8", name: "临时框", type: "weapon" }],
      }] });
      send.click();
      await vi.waitFor(() => expect(pick()).toBeTruthy());
      pick().click();
      expect(dialog.textContent).toContain("已保留四个手动选区");
      expect(pick().getAttribute("aria-pressed")).toBe("false");
      expect(slots.querySelectorAll("canvas")).toHaveLength(4);
      expect(saved.isConnected).toBe(true);
      expect(view.search).toHaveBeenCalledTimes(2);
    } finally { view.remove(); }
  });

  it("counts only successful crops in the current build and ignores aborted or replaced ones", async () => {
    const view = await setup();
    try {
      view.decode.mockResolvedValueOnce(image(128)).mockResolvedValueOnce(image(128));
      let finish!: () => void;
      const empty = (build_id: string) => ({ dataset_id: "eldenring", build_id, cards: [] });
      view.search.mockReturnValueOnce(new Promise(resolve => { finish = () => resolve(empty("late")); }))
        .mockResolvedValueOnce(empty("one")).mockRejectedValueOnce(new Error())
        .mockResolvedValueOnce(empty("two"));
      const { dialog, canvas, send } = view.open();
      const keep = dialog.querySelector<HTMLButtonElement>(".icon-crop-saved button")!;
      drop(dialog);
      await vi.waitFor(() => expect(send.disabled).toBe(false));
      keep.click();
      send.click();
      expect(dialog.querySelector(".icon-crop-saved [aria-pressed]")?.textContent).toContain("匹配中");
      canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "-" }));
      keep.click();
      send.click();
      const [a, b] = dialog.querySelectorAll<HTMLButtonElement>(".icon-crop-saved [aria-pressed]");
      await vi.waitFor(() => expect(b!.textContent).toContain("无匹配"));
      finish();
      await Promise.resolve();
      expect(a!.textContent).toContain("未查");
      expect(b!.textContent).toContain("已查");
      a!.click();
      send.click();
      await vi.waitFor(() => expect(dialog.textContent).toContain("图标检索暂不可用"));
      expect(a!.textContent).toContain("未查");
      send.click();
      await vi.waitFor(() => expect(a!.textContent).toContain("已查"));
      expect(b!.textContent).toContain("未查");
      b!.click();
      expect(dialog.querySelector<HTMLElement>(".icon-query")?.hidden).toBe(true);
      drop(dialog);
      await vi.waitFor(() => expect(a!.isConnected).toBe(false));
      keep.click();
      expect(dialog.querySelector(".icon-crop-saved [aria-pressed]")?.textContent).toContain("未查");
      expect(view.search).toHaveBeenCalledTimes(4);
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
      view.search.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ dataset_id: "eldenring", build_id: "base", cards: [] });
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
