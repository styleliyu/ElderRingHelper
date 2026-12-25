import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { EntryDetailResponse, EntryImage, EntrySummaryItem } from "../api/types";
import { entryThumbnail, resolveMediaUrl } from "./entry-image";
import { mountComparison } from "../compare";
import { renderSavedPage, SavedLibrary } from "../saved";

const sampleImage: EntryImage = {
  thumbnail: { url: "/media/entry-images/ei-1234567890abcdef/thumb/10000.webp", width: 160, height: 160 },
  detail: { url: "/media/entry-images/ei-1234567890abcdef/detail/10000.webp", width: 1024, height: 1024 },
};

describe("Batch C: media helper, error frame removal, and summary hydration", () => {
  it("normalizes media paths and removes the empty thumbnail box on load error", () => {
    expect(resolveMediaUrl("/media/entry-images/ei-1234567890abcdef/thumb/10000.webp")).toBe(
      "/media/entry-images/ei-1234567890abcdef/thumb/10000.webp",
    );
    expect(resolveMediaUrl("datasets/the-hollow-throne/media/entry-images/ei-1234567890abcdef/thumb/40005.webp")).toBe(
      "/datasets/the-hollow-throne/media/entry-images/ei-1234567890abcdef/thumb/40005.webp",
    );
    const host = document.createElement("div");
    const frame = entryThumbnail(sampleImage, "长剑", "compact")!;
    host.append(frame);
    expect(host.querySelector(".entry-thumbnail--compact")).not.toBeNull();
    const img = frame.querySelector("img")!;
    img.dispatchEvent(new Event("error"));
    expect(img.hidden).toBe(true);
    expect(host.querySelector(".entry-thumbnail")).toBeNull();
  });

  it("chunks POST /v1/entries/summary requests by 100 under the active dataset prefix", async () => {
    const calls: { url: string; count: number }[] = [];
    const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const parsed = JSON.parse(String(init?.body ?? "{}")) as { entity_ids: string[] };
      calls.push({ url: String(input), count: parsed.entity_ids.length });
      return new Response(
        JSON.stringify({
          schema_version: "entry-summary-v1",
          dataset_id: "the-hollow-throne",
          build_id: "p5-tht",
          items: parsed.entity_ids.slice(0, 1).map((id) => ({
            entity_id: id,
            entity_type: "weapon",
            name_zh: id,
            image: sampleImage,
          })),
          missing_ids: parsed.entity_ids.slice(1),
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      );
    });
    const client = new ApiClient({ datasetId: "the-hollow-throne", fetcher });
    const ids = Array.from({ length: 120 }, (_, i) => `er:weapon:${i}`);
    const map = await client.entrySummaries(ids);
    expect(calls).toEqual([
      { url: "/datasets/the-hollow-throne/v1/entries/summary", count: 100 },
      { url: "/datasets/the-hollow-throne/v1/entries/summary", count: 20 },
    ]);
    expect(map.size).toBe(2);
    expect(map.get("er:weapon:0")?.image?.thumbnail.url).toBe(sampleImage.thumbnail.url);
  });

  it("hydrates thumbnails on saved entries page via batch summaries", async () => {
    window.localStorage.clear();
    const library = new SavedLibrary();
    library.set("eldenring", { kind: "entry", id: "er:weapon:1", label: "长剑", entryType: "weapon" }, true);
    const host = document.createElement("main");
    document.body.append(host);
    const summaries = new Map<string, EntrySummaryItem>([
      ["er:weapon:1", { entity_id: "er:weapon:1", entity_type: "weapon", name_zh: "长剑", image: sampleImage }],
    ]);
    const api = { entrySummaries: vi.fn().mockResolvedValue(summaries) };
    const dispose = renderSavedPage(host, library, "eldenring", undefined, api);
    await vi.waitFor(() => expect(host.querySelector(".saved-item__info .entry-thumbnail img")).not.toBeNull());
    expect(host.querySelector<HTMLImageElement>(".saved-item__info img")!.getAttribute("src")).toBe(
      sampleImage.thumbnail.url,
    );
    dispose();
    host.remove();
  });

  it("renders weapon thumbnails in comparison headings", async () => {
    const makeWeapon = (id: string, name: string) => ({
      schema_version: "entry-detail-v1",
      build_id: "p5-test",
      status: "found",
      image: sampleImage,
      entry: {
        entity_id: id,
        entity_type: "weapon",
        detail_kind: "weapon",
        name_zh: name,
        name_en: name,
      },
      sections: [
        {
          kind: "weapon",
          data: {
            available_upgrade_levels: [0],
            available_affinities: ["standard"],
            stats: [{ context: "pve", game_version: "1.17.1", projection_version: "v1", upgrade_level: 0, affinity: "standard", weight: 5 }],
          },
        },
      ],
    }) as unknown as EntryDetailResponse;
    const host = document.createElement("main");
    document.body.append(host);
    const api = {
      entryDetail: vi.fn(async (id: string) => (id === "er:weapon:1" ? makeWeapon(id, "长剑") : makeWeapon(id, "大剑"))),
    } as unknown as ApiClient;
    const dispose = mountComparison(host, api, ["er:weapon:1", "er:weapon:2"]);
    await vi.waitFor(() => expect(host.querySelectorAll(".comparison-headings .entry-thumbnail img")).toHaveLength(2));
    dispose();
    host.remove();
  });
});
