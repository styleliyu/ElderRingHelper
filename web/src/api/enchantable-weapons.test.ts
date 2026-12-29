import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import { enchantmentCount, enchantmentGroup } from "./enchantment-medium";
import {
  matchesEnchantableWeapons, type EnchantableWeapon, type EnchantableWeapons, type EnchantableWeaponsQuery,
} from "./enchantable-weapons";

const grease = "er:goods:1400", spell = "er:goods:4460", build = "test-detail";
const sword: EnchantableWeapon = {
  entity_id: "er:weapon:3000000", member_id: "er:weapon:3000000", entity_type: "weapon",
  name: "试作武器", name_en: null, weapon_type: 5, affinities: ["standard", "heavy"],
};
const page: EnchantableWeapons = {
  dataset_id: "eldenring", build_id: build, entity_id: grease, game_version: "1.17.1", context: "shared",
  upgrade_level: 0, source_revision: "sha256:" + "1".repeat(64), hand: "unspecified",
  availability: "available", total: 1, items: [sword], affinities: ["standard", "heavy"], weapon_types: [5],
  next_cursor: null,
};
const valid = (data: unknown, query: EnchantableWeaponsQuery = { limit: 3 }, owner = grease) =>
  matchesEnchantableWeapons(data, "eldenring", owner, build, query);

describe("enchantable weapon reply", () => {
  it("requests the exact main-entry page and checks the captured filters before returning it", async () => {
    const result = { ...page, total: 2, items: [{ ...sword, affinities: ["heavy"] }] };
    const fetcher = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(result)));
    const api = new ApiClient({ fetcher });
    const query = { limit: 1, affinity: "heavy", weaponType: 5, cursor: "page-2" };
    const pending = api.enchantableWeapons(grease, build, query);
    query.affinity = "fire";
    await expect(pending).resolves.toEqual(result);
    expect(fetcher.mock.calls[0]?.[0]).toBe(
      "/v1/entries/er%3Agoods%3A1400/enchantable-weapons?limit=1&affinity=heavy&weapon_type=5&cursor=page-2",
    );
    await expect(api.enchantableWeapons(grease, build, query)).rejects.toMatchObject({ kind: "invalid-response" });
    await expect(api.enchantableWeapons(grease, "other", { ...query, affinity: "heavy" }))
      .rejects.toMatchObject({ kind: "invalid-response" });
    await expect(api.enchantableWeapons(grease, build, query, AbortSignal.abort())).rejects.toMatchObject({ kind: "timeout" });
    expect(fetcher).toHaveBeenCalledTimes(3);
  });

  it("逐项核对本篇和 DLC 的四组媒介与手持条件", () => {
    const seen = new Set<string>();
    for (const [group, hand, ids] of [
      ["grease", "unspecified", [1400, 1410, 1420, 1430, 1440, 1450, 1460, 1470, 1480, 1490,
        2001400, 2001410, 2001420, 2001430, 2001450, 2001480, 2001600]],
      ["drawstring", "unspecified", [1500, 1510, 1520, 1530, 1540, 1550, 1560, 1590,
        2001500, 2001510, 2001520, 2001530, 2001550]],
      ["sorcery", "right", [4460, 4490, 4660]],
      ["incantation", "right", [6250, 6320, 6770, 6960, 6970, 7230]],
    ] as const) {
      for (const id of ids) {
        const owner = "er:goods:" + id;
        seen.add(owner);
        expect(enchantmentGroup(owner), owner).toBe(group);
        expect(valid({ ...page, entity_id: owner, hand }, undefined, owner), owner).toBe(true);
        for (const wrong of [null, "left", hand === "right" ? "unspecified" : "right"]) {
          expect(valid({ ...page, entity_id: owner, hand: wrong }, undefined, owner), owner).toBe(false);
        }
      }
    }
    expect(seen.size).toBe(39);
    expect(enchantmentCount).toBe(seen.size);
  });

  it("拒绝盾牌附魔、弹药、相邻编号和非规范键", () => {
    for (const owner of [
      "er:goods:1690", "er:goods:4470", "er:goods:6740", "er:goods:2007010", "er:goods:1570", "er:goods:2001540",
      "er:weapon:50110000", "er:weapon:30030000", "er:goods:01400", "er:goods:1400 ", "constructor", "__proto__",
    ]) {
      expect(enchantmentGroup(owner), owner).toBeUndefined();
      for (const hand of ["unspecified", "right"]) {
        expect(valid({ ...page, entity_id: owner, hand }, undefined, owner), owner).toBe(false);
      }
    }
    expect(matchesEnchantableWeapons(page, "convergence", grease, build, { limit: 3 })).toBe(false);
    expect(valid({ ...page, items: [{ ...sword, weapon_type: null }], weapon_types: [] })).toBe(true);
  });

  it("preserves all filter choices while limiting the rows to the exact requested configuration", () => {
    const heavy = { ...page, items: [{ ...sword, affinities: ["heavy"] }] };
    const query = { limit: 3, affinity: "heavy", weaponType: 5 };
    expect(valid(heavy, query)).toBe(true);
    expect(valid(page, query)).toBe(false);
    expect(valid(heavy, { ...query, affinity: "standard" })).toBe(false);
    expect(valid(heavy, { ...query, weaponType: 0 })).toBe(false);
    const empty = { ...page, availability: "empty", total: 0, items: [] };
    expect(valid(empty, { ...query, affinity: "fire" })).toBe(true);
    expect(valid(empty)).toBe(false);
    expect(valid({ ...empty, affinities: [], weapon_types: [] })).toBe(true);
    expect(valid({ ...empty, source_revision: null }, query)).toBe(false);
  });

  it("accepts only a fully redacted unavailable response", () => {
    for (const availability of ["no_data", "not_applicable"]) {
      const unavailable = { ...page, availability, hand: null, source_revision: null, game_version: null,
        total: 0, items: [], affinities: [], weapon_types: [] };
      expect(valid(unavailable)).toBe(true);
      for (const key of ["items", "total", "source_revision", "game_version", "hand", "affinities", "weapon_types"] as const) {
        expect(valid({ ...unavailable, [key]: page[key] })).toBe(false);
      }
      expect(valid({ ...unavailable, next_cursor: "more" })).toBe(false);
    }
  });

  it("rejects missing evidence, crossed versions and non-weapon or mismatched member links", () => {
    for (const change of [
      { dataset_id: "guide" }, { build_id: "old" }, { entity_id: spell }, { game_version: "1.17" },
      { context: "pvp" }, { upgrade_level: 1 }, { source_revision: "unknown" }, { availability: "partial" },
      { weapon_types: [true] }, { weapon_types: [5, 5] }, { weapon_types: [1] }, { affinities: ["standard"] },
      { affinities: ["standard", "heavy", "heavy"] }, { items: [sword, sword], total: 2 },
    ]) expect(valid({ ...page, ...change })).toBe(false);
    for (const change of [
      { member_id: "er:weapon:3000001" }, { entity_type: "shield" }, { name: "" }, { name_en: "x://other" },
      { entity_id: "er:goods:1", member_id: "er:goods:1" }, { affinities: [] }, { affinities: ["unknown"] },
      { affinities: ["standard", "standard"] }, { weapon_type: 1 }, { weapon_type: false },
    ]) expect(valid({ ...page, items: [{ ...sword, ...change }] })).toBe(false);
  });

  it("uses article counts for short lists and rejects impossible or repeating cursors", () => {
    const first = { ...page, total: 2, next_cursor: "next-page" };
    expect(valid(first, { limit: 1 })).toBe(true);
    expect(valid({ ...first, next_cursor: null }, { limit: 1, cursor: "next-page" })).toBe(true);
    expect(valid(first, { limit: 1, cursor: "next-page" })).toBe(false);
    expect(valid(page, { limit: 1, cursor: "past-end" })).toBe(false);
    expect(valid({ ...page, total: 4 }, { limit: 2, cursor: "short-last-page" })).toBe(false);
    expect(valid(first, { limit: 2 })).toBe(false);
    expect(valid({ ...first, next_cursor: null }, { limit: 1 })).toBe(false);
    expect(valid({ ...first, next_cursor: "a/b" }, { limit: 1 })).toBe(false);
    for (const query of [{ limit: 0 }, { limit: 51 }, { limit: 1, affinity: "bad" },
      { limit: 1, weaponType: 256 }, { limit: 1, cursor: "" }]) expect(valid(page, query)).toBe(false);
  });
});
