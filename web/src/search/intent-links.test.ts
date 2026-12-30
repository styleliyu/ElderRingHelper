import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { PlayerSearchResult } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash, relationRecord, resolveRoute, selectionHref } from "../router";
import { SavedLibrary } from "../saved";
import { intentLink } from "./intent-links";
import { mountMultiSearchPage } from "./multi";
import { createGroup, renderGroupPage } from "./multi-results";
import { mountSearchPage, renderSearchResult } from "./page";

const person: PlayerSearchResult = {
  group_id: "person", entity_id: "er:npc:2", article_entity_id: "er:npc:1",
  entity_type: "character", display_name: "军师", hit_channels: ["questline"],
};
const weapon: PlayerSearchResult = {
  group_id: "weapon", entity_id: "er:weapon:1", entity_type: "weapon",
  display_name: "试剑", hit_channels: ["exact", "structured"],
};
const grace: PlayerSearchResult = {
  group_id: "altus", entity_id: "er:place:630009", article_entity_id: "er:place:63000",
  entity_type: "location", display_name: "亚坛高原", name_en: "Altus Plateau",
  disambiguation_hint: "赐福", disambiguation_hint_en: "Site of Grace",
  hit_channels: ["exact", "structured"], intent_section: "geography",
};
const plateau: PlayerSearchResult = {
  ...grace, intent_section: undefined, entity_id: "er:place:10670613",
  disambiguation_hint: "区域", disambiguation_hint_en: "Area",
  place_variants: [
    { entity_id: grace.article_entity_id!, kind: "region" },
    { entity_id: grace.entity_id, kind: "grace" },
  ],
};
const step: PlayerSearchResult = {
  ...person, intent_section: "questline",
  intent_quest_stage: { stage_id: "er:quest:example:stage:s99", display_order: 9 },
};
const target = "anchor=quest-stage-er%3Aquest%3Aexample%3Astage%3As99";
const relation: PlayerSearchResult = {
  ...person, hit_channels: ["structured"], intent_section: "relationship_summary",
  intent_relation: { relationship_id: "rel:knight:serves:queen", build_id: "p5-test" },
};
const relationTarget = "anchor=section-relations&relation=rel%3Aknight%3Aserves%3Aqueen&edition=p5-test";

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
  it("links to other verified roles without replacing the folded title or duplicating its area", () => {
    const card = renderSearchResult(plateau, undefined, "eldenring");
    expect(card.querySelector<HTMLAnchorElement>(".result-link")?.hash).toBe(entryHash(grace.article_entity_id!));
    const links = card.querySelectorAll<HTMLAnchorElement>(".place-variants a");
    expect(links).toHaveLength(1);
    expect(links.item(0).hash).toBe(entryHash(grace.entity_id));
    expect(links.item(0).textContent).toBe("赐福 →");
    expect(card.querySelector("[aria-current]")).toBeNull();
    expect(renderSearchResult(plateau, undefined, "convergence").querySelector(".place-variants")).toBeNull();
    for (const invalid of [
      { hit_channels: ["exact", "fuzzy"] }, { entity_type: "item" }, { intent_section: "geography" as const },
      { article_entity_id: "er:place:1" }, { place_variants: plateau.place_variants?.slice(1) },
    ]) {
      expect(renderSearchResult({ ...plateau, ...invalid }, undefined, "eldenring").querySelector(".place-variants")).toBeNull();
    }
  });

  it.each(["zh", "en"] as const)("lands at the matched place member's heading in %s", locale => {
    setLocale(locale, false);
    expect(rendered(grace)).toEqual({
      href: "#/entry/er%3Aplace%3A630009", owner: grace.article_entity_id,
      label: locale === "zh" ? "查看此地点" : "View this place",
    });
    expect(rendered(grace, false).href).toBe("#/entry/er%3Aplace%3A63000");
    expect(rendered({ ...grace, intent_section: undefined }).href).toBe("#/entry/er%3Aplace%3A63000");
  });

  it("requires an exact place member and a valid folded owner for geography", () => {
    for (const changes of [
      { entity_type: "item" }, { hit_channels: undefined }, { hit_channels: [] }, { hit_channels: ["structured"] },
      { hit_channels: ["exact", "fuzzy"] }, { article_entity_id: "er:weapon:1" },
      { entity_id: "er:npc:1" }, { entity_id: "er:place:0" }, { entity_id: "er:place:012" },
      { entity_id: "er:place:123456789012345678901" }, { entity_id: "er:place:12?anchor=section-overview" },
    ]) {
      expect(intentLink({ ...grace, ...changes })).toBeUndefined();
    }
    for (const invalid of [{ entity_id: [grace.entity_id] }, { hit_channels: "exact" }, { hit_channels: {} }]) {
      expect(intentLink({ ...grace, ...invalid } as unknown as PlayerSearchResult)).toBeUndefined();
    }
  });

  it.each(["verified", "fuzzy", "weak", "degraded", "ordinary", "other library", "unscoped", "conflict"])(
    "handles a role on an ambiguous place title (%s)", async variant => {
      const api = new ApiClient({ mode: "fixture", datasetId: variant === "other library" ? "convergence" : "eldenring" });
      const item = { ...grace, hit_channels: variant === "fuzzy" ? ["exact", "fuzzy"] : ["exact"] };
      if (variant === "ordinary") delete item.intent_section;
      const weak = variant === "weak";
      vi.spyOn(api, "search").mockResolvedValue({
        schema_version: "1", build_id: "test", status: "ambiguous",
        facet_scope: variant === "unscoped" ? "unavailable" : "strong_matches",
        query_conditions: { issues: variant === "conflict" ? ["conflicting roles"] : [] },
        total: weak ? 0 : 1, weak_results: weak ? [item] : [],
        groups: weak ? [] : [{ name: "location", total: 1, results: [item] }],
        degraded_reason: variant === "degraded" ? "unavailable" : null,
      });
      const host = document.createElement("main");
      document.body.append(host);
      const stop = mountSearchPage(host, {
        api, query: new URLSearchParams({ q: "亚坛高原赐福" }), navigate: vi.fn(),
        currentUrl: () => "http://localhost/ui/#/search",
      });
      try {
        await vi.waitFor(() => expect(host.querySelector(".result-link")).not.toBeNull());
        const link = host.querySelector<HTMLAnchorElement>(".result-link")!;
        expect(link.hash).toBe(entryHash(variant === "verified" ? grace.entity_id : grace.article_entity_id!));
        expect(host.querySelectorAll(".result-intent-section")).toHaveLength(variant === "verified" ? 1 : 0);
      } finally {
        stop();
        host.remove();
      }
    },
  );

  it.each([[false, false], [true, false], [false, true]])(
    "preserves the selected libraries on place links (plain title %s, ambiguous %s)", async (plain, ambiguous) => {
    const ids = ["convergence", "eldenring"];
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "forDataset").mockImplementation(datasetId => {
      const local = new ApiClient({ mode: "fixture", datasetId });
      const result = plain ? plateau : datasetId === "eldenring" ? grace : { ...grace, intent_section: undefined };
      vi.spyOn(local, "search").mockResolvedValue({
        schema_version: "1", build_id: "test", status: ambiguous ? "ambiguous" : "ok",
        total: 1, weak_results: [], facet_scope: "strong_matches",
        groups: [{ name: "location", total: 1, results: [result] }],
      });
      return local;
    });
    const host = document.createElement("main");
    document.body.append(host);
    const stop = mountMultiSearchPage(host, {
      api, choices: ids.map(id => ({ id, label: id, available: true })), query: new URLSearchParams({ q: plain ? "亚坛高原" : "亚坛高原赐福" }),
      navigate: () => {}, replaceNavigate: () => {}, currentUrl: () => location.href,
      library: new SavedLibrary(), resultActions: () => () => document.createElement("button"),
      entryHref: (dataset, id) => selectionHref(dataset, ids, entryHash(id)),
      readPosition: () => null, writePosition: () => {},
    });
    try {
      await vi.waitFor(() => expect(host.querySelectorAll(".multi-group .result-link")).toHaveLength(2));
      for (const id of ids) {
        const link = host.querySelector<HTMLAnchorElement>(`.multi-group[data-dataset-id="${id}"] .result-link`)!;
        const url = new URL(link.href);
        expect(url.searchParams.get("dataset")).toBe(id);
        expect(url.searchParams.get("datasets")).toBe(ids.join(","));
        expect(url.hash).toBe(!plain && id === "eldenring" ? "#/entry/er%3Aplace%3A630009" : "#/entry/er%3Aplace%3A63000");
      }
      if (plain) {
        const links = host.querySelectorAll<HTMLAnchorElement>(".multi-group .place-variants a");
        expect(links).toHaveLength(1);
        const url = new URL(links.item(0).href);
        expect(url.searchParams.get("dataset")).toBe("eldenring");
        expect(url.searchParams.get("datasets")).toBe(ids.join(","));
        expect(url.hash).toBe(entryHash(grace.entity_id));
      }
    } finally {
      stop();
      host.remove();
    }
  });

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

  it.each(["zh", "en"] as const)("preserves an exact relationship on its matched member in %s", locale => {
    setLocale(locale, false);
    const { href, label, owner } = rendered(relation);
    expect({ href, label, owner }).toEqual({
      href: "#/entry/er%3Anpc%3A2?" + relationTarget, owner: person.article_entity_id,
      label: locale === "zh" ? "查看这条关系" : "View this relationship",
    });
    const route = resolveRoute(href).route;
    if (route.kind !== "entry") throw new Error("expected article");
    expect(relationRecord(route.query)).toEqual({ id: "rel:knight:serves:queen", build: "p5-test" });
    expect(rendered(relation, false).href).toBe("#/entry/er%3Anpc%3A1");
    expect(rendered({ ...relation, hit_channels: ["fuzzy"] }).label).toBeUndefined();
  });

  it("falls back to the ordinary graph on malformed or ambiguous targets", () => {
    for (const [id, build] of [
      ["rel:a&edition=other", "p5-test"], ["other", "p5-test"], ["rel:", "p5-test"],
      ["rel:serves", "../x"], ["rel:serves", ""], ["rel:serves", "x".repeat(97)],
    ] as const) {
      const hit = { ...relation, intent_relation: { relationship_id: id, build_id: build } };
      expect(rendered(hit).href).toBe("#/entry/er%3Anpc%3A2?anchor=section-relations");
    }
    for (const extra of ["&edition=other", "&relation=rel:two", "&anchor=section-overview"]) {
      expect(relationRecord(new URLSearchParams(relationTarget + extra))).toBeUndefined();
    }
    expect(relationRecord(new URLSearchParams(relationTarget.replace("relations", "acquisition")))).toBeUndefined();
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
    ["eldenring", relation, relationTarget],
    ["eldenring", grace, undefined],
  ] as const)("retains the group, member and optional anchor during multi-dataset link rewriting for %s", (id, hit, anchor) => {
    const group = createGroup({ id, label: id, available: true }, () => {}, () => {});
    renderGroupPage(group, {
      kind: "search",
      data: {
        schema_version: "1", build_id: "mod-version", status: "ok", total: 1,
        groups: [{ name: hit.entity_type, total: 1, results: [hit] }],
        weak_results: [{ ...weapon, intent_section: "acquisition" }],
      },
    }, { page: 2, go: () => {}, findText: () => {}, actions: () => document.createElement("button") });
    const links = group.body.querySelectorAll<HTMLAnchorElement>(".result-link");
    expect(links[0]?.dataset.datasetId).toBe(id);
    expect(links[0]?.dataset.entityId).toBe(hit.entity_id);
    expect(links[0]?.dataset.configuration).toBe(anchor);
    expect(links[0]?.hash).toBe(rendered(hit).href);
    expect(links[1]?.dataset.configuration).toBeUndefined();
  });
});
