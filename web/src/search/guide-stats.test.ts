import { describe, expect, it } from "vitest";
import { changeSearchScope } from "../atlas-navigation";
import type { DatasetChoice } from "../api/types";
import { guideQuery } from "../datasets";
import { unsupportedFilter } from "./multi-state";
import { parseSearchState } from "./state";

const guide: DatasetChoice = {
  id: "sample-guide", available: true, label: "Sample", scope: "excerpt",
  mod_collection: { items: 2, with_facts: 2, with_stats: 2, illustrated: 0 },
  catalog_summary: {
    total: 2, illustrated: 0, category_counts: { all: 2 }, type_counts: { armor: 1, weapon: 1 },
    numeric_fields: { weapon: ["requirements.dexterity", "fp_cost"], armor: ["weight"] },
    category_labels: {}, facets: {}, mod_diff_applicable: false,
  },
};

const withStats = (...fields: string[]) => {
  const query = new URLSearchParams();
  for (const field of fields) query.append("numeric", JSON.stringify({ field, operator: "lt", value: 18 }));
  return query;
};

describe("reviewed numeric fields", () => {
  it("keeps multiple conditions on links into a supported guide and drops game-only context", () => {
    const query = withStats("requirements.dexterity", "fp_cost");
    query.set("scope", "dlc");
    query.set("context", "pve");
    query.set("offset", "24");
    const adjusted = guideQuery(query, guide);
    expect(adjusted.getAll("numeric")).toEqual(query.getAll("numeric"));
    expect(Array.from(adjusted.keys())).toEqual(["numeric", "numeric"]);
    expect(changeSearchScope(query, [guide.id], guide, false).hash).toBe("#/search?" + adjusted);
    expect(guideQuery(query, { ...guide, mod_collection: undefined }).size).toBe(0);
  });

  it("does not combine fields from separate item types to advertise an impossible filter", () => {
    const state = parseSearchState(withStats("requirements.dexterity", "fp_cost"));
    expect(unsupportedFilter(guide, state)).toBeUndefined();
    expect(unsupportedFilter(guide, { ...state, entityTypes: ["armor"] })).toBeTruthy();
    expect(unsupportedFilter(guide, { ...state, statContext: "pvp" })).toBeTruthy();
    expect(unsupportedFilter(guide, parseSearchState(withStats("weight", "fp_cost")))).toBeTruthy();
    expect(unsupportedFilter(guide, parseSearchState(withStats("requirements.intelligence")))).toBeTruthy();
    expect(unsupportedFilter({ ...guide, mod_collection: undefined }, state)).toBeTruthy();
  });
});
