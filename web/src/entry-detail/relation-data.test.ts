import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureRelations } from "../api/fixtures";
import type { RelationGraphResponse } from "../api/types";
import { filterRelations, readRelations } from "./relation-data";

const ranni = "er:character:ranni";
const full = () => structuredClone(fixtureRelations(ranni));
const read = (api: ApiClient, signal = new AbortController().signal) =>
  readRelations(api, ranni, 1, "fixture-local-full", signal);

function splitPage(start: number, end: number, cursor: string | null): RelationGraphResponse {
  const page = full();
  page.edges = page.edges.slice(start, end);
  const ids = new Set(page.edges.flatMap(edge => edge.path));
  page.nodes = page.nodes.filter(node => ids.has(node.entity_id));
  page.limit = 2;
  page.next_cursor = cursor;
  page.coverage.returned_relation_count = page.edges.length;
  page.coverage.is_truncated = Boolean(cursor);
  page.coverage.is_complete = !cursor;
  return page;
}

function withPages(...pages: RelationGraphResponse[]) {
  const api = new ApiClient({ mode: "fixture" });
  const request = vi.spyOn(api, "relations");
  for (const page of pages) request.mockResolvedValueOnce(page);
  return { api, request };
}

describe("reviewed character relationships", () => {
  it("collects all one-hop pages before filtering, without reversing incoming relationships", async () => {
    const { api, request } = withPages(splitPage(0, 1, "next-key"), splitPage(1, 3, null));
    const data = await read(api);
    expect(request).toHaveBeenCalledTimes(2);
    expect(request.mock.calls[0]?.[1]?.has("cursor")).toBe(false);
    expect(request.mock.calls[1]?.[1]?.get("cursor")).toBe("next-key");
    expect(data.edges).toHaveLength(3);
    expect(data.nodes).toHaveLength(4);
    const filtered = filterRelations(data, "serves");
    expect(filtered.nodes).toHaveLength(3);
    expect(filtered.edges.map(edge => edge.source_entity_id)).toEqual([ranni, "demo:character:iji"]);
    expect(filtered.nodes.some(node => node.entity_id === "demo:character:two-fingers")).toBe(false);
  });

  it("discards an entire result if pages disagree on the edition, center, scope or completeness", async () => {
    for (const invalidate of [
      (page: RelationGraphResponse) => { page.build_id = "different"; },
      (page: RelationGraphResponse) => { page.center_entity_id = "demo:character:iji"; },
      (page: RelationGraphResponse) => { page.coverage.scope = "unreviewed"; },
      (page: RelationGraphResponse) => { page.coverage.is_complete = false; },
      (page: RelationGraphResponse) => { page.nodes.find(node => node.is_center)!.name_zh = "other"; },
      (page: RelationGraphResponse) => { page.nodes[1]!.is_center = true; },
      (page: RelationGraphResponse) => { page.edges[0]!.relationship_id = full().edges[0]!.relationship_id; },
    ]) {
      const last = splitPage(1, 3, null);
      invalidate(last);
      await expect(read(withPages(splitPage(0, 1, "next"), last).api)).rejects.toThrow();
    }
  });

  it("stops on a repeating cursor or a missing final page", async () => {
    const { api, request } = withPages(splitPage(0, 1, "loop"), splitPage(1, 2, "loop"));
    await expect(read(api)).rejects.toThrow();
    expect(request).toHaveBeenCalledTimes(2);
    await expect(read(withPages(splitPage(0, 1, null)).api)).rejects.toThrow();
  });

  it("does not fetch another page once the entry was closed", async () => {
    const { api, request } = withPages(splitPage(0, 1, "more"));
    const controller = new AbortController();
    const reading = read(api, controller.signal);
    controller.abort();
    await expect(reading).rejects.toThrow();
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("omits equipment, unresolved actors and their incident lines from counts", async () => {
    const page = full();
    page.nodes[1]!.entity_type = "weapon";
    page.nodes[2]!.entity_type = "creature";
    page.nodes[2]!.subcategory = "unresolved_actor_name";
    const data = await read(withPages(page).api);
    expect(data.nodes.map(node => node.entity_id)).toEqual([ranni, "demo:character:two-fingers"]);
    expect(data.edges.map(edge => edge.relationship_type)).toEqual(["hostile_to"]);
  });

  it("retains a reviewed named NPC filed under boss and its stored symmetric direction", async () => {
    const page = full();
    const boss = "er:npc:101";
    Object.assign(page.nodes[1]!, { entity_type: "boss", subcategory: "boss", entity_id: boss });
    Object.assign(page.edges[0]!, { target_entity_id: boss, directionality: "symmetric", path: [ranni, boss] });
    const data = await read(withPages(page).api);
    expect(data.nodes.some(node => node.entity_id === boss)).toBe(true);
    expect(data.edges[0]?.directionality).toBe("symmetric");
  });

  it.each([
    { entity_id: "er:goods:102" },
    { subcategory: "unresolved_actor_name" },
    { name_zh: "  ", name_en: null },
  ])("does not treat a misclassified or unnamed boss as a person (%o)", async invalid => {
    const page = full();
    const node = page.nodes[1]!;
    Object.assign(node, { entity_type: "boss", subcategory: "boss", entity_id: "er:npc:102" }, invalid);
    Object.assign(page.edges[0]!, { target_entity_id: node.entity_id, path: [ranni, node.entity_id] });
    const data = await read(withPages(page).api);
    expect(data.nodes.some(item => item.entity_id === node.entity_id)).toBe(false);
    expect(data.edges.some(item => item.target_entity_id === node.entity_id)).toBe(false);
  });

  it("never promotes unsupported facts, bare co-occurrence or unexplained inferences", async () => {
    const page = full();
    page.edges[0]!.evidence = [];
    page.edges[1]!.relationship_type = "co_occurrence";
    page.edges[2]!.inference_note = " ";
    const data = await read(withPages(page).api);
    expect(data.nodes).toEqual([page.center]);
    expect(data.edges).toHaveLength(0);
    const wrong = full();
    wrong.edges[0]!.certainty = "high";
    wrong.edges[1]!.source_refs = [];
    wrong.edges[2]!.path = [ranni, ranni];
    expect((await read(withPages(wrong).api)).edges).toHaveLength(0);
  });
});
