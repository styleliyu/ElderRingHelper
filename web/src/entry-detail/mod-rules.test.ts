import { expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { loadModMechanics } from "../mod-mechanics";
import { mountModRules } from "./mod-rules";

function library(guide: boolean) {
  const owner = guide ? "erte-guide" : "convergence";
  const book: DatasetChoice = { id: owner, label: "资料", available: true, version: "v1" };
  const release = { game: "eldenring", dataset: owner, release: "v1" };
  book.release = release;
  const names = ["防御", "精准防御", "连击防御", "回避防御"];
  const rows = names.map((name, i) => ({
    id: "er:mechanic:" + (guide ? owner : "conv") + "-" + (i + 1), name, type: "mechanic", mod_diff: "added",
  }));
  const subcategory = guide ? "mod_guide" : "combat";
  const summaries = rows.map(row => ({
    entity_id: row.id, entity_type: row.type, subcategory, name_zh: row.name,
    mod_item: guide ? { source_version: { label_zh: "适用版本", value_zh: "v1" } } : null,
  }));
  const entries = summaries.map((entry): EntryDetailResponse => ({
    schema_version: "entry-detail-v1", status: "found", profile: "local-full", build_id: "build",
    entry: { ...entry, availability: "available" },
    sections: guide ? [{ kind: "overview", availability: "available" }] : [{
      kind: "mechanic", availability: "available", context: { game_version: "v1", context: "shared" },
      source_refs: [{}], data: {
        dataset_id: owner, mode: "standard", evidence_level: "game_text", summary: "格挡说明", applies_to: ["盾牌"],
      },
    }],
    mod_item: guide ? { summary_zh: "防御说明", facts: [{ label_zh: "适用版本", value_zh: "v1" }] } : null,
  } as unknown as EntryDetailResponse));
  const catalog = vi.fn(async () => ({ items: rows, build_id: "build", total: rows.length, offset: 0 }));
  const entrySummaries = vi.fn(async () => new Map(summaries.map(s => [s.entity_id, s])));
  const entryDetail = vi.fn(async (id: string, _query: URLSearchParams, _signal: AbortSignal) =>
    entries.find(item => item.entry.entity_id === id));
  const api = { datasetId: owner, catalog, entrySummaries, entryDetail } as unknown as ApiClient;
  const content = document.createElement("article");
  content.dataset.dataset = owner;
  content.innerHTML = '<div class="detail-sections"><div class="guide-profile" data-section-kind="'
    + (guide ? "overview" : "mechanic") + '"></div></div>';
  const controller = new AbortController();
  const options = { api, book, content, detail: entries[0]!, signal: controller.signal };
  return { options, controller, entryDetail, entries };
}

async function openRules(options: ReturnType<typeof library>["options"]) {
  await mountModRules(options);
  const panel = options.content.querySelector<HTMLDetailsElement>("details.mod-rules")!;
  expect(panel.open).toBe(false);
  expect(options.api.entryDetail).not.toHaveBeenCalled();
  panel.open = true;
  await vi.waitFor(() => expect(panel.querySelectorAll("a")).toHaveLength(2));
}

it.each([true, false])("reads only the verified note section for related articles and home, guide=%s", async guide => {
  const { options, controller, entryDetail } = library(guide);
  const { content, book, signal, api } = options;
  await openRules(options);
  const links = [...content.querySelectorAll(".mod-rules a")].map(link => link.textContent);
  expect(links).toEqual(["精准防御", "连击防御"]);
  expect(entryDetail).toHaveBeenCalledTimes(3);
  const home = document.createElement("section");
  await loadModMechanics(home, api, book, signal);
  expect(entryDetail.mock.calls.length).toBeGreaterThan(3);
  expect(home.textContent).toContain(guide ? "防御说明" : "格挡说明");
  for (const [, query, token] of entryDetail.mock.calls) {
    expect(query.toString()).toBe(guide ? "include=overview" : "include=mechanic");
    expect(token).toBe(signal);
  }
  controller.abort();
});

it.each(["name", "build", "owner", "release", "withdrawn"])("does not offer a changed recommendation (%s)", async fault => {
  const { options, controller, entries } = library(true);
  const target = entries[1]!;
  if (fault === "name") target.entry.name_zh = "同编号不同机制";
  if (fault === "build") target.build_id = "old";
  if (fault === "owner") Object.assign(target, { dataset_id: "convergence" });
  if (fault === "release") target.mod_item!.facts[0]!.value_zh = "v2";
  if (fault === "withdrawn") target.entry.availability = "partial";
  await openRules(options);
  expect([...options.content.querySelectorAll(".mod-rules a")].map(link => link.textContent))
    .toEqual(["连击防御", "回避防御"]);
  controller.abort();
});
