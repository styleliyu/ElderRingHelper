import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { matchesEnchantableWeapons, type EnchantableWeapons, type EnchantableWeaponsQuery } from "../api/enchantable-weapons";
import type { EntryDetailResponse } from "../api/types";
import { rememberReading } from "../entry-reading";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mountEnchantableWeapons } from "./enchantable-weapons";

const grease = "er:goods:1400";
const magic = "er:goods:4460";
const lightning = "er:goods:6960";
const build = "local-1";

function page(id: string, query: EnchantableWeaponsQuery): EnchantableWeapons {
  const { cursor, weaponType, affinity, limit } = query;
  const start = cursor ? 15 : 0;
  const total = weaponType === 13 && affinity === "heavy" ? 0 : 17;
  return {
    dataset_id: "eldenring", entity_id: id, build_id: build, game_version: "1.17.1", context: "shared",
    hand: id === grease ? "unspecified" : "right", source_revision: "sha256:" + "a".repeat(64), upgrade_level: 0,
    affinities: ["standard", "heavy"], weapon_types: [5, 13], total, availability: total ? "available" : "empty",
    next_cursor: start + limit < total ? "cursor-" + limit : null,
    items: Array.from({ length: Math.min(limit, total - start) }, (_, index) => {
      const n = index + start + 1;
      return { entity_id: "er:weapon:" + n, member_id: "er:weapon:" + n, entity_type: "weapon",
        name: "测试武器" + n, name_en: "Test blade " + n, weapon_type: weaponType ?? 5,
        affinities: affinity ? [affinity] : ["heavy", "standard"] };
    }),
  };
}

function fixture(id = grease) {
  const type = id === magic ? "sorcery" : id === lightning ? "incantation" : "consumable";
  const detail: EntryDetailResponse = {
    schema_version: "entry-detail-v1", profile: "local-full", status: "found", data_version: "edition", build_id: build,
    entry: { entity_id: id, entity_type: type, detail_kind: type, subcategory: type, is_dlc: false, availability: "available",
      aliases: [], name_zh: "测试物品", name_en: "Test item" },
    sections: [], links: { self: "", legacy_entity: "" },
  };
  const read = vi.fn(async (id: string, edition: string, query: EnchantableWeaponsQuery, _signal?: AbortSignal) => {
    const result = { ...page(id, query), build_id: edition };
    if (!matchesEnchantableWeapons(result, "eldenring", id, edition, query)) throw new Error("Invalid test response");
    return result;
  });
  const api = { datasetId: "eldenring", enchantableWeapons: read, entrySummaries: vi.fn().mockResolvedValue(new Map()) };
  const abort = new AbortController();
  const root = document.createElement("div");
  root.innerHTML = '<div class="detail-sections"></div>';
  document.body.append(root);
  const attach = vi.fn((area: HTMLElement) => {
    area.id = "section-enchantable-weapons";
    root.firstElementChild!.append(area);
  });
  const mount = () => mountEnchantableWeapons({ api, detail, attach, signal: abort.signal });
  return { api, read, detail, abort, root, attach, mount };
}

const area = () => document.querySelector<HTMLElement>('[data-section-kind="enchantable_weapons"]')!;
const list = () => area().querySelectorAll("li");
const select = (i: number) => area().querySelectorAll("select")[i]!;
function change(i: number, value: string) {
  const control = select(i);
  control.value = value;
  control.dispatchEvent(new Event("change"));
}
function click(label: string) {
  [...area().querySelectorAll("button")].find(btn => btn.textContent === label)!.click();
}
const settle = () => vi.waitFor(() => expect(area()?.getAttribute("aria-busy")).toBeNull());

beforeEach(() => window.history.replaceState({ other: 7 }, "", entryHash(grease)));
afterEach(() => {
  setLocale("zh", false);
  window.history.replaceState(null, "", "#/search");
});

describe("enchantable weapon entries", () => {
  it("shows three weapons, not three configurations, with exact +0 member links and batched images", async () => {
    const { api, mount, read } = fixture();
    mount();
    await settle();
    expect(read.mock.calls[0]?.slice(0, 2)).toEqual([grease, build]);
    expect(read.mock.calls[0]?.[2].limit).toBe(3);
    expect(list()).toHaveLength(3);
    expect(area().querySelector("h2")?.textContent).toBe("可附魔武器");
    expect(area().querySelector(".skill-links__head strong")).toBeNull();
    expect(area().querySelectorAll("select.text-select")).toHaveLength(2);
    expect(area().textContent).not.toContain("17 把");
    expect(area().textContent).toContain("1.17.1");
    expect(area().textContent).toContain("未指定用哪只手");
    expect(area().textContent).toContain("附魔效果未经实测");
    expect(area().textContent).not.toContain("右手");
    expect(area().textContent).not.toMatch(/sha256|er:weapon|er:goods/);
    expect([...list()[0]!.querySelectorAll("a")].map(link => link.hash)).toEqual(["standard", "heavy"].map(affinity =>
      entryHash("er:weapon:1") + "?context=shared&upgrade=0&affinity=" + affinity + "&anchor=section-weapon"));
    expect(api.entrySummaries).toHaveBeenCalledWith(["er:weapon:1", "er:weapon:2", "er:weapon:3"],
      expect.any(AbortSignal), build);
  });

  it.each([magic, lightning])("keeps right-hand and casting requirements on %s in English", async id => {
    setLocale("en", false);
    window.history.replaceState({}, "", entryHash(id));
    fixture(id).mount();
    await settle();
    expect(area().textContent).toContain("right hand");
    expect(area().textContent).toContain("casting requirements");
    expect(area().textContent).toContain("Test blade 1");
    expect(area().querySelector(".skill-links__pages button")?.textContent).toBe("See all");
    expect(area().textContent).not.toMatch(/17 weapons/);
    expect(area().textContent).not.toMatch(/[\u3400-\u9fff]/);
    expect(select(0).getAttribute("aria-label")).toBe("Affinity");
    expect(select(1).getAttribute("aria-label")).toBe("Weapon type");
  });

  it("resets pagination on changes, keeps the confirmed empty filter available and clears it", async () => {
    const { mount, read } = fixture();
    mount();
    await settle();
    click("查看全部");
    await settle();
    expect(list()).toHaveLength(15);
    click("下一页");
    await settle();
    expect(list()).toHaveLength(2);
    expect(area().textContent).toContain("2 / 2");
    expect(document.activeElement).toBe(area().querySelector("h2"));
    change(0, "heavy");
    await settle();
    expect(read.mock.calls.at(-1)?.[2]).toEqual({ limit: 15, cursor: undefined, affinity: "heavy", weaponType: undefined });
    expect(document.activeElement).toBe(select(0));
    expect(area().querySelector('a[data-affinity="standard"]')).toBeNull();
    change(1, "13");
    await settle();
    expect(select(0).value).toBe("heavy");
    expect(select(1).value).toBe("13");
    expect(area().textContent).toContain("没有符合条件");
    expect(area().querySelectorAll("a")).toHaveLength(0);
    click("清除筛选");
    await settle();
    expect(select(0).value).toBe("");
    expect(select(1).value).toBe("");
    expect(list()).toHaveLength(3);
  });

  it("restores filters and page on return and lets the existing reader restore the precise affinity link", async () => {
    const first = fixture();
    first.mount();
    await settle();
    change(0, "heavy");
    await settle();
    change(1, "5");
    await settle();
    click("查看全部");
    await settle();
    click("下一页");
    await settle();
    const { dispose } = rememberReading(first.root, "eldenring", first.detail, window.history, window.location);
    const selected = list()[1]!.querySelector("a")!;
    selected.addEventListener("click", e => e.preventDefault());
    selected.click();
    dispose();
    expect(window.history.state.other).toBe(7);
    first.abort.abort();
    first.root.remove();
    const back = fixture();
    const reader = rememberReading(back.root, "eldenring", back.detail, window.history, window.location);
    try {
      back.mount();
      await settle();
      expect(back.read.mock.calls[0]?.[2]).toEqual({ affinity: "heavy", weaponType: 5, cursor: "cursor-15", limit: 15 });
      expect(document.activeElement).toBe(list()[1]!.querySelector("a"));
      click("上一页");
      await settle();
      expect(back.read.mock.calls.at(-1)?.[2].cursor).toBeUndefined();
      click("收起");
      await settle();
      expect(list()).toHaveLength(3);
      expect(select(1).value).toBe("5");
    } finally {
      reader.dispose();
    }
  });

  it.each([409, 422])("returns to the first matching page on %i and ignores a different build", async status => {
    window.history.replaceState({ enchantableWeapons: { key: JSON.stringify(["eldenring", build, grease]),
      expanded: true, affinity: "heavy", cursors: ["gone"] } }, "", entryHash(grease));
    const first = fixture();
    first.read.mockRejectedValueOnce({ status });
    first.mount();
    await settle();
    expect(first.read.mock.calls.map(call => call[2].cursor)).toEqual(["gone", undefined]);
    expect(select(0).value).toBe("heavy");
    first.root.remove();
    const fresh = fixture();
    fresh.detail.build_id = "next";
    fresh.mount();
    expect(fresh.read.mock.calls[0]?.[2]).toEqual({ limit: 3, cursor: undefined, affinity: undefined, weaponType: undefined });
  });

  it.each([{ cursors: ["old="] }, { weaponType: 256 }, { weaponType: -1 }, { affinity: "other" }])(
    "ignores a malformed view %o", async patch => {
      window.history.replaceState({ enchantableWeapons: { key: JSON.stringify(["eldenring", build, grease]),
        expanded: true, affinity: "heavy", cursors: ["ok"], ...patch } }, "", entryHash(grease));
      const { read, mount } = fixture();
      mount();
      await settle();
      expect(read.mock.calls[0]?.[2]).toEqual({ limit: 3, cursor: undefined, affinity: undefined, weaponType: undefined });
    },
  );

  it("keeps the previous filters consistent with the visible rows when a new filter fails", async () => {
    const { read, mount } = fixture();
    mount();
    await settle();
    read.mockRejectedValueOnce({ status: 503 });
    select(0).focus();
    change(0, "heavy");
    await settle();
    expect(document.activeElement?.textContent).toBe("重试");
    expect(select(0).value).toBe("");
    expect(area().querySelector('a[data-affinity="standard"]')).not.toBeNull();
    click("重试");
    await settle();
    expect(select(0).value).toBe("heavy");
    expect(document.activeElement).toBe(select(0));
    expect(area().querySelector('a[data-affinity="standard"]')).toBeNull();
  });

  it("applies a late next page without moving the reader back to its heading", async () => {
    const { mount } = fixture();
    mount();
    await settle();
    click("查看全部");
    await settle();
    const move = area().scrollIntoView = vi.fn();
    const top = vi.spyOn(window, "scrollY", "get").mockReturnValue(1240);
    const next = [...area().querySelectorAll("button")].find(b => b.textContent === "下一页")!;
    next.focus();
    expect(document.activeElement).toBe(next);
    next.click();
    top.mockReturnValue(480);
    await settle();
    expect(area().textContent).toContain("2 / 2");
    expect(document.activeElement).not.toBe(area().querySelector("h2"));
    expect(move).not.toHaveBeenCalled();
  });

  it("retries a slow initial index only once and never retries a navigation abort", async () => {
    const slow = fixture();
    slow.read.mockRejectedValueOnce({ kind: "timeout" });
    slow.mount();
    await settle();
    expect(slow.read).toHaveBeenCalledTimes(2);
    expect(slow.attach).toHaveBeenCalledTimes(1);
    const unavailable = fixture();
    unavailable.read.mockRejectedValue({ kind: "timeout" });
    unavailable.mount();
    await Promise.resolve();
    await Promise.resolve();
    expect(unavailable.read).toHaveBeenCalledTimes(2);
    expect(unavailable.attach).not.toHaveBeenCalled();
    const gone = fixture();
    gone.read.mockRejectedValueOnce({ kind: "timeout" });
    gone.mount();
    gone.abort.abort();
    await Promise.resolve();
    expect(gone.read).toHaveBeenCalledTimes(1);
    expect(gone.attach).not.toHaveBeenCalled();
  });

  it("discards superseded results and requests aborted during navigation", async () => {
    const { mount, read, abort, attach } = fixture();
    mount();
    await settle();
    let finish!: (p: EnchantableWeapons) => void;
    read.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    change(0, "heavy");
    change(1, "5");
    await settle();
    expect(read.mock.calls[1]?.[3]?.aborted).toBe(true);
    finish(page(grease, { limit: 3 }));
    await Promise.resolve();
    expect(select(1).value).toBe("5");
    expect(select(0).value).toBe("heavy");
    expect(attach).toHaveBeenCalledTimes(1);
    change(0, "");
    abort.abort();
    await Promise.resolve();
    expect(read.mock.calls.at(-1)?.[3]?.aborted).toBe(true);
    expect(list()[0]?.querySelector('a[data-affinity="standard"]')).toBeNull();
  });

  it("avoids requests for other items, other datasets and hidden entries", () => {
    const other = fixture("er:goods:9999");
    other.mount();
    expect(other.read).not.toHaveBeenCalled();
    const test = fixture();
    test.api.datasetId = "other";
    test.mount();
    test.api.datasetId = "eldenring";
    test.detail.entry.availability = "no_data";
    test.mount();
    expect(test.read).not.toHaveBeenCalled();
  });

  it.each<Partial<EnchantableWeapons>>([
    { build_id: "previous" }, { entity_id: lightning }, { hand: "right" }, { source_revision: null },
    { availability: "no_data" }, { availability: "not_applicable" }, { availability: "empty", items: [], total: 0 },
  ])("does not attach unverified or unavailable results %o", async patch => {
    const { mount, read, attach } = fixture();
    read.mockResolvedValueOnce({ ...page(grease, { limit: 3 }), ...patch });
    mount();
    await Promise.resolve();
    expect(attach).not.toHaveBeenCalled();
  });

  it("removes stale targets when access is withdrawn", async () => {
    const { mount, read } = fixture();
    mount();
    await settle();
    read.mockRejectedValueOnce({ status: 403 });
    change(1, "5");
    await settle();
    expect(area().hidden).toBe(true);
    expect(area().querySelectorAll("a")).toHaveLength(0);
  });
});
