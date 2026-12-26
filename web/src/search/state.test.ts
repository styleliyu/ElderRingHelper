import { describe, expect, it } from "vitest";

import { parseSearchState, searchHash, serializeSearchState, toSearchRequest, validateSearchState } from "./state";

describe("catalog name queries", () => {
  it("round trips name pages and drops incompatible ranking and cursor flags", () => {
    const state = parseSearchState(new URLSearchParams(
      "q=Blue+Sword&mode=name&offset=90&sort=name_asc&all=1&auto=0&ignore=condition&cursor=stale",
    ));
    expect(state.nameOnly).toBe(true);
    expect(state.requireAllTerms).toBe(false);
    expect(searchHash(state)).toBe("#/search?q=Blue+Sword&mode=name&sort=name_asc&offset=90");
  });

  it("keeps catalog facets and reports unsupported advanced conditions before navigating", () => {
    const state = parseSearchState(new URLSearchParams("mode=name&q=Blue&type=weapon&illustrated=1"));
    expect(validateSearchState(state)).toBeNull();
    expect(validateSearchState({ ...state, query: "月".repeat(201) })).toBeTruthy();
    expect(validateSearchState({ ...state, statContext: "pvp" })).toBeTruthy();
    expect(validateSearchState({ ...state, filters: { theme: "Frost" } })).toBeTruthy();
  });
});

describe("search URL state", () => {
  it("round-trips business state without unrelated or evidence fields", () => {
    const input = new URLSearchParams(
      "q=%E6%9A%97%E6%9C%88&type=weapon&type=sorcery&scope=dlc&context=pvp&all=1&region=%E6%B9%96%E4%B9%8B%E5%88%A9%E8%80%B6&stat_field=attack&stat_min=12&stat_max=30&cursor=opaque&fixture=states&evidence=secret",
    );
    const state = parseSearchState(input);
    const serialized = serializeSearchState(state);

    expect(serialized.getAll("type")).toEqual(["sorcery", "weapon"]);
    expect(serialized.get("fixture")).toBeNull();
    expect(serialized.get("evidence")).toBeNull();
    expect(parseSearchState(serialized)).toEqual(state);
    expect(searchHash(state)).toContain("cursor=opaque");
  });

  it("ignores invalid enums and numbers while preserving valid filters", () => {
    const state = parseSearchState(new URLSearchParams("q=test&type=unknown&scope=nope&stat_min=NaN&theme=moon"));
    expect(state.entityTypes).toEqual([]);
    expect(state.contentScope).toBe("all");
    expect(state.filters).toEqual({ theme: "moon" });
    expect(toSearchRequest(state)).toMatchObject({ query: "test", filters: { theme: "moon" } });
  });
});
