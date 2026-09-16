import { describe, expect, it } from "vitest";

import { detailHash, parseDetailState, serializeDetailState, toDetailRequestQuery, validateDetailState } from "./state";

describe("entry detail URL state", () => {
  it("round-trips only shareable player controls", () => {
    const state = parseDetailState(new URLSearchParams("version=1.16&context=pve&upgrade=10&affinity=keen&schema=debug"));
    expect(state).toEqual({ gameVersion: "1.16", context: "pve", upgradeLevel: 10, affinity: "keen" });
    expect(serializeDetailState(state).toString()).toBe("version=1.16&context=pve&upgrade=10&affinity=keen");
    expect(detailHash("er:weapon:moon/a", state)).toContain("er%3Aweapon%3Amoon%2Fa");
  });

  it("maps friendly URL names to the REST query contract", () => {
    const state = parseDetailState(new URLSearchParams("version=1.16&context=pvp&upgrade=0&affinity=standard"));
    expect(toDetailRequestQuery(state).toString()).toBe("game_version=1.16&context=pvp&upgrade_level=0&affinity=standard");
  });

  it("drops invalid values and validates bounded upgrades", () => {
    expect(parseDetailState(new URLSearchParams("context=raw&upgrade=-1"))).toMatchObject({ context: "", upgradeLevel: null });
    expect(validateDetailState({ gameVersion: "", context: "", upgradeLevel: 26, affinity: "" })).toContain("0 到 25");
  });
});
