import { describe, expect, it, vi } from "vitest";
import { entryPicture, entryThumbnail, hydrateEntryThumbnails } from "./entry-image";
import type { EntryImage } from "../api/types";
import { renderCatalogResults } from "../search/catalog";
import { mountEntryDetailPage } from "../entry-detail/page";
import { fixtureEntryDetail } from "../api/fixtures";
import type { ApiClient } from "../api/client";

const image: EntryImage = {
  thumbnail: { url: "/media/entry-images/ei-1234567890abcdef/thumb/10000.webp", width: 160, height: 160 },
  detail: { url: "/media/entry-images/ei-1234567890abcdef/detail/10000.webp", width: 1024, height: 1024 },
};

describe("entry images", () => {
  it("keeps unavailable icons out of the page and rejects externally hosted images", () => {
    for (const url of ["", "//example.org/thumbnail.png", "https://example.org/cover.webp", "data:image/png,abc"]) {
      expect(entryThumbnail({ ...image, thumbnail: { ...image.thumbnail, url } }, "缺图")).toBeNull();
      expect(entryPicture({ ...image, detail: { ...image.detail, url } }, "缺图")).toBeNull();
    }
    expect(entryPicture({ ...image, detail: { ...image.detail, width: 0 } }, "缺图")).toBeNull();
  });

  it("requires native media paths in an independent guide without disrupting verified base mappings", () => {
    expect(entryThumbnail(image, "同名", "default", "reforged-guide")).toBeNull();
    expect(entryPicture(image, "同名", "onimusha-guide")).toBeNull();
    expect(entryThumbnail(image, "映射", "default", "the-hollow-throne")).not.toBeNull();
    const local = { ...image, thumbnail: { ...image.thumbnail, url: "/datasets/reforged-guide" + image.thumbnail.url } };
    expect(entryThumbnail(local, "本库", "default", "reforged-guide")).not.toBeNull();
  });

  it("does not borrow a same-name icon from another explicitly scoped dataset", () => {
    const other: EntryImage = {
      thumbnail: { ...image.thumbnail, url: "/datasets/other" + image.thumbnail.url },
      detail: { ...image.detail, url: "/datasets/other" + image.detail.url },
    };
    expect(entryPicture(other, "同名", "current")).toBeNull();
    expect(entryThumbnail(other, "同名", "compact", "current")).toBeNull();
    expect(entryThumbnail(other, "同名", "compact", "other")?.querySelector("img")?.getAttribute("src")).toBe(other.thumbnail.url);
  });

  it("ignores mismatched related-entry summaries even if their names match", async () => {
    const host = document.createElement("a");
    document.body.append(host);
    const lookup = vi.fn().mockResolvedValue(new Map([["one", { entity_id: "two", name_zh: "剑", image }]]));
    hydrateEntryThumbnails([{ entityId: "one", label: "剑", host }], { entrySummaries: lookup }, undefined, "p5-active");
    await Promise.resolve();
    expect(lookup).toHaveBeenCalledWith(["one"], undefined, "p5-active");
    expect(host.querySelector("img")).toBeNull();
    host.remove();
  });

  it("steps through an item's own icon variants with arrow keys and restores focus", () => {
    const figure = entryPicture({ ...image, alternatives: [
      { ...image, label: "男式外观" },
      { ...image, label: "女式外观", detail: { ...image.detail, url: image.detail.url.replace("10000", "10001") } },
    ] }, "防具")!;
    document.body.append(figure);
    const dialog = figure.querySelector("dialog")!;
    dialog.showModal = () => { dialog.open = true; };
    const zoom = figure.querySelector<HTMLButtonElement>(".entry-picture__zoom")!;
    zoom.click();
    expect(document.activeElement).toBe(dialog.querySelector("button"));
    dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    expect(dialog.querySelector("img")?.getAttribute("src")).toContain("10001.webp");
    expect(figure.querySelector(".entry-picture__variants [aria-pressed=true]")?.textContent).toBe("女式外观");
    dialog.querySelector<HTMLButtonElement>(".entry-image-dialog__switcher button")!.click();
    expect(dialog.querySelector("img")?.getAttribute("src")).toContain("10000.webp");
    expect(dialog.querySelector("[role=status]")?.textContent).toBe("男式外观");
    dialog.open = false;
    dialog.dispatchEvent(new Event("close"));
    expect(document.activeElement).toBe(zoom);
    expect(dialog.querySelector("img")).toBeNull();
    figure.remove();
  });

  it("ignores a queued close after reopening and retries the currently selected appearance in both views", () => {
    const figure = entryPicture({ ...image, alternatives: [
      { ...image, label: "男式外观" },
      { ...image, label: "女式外观", detail: { ...image.detail, url: image.detail.url.replace("10000", "10001") } },
    ] }, "防具")!;
    document.body.append(figure);
    const dialog = figure.querySelector("dialog")!;
    dialog.showModal = () => { dialog.open = true; };
    const zoom = figure.querySelector<HTMLButtonElement>(".entry-picture__zoom")!;
    const icon = zoom.querySelector("img")!;
    zoom.click();
    dialog.open = false;
    zoom.click();
    dialog.dispatchEvent(new Event("close"));
    expect(document.activeElement).toBe(dialog.querySelector("button"));
    const before = dialog.querySelector("img")!;
    dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    before.dispatchEvent(new Event("error"));
    expect(dialog.querySelector("img")?.src).toContain("10001.webp");
    icon.dispatchEvent(new Event("error"));
    dialog.querySelector("img")!.dispatchEvent(new Event("error"));
    expect(zoom.disabled).toBe(true);
    const retry = dialog.querySelector<HTMLButtonElement>(".entry-image-dialog__display button")!;
    expect(retry.textContent).toBe("重试");
    retry.click();
    expect(zoom.disabled).toBe(false);
    expect(icon.hidden).toBe(false);
    expect(dialog.querySelector("img")?.src).toBe(icon.src);
    expect(icon.src).toContain("10001.webp");
    expect(document.activeElement).toBe(dialog.querySelector("button"));
    icon.dispatchEvent(new Event("error"));
    dialog.open = false;
    dialog.dispatchEvent(new Event("close"));
    expect(document.activeElement).toBe(figure.querySelector('[aria-pressed="true"]'));
    figure.remove();
  });

  it("loads only the thumbnail in lists and keeps the text link after failure", () => {
    const host = document.createElement("div");
    renderCatalogResults(host, { total: 1, offset: 0, limit: 30, facets: {},
      items: [{ id: "er:weapon:1", name: "测试武器", type: "weapon", dlc: 0, image }] }, vi.fn());
    const img = host.querySelector("img")!;
    expect(img.getAttribute("src")).toBe(image.thumbnail.url);
    expect(img.loading).toBe("lazy");
    expect(img.width).toBe(160);
    expect(host.querySelectorAll("img")).toHaveLength(1);
    img.dispatchEvent(new Event("error"));
    expect(img.hidden).toBe(true);
    expect(host.querySelector("a")!.textContent).toBe("测试武器");
    expect(entryThumbnail(null, "缺图")).toBeNull();
  });

  it("uses high resolution on the detail page, opens on demand and preserves variants", async () => {
    const figure = entryPicture({ ...image, alternatives: [
      { ...image, label: "男式外观" },
      { label: "女式外观", thumbnail: image.thumbnail, detail: { ...image.detail, url: image.detail.url.replace("10000", "10001") } },
    ] }, "测试防具")!;
    document.body.append(figure);
    const img = figure.querySelector("img")!;
    expect(img.width).toBe(1024);
    expect(img.getAttribute("src")).toBe(image.detail.url);
    const dialog = figure.querySelector("dialog")!;
    dialog.showModal = vi.fn(); dialog.close = vi.fn();
    const choices = figure.querySelectorAll<HTMLButtonElement>(".entry-picture__variants button");
    choices[1]!.click();
    expect(img.getAttribute("src")).toContain("10001.webp");
    figure.querySelector<HTMLButtonElement>(".entry-picture__zoom")!.click();
    expect(dialog.showModal).toHaveBeenCalled();
    expect(dialog.querySelector("img")!.getAttribute("src")).toContain("10001.webp");
    dialog.querySelector<HTMLButtonElement>("button")!.click();
    expect(dialog.close).toHaveBeenCalled();
    img.dispatchEvent(new Event("error"));
    expect(figure.textContent).toContain("图片暂时无法加载");
    figure.remove();

    const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword")!;
    const host = document.createElement("main");
    const dispose = mountEntryDetailPage(host, { api: { entryDetail: vi.fn().mockResolvedValue({ ...detail, image }) } as unknown as ApiClient,
      entityId: detail.entry.entity_id, query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => "" });
    await vi.waitFor(() => expect(host.querySelector(".entry-heading img")).not.toBeNull());
    expect(host.querySelector(".entry-heading img")!.getAttribute("src")).toBe(image.detail.url);
    expect(host.querySelector("h1")!.textContent).toBe(detail.entry.name_zh);
    dispose();
  });
});
