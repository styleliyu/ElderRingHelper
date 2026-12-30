import { afterEach, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import type { CraftingLink, EntryLinks, SkillLinkItem } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { confirmObject, createIconLookup, type LookupApi } from "./icon-lookup";
import { commonLinks, equipmentSkillLinks, recipeIngredients, type PairTarget } from "./icon-pair";

const owner = "eldenring", build = "detail-1";
const a = { id: "er:goods:1", type: "material", name: "蘑菇", owner, build };
const b = { ...a, id: "er:goods:2", name: "火星蝶" };
const c = { ...a, id: "er:skill:1", name: "狮子斩", type: "skill" };
const d = { ...c, id: "er:skill:2", name: "猎犬步法" };
const find = (api: LookupApi, left = a, right = b, signal = new AbortController().signal) =>
  commonLinks(left, right, { datasetId: owner, ...api }, signal, entryHash);

function recipe(id: string, key = "common", extra: Partial<CraftingLink> = {}): CraftingLink {
  return {
    relation_id: key + id, recipe_id: key, direction: "outputs", relation_type: "crafts_into",
    source_entity_id: id, material_entity_id: id, target_entity_id: "er:goods:10", product_entity_id: "er:goods:10",
    product_name_zh: "火焰壶", product_name_en: "Fire Pot", quantity: id === a.id ? 2 : 1, output_quantity: 3,
    game_version: "1.17.1", unlock_status: "not_required", source_refs: [{ source_id: "recipes", revision: "v1" }], ...extra,
  };
}

function craftPage(id: string, links = [recipe(id)], next: string | null = null, total = links.length) {
  return {
    schema_version: "crafting-links-v1", build_id: build, profile: "local-full", entity_id: id, direction: "outputs",
    status: total ? "ok" : "empty", relationship_state: total ? "available" : "empty",
    links, total_links: total, next_cursor: next, is_truncated: !!next,
  };
}

function weapon(skill: string, id = "er:weapon:1", member = id): SkillLinkItem {
  return {
    id, name: "同名剑", name_en: "Same sword", weapon_type: 3, entity_type: "weapon",
    bindings: [{
      edge_id: skill + member, weapon_id: member, skill_id: skill, ash_id: "er:gem:" + skill.slice(-1),
      weapon_type: 3, replaceable: true, slot_role: "compatible_candidate", replacement_basis: "slot",
      source_kind: "equipment_binding",
    }],
  };
}

function skillPage(id: string, items = [weapon(id)], next_cursor: string | null = null, total = items.length): EntryLinks {
  return {
    entity_id: id, dataset_id: owner, build_id: build, kind: "ash_compatible", direction: "in", items,
    next_cursor, total, availability: total ? "available" : "empty", weapon_types: [3],
  };
}

afterEach(() => { document.body.replaceChildren(); setLocale("zh", false); });

it("reads both recipe indexes to the end and joins recipes, not similarly named outputs", async () => {
  const crafting = vi.fn().mockImplementation(async (id: string, query: URLSearchParams) => {
    expect(query.get("direction")).toBe("outputs");
    expect(query.get("limit")).toBe("200");
    return query.get("cursor") ? craftPage(id, [recipe(id)], null, 2)
      : craftPage(id, [recipe(id, id + "-different-recipe")], "more", 2);
  });
  const result = await find({ crafting });
  expect(crafting).toHaveBeenCalledTimes(4);
  expect(result.rows).toEqual([{
    href: entryHash("er:goods:10") + "?anchor=section-crafting", label: "火焰壶 × 3", note: "蘑菇 × 2 + 火星蝶 × 1",
  }]);
  crafting.mockImplementation(async (id: string) => craftPage(id, [recipe(id, id)]));
  expect((await find({ crafting })).rows).toEqual([]);
});

// Keep the production distinction between Goods ingredients and Weapon arrow/bolt outputs.
function importedEdge(id: string, product: number, key: number, ingredient: number, ammo = false): CraftingLink {
  const target = (ammo ? "er:weapon:" : "er:goods:") + product;
  return recipe(id, "er:recipe:" + key, {
    relation_id: "er:recipe:" + key + ":ingredient:" + ingredient,
    product_entity_id: target, target_entity_id: target, material_game_id: "Goods:" + id.slice(9),
    product_game_id: (ammo ? "Weapon:" : "Goods:") + product, output_quantity: ammo ? 10 : 1,
    product_name_zh: ammo ? "测试弩箭" : "测试壶" + product, product_name_en: null,
    source_refs: [{ source_id: "detail-recipes", kind: null, revision: "sha256:" + "c".repeat(64), game_version: "1.17.1" }],
  });
}

it("shows all three common goods even when one real-shaped output page also contains ammunition", async () => {
  const left = { ...a, id: "er:goods:20760" }, right = { ...b, id: "er:goods:20802" };
  const calls: string[] = [];
  const api = new ApiClient({ fetcher: async input => {
    const url = new URL(String(input), location.origin);
    calls.push(decodeURIComponent(url.pathname) + url.search);
    const id = decodeURIComponent(url.pathname.split("/")[3]!);
    const i = id === left.id ? 1 : 2;
    const links = [importedEdge(id, 300, 30100, i), importedEdge(id, 301, 30101, i), importedEdge(id, 400, 30114, i)];
    if (id === right.id) links.push(importedEdge(id, 50130000, 32002, i, true),
      importedEdge(id, 50140000, 32003, i, true), importedEdge(id, 52100000, 32201, i, true));
    return new Response(JSON.stringify({ ...craftPage(id, links), game_version: null, limit: 200 }),
      { headers: { "X-Elden-Dataset": owner } });
  } });
  for (const [first, second] of [[left, right], [right, left]] as const) {
    calls.length = 0;
    const result = await commonLinks(first, second, api, new AbortController().signal, entryHash);
    expect(calls).toEqual([first, second].map(item => "/v1/entries/" + item.id + "/crafting?direction=outputs&limit=200"));
    expect(result.rows.map(row => row.href)).toEqual([300, 301, 400].map(n => entryHash("er:goods:" + n) + "?anchor=section-crafting"));
  }
});

it("verifies a shared ammunition recipe from both directions and rejects substituted evidence", async () => {
  const matched = [a, b].map((item, i) => importedEdge(item.id, 52100000, 32201, i + 1, true));
  const crafting = vi.fn().mockImplementation(async (id: string) =>
    craftPage(id, matched.filter(row => row.material_entity_id === id)));
  expect((await find({ crafting })).rows[0]?.href).toBe(entryHash("er:weapon:52100000") + "?anchor=section-crafting");
  const inputs = matched.map(row => ({ ...row, direction: "inputs" as const }));
  crafting.mockResolvedValueOnce({ ...craftPage("er:weapon:52100000", inputs), direction: "inputs" });
  await expect(recipeIngredients(a, matched, { datasetId: owner, crafting }, new AbortController().signal)).resolves.toEqual(inputs);
  for (const change of [
    { product_game_id: null }, { product_game_id: "Goods:52100000" }, { product_game_id: "Weapon:52100001" },
    { source_refs: [{ source_id: "detail-recipes", revision: "unversioned", game_version: "1.17.1" }] },
    { product_entity_id: "er:weapon:mod-guide-1", target_entity_id: "er:weapon:mod-guide-1" },
    { product_entity_id: "er:skill:52100000", target_entity_id: "er:skill:52100000" },
    { product_entity_id: "er:goods:52100000", target_entity_id: "er:goods:52100000" },
  ] satisfies Partial<CraftingLink>[]) {
    crafting.mockImplementation(async (id: string) => craftPage(id, [{ ...matched[id === a.id ? 0 : 1]!, ...change }]));
    await expect(find({ crafting })).rejects.toThrow();
  }
});

it("matches both skills on the same member regardless of which page contains it", async () => {
  const entryLinks = vi.fn().mockImplementation(async (id: string, _build: string, q: { cursor?: string }) => {
    const rows = q.cursor ? [weapon(id, "er:weapon:3", "er:weapon:301")]
      : [weapon(id, "er:weapon:1", id === c.id ? "er:weapon:11" : "er:weapon:12"),
        weapon(id, id === c.id ? "er:weapon:21" : "er:weapon:22")];
    return skillPage(id, rows, q.cursor ? null : "next", 3);
  });
  const { rows } = await find({ entryLinks }, c, d);
  expect(entryLinks).toHaveBeenCalledTimes(4);
  expect(entryLinks).toHaveBeenCalledWith(c.id, build, {
    kind: "ash_compatible", direction: "in", limit: 100, cursor: "next",
  }, expect.any(AbortSignal));
  expect(rows.map(row => row.href)).toEqual([
    entryHash("er:weapon:301") + "?anchor=section-skill&skill=er%3Askill%3A1&skill=er%3Askill%3A2&edition=detail-1",
  ]);
  expect(rows[0]!.related?.map(link => link.href)).toEqual([entryHash("er:gem:1"), entryHash("er:gem:2")]);
});

it("keeps distinct same-name weapons and uses the first jointly verified member of each article", async () => {
  const entryLinks = vi.fn().mockImplementation(async (id: string) => {
    const item = weapon(id, "er:weapon:1", "er:weapon:101");
    item.bindings.push(...weapon(id).bindings);
    return skillPage(id, [item, weapon(id, "er:weapon:2")]);
  });
  const { rows } = await find({ entryLinks }, c, d);
  expect(rows.map(row => row.label)).toEqual(["同名剑", "同名剑"]);
  expect(rows.map(row => row.href.split("?")[0])).toEqual(["er:weapon:101", "er:weapon:2"].map(entryHash));
});

it.each(["member", "article", "edge", "ash", "name", "english", "category", "slot", "article-id", "ash-id"])(
  "rejects inconsistent %s evidence even outside the first shared weapon", async fault => {
    const entryLinks = vi.fn().mockImplementation(async (id: string, _build: string, q: { cursor?: string }) => {
      if (!q.cursor) return skillPage(id, [weapon(id)], "more", 2);
      const item = weapon(id, "er:weapon:2", "er:weapon:201");
      const binding = item.bindings[0]!;
      if (id === d.id) {
        if (fault === "member") binding.weapon_id = "er:weapon:1";
        if (fault === "article") item.id = "er:weapon:201";
        if (fault === "edge") binding.edge_id = weapon(c.id).bindings[0]!.edge_id;
        if (fault === "ash") binding.ash_id = "er:gem:1";
        if (fault === "name") item.name = "另一把剑";
        if (fault === "english") item.name_en = "Different";
        if (fault === "category") item.weapon_type = binding.weapon_type = 8;
        if (fault === "slot") binding.replacement_basis = "infusion_enabled";
        if (fault === "article-id") item.id = "er:goods:2";
        if (fault === "ash-id") binding.ash_id = "er:gem:invalid";
      }
      return skillPage(id, [item], null, 2);
    });
    await expect(find({ entryLinks }, c, d)).rejects.toThrow();
  },
);

it.each(["game-id", "swapped-material", "unlock-flag", "product-name", "product-english", "other-version"])(
  "rejects conflicting recipe %s evidence alongside a valid shared recipe", async fault => {
    const crafting = vi.fn().mockImplementation(async (id: string) => {
      const row = recipe(id);
      if (fault === "game-id") row.material_game_id = "1";
      if (fault === "swapped-material") row.material_game_id = id === a.id ? "Goods:2" : "Goods:1";
      if (fault === "unlock-flag") Object.assign(row, { unlock_status: "unmapped", unlock_event_flag: id === a.id ? 1 : 2 });
      if (fault === "product-name" && id === b.id) row.product_name_zh = "雷电壶";
      if (fault === "product-english" && id === b.id) row.product_name_en = "Lightning Pot";
      const extra = fault === "other-version" && id === b.id ? [recipe(id, "other", { game_version: "old" })] : [];
      return craftPage(id, [row, ...extra]);
    });
    await expect(find({ crafting })).rejects.toThrow();
  },
);

it("rejects the same article, cross-edition or mixed pairs before making requests", async () => {
  const crafting = vi.fn();
  for (const other of [a, c, { ...b, owner: "convergence" }, { ...b, build: "stale" }, { ...b, revision: "stale" }]) {
    await expect(find({ crafting }, a, other)).rejects.toThrow();
  }
  await expect(find({ crafting, datasetId: "convergence" })).rejects.toThrow();
  await expect(find({ crafting }, a, b, AbortSignal.abort())).rejects.toThrow();
  expect(crafting).not.toHaveBeenCalled();
  const entryLinks = vi.fn();
  await expect(find({ entryLinks }, c, { ...d, id: "er:gem:2" })).rejects.toThrow();
  await expect(find({ entryLinks }, { ...c, build: "?" }, { ...d, build: "?" })).rejects.toThrow();
  expect(entryLinks).not.toHaveBeenCalled();
});

it.each([
  { source_id: "build:" + build, revision: build },
  { source_id: "release:sample", revision: "sample" },
  { source_id: "recipes", revision: build },
  { source_id: "recipes", revision: "unversioned" },
  { source_id: "recipes", revision: "r1", game_version: "" },
])("requires a recipe source beyond a shared placeholder $source_id / $revision", async placeholder => {
  const crafting = vi.fn().mockImplementation(async (id: string) =>
    craftPage(id, [recipe(id, "common", { source_refs: [placeholder] })]));
  await expect(find({ crafting })).rejects.toThrow();
  crafting.mockImplementation(async (id: string) => craftPage(id, [recipe(id, "common", {
    source_refs: [placeholder, { source_id: "recipes", revision: "r2" }],
  })]));
  expect((await find({ crafting })).rows).toHaveLength(1);
});

it("never converts an incomplete or inconsistent recipe into an empty result", async () => {
  for (const patch of [
    { source_refs: [] }, { source_refs: [{ source_id: "recipes", revision: "v2" }] }, { game_version: "old" },
    { source_refs: [{ source_id: "recipes", revision: "v1", game_version: "old" }] },
    { quantity: 0 }, { output_quantity: 4 }, { unlock_status: "mapped" }, { material_entity_id: a.id },
    { source_entity_id: a.id }, { target_entity_id: a.id }, { relation_id: "common" + a.id },
  ] satisfies Partial<CraftingLink>[]) {
    const crafting = vi.fn().mockImplementation(async (id: string) => craftPage(id, [recipe(id, "common", id === a.id ? {} : patch)]));
    await expect(find({ crafting })).rejects.toThrow();
  }
  for (const patch of [
    { status: "unavailable" }, { relationship_state: "restricted" }, { build_id: "stale" }, { entity_id: a.id },
    { direction: "inputs" }, { is_truncated: true }, { total_links: 2 }, { profile: "public-only" },
  ]) {
    const crafting = vi.fn().mockImplementation(async (id: string) => id === a.id ? craftPage(id) : { ...craftPage(id), ...patch });
    await expect(find({ crafting })).rejects.toThrow();
  }
});

it("requires direct replaceable ash bindings for the selected skill", async () => {
  for (const patch of [
    { edge_id: "" }, { skill_id: c.id }, { ash_id: null }, { replaceable: false }, { ash_id: "er:goods:42" },
    { slot_role: "default_active" }, { source_kind: "other" }, { weapon_id: "er:weapon:wrong-guide-other" },
  ]) {
    const entryLinks = vi.fn().mockImplementation(async (id: string) => {
      const item = weapon(id);
      if (id === d.id) Object.assign(item.bindings[0]!, patch);
      return skillPage(id, [item]);
    });
    await expect(find({ entryLinks }, c, d)).rejects.toThrow();
  }
  for (const patch of [
    { kind: "built_in" }, { dataset_id: "convergence" }, { direction: "out" }, { availability: "no_data" },
    { total: 2 }, { items: [] }, { next_cursor: "unexpected" },
  ]) {
    const entryLinks = vi.fn().mockImplementation(async (id: string) => ({ ...skillPage(id), ...patch }));
    await expect(find({ entryLinks }, c, d)).rejects.toThrow();
  }
});

it("bounds requests and fails closed on missing, repeated or endless pages", async () => {
  for (const failure of ["replay", "cycle", "changed", "missing", "endless"]) {
    let page = 0;
    const entryLinks = vi.fn().mockImplementation(async (id: string) => {
      if (id === c.id) return skillPage(id);
      const i = ++page;
      const next = failure === "cycle" ? "same" : failure === "missing" && i > 1 ? null : String(i);
      return skillPage(id, [weapon(id, "er:weapon:" + (failure === "replay" ? 1 : i))], next,
        failure === "changed" && i > 1 ? 201 : 200);
    });
    await expect(find({ entryLinks }, c, d)).rejects.toThrow();
    expect(entryLinks.mock.calls.length).toBeLessThanOrEqual(5);
  }
});

it("does not interpret unavailable screenshot evidence as a complete empty page", async () => {
  const read = (availability: EntryLinks["availability"]) => equipmentSkillLinks({
    datasetId: owner, entryLinks: async () => ({ ...skillPage(c.id, []), availability }),
  }, c, "ash_compatible", new AbortController().signal, () => true);
  await expect(read("empty")).resolves.toEqual(new Map());
  for (const state of ["no_data", "not_applicable", "available"] as const) await expect(read(state)).rejects.toThrow();
});

it.each(["compatible", "default", "canonical", "skill", "ash", "type", "slot"])(
  "rejects conflicting screenshot %s owners across otherwise valid client pages", async fault => {
    const incoming = ["compatible", "default", "canonical"].includes(fault);
    const kind = fault === "default" ? "built_in" : "ash_compatible";
    const gear = { ...c, id: "er:weapon:1", type: "weapon" };
    const target = incoming ? c : gear;
    const api = new ApiClient({ fetcher: async input => {
      const second = new URL(String(input), location.origin).searchParams.has("cursor");
      const skill = second && !incoming ? d.id : c.id;
      const article = second ? "er:weapon:2" : gear.id;
      const member = fault === "canonical" && second ? "er:weapon:201" : fault === "canonical" ? "er:weapon:2" : gear.id;
      const item = weapon(skill, article, member);
      const binding = item.bindings[0]!;
      binding.edge_id = second ? "edge-2" : "edge-1";
      if (kind === "built_in") Object.assign(binding, { slot_role: "default_active", ash_id: null });
      if (!incoming) Object.assign(item, { entity_type: "skill", id: skill, weapon_type: null });
      if (second && fault === "skill") binding.skill_id = c.id;
      if (second && fault === "ash") binding.ash_id = "er:gem:1";
      if (second && fault === "type") binding.weapon_type = 8;
      if (second && fault === "slot") binding.replacement_basis = "infusion_enabled";
      return new Response(JSON.stringify({
        ...skillPage(target.id, [item], second ? null : "next", 2), kind,
        direction: incoming ? "in" : "out", weapon_types: [3, 8],
      }));
    } });
    await expect(equipmentSkillLinks(api, target, kind, new AbortController().signal, () => true)).rejects.toThrow();
  },
);

it("allows distinct members of one screenshot article and non-replaceable defaults", async () => {
  const item = weapon(c.id);
  item.bindings.push(...weapon(c.id, item.id, "er:weapon:101").bindings);
  for (const v of item.bindings) {
    Object.assign(v, { slot_role: "default_active", ash_id: null, replacement_basis: "infusion_enabled", replaceable: false });
  }
  const api: LookupApi = { datasetId: owner, entryLinks: async () => ({ ...skillPage(c.id, [item]), kind: "built_in" }) };
  const items = await equipmentSkillLinks(api, c, "built_in", new AbortController().signal, () => true);
  expect(items.get(item.id)?.bindings).toHaveLength(2);
});

it.each(["member", "ash", "edge", "article", "type"])(
  "checks %s identity across separate screenshot reads without retaining it on retry", async fault => {
    const first = weapon(c.id, "er:weapon:1", "er:weapon:101");
    const second = weapon(d.id, "er:weapon:2", "er:weapon:102");
    const binding = second.bindings[0]!;
    if (fault === "member") binding.weapon_id = "er:weapon:101";
    if (fault === "ash") binding.ash_id = first.bindings[0]!.ash_id;
    if (fault === "edge") binding.edge_id = first.bindings[0]!.edge_id;
    if (fault === "article") { second.id = first.id; second.name_en = "Other name"; }
    if (fault === "type") {
      second.id = first.id;
      binding.weapon_id = "er:weapon:101";
      binding.weapon_type = second.weapon_type = 8;
    }
    const api: LookupApi = { datasetId: owner, entryLinks: async id => ({
      ...skillPage(id, [id === c.id ? first : second]), weapon_types: [3, 8],
    }) };
    const group = new AbortController();
    const read = (target: PairTarget, signal = group.signal) =>
      equipmentSkillLinks(api, target, "ash_compatible", signal, () => true);
    expect((await read(c)).size).toBe(1);
    expect((await read(c)).size).toBe(1);
    await expect(read(d)).rejects.toThrow();
    expect((await read(d, new AbortController().signal)).size).toBe(1);
    group.abort();
    await expect(read(c)).rejects.toThrow();
  },
);

it.each(["types", "ashes", "missing-ash", "duplicate-ash", "edge"])(
  "rejects cross-page %s drift in both screenshot and paired reads", async fault => {
    const entryLinks = vi.fn().mockImplementation(async (id: string, _build: string, q: { cursor?: string }) => {
      const item = weapon(id, q.cursor ? "er:weapon:2" : "er:weapon:1");
      const ash = item.bindings[0]!.ash_id!;
      const page = skillPage(id, [item], q.cursor ? null : "more", 2);
      if (id === d.id && q.cursor) {
        if (fault === "types") page.weapon_types = [3, 8];
        if (fault === "ashes") page.ash_ids = ["er:gem:9"];
        if (fault === "edge") item.bindings[0]!.edge_id = weapon(id).bindings[0]!.edge_id;
      }
      if (fault === "missing-ash") page.ash_ids = [ash, "er:gem:9"];
      if (fault === "duplicate-ash") {
        page.ash_ids = [ash, ash];
        if (q.cursor) item.bindings[0]!.ash_id = "er:gem:9";
      }
      return page;
    });
    await expect(equipmentSkillLinks({ datasetId: owner, entryLinks }, d,
      "ash_compatible", new AbortController().signal, () => true)).rejects.toThrow();
    await expect(find({ entryLinks }, c, d)).rejects.toThrow();
  },
);

it("accepts a reordered inventory and distinct ashes for the same skill", async () => {
  const entryLinks = vi.fn().mockImplementation(async (id: string, _build: string, q: { cursor?: string }) => {
    const item = weapon(id, q.cursor ? "er:weapon:2" : "er:weapon:1");
    const ashes = [item.bindings[0]!.ash_id!, item.bindings[0]!.ash_id + "0"];
    if (q.cursor) item.bindings[0]!.ash_id = ashes[1]!;
    return { ...skillPage(id, [item], q.cursor ? null : "more", 2),
      weapon_types: q.cursor ? [8, 3] : [3, 8], ash_ids: q.cursor ? ashes.reverse() : ashes };
  });
  const result = await find({ entryLinks }, c, d);
  expect(result.rows.map(row => row.related?.[0]?.href)).toEqual(["er:gem:1", "er:gem:10"].map(entryHash));
  expect(entryLinks).toHaveBeenCalledTimes(4);
});

it("refuses to infer no shared recipe from a different edition's empty material list", async () => {
  const crafting = vi.fn().mockImplementation(async (id: string) =>
    id === a.id ? craftPage(id) : { ...craftPage(id, []), game_version: "other" });
  await expect(find({ crafting })).rejects.toThrow();
});

it.each(["skill", "material"])("cancels a pending %s peer when the first page is invalid", async type => {
  const parent = new AbortController();
  const signals: AbortSignal[] = [];
  const read = vi.fn().mockImplementation(async (id: string, ...args: unknown[]) => {
    const signal = args.at(-1) as AbortSignal;
    signals.push(signal);
    if (id === c.id || id === a.id) return { build_id: "stale" };
    await new Promise<void>(resolve => signal.addEventListener("abort", () => resolve(), { once: true }));
    throw new Error("cancelled");
  });
  const task = type === "skill" ? find({ entryLinks: read }, c, d, parent.signal)
    : find({ crafting: read }, a, b, parent.signal);
  try {
    await expect(task).rejects.toThrow();
    expect(signals).toHaveLength(2);
    expect(signals[1]!.aborted).toBe(true);
    expect(parent.signal.aborted).toBe(false);
  } finally { parent.abort(); }
});

it("validates reverse ingredient evidence and distinguishes timeout from cancellation", async () => {
  const matched = [recipe(a.id), recipe(b.id)].map(row => ({ ...row, material_name_zh: row.material_entity_id }));
  const controller = new AbortController();
  const crafting = vi.fn();
  const read = () => recipeIngredients(a, matched, { datasetId: owner, crafting }, controller.signal);
  const links = matched.map(link => ({ ...link, direction: "inputs" as const }));
  const page = { ...craftPage("er:goods:10", links), direction: "inputs" };
  crafting.mockResolvedValue(page);
  await expect(read()).resolves.toEqual(links);
  crafting.mockResolvedValue({ ...page, links: [{ ...links[0], material_name_zh: "另一种材料" }, links[1]] });
  await expect(read()).rejects.toThrow();
  const timeout = new ApiClientError("timeout", "timeout");
  crafting.mockRejectedValueOnce(timeout);
  await expect(read()).resolves.toBeUndefined();
  crafting.mockImplementationOnce(async () => { controller.abort(); throw timeout; });
  await expect(read()).rejects.toThrow();
});

function picker() {
  const suggestions = vi.fn().mockResolvedValue({
    items: [a, b, c, d, { ...b, owner: "convergence" }].map(item => ({ ...item, dataset: item.owner })), unavailable: [],
  });
  const entryDetail = vi.fn().mockImplementation(async (id: string) => ({
    build_id: build, status: "found", schema_version: "entry-detail-v1", profile: "local-full", data_version: "same",
    entry: { entity_id: id, entity_type: id.includes("skill") ? "skill" : "material", availability: "available" },
    links: { crafting: "/crafting" }, sections: [],
  }));
  const crafting = vi.fn().mockImplementation(async (id: string, query: URLSearchParams) => ({
    ...craftPage(id), direction: query.get("direction"),
  }));
  const entryLinks = vi.fn().mockImplementation(async (id: string, _build: string, q: { kind: string }) => ({
    ...skillPage(id), kind: q.kind,
  }));
  const api = { datasetId: owner, suggestions, entryDetail, crafting, entryLinks };
  const ids = [owner, "convergence"];
  const picker = createIconLookup({
    root: api, ids, choices: ids.map(id => ({
      id, label: id, available: true, capabilities: { detail: true, entry_links: true },
    })), direct: true, client: () => api, href: (dataset, id) => "/?dataset=" + dataset + entryHash(id),
  });
  const { panel } = picker;
  document.body.append(panel);
  const input = panel.querySelector("input")!;
  const upload = (item: PairTarget) => {
    const check = confirmObject(item, picker.choose)!;
    document.body.append(check);
    check.click();
  };
  const search = async (item: PairTarget) => {
    input.value = item.name;
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await vi.waitFor(() => expect(panel.querySelector(".icon-lookup__option")).not.toBeNull());
    const option = [...panel.querySelectorAll(".icon-lookup__option")].find(row => row.textContent?.includes(item.name));
    option!.querySelector("button")!.click();
  };
  const pin = async () => {
    const start = ".icon-lookup__pair-start";
    await vi.waitFor(() => expect(panel.querySelector(start)).not.toBeNull());
    panel.querySelector<HTMLButtonElement>(start)!.click();
    expect(document.activeElement).toBe(input);
    expect(input.value).toBe("");
  };
  return { ...picker, api, upload, search, pin };
}

it.each(["zh", "en"] as const)("pins an image, scopes the next name search and returns to single lookup (%s)", async locale => {
  setLocale(locale, false);
  const zh = locale === "zh";
  const p = picker();
  p.upload(a);
  await p.pin();
  p.clear();
  await p.search(b);
  expect(p.api.suggestions).toHaveBeenCalledWith(b.name, [owner], expect.any(AbortSignal));
  expect(p.panel.querySelectorAll(".icon-lookup__option")).toHaveLength(1);
  await vi.waitFor(() => expect(p.panel.textContent).toContain("蘑菇 × 2 + 火星蝶 × 1"));
  expect(p.panel.querySelector(".icon-lookup__related > strong")?.textContent).toBe(zh ? "共同配方" : "Shared recipes");
  expect(p.panel.querySelectorAll(".icon-lookup__related > ul > li")).toHaveLength(1);
  expect(p.panel.textContent).toContain(zh ? "可能还需其他材料" : "Recipes may require other materials");
  const product = p.panel.querySelector<HTMLAnchorElement>(".icon-lookup__related li a")!;
  expect(product.textContent).toBe(zh ? "火焰壶 × 3" : "Fire Pot × 3");
  expect(product.href).toContain("dataset=eldenring" + entryHash("er:goods:10") + "?anchor=section-crafting");
  p.panel.querySelector<HTMLButtonElement>(".icon-lookup__pair button")!.click();
  expect(p.panel.querySelector(".icon-lookup__pair")).toBeNull();
  await p.search(c);
  await vi.waitFor(() => expect(p.panel.querySelector('[data-kind="ash_compatible"] > strong')?.textContent)
    .toBe(zh ? "可安装此战灰" : "Compatible equipment"));
  expect(p.panel.querySelectorAll('[data-kind="ash_compatible"] > ul > li')).toHaveLength(1);
  p.dispose();
});

it.each(["zh", "en"] as const)("pairs a name with an image and shows mutually exclusive skills (%s)", async locale => {
  setLocale(locale, false);
  const zh = locale === "zh";
  const p = picker();
  await p.search(c);
  await p.pin();
  p.upload(c);
  p.upload({ ...d, owner: "convergence" });
  p.upload(b);
  expect(p.api.entryDetail).toHaveBeenCalledTimes(1);
  p.upload(d);
  await vi.waitFor(() => expect(p.panel.textContent).toContain(zh ? "一次只能选一种" : "one at a time"));
  expect(p.panel.querySelector(".icon-lookup__related > strong")?.textContent)
    .toBe(zh ? "两种战技均适用的武器" : "Weapons compatible with either skill");
  expect(p.panel.querySelectorAll(".icon-lookup__related > ul > li")).toHaveLength(1);
  expect(p.panel.querySelector(".icon-lookup__related li > a")?.textContent).toBe(zh ? "同名剑" : "Same sword");
  expect(p.panel.querySelectorAll(".icon-lookup__also a")).toHaveLength(2);
  expect(p.panel.querySelector("li a")?.getAttribute("href")).toContain(
    "?anchor=section-skill&skill=er%3Askill%3A1&skill=er%3Askill%3A2&edition=detail-1",
  );
  p.resetScope();
  expect(p.panel.querySelector(".icon-lookup__pair")).toBeNull();
  expect(p.panel.querySelector(".icon-lookup__result")?.childElementCount).toBe(0);
  p.dispose();
});

it("distinguishes complete empty lists, version changes and late responses after a scope reset", async () => {
  const p = picker();
  p.upload(a);
  await p.pin();
  p.api.crafting.mockResolvedValueOnce(craftPage(a.id, []));
  p.upload(b);
  await vi.waitFor(() => expect(p.panel.textContent).toContain("没有同时使用"));
  p.upload({ ...b, build: "stale" });
  await vi.waitFor(() => expect(p.panel.textContent).toContain("资料不完整或版本不一致，无法核实共同配方。"));
  expect(p.panel.textContent).not.toContain("没有同时使用");
  expect(p.panel.querySelector("[role=status] button")?.textContent).toBe("重试");
  let finish!: () => void;
  p.api.crafting.mockImplementationOnce(() => new Promise(resolve => {
    finish = () => resolve(craftPage(a.id));
  }));
  p.upload(b);
  await vi.waitFor(() => expect(finish).toBeDefined());
  p.resetScope();
  finish();
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(p.panel.querySelector(".icon-lookup__result")?.childElementCount).toBe(0);
  p.dispose();
});

it("retries an interrupted material lookup without reporting incompatible editions", async () => {
  const p = picker();
  p.upload(a);
  await p.pin();
  p.api.entryDetail.mockRejectedValueOnce(new ApiClientError("", "http", 503));
  p.upload(b);
  await vi.waitFor(() => expect(p.panel.textContent).toContain("暂时无法读取"));
  expect(p.panel.textContent).not.toContain("版本不一致");
  p.panel.querySelector<HTMLButtonElement>("[role=status] button")!.click();
  await vi.waitFor(() => expect(p.panel.querySelector(".icon-lookup__related li a")?.textContent).toBe("火焰壶 × 3"));
  p.dispose();
});
