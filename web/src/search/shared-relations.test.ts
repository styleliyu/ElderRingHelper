import { expect, it } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { SkillLinkItem } from "../api/types";
import { entryHash } from "../router";
import { sharedRelations } from "./shared-relations";

const owner = "eldenring", build = "detail-1";
const picks = Array.from({ length: 7 }, (_, i) => ({
  id: "er:skill:" + (i + 1), type: "skill", name: "同名战技", owner, build, revision: "1.16",
}));

function detail(item: typeof picks[number]) {
  const value = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  value.build_id = build;
  Object.assign(value.entry, { entity_id: item.id, entity_type: item.type, name_zh: item.name });
  return value;
}

function setup(change?: (row: SkillLinkItem, index: number, controller: AbortController) => void,
  changedBuild = false, more = false) {
  const calls: string[] = [];
  const controller = new AbortController();
  const api = new ApiClient({ fetcher: async (input, init) => {
    expect(init?.mode).toBe("same-origin");
    const path = decodeURIComponent(new URL(String(input), location.origin).pathname);
    calls.push(path);
    const reply = (value: unknown) => new Response(JSON.stringify(value));
    if (path === "/v1/datasets") return reply({ default: owner, datasets: [{
      id: owner, available: true, api_prefix: "", capabilities: { detail: true, entry_links: true },
    }] });
    if (path === "/v1/diagnostics") {
      const stale = changedBuild && calls.some(url => url.endsWith("/links"));
      return reply({ status: "ready", profile: "local-full", capabilities: { detail: true },
        detail: { status: "ready", build_id: stale ? "changed" : build } });
    }
    if (path.endsWith("/detail")) return reply(detail(picks.find(item => path === "/v1/entries/" + item.id + "/detail")!));
    const index = picks.findIndex(item => path === "/v1/entries/" + item.id + "/links");
    const id = picks[index]!.id;
    const item: SkillLinkItem = {
      id: "er:weapon:1", name: "剑", name_en: null, entity_type: "weapon", weapon_type: 3,
      bindings: [{
        edge_id: "edge-" + index, weapon_id: "er:weapon:101", skill_id: id, ash_id: "er:gem:" + (index + 1),
        weapon_type: 3, replaceable: true, replacement_basis: "slot", slot_role: "compatible_candidate",
        source_kind: "equipment_binding",
      }],
    };
    change?.(item, index, controller);
    return reply({ dataset_id: owner, build_id: build, entity_id: id, kind: "ash_compatible", direction: "in",
      availability: "available", total: more ? 2 : 1, items: [item], next_cursor: more ? "next" : null, weapon_types: [3, 8] });
  } });
  function read(count: number, crops = false) {
    const targets = picks.slice(0, count).map((item, i) => ({ ...item, crop: crops ? "框" + (i + 1) : undefined }));
    const known = crops ? undefined : targets.map(detail);
    return sharedRelations(targets, api, controller.signal, entryHash, known);
  }
  return { read, calls, controller, api };
}

it.each([3, 6])("checks both ends of a %i-skill read and keeps every same-name pick distinct", async n => {
  const { read, calls } = setup();
  const { rows } = await read(n);
  expect(calls).toHaveLength(n + 4);
  expect(rows).toHaveLength(1);
  expect(rows[0]!.href).toBe(entryHash("er:weapon:101") + "?anchor=section-skill");
  expect(rows[0]!.related?.map(link => link.href)).toEqual(picks.slice(0, n).map((_, i) => entryHash("er:gem:" + (i + 1))));
  expect(new Set(rows[0]!.related?.map(link => link.label)).size).toBe(n);
});

it("bounds manual selections before reading while allowing larger screenshot groups", async () => {
  const { read, calls } = setup();
  await expect(read(7)).rejects.toThrow();
  expect(calls).toHaveLength(0);
  expect((await read(7, true)).rows).toHaveLength(1);
  expect(calls.filter(url => url.endsWith("/detail"))).toHaveLength(7);
  expect(calls.filter(url => url.endsWith("/links"))).toHaveLength(7);
});

it.each(["name", "owner", "category", "slot", "edge", "ash", "zero"])("refuses inconsistent %s across the group", async fault => {
  const { read } = setup((row, index) => {
    if (index !== 2) return;
    const binding = row.bindings[0]!;
    if (fault === "name") row.name = "刀";
    if (fault === "owner") row.id = "er:weapon:2";
    if (fault === "category") row.weapon_type = binding.weapon_type = 8;
    if (fault === "slot") binding.replacement_basis = "infusion_enabled";
    if (fault === "edge") binding.edge_id = "edge-0";
    if (fault === "ash") binding.ash_id = "er:gem:1";
    if (fault === "zero") binding.weapon_id = "er:weapon:0";
  });
  await expect(read(3)).rejects.toThrow();
});

it("discards a screenshot intersection cancelled while loading or replaced before publication", async () => {
  const cancelled = setup((_row, index, controller) => { if (index === 1) controller.abort(); });
  await expect(cancelled.read(3, true)).rejects.toThrow();
  expect(cancelled.calls.filter(path => path === "/v1/diagnostics")).toHaveLength(1);
  const stale = setup(undefined, true);
  await expect(stale.read(3, true)).rejects.toThrow();
  expect(stale.calls.filter(path => path === "/v1/diagnostics")).toHaveLength(2);
});

it("distinguishes different members from failed or cancelled verification", async () => {
  const { read, calls, controller } = setup((row, index) => {
    if (index === 2) row.bindings[0]!.weapon_id = "er:weapon:102";
  });
  expect((await read(3)).rows).toEqual([]);
  controller.abort();
  await expect(read(3)).rejects.toThrow();
  expect(calls).toHaveLength(7);
});

it("stops a detached local read before checking the old book again", async () => {
  const view = setup((_row, index) => { if (index === 1) view.api.setDataset("convergence"); });
  await expect(view.read(3, true)).rejects.toThrow();
  expect(view.calls.filter(path => path === "/v1/diagnostics")).toHaveLength(1);
});

it("does not advance a detached same-origin reader to another page after a library switch", async () => {
  const view = setup((_row, index) => { if (index === 2) view.api.setDataset("convergence"); }, false, true);
  await expect(view.read(3, true)).rejects.toThrow();
  expect(view.calls.filter(path => path.endsWith("/links"))).toHaveLength(3);
});

it("does not relabel a confirmed crop with another name from the same article", async () => {
  const { api, calls, controller } = setup();
  const targets = picks.slice(0, 3).map((item, i) => ({ ...item, name: i ? item.name : "另一招", crop: "框" + i }));
  await expect(sharedRelations(targets, api, controller.signal, entryHash)).rejects.toThrow();
  expect(calls.filter(path => path.endsWith("/links"))).toHaveLength(0);
});

it("resolves a text alias through its confirmed article without treating it as a screenshot label", async () => {
  const { api, controller } = setup();
  const selected = picks.slice(0, 3);
  const known = selected.map(detail);
  known[0]!.entry.aliases = ["另一招"];
  const targets = selected.map((item, i) => i ? item : { ...item, name: "另一招" });
  const { rows } = await sharedRelations(targets, api, controller.signal, entryHash, known);
  expect(rows).toHaveLength(1);
  expect(rows[0]!.related?.[0]?.label).toContain(selected[0]!.name);
  expect(rows[0]!.related?.[0]?.label).not.toContain("另一招");
});

it.each(["withdrawn", "release", "crafting", "count"])(
  "rejects %s screenshot material evidence before requesting details", async fault => {
    const calls: string[] = [];
    const api = new ApiClient({ fetcher: async input => {
      const path = new URL(String(input), location.origin).pathname;
      calls.push(path);
      if (path === "/v1/datasets") return new Response(JSON.stringify({ default: owner, datasets: [{
        id: "convergence", available: true, api_prefix: "/datasets/convergence",
        release: { dataset: fault === "release" ? "eldenring" : "convergence" },
        capabilities: { detail: true, entry_links: true, icon_search: fault !== "withdrawn" },
      }] }));
      return new Response(JSON.stringify({ status: "ready", profile: "local-full", capabilities: { detail: true },
        detail: { status: "ready", build_id: build, crafting_ready: fault !== "crafting", recipes: 1,
          recipe_ingredients: fault === "count" ? 0 : 3 } }));
    }, datasetId: "convergence" });
    const targets = picks.slice(0, 3).map((item, i) => ({
      ...item, owner: "convergence", type: "material", id: "er:goods:" + (i + 1), crop: "框" + i,
    }));
    await expect(sharedRelations(targets, api, new AbortController().signal, entryHash)).rejects.toThrow();
    expect(calls).toHaveLength(2);
  },
);
