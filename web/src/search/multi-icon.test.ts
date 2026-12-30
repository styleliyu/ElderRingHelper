import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClientError, type ApiClient } from "../api/client";
import type { DatasetChoice } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { multiIconButton, type MultiIconOptions } from "./multi-icon";
import { parseSearchState } from "./state";
import type { VisualResponse } from "./visual";

const crop = vi.hoisted(() => ({
  realControls: false,
  opened: vi.fn(),
  released: vi.fn(),
  reset: () => {},
  token: "confirmed-crop",
}));

vi.mock("./icon-dialog", async importOriginal => {
  const original = await importOriginal<typeof import("./icon-dialog")>();
  return {
    ...original,
    mountCropControls(...args: Parameters<typeof original.mountCropControls>) {
      if (crop.realControls) return original.mountCropControls(...args);
      const [dialog, submit, reset] = args;
      crop.opened();
      crop.reset = reset;
      const canvas = document.createElement("canvas");
      const send = document.createElement("button");
      send.type = "button";
      send.onclick = () => submit(crop.token);
      dialog.append(canvas, send);
      return crop.released;
    },
  };
});

const base: DatasetChoice = { id: "eldenring", available: true, label: "原版", capabilities: { icon_search: true } };
const mod: DatasetChoice = { id: "echo-guide", available: true, label: "回响", label_en: "Echo", version: "2.1",
  capabilities: { icon_search: true } };
const unsupported: DatasetChoice = { id: "no-upload", available: true, label: "摘录", capabilities: { visual_search: true } };
const offline: DatasetChoice = { ...base, id: "offline", label: "离线库", available: false };

function response(id: string, n = 1): VisualResponse {
  const prefix = id.endsWith("-guide") ? `er:weapon:${id}-` : "er:weapon:";
  return {
    dataset_id: id, build_id: "test", cards: Array.from({ length: n }, (_, i) => ({
      thumbnail: `/datasets/${id}/media/entry-images/asset/thumb/${i}.webp`,
      match: "strong", entries: [
        { id: prefix + i, name: "青剑", type: "weapon" },
        { id: prefix + "other-" + i, name: "短剑", type: "weapon" },
      ],
    })),
  };
}

function client(datasetId: string) {
  return {
    datasetId, iconSearch: vi.fn(async (_body: Record<string, unknown>, _signal: AbortSignal) => response(datasetId)),
  };
}

const pages: AbortController[] = [];
function open(query = "", choices = [base, mod, unsupported, offline], catalogue = choices) {
  const page = new AbortController();
  pages.push(page);
  const root = document.createElement("div");
  root.className = "multi-search";
  document.body.append(root);
  const ids = choices.map(choice => choice.id);
  const vanilla = client(base.id), other = client(mod.id);
  const suggestions = vi.fn(async () => ({ items: [], unavailable: [] }));
  const forDataset = vi.fn((id: string) => {
    if (id === vanilla.datasetId) return vanilla;
    if (id === other.datasetId) return other;
    throw new Error();
  });
  const options: MultiIconOptions = {
    api: { forDataset, suggestions } as unknown as ApiClient, choices, iconChoices: () => catalogue,
    entryHref: (owner, entityId) => selectionHref(owner, ids, entryHash(entityId)),
    resultActions: owner => id => {
      const button = document.createElement("button");
      button.className = "save";
      button.dataset.owner = owner;
      button.dataset.item = id;
      return button;
    },
  };
  const trigger = multiIconButton(options, () => parseSearchState(new URLSearchParams(query)), page.signal);
  root.append(trigger);
  trigger.click();
  const dialog = () => root.querySelector<HTMLDialogElement>(".multi-icon-dialog")!;
  const send = () => dialog().querySelector<HTMLButtonElement>(".multi-icon-crop button")!.click();
  const section = (id: string) => root.querySelector<HTMLElement>(`.multi-icon-group[data-dataset-id="${id}"]`)!;
  const checkbox = (id: string) => root.querySelector<HTMLInputElement>(`.multi-icon-choice input[value="${id}"]`)!;
  const ready = () => vi.waitFor(() => expect(dialog()).not.toBeNull(), { timeout: 10000, interval: 10 });
  return { trigger, page, dialog, section, checkbox, vanilla, other, forDataset, suggestions, send, ready };
}

const tick = () => new Promise(resolve => setTimeout(resolve, 0));

async function savedCrops() {
  crop.realControls = true;
  const pixels = vi.fn(() => ({ data: new Uint8ClampedArray(224 * 224 * 4) }));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: vi.fn(), fillRect: vi.fn(), strokeRect: vi.fn(), getImageData: pixels,
  } as unknown as CanvasRenderingContext2D);
  vi.stubGlobal("createImageBitmap", vi.fn(async () => ({ width: 180, height: 120, close: vi.fn() })));
  const view = open("type=weapon", [base, mod]);
  await view.ready();
  const dialog = view.dialog();
  const input = dialog.querySelector<HTMLInputElement>("input[type=file]")!;
  const file = { type: "image/png", size: 30, slice: () => ({
    arrayBuffer: async () => Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10).buffer,
  }) };
  Object.defineProperty(input, "files", { value: [file] });
  input.dispatchEvent(new Event("change"));
  const canvas = dialog.querySelector("canvas")!;
  const keep = dialog.querySelector<HTMLButtonElement>(".icon-crop-saved button")!;
  await vi.waitFor(() => expect(canvas.hidden).toBe(false));
  keep.click();
  canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
  keep.click();
  const slots = dialog.querySelectorAll<HTMLButtonElement>(".icon-crop-saved button[aria-pressed]");
  expect(slots).toHaveLength(2);
  slots[0]!.click();
  return { ...view, a: slots[0]!, b: slots[1]!, pixels, next: dialog.querySelector<HTMLButtonElement>(".icon-crop-review button")! };
}

// Load the lazy view once, outside the time measured for crop interactions.
beforeAll(async () => { await import("./multi-icon-dialog"); });

beforeEach(() => {
  vi.clearAllMocks();
  crop.realControls = false;
  crop.token = "confirmed-crop";
});
afterEach(() => {
  for (const page of pages.splice(0)) page.abort();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("multi-dataset image search", () => {
  it("lets an empty image search expose inherited filters without automatically resending a crop", async () => {
    const { dialog, send, vanilla, other } = await savedCrops();
    const scope = dialog().querySelector<HTMLDetailsElement>(".icon-libraries")!;
    const summary = scope.querySelector("summary")!;
    const initial = summary.textContent;
    const apply = scope.querySelector<HTMLInputElement>(".multi-icon-apply input")!;
    vanilla.iconSearch.mockResolvedValueOnce(response(base.id, 0));
    other.iconSearch.mockResolvedValueOnce(response(mod.id, 0));
    send();
    await tick();
    expect(dialog().querySelector(".multi-icon-matches[data-empty]")).not.toBeNull();
    expect(summary.textContent).toContain("调整筛选");
    expect(summary.textContent).toContain("原版");
    expect(scope.open).toBe(false);
    summary.click();
    apply.click();
    expect(summary.textContent).toBe(initial);
    expect(dialog().hasAttribute("data-review")).toBe(false);
    for (const client of [vanilla, other]) expect(client.iconSearch).toHaveBeenCalledOnce();
    send();
    await tick();
    expect(dialog().querySelector(".multi-icon-matches[data-empty]")).toBeNull();
    expect(dialog().querySelectorAll(".visual-grid")).toHaveLength(2);
    for (const client of [vanilla, other]) expect(client.iconSearch).toHaveBeenCalledTimes(2);
  });

  it("distinguishes an empty refinement from failed libraries and keeps the query available to clear", async () => {
    const { dialog, send, vanilla, other, section } = await savedCrops();
    send();
    await tick();
    const root = dialog();
    const results = root.querySelector<HTMLElement>(".multi-icon-matches")!;
    const field = results.querySelector<HTMLInputElement>(".icon-refine input")!;
    const fold = results.querySelector<HTMLDetailsElement>(".icon-refine")!;
    const summary = fold.querySelector("summary")!;
    fold.open = true;
    vanilla.iconSearch.mockResolvedValueOnce(response(base.id, 0));
    other.iconSearch.mockRejectedValueOnce(new Error()).mockResolvedValueOnce(response(mod.id, 0));
    field.value = "肉片";
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await tick();
    expect(results.dataset.empty).toBeUndefined();
    expect(section(mod.id).dataset.status).toBe("failed");
    section(mod.id).querySelector<HTMLButtonElement>(".multi-icon-cards button")!.click();
    await tick();
    expect(results.dataset.empty).toBe("text");
    expect(results.querySelector(".multi-icon-progress")?.textContent).toContain("没有同时匹配");
    expect(document.activeElement).toBe(results.querySelector(".multi-icon-progress"));
    expect(summary.textContent).not.toContain("肉片");
    summary.click();
    await vi.waitFor(() => expect(summary.textContent).toContain("肉片"));
    summary.click();
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await tick();
    expect(field.value).toBe("");
    expect(results.dataset.empty).toBeUndefined();
    expect(results.querySelectorAll(".visual-grid")).toHaveLength(2);
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(2);
    expect(other.iconSearch).toHaveBeenCalledTimes(3);
  });

  it("keeps the picked row visible and reopens its saved thumbnail on return", async () => {
    const { dialog, a, send, section, vanilla, other } = await savedCrops();
    const toggle = dialog().querySelector<HTMLButtonElement>(".icon-multiple")!;
    toggle.click();
    send();
    expect(document.activeElement).toBe(dialog().querySelector(".multi-icon-progress"));
    await tick();
    expect(document.activeElement).toBe(dialog().querySelector(".icon-query"));
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    const pick = section(base.id).querySelector<HTMLButtonElement>(".icon-crop-pick")!;
    const reveal = pick.scrollIntoView = vi.fn();
    pick.click();
    expect(reveal).toHaveBeenCalledWith({ block: "nearest" });
    dialog().querySelector<HTMLButtonElement>(".icon-crop-review > span button")!.click();
    expect(dialog().hasAttribute("data-review")).toBe(false);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(a.closest("[hidden]")).toBeNull();
    expect(document.activeElement).toBe(a);
    expect(vanilla.iconSearch).toHaveBeenCalledOnce();
    expect(other.iconSearch).toHaveBeenCalledOnce();
  });

  it("returns focus after selecting all and requires confirmation when clearing a pending refinement", async () => {
    const { dialog, checkbox, send, vanilla, other } = await savedCrops();
    const scope = dialog().querySelector<HTMLDetailsElement>(".icon-libraries")!;
    scope.open = true;
    checkbox(base.id).click();
    checkbox(mod.id).click();
    expect(dialog().querySelector<HTMLFieldSetElement>(".multi-icon-crop")!.disabled).toBe(true);
    const all = scope.querySelector<HTMLButtonElement>(".multi-icon-sources > button")!;
    all.focus();
    all.click();
    expect(document.activeElement).toBe(scope.querySelector("summary"));
    expect(scope.querySelector("summary")?.textContent).toMatch(/^搜图库 · /);
    expect(scope.querySelector("summary")?.textContent).not.toMatch(/\d+ 库可选/);
    for (const client of [vanilla, other]) {
      expect(client.iconSearch).not.toHaveBeenCalled();
      client.iconSearch.mockReturnValueOnce(new Promise(() => {}));
    }
    send();
    const refine = dialog().querySelector<HTMLDetailsElement>(".icon-refine")!;
    refine.open = true;
    const input = refine.querySelector("input")!;
    input.value = "blade";
    input.dispatchEvent(new Event("input"));
    refine.querySelector("button")!.click();
    expect(document.activeElement).toBe(refine.querySelector("summary"));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    for (const client of [vanilla, other]) {
      expect(client.iconSearch).toHaveBeenCalledTimes(2);
      expect(client.iconSearch.mock.calls.every(call => call[1].aborted)).toBe(true);
    }
    dialog().querySelector<HTMLButtonElement>(".icon-confirm")!.click();
    await tick();
    expect(dialog().querySelector(".icon-confirm")).toBeNull();
    for (const client of [vanilla, other]) {
      expect(client.iconSearch).toHaveBeenCalledTimes(3);
      expect(client.iconSearch.mock.calls[2]![0].query).toBe("");
    }
  });

  it("offers the other image libraries locally and only searches them after confirmation", async () => {
    const scope = [base];
    const { ready, checkbox, send, dialog, vanilla, other, section } = open("", scope, [base, mod, unsupported, offline]);
    await ready();
    expect(checkbox(base.id).checked).toBe(true);
    expect(checkbox(mod.id).checked).toBe(false);
    expect(checkbox(unsupported.id).disabled).toBe(true);
    send();
    await tick();
    expect(vanilla.iconSearch).toHaveBeenCalledOnce();
    expect(other.iconSearch).not.toHaveBeenCalled();
    dialog().querySelector<HTMLButtonElement>(".multi-icon-sources > button")!.click();
    expect(checkbox(mod.id).checked).toBe(true);
    expect(other.iconSearch).not.toHaveBeenCalled();
    expect(checkbox(unsupported.id).checked).toBe(false);
    send();
    await tick();
    expect(vanilla.iconSearch).toHaveBeenCalledOnce();
    expect(other.iconSearch).toHaveBeenCalledOnce();
    const link = section(mod.id).querySelector<HTMLAnchorElement>("a.result-link")!;
    expect(new URL(link.href).searchParams.get("dataset")).toBe(mod.id);
    expect(scope).toEqual([base]);
  });

  it("restores only searched datasets, including an explicit pick, and leaves newly checked ones unsent", async () => {
    setLocale("en", false);
    const { a, b, dialog, checkbox, send, section, vanilla, other, next, pixels } = await savedCrops();
    checkbox(mod.id).click();
    expect(a.textContent).toContain("Unchecked");
    send();
    await tick();
    expect(a.textContent).toContain("Shared icon");
    section(base.id).querySelector<HTMLButtonElement>(".visual-shared .icon-crop-pick")!.click();
    expect(a.textContent).toContain("Picked");
    checkbox(mod.id).click();
    expect(a.textContent).toContain("1/2 searched");
    next.click();
    expect(b.getAttribute("aria-pressed")).toBe("true");
    expect(other.iconSearch).not.toHaveBeenCalled();
    other.iconSearch.mockRejectedValueOnce(new Error());
    send();
    await tick();
    expect(b.textContent).toContain("1/2 searched");
    const retry = section(mod.id).querySelector<HTMLButtonElement>(".multi-icon-cards button")!;
    a.click();
    retry.click();
    expect(section(mod.id).hidden).toBe(true);
    expect(section(base.id).querySelector('.visual-shared .icon-crop-pick[aria-pressed="true"]')).not.toBeNull();
    expect(pixels).toHaveBeenCalledTimes(2);
    expect(other.iconSearch).toHaveBeenCalledOnce();
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(2);
    const text = dialog().querySelector<HTMLInputElement>(".icon-query input")!;
    text.value = "sword";
    text.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await tick();
    expect(vanilla.iconSearch.mock.calls[2]?.[0]).toMatchObject({ query: "sword", types: ["weapon"] });
    expect(other.iconSearch).toHaveBeenCalledOnce();
    send();
    await tick();
    expect(other.iconSearch.mock.calls[1]?.[0]).toMatchObject({ query: "sword", types: ["weapon"] });
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(3);
    expect(dialog().querySelector(".icon-crop-review")?.textContent).toContain("1/2 crops searched");
    checkbox(base.id).click();
    checkbox(base.id).click();
    b.click();
    expect(b.textContent).toContain("Unchecked");
    a.click();
    expect(section(base.id).hidden).toBe(true);
    expect(section(mod.id).hidden).toBe(false);
    expect(a.textContent).toContain("1/2 searched");
    expect(text.value).toBe("sword");
    dialog().querySelector<HTMLInputElement>(".multi-icon-apply input")!.click();
    expect(a.textContent).toContain("Unchecked");
    expect(dialog().querySelector(".visual-entry")).toBeNull();
    expect(other.iconSearch).toHaveBeenCalledTimes(2);
  });

  it("invalidates a changed library across crops without losing its peer or exposing a foreign shared item", async () => {
    const { a, b, dialog, vanilla, other, section, send, pixels } = await savedCrops();
    const shared = response(mod.id, 5);
    shared.cards[0]!.entries[1] = { id: "er:weapon:wrong-guide-key", name: "越界对象", type: "weapon" };
    other.iconSearch.mockResolvedValueOnce(shared).mockResolvedValueOnce({ ...response(mod.id), build_id: "new" });
    send();
    await tick();
    const peer = section(mod.id);
    expect(peer.textContent).not.toContain("越界对象");
    expect(peer.querySelectorAll(".icon-crop-pick")).toHaveLength(9);
    peer.querySelector<HTMLButtonElement>(".multi-icon-more")!.click();
    const last = peer.querySelector<HTMLButtonElement>("article:last-child .visual-shared .icon-crop-pick")!;
    last.click();
    expect(a.getAttribute("aria-label")).toContain("回响");
    b.click();
    a.click();
    expect(peer.querySelector("article:last-child .visual-shared")?.hasAttribute("open")).toBe(true);
    expect(peer.querySelector(".multi-icon-expanded")).not.toBeNull();
    expect(peer.querySelectorAll('.icon-crop-pick[aria-pressed="true"]')).toHaveLength(1);
    expect(pixels).toHaveBeenCalledOnce();
    b.click();
    send();
    await tick();
    expect(a.textContent).toContain("1/2");
    expect(a.getAttribute("aria-label")).not.toContain("回响");
    expect(b.textContent).toContain("已查");
    a.click();
    expect(section(base.id).querySelector(".visual-entry")).not.toBeNull();
    expect(peer.hidden).toBe(true);
    expect(dialog().querySelector('.icon-crop-pick[aria-pressed="true"]')).toBeNull();
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(2);
    expect(other.iconSearch).toHaveBeenCalledTimes(2);
    expect(pixels).toHaveBeenCalledTimes(2);
  });

  it("blocks old retries, added libraries and filters until the latest real crop has decoded", async () => {
    crop.realControls = true;
    const drawImage = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage, fillRect: vi.fn(), strokeRect: vi.fn(),
      getImageData: () => ({ data: new Uint8ClampedArray(224 * 224 * 4) }),
    } as unknown as CanvasRenderingContext2D);
    const image = { width: 96, height: 96, close: vi.fn() };
    let finish!: () => void;
    const decode = vi.fn().mockResolvedValueOnce(image).mockReturnValueOnce(new Promise(done => {
      finish = () => done({ ...image, width: 160, close: vi.fn() });
    }));
    vi.stubGlobal("createImageBitmap", decode);
    const { dialog, ready, checkbox, send, section, vanilla, other } = open();
    await ready();
    const paste = () => {
      const event = new Event("paste", { cancelable: true });
      const file = { type: "image/png", size: 128, slice: () => ({
        arrayBuffer: async () => Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10).buffer,
      }) };
      Object.defineProperty(event, "clipboardData", { value: { files: [file] } });
      dialog().dispatchEvent(event);
    };
    const action = dialog().querySelector<HTMLButtonElement>("canvas+button")!;
    const input = dialog().querySelector<HTMLInputElement>(".icon-query input")!;
    checkbox(mod.id).click();
    paste();
    await vi.waitFor(() => expect(action.disabled).toBe(false));
    vanilla.iconSearch.mockRejectedValueOnce(new Error());
    send();
    await tick();
    const retry = section(base.id).querySelector<HTMLButtonElement>(".multi-icon-cards button")!;
    paste();
    checkbox(mod.id).click();
    expect(action.disabled).toBe(true);
    retry.click();
    input.value = "blade";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    send();
    expect(vanilla.iconSearch).toHaveBeenCalledOnce();
    expect(other.iconSearch).not.toHaveBeenCalled();
    finish();
    await vi.waitFor(() => expect(image.close).toHaveBeenCalledOnce());
    send();
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(2);
    expect(other.iconSearch).toHaveBeenCalledOnce();
    expect(other.iconSearch.mock.calls[0]?.[0]).toMatchObject({ query: "" });
  });

  it("cancels a filter on Escape without a cached crop and waits for an explicit resubmission", async () => {
    const { dialog, ready, send, vanilla, other } = open();
    await ready();
    vanilla.iconSearch.mockReturnValueOnce(new Promise(() => {}));
    other.iconSearch.mockReturnValueOnce(new Promise(() => {}));
    send();
    const input = dialog().querySelector<HTMLInputElement>(".icon-query input")!;
    input.value = "new";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(dialog().querySelector<HTMLElement>(".icon-query")!.hidden).toBe(false);
    expect(document.activeElement).toBe(input);
    for (const api of [vanilla, other]) {
      expect(api.iconSearch.mock.calls[1]?.[1].aborted).toBe(true);
      expect(api.iconSearch).toHaveBeenCalledTimes(2);
    }
    send();
    for (const api of [vanilla, other]) {
      expect(api.iconSearch).toHaveBeenCalledTimes(3);
      expect(api.iconSearch.mock.calls[2]?.[0]).toEqual(api.iconSearch.mock.calls[0]?.[0]);
    }
  });

  it("keeps uncached searches editable without including a newly checked dataset", async () => {
    const { dialog, ready, checkbox, send, vanilla, other } = open();
    await ready();
    checkbox(mod.id).click();
    vanilla.iconSearch.mockReturnValueOnce(new Promise(() => {}));
    send();
    checkbox(mod.id).click();
    const input = dialog().querySelector<HTMLInputElement>(".icon-query input")!;
    const apply = (term: string) => {
      input.value = term;
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    };
    apply("old");
    input.value = "";
    input.dispatchEvent(new Event("input"));
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(2);
    apply("new");
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(3);
    expect(vanilla.iconSearch.mock.calls[2]?.[0]).toMatchObject({ query: "new", rgb: crop.token });
    expect(other.iconSearch).not.toHaveBeenCalled();
    send();
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(3);
    expect(other.iconSearch.mock.calls[0]?.[0]).toMatchObject({ query: "new", rgb: crop.token });
  });

  it("keeps the shared file picker and drop handler inside the dialog, rejecting invalid input before any request", async () => {
    crop.realControls = true;
    const { dialog, ready, forDataset } = open();
    await ready();
    const input = dialog().querySelector<HTMLInputElement>(".multi-icon-crop input[type=file]")!;
    expect(input.accept).toBe("image/png,image/jpeg,image/webp");
    const invalid = new File(["plain text"], "notes.txt", { type: "text/plain" });
    const drop = new Event("drop", { cancelable: true });
    Object.defineProperty(drop, "dataTransfer", { value: { files: [invalid] } });
    dialog().dispatchEvent(drop);
    expect(drop.defaultPrevented).toBe(true);
    expect(dialog().querySelector(".multi-icon-crop [role=status]")?.textContent).toContain("无法读取图片");
    expect(dialog().querySelector<HTMLButtonElement>(".multi-icon-crop button")?.disabled).toBe(true);
    expect(forDataset).not.toHaveBeenCalled();
  });

  it("loads the cropper once, waits for confirmation, and never sends pixels to unavailable datasets", async () => {
    const { dialog, checkbox, trigger, ready, send, vanilla, other, forDataset } = open("q=sword&illustrated=1");
    trigger.click();
    await ready();
    expect(crop.opened).toHaveBeenCalledOnce();
    expect(dialog().querySelector(".multi-icon-privacy")?.textContent).toContain("原图留在本机");
    expect(dialog().querySelector(".multi-icon-skipped summary")?.textContent).toBe("不参与本次搜图的资料库");
    expect(dialog().querySelectorAll(".multi-icon-excluded input:disabled")).toHaveLength(2);
    expect(dialog().querySelector(".multi-icon-excluded")?.textContent).toContain("未启用以图搜图");
    expect(dialog().querySelector(".multi-icon-excluded")?.textContent).toContain("资料库不可用");
    expect(checkbox(unsupported.id).disabled).toBe(true);
    expect(checkbox(offline.id).disabled).toBe(true);
    expect(checkbox(mod.id).checked).toBe(true);
    expect(forDataset).not.toHaveBeenCalled();
    const progress = dialog().querySelector<HTMLElement>(".multi-icon-progress")!;
    const scroll = progress.scrollIntoView = vi.fn();
    send();
    expect(document.activeElement).toBe(progress);
    expect(scroll).toHaveBeenCalledWith({ block: "start", behavior: "instant" });
    checkbox(mod.id).focus();
    await tick();
    expect(scroll).toHaveBeenCalledOnce();
    expect(document.activeElement).toBe(checkbox(mod.id));
    expect(forDataset.mock.calls.map(call => call[0])).toEqual([base.id, mod.id]);
    for (const api of [vanilla, other]) {
      expect(api.iconSearch).toHaveBeenCalledOnce();
      expect(api.iconSearch.mock.calls[0]![0]).toMatchObject({
        query: "", rgb: crop.token, offset: 0, limit: 12, illustrated: true, strict_scope: false,
      });
    }
    expect(location.href).not.toContain(crop.token);
    expect(dialog().textContent).not.toContain(crop.token);
  });

  it("refines only confirmed libraries and retains filters, with independent retries and cancellation", async () => {
    setLocale("en", false);
    const { dialog, checkbox, section, vanilla, other, ready, send } = open("q=sword&mode=name&illustrated=1");
    await ready();
    const input = dialog().querySelector<HTMLInputElement>(".icon-query input")!;
    const clear = dialog().querySelector<HTMLButtonElement>(".icon-query .button--quiet")!;
    expect(input.placeholder).toContain("alias");
    checkbox(mod.id).click();
    send();
    await tick();
    expect(input.value).toBe("");
    expect(vanilla.iconSearch.mock.calls[0]?.[0]).toMatchObject({ query: "", illustrated: true });
    checkbox(mod.id).click();
    const one = response(base.id);
    one.cards[0]!.entries.shift();
    vanilla.iconSearch.mockResolvedValueOnce(one);
    input.value = "  刺击  ";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await tick();
    expect(vanilla.iconSearch.mock.calls[1]?.[0]).toEqual({ ...vanilla.iconSearch.mock.calls[0]?.[0], query: "刺击" });
    expect(other.iconSearch).not.toHaveBeenCalled();
    expect(section(base.id).querySelectorAll(".visual-entry")).toHaveLength(1);
    expect(section(base.id).textContent).not.toContain("青剑");
    expect(section(base.id).querySelector(".save")?.getAttribute("data-item")).toBe("er:weapon:other-0");
    other.iconSearch.mockRejectedValueOnce(new Error()).mockResolvedValueOnce(response(mod.id, 0));
    send();
    await tick();
    expect(other.iconSearch.mock.calls[0]?.[0]).toMatchObject({ query: "刺击", rgb: crop.token, illustrated: true });
    section(mod.id).querySelector<HTMLButtonElement>(".multi-icon-cards button")!.click();
    await tick();
    expect(other.iconSearch.mock.calls[1]?.[0]).toEqual(other.iconSearch.mock.calls[0]?.[0]);
    expect(section(mod.id).textContent).toContain("No entries match both");
    let late!: (response: VisualResponse) => void;
    vanilla.iconSearch.mockImplementationOnce(() => new Promise(done => { late = done; }));
    input.value = "blue sword";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    clear.click();
    late(one);
    await tick();
    expect(vanilla.iconSearch.mock.calls[2]?.[1].aborted).toBe(true);
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(3);
    expect(input.value).toBe("");
    expect(section(base.id).querySelectorAll(".visual-entry")).toHaveLength(2);
    // A library added mid-filter has no unfiltered cache. Only a new confirmation may send it pixels.
    expect(other.iconSearch).toHaveBeenCalledTimes(3);
    send();
    await tick();
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(3);
    expect(other.iconSearch.mock.calls[3]?.[0]).toMatchObject({ query: "", rgb: crop.token });
    expect(section(mod.id).querySelectorAll(".visual-entry")).toHaveLength(2);
    input.value = "frost";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    dialog().querySelector<HTMLInputElement>(".multi-icon-apply input")!.click();
    expect(vanilla.iconSearch.mock.calls[3]?.[1].aborted).toBe(true);
    expect(input.value).toBe("");
    expect(dialog().querySelector<HTMLElement>(".icon-query")!.hidden).toBe(true);
    send();
    expect(vanilla.iconSearch.mock.calls[4]?.[0]).not.toHaveProperty("illustrated");
    expect(vanilla.iconSearch.mock.calls[4]?.[0].query).toBe("");
  });

  it("renders each response independently and keeps entry links, shared icons and actions with their dataset", async () => {
    const { vanilla, other, section, send, ready } = open();
    let resolve!: (data: VisualResponse) => void;
    vanilla.iconSearch.mockImplementationOnce(() => new Promise(done => { resolve = done; }));
    other.iconSearch.mockResolvedValueOnce(response(mod.id, 5));
    await ready();
    send();
    await tick();
    expect(section(base.id).dataset.status).toBe("pending");
    expect(section(mod.id).dataset.status).toBe("ready");
    const links = [...section(mod.id).querySelectorAll<HTMLAnchorElement>("a.result-link")];
    expect(links).toHaveLength(10);
    for (const link of links) {
      const url = new URL(link.href);
      expect(url.searchParams.get("datasets")).toBe("eldenring,echo-guide,no-upload,offline");
      expect(url.searchParams.get("dataset")).toBe(mod.id);
      expect(link.dataset.datasetId).toBe(mod.id);
    }
    expect(section(mod.id).querySelector<HTMLButtonElement>(".save")?.dataset.owner).toBe(mod.id);
    const more = section(mod.id).querySelector<HTMLButtonElement>(".multi-icon-more")!;
    expect(more.textContent).toBe("查看更多相似图标");
    more.focus();
    more.click();
    expect(more.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement?.closest("article")).toBe(section(mod.id).querySelector("article:nth-child(5)"));
    resolve(response(base.id));
    await tick();
    expect(section(base.id).querySelector(".result-link")?.id).not.toBe(links[0]!.id);
    expect(section(mod.id).querySelector(".result-link")).toBe(links[0]);
  });

  it("keeps a peer image action in place when the first library finishes during a tap", async () => {
    const { vanilla, section, dialog, send, ready } = open();
    let finish!: (data: VisualResponse) => void;
    vanilla.iconSearch.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    await ready();
    send();
    await tick();
    const baseStatus = () => section(base.id).dataset.status;
    const held = section(mod.id).querySelector<HTMLButtonElement>(".save")!;
    const touch = (type: string) => held.dispatchEvent(new PointerEvent(type, {
      pointerId: 1, isPrimary: true, pointerType: "touch", bubbles: true,
    }));
    const activate = vi.fn();
    held.onclick = activate;
    held.focus();
    const position = vi.spyOn(held, "getBoundingClientRect").mockImplementation(() =>
      new DOMRect(0, baseStatus() === "pending" ? 200 : 450, 80, 44));
    dialog().scrollTop = 20;
    touch("pointerdown");
    finish(response(base.id));
    await tick();
    expect(baseStatus()).toBe("pending");
    touch("pointerup");
    expect(baseStatus()).toBe("pending");
    held.click();
    await tick();
    expect(baseStatus()).toBe("ready");
    expect(activate).toHaveBeenCalledOnce();
    expect(document.activeElement).toBe(held);
    expect(dialog().scrollTop).toBe(270);
    position.mockRestore();
  });

  it("remembers which libraries were unchecked when an image filter disables their checkboxes", async () => {
    const choices = [base, mod, unsupported].map(book => ({
      ...book, capabilities: { ...book.capabilities, detail: true },
    }));
    const { ready, dialog, checkbox, suggestions } = open("scope=dlc&type=weapon", choices);
    await ready();
    const apply = dialog().querySelector<HTMLInputElement>(".multi-icon-apply input")!;
    const input = dialog().querySelector<HTMLInputElement>(".icon-lookup__line input")!;
    const find = async (ids: string[]) => {
      input.value = "狮子斩";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      await tick();
      expect(suggestions).toHaveBeenLastCalledWith("狮子斩", ids, expect.anything());
    };
    // A library without image support is still available by name.
    expect(checkbox(unsupported.id).disabled).toBe(true);
    await find(choices.map(book => book.id));
    apply.click();
    checkbox(mod.id).click();
    await find([base.id, unsupported.id]);
    apply.click();
    expect(checkbox(mod.id).disabled).toBe(true);
    await find([base.id, unsupported.id]);
    apply.click();
    expect(checkbox(mod.id).checked).toBe(false);
    checkbox(mod.id).click();
    await find(choices.map(book => book.id));
  });

  it("does not broaden a DLC filter until it is explicitly removed, then searches only the checked datasets", async () => {
    setLocale("en", false);
    const { ready, send, dialog, checkbox, vanilla, other } = open("scope=dlc&type=weapon&sort=name_en_asc");
    await ready();
    expect(checkbox(mod.id).disabled).toBe(true);
    expect(dialog().querySelector(".multi-icon-excluded")?.textContent).toContain("DLC");
    send();
    await tick();
    expect(vanilla.iconSearch.mock.calls[0]![0]).toMatchObject({ scope: "dlc", strict_scope: true, types: ["weapon"] });
    expect(vanilla.iconSearch.mock.calls[0]![0]).not.toHaveProperty("sort");
    expect(other.iconSearch).not.toHaveBeenCalled();
    dialog().querySelector<HTMLInputElement>(".multi-icon-apply input")!.click();
    checkbox(base.id).click();
    expect(checkbox(mod.id).disabled).toBe(false);
    expect(other.iconSearch).not.toHaveBeenCalled();
    send();
    await tick();
    expect(other.iconSearch.mock.calls[0]![0]).toMatchObject({ scope: "all", strict_scope: false, types: [] });
    expect(vanilla.iconSearch).toHaveBeenCalledOnce();
    checkbox(base.id).click();
    expect(vanilla.iconSearch).toHaveBeenCalledOnce();
    send();
    await tick();
    expect(vanilla.iconSearch).toHaveBeenCalledTimes(2);
    expect(other.iconSearch).toHaveBeenCalledOnce();
  });

  it("retries only the failed source with the same crop and leaves focus on the retried group", async () => {
    const { section, other, vanilla, send, ready } = open();
    other.iconSearch.mockRejectedValueOnce(new ApiClientError("timeout", "timeout"));
    await ready();
    send();
    await tick();
    const first = section(base.id).querySelector("a");
    expect(section(mod.id).dataset.status).toBe("failed");
    expect(section(mod.id).textContent).toContain("超时");
    section(mod.id).querySelector<HTMLButtonElement>("button")!.click();
    await tick();
    expect(other.iconSearch).toHaveBeenCalledTimes(2);
    expect(other.iconSearch.mock.calls[1]![0]).toEqual(other.iconSearch.mock.calls[0]![0]);
    expect(vanilla.iconSearch).toHaveBeenCalledOnce();
    expect(section(base.id).querySelector("a")).toBe(first);
    expect(section(mod.id).dataset.status).toBe("ready");
    expect(document.activeElement).toBe(section(mod.id).querySelector("h3"));
  });

  it("rejects a mismatched dataset or remote thumbnail and distinguishes no matches from a failure", async () => {
    const { vanilla, other, send, section, ready } = open();
    vanilla.iconSearch.mockResolvedValueOnce(response(mod.id));
    const incorrect = response(mod.id);
    incorrect.cards[0]!.thumbnail = "//elsewhere.invalid/icon";
    other.iconSearch.mockResolvedValueOnce(incorrect).mockResolvedValueOnce(response(mod.id, 0));
    await ready();
    send();
    await tick();
    for (const id of [base.id, mod.id]) {
      expect(section(id).dataset.status).toBe("failed");
      expect(section(id).querySelector("img")).toBeNull();
    }
    section(mod.id).querySelector<HTMLButtonElement>("button")!.click();
    await tick();
    expect(section(mod.id).dataset.status).toBe("ready");
    expect(section(mod.id).textContent).toContain("未找到");
  });

  it("counts only verified cards after filtering out entries from a different guide", async () => {
    const { other, section, send, ready } = open();
    const mixed = response(mod.id, 5);
    mixed.cards[0]!.entries[0]!.id = "er:weapon:other-guide-blade";
    mixed.cards[1]!.entries[1]!.id = "er:weapon:another-guide-sword";
    other.iconSearch.mockResolvedValueOnce(mixed);
    await ready();
    send();
    await tick();
    const owner = section(mod.id);
    expect(owner.dataset.status).toBe("ready");
    expect(owner.querySelector(".multi-icon-status")?.textContent).toBe("4 个图标");
    expect(owner.querySelectorAll(".result-link")).toHaveLength(7);
    expect(owner.querySelector(".multi-icon-more")).toBeNull();
  });

  it("does not present an entirely foreign response as a legitimate zero-hit search", async () => {
    const { other, section, send, ready } = open();
    const unverified = response(mod.id);
    unverified.cards[0]!.entries[0]!.id = "er:weapon:other-guide-sword";
    other.iconSearch.mockResolvedValueOnce(unverified);
    await ready();
    send();
    await tick();
    expect(section(mod.id).dataset.status).toBe("failed");
    expect(section(mod.id).querySelector(".result-link")).toBeNull();
    expect(section(base.id).dataset.status).toBe("ready");
  });

  it("cancels superseded selections and ignores late responses, releasing the cropper on navigation", async () => {
    const { dialog, ready, section, vanilla, other, page, send } = open();
    let resolve!: (response: VisualResponse) => void;
    vanilla.iconSearch.mockImplementationOnce(() => new Promise(done => { resolve = done; }));
    await ready();
    send();
    crop.reset();
    expect(vanilla.iconSearch.mock.calls[0]![1].aborted).toBe(true);
    crop.token = "second-selection";
    send();
    await tick();
    const current = section(base.id).querySelector(".result-link");
    expect(current).not.toBeNull();
    resolve(response(base.id, 0));
    await tick();
    expect(section(base.id).querySelector(".result-link")).toBe(current);
    expect(other.iconSearch.mock.calls.at(-1)![0].rgb).toBe("second-selection");
    page.abort();
    expect(other.iconSearch.mock.calls.at(-1)![1].aborted).toBe(true);
    expect(dialog()).toBeNull();
    expect(crop.released).toHaveBeenCalledOnce();
  });

  it.each(["focus", "input", "escape", "modal", "pagehide"])("yields a pending import to %s", async action => {
    const { trigger, dialog, forDataset, ready } = open();
    expect(trigger.getAttribute("aria-busy")).toBe("true");
    const field = document.createElement("input");
    const modal = document.createElement("dialog");
    document.body.append(field, modal);
    if (action === "focus") field.focus();
    if (action === "input") field.dispatchEvent(new Event("input", { bubbles: true }));
    if (action === "escape") trigger.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    if (action === "modal") modal.open = true;
    if (action === "pagehide") window.dispatchEvent(new Event("pagehide"));
    await vi.dynamicImportSettled();
    expect(dialog()).toBeNull();
    expect(trigger.hasAttribute("aria-busy")).toBe(false);
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(forDataset).not.toHaveBeenCalled();
    if (action === "focus") expect(document.activeElement).toBe(field);
    modal.remove();
    trigger.click();
    await ready();
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
  });

  it("waits for a fresh click when a second press overlaps the import", async () => {
    const { trigger, dialog, ready } = open();
    trigger.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerType: "touch" }));
    await vi.dynamicImportSettled();
    expect(dialog()).toBeNull();
    expect(trigger.hasAttribute("aria-busy")).toBe(false);
    trigger.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, pointerType: "touch" }));
    trigger.click();
    await ready();
    expect(crop.opened).toHaveBeenCalledOnce();
    expect(trigger.hasAttribute("aria-busy")).toBe(false);
  });

  it("lets only the newest press open a shared pending import", async () => {
    const { trigger, ready } = open();
    trigger.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerType: "touch" }));
    expect(trigger.hasAttribute("aria-busy")).toBe(false);
    trigger.click();
    expect(trigger.hasAttribute("aria-busy")).toBe(true);
    await ready();
    expect(crop.opened).toHaveBeenCalledOnce();
    expect(document.querySelectorAll(".multi-icon-dialog")).toHaveLength(1);
  });

  it("dismisses cleanly before imports resolve or after opening, without issuing a request", async () => {
    const first = open();
    first.page.abort();
    await tick();
    expect(first.dialog()).toBeNull();
    const second = open();
    await second.ready();
    second.dialog().dispatchEvent(new Event("cancel", { cancelable: true }));
    expect(second.dialog()).toBeNull();
    expect(second.trigger.getAttribute("aria-expanded")).toBe("false");
    expect(second.forDataset).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(second.trigger);
  });

  it("keeps user-selected crops as RGB even when libraries also support indexed references", async () => {
    const indexed = [base, mod].map(choice => ({
      ...choice, capabilities: { ...choice.capabilities, indexed_icon_sources: [base.id, mod.id] },
    }));
    const { vanilla, other, ready, send, dialog } = open("", indexed);
    await ready();
    expect(dialog().querySelector(".multi-icon-transport")).toBeNull();
    send();
    await tick();
    for (const api of [vanilla, other]) {
      const body = api.iconSearch.mock.calls[0]![0];
      expect(body.rgb).toBe(crop.token);
      expect(body).not.toHaveProperty("reference");
      expect(body).not.toHaveProperty("entity_id");
    }
  });
});
