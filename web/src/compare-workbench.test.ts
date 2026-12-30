import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import type { EntryDetailResponse } from "./api/types";
import { compareHash, compareSlotsHash, mountComparison, parseCompareSlots, type CompareSlot, type ComparisonTranslation } from "./compare";
import { mountRegisteredComparison } from "./compare-registry";
import { setLocale } from "./i18n";

const base = { id: "eldenring", label: "原版", available: true };
const mod = { id: "convergence", label: "法魂", available: true };
const guide = {
  id: "reforged-guide", label: "法环重铸 · 玩法指南", label_en: "Reforged · Gameplay Guide", available: true,
  scope: "excerpt" as const, mod_collection: { items: 7, with_facts: 6, illustrated: 3 }, version: "2.3.4.1-guide-2026-12-25.4",
};
const slots: [CompareSlot, CompareSlot] = [{ dataset: base.id, id: "same" }, { dataset: mod.id, id: "same" }];

function weapon(name: string, weight: number, upgrade = 0, affinity = "standard") {
  return {
    entry: { entity_id: "same", entity_type: "weapon", detail_kind: "weapon", name_zh: name },
    sections: [{ kind: "weapon", data: {
      available_upgrade_levels: [0, 1], available_affinities: ["standard", "heavy"],
      stats: [{ weight, context: "shared", upgrade_level: upgrade, affinity,
        game_version: "1.17.1", projection_version: "p10-equipment-v1", source_refs: [{ source_id: "fixture", revision: "r1" }],
        attack_power: { physical: 100 }, requirements: { strength: null, faith: 8 } }],
    } }],
  } as unknown as EntryDetailResponse;
}

function metricWeapon(source: string, query?: URLSearchParams) {
  const result = weapon("剑", 3, Number(query?.get("upgrade_level") ?? 0));
  Object.assign((result.sections[0]!.data!.stats as object[])[0]!, {
    requirements: { strength: source === base.id ? 10 : 14, dexterity: 8, intelligence: 0, faith: 0, arcane: 0 },
    guard_absorption: { physical: 50, magic: 30, holy: 20, lightning: 25 },
    scaling_coefficients: { strength: 0.4 },
  });
  return result;
}

function clients(detail: (source: string, id: string, query: URLSearchParams) => Promise<EntryDetailResponse>) {
  function create(datasetId: string): ApiClient {
    return {
      datasetId, forDataset: create,
      entryDetail: (id: string, query: URLSearchParams) => detail(datasetId, id, query),
    } as unknown as ApiClient;
  }
  return create(base.id);
}

const host = document.createElement("div");
function observeNextReveal() {
  const reveal = vi.fn();
  host.addEventListener("focusin", event => { (event.target as HTMLElement).scrollIntoView = reveal; }, { once: true });
  return reveal;
}
let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  host.remove();
  host.replaceChildren();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/");
});

describe("comparison identity and configuration", () => {
  it("round trips independent slots, rejects malformed sources and preserves old same-dataset links", () => {
    const pair: [CompareSlot, CompareSlot] = [
      { dataset: "convergence", id: "er:weapon:1&amp=#", upgrade: 0, affinity: "ordinary", context: "pvp" },
      { dataset: "eldenring", id: "er:weapon:1", upgrade: 10, affinity: "cold", context: "pvp" },
    ];
    const parse = (hash: string) => parseCompareSlots(new URLSearchParams(hash.split("?")[1]), "convergence");
    expect(parse(compareSlotsHash(pair))).toEqual(pair);
    expect(parse(compareHash(pair))).toEqual(pair);
    for (const context of ["pve", "shared", undefined] as const) {
      const mixed: [CompareSlot, CompareSlot] = [pair[0], { ...pair[1], context }];
      expect(parse(compareHash(mixed))).toEqual(mixed);
    }
    expect(parse(compareSlotsHash([null, { dataset: "convergence", id: "boss", phase: 1 }]))).toEqual(
      [null, { dataset: "convergence", id: "boss", phase: 1 }]);
    expect(parse(compareHash([null, pair[1]]))).toEqual([null, pair[1]]);
    expect(parse("#/compare?id=a&id=b")).toEqual([{ dataset: mod.id, id: "a" }, { dataset: mod.id, id: "b" }]);
    expect(parse("#/compare?l=a&r=b&r_ds=base")).toEqual([{ dataset: mod.id, id: "a" }, { dataset: base.id, id: "b" }]);
    expect(parse("#/compare?l=a&l_ds=bad%2Fsource&r=b&r_upgrade=100&r_phase=-1")).toEqual([null, { dataset: mod.id, id: "b" }]);
  });

  it("preserves the selected member and each context across original links, swapping, sharing and realignment", async () => {
    const detail = vi.fn(async (source: string, _id: string, query: URLSearchParams) => {
      const result = weapon("剑", source === base.id ? 0 : 3, Number(query.get("upgrade_level")),
        query.get("affinity") ?? "standard");
      if (source === mod.id) {
        result.weapon_affinities = { canonical_entity_id: "same", variants: [{ entity_id: "member", label: "厚重" }], source_refs: [] };
        result.sections[0]!.data!.available_affinities = ["standard", "厚重"];
      }
      return result;
    });
    const initial: [CompareSlot, CompareSlot] = [
      { ...slots[0], context: "pvp", upgrade: 0, affinity: "standard" },
      { ...slots[1], id: "member", context: "shared", upgrade: 1, affinity: "厚重" },
    ];
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), {
      defaultDataset: base.id, slots: initial, datasets: [base, mod], onSlotsChange: changed,
    });
    const control = (key: string) => host.querySelector<HTMLSelectElement>('[data-compare-control="' + key + '"]')!;
    const change = (key: string, value: string) => {
      const field = control(key);
      field.value = value;
      field.dispatchEvent(new Event("change"));
    };
    await vi.waitFor(() => expect(control("context")).not.toBeNull());
    expect(control("context").value).toBe("");
    expect(host.querySelector(".comparison-baseline")).toBeNull();
    expect(detail.mock.calls.map(call => call[2].get("context"))).toEqual(["pvp", "shared"]);
    const links = [...host.querySelectorAll<HTMLAnchorElement>(".compare-slot-card__title")];
    expect(links[0]!.hash).toBe("#/entry/same?context=pvp&upgrade=0&affinity=standard");
    expect(links[1]!.hash).toBe("#/entry/member?context=shared&upgrade=1&affinity=" + encodeURIComponent("厚重"));
    host.querySelector<HTMLButtonElement>(".compare-swap")!.click();
    host.querySelector<HTMLButtonElement>('[data-action="copy-comparison"]')!.click();
    const copied = new URL(writeText.mock.calls[0]![0]).hash;
    const reopened = parseCompareSlots(new URLSearchParams(copied.split("?")[1]), base.id);
    expect(reopened).toEqual([initial[1], initial[0]]);
    dispose();
    dispose = mountComparison(host, clients(detail), { defaultDataset: base.id, slots: reopened, datasets: [base, mod], onSlotsChange: changed });
    await vi.waitFor(() => expect(control("align-upgrade")).not.toBeNull());
    change("align-upgrade", "1");
    await vi.waitFor(() => expect(control("align-affinity")).not.toBeNull());
    change("align-affinity", "heavy");
    await vi.waitFor(() => expect(control("context")).not.toBeNull());
    expect(host.querySelector(".comparison-baseline")).toBeNull();
    change("context", "shared");
    await vi.waitFor(() => expect(host.querySelector(".comparison-baseline")).not.toBeNull());
    expect(changed.mock.calls.at(-1)?.[0]).toMatchObject([
      { id: "member", context: "shared", upgrade: 1, affinity: "厚重" },
      { id: "same", context: "shared", upgrade: 1, affinity: "heavy" },
    ]);
    expect(host.querySelector("tbody tr td:last-child")?.textContent).toBe("-3");
  });

  it("refuses a response for another identity, then resets only the affected side", async () => {
    const detail = vi.fn(async (_source: string, _id: string, query: URLSearchParams) => {
      const result = weapon("剑", 5, Number(query.get("upgrade_level")));
      if (query.has("affinity")) result.entry.entity_id = "wrong";
      return result;
    });
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), {
      defaultDataset: base.id, datasets: [base, mod], onSlotsChange: changed,
      slots: [{ ...slots[0], upgrade: 1, context: "shared" }, { ...slots[1], affinity: "invalid" }],
    });
    await vi.waitFor(() => expect(host.querySelector(".compare-slot-problem")).not.toBeNull());
    expect(host.querySelector("table")).toBeNull();
    host.querySelector<HTMLButtonElement>('[data-compare-control="reset-right"]')!.click();
    await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
    expect(detail).toHaveBeenCalledTimes(3);
    expect(changed.mock.calls[0]?.[1]).toBe(compareSlotsHash([{ ...slots[0], upgrade: 1, context: "shared" }, slots[1]]));
  });

  it("keeps the mobile jump in place without painting a result row until both sides arrive", async () => {
    let complete!: (result: EntryDetailResponse) => void;
    const pending = new Promise<EntryDetailResponse>(resolve => { complete = resolve; });
    dispose = mountComparison(host, clients(async source => source === mod.id ? pending : weapon("剑", 5)), {
      defaultDataset: base.id, slots, datasets: [base, mod],
    });
    const jump = host.querySelector<HTMLButtonElement>(".compare-toolbar .compare-jump")!;
    const results = host.querySelector(".compare-results")!;
    expect(jump.hidden).toBe(false);
    expect(jump.disabled).toBe(true);
    await vi.waitFor(() => expect(host.querySelector(".compare-slot-card__title")?.textContent).toBe("剑"));
    expect(host.querySelector('[data-compare-side="right"] [aria-busy=true]')?.textContent).toContain("正在读取词条");
    expect(results.childElementCount).toBe(0);
    expect(results.getAttribute("aria-busy")).toBe("true");
    complete(weapon("大剑", 6));
    await vi.waitFor(() => expect(results.querySelector("table")).toBeTruthy());
    expect(results.getAttribute("aria-busy")).toBe("false");
    expect(jump.disabled).toBe(false);
    expect(jump.hidden).toBe(false);
  });

  it("holds the workbench height during a settings change without showing stale results", async () => {
    document.body.append(host);
    const detail = clients(async (source, _, query) => weapon(source, 5, Number(query.get("upgrade_level"))));
    dispose = mountComparison(host, detail, { defaultDataset: base.id, slots, datasets: [base, mod] });
    const panel = host.querySelector<HTMLElement>(".compare-results")!;
    const control = () => host.querySelector<HTMLButtonElement>('[data-compare-control="highest"]')!;
    await vi.waitFor(() => expect(control()).toBeTruthy());
    Object.defineProperty(panel, "offsetHeight", { value: 3024 });
    const metadata = [...host.querySelectorAll<HTMLElement>(".compare-slot-card__meta")];
    expect(metadata).toHaveLength(2);
    control().focus();
    const reveal = observeNextReveal();
    control().click();
    expect(metadata.every(item => item.isConnected && item.inert)).toBe(true);
    expect(panel.style.minHeight).toBe("3024px");
    expect(host.querySelector(".compare-results table")).toBeNull();
    expect(host.querySelector(".compare-results")?.getAttribute("aria-busy")).toBe("true");
    await vi.waitFor(() => expect(host.querySelector(".compare-results table")).toBeTruthy());
    expect(host.querySelector(".compare-slot-card__meta[inert]")).toBeNull();
    expect(host.querySelectorAll(".compare-slot-context")[1]?.textContent).toContain("+1");
    expect(panel.style.minHeight).toBe("");
    expect(document.activeElement).toBe(control());
    expect(reveal).toHaveBeenCalledWith({ block: "nearest", behavior: "instant" });
    expect(control().getAttribute("aria-pressed")).toBe("true");
  });

  it.each([false, true])("releases the table and respects a new focus during a refresh (failure=%s)", async fail => {
    document.body.append(host);
    const focusTarget = document.createElement("button");
    const detail = clients(async (source, _, query) => {
      const upgrade = Number(query.get("upgrade_level"));
      if (upgrade && fail && source === mod.id) throw new Error("offline");
      return weapon(source, 5, upgrade);
    });
    dispose = mountComparison(host, detail, { defaultDataset: base.id, slots, datasets: [base, mod] });
    host.append(focusTarget);
    const control = () => host.querySelector<HTMLButtonElement>('[data-compare-control="highest"]');
    await vi.waitFor(() => expect(control()).toBeTruthy());
    const panel = host.querySelector<HTMLElement>(".compare-results")!;
    control()!.click();
    expect(panel.getAttribute("aria-busy")).toBe("true");
    focusTarget.focus();
    await vi.waitFor(() => expect(panel.getAttribute("aria-busy")).toBe("false"));
    expect(panel.style.minHeight).toBe("");
    expect(Boolean(panel.querySelector("table"))).toBe(!fail);
    expect(Boolean(control())).toBe(!fail);
    expect(document.activeElement).toBe(focusTarget);
  });

  it.each(["above", "below"])("does not jump back to settings after scrolling %s them while the values load", async direction => {
    document.body.append(host);
    const detail = clients(async (source, _, query) => weapon(source, 5, Number(query.get("upgrade_level"))));
    dispose = mountComparison(host, detail, { defaultDataset: base.id, slots, datasets: [base, mod] });
    const control = () => host.querySelector<HTMLButtonElement>('[data-compare-control="highest"]')!;
    await vi.waitFor(() => expect(control()).toBeTruthy());
    control().focus();
    control().click();
    const toolbar = host.querySelector<HTMLElement>(".comparison-controls")!;
    const panel = host.querySelector<HTMLElement>(".compare-results")!;
    expect(toolbar.inert).toBe(true);
    const y = direction === "below" ? -320 : innerHeight + 80;
    vi.spyOn(toolbar, "getBoundingClientRect").mockReturnValue(new DOMRect(0, y, 300, 200));
    vi.spyOn(panel, "getBoundingClientRect").mockReturnValue(new DOMRect(0, y + 200, 300, 1800));
    await vi.waitFor(() => expect(panel.querySelector("table")).not.toBeNull());
    expect(toolbar.inert).toBe(false);
    expect(control().getAttribute("aria-pressed")).toBe("true");
    expect(document.activeElement).toBe(document.body);
  });

  it("restores a title and its controls only for the same ordered pair of editions", async () => {
    document.body.append(host);
    history.replaceState({ p10Navigation: 7 }, "", "/ui/" + compareSlotsHash(slots));
    const control = (key: string) => host.querySelector<HTMLButtonElement>(`[data-compare-control="${key}"]`)!;
    const right = () => host.querySelectorAll<HTMLAnchorElement>(".compare-slot-card__title")[1]!;
    const mount = async (build: string, pair = slots, version: string | null = "1.17") => {
      dispose?.();
      const api = clients(async source => ({
        ...weapon(source, 5), build_id: source === mod.id ? build : "base", data_version: source === mod.id ? version : "1.17",
      }));
      dispose = mountComparison(host, api, { defaultDataset: base.id, slots: pair, datasets: [base, mod] });
      await vi.waitFor(() => expect(control("raw")).toBeTruthy());
    };
    await mount("v1");
    const reveal = observeNextReveal();
    control("independent").click();
    expect(document.activeElement).toBe(control("independent"));
    expect(reveal).toHaveBeenCalledWith({ block: "nearest", behavior: "instant" });
    control("raw").click();
    host.addEventListener("click", e => e.preventDefault(), { once: true });
    right().click();
    expect(history.state.p10Navigation).toBe(7);
    const saved = history.state;
    await mount("v1");
    expect(document.activeElement).toBe(right());
    expect(control("raw").getAttribute("aria-pressed")).toBe("true");
    expect(control("independent").getAttribute("aria-pressed")).toBe("true");
    expect(control("right-upgrade")).toBeTruthy();
    for (const [build, version] of [["v2", "1.17"], ["v1", "1.18"], ["v1", null]] as const) {
      await mount(build, slots, version);
      expect(control("raw").getAttribute("aria-pressed")).toBe("false");
      expect(control("independent").getAttribute("aria-pressed")).toBe("false");
      expect(document.activeElement).not.toBe(right());
    }
    history.replaceState(saved, "");
    await mount("v1", [slots[1], slots[0]]);
    expect(control("independent").getAttribute("aria-pressed")).toBe("false");
    expect(document.activeElement).not.toBe(right());
  });

  it("returns from a title to the same local fields, change filter and baseline only for that visit", async () => {
    document.body.append(host);
    history.replaceState({ p10Navigation: 15 }, "", "/ui/" + compareSlotsHash(slots));
    let revision = "v1";
    const api = clients(async source => ({ ...metricWeapon(source), build_id: revision }));
    const field = () => host.querySelector<HTMLInputElement>(".comparison-filter__search")!;
    const right = () => host.querySelector<HTMLButtonElement>('[data-compare-baseline="right"]')!;
    const mount = async () => {
      dispose?.();
      dispose = mountComparison(host, api, { slots, defaultDataset: base.id, datasets: [base, mod] });
      await vi.waitFor(() => expect(field()).toBeTruthy());
    };
    const depart = () => {
      host.addEventListener("click", event => event.preventDefault(), { once: true });
      host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")!.click();
    };
    await mount();
    field().value = "力气";
    field().dispatchEvent(new Event("input"));
    host.querySelector<HTMLButtonElement>('[data-compare-filter="different"]')!.click();
    right().click();
    depart();
    expect(JSON.stringify(history.state)).not.toContain("力气");
    expect(location.hash).toBe(compareSlotsHash(slots));
    await mount();
    expect(field().value).toBe("力气");
    expect(right().getAttribute("aria-pressed")).toBe("true");
    expect(host.querySelectorAll(".comparison-table tbody tr:not([hidden])")).toHaveLength(1);
    depart();
    revision = "v2";
    await mount();
    expect(field().value).toBe("");
    expect(right().getAttribute("aria-pressed")).toBe("false");
    expect(history.state.p10Navigation).toBe(15);
  });

  it("restores a spell requirement on title return without requiring a weapon trial or storing the input", async () => {
    document.body.append(host);
    const spells: [CompareSlot, CompareSlot] = [{ dataset: base.id, id: "a" }, { dataset: base.id, id: "b" }];
    history.replaceState(null, "", "/ui/" + compareSlotsHash(spells));
    const api = clients(async (_source, id) => ({
      build_id: "v1", entry: { entity_id: id, entity_type: "sorcery", detail_kind: "spell", name_zh: "魔法" + id },
      sections: [{ kind: "spell", data: { stats: [{ requirements: { intelligence: 18 } }] } }],
    } as unknown as EntryDetailResponse));
    const field = () => host.querySelector<HTMLInputElement>('.requirement-inputs [data-attribute="intelligence"]')!;
    const mount = async () => {
      dispose?.();
      dispose = mountComparison(host, api, { slots: spells, defaultDataset: base.id, datasets: [base] });
      await vi.waitFor(() => expect(field()).toBeTruthy());
    };
    await mount();
    host.querySelector<HTMLDetailsElement>(".compare-requirements")!.open = true;
    field().value = "36";
    field().dispatchEvent(new Event("input"));
    host.addEventListener("click", event => event.preventDefault(), { once: true });
    host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")!.click();
    expect(JSON.stringify(history.state)).not.toContain("intelligence");
    expect(location.hash).toBe(compareSlotsHash(spells));
    await mount();
    expect(host.querySelector<HTMLDetailsElement>(".compare-requirements")!.open).toBe(true);
    expect(field().value).toBe("36");
    history.replaceState(null, "");
    await mount();
    expect(field().value).toBe("");
  });

  it.each([
    "title", "remove", "pending remove", "pending title", "picker", "wheel", "none",
  ])("honors the last action (%s) when restoring a slow comparison", async action => {
    document.body.append(host);
    const options = { defaultDataset: base.id, slots, datasets: [base, mod] };
    const right = () => host.querySelector<HTMLAnchorElement>('[data-compare-side="right"] .compare-slot-card__title');
    const remove = () => host.querySelector<HTMLButtonElement>('[data-compare-side="right"] .compare-slot-clear')!;
    const detail = (source: string) => ({ ...weapon("同名剑", 5), build_id: source });
    dispose = mountComparison(host, clients(async source => detail(source)), options);
    await vi.waitFor(() => expect(right()).toBeTruthy());
    host.querySelector<HTMLButtonElement>('[data-compare-control="independent"]')!.click();
    host.addEventListener("click", e => e.preventDefault(), { once: true });
    vi.spyOn(right()!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, -40, 120, 20));
    right()!.click();
    dispose();

    const scroll = vi.fn();
    vi.stubGlobal("scrollBy", scroll);
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(20);
    let release!: () => void;
    dispose = mountComparison(host, clients(async source => {
      if (source === mod.id) await new Promise<void>(resolve => { release = resolve; });
      return detail(source);
    }), { ...options, slots: action === "pending title" ? [slots[0], { ...slots[1], label: "同名剑" }] : slots });
    await vi.waitFor(() => expect(host.querySelector('[data-compare-side="left"] .compare-slot-card__title')).toBeTruthy());
    if (action === "pending title") right()!.focus();
    else expect(right()).toBeNull();
    if (action === "pending remove" || action === "picker") {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true }));
      remove().focus();
    }
    if (action === "picker") host.querySelector<HTMLInputElement>('[data-compare-side="right"] .compare-picker__input')!.focus();
    if (action === "title") host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")!.focus();
    if (action === "remove") host.querySelector<HTMLButtonElement>(".compare-slot-clear")!.focus();
    if (action === "wheel") window.dispatchEvent(new WheelEvent("wheel"));
    const focused = document.activeElement;
    const reveal = action === "none" && observeNextReveal();
    release();
    await vi.waitFor(() => expect(host.querySelector('[data-compare-control="right-upgrade"]')).toBeTruthy());
    expect(right()).toBeTruthy();
    if (action === "none") {
      expect(document.activeElement).toBe(right());
      expect(scroll).toHaveBeenCalledExactlyOnceWith({ top: 40, behavior: "instant" });
      expect(reveal).toHaveBeenCalledWith({ block: "nearest", behavior: "instant" });
      return;
    }
    expect(scroll).not.toHaveBeenCalled();
    if (action === "pending remove") {
      expect(document.activeElement).toBe(remove());
      remove().click();
      expect(right()).toBeNull();
      expect(host.querySelector(".compare-slot-card__title")).toBeTruthy();
    } else {
      expect(document.activeElement).toBe(action === "pending title" ? right() : focused);
    }
  });

  it("keeps focus on remove when the slow side fails and adds a retry button", async () => {
    document.body.append(host);
    let fail!: () => void;
    const api = clients(async source => {
      if (source === mod.id) await new Promise<void>((_, reject) => { fail = () => reject(new Error("offline")); });
      return weapon(source, 5);
    });
    dispose = mountComparison(host, api, { defaultDataset: base.id, slots, datasets: [base, mod] });
    const remove = () => host.querySelector<HTMLButtonElement>('[data-compare-side="right"] .compare-slot-clear')!;
    remove().focus();
    fail();
    await vi.waitFor(() => expect(host.querySelector(".compare-slot-problem")).toBeTruthy());
    expect(document.activeElement).toBe(remove());
  });

  it.each(["ready", "failed", "cancelled", "disposed"])("keeps a pressed slot mounted until the gesture settles (%s)", async mode => {
    document.body.append(host);
    let release!: () => void;
    const api = clients(async source => {
      if (source === mod.id) {
        await new Promise<void>(resolve => { release = resolve; });
        if (mode === "failed") throw new Error("offline");
      }
      return weapon(source, 5);
    });
    const read = vi.fn();
    const changed = vi.fn();
    dispose = mountComparison(host, api, {
      defaultDataset: base.id, slots, datasets: [base, mod], onSlotsRead: read, onSlotsChange: changed,
    });
    const right = host.querySelector<HTMLElement>('[data-compare-side="right"]')!;
    const remove = right.querySelector<HTMLButtonElement>(".compare-slot-clear")!;
    await vi.waitFor(() => expect(host.querySelector(".compare-slot-card__title")?.textContent).toBe(base.id));
    read.mockClear();
    function pointer(type: string) {
      remove.dispatchEvent(new PointerEvent(type, { bubbles: true, isPrimary: true, pointerId: 3 }));
    }
    pointer("pointerdown");
    release();
    await vi.waitFor(() => expect(read).toHaveBeenCalledOnce());
    expect(right.querySelector(".compare-slot-clear")).toBe(remove);
    expect(right.querySelector(".compare-slot-card__title, .compare-slot-retry")).toBeNull();
    if (mode === "cancelled" || mode === "disposed") {
      if (mode === "disposed") dispose!();
      pointer("pointercancel");
      expect(changed).not.toHaveBeenCalled();
      expect(right.querySelector(".compare-slot-card__title")?.textContent).toBe(mode === "cancelled" ? mod.id : undefined);
    } else {
      pointer("pointerup");
      remove.click();
      expect(changed).toHaveBeenCalledOnce();
      expect(changed.mock.lastCall![0][1]).toBeNull();
      expect(right.querySelector(".compare-slot-card__title, .compare-slot-actions")).toBeNull();
      expect(host.querySelector("table")).toBeNull();
      expect(document.activeElement).toBe(right.querySelector(".compare-slot-card__dataset"));
    }
  });

  it("uses the existing numbers for raw parameters and offers independent controls without refetching", async () => {
    const detail = vi.fn(async (source: string, _id: string, query: URLSearchParams) => {
      const result = weapon("剑", 3, Number(query.get("upgrade_level")));
      const stat = (result.sections[0]!.data!.stats as object[])[0]!;
      Object.assign(stat, { attack_power: { physical: source === base.id ? 12.23456 : 12.98765 } });
      return result;
    });
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), { defaultDataset: base.id, slots, datasets: [base, mod], onSlotsChange: changed });
    const control = (key: string) => host.querySelector<HTMLButtonElement>('[data-compare-control="' + key + '"]')!;
    const value = () => [...host.querySelectorAll("tbody tr")].find(row => row.textContent?.includes("物理基础攻击"))?.lastChild?.textContent;
    await vi.waitFor(() => expect(value()).toBe("0"));
    const raw = control("raw");
    const level = control("upgrade");
    const field = host.querySelector(".requirement-inputs input");
    expect(field).toBeTruthy();
    raw.click();
    expect(control("raw")).toBe(raw);
    expect(control("upgrade")).toBe(level);
    expect(host.querySelector(".requirement-inputs input")).toBe(field);
    expect(value()).toBe("+0.75309");
    host.querySelector<HTMLButtonElement>('[data-compare-baseline="right"]')!.click();
    expect(value()).toBe("-0.75309");
    control("independent").click();
    expect(control("left-upgrade")).not.toBeNull();
    expect(control("right-upgrade")).not.toBeNull();
    expect(control("left-context").value).toBe("shared");
    expect(control("right-context").value).toBe("shared");
    const columns = [...host.querySelectorAll(".comparison-sides > div")];
    expect(columns).toHaveLength(2);
    for (const [index, column] of columns.entries()) {
      const side = index ? "right-" : "left-";
      expect([...column.querySelectorAll("select")].map(select => select.dataset.compareControl)).toEqual(
        ["context", "upgrade", "affinity"].map(name => side + name));
    }
    expect(control("raw").getAttribute("aria-pressed")).toBe("true");
    expect(changed).not.toHaveBeenCalled();
    expect(detail).toHaveBeenCalledTimes(2);
    const right = control("right-upgrade");
    right.value = "1";
    right.dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(host.querySelector("table")?.dataset.delta).toBe("false"));
    expect(detail).toHaveBeenCalledTimes(3);
    expect(changed.mock.calls[0]?.[1]).toBe(compareSlotsHash([slots[0], { ...slots[1], upgrade: 1 }]));
    const leftContext = control("left-context");
    leftContext.value = "pvp";
    leftContext.dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(host.querySelector("table")?.dataset.delta).toBe("false"));
    expect(changed.mock.calls.at(-1)?.[1]).toBe(compareSlotsHash([{ ...slots[0], context: "pvp" }, { ...slots[1], upgrade: 1 }]));
    expect(detail).toHaveBeenCalledTimes(4);
  });

  it("keeps the ready side usable throughout a slow or failed foreign request, retry and swap", async () => {
    document.body.append(host);
    let fail!: () => void;
    const detail = vi.fn((source: string) => source === base.id
      ? Promise.resolve(weapon("原版剑", 8))
      : new Promise<EntryDetailResponse>((_, reject) => { fail = () => reject(new Error("failed")); }));
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), {
      defaultDataset: base.id, slots, datasets: [base, mod], onSlotsChange: changed, returnSearchHash: "#/search?q=sword",
    });
    await vi.waitFor(() => expect(host.querySelector(".compare-slot-card__title")?.textContent).toBe("原版剑"));
    expect(host.querySelector("table")).toBeNull();
    expect(host.querySelector<HTMLAnchorElement>(".compare-toolbar a")?.hash).toBe("#/search?q=sword");
    const ready = host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")!;
    ready.focus();
    fail();
    await vi.waitFor(() => expect(host.textContent).toContain("部分资料读取失败"));
    expect(document.activeElement).toBe(ready);
    expect(host.querySelector(".compare-slot-card__title")?.textContent).toBe("原版剑");
    detail.mockResolvedValueOnce(weapon("法魂剑", 10));
    const retry = host.querySelector<HTMLButtonElement>('[data-compare-side="right"] .compare-slot-actions button')!;
    retry.focus();
    retry.click();
    await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
    expect(document.activeElement).toBe(host.querySelector('[data-compare-side="right"] .compare-slot-card__title'));
    expect(detail.mock.calls.map(call => call[0])).toEqual([base.id, mod.id, mod.id]);
    expect(host.querySelector("tbody td:last-child")?.textContent).toBe("+2");
    host.querySelector<HTMLButtonElement>(".compare-swap")!.click();
    expect(host.querySelector("tbody td:last-child")?.textContent).toBe("-2");
    expect(host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")?.href).toContain("?dataset=convergence#/entry/same");
    expect(changed.mock.calls.at(-1)?.[1]).toBe(compareSlotsHash([slots[1], slots[0]]));
    expect(detail).toHaveBeenCalledTimes(3);
  });

  it("does not assume the same ID exists when the source dataset changes", async () => {
    const detail = vi.fn(async () => weapon("原版剑", 3));
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), { defaultDataset: base.id, slots: [slots[0], null],
      datasets: [base, mod], onSlotsChange: changed });
    await vi.waitFor(() => expect(host.textContent).toContain("原版剑"));
    const select = host.querySelector<HTMLSelectElement>(".compare-slot-card__dataset")!;
    select.value = mod.id;
    select.dispatchEvent(new Event("change"));
    expect(detail).toHaveBeenCalledTimes(1);
    expect(changed).toHaveBeenCalledWith([null, null], "#/compare");
    expect(host.querySelector<HTMLInputElement>(".compare-picker__input")?.value).toBe("原版剑");
    expect(host.querySelector(".compare-slot-card__title")).toBeNull();
  });

  it("offers the appropriate toolbar actions for two, one and zero slots without a duplicate count", async () => {
    dispose = mountComparison(host, clients(async source => weapon(source, 5)), {
      defaultDataset: base.id, slots, datasets: [base, mod],
    });
    await vi.waitFor(() => expect(host.querySelector(".comparison-table")).toBeTruthy());
    const swap = host.querySelector<HTMLButtonElement>(".compare-swap")!;
    const share = host.querySelector<HTMLButtonElement>('[data-action="copy-comparison"]')!;
    expect(host.querySelector(".compare-count")).toBeNull();
    expect([swap.hidden, share.hidden]).toEqual([false, false]);
    host.querySelector<HTMLButtonElement>(".compare-slot-clear")!.click();
    expect([swap.hidden, share.hidden]).toEqual([true, false]);
    expect(host.querySelector('[data-compare-side="right"] a')).toBeTruthy();
    host.querySelector<HTMLButtonElement>(".compare-slot-clear")!.click();
    expect([swap.hidden, share.hidden]).toEqual([true, true]);
  });

  it("shares exact configurations and lets the reader isolate differences without dropping zero", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    history.replaceState(null, "", "/ui/?dataset=convergence&ignored=1#/compare");
    const detail = vi.fn(async (source: string, _id: string, query: URLSearchParams) =>
      weapon("剑", source === mod.id ? 4 : 0, Number(query.get("upgrade_level") ?? 0)));
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), {
      defaultDataset: mod.id, slots, datasets: [base, mod], onSlotsChange: changed,
    });
    await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
    expect(host.querySelector(".cell-zero")?.textContent).toBe("0");
    host.querySelector<HTMLButtonElement>('[data-compare-filter="different"]')!.click();
    expect(host.querySelectorAll("tbody tr:not([hidden])")).toHaveLength(1);
    expect(host.querySelector("tbody tr:not([hidden])")?.textContent).toContain("重量");
    const level = host.querySelector<HTMLSelectElement>('[data-compare-control="upgrade"]')!;
    expect(level.options).toHaveLength(2);
    level.value = "1";
    level.dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
    expect(detail.mock.calls.at(-1)?.[2].get("upgrade_level")).toBe("1");
    const hash = "#/compare?l_ds=eldenring&l=same&l_upgrade=1&r_ds=convergence&r=same&r_upgrade=1";
    expect(changed.mock.calls.at(-1)?.[1]).toBe(hash);
    host.querySelector<HTMLButtonElement>('[data-action="copy-comparison"]')!.click();
    expect(writeText).toHaveBeenCalledWith(window.location.origin + "/ui/?dataset=convergence" + hash);
    expect(host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")?.hash).toBe("#/entry/same?upgrade=1");
  });

  it.each([true, false])("only reuses local metric filters for an unchanged translated pair (%s)", async same => {
    document.body.append(host);
    const get = vi.fn(async (source: string, _id: string, query: URLSearchParams) => ({
      ...metricWeapon(source, query), build_id: "build-" + source,
    }));
    const options = { defaultDataset: base.id, slots, datasets: [base, mod] };
    let capture: () => ComparisonTranslation;
    const search = () => host.querySelector<HTMLInputElement>(".comparison-filter__search");
    const baseline = () => host.querySelector<HTMLButtonElement>('[data-compare-baseline="right"]')!;
    dispose = mountComparison(host, clients(get), { ...options, onTranslate: fn => { capture = fn; } });
    await vi.waitFor(() => expect(search()).toBeTruthy());
    search()!.value = "STR";
    search()!.dispatchEvent(new Event("input"));
    baseline().click();
    const translation = capture!();
    dispose();
    setLocale("en", false);
    dispose = mountComparison(host, clients(get), {
      ...options, translation, slots: same ? slots : [{ ...slots[0], upgrade: 1 }, { ...slots[1], upgrade: 1 }],
    });
    await vi.waitFor(() => expect(search()).toBeTruthy());
    expect(search()!.value).toBe(same ? "STR" : "");
    expect(baseline().getAttribute("aria-pressed")).toBe(String(same));
    expect(JSON.stringify(history.state ?? {})).not.toContain("STR");
    expect(get).toHaveBeenCalledTimes(same ? 2 : 4);
  });

  it.each([true, false])("keeps blank and invalid points across language changes only for the same original pair (%s)", async same => {
    document.body.append(host);
    const read = vi.fn(async (source: string, _id: string, query: URLSearchParams) => ({
      ...metricWeapon(source, query), build_id: "local-build",
    }));
    const pair: [CompareSlot, CompareSlot] = [{ ...slots[0] }, { ...slots[0] }];
    const options = { defaultDataset: base.id, datasets: [base], slots: pair };
    let capture!: () => ComparisonTranslation;
    const panel = () => host.querySelector<HTMLDetailsElement>(".compare-requirements")!;
    const field = (name: string) => panel().querySelector<HTMLInputElement>(`input[data-attribute="${name}"]`)!;
    dispose = mountComparison(host, clients(read), { ...options, onTranslate: fn => { capture = fn; } });
    await vi.waitFor(() => expect(panel()).toBeTruthy());
    panel().open = true;
    field("strength").value = "0073x";
    field("strength").dispatchEvent(new Event("input"));
    const translation = capture();
    dispose();
    setLocale("en", false);
    dispose = mountComparison(host, clients(read), {
      ...options, translation, slots: same ? pair : [{ ...pair[0], upgrade: 1 }, pair[1]],
    });
    await vi.waitFor(() => expect(panel()).toBeTruthy());
    expect(panel().open).toBe(same);
    expect(field("strength").value).toBe(same ? "0073x" : "");
    expect(field("strength").getAttribute("aria-invalid")).toBe(String(same));
    expect(field("dexterity").value).toBe("");
    expect(JSON.stringify([history.state, location.href, localStorage, sessionStorage])).not.toContain("0073x");
  });

  it.each([undefined, "", "   ", 42])("neither remembers nor reuses a column without a build ID (%j)", async build => {
    history.replaceState({ p10Navigation: 7 }, "", "/ui/" + compareSlotsHash(slots));
    let translated = false;
    const get = vi.fn(async (source: string) => {
      const incomplete = source === mod.id && !translated;
      return Object.assign(weapon(source, incomplete ? 6 : 13), { build_id: incomplete ? build : source });
    });
    const options = { defaultDataset: base.id, slots, datasets: [base, mod] };
    let capture!: () => ComparisonTranslation;
    const raw = () => host.querySelector<HTMLButtonElement>('[data-compare-control="raw"]');
    const baseline = () => host.querySelector<HTMLButtonElement>('[data-compare-baseline="right"]')!;
    dispose = mountComparison(host, clients(get), { ...options, onTranslate: fn => { capture = fn; } });
    await vi.waitFor(() => expect(raw()).toBeTruthy());
    raw()!.click();
    baseline().click();
    const translation = capture();
    dispose();
    setLocale("en", false);
    translated = true;
    dispose = mountComparison(host, clients(get), { ...options, translation });
    await vi.waitFor(() => expect(raw()).toBeTruthy());
    expect(get.mock.calls.map(([source]) => source)).toEqual([base.id, mod.id, mod.id]);
    expect(history.state).toEqual({ p10Navigation: 7 });
    expect(raw()!.getAttribute("aria-pressed")).toBe("false");
    expect(baseline().getAttribute("aria-pressed")).toBe("false");
    expect(host.querySelector(".comparison-table tbody tr td:nth-of-type(2)")?.textContent).toBe("13");
  });

  it("keeps the stat filter local across upgrades and swaps the two source versions with their values", async () => {
    document.body.append(host);
    const detail = vi.fn(async (source: string, _id: string, query: URLSearchParams) => metricWeapon(source, query));
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), {
      defaultDataset: base.id, slots, datasets: [{ ...base, version: "1.16" }, { ...mod, version: "2.4" }],
      onSlotsChange: changed,
    });
    const search = () => host.querySelector<HTMLInputElement>(".comparison-filter__search")!;
    const versions = () => [...host.querySelectorAll(".comparison-version")].map(el => el.textContent);
    const rows = () => host.querySelectorAll("tbody tr:not([hidden])");
    await vi.waitFor(() => expect(search()).not.toBeNull());
    expect(versions()).toEqual(["1.16", "2.4"]);
    search().focus();
    search().value = "STR";
    search().dispatchEvent(new Event("input"));
    expect(rows()).toHaveLength(2);
    host.querySelector<HTMLButtonElement>('[data-compare-filter="different"]')!.click();
    expect(rows()).toHaveLength(1);
    expect(rows()[0]?.textContent).toContain("力气需求");
    expect(changed).not.toHaveBeenCalled();
    const level = host.querySelector<HTMLSelectElement>('[data-compare-control="upgrade"]')!;
    level.value = "1";
    level.dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(search()?.value).toBe("STR"));
    expect(rows()).toHaveLength(1);
    host.querySelector<HTMLButtonElement>(".compare-swap")!.click();
    expect(versions()).toEqual(["2.4", "1.16"]);
    expect(rows()[0]?.lastElementChild?.textContent).toBe("-4");
    expect(changed.mock.calls.at(-1)?.[1]).not.toContain("STR");
    expect(search().value).toBe("STR");
    search().focus();
    search().value = "防御减伤";
    search().dispatchEvent(new Event("input"));
    expect(rows()).toHaveLength(0);
    expect(host.querySelector(".comparison-filter__status")?.textContent).toContain("没有匹配项");
    search().dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(search().value).toBe("");
    expect(document.activeElement).toBe(search());
    expect(rows()).toHaveLength(1);
    expect(detail).toHaveBeenCalledTimes(4);
  });

  it("pins an explicitly chosen baseline to the entry through swaps without changing comparison links", async () => {
    document.body.append(host);
    const detail = vi.fn(async (source: string) => weapon("剑", source === base.id ? 5 : 3));
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), {
      defaultDataset: base.id, slots, datasets: [{ ...base, version: "1.16" }, { ...mod, version: "2.4" }],
      onSlotsChange: changed,
    });
    const baseline = (side: string) => host.querySelector<HTMLButtonElement>('[data-compare-baseline="' + side + '"]')!;
    const delta = () => host.querySelector("tbody td:last-child")?.textContent;
    await vi.waitFor(() => expect(delta()).toBe("-2"));
    const right = baseline("right");
    right.focus();
    right.click();
    expect(document.activeElement).toBe(right);
    expect(delta()).toBe("+2");
    expect(changed).not.toHaveBeenCalled();
    expect(right.closest("th")?.querySelector(".comparison-source")?.textContent).toContain("2.4");
    host.querySelector<HTMLButtonElement>(".compare-swap")!.click();
    expect(baseline("left").getAttribute("aria-pressed")).toBe("true");
    expect(baseline("left").closest("th")?.querySelector(".comparison-source")?.textContent).toContain("2.4");
    expect(delta()).toBe("+2");
    expect(detail).toHaveBeenCalledTimes(2);
    expect(changed.mock.calls[0]?.[1]).not.toContain("baseline");
    expect(changed.mock.calls[0]?.[0]?.[0].dataset).toBe(mod.id);
  });

  it("rechecks a failed slot's setup on retry and excludes it from links if the build changed", async () => {
    document.body.append(host);
    const slot: CompareSlot = {
      dataset: base.id, id: "er:weapon:3000000", context: "shared", upgrade: 1, affinity: "standard",
      setup: { build: "old", ash: "er:gem:30100", coating: "" },
    };
    const detail = weapon("剑", 3, 1);
    detail.entry.entity_id = slot.id;
    detail.build_id = "new";
    const read = vi.fn(async () => detail).mockRejectedValueOnce(new Error("offline"));
    const changed = vi.fn();
    dispose = mountComparison(host, clients(read), {
      defaultDataset: base.id, slots: [slot, null], datasets: [base], onSlotsChange: changed,
    });
    await vi.waitFor(() => expect(host.querySelector(".compare-slot-retry")).toBeTruthy());
    expect(changed.mock.calls.at(-1)?.[1]).not.toContain("l_ash");
    host.querySelector<HTMLButtonElement>(".compare-slot-retry")!.click();
    await vi.waitFor(() => expect(host.textContent).toContain("无法确认原有战灰是否适用，已卸下"));
    expect(changed.mock.calls.at(-1)?.[1]).not.toContain("l_ash");
    expect(host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")?.hash).not.toContain("ash=");
    expect(read).toHaveBeenCalledTimes(2);
  });

  it("never computes a cross-dataset delta on different configurations", async () => {
    dispose = mountComparison(host, clients(async source => weapon("剑", 5, source === mod.id ? 1 : 0)), {
      defaultDataset: base.id, slots, datasets: [base, mod],
    });
    await vi.waitFor(() => expect(host.textContent).toContain("已隐藏差值"));
    expect(host.querySelectorAll("thead th")).toHaveLength(3);
    expect(host.querySelector(".comparison-filter")).toBeNull();
  });

  it("uses the actual shared and per-side upgrade limits and lets unavailable configurations be reset", async () => {
    document.body.append(host);
    const detail = vi.fn(async (source: string, _id: string, query: URLSearchParams) => {
      const result = weapon("剑", 5, Number(query.get("upgrade_level") ?? 0));
      result.sections[0]!.data!.available_upgrade_levels = source === base.id ? [0, 10, 25] : [0, 10];
      if (query.get("affinity") === "invalid") result.sections[0]!.data = null;
      return result;
    });
    const changed = vi.fn();
    dispose = mountComparison(host, clients(detail), {
      defaultDataset: base.id, slots: [{ ...slots[0], affinity: "invalid" }, slots[1]],
      datasets: [base, mod], onSlotsChange: changed,
    });
    const control = (name: string) => host.querySelector<HTMLButtonElement>('[data-compare-control="' + name + '"]');
    await vi.waitFor(() => expect(host.textContent).toContain("左侧缺少当前配置的数值"));
    control("reset")!.click();
    await vi.waitFor(() => expect(control("common")?.textContent).toContain("+10"));
    expect(host.querySelector("table")?.dataset.delta).toBe("false");
    expect(host.textContent).toContain("强化上限不同");
    expect(control("base")?.getAttribute("aria-pressed")).toBe("false");
    control("base")!.click();
    await vi.waitFor(() => expect(host.querySelector("table")?.dataset.delta).toBe("true"));
    expect(changed.mock.calls.at(-1)?.[0].map((slot: CompareSlot) => slot.upgrade)).toEqual([0, 0]);
    control("highest")!.click();
    await vi.waitFor(() => expect(host.textContent).toContain("已隐藏差值"));
    expect(changed.mock.calls.at(-1)?.[0].map((slot: CompareSlot) => slot.upgrade)).toEqual([25, 10]);
    control("common")!.click();
    await vi.waitFor(() => expect(host.querySelector(".comparison-filter")).not.toBeNull());
    expect(changed.mock.calls.at(-1)?.[0].map((slot: CompareSlot) => slot.upgrade)).toEqual([10, 10]);
    control("highest")!.click();
    await vi.waitFor(() => expect(control("align-upgrade")).toBeTruthy());
    const align = control("align-upgrade")!;
    align.focus();
    align.value = "10";
    align.dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(control("align-upgrade")).toBeNull());
    expect(document.activeElement).toBe(control("left-upgrade"));
    control("reset")!.focus();
    control("reset")!.click();
    await vi.waitFor(() => expect(control("reset")).toBeNull());
    expect(document.activeElement).toBe(control("left-upgrade"));
  });
});

it("keeps guide facts bilingual and independent from base-game stat comparisons", async () => {
  setLocale("en", false);
  const detail = vi.fn(async (source: string, _id: string, _query: URLSearchParams) => {
    const result = weapon("Sword", 3);
    if (source === guide.id) {
      result.entry.detail_kind = "generic";
      result.mod_item = {
        summary_zh: "重铸说明", summary_en: "Reforged summary", sources: [],
        facts: [
          { label_zh: "获取", label_en: "Acquisition", value_zh: "测试商人", value_en: "Test merchant" },
          { label_zh: "版本", label_en: "Version", value_zh: guide.version, value_en: guide.version },
        ],
      };
    }
    return result;
  });
  dispose = mountRegisteredComparison(host, clients(detail), Promise.resolve({ datasets: [base, guide, mod] }), {
    slots: [slots[0], { dataset: guide.id, id: "same", upgrade: 12 }], defaultDataset: base.id,
    selectedDatasets: [base.id, guide.id],
  });
  await vi.waitFor(() => expect(host.textContent).toContain("Test merchant"));
  expect(host.textContent).toContain("Reforged summary");
  expect(host.textContent).not.toContain("重铸说明");
  expect(host.textContent).toContain("2.3.4.1");
  expect(host.querySelector(".comparison-version")?.textContent).toBe("2.3.4.1");
  expect(host.querySelector('[data-compare-side="right"] .compare-slot-source')?.textContent).toContain("2.3.4.1");
  expect(host.textContent).not.toContain("2026-12-25");
  expect(host.textContent).not.toContain(guide.version);
  const option = host.querySelector<HTMLOptionElement>('option[value="reforged-guide"]')!;
  expect(option.title).toBe("2.3.4.1");
  expect(host.querySelectorAll("thead th")).toHaveLength(3);
  expect(host.querySelectorAll(".entry-thumbnail, [data-compare-control], .diff-neutral")).toHaveLength(0);
  expect(detail.mock.calls.find(call => call[0] === guide.id)?.[2].size).toBe(0);
});

it("does not turn an older data revision into a Mod release when the registry only has a guide date", async () => {
  const current = { ...guide, version: "guide-2026-12-26.5" };
  dispose = mountComparison(host, clients(async source => {
    const result = weapon("剑", 3);
    if (source === current.id) {
      result.entry.detail_kind = "generic";
      result.data_version = "10-guide-2026-12-25.1";
      result.mod_item = { summary_zh: "图鉴内容", summary_en: "Guide", sources: [], facts: [
        { label_zh: "版本", label_en: "Version", value_zh: current.version, value_en: current.version },
      ] };
    }
    return result;
  }), {
    defaultDataset: base.id, datasets: [base, current],
    slots: [slots[0], { dataset: current.id, id: "same" }],
  });
  await vi.waitFor(() => expect(host.textContent).toContain("图鉴内容"));
  expect(host.querySelector('[data-compare-side="right"] .compare-slot-source')?.textContent).toContain("图鉴");
  expect(host.querySelector('option[value="reforged-guide"]')?.getAttribute("title")).toBeNull();
  expect(host.querySelector(".comparison-version")).toBeNull();
  expect(host.textContent).not.toMatch(/2026-12|guide-|v10/);
});

it("offers basic settings for a native and guide pair, leaving the guide source and identity intact", async () => {
  document.body.append(host);
  const detail = vi.fn(async (source: string, _id: string, query: URLSearchParams) => {
    const result = weapon("剑", 6, Number(query.get("upgrade_level") ?? 0));
    if (source === guide.id) {
      result.entry.detail_kind = "generic";
      result.mod_item = { summary_zh: "说明", summary_en: "Summary", facts: [],
        sources: [{ url: "https://example.invalid/", revision: "r1", locator: "row" }] };
      result.mod_stats = { weight: 4.5 };
    }
    return result;
  });
  const changed = vi.fn();
  dispose = mountComparison(host, clients(detail), {
    defaultDataset: base.id, datasets: [base, guide],
    slots: [{ ...slots[0]!, upgrade: 1 }, { dataset: guide.id, id: "same" }], onSlotsChange: changed,
  });
  const reset = () => host.querySelector<HTMLButtonElement>('[data-action="compare-base-settings"]');
  await vi.waitFor(() => expect(reset()).not.toBeNull());
  expect(host.querySelector(".comparison-baseline")).toBeNull();
  reset()!.click();
  await vi.waitFor(() => expect(host.querySelector("tbody td:last-child")?.textContent).toBe("-1.5"));
  expect(reset()).toBeNull();
  expect(changed.mock.calls[0]?.[0].map((s: CompareSlot) => s.dataset)).toEqual([base.id, guide.id]);
  expect(changed.mock.calls[0]?.[1]).not.toContain("upgrade");
  expect(detail.mock.calls.filter(([dataset]) => dataset === guide.id)).toHaveLength(1);
  const sources = [...host.querySelectorAll("thead")].map(head =>
    [...head.querySelectorAll(".comparison-source")].map(el => el.textContent));
  expect(sources).toHaveLength(2);
  expect(sources[0]).toEqual(sources[1]);
});

it("supports arrow navigation and Enter in the picker without submitting during IME composition", async () => {
  document.body.append(host);
  const catalog = vi.fn(async () => ({ items: [
    { id: "first", name: "第一个", type: "weapon" },
    { id: "second", name: "第二个", type: "weapon" },
  ] }));
  const api = clients(async () => weapon("第二个", 4));
  const changed = vi.fn();
  Object.assign(api, { catalog });
  dispose = mountComparison(host, api, { defaultDataset: base.id, slots: [null, null], datasets: [base], onSlotsChange: changed });
  const input = host.querySelector<HTMLInputElement>(".compare-picker__input")!;
  input.focus();
  await vi.waitFor(() => expect(host.querySelectorAll('[role="option"]')).toHaveLength(2));
  const press = (key: string, isComposing = false) => input.dispatchEvent(new KeyboardEvent("keydown", { key, isComposing }));
  press("Enter", true);
  expect(changed).not.toHaveBeenCalled();
  press("ArrowDown"); press("ArrowDown");
  expect(host.querySelector('[aria-selected="true"]')?.textContent).toContain("第二个");
  press("Enter");
  expect(changed.mock.calls[0]?.[0][0]).toMatchObject({ dataset: "eldenring", id: "second" });
  expect(input.getAttribute("aria-expanded")).toBe("false");
});

it("keeps an in-flight picker request on repeated Enter and retries a failure once", async () => {
  document.body.append(host);
  const api = clients(async () => weapon("名刀月隐", 5));
  const catalog = vi.fn()
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue({ items: [{ id: "same", type: "weapon", name: "名刀月隐" }] });
  Object.assign(api, { catalog });
  dispose = mountComparison(host, api, { defaultDataset: base.id, slots: [null, null], datasets: [base] });
  const field = host.querySelector<HTMLInputElement>(".compare-picker__input")!;
  const press = (key: string) => field.dispatchEvent(new KeyboardEvent("keydown", { key }));
  field.value = "名刀月隐";
  field.focus();
  press("Enter"); press("Escape"); press("Enter");
  expect(catalog).toHaveBeenCalledOnce();
  await vi.waitFor(() => expect(host.querySelector(".compare-picker__status")?.textContent).toContain("重试"));
  press("Enter"); press("Enter");
  await vi.waitFor(() => expect(host.querySelector(".compare-picker__option")?.textContent).toContain("名刀月隐"));
  expect(catalog).toHaveBeenCalledTimes(2);
  expect(field.getAttribute("aria-expanded")).toBe("true");
  expect(document.activeElement).toBe(field);
});

it("waits for a choice when a spell and an item have the same name", async () => {
  document.body.append(host);
  const api = clients(async () => weapon("剑", 5));
  Object.assign(api, { catalog: async () => ({ items: [
    { id: "other", name: "战灰：黄金树立誓", type: "ash_of_war" },
    { id: "item", name: "黄金树立誓", type: "consumable" },
    { id: "spell", name: "黄金树立誓", type: "incantation" },
  ] }) });
  const changed = vi.fn();
  dispose = mountComparison(host, api, { defaultDataset: base.id, slots: [null, null], datasets: [base], onSlotsChange: changed });
  const input = host.querySelector<HTMLInputElement>(".compare-picker__input")!;
  input.value = "黄金树立誓";
  const position = vi.spyOn(input, "getBoundingClientRect").mockReturnValue(new DOMRect(16, innerHeight - 100, 128, 44));
  input.focus();
  await vi.waitFor(() => expect(host.querySelectorAll('[role="option"]')).toHaveLength(3));
  const press = (key: string) => input.dispatchEvent(new KeyboardEvent("keydown", { key }));
  const list = host.querySelector<HTMLElement>(".compare-picker__results")!;
  expect(list.style.bottom).toBe("100%");
  press("Escape");
  position.mockReturnValue(new DOMRect(16, 24, 128, 44));
  input.click();
  expect(list.style.bottom).toBe("");
  press("Enter");
  expect(changed).not.toHaveBeenCalled();
  expect(document.activeElement).toBe(input);
  expect(host.querySelector('[aria-selected="true"]')?.textContent).toContain("消耗品");
  press("ArrowDown");
  press("Enter");
  expect(changed.mock.calls[0]?.[0][0]).toMatchObject({ id: "spell", type: "incantation" });
});

it("labels each column with the selected enemy phase, including after a swap", async () => {
  const detail = {
    entry: { entity_id: "same", entity_type: "boss", detail_kind: "boss", name_zh: "首领" },
    sections: [{ kind: "enemy", data: { stats: [{ phase: "一阶段", hp: 120 }, { phase: "二阶段", hp: 95 }] } }],
  } as unknown as EntryDetailResponse;
  dispose = mountComparison(host, clients(async () => detail), {
    defaultDataset: base.id, datasets: [base], slots: [slots[0], { ...slots[0], phase: 1 }],
  });
  const headers = () => [...host.querySelectorAll("thead .comparison-configuration")].map(cell => cell.textContent);
  await vi.waitFor(() => expect(headers()).toEqual(["一阶段", "二阶段"]));
  expect(host.querySelector("tbody tr td")?.textContent).toBe("120");
  host.querySelector<HTMLButtonElement>(".compare-swap")!.click();
  await vi.waitFor(() => expect(headers()).toEqual(["二阶段", "一阶段"]));
  expect(host.querySelector("tbody tr td")?.textContent).toBe("95");
});

it("shows player versions and gameplay facts while retaining opaque keys only on links and data", async () => {
  const raw = "er:weapon:9060000";
  const title = "Sword of Night";
  const release = "convergence-3.0.2.0/regulation-11711000";
  const unknownVersion = "dev-build-123-private";
  const detail = vi.fn(async (source: string) => {
    const result = weapon(raw, 3);
    result.entry.entity_id = raw;
    result.entry.name_en = title;
    result.data_version = unknownVersion;
    if (source === guide.id) {
      result.entry.detail_kind = "generic";
      result.mod_item = {
        summary_zh: "击败守卫后获得", summary_en: "Defeat the guard", sources: [],
        facts: [
          { label_zh: "骨灰编号", label_en: "Ash ID", value_zh: "368000", value_en: "368000" },
          { label_zh: "构建号", label_en: "build_id", value_zh: unknownVersion, value_en: unknownVersion },
          { label_zh: "来源", label_en: "Origin", value_zh: "葬谷", value_en: "Graveyard" },
          { label_zh: "躲避", label_en: "Avoid", value_zh: "翻滚", value_en: "Roll" },
          { label_zh: "版本", label_en: "Version", value_zh: "2.3.4.1", value_en: "2.3.4.1" },
        ],
      };
    }
    return result;
  });
  dispose = mountComparison(host, clients(detail), {
    slots: [{ dataset: mod.id, id: raw, label: raw }, { dataset: guide.id, id: raw, label: raw }],
    defaultDataset: mod.id, datasets: [{ ...mod, version: release }, { ...guide, version: unknownVersion }],
  });
  expect(host.textContent).not.toContain(raw);
  await vi.waitFor(() => expect(host.textContent).toContain("葬谷"));
  expect(host.textContent).toContain(title);
  expect(host.textContent).toContain("翻滚");
  expect(host.textContent).toContain("3.0.2.0");
  expect(host.textContent).toContain("2.3.4.1");
  const hints = [...host.querySelectorAll("[title], [aria-label]")]
    .flatMap(el => [el.getAttribute("title"), el.getAttribute("aria-label")]).join(" ");
  expect(host.textContent + hints).not.toMatch(/er:weapon:9060000|regulation-|dev-build|build_id|骨灰编号|368000/);
  expect(host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")?.hash).toContain(encodeURIComponent(raw));
  expect(detail).toHaveBeenCalledTimes(2);
});
