import { afterEach, describe, expect, it } from "vitest";
import type { MatchedConfiguration, PlayerSearchResult } from "../api/types";
import { setLocale } from "../i18n";
import { configurationHash, matchingConfigurations } from "./configurations";

const result: PlayerSearchResult = {
  display_name: "试剑", group_id: "weapon", entity_type: "weapon",
  article_entity_id: "er:weapon:1", entity_id: "er:weapon:2",
};
const form: MatchedConfiguration = {
  context: "shared", entity_id: result.entity_id, upgrade_level: 12, affinity: null, form_affinity: "heavy",
};

afterEach(() => setLocale("zh", false));

describe("opening the exact search configuration", () => {
  it.each(["zh", "en"] as const)("retains the matched Mod member without overwriting the null fact in %s", locale => {
    setLocale(locale, false);
    const node = matchingConfigurations({ ...result, matching_configurations: [form] });
    const link = node.querySelector("a");
    expect(link?.hash).toBe("#/entry/er%3Aweapon%3A2?context=shared&upgrade=12&affinity=heavy");
    expect(link?.textContent).toContain(locale === "zh" ? "厚重 +12" : "Heavy +12");
    expect(form.affinity).toBeNull();
  });

  it("allows an explicit +0 on the canonical configuration", () => {
    const row = { entity_id: result.article_entity_id!, context: "pve", affinity: "standard", upgrade_level: 0 };
    expect(configurationHash(result, row)).toBe("#/entry/er%3Aweapon%3A1?context=pve&upgrade=0&affinity=standard");
  });

  it.each([
    { entity_id: "er:weapon:1" }, { entity_id: "er:weapon:3" }, { context: "invalid" },
    { affinity: "cold" }, { form_affinity: "toString" }, { form_affinity: null },
    { upgrade_level: null }, { upgrade_level: -1 }, { upgrade_level: 12.2 }, { upgrade_level: 26 },
  ])("keeps incomplete or conflicting evidence as text %o", patch => {
    const row = { ...form, ...patch };
    expect(configurationHash(result, row)).toBeUndefined();
    expect(matchingConfigurations({ ...result, matching_configurations: [row] }).querySelector("a")).toBeNull();
  });
});
