import { describe, expect, it } from "vitest";
import { changeSearchScope, datasetContext, entryOwner, restoreAddress, scopedEntryHash } from "./atlas-navigation";
import { resolveRoute } from "./router";

const entry = (hash: string) => {
  const { route } = resolveRoute(hash);
  if (route.kind !== "entry") throw Error("Expected an entry");
  return route;
};

describe("atlas navigation", () => {
  it("keeps the owner when the base game is the second selected dataset", () => {
    const scope = datasetContext(new URLSearchParams("dataset=eldenring&datasets=convergence,eldenring"), []);
    expect(scope.ids).toEqual(["convergence", "eldenring"]);
    expect(scope.owner).toBe("eldenring");
    const link = restoreAddress(scope.ids, {
      selection: scope.selection, owner: "eldenring", hash: "#/search?q=sword&page.convergence=3", position: null,
    });
    const url = new URL(link, "https://example.invalid");
    expect(url.searchParams.get("dataset")).toBe("eldenring");
    expect(url.searchParams.get("datasets")).toBe("convergence,eldenring");
    expect(url.hash).toBe("#/search?q=sword&page.convergence=3");
  });

  it("protects foreign entry IDs on reload and reverses the marker on return", () => {
    const original = entry("#/entry/weapon%3A1?upgrade=4");
    const blocked = entry(scopedEntryHash(original, "convergence", "eldenring"));
    expect(entryOwner(blocked, null, "eldenring")).toBe("convergence");
    expect(entryOwner(blocked, { p10EntryDataset: "eldenring" }, "eldenring")).toBe("convergence");
    expect(scopedEntryHash(blocked, "convergence", "convergence")).toBe("#/entry/weapon%3A1?upgrade=4");
    expect(entryOwner(original, { p10EntryDataset: "base" }, "convergence")).toBe("eldenring");
  });

  it("clears only old pagination, group and implicit change filters on widening a search", () => {
    const query = new URLSearchParams("q=moon&scope=dlc&mod_diff=changed&page.convergence=3&sort=name_asc&show=convergence&offset=7&cursor=a");
    expect(changeSearchScope(query, ["convergence", "eldenring"], undefined, true)).toEqual({
      hash: "#/search?q=moon&scope=dlc&sort=name_asc", defaultDiff: false,
    });
    expect(changeSearchScope(query, ["convergence", "eldenring"], undefined, false).hash).toContain("mod_diff=changed");
    expect(query.get("cursor")).toBe("a");
  });

  it("retains the player's query but removes unsupported parameters in one guide", () => {
    const guide = { id: "clever-guide", label: "Clever", available: true, scope: "excerpt" } as const;
    const query = new URLSearchParams("q=spear&scope=dlc&mode=semantic&mod_diff=changed&stat_min=42");
    expect(changeSearchScope(query, [guide.id], guide, false).hash).toBe("#/search?q=spear");
  });

  it("keeps name search on a text guide and rejects ambiguous or disabled modes", () => {
    const guide = { id: "clever-guide", label: "Clever", available: true, scope: "excerpt" } as const;
    const switchToGuide = (mode: string) =>
      changeSearchScope(new URLSearchParams("q=spear&mode=" + mode), [guide.id], guide, false).hash;
    expect(switchToGuide("name")).toBe("#/search?q=spear&mode=name");
    for (const mode of ["visual", "name&mode=visual", "", "unknown"]) {
      expect(switchToGuide(mode)).toBe("#/search?q=spear");
    }
  });
});
