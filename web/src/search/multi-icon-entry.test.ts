import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, EntryImage, EntrySummaryResponse } from "../api/types";
import { entryPicture } from "../components/entry-image";
import { setLocale } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { iconSearchButton } from "./icon-dialog";
import { multiSimilarIconButton, type MultiIconOptions } from "./multi-icon";
import type { VisualResponse } from "./visual";

const base = "eldenring", overlay = "convergence", guide = "onimusha-guide";
const owners = [guide, base, overlay, "offline"];
const version = "ei-1234567890abcdef";
const pages: AbortController[] = [];
const tick = () => new Promise(resolve => setTimeout(resolve, 0));

function image(owner: string, code = "10001", width = 1024): EntryImage {
  const prefix = owner.endsWith("-guide") ? "/datasets/" + owner : "";
  const path = prefix + "/media/entry-images/" + version;
  return {
    detail: { url: path + "/detail/" + code + ".webp", width, height: 1024 },
    thumbnail: { url: path + "/thumb/" + code + ".webp", width: 160, height: 160 },
  };
}

function identity(owner: string) {
  return owner.endsWith("-guide") ? "er:weapon:" + owner + "-example" : "er:weapon:10001";
}

function fixture(owner = guide) {
  const page = new AbortController();
  pages.push(page);
  const choices: DatasetChoice[] = owners.map(id => ({
    id, label: id === guide ? "鬼武者" : id, available: id !== "offline", version: "V10",
    capabilities: { icon_search: true, similar_icons: true },
  }));
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  detail.entry.entity_id = identity(owner);
  detail.image = image(owner);
  const summary: EntrySummaryResponse = {
    schema_version: "entry-summary-v1", dataset_id: owner, build_id: detail.build_id, missing_ids: [],
    items: [{ entity_id: detail.entry.entity_id, entity_type: "weapon", image: detail.image }],
  };
  const cards = (id: string): VisualResponse => ({
    dataset_id: id, build_id: id === owner ? detail.build_id : "catalog-one", cards: [{
      thumbnail: image(id, "10002").thumbnail.url, match: "strong",
      entries: [{ id: identity(id) + "-2", name: "测试物品", type: "weapon" }],
    }],
  });
  const reply = vi.fn(async (url: string): Promise<unknown> => {
    if (url.endsWith("/summary")) return summary;
    return cards(/^\/datasets\/([^/]+)/.exec(url)?.[1] ?? base);
  });
  const calls: { url: string; body: Record<string, unknown>; signal: AbortSignal }[] = [];
  const api = new ApiClient({ datasetId: owner, fetcher: async (input, init) => {
    const url = String(input);
    calls.push({ url, body: JSON.parse(String(init?.body)), signal: init!.signal! });
    return new Response(JSON.stringify(await reply(url)), { status: 200 });
  } });
  const options: MultiIconOptions = {
    api, choices, resultActions: id => () => {
      const button = document.createElement("button");
      button.dataset.actionOwner = id;
      return button;
    },
    entryHref: (id, entry) => selectionHref(id, owners, entryHash(entry)),
  };
  const drawImage = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage, fillRect: vi.fn(),
    getImageData: () => ({ data: new Uint8ClampedArray(224 * 224 * 4) }),
  } as unknown as CanvasRenderingContext2D);
  const create = () => multiSimilarIconButton(options, detail, page.signal);
  function mount() {
    const figure = entryPicture(detail.image, "测试物品", owner)!;
    const img = figure.querySelector<HTMLImageElement>(".entry-picture__zoom img")!;
    Object.defineProperties(img, {
      complete: { value: true }, naturalWidth: { get: () => img.width }, naturalHeight: { get: () => img.height },
    });
    const trigger = create()!;
    figure.append(trigger);
    document.body.append(figure);
    return { trigger, img, figure };
  }
  const dialog = () => document.querySelector<HTMLDialogElement>(".multi-icon-dialog")!;
  const group = (id: string) => dialog()?.querySelector<HTMLElement>('[data-dataset-id="' + id + '"].multi-icon-group')!;
  return { options, api, detail, summary, calls, reply, cards, drawImage, create, mount, page, dialog, group };
}

afterEach(() => {
  for (const page of pages.splice(0)) page.abort();
  setLocale("zh", false);
  vi.restoreAllMocks();
});

beforeAll(async () => { await import("./multi-icon-dialog"); });

describe("finding similar icons from an open entry", () => {
  it("uses the picture beside the entry tools and never borrows one from another heading", async () => {
    const f = fixture();
    const { trigger, figure } = f.mount();
    const heading = document.createElement("header");
    const other = document.createElement("header");
    heading.className = other.className = "entry-heading";
    const tools = document.createElement("div");
    tools.className = "entry-tools";
    tools.append(trigger);
    heading.append(tools, figure);
    document.body.append(heading, other);

    trigger.click();
    await vi.waitFor(() => expect(f.group(guide)?.dataset.status).toBe("ready"));
    expect(f.calls[1]!.body).toMatchObject({ entity_id: identity(guide) });
    f.dialog().dispatchEvent(new Event("cancel"));
    expect(document.activeElement).toBe(trigger);
    const requests = f.calls.length;
    other.append(figure);
    trigger.click();
    await tick();
    expect(tools.querySelector("[role=alert]")?.textContent).toContain("无法确认当前图标");
    expect(f.calls).toHaveLength(requests);
  });

  it.each([true, false])("uses only the versioned single-library alternate if supported (supported=%s)", async supported => {
    const f = fixture(base);
    f.detail.image!.alternatives = [{ label: "另一款", ...image(base, "10003", 2048) }];
    const { trigger, figure } = f.mount();
    vi.spyOn(f.api, "datasets").mockResolvedValue({ default: base, datasets: [{
      id: base, label: "原版", available: true, capabilities: { indexed_icon_sources: supported ? [base] : [] },
    }] });
    const data = f.cards(base);
    data.build_id = f.detail.build_id;
    data.cards[0]!.entries.unshift({ id: identity(base), type: "weapon", name: "当前物品" });
    const search = vi.spyOn(f.api, "iconSearch").mockResolvedValue(data);
    const single = iconSearchButton(f.api.iconSearch.bind(f.api), base, () => ({ entity_id: identity(base) }),
      true, f.page.signal, { api: f.api, source: f.detail });
    trigger.replaceWith(single);
    figure.querySelector<HTMLButtonElement>(".entry-picture__variants button")!.click();
    single.click();
    if (supported) {
      await vi.waitFor(() => expect(figure.querySelector("dialog .visual-card")).not.toBeNull());
      expect(figure.querySelector("dialog .visual-card")?.textContent).toContain("测试物品");
      expect(figure.querySelector("dialog .visual-card")?.textContent).not.toContain("当前物品");
      expect(search.mock.calls[0]?.[0]).toEqual({ reference: {
        dataset_id: base, build_id: f.detail.build_id, entity_id: identity(base), detail_url: image(base, "10003").detail.url,
      } });
    } else {
      await vi.waitFor(() => expect(figure.textContent).toContain("暂时无法核对此款式"));
      expect(search).not.toHaveBeenCalled();
    }
    expect(f.drawImage).not.toHaveBeenCalled();
  });

  it("verifies only on click and sends the entity ID exclusively to its owner", async () => {
    const f = fixture();
    const { trigger, img } = f.mount();
    expect(f.calls).toHaveLength(0);
    expect(f.drawImage).not.toHaveBeenCalled();
    trigger.click();
    trigger.click();
    await vi.waitFor(() => expect(f.group(guide)?.dataset.status).toBe("ready"), { timeout: 5000 });
    expect(f.calls).toHaveLength(4);
    expect(f.calls[0]).toMatchObject({ url: "/datasets/onimusha-guide/v1/entries/summary",
      body: { entity_ids: [identity(guide)] } });
    expect(f.calls[1]!.body.entity_id).toBe(identity(guide));
    expect(f.calls[1]!.body).not.toHaveProperty("rgb");
    const rgb = f.calls[2]!.body.rgb as string;
    expect(atob(rgb)).toHaveLength(224 * 224 * 3);
    expect(f.calls[3]!.body.rgb).toBe(rgb);
    for (const call of f.calls.slice(2)) expect(call.body).not.toHaveProperty("entity_id");
    expect(f.drawImage).toHaveBeenCalledExactlyOnceWith(img, 0, 0, 224, 224);
    expect(f.dialog().querySelector("input[type=file]")).toBeNull();
    expect(f.dialog().textContent).toContain("外观相似不代表同一物品");
    expect(f.dialog().querySelector(".multi-icon-origin")!.textContent).toContain("鬼武者");
    expect(f.dialog().textContent).not.toContain(guide);
    expect(f.dialog().textContent).not.toContain(rgb);
    expect(f.group(overlay).querySelector("[data-action-owner=convergence]")).not.toBeNull();
    const link = f.group(overlay).querySelector<HTMLAnchorElement>("a.result-link")!;
    const url = new URL(link.href);
    expect(url.searchParams.get("dataset")).toBe(overlay);
    expect(url.searchParams.get("datasets")).toBe(owners.join(","));
    expect(url.hash).toBe(entryHash(identity(overlay) + "-2"));
    f.dialog().querySelector<HTMLButtonElement>(".multi-icon-heading button")!.click();
    expect(f.dialog()).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  it.each(["entity", "reference", "rgb"])("rejects stale %s matches and empty replies only in the source book", async method => {
    for (const empty of [true, false]) {
      const f = fixture();
      const origin = f.options.choices[0]!;
      if (method === "reference") origin.capabilities = { indexed_icon_sources: [guide] };
      if (method === "rgb") origin.capabilities = { icon_search: true };
      const old = f.cards(guide);
      old.build_id = f.detail.build_id + "-old";
      if (empty) old.cards = [];
      f.reply.mockResolvedValueOnce(f.summary).mockResolvedValueOnce(old);
      f.mount().trigger.click();
      await vi.waitFor(() => expect(f.group(overlay)?.dataset.status).toBe("ready"));
      expect(f.group(guide).dataset.status).toBe("failed");
      expect(f.group(guide).querySelector("a")).toBeNull();
      f.group(guide).querySelector<HTMLButtonElement>("button")!.click();
      await vi.waitFor(() => expect(f.group(guide).dataset.status).toBe("ready"));
      expect(f.calls).toHaveLength(5);
      f.page.abort();
    }
  });

  it.each(["capability", "available", "version"])("drops a late result after a changed %s", async flag => {
    const f = fixture();
    const choice = f.options.choices[0]!;
    f.reply.mockResolvedValueOnce(f.summary).mockImplementationOnce(async () => {
      if (flag === "available") choice.available = false;
      if (flag === "capability") choice.capabilities = {};
      if (flag === "version") choice.version = "V11";
      return f.cards(guide);
    });
    f.mount().trigger.click();
    await vi.waitFor(() => expect(f.group(overlay)?.dataset.status).toBe("ready"));
    expect(f.group(guide).dataset.status).toBe("failed");
    expect(f.group(guide).querySelector("a")).toBeNull();
  });

  it("closes the dialog and cancels child reads when a previous parent selection is restored", async () => {
    const f = fixture();
    let complete!: (value: VisualResponse) => void;
    f.reply.mockResolvedValueOnce(f.summary).mockResolvedValueOnce(f.cards(guide))
      .mockImplementationOnce(() => new Promise<VisualResponse>(resolve => { complete = resolve; }));
    const { trigger } = f.mount();
    trigger.click();
    await vi.waitFor(() => expect(f.calls).toHaveLength(4));
    const child = f.calls[2]!;
    f.api.setDataset(guide);
    expect(child.signal.aborted).toBe(false);
    f.api.setDataset(overlay);
    f.api.setDataset(guide);
    complete(f.cards(base));
    await tick();
    expect(child.signal.aborted).toBe(true);
    expect(f.dialog()).toBeNull();
    trigger.click();
    await tick();
    expect(f.calls).toHaveLength(4);
  });

  it("keeps the current entry lookup in sync when its library is unchecked and reselected", async () => {
    const f = fixture(base);
    f.options.choices.find(choice => choice.id === base)!.capabilities!.detail = true;
    const read = vi.spyOn(f.api, "entryDetail").mockResolvedValue(f.detail);
    f.mount().trigger.click();
    await vi.waitFor(() => expect(f.group(base)?.dataset.status).toBe("ready"));
    const dialog = f.dialog();
    const owner = dialog.querySelector<HTMLInputElement>('input[value="eldenring"]')!;
    const action = dialog.querySelector<HTMLButtonElement>(".multi-icon-current .icon-lookup-confirm")!;
    const result = dialog.querySelector<HTMLElement>(".icon-lookup__result")!;
    action.click();
    expect(read.mock.calls[0]?.[0]).toBe(identity(base));
    expect(result.hidden).toBe(false);
    owner.click();
    expect(dialog.querySelector<HTMLInputElement>('input[value="convergence"]')!.checked).toBe(true);
    expect(read.mock.calls[0]?.[2]?.aborted).toBe(true);
    expect(result.hidden).toBe(true);
    expect(action.disabled).toBe(true);
    action.click();
    owner.click();
    expect(action.disabled).toBe(false);
    expect(read).toHaveBeenCalledTimes(1);
    expect(result.hidden).toBe(true);
    action.click();
    expect(read.mock.calls[1]?.[0]).toBe(identity(base));
    expect(result.hidden).toBe(false);
  });

  it("uses the displayed alternate variant and preserves its proportions on the shared media route", async () => {
    setLocale("en", false);
    const f = fixture(overlay);
    f.detail.image!.alternatives = [{ label: "另一款", ...image(overlay, "10003", 2048) }];
    const { trigger, figure, img } = f.mount();
    figure.querySelector<HTMLButtonElement>(".entry-picture__variants button")!.click();
    trigger.click();
    await vi.waitFor(() => expect(f.group(overlay)?.dataset.status).toBe("ready"));
    expect(f.drawImage).toHaveBeenCalledExactlyOnceWith(img, 0, 56, 224, 112);
    expect(f.calls.slice(1).every(call => !!call.body.rgb && !call.body.entity_id)).toBe(true);
    expect(f.dialog().textContent).toContain("Similar icons may represent different items");
    const check = f.dialog().querySelector<HTMLInputElement>('input[value="eldenring"]')!;
    check.click();
    check.click();
    expect(f.calls).toHaveLength(4);
    f.dialog().querySelector<HTMLButtonElement>(".multi-icon-current button")!.click();
    await vi.waitFor(() => expect(f.calls).toHaveLength(5));
    expect(f.calls.at(-1)!.url).toBe("/v1/icon-search");
    expect(f.drawImage).toHaveBeenCalledOnce();
  });

  it("requires a current, versioned pair of resources and its exact guide and entity", () => {
    const f = fixture();
    const url = image(guide).detail.url;
    for (const path of [
      image(base).detail.url, image("other-guide").detail.url, "//other.invalid" + url, location.origin + url,
      url + "?variant=1", url + "#x", url.replace(version, "v1"), url.replace("/detail/", "/thumb/"),
      url.replace("/detail/", "/../detail/"), url.replace("10001.webp", "10001.jpg"),
    ]) {
      f.detail.image = image(guide);
      f.detail.image.detail.url = path;
      f.detail.image.thumbnail.url = path.replace("/detail/", "/thumb/");
      expect(f.create()).toBeNull();
    }
    f.detail.image = image(guide);
    f.detail.image.thumbnail.url = image(guide, "10002").thumbnail.url;
    expect(f.create()).toBeNull();
    f.detail.image = image(guide);
    for (const id of [identity(base), identity("other-guide"), "er:armor:onimusha-guide-test"]) {
      f.detail.entry.entity_id = id;
      expect(f.create()).toBeNull();
    }
    f.detail.entry.entity_id = identity(guide);
    f.options.choices = f.options.choices.filter(choice => choice.id !== guide);
    expect(f.create()).toBeNull();
    expect(f.calls).toHaveLength(0);
  });

  it("blocks a replaced image in the DOM even if the replacement belongs to this guide", async () => {
    const f = fixture();
    const { trigger, img } = f.mount();
    img.src = image(guide, "10009").detail.url;
    trigger.click();
    await tick();
    expect(document.querySelector("[role=alert]")?.textContent).toContain("无法确认当前图标");
    expect(f.calls).toHaveLength(0);
    expect(f.drawImage).not.toHaveBeenCalled();
  });

  it.each(["owner", "build", "entity", "file", "type"])("rejects a conflicting %s in the source summary", async mismatch => {
    const f = fixture();
    if (mismatch === "owner") f.summary.dataset_id = base;
    if (mismatch === "build") f.summary.build_id = "stale";
    if (mismatch === "entity") f.summary.items[0]!.entity_id = identity(base);
    if (mismatch === "file") f.summary.items[0]!.image = image(guide, "10004");
    if (mismatch === "type") f.summary.items[0]!.entity_type = "armor";
    f.mount().trigger.click();
    await vi.waitFor(() => expect(f.dialog()?.querySelector(".multi-icon-current")?.textContent).toContain("无法核对图标"));
    expect(f.calls).toHaveLength(1);
    expect(f.drawImage).not.toHaveBeenCalled();
    if (mismatch === "build") {
      f.summary.build_id = f.detail.build_id;
      const retry = f.dialog().querySelector<HTMLButtonElement>(".multi-icon-current button")!;
      retry.focus();
      retry.click();
      expect(document.activeElement).toBe(f.dialog().querySelector(".multi-icon-current [role=status]"));
      await vi.waitFor(() => expect(f.group(guide)?.dataset.status).toBe("ready"));
      expect(f.calls).toHaveLength(5);
    }
  });

  it("cancels a pending verification and ignores the response after dismissal", async () => {
    const f = fixture();
    let finish!: (value: unknown) => void;
    f.reply.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    const { trigger } = f.mount();
    trigger.click();
    await vi.waitFor(() => expect(f.calls).toHaveLength(1));
    f.dialog().dispatchEvent(new Event("cancel", { cancelable: true }));
    expect(f.calls[0]!.signal.aborted).toBe(true);
    finish(f.summary);
    await tick();
    expect(f.dialog()).toBeNull();
    expect(f.drawImage).not.toHaveBeenCalled();
    expect(f.calls).toHaveLength(1);
  });

  it("does not send pixels after navigating or changing the displayed variant during verification", async () => {
    const f = fixture();
    let finish!: (value: unknown) => void;
    f.reply.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    const { trigger, img } = f.mount();
    trigger.click();
    await vi.waitFor(() => expect(f.calls).toHaveLength(1));
    img.src = image(guide, "10002").detail.url;
    finish(f.summary);
    await tick();
    expect(f.calls).toHaveLength(1);
    expect(f.drawImage).not.toHaveBeenCalled();
    f.page.abort();
    expect(f.dialog()).toBeNull();
  });

  it.each(["thumbnail", "entry"])("rejects a foreign %s and only retries the affected group", async mismatch => {
    const f = fixture(base);
    const mixed = f.cards(guide);
    if (mismatch === "thumbnail") mixed.cards[0]!.thumbnail = image(base).thumbnail.url;
    else mixed.cards[0]!.entries[0]!.id = identity(base);
    f.reply.mockResolvedValueOnce(f.summary).mockResolvedValueOnce(mixed);
    f.mount().trigger.click();
    await vi.waitFor(() => expect(f.group(guide)?.dataset.status).toBe("failed"));
    expect(f.group(guide).querySelector("img")).toBeNull();
    expect(f.group(base).dataset.status).toBe("ready");
    f.group(guide).querySelector<HTMLButtonElement>("button")!.click();
    await vi.waitFor(() => expect(f.group(guide)?.dataset.status).toBe("ready"));
    expect(f.calls).toHaveLength(5);
    expect(f.calls[4]!.body).toEqual(f.calls[1]!.body);
    expect(f.drawImage).toHaveBeenCalledOnce();
  });

  it("uses only the validated reference across compatible indexes, without reading any pixels", async () => {
    const f = fixture();
    for (const choice of f.options.choices) {
      choice.capabilities = choice.id === overlay
        ? { indexed_icon_sources: [overlay], icon_search: true }
        : { indexed_icon_sources: [guide], similar_icons: true };
    }
    const { trigger, img } = f.mount();
    expect(f.calls).toHaveLength(0);
    trigger.click();
    await vi.waitFor(() => expect(f.group(base)?.dataset.status).toBe("ready"));
    expect(f.calls.map(call => call.url)).toEqual([
      "/datasets/onimusha-guide/v1/entries/summary", "/datasets/onimusha-guide/v1/icon-search", "/v1/icon-search",
    ]);
    for (const call of f.calls.slice(1)) {
      expect(call.body.reference).toEqual({
        dataset_id: guide, build_id: f.detail.build_id, entity_id: identity(guide), detail_url: img.getAttribute("src"),
      });
      expect(call.body).not.toHaveProperty("entity_id");
      expect(call.body).not.toHaveProperty("rgb");
    }
    expect(HTMLCanvasElement.prototype.getContext).not.toHaveBeenCalled();
    expect(f.dialog().querySelector(".multi-icon-origin img")?.getAttribute("src")).toBe(img.getAttribute("src"));
    expect(f.group(guide).dataset.method).toBe("reference");
    expect(f.group(base).dataset.method).toBe("reference");
    expect(f.dialog().querySelector(".multi-icon-transport")?.textContent).toContain("不发送图片");
    expect(f.dialog().querySelector(".multi-icon-transport")?.textContent).not.toContain("224");
    expect(f.dialog().querySelector(".multi-icon-skipped")?.textContent).toContain("暂时无法在本库查找这张图标");
    expect(f.dialog().textContent).not.toMatch(/向量|索引|词条 ID|图标路径/);
    expect(f.group(overlay).hidden).toBe(true);
    const query = f.dialog().querySelector<HTMLInputElement>(".icon-query input")!;
    query.value = "  crystal blade  ";
    query.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await vi.waitFor(() => expect(f.group(base).dataset.status).toBe("ready"));
    expect(f.calls).toHaveLength(5);
    for (const index of [3, 4]) {
      expect(f.calls[index]!.body).toEqual({ ...f.calls[index - 2]!.body, query: "crystal blade" });
    }
    expect(HTMLCanvasElement.prototype.getContext).not.toHaveBeenCalled();
    f.dialog().querySelector<HTMLButtonElement>(".icon-query .button--quiet")!.click();
    expect(f.calls).toHaveLength(5);
    expect(query.value).toBe("");
  });

  it("uses the active alternate appearance for every reference, but still recognizes pixels on a legacy peer", async () => {
    setLocale("en", false);
    const f = fixture(overlay);
    const alternate = image(overlay, "10003", 2048);
    f.detail.image!.alternatives = [{ label: "另一款", ...alternate }];
    for (const choice of f.options.choices) {
      if (choice.id !== base) choice.capabilities = { indexed_icon_sources: [overlay] };
    }
    const { trigger, figure } = f.mount();
    figure.querySelector<HTMLButtonElement>(".entry-picture__variants button")!.click();
    trigger.click();
    await vi.waitFor(() => expect(f.group(overlay)?.dataset.status).toBe("ready"));
    for (const call of [f.calls[1]!, f.calls[3]!]) {
      expect(call.body.reference).toEqual({
        dataset_id: overlay, build_id: f.detail.build_id, entity_id: identity(overlay), detail_url: alternate.detail.url,
      });
      expect(call.body).not.toHaveProperty("rgb");
    }
    expect(atob(f.calls[2]!.body.rgb as string)).toHaveLength(224 * 224 * 3);
    expect(f.calls[2]!.body).not.toHaveProperty("reference");
    expect(f.group(base).dataset.method).toBe("rgb");
    expect(f.dialog().textContent).toContain("Similar icon search");
    expect(f.dialog().textContent).toContain("Same icon search sends a small copy");
    expect(f.dialog().textContent).not.toMatch(/Vector similarity|Image recognition|entry ID|icon index/);
    expect(f.drawImage).toHaveBeenCalledOnce();
  });

  it("keeps reference matches when a legacy group cannot read the image", async () => {
    const f = fixture();
    f.options.choices[0]!.capabilities = { indexed_icon_sources: [guide] };
    f.options.choices[1]!.capabilities = { indexed_icon_sources: [guide] };
    f.drawImage.mockImplementationOnce(() => { throw new Error("No canvas"); });
    f.mount().trigger.click();
    await vi.waitFor(() => expect(f.group(base)?.dataset.status).toBe("ready"));
    expect(f.group(overlay).dataset.status).toBe("failed");
    expect(f.calls).toHaveLength(3);
    f.group(overlay).querySelector<HTMLButtonElement>("button")!.click();
    await vi.waitFor(() => expect(f.group(overlay)?.dataset.status).toBe("ready"));
    expect(f.calls).toHaveLength(4);
    expect(f.calls[3]!.body).toHaveProperty("rgb");
  });

  it("never downgrades a rejected reference to an image upload and aborts an outstanding retry", async () => {
    const f = fixture();
    for (const choice of f.options.choices) choice.capabilities = { indexed_icon_sources: [guide], icon_search: true };
    f.reply.mockResolvedValueOnce(f.summary).mockRejectedValueOnce(new Error("Index unavailable"));
    f.mount().trigger.click();
    await vi.waitFor(() => expect(f.group(guide)?.dataset.status).toBe("failed"));
    expect(f.group(base).dataset.status).toBe("ready");
    let finish!: (value: unknown) => void;
    f.reply.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    f.group(guide).querySelector<HTMLButtonElement>("button")!.click();
    expect(f.calls).toHaveLength(5);
    expect(f.calls[4]!.body).toEqual(f.calls[1]!.body);
    expect(f.calls.every(call => !("rgb" in call.body))).toBe(true);
    expect(f.drawImage).not.toHaveBeenCalled();
    f.page.abort();
    expect(f.calls[4]!.signal.aborted).toBe(true);
    finish(f.cards(guide));
    await tick();
    expect(f.dialog()).toBeNull();
  });
});
