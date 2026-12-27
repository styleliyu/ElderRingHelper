import { afterEach, describe, expect, it } from "vitest";
import type { PlayerSearchResult } from "../api/types";
import { setLocale } from "../i18n";
import { intentLink } from "./intent-links";
import { createGroup, renderGroupPage } from "./multi-results";
import { renderSearchResult } from "./page";

const person: PlayerSearchResult = {
  group_id: "person", entity_id: "er:npc:2", article_entity_id: "er:npc:1",
  entity_type: "character", display_name: "军师", hit_channels: ["questline"],
};
const weapon: PlayerSearchResult = {
  group_id: "weapon", entity_id: "er:weapon:1", entity_type: "weapon",
  display_name: "试剑", hit_channels: ["exact", "structured"],
};
const step: PlayerSearchResult = {
  ...person, intent_section: "questline",
  intent_quest_stage: { stage_id: "er:quest:example:stage:s99", display_order: 9 },
};
const target = "anchor=quest-stage-er%3Aquest%3Aexample%3Astage%3As99";

afterEach(() => setLocale("zh", false));

function rendered(result: PlayerSearchResult, strong = true) {
  const card = renderSearchResult(result, undefined, "eldenring", undefined, strong);
  return {
    href: card.querySelector<HTMLAnchorElement>(".result-link")!.hash,
    label: card.querySelector(".result-intent-section")?.textContent,
    owner: card.dataset.articleId,
  };
}

describe("verified intent sections", () => {
  it.each(["zh", "en"] as const)("visits the evidenced member, retaining the folded result in %s", locale => {
    setLocale(locale, false);
    expect(rendered({ ...person, intent_section: "relationship_summary" })).toEqual({
      href: "#/entry/er%3Anpc%3A2?anchor=section-relations",
      label: locale === "zh" ? "查看人物关系" : "View relationships", owner: person.article_entity_id,
    });
    expect(rendered({ ...person, intent_section: "questline" }).href)
      .toBe("#/entry/er%3Anpc%3A2?anchor=section-questline");
    expect(rendered({ ...weapon, intent_section: "acquisition" }).href)
      .toBe("#/entry/er%3Aweapon%3A1?anchor=section-acquisition");
  });

  it("never infers an anchor from a channel or a weak match", () => {
    expect(rendered(weapon).href).toBe("#/entry/er%3Aweapon%3A1");
    for (const target of [
      rendered(person), rendered({ ...person, intent_section: "questline" }, false),
      rendered({ ...person, intent_section: "questline", hit_channels: ["fuzzy"] }),
    ]) {
      expect(target.href).toBe("#/entry/er%3Anpc%3A1");
      expect(target.label).toBeUndefined();
    }
    expect(intentLink({ ...weapon, intent_section: "relationship_summary" })).toBeUndefined();
    expect(intentLink({ ...person, intent_section: "questline&other=1" } as unknown as PlayerSearchResult)).toBeUndefined();
  });

  it("opens relationships only when the verified Boss member carries a chapter hint", () => {
    const boss = { ...person, entity_type: "boss", hit_channels: ["structured"] };
    expect(rendered(boss).href).toBe("#/entry/er%3Anpc%3A1");
    expect(rendered({ ...boss, intent_section: "relationship_summary" }).href)
      .toBe("#/entry/er%3Anpc%3A2?anchor=section-relations");
    expect(rendered({ ...boss, intent_section: "relationship_summary" }, false).href)
      .toBe("#/entry/er%3Anpc%3A1");
    expect(intentLink({ ...boss, intent_section: "questline" })).toBeUndefined();
  });

  it.each(["zh", "en"] as const)("retains the real stage ID and reader's step number in %s", locale => {
    setLocale(locale, false);
    expect(rendered(step)).toEqual({
      href: "#/entry/er%3Anpc%3A2?" + target, owner: person.article_entity_id,
      label: locale === "zh" ? "查看支线第 9 步" : "View quest step 9",
    });
    expect(rendered(step, false).href).toBe("#/entry/er%3Anpc%3A1");
  });

  it("does not invent or redirect malformed steps", () => {
    const details = step.intent_quest_stage!;
    for (const changes of [
      { entity_id: "other:npc:2" }, { entity_type: "boss" }, { hit_channels: ["exact"] },
      { intent_quest_stage: { ...details, display_order: 0 } },
      { intent_quest_stage: { ...details, display_order: 1.5 } },
      { intent_quest_stage: { ...details, stage_id: "er:quest:example:stage:s99&next=1" } },
      { intent_quest_stage: { ...details, stage_id: "er:quest:example:s99" } },
    ]) {
      expect(intentLink({ ...step, ...changes })).toBeUndefined();
    }
  });

  it("keeps a verified configuration and its selected axes ahead of a conflicting hint", () => {
    const hit: PlayerSearchResult = {
      ...weapon, intent_section: "acquisition",
      matching_configurations: [{ entity_id: weapon.entity_id, context: "pve", affinity: "heavy", upgrade_level: 12 }],
    };
    expect(rendered(hit).href).toBe("#/entry/er%3Aweapon%3A1?context=pve&upgrade=12&affinity=heavy");
    expect(rendered(hit).label).toBeUndefined();
  });

  it.each([
    ["convergence", { ...person, intent_section: "questline" }, "anchor=section-questline"],
    ["eldenring", step, target],
  ] as const)("retains the group, member and anchor during multi-dataset link rewriting for %s", (id, hit, anchor) => {
    const group = createGroup({ id, label: id, available: true }, () => {}, () => {});
    renderGroupPage(group, {
      kind: "search",
      data: {
        schema_version: "1", build_id: "mod-version", status: "ok", total: 1,
        groups: [{ name: "character", total: 1, results: [hit] }],
        weak_results: [{ ...weapon, intent_section: "acquisition" }],
      },
    }, { page: 2, go: () => {}, findText: () => {}, actions: () => document.createElement("button") });
    const links = group.body.querySelectorAll<HTMLAnchorElement>(".result-link");
    expect(links[0]?.dataset.datasetId).toBe(id);
    expect(links[0]?.dataset.entityId).toBe(person.entity_id);
    expect(links[0]?.dataset.configuration).toBe(anchor);
    expect(links[1]?.dataset.configuration).toBeUndefined();
  });
});
