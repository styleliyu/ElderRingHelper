import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { DetailStat, EntryDetailResponse } from "../api/types";
import type { RemembranceTopic } from "../api/wiki-topics";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mechanics } from "./mechanic-evidence";
import { mountMechanicLinks } from "./mechanic-links";
import { confirmsDescription } from "./mechanic-load";

const build = "exe 2.7.1.0; Steam build 25080141";
const version = "1.17.1";
const parameter = { source_id: "local_regulation", kind: "fact" as const, game_version: build, revision: "sha256:" + "a".repeat(64) };
const shop = { source_id: "p10_archipelago_vanilla_tables", kind: "fact" as const, revision: "c".repeat(40) };
const rules = (key: string) => "er:mechanic:vanilla-" + key;
const exchanges = "remembrance-and-reinforcement";
const material = "er:goods:2002900";
const spell = "er:goods:2004700";

function page(id: string, type: string, subcategory = type): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1", profile: "local-full", status: "found", build_id: "build", data_version: "source",
    entry: { entity_id: id, entity_type: type, detail_kind: type, subcategory, name_zh: "示例词条", name_en: "Example",
      aliases: [], availability: "available", is_dlc: false },
    links: { self: "/detail", legacy_entity: "/entity" },
    sections: [{
      kind: "overview", availability: "available", context: { context: "shared", game_version: build },
      source_refs: [parameter], data: { description: "说明" },
    }],
  };
}

function rule(key: string) {
  const id = rules(key);
  const definition = mechanics.find(item => item.id === id)!;
  const result = page(id, "mechanic");
  result.sections = [{
    kind: "mechanic", availability: "available", context: { context: "shared", game_version: version },
    source_refs: definition.sources.map(source_id => ({ source_id, kind: "fact", revision: version, game_version: version })),
    data: { dataset_id: "eldenring", mode: "standard", evidence_level: key === "equip-load" ? "game_param" : "game_text",
      rules: Array.from({ length: definition.rules }, () => ({ title: "测试", description: "说明" })) },
  }];
  return result;
}

function exchange(slot = 101933, member = spell) {
  const result = page(spell, "sorcery");
  result.sections.push({
    kind: "acquisition", availability: "available", context: { context: "shared", game_version: build },
    source_refs: [parameter, shop],
    data: { records: [{ acquisition_type: "remembrance_exchange", acquisition_id: `p10-shop:${slot}:${member}`,
      requirements: [{ entity_id: material, quantity: 1 }, { currency: "runes", quantity: 1000 }], source_refs: [parameter, shop] }] },
  });
  return result;
}

function remembrance() {
  const detail = page(material, "consumable", "items.remembrances");
  detail.remembrance_rewards = [{ entity_id: spell, requirements: [
    { entity_id: material, quantity: 1, evidence_id: "EquipMtrlSetParam:123:1" },
  ], source_refs: [parameter, shop] }];
  return detail;
}

function topic(): RemembranceTopic {
  return {
    id: "remembrances", dataset_id: "eldenring", build_id: "build", total: 1, article_total: 2,
    relation_total: 1, availability: "available", items: [{
      entity_id: material, name: "示例材料", name_en: null, scope: "dlc", pending_custom_rewards: 1,
      rewards: [{ entity_id: spell, name: "示例奖励", name_en: null, scope: "dlc", entity_type: "sorcery",
        acquisitions: [{ member_id: spell, acquisition_id: "p10-shop:101933:" + spell,
          requirements: [{ entity_id: material, currency: null, quantity: 1 }, { entity_id: null, currency: "runes", quantity: 1000 }] }] }],
    }],
  };
}

function mount(detail: EntryDetailResponse, pages: EntryDetailResponse[], from: string | URLSearchParams = "", enabled = true, owner = "eldenring") {
  const root = document.createElement("div");
  for (const section of detail.sections) {
    const host = document.createElement("section");
    host.dataset.sectionKind = section.kind;
    root.append(host);
  }
  const api = new ApiClient({ datasetId: owner });
  const load = vi.spyOn(api, "entryDetail").mockImplementation(async id => {
    const result = pages.find(item => item.entry.entity_id === id);
    if (!result) throw new Error("not available");
    return result;
  });
  const readTopic = vi.spyOn(api, "readTopic").mockResolvedValue(topic());
  const abort = new AbortController();
  const query = typeof from === "string" ? new URLSearchParams({ from_entry: from }) : from;
  const actions = mountMechanicLinks(root, { api, detail, query, signal: abort.signal, linksAvailable: Promise.resolve(enabled) });
  const links = () => [...root.querySelectorAll<HTMLAnchorElement>(".mechanic-links--related a")].map(a => a.hash);
  return { links, root, actions, load, readTopic, abort, api };
}

const settle = () => new Promise<void>(resolve => setTimeout(resolve, 0));
afterEach(() => setLocale("zh", false));

describe("same-edition mechanic links", () => {
  it("confirms a sentence cue only in matching, locally sourced overview text", () => {
    const sample = page("er:goods:123", "spirit_ash");
    const overview = sample.sections[0]!;
    const cue = [5, 0xa430d84680aabd0bn] as const; // hello
    const text = "前文 hel\nlo 后文";
    sample.entry.description = text;
    overview.data!.description = text;
    expect(confirmsDescription(sample, cue)).toBe(false);
    const ref = { ...parameter, source_id: "local_game_zh_text" };
    overview.source_refs.push(ref);
    expect(confirmsDescription(sample, cue)).toBe(true);
    sample.entry.description = "前文 hello 后文";
    expect(confirmsDescription(sample, cue)).toBe(false);
    sample.entry.description = overview.data!.description = "前文 hullo 后文";
    expect(confirmsDescription(sample, cue)).toBe(false);
    sample.entry.description = overview.data!.description = text;
    ref.game_version = "other";
    expect(confirmsDescription(sample, cue)).toBe(false);
  });

  it("takes a reward or a material back to its own chapter and selects the checked Remembrance", async () => {
    for (const [source, anchor] of [[exchange(), "acquisition"], [remembrance(), "overview"]] as const) {
      const article = rule(exchanges);
      const before = mount(source, [article]);
      await settle();
      const id = source.entry.entity_id;
      expect(before.links()).toEqual([entryHash(article.entry.entity_id) + "?anchor=section-mechanic&from_entry="
        + encodeURIComponent(id) + "&from_build=build"]);
      expect(before.readTopic).not.toHaveBeenCalled();
      const after = mount(article, [source], new URLSearchParams(before.links()[0]!.split("?")[1]));
      await settle();
      expect(after.links()).toEqual([entryHash(id) + "?anchor=section-" + anchor, "#/topic/remembrances?pick=" + encodeURIComponent(material)]);
      expect(after.root.querySelector('a[href^="#/topic/remembrances"]')?.textContent).toBe("对照追忆的兑换条件");
      expect(after.root.textContent).toContain("正在阅读");
      expect(after.load.mock.calls.filter(([item]) => item === id)).toHaveLength(1);
      expect(after.readTopic).toHaveBeenCalledOnce();
    }
  });

  it("omits test stock, unresolved combinations, unbound costs, and other members", async () => {
    const foreign = remembrance();
    foreign.remembrance_rewards![0]!.requirements = [{ entity_id: "er:goods:999", quantity: 1, evidence_id: "EquipMtrlSetParam:123:1" }];
    const unknown = remembrance();
    unknown.remembrance_rewards![0]!.source_refs = [parameter];
    const views = [exchange(9000000), exchange(101932), exchange(101949), exchange(101933, material), foreign, unknown,
      page(material, "consumable", "items.remembrances")].map(detail => mount(detail, [rule(exchanges)]));
    await settle();
    for (const view of views) expect(view.load).not.toHaveBeenCalled();
  });

  it("keeps valid examples when a topic or one of the sample requests fails", async () => {
    const view = mount(rule(exchanges), [exchange()], "er:weapon:bad/path");
    view.readTopic.mockResolvedValue({ ...topic(), build_id: "other" });
    await settle();
    expect(view.links()).toEqual([entryHash(spell) + "?anchor=section-acquisition"]);
    expect(view.load).toHaveBeenCalledTimes(4);
    expect(view.root.textContent).not.toContain("正在阅读");
  });

  it("distinguishes the summoning rule from the regional blessing, rechecks the incoming entry and links the catalog", async () => {
    const ash = page("er:goods:232000", "spirit_ash");
    const summon = rule("spirit-summoning");
    const item = mount(ash, [summon, rule("revered-spirit-ash")]);
    const related = mount(summon, [ash, page("er:goods:8158", "item", "items.multiplayer")], ash.entry.entity_id);
    const other = mount(summon, [page("er:goods:111", "item", "items.multiplayer")], "er:goods:111");
    await settle();
    expect(item.load).toHaveBeenCalledTimes(2);
    expect(item.root.textContent).toContain("幽影之地");
    expect(related.links()[0]).toBe(entryHash(ash.entry.entity_id) + "?anchor=section-overview");
    expect(related.links()).toContain("#/search?type=spirit_ash");
    expect(other.links()).toEqual([]);
  });

  it.each([
    ["crafting-and-containers", 9500, "consumable", "items.tools.pots"],
    ["spirit-summoning", 10900, "material", "items.reinforcement.glovewort"],
    ["revered-spirit-ash", 2010100, "material", "items.mounts.whistles"],
    ["scadutree-blessing", 2010000, "material", "items.growth.shadow"],
    ["great-runes", 190, "consumable", "items.runes"],
    ["great-runes", 191, "item", "items.great_runes"],
    ["wondrous-physick", 11000, "item", "items.tears"],
    ["wondrous-physick", 250, "consumable", "items.unresolved"],
    [exchanges, 10100, "material", "items.reinforcement.smithing"],
    [exchanges, 8185, "consumable", "items.growth.rebirth"],
  ] as const)("links %s to a checked item %i in both directions", async (key, number, type, category) => {
    setLocale("en", false);
    const detail = page("er:goods:" + number, type, category);
    detail.entry.is_dlc = number > 2000000;
    const article = rule(key);
    article.entry.name_en = "Rules for " + key;
    const to = mount(detail, [article]);
    const back = mount(article, [detail]);
    if (key === "wondrous-physick") {
      vi.spyOn(back.api, "localReader").mockReturnValue(back.api);
      vi.spyOn(back.api, "datasets").mockRejectedValue(new Error("Mixing directory unavailable"));
    }
    await vi.waitFor(() => expect(back.links()).toContain(entryHash(detail.entry.entity_id) + "?anchor=section-overview"));
    expect(to.links()).toEqual([entryHash(article.entry.entity_id) + "?anchor=section-mechanic&from_entry="
      + encodeURIComponent(detail.entry.entity_id) + "&from_build=build"]);
    expect(to.root.querySelector(".mechanic-links--inline a")?.textContent).toBe(article.entry.name_en);
    const tools = back.root.querySelector<HTMLDetailsElement>("details.mechanic-links--related:last-child")!;
    expect(tools.open).toBe(false);
    expect(tools.querySelector("summary")?.textContent).toBe(key === exchanges ? "Remembrances and materials" : "Related examples");
    expect(back.root.querySelector(".mechanic-links__example .mechanic-links__reason")?.textContent)
      .toBe(to.root.querySelector(".mechanic-links--inline .mechanic-links__reason")?.textContent);
  });

  it("ignores names, nearby IDs and categories that include unrelated items", async () => {
    const views = [
      page("er:goods:2008000", "item", "items.great_runes"), page("er:goods:10080", "item", "items.great_runes"),
      page("er:goods:1002", "consumable", "items.consumables.healing"), page("er:goods:999", "item", "items.multiplayer"),
      page("er:goods:2010000", "material", "items.growth.shadow"), page("er:goods:190", "item", "items.runes"),
      page("er:weapon:9060000", "weapon"),
    ].map(detail => {
      detail.entry.name_zh = "骨灰 · 追忆 · 大卢恩";
      return mount(detail, []);
    });
    await settle();
    for (const view of views) expect(view.load).not.toHaveBeenCalled();
  });

  function shield() {
    const detail = page("er:weapon:31000000", "shield");
    const ref = { ...parameter, game_version: version };
    const stat: DetailStat = { weight: 4.5, guard_boost: 56, projection_version: "p10-equipment-v1", source_refs: [ref],
      context: "shared", game_version: version };
    detail.sections.push({ kind: "weapon", context: { context: "shared", game_version: version }, availability: "available",
      source_refs: [ref], data: { detail_kind: "shield", equipment_type: "shield", stats: [stat] } });
    return { detail, stat };
  }

  it("keeps the same rule order when the first request arrives last", async () => {
    const { detail } = shield();
    const pages = [rule("two-hand-and-combat"), rule("equip-load")];
    const fast = mount(detail, pages);
    const slow = mount(detail, pages);
    let release!: () => void;
    const first = new Promise<void>(resolve => { release = resolve; });
    let held = false;
    slow.load.mockImplementation(async id => {
      const result = pages.find(item => item.entry.entity_id === id);
      if (!result) throw new Error("not available");
      if (!held) {
        held = true;
        await first;
      }
      return result;
    });
    await settle();
    expect(fast.links()).toHaveLength(2);
    expect(slow.links()).toEqual(fast.links().slice(1));
    const visible = slow.root.querySelector(".mechanic-links--related a");
    release();
    await settle();
    expect(slow.links()).toEqual(fast.links());
    expect(slow.root.querySelectorAll(".mechanic-links--related a")[1]).toBe(visible);
  });

  it.each([true, false])("uses a talisman's weight label for the verified load guide (%s)", async current => {
    const detail = page("er:accessory:1231", "talisman");
    const stat: DetailStat = { weight: 0.9, context: "shared", game_version: build, source_refs: [parameter] };
    detail.sections.push({ kind: "equipment", availability: "available", context: { game_version: build, context: "shared" },
      data: { equipment_type: "talisman", stats: [stat] }, source_refs: [parameter] });
    const guide = rule("equip-load");
    guide.entry.name_zh = "装备重量分段";
    if (!current) guide.build_id = "other";
    const view = mount(detail, [guide]);
    const strip = document.createElement("dl");
    strip.className = "entry-scalar-strip";
    const weight = document.createElement("dt");
    weight.textContent = "重量";
    strip.append(weight);
    view.root.prepend(strip);
    await settle();
    expect(view.root.querySelector('[data-section-kind="overview"] a')).toBeNull();
    expect(weight.textContent).toBe("重量");
    const link = weight.querySelector("a");
    if (!current) expect(link).toBeNull();
    else {
      expect(link?.title).toBe("装备重量分段");
      expect(link?.hash).toContain(entryHash(guide.entry.entity_id) + "?anchor=section-mechanic&from_entry=er%3Aaccessory%3A1231");
    }
  });

  it("drops a stale shield’s guard and weight evidence when the configuration changes", async () => {
    const { detail, stat } = shield();
    const combat = rule("two-hand-and-combat");
    const load = rule("equip-load");
    const view = mount(detail, [combat, load]);
    const guard = mount(combat, [detail]);
    const weight = mount(load, [detail]);
    await settle();
    expect(view.links()).toHaveLength(2);
    expect(view.root.querySelectorAll(".mechanic-guides")).toHaveLength(1);
    expect(view.root.querySelector(".mechanic-links__reason")).toBeNull();
    expect(guard.links()).toContain(entryHash(detail.entry.entity_id) + "?anchor=section-weapon");
    expect(guard.links()).toContain("#/search?type=shield");
    expect(weight.root.querySelectorAll("select option")).toHaveLength(3);
    const upgraded = { ...stat, affinity: "standard", upgrade_level: 7, guard_boost: 61 };
    view.actions?.update(upgraded);
    const selected = view.links().find(hash => hash.startsWith(entryHash(combat.entry.entity_id)))!;
    const query = new URLSearchParams(selected.split("?")[1]);
    expect(query.get("from_upgrade")).toBe("7");
    const changed = structuredClone(detail);
    changed.sections[1]!.data!.stats = [upgraded];
    const target = mount(combat, [changed], query);
    const stale = mount(combat, [detail], query);
    await settle();
    expect(target.load.mock.calls[0]?.[1]?.get("upgrade_level")).toBe("7");
    expect(target.links()[0]).toContain("upgrade=7&affinity=standard&anchor=section-weapon");
    expect(target.root.textContent).toContain("61");
    expect(stale.links()).toEqual([]);
    view.actions?.update({ ...stat, guard_boost: null, weight: 5 });
    expect(view.root.querySelectorAll(".mechanic-links--related:not([hidden])")).toHaveLength(1);
    expect(view.root.textContent).not.toContain("56");
    view.actions?.update({ ...stat, game_version: "old" });
    expect(view.root.querySelectorAll(".mechanic-links--related:not([hidden])")).toHaveLength(0);
  });

  it("requires the same visible source and approved edition on both ends", async () => {
    const key = "spirit-summoning";
    const example = page("er:goods:207000", "spirit_ash");
    const wrong = rule(key);
    wrong.sections[0]!.source_refs[0]!.revision = "other";
    const invalid = rule(key);
    invalid.sections[0]!.data!.rules = [];
    const hidden = structuredClone(example);
    hidden.entry.availability = "no_data";
    const views = [
      mount(wrong, [example]), mount(invalid, [example]), mount(rule(key), [example], "", false),
      mount(rule(key), [example], "", true, "reforged"), mount(hidden, [rule(key)]),
    ];
    const stale = mount(rule(key), [{ ...example, build_id: "old" }]);
    const staleRule = mount(example, [{ ...rule(key), data_version: "old" }]);
    const aborted = mount(example, [rule(key)]);
    await Promise.resolve();
    aborted.abort.abort();
    await settle();
    for (const view of views) expect(view.load).not.toHaveBeenCalled();
    for (const view of [stale, staleRule, aborted]) expect(view.links()).toEqual([]);
  });
});
