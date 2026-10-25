import { describe, expect, it, vi } from "vitest";
import { entryPicture, entryThumbnail } from "./entry-image";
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
