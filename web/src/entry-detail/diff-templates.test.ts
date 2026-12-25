import { afterEach, expect, it } from "vitest";
import { setLocale } from "../i18n";
import { extractPublicDiffRows } from "./diff-view";

const item = (vanilla_value: unknown, mod_value: unknown, field = "passive_effect") => (
  { field, vanilla_value, mod_value }
);
const rows = (diff_items: unknown[]) => extractPublicDiffRows({
  kind: "dataset_diff", availability: "available", context: {}, source_refs: [], data: { diff_items },
});

afterEach(() => { setLocale("zh", false); });

it.each(["zh", "en"] as const)("cleans all known legacy effect placeholders before deduplication in %s", lang => {
  setLocale(lang, false);
  for (const status of ["bleed", "poison", "freeze", "disease", "madness", "sleep", "curse"]) {
    const token = "<?" + status + "ATKpwr?>";
    const result = rows([
      item("累积量表（" + token + "）", "大幅累积量表（" + token + "）", "EquipParamWeapon.spEffectMsgId0"),
      item("累积量表", "大幅累积量表"),
      item("Buildup 0", "Buildup 12 (" + token + ")"),
      item(0, 23, "status.bleed"),
    ]);
    expect(result).toHaveLength(3);
    expect(result[0]).toMatchObject({
      label: lang === "zh" ? "被动特效" : "Passive Effect", vanillaDisplay: "累积量表", modDisplay: "大幅累积量表",
    });
    expect(result[1]).toMatchObject({ vanillaDisplay: "Buildup 0", modDisplay: "Buildup 12" });
    expect(result[2]).toMatchObject({ vanillaDisplay: "0", modDisplay: "23" });
  }
});

it.each(["<?bleedATKpwr?>", "效果（<?newATKpwr?>）", "Effect <?unknown?>", "Effect &lt;?unknown?&gt;",
  "Effect <?unfinished", "Effect <?bleedATKpwr?> <?unmapped?>"])(
  "omits unresolved pairs without showing a spurious addition or removal for %s", bad => {
    expect(rows([
      item(bad, "Known"), item("Known", bad), item("First", bad, "description"),
      item(["First"], [bad], "effects"), { ...item("A", "B", "name_en"), delta: bad },
    ])).toEqual([]);
  },
);
