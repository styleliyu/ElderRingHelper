import { afterEach, expect, it, vi } from "vitest";
import { ApiClientError } from "../api/client";
import type { CraftingLink, EntryLinks, SkillLinkItem } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { confirmObject, createIconLookup, type LookupApi } from "./icon-lookup";
import { commonLinks, type PairTarget } from "./icon-pair";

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
