import { describe, expect, it, vi } from "vitest";

import { applyRouteRedirect, datasetComparisonHash, entryHash, resolveRoute } from "./router";

describe("hash router", () => {
  it.each([
    ["#/search", "search"],
    ["#/topic/remembrances", "topic"],
    ["#/topic/quest-choices?kind=failure", "topic"],
    ["#/topic/unknown", "not-found"],
    ["#/integrations", "integrations"],
    ["#/characters", "not-found"],
    ["#/settings", "integrations"],
    ["#/entry/er%3Aweapon%3A9060000", "entry"],
    ["#/dataset-comparisons/er%3Aweapon%3A9060000", "dataset-comparisons"],
    ["#/dataset-comparisons/%", "not-found"],
    ["#/dataset-comparisons/", "not-found"],
    ["#/missing", "not-found"],
  ])("resolves %s", (hash, kind) => {
    expect(resolveRoute(hash).route.kind).toBe(kind);
  });

  it("preserves query state and decoded entry IDs", () => {
    const route = resolveRoute("#/entry/er%3Anpc%3A100?q=%E6%9C%88%E9%9A%90").route;
    expect(route.kind).toBe("entry");
    if (route.kind !== "entry") throw new Error("expected entry route");
    expect(route.entityId).toBe("er:npc:100");
    expect(route.query.get("q")).toBe("月隐");
  });

  it("redirects the legacy entity hash without losing the stable ID", () => {
    const resolution = resolveRoute("#entity/er%3Anpc%3A100?context=pve");
    expect(resolution.redirectTo).toBe("#/entry/er%3Anpc%3A100?context=pve");
    const replaceState = vi.fn();
    applyRouteRedirect(
      resolution,
      { pathname: "/ui/", search: "" } as Location,
      { replaceState } as unknown as History,
    );
    expect(replaceState).toHaveBeenCalledWith(null, "", "/ui/#/entry/er%3Anpc%3A100?context=pve");
  });

  it("redirects the legacy settings hash into the chat settings drawer", () => {
    const resolution = resolveRoute("#/settings");
    expect(resolution.route.kind).toBe("integrations");
    expect(resolution.route.query.get("settings")).toBe("1");
    expect(resolution.redirectTo).toBe("#/integrations?settings=1");
  });

  it("encodes entry IDs instead of interpolating unsafe fragments", () => {
    expect(entryHash("er:npc:100/a#b")).toBe("#/entry/er%3Anpc%3A100%2Fa%23b");
  });

  it("round-trips comparison entry IDs and the reviewed entry's return configuration", () => {
    const id = "er:weapon:100/a#b?";
    const route = resolveRoute(datasetComparisonHash(id, new URLSearchParams("upgrade=4&affinity=cold"))).route;
    expect(route).toMatchObject({ kind: "dataset-comparisons", entityId: id });
    expect(route.query.get("affinity")).toBe("cold");
    expect(route.query.get("upgrade")).toBe("4");
  });
});
