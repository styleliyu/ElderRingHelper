import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse } from "../api/types";
import { parseCompareSlots } from "../compare-state";
import { setLocale } from "../i18n";
import { entryHash, resolveRoute } from "../router";
import { mountEntryDetailPage } from "./page";
import { replacementLinks } from "./replacements";

type Replacement = NonNullable<EntryDetailResponse["replacements"]>[number];
const version = "10-guide-2026-12-26.3";
const base: Replacement = {
  dataset: "eldenring", entity_id: "er:weapon:9060000", name: "名刀月隐", name_en: "Moonveil",
  direction: "replaces", version,
};
const mod: Replacement = {
  dataset: "onimusha-guide", entity_id: "er:weapon:onimusha-guide-buraitou", name: "舞雷刀", name_en: "Buraitou",
  direction: "replaced_by", version,
};

function detail(current: Replacement, replacements?: Replacement[], entityType = "weapon") {
  const value = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  Object.assign(value.entry, {
    entity_id: current.entity_id, entity_type: entityType, name_zh: current.name, name_en: current.name_en,
  });
  value.replacements = replacements;
  return value;
}

function comparison(nav: HTMLElement, current: Replacement, target: Replacement, ids: readonly string[]) {
  const anchor = nav.querySelector<HTMLAnchorElement>("a.entry-replacement__compare")!;
  expect(anchor.previousElementSibling).toBe(nav.querySelector(".entry-replacement"));
  expect(anchor.tabIndex).toBe(0);
  const url = new URL(anchor.href);
  expect(url.searchParams.get("dataset") ?? "eldenring").toBe(current.dataset);
  expect(url.searchParams.get("datasets")).toBe(ids.join(","));
  expect(url.searchParams.has("private")).toBe(false);
  const route = resolveRoute(url.hash).route;
  if (route.kind !== "compare") throw new Error("Expected comparison route");
  expect(parseCompareSlots(route.query, current.dataset)).toEqual([
    { dataset: current.dataset, id: current.entity_id }, { dataset: target.dataset, id: target.entity_id },
  ]);
  return anchor;
}

afterEach(() => {
  vi.restoreAllMocks();
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

it("offers to add a guide from a single-library base page without changing the current selection", () => {
  history.replaceState(null, "", "/ui/?dataset=eldenring&private=old" + entryHash(base.entity_id) + "?upgrade=10");
  const writes = vi.spyOn(Storage.prototype, "setItem");
  const before = location.href;
  const selected = Object.freeze([base.dataset]);
  const nav = replacementLinks(detail(base, [mod, { ...mod }]), base.dataset, selected)!;
  expect(nav.querySelectorAll(".entry-replacement-row")).toHaveLength(1);
  expect(nav.querySelectorAll("a")).toHaveLength(2);
  const compare = comparison(nav, base, mod, [base.dataset, mod.dataset]);
  expect(compare.textContent).toBe("并排对比");
  expect(compare.getAttribute("aria-label")).toContain("名刀月隐与舞雷刀");
  const link = nav.querySelector("a")!;
  expect(link.textContent).toContain("鬼武者 · 由 舞雷刀 替换");
  expect(link.querySelector("small")?.textContent).toBe("v10");
  expect(nav.outerHTML).not.toContain("2026-12-26");
  expect(link.querySelector(".entry-replacement__join")?.textContent).toBe("打开时加入「鬼武者」");
  expect(link.hash).toBe(entryHash(mod.entity_id));
  const params = new URL(link.href).searchParams;
  expect(params.get("dataset")).toBe(mod.dataset);
  expect(params.get("datasets")).toBe("eldenring,onimusha-guide");
  expect(params.has("private")).toBe(false);
  expect(nav.querySelector("img, picture, svg")).toBeNull();
  expect(location.href).toBe(before);
  expect(writes).not.toHaveBeenCalled();
});

it("keeps late image controls before the full-width replacement links in reading and tab order", async () => {
  const host = document.createElement("main");
  document.body.append(host);
  const image = { url: "/media/entry-images/ei-1234567890abcdef/detail/10000.webp", width: 160, height: 160 };
  const dispose = mountEntryDetailPage(host, {
    api: { datasetId: base.dataset, iconSearch: vi.fn() } as unknown as ApiClient, entityId: base.entity_id,
    initialDetail: { ...detail(base, [mod]), image: { thumbnail: image, detail: image } },
    query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => location.href,
    selectedDatasets: [base.dataset], similarAvailable: Promise.resolve(true),
  });
  try {
    const tools = host.querySelector<HTMLElement>(".entry-tools")!;
    await vi.waitFor(() => expect(tools.querySelector(".icon-trigger")).not.toBeNull());
    expect(tools.lastElementChild?.classList.contains("entry-replacements")).toBe(true);
    expect(tools.querySelector(".entry-replacements .entry-replacement__compare")).not.toBeNull();
  } finally { dispose(); host.remove(); }
});

it("carries only the confirmed original configuration into a replacement comparison", async () => {
  const weapon = (level: number) => {
    const response = detail(base, [mod]);
    response.sections = [{
      kind: "weapon", availability: "available", source_refs: [], context: {},
      data: { available_upgrade_levels: [0, 8, 9],
        stats: [{ context: "shared", upgrade_level: level, affinity: "standard", weight: 5 }] },
    }];
    return response;
  };
  const entryDetail = vi.fn().mockResolvedValueOnce(weapon(8)).mockResolvedValueOnce(weapon(9))
    .mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(weapon(0));
  const host = document.createElement("main");
  document.body.append(host);
  const dispose = mountEntryDetailPage(host, {
    api: { datasetId: base.dataset, entryDetail } as unknown as ApiClient, entityId: base.entity_id,
    query: new URLSearchParams("context=shared&upgrade=8&affinity=standard"), navigate: vi.fn(), currentUrl: () => location.href,
  });
  try {
    await vi.waitFor(() => expect(host.querySelector(".entry-replacement__compare")).not.toBeNull());
    const check = (upgrade: number) => {
      const route = resolveRoute(host.querySelector<HTMLAnchorElement>(".entry-replacement__compare")!.hash).route;
      if (route.kind !== "compare") throw new Error("Expected comparison route");
      expect(parseCompareSlots(route.query, base.dataset)).toEqual([
        { dataset: base.dataset, id: base.entity_id, context: "shared", affinity: "standard", upgrade },
        { dataset: mod.dataset, id: mod.entity_id },
      ]);
      expect(host.querySelector<HTMLAnchorElement>(".entry-replacement")!.hash).toBe(entryHash(mod.entity_id));
    };
    check(8);
    const workshop = host.querySelector<HTMLDetailsElement>("#section-weapon > details.weapon-workshop")!;
    if (!workshop.open) workshop.querySelector<HTMLElement>(":scope > summary")!.click();
    const level = workshop.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")!;
    const change = (value: string) => {
      level.value = value;
      level.dispatchEvent(new Event("change"));
    };
    level.focus();
    level.value = "9";
    level.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    level.blur();
    check(8);
    await vi.waitFor(() => check(9));
    expect(entryDetail).toHaveBeenCalledTimes(2);
    change("0");
    await vi.waitFor(() => expect(level.value).toBe("9"));
    check(9);
    change("0");
    await vi.waitFor(() => check(0));
    expect(entryDetail).toHaveBeenCalledTimes(4);
  } finally { dispose(); host.remove(); }
});

it("attributes the version to the Mod while linking to the base game and preserving all selected libraries", () => {
  const ids = [mod.dataset, "reforged-guide", base.dataset] as const;
  const nav = replacementLinks(detail(mod, [base]), mod.dataset, ids)!;
  comparison(nav, mod, base, ids);
  const link = nav.querySelector("a")!;
  expect(link.textContent).toContain("替换原版 · 名刀月隐");
  expect(link.querySelector("small")?.textContent).toBe("鬼武者 v10");
  expect(nav.querySelector(".entry-replacement__join")).toBeNull();
  expect(link.hash).toBe(entryHash(base.entity_id));
  const params = new URL(link.href).searchParams;
  expect(params.get("dataset")).toBe(base.dataset);
  expect(params.get("datasets")).toBe(ids.join(","));
});

it("omits a repeated Mod edition only if the same release is already in the heading", () => {
  const ids = [mod.dataset, base.dataset];
  const card = detail(mod, [base]);
  const stamp = ".entry-replacement__version";
  expect(replacementLinks(card, mod.dataset, ids, "v10")?.querySelector(stamp)).toBeNull();
  expect(replacementLinks(card, mod.dataset, ids, "v9")?.querySelector(stamp)?.textContent).toBe("鬼武者 v10");
});

it("keeps a verified date-only replacement without displaying a date or merging conflicting revisions", () => {
  const item = { ...mod, version: "guide-2026-12-26.1" };
  const ids = [base.dataset, mod.dataset];
  const nav = replacementLinks(detail(base, [item]), base.dataset, ids)!;
  expect(nav.querySelector("a")?.hash).toBe(entryHash(mod.entity_id));
  expect(nav.querySelector(".entry-replacement__version")).toBeNull();
  expect(nav.outerHTML).not.toContain("2026-12-26");
  expect(replacementLinks(detail(base, [item, { ...item, version: "guide-2026-12-26.2" }]), base.dataset, ids)).toBeUndefined();
});

it("can add the base game when opening a Mod entry in English", () => {
  setLocale("en", false);
  const nav = replacementLinks(detail(mod, [base]), mod.dataset, [mod.dataset, "graceborne-guide"])!;
  const compare = comparison(nav, mod, base, [mod.dataset, "graceborne-guide", base.dataset]);
  expect(compare.textContent).toBe("Compare");
  expect(compare.getAttribute("aria-label")).toBe("Compare Buraitou with Moonveil · Onimusha");
  expect(new URL(compare.href).searchParams.get("lang")).toBe("en");
  const link = nav.querySelector("a")!;
  expect(link.textContent).toContain("Replaces Moonveil in the base game");
  expect(link.textContent).toContain("Onimusha v10");
  expect(link.outerHTML).not.toContain("2026-12-26");
  expect(link.textContent).toContain("Opening adds Base Game");
  expect(link.textContent).not.toMatch(/[\u3400-\u9fff]/);
  const params = new URL(link.href).searchParams;
  expect(params.get("datasets")).toBe("onimusha-guide,graceborne-guide,eldenring");
  expect(params.get("lang")).toBe("en");
});

it("shows only selected Mods on a multi-library base page and keeps independent English names and versions", () => {
  setLocale("en", false);
  const other: Replacement = {
    ...mod, dataset: "graceborne-guide", entity_id: "er:weapon:graceborne-guide-autumn-blade",
    name: "秋刀", name_en: "Autumn Blade", version: "alpha-guide-2026-12-17.1",
  };
  const sample = detail(base, [mod, other]);
  expect(replacementLinks(sample, base.dataset, [base.dataset, "clever-guide"])).toBeUndefined();
  const nav = replacementLinks(sample, base.dataset, [base.dataset, other.dataset])!;
  expect(nav.querySelectorAll(".entry-replacement-row")).toHaveLength(1);
  comparison(nav, base, other, [base.dataset, other.dataset]);
  expect(nav.textContent).toContain("Graceborne · Replaced by Autumn Blade");
  expect(nav.textContent).toContain("Alpha");
  expect(nav.outerHTML).not.toContain("2026-12-17");
  expect(nav.textContent).not.toMatch(/Onimusha|Buraitou|Opening adds|[\u3400-\u9fff]/);
  const expanded = replacementLinks(sample, base.dataset, [base.dataset])!;
  const selections = [...expanded.querySelectorAll<HTMLAnchorElement>(".entry-replacement")]
    .map(a => new URL(a.href).searchParams.get("datasets"));
  expect(selections).toEqual(["eldenring,onimusha-guide", "eldenring,graceborne-guide"]);
  const rows = expanded.querySelectorAll<HTMLElement>(".entry-replacement-row");
  comparison(rows[0]!, base, mod, [base.dataset, mod.dataset]);
  comparison(rows[1]!, base, other, [base.dataset, other.dataset]);
});

it.each([
  ["weapon", "shield"], ["goods", "spirit_ash"], ["accessory", "talisman"], ["protector", "armor"],
  ["goods", "incantation"], ["gem", "ash_of_war"],
])(
  "preserves verified class matches with distinct %s and %s ID namespaces", (baseType, guideType) => {
    const original = { ...base, entity_id: `er:${baseType}:7420` };
    const changed = { ...mod, entity_id: `er:${guideType}:${mod.dataset}-test` };
    const toBase = replacementLinks(detail(changed, [original], guideType), mod.dataset, [mod.dataset])!;
    const toMod = replacementLinks(detail(original, [changed], guideType), base.dataset, [base.dataset])!;
    expect(toBase.querySelector("a")?.hash).toBe(entryHash(original.entity_id));
    expect(toMod.querySelector("a")?.hash).toBe(entryHash(changed.entity_id));
    comparison(toBase, changed, original, [mod.dataset, base.dataset]);
    comparison(toMod, original, changed, [base.dataset, mod.dataset]);
  },
);

it("preserves the original link without offering a comparison for unknown or conflicting types", () => {
  const unknown = { ...mod, entity_id: "er:mechanic:onimusha-guide-test" };
  const wrongGroup = { ...mod, entity_id: "er:talisman:onimusha-guide-test" };
  const examples = [
    replacementLinks(detail(base, [mod], "npc"), base.dataset, []),
    replacementLinks(detail(base, [unknown]), base.dataset, []),
    replacementLinks(detail(base, [wrongGroup]), base.dataset, []),
    replacementLinks(detail(mod, [base], "talisman"), mod.dataset, []),
    replacementLinks(detail(unknown, [base], "mechanic"), mod.dataset, []),
  ];
  for (const nav of examples) {
    expect(nav?.querySelectorAll("a")).toHaveLength(1);
    expect(nav?.querySelector<HTMLAnchorElement>(".entry-replacement")?.hash).toContain("#/entry/");
    expect(nav?.querySelector(".entry-replacement__compare")).toBeNull();
  }
});

it("rejects foreign, reversed, malformed or ambiguous links instead of guessing a target", () => {
  const bad = [
    { direction: "replaces" }, { direction: "both" }, { dataset: "unrelated-guide" },
    { entity_id: "er:weapon:clever-guide-wrong" }, { entity_id: "javascript:alert(1)" },
    { entity_id: mod.entity_id + "?q=private" }, { name: " " }, { name_en: "<img src=x>" },
    { version: "D:/data/secret" }, { version: "10-guide-2026-02-31" }, { version: "" },
  ].map(values => ({ ...mod, ...values }) as Replacement);
  expect(replacementLinks(detail(base, bad), base.dataset, [])).toBeUndefined();
  expect(replacementLinks(detail(base, [mod, { ...mod, name_en: "Other" }]), base.dataset, [])).toBeUndefined();
  expect(replacementLinks(detail(mod, [base, { ...base, version: "10-guide-2026-12-25" }]), mod.dataset, [])).toBeUndefined();
  expect(replacementLinks(detail(mod, [{ ...base, entity_id: mod.entity_id }]), mod.dataset, [])).toBeUndefined();
  expect(replacementLinks(detail(mod, [{ ...base, direction: "replaced_by" }]), mod.dataset, [])).toBeUndefined();
  expect(replacementLinks(detail(mod, [base]), "reforged-guide", [])).toBeUndefined();
  expect(replacementLinks(detail(base), base.dataset, [])).toBeUndefined();
  expect(replacementLinks(detail(base, []), base.dataset, [])).toBeUndefined();
});
