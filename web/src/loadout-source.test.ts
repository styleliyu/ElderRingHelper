import { expect, it } from "vitest";
import type { DatasetChoice, DetailSection, DetailSourceReference, EntryDetailResponse } from "./api/types";
import { equipmentAvailable, equipmentSection, GAME_BUILD, matchingSources, workshopAvailable } from "./loadout-source";

const source: DetailSourceReference = {
  source_id: "local_regulation", game_version: "1.17.1", kind: "fact", revision: "sha256:" + "c".repeat(64),
};
const section: DetailSection = {
  kind: "weapon", availability: "available", context: { context: "shared" }, source_refs: [source],
};
const detail = {
  schema_version: "entry-detail-v1", profile: "local-full", status: "found", build_id: "b",
  entry: { availability: "available" }, sections: [section],
} as EntryDetailResponse;

it("按原始版本和权限区分工坊记录、可核验装备与其他库", () => {
  const release = { game: "eldenring", dataset: "eldenring", release: "1.17.1" };
  const capabilities = { entry_links: true, weapon_matrix: true, detail: true };
  const book: DatasetChoice = { id: "eldenring", label: "游戏原版", release, capabilities, available: true };
  expect(equipmentAvailable(book)).toBe(true);
  expect(equipmentAvailable({ ...book, release: undefined, version: release.release })).toBe(true);
  expect(workshopAvailable({ ...book, capabilities: { ...capabilities, detail: false } })).toBe(true);
  for (const change of [
    { id: "mod" }, { available: false }, { release: { ...release, release: "1.17.2" } },
    { capabilities: { ...capabilities, entry_links: false } },
    { capabilities: { ...capabilities, weapon_matrix: false } },
  ]) {
    expect(workshopAvailable({ ...book, ...change })).toBe(false);
    expect(equipmentAvailable({ ...book, ...change })).toBe(false);
  }
  for (const change of [
    { scope: "overlay" as const }, { version: "1.17.2" },
    { release: { ...release, game: "mod" } }, { release: { ...release, dataset: "mod" } },
    { capabilities: { ...capabilities, detail: false } },
    { capabilities: { ...capabilities, catalog_names_only: true } },
    { mod_collection: { items: 1, illustrated: 1, with_facts: 1 } },
  ]) expect(equipmentAvailable({ ...book, ...change })).toBe(false);
});

it("同一资料段必须唯一且属于当前原版资料库", () => {
  expect(equipmentSection(detail, "weapon")).toBe(section);
  expect(equipmentSection(detail, "armor")).toBeUndefined();
  expect(equipmentSection({ ...detail, sections: [section, section] }, "weapon")).toBeUndefined();
  expect(equipmentSection({ ...detail, build_id: " " }, "weapon")).toBeUndefined();
  const mod = { ...detail, dataset_id: "other-guide" };
  expect(equipmentSection(mod, "weapon")).toBeUndefined();
  const partial = { ...section, kind: "armor", availability: "partial" as const };
  expect(equipmentSection({ ...detail, sections: [section, partial] }, "armor")).toBe(partial);
});

it("装备数值只采用与字段版本相符的同一份事实记录，重量档案另行核对", () => {
  expect(matchingSources(section, { source_refs: [source] })).toEqual([source]);
  for (const other of [
    { ...source, game_version: GAME_BUILD }, { ...source, kind: "opinion" as const },
    { ...source, source_id: "guide" }, { ...source, revision: null },
    { ...source, revision: "sha256:" + "a".repeat(64) },
  ]) {
    expect(matchingSources(section, { source_refs: [other] })).toEqual([]);
    expect(matchingSources({ ...section, source_refs: [other] }, { source_refs: [source] })).toEqual([]);
  }
  const archives = { source_refs: [{ ...source, game_version: GAME_BUILD }] };
  expect(matchingSources({ ...section, ...archives }, archives)).toEqual([]);
  expect(matchingSources({ ...section, ...archives }, archives, GAME_BUILD)).toEqual(archives.source_refs);
  expect(matchingSources(section, { source_refs: {} as DetailSourceReference[] })).toEqual([]);
});
