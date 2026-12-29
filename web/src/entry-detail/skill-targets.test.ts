import { afterEach, expect, it } from "vitest";
import type { EntryDetailResponse, SkillRecord, WeaponSkillSlot } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { renderDetailSection } from "./registry";
import { attachSkillTargets } from "./skill-targets";

function example() {
  const ref = { source_id: "local_regulation", revision: "fixture-r1", kind: "fact" as const, game_version: "fixture" };
  const skill = (number: number, name: string, english: string, active = false): SkillRecord => ({
    entity_id: "er:skill:" + number, name_zh: name, name_en: english, canonical_target: "er:skill:" + number,
    classification: "shared", binding_kind: active ? "built_in" : "ash_compatible", is_primary: active,
    slot_role: active ? "default_active" : "compatible_candidate", is_default: active, is_replaceable: true,
    compatibility_category: "twinblade", resolution_status: "resolved", source_refs: [{ ...ref }],
    linked_weapons: [], reference_values: [],
  });
  const active = skill(103, "回旋斩", "Spinning Slash", true);
  const first = skill(100, "狮子斩", "Lion's Claw");
  const second = skill(801, "猎犬步法", "Bloodhound's Step");
  const slot: WeaponSkillSlot = {
    capacity: 1, state: "resolved", active_source: "default", default_skill: active, active_skill: active,
    compatibility_category: "twinblade", is_replaceable: true,
    compatible_candidates: [
      ...Array.from({ length: 8 }, (_, i) => skill(i + 1, "候选" + i, "Option " + i)), second, first,
    ],
  };
  const detail: EntryDetailResponse = {
    schema_version: "entry-detail-v1", build_id: "fixture-build", data_version: "fixture-v1",
    status: "found", profile: "local-full",
    entry: { entity_id: "er:weapon:10000000", entity_type: "weapon", detail_kind: "weapon", subcategory: "weapon",
      name_zh: "双头剑", aliases: [], is_dlc: false, availability: "available" },
    links: { self: "#", legacy_entity: "#" },
    sections: [{
      kind: "skill", context: { context: "shared", game_version: ref.game_version }, availability: "available",
      source_refs: [ref], data: { records: [active], active_slot: slot },
    }],
  };
  const query = new URLSearchParams([
    ["anchor", "section-skill"], ["skill", first.entity_id], ["skill", second.entity_id], ["edition", detail.build_id],
  ]);
  const root = document.createElement("main");
  root.append(renderDetailSection(detail.sections[0]!, detail.entry, detail.sections));
  return { root, query, detail, first, second, slot };
}

afterEach(() => setLocale("zh", false));

it("links both verified alternatives in query order without opening, moving or filtering the complete list", () => {
  const { root, detail, query, first, second } = example();
  const before = [...root.querySelectorAll(".skill-card--compact")];
  attachSkillTargets(root, detail, query);
  attachSkillTargets(root, detail, query);
  expect(root.querySelectorAll(".skill-targets")).toHaveLength(1);
  const panel = root.querySelector(".skill-candidates > .skill-targets:first-child")!;
  expect([...panel.querySelectorAll("a")].map(link => [link.textContent, link.getAttribute("href")]))
    .toEqual([["狮子斩", entryHash(first.entity_id)], ["猎犬步法", entryHash(second.entity_id)]]);
  expect(panel.textContent).toContain("一次只能选一种");
  expect(root.querySelector(".skill-slot")?.textContent).toContain("回旋斩");
  expect(root.querySelector<HTMLDetailsElement>(".skill-candidates-disclosure")!.open).toBe(false);
  expect([...root.querySelectorAll(".skill-card--compact")]).toEqual(before);
  const filter = root.querySelector<HTMLInputElement>(".skill-candidates-filter__input")!;
  filter.value = "狮子斩";
  filter.dispatchEvent(new Event("input"));
  expect(root.querySelectorAll(".skill-card--compact:not([hidden])")).toHaveLength(1);
  expect(panel.querySelectorAll("a")).toHaveLength(2);
});

it("uses the active language's original candidate names", () => {
  setLocale("en", false);
  const { root, detail, query } = example();
  attachSkillTargets(root, detail, query);
  expect([...root.querySelectorAll(".skill-targets a")].map(link => link.textContent))
    .toEqual(["Lion's Claw", "Bloodhound's Step"]);
  expect(root.querySelector(".skill-targets")?.textContent).toContain("one at a time");
});

const invalid: [string, (data: ReturnType<typeof example>) => void][] = [
  ["stale build", ({ detail }) => { detail.build_id = "old"; }],
  ["missing data version", ({ detail }) => { detail.data_version = ""; }],
  ["same skill twice", ({ query, first }) => { query.set("skill", first.entity_id); query.append("skill", first.entity_id); }],
  ["different section", ({ query }) => query.set("anchor", "section-weapon")],
  ["another member", ({ detail }) => { detail.entry.entity_id = "er:weapon:4000000"; }],
  ["duplicate section", ({ detail }) => detail.sections.push(detail.sections[0]!)],
  ["unresolved slot", ({ slot }) => { slot.state = "unresolved"; }],
  ["fixed slot", ({ slot }) => { slot.is_replaceable = false; }],
  ["missing record", ({ slot }) => slot.compatible_candidates.pop()],
  ["duplicate record", ({ slot, first }) => slot.compatible_candidates.push(first)],
  ["invalid default identity", ({ slot }) => { slot.active_skill!.entity_id = "er:gem:10300"; }],
  ["default role", ({ first }) => { first.slot_role = "default_active"; }],
  ["unresolved compatibility", ({ second }) => { second.resolution_status = "unresolved"; }],
  ["wrong binding", ({ first }) => { first.binding_kind = "built_in"; }],
  ["wrong target", ({ first, second }) => { first.canonical_target = second.entity_id; }],
  ["another category", ({ first }) => { first.compatibility_category = "dagger"; }],
  ["unverified candidate", ({ second }) => { second.source_refs = []; }],
  ["other revision", ({ first }) => { first.source_refs[0]!.revision = "older"; }],
  ["other edition", ({ second }) => { second.source_refs[0]!.game_version = "other"; }],
  ["opinion", ({ second }) => { second.source_refs[0]!.kind = "opinion"; }],
  ["other card", ({ root }) => root.querySelector('.skill-card[data-skill-id="er:skill:100"] a')!.setAttribute("href", "#")],
];

it.each(invalid)("keeps the regular skill section without a partial match for %s", (_, change) => {
  const data = example();
  change(data);
  attachSkillTargets(data.root, data.detail, data.query);
  expect(data.root.querySelector(".skill-targets")).toBeNull();
  expect(data.root.querySelectorAll(".skill-card--compact")).toHaveLength(10);
});
