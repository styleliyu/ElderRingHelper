import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { EntryDetailResponse, SkillRecord } from "../api/types";
import { attributes, matrixFields } from "../api/weapon-matrix";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mountEntryDetailPage } from "./page";
import { mountWeaponEffects } from "./weapon-effects";

const axe = "er:weapon:14500000";
const blade = "er:weapon:9060000";
const sword = "er:weapon:3000000";
const version = "1.17.1";
const source = { source_id: "local_regulation", kind: "fact" as const, game_version: version,
  revision: "sha256:" + "a".repeat(64) };
const text = { ...source, game_version: "exe 2.7.1.0; Steam build 25080141", revision: "sha256:" + "b".repeat(64) };
const grease = { id: "er:goods:1400", name: "火油脂", name_en: "Fire Grease",
  coating: { field: "fire", amount: 85, seconds: 60, effect: null } };
const scholar = { id: "er:goods:4460", name: "魔力武器", name_en: "Scholar’s Armament" };
const rules = { id: "er:mechanic:vanilla-two-hand-and-combat", name: "共持规则", name_en: "Two-handing" };
const smith = { id: "er:accessory:8110", name: "锻造术护符", name_en: "Smithing Talisman" };

function detail(id = sword, affinity = "standard", level = 0): EntryDetailResponse {
  const context = { context: "shared" as const, game_version: version, affinity, upgrade_level: level };
  return {
    profile: "local-full", status: "found", schema_version: "entry-detail-v1", build_id: "build", data_version: "source",
    entry: { entity_id: id, name_zh: "测试武器", name_en: "Test weapon", availability: "available", is_dlc: false,
      entity_type: "weapon", detail_kind: "weapon", subcategory: "weapon", aliases: [] },
    links: { self: "", legacy_entity: "" },
    sections: [
      { kind: "weapon", availability: "available", context, source_refs: [source],
        data: { equipment_type: "weapon", detail_kind: "weapon",
          stats: [{ ...context, source_refs: [source], projection_version: "p10-equipment-v1" }] } },
      { kind: "overview", availability: "available", context: { context: "shared", game_version: text.game_version },
        source_refs: [text, { ...text, source_id: "local_game_zh_text" }, { ...text, source_id: "local_game_en_text" }],
        data: { description: "Synthetic description" } },
    ],
  };
}

function response(id = sword, affinity = "standard", level = 0, enabled = true) {
  return {
    dataset_id: "eldenring", build_id: "build", game_version: version, entity_id: id, context: "shared",
    affinity, upgrade_level: level, availability: "available",
    conditions: { member_id: id, source_revision: source.revision, skill_id: null as string | null,
      same_motion: true, can_enchant: enabled, sorcery: false, incantation: false, two_hand: true, paired: false,
      links: enabled ? [grease, scholar, rules] : [rules] },
  };
}

function mount(owner = detail(), payload: unknown = response(), allowed = true, dataset = "eldenring") {
  const root = document.createElement("div");
  root.innerHTML = '<section data-section-kind="weapon"><div class="mechanic-list"></div><div class="mechanic-links"></div></section>';
  const api = new ApiClient({ datasetId: dataset });
  const read = vi.spyOn(api, "weaponEffects").mockResolvedValue(payload);
  const abort = new AbortController();
  const controller = mountWeaponEffects(root, { api, signal: abort.signal, detail: owner,
    matrixAvailable: Promise.resolve(allowed), linksAvailable: Promise.resolve(true) });
  const area = () => root.querySelector<HTMLElement>(".weapon-effects");
  return { root, area, controller, api, read, abort };
}

afterEach(() => { vi.restoreAllMocks(); setLocale("zh", false); });

describe("weapon effects within the recorded configuration", () => {
  it("keeps elemental scaling out of the base weapon until a matching catalyst and sufficient stats are selected", async () => {
    const tool = "er:weapon:33000000";
    const spell = { ...scholar, spell_cost: { requirements: { intelligence: 12, faith: 0, arcane: 0 }, fp: 25, slots: 1 },
      spell_bonus: { field: "magic", amount: 75, attribute: "intelligence" } };
    const zeros = (fields: readonly string[]) => Object.fromEntries(fields.map(key => [key, 0]));
    const requirements = zeros(attributes);
    const attack_power = { ...zeros(matrixFields.attack_power), physical: 100 };
    const scaling_coefficients = { ...requirements, intelligence: .5 };
    const right = detail(), left = detail(tool);
    Object.assign((right.sections[0]!.data!.stats as object[])[0]!, { requirements, attack_power });
    Object.assign((left.sections[0]!.data!.stats as object[])[0]!, { requirements, scaling_coefficients });
    const payload = response();
    payload.conditions.links = [spell];
    const { root, api, controller } = mount(right, payload);
    root.querySelector("section")!.insertAdjacentHTML("afterbegin",
      '<details class="weapon-workshop" open><div class="stat-toolbar"></div></details>');
    const local = new ApiClient({ datasetId: "eldenring" });
    vi.spyOn(api, "localReader").mockReturnValue(local);
    vi.spyOn(local, "catalog").mockResolvedValue({ build_id: "build", offset: 0, limit: 50, total: 1,
      items: [{ type: "weapon", types: ["weapon"], id: tool, name: left.entry.name_zh, name_en: left.entry.name_en }] });
    vi.spyOn(local, "weaponMatrix").mockResolvedValue({
      game_version: version, build_id: "build", entity_id: tool, dataset_id: "eldenring", context: "shared",
      availability: "available", affinities: ["standard"], upgrade_levels: [0],
      rows: [{ member_id: tool, fact_id: "matrix:" + "a".repeat(64), applicability: "recorded",
        affinity: "standard", upgrade_level: 0, attack_power, requirements, scaling_coefficients,
        scaling_grades: Object.fromEntries(attributes.map(key => [key, "-"])),
        status_buildup: zeros(matrixFields.status_buildup), not_applicable_fields: [] }],
    });
    vi.spyOn(local, "entryDetail").mockResolvedValue(left);
    const staff = response(tool, "standard", 0, false);
    Object.assign(staff.conditions, { sorcery: true, casting_spells: [spell],
      spell_scaling: { attributes: ["intelligence"], curve: Array.from({ length: 99 }, (_, i) => i / 98) } });
    vi.spyOn(local, "weaponEffects").mockResolvedValue(staff);
    const select = () => root.querySelector<HTMLSelectElement>(".workshop-catalyst select")!;
    const coated = () => root.querySelector(".detail-stat.coated dd")?.textContent;
    await vi.waitFor(() => expect(root.querySelector(".coating-picker")).toBeTruthy());
    root.querySelector<HTMLButtonElement>('.coating-option[value="er:goods:4460"]')!.click();
    await vi.waitFor(() => expect(select().options).toHaveLength(2));
    expect(coated()).toBeUndefined();
    select().value = tool;
    select().dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(root.querySelector(".workshop-catalyst__result")?.textContent).toContain("智力需 12"));
    expect(coated()).toBeUndefined();
    controller!.setPlayer({ intelligence: 99 });
    expect(coated()).toBe("112");
    expect(root.querySelector(".workshop-catalyst__result")?.textContent).toContain("魔力附伤估算 +112");
    controller!.setPlayer({ intelligence: 11 });
    expect(coated()).toBeUndefined();
    controller!.setPlayer({ intelligence: 99 });
    select().value = "";
    select().dispatchEvent(new Event("change"));
    expect(coated()).toBeUndefined();
  });

  it("tracks the live affinity and level controls through the client and restores effects only for confirmed stats", async () => {
    const root = document.createElement("main");
    document.body.append(root);
    const previous = window.location.href;
    const queries: string[] = [];
    function configured(affinity: string, level: number) {
      const value = detail(sword, affinity, level);
      const data = value.sections[0]!.data!;
      Object.assign(data, { available_affinities: ["standard", "fire"], available_upgrade_levels: [0, 12] });
      Object.assign((data.stats as object[])[0]!, { attack_power: { physical: 100 + level, fire: affinity === "fire" ? 45 : 0 } });
      return value;
    }
    const api = new ApiClient({ fetcher: async input => {
      const url = new URL(String(input), window.location.href);
      const affinity = url.searchParams.get("affinity") ?? "";
      const level = Number(url.searchParams.get("upgrade_level"));
      if (url.pathname.endsWith("/er%3Aweapon%3A3000000/weapon-effects")) {
        queries.push(url.search);
        return Response.json(response(sword, affinity, level, affinity === "standard"));
      }
      if (url.pathname.endsWith("/detail") && url.searchParams.get("include") === "weapon") {
        const next = configured(affinity, level);
        next.sections = next.sections.slice(0, 1);
        return Response.json(next);
      }
      return Response.json({}, { status: 404 });
    } });
    const dispose = mountEntryDetailPage(root, { api, initialDetail: configured("standard", 0), entityId: sword,
      query: new URLSearchParams(), currentUrl: () => window.location.href, navigate: vi.fn(),
      linksAvailable: Promise.resolve(true), matrixAvailable: Promise.resolve(true) });
    function change(field: string, value: string) {
      if (field === "affinity") {
        root.querySelector<HTMLInputElement>('.weapon-affinity-selector input[value="' + value + '"]')!.click();
        return;
      }
      const input = root.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")!;
      input.value = value;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
    const content = () => root.querySelector(".weapon-effects")?.textContent;
    try {
      await vi.waitFor(() => expect(content()).toContain("火油脂"));
      const workshop = root.querySelector<HTMLDetailsElement>("details.weapon-workshop")!;
      expect(workshop.open).toBe(false);
      workshop.open = true;
      const charge = () => root.querySelector(".detail-stat.coated dd")?.textContent;
      root.querySelector<HTMLButtonElement>('.coating-option[value="er:goods:1400"]')!.click();
      expect(charge()).toBe("85");
      expect(workshop.querySelector("summary")?.textContent).toContain("火油脂");
      expect(workshop.querySelector(".coating-note")?.textContent).toContain("60 秒");
      expect(workshop.querySelector(".coating-note a")?.getAttribute("href")).toBe(entryHash(grease.id) + "?anchor=section-overview");
      expect(queries).toHaveLength(1);
      change("affinity", "fire");
      await vi.waitFor(() => expect(content()).toContain("不可附魔"));
      expect(charge()).toBeUndefined();
      expect(workshop.querySelector("summary")?.textContent).not.toContain("火油脂");
      change("upgrade", "12");
      await vi.waitFor(() => expect(root.querySelector(".weapon-effects")?.getAttribute("aria-label")).toContain("+12"));
      expect(content()).not.toContain("火油脂");
      change("affinity", "standard");
      await vi.waitFor(() => expect(content()).toContain("火油脂"));
      expect(charge()).toBeUndefined();
      expect(workshop.querySelector(".coating-picker summary")?.textContent).toBe("不附魔");
      expect(queries).toEqual(["?affinity=standard&upgrade_level=0", "?affinity=fire&upgrade_level=0",
        "?affinity=fire&upgrade_level=12", "?affinity=standard&upgrade_level=12"]);
    } finally {
      dispose();
      root.remove();
      window.history.replaceState(null, "", previous);
    }
  });

  it("keeps the compact section by the stats and replaces the standard enchantments on a partial refresh", async () => {
    const { area, root, read, controller } = mount();
    await vi.waitFor(() => expect(area()?.dataset.enchant).toBe("allowed"));
    expect(root.querySelector(".mechanic-list + .weapon-effects + .mechanic-links")).not.toBeNull();
    expect(area()?.textContent).toContain("右手");
    const gripLink = () => area()?.querySelector(".weapon-actions a[data-grip-rule]")?.getAttribute("href");
    const origin = entryHash(rules.id) + "?anchor=section-mechanic&from_entry=" + encodeURIComponent(sword) + "&from_build=build";
    expect(gripLink()).toBe(origin + "&from_affinity=standard&from_upgrade=0");
    for (const item of [grease, scholar]) {
      area()!.querySelector<HTMLButtonElement>('.coating-option[value="' + item.id + '"]')!.click();
      expect(area()?.querySelector(".coating-note a")?.getAttribute("href")).toBe(entryHash(item.id) + "?anchor=section-overview");
    }
    read.mockResolvedValueOnce(response(sword, "fire", 12, false));
    const next = detail(sword, "fire", 12);
    next.sections = [next.sections[0]!];
    const refresh = controller!.update(next);
    expect(area()).toBeNull();
    await refresh;
    expect(read).toHaveBeenLastCalledWith(sword, "fire", 12, expect.any(AbortSignal));
    expect(area()?.dataset.enchant).toBe("blocked");
    expect(area()?.getAttribute("aria-label")).toContain("+12");
    expect(gripLink()).toBe(origin + "&from_affinity=fire&from_upgrade=12");
    expect(area()?.textContent).not.toContain("此质变仍需核对");
    expect(area()?.textContent).not.toContain("火油脂");
    expect(root.querySelectorAll(".weapon-effects")).toHaveLength(1);
  });

  it("uses an independently matched move and talisman for the axe and keeps the selected coordinates in its source link", async () => {
    setLocale("en", false);
    const payload = response(axe, "cold", 25, false);
    payload.conditions.links.push(smith);
    const { area } = mount(detail(axe, "cold", 25), payload);
    await vi.waitFor(() => expect(area()?.textContent).toContain("jumping strong attack"));
    expect(area()?.textContent).toContain("Ashes whose skills");
    expect(area()?.textContent).toContain("Smithing Talisman");
    expect(area()?.textContent).toContain("unconfirmed");
    expect(area()?.querySelector("a")?.hash).toBe(entryHash(axe) + "?anchor=section-overview&context=shared&affinity=cold&upgrade=25");
    expect(area()?.textContent).not.toMatch(/[\u3400-\u9fff]|%/);
  });

  it("requires both matching motion parameters and readable description before adding a named move", async () => {
    const payload = response(axe, "cold", 25, false);
    payload.conditions.same_motion = false;
    const owner = detail(axe, "cold", 25);
    const { area } = mount(owner, payload);
    const hidden = detail(axe, "cold", 25);
    hidden.sections[1]!.availability = "restricted";
    const other = mount(hidden, response(axe, "cold", 25, false));
    const missing = detail(axe, "cold", 25);
    missing.sections[1]!.source_refs = [];
    const noSource = mount(missing, response(axe, "cold", 25, false));
    await vi.waitFor(() => expect(noSource.area()?.dataset.enchant).toBe("blocked"));
    for (const current of [area(), other.area(), noSource.area()]) {
      expect(current?.textContent).toContain("不可附魔");
      expect(current?.textContent).not.toMatch(/投掷|掷出|战灰限制/);
    }
  });

  it("links a dedicated default skill to its card without losing the current upgrade", async () => {
    const owner = detail(blade, "standard", 10);
    const payload = response(blade, "standard", 10, false);
    const id = payload.conditions.skill_id = "er:skill:1178";
    const skill: SkillRecord = {
      entity_id: id, name_zh: "测试战技", name_en: "Test skill", description: "测试说明", description_en: "Test description",
      classification: "dedicated", binding_kind: "built_in", is_primary: true, slot_role: "default_active", is_default: true,
      is_replaceable: false, resolution_status: "resolved", canonical_target: id, linked_weapons: [], reference_values: [],
      source_refs: [text],
    };
    owner.sections.push({ kind: "skill", availability: "available", context: { game_version: text.game_version, context: "shared" },
      source_refs: [text], data: { records: [skill], active_slot: { active_source: "default", capacity: 1, state: "resolved",
        is_replaceable: false, default_skill: skill, active_skill: skill, compatible_candidates: [] } } });
    const { area, controller, read } = mount(owner, payload);
    await vi.waitFor(() => expect(area()?.textContent).toContain("测试战技"));
    expect(area()?.querySelector("a")?.hash).toBe(entryHash(blade) + "?anchor=skill-1178&context=shared&affinity=standard&upgrade=10");
    read.mockResolvedValueOnce(response(blade, "standard", 9, false));
    await controller!.update(detail(blade, "standard", 9));
    expect(area()?.textContent).not.toContain("测试战技");
  });

  it.each([
    ["21060000", { paired: true, two_hand: false }, "不能双手共持", "成对动作"],
    ["21000000", { paired: true }, "成对动作", "不能双手共持"],
    ["33510000", { sorcery: true, incantation: true }, "魔法和祷告", "普通武器的攻击"],
    ["2530000", { sorcery: true }, "重攻击施放", "施法触媒"],
    ["2530000", { sorcery: false }, "不可附魔", "重攻击施放"],
    ["67520000", { paired: false }, "不可附魔", "左手会拔出"],
  ] as const)("separates grip and casting conditions for %s", async (number, flags, expected, absent) => {
    const id = "er:weapon:" + number;
    const payload = response(id, "standard", 0, false);
    Object.assign(payload.conditions, flags, { links: [] });
    const { area } = mount(detail(id), payload);
    await vi.waitFor(() => expect(area()?.textContent).toContain(expected));
    expect(area()?.textContent).not.toContain(absent);
  });

  it.each(["member", "build", "dataset", "version", "context", "affinity", "level", "source",
    "contradiction", "unrelated", "no_data", "network"])("never shows a positive or negative claim from %s", async problem => {
    const payload = response();
    if (problem === "member") payload.conditions.member_id = axe;
    if (problem === "build") payload.build_id = "other";
    if (problem === "dataset") payload.dataset_id = "convergence";
    if (problem === "version") payload.game_version = "other";
    if (problem === "context") payload.context = "pvp";
    if (problem === "affinity") payload.affinity = "heavy";
    if (problem === "level") payload.upgrade_level = 1;
    if (problem === "source") payload.conditions.source_revision = text.revision;
    if (problem === "contradiction") payload.conditions.can_enchant = false;
    if (problem === "unrelated") payload.conditions.links = [{ ...grease, id: "er:goods:1690" }];
    if (problem === "no_data") Object.assign(payload, { availability: "no_data", conditions: null });
    const { area, read } = mount(detail(), payload);
    if (problem === "network") read.mockRejectedValueOnce(new Error("failed"));
    await vi.waitFor(() => expect(area()?.dataset.enchant).toBe("unknown"));
    expect(area()?.textContent).toContain("尚未核实");
    expect(area()?.querySelector("a, strong")).toBeNull();
  });

  it("drops late replies, wrong builds and aborted pages before writing the DOM", async () => {
    let finish!: (value: unknown) => void;
    const first = new Promise<unknown>(resolve => { finish = resolve; });
    const { controller, read, area, abort } = mount(detail(), first);
    await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(1));
    read.mockResolvedValueOnce(response(sword, "cold", 8, false));
    await controller!.update(detail(sword, "cold", 8));
    expect(read.mock.calls[0]![3]?.aborted).toBe(true);
    finish(response());
    await first;
    expect(area()?.dataset.enchant).toBe("blocked");
    await controller!.update({ ...detail(), build_id: "foreign" });
    expect(area()).toBeNull();
    abort.abort();
    await controller!.update(detail());
    expect(read).toHaveBeenCalledTimes(2);
    expect(area()).toBeNull();
  });

  it("skips requests without the pinned original game capability, a unique stat and local profile", async () => {
    const duplicate = detail();
    duplicate.sections.push(duplicate.sections[0]!);
    const stale = detail();
    stale.sections[0]!.context.affinity = "heavy";
    const wrong = detail();
    wrong.entry.entity_type = "shield";
    const inactive = [mount(detail(), response(), false), mount(detail(), response(), true, "convergence"),
      mount(duplicate), mount(stale), mount(wrong), mount(Object.assign(detail(), { profile: "public" }))];
    await new Promise(resolve => setTimeout(resolve, 0));
    for (const { area, read } of inactive) {
      expect(area()).toBeNull();
      expect(read).not.toHaveBeenCalled();
    }
  });
});
