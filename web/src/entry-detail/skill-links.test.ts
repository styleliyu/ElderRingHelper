import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryLinks, SkillLinkKind } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mountSkillLinks, type LinkHistory } from "./skill-links";

const center = "er:skill:100";
const ash = "er:gem:10000";

function links(kind: SkillLinkKind = "ash_compatible", start = 0, count = 3, total = 21): EntryLinks {
  const compatible = kind === "ash_compatible";
  return {
    dataset_id: "eldenring", build_id: "b1", entity_id: center, kind, direction: "in",
    availability: count ? "available" : "empty", total, weapon_types: [5, 14],
    next_cursor: start + count < total ? "next-" + (start + count) : null,
    items: Array.from({ length: count }, (_, index) => {
      const n = start + index;
      const id = "er:weapon:" + n;
      return {
        id, name: "武器" + n, name_en: "Weapon " + n, entity_type: "weapon", weapon_type: 14,
        bindings: [{
          edge_id: String(n), weapon_id: id, skill_id: center, ash_id: compatible ? ash : null,
          replaceable: compatible, replacement_basis: "slot", weapon_type: 14,
          slot_role: compatible ? "compatible_candidate" : "default_active", source_kind: "equipment_binding",
        }],
      };
    }),
  };
}

function start(type = "skill", view?: ReturnType<LinkHistory["read"]>) {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  Object.assign(detail.entry, { entity_type: type, entity_id: type === "ash_of_war" ? ash : center });
  detail.build_id = "b1";
  const abort = new AbortController();
  const api = new ApiClient();
  const read = vi.spyOn(api, "entryLinks").mockImplementation(async (id, _, filter) => {
    if (filter.kind === "built_in") return links("built_in", 0, 1, 1);
    const start = filter.cursor ? 18 : 0;
    const total = filter.weaponType === 14 ? 5 : 21;
    return { ...links(filter.kind, start, Math.min(filter.limit, total - start), total), entity_id: id };
  });
  const thumbs = vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map());
  const write = vi.fn();
  const attach = vi.fn((section: HTMLElement) => document.body.append(section));
  const mount = () => mountSkillLinks({ api, detail, attach, signal: abort.signal, history: { read: () => view, write } });
  return { mount, abort, read, thumbs, write, attach };
}

const compatible = () => document.querySelector<HTMLElement>('[data-kind="ash_compatible"]')!;
function click(label: string) {
  [...compatible().querySelectorAll("button")].find(button => button.textContent?.includes(label))!.click();
}
afterEach(() => {
  document.body.replaceChildren();
  vi.restoreAllMocks();
  setLocale("zh");
});

describe("skill and ash links", () => {
  it("separates default skills and compatible ashes, batches icons and keeps paging scoped", async () => {
    const { mount, read, thumbs, write, attach } = start();
    mount();
    await vi.waitFor(() => expect(thumbs).toHaveBeenCalledTimes(2));
    expect(attach).toHaveBeenCalledOnce();
    expect(document.querySelector('[data-kind="built_in"] h3')?.textContent).toBe("自带此战技");
    expect(document.querySelectorAll('[data-kind="built_in"] li')).toHaveLength(1);
    expect(compatible().querySelector("h3")?.textContent).toBe("可安装此战灰");
    expect(document.querySelector(".skill-links__count")).toBeNull();
    expect(compatible().querySelector(".skill-links__pages button")?.textContent).toBe("查看全部");
    expect(compatible().querySelector("a")?.hash).toBe(entryHash(ash));
    expect(compatible().querySelectorAll("li")).toHaveLength(3);
    expect(thumbs.mock.calls[1]?.[0]).toEqual(["er:weapon:0", "er:weapon:1", "er:weapon:2"]);
    click("查看全部");
    await vi.waitFor(() => expect(compatible().querySelectorAll("li")).toHaveLength(18));
    click("下一页");
    await vi.waitFor(() => expect(compatible().textContent).toContain("2 / 2"));
    expect(compatible().querySelector<HTMLElement>("[data-preview-id]")?.dataset.previewId).toBe("er:weapon:18");
    expect(write).toHaveBeenLastCalledWith("ash_compatible", { expanded: true, cursors: ["next-18"] });
    const select = compatible().querySelector("select")!;
    select.value = "14";
    select.dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(compatible().querySelectorAll("li")).toHaveLength(5));
    expect(read.mock.calls.at(-1)?.[2]).toEqual({
      kind: "ash_compatible", direction: "in", weaponType: 14, cursor: undefined, limit: 18,
    });
    expect(document.activeElement).toBe(compatible().querySelector("select"));
    click("收起");
    await vi.waitFor(() => expect(compatible().querySelectorAll("li")).toHaveLength(3));
    expect(compatible().querySelector("select")?.value).toBe("14");
  });

  it("loads only compatibility for ashes and resets an expired cursor exactly once", async () => {
    setLocale("en");
    const { mount, read, write } = start("ash_of_war", { expanded: true, cursors: ["expired"] });
    read.mockRejectedValueOnce(new ApiClientError("stale", "http", 409));
    mount();
    await vi.waitFor(() => expect(write).toHaveBeenCalledOnce());
    expect(read.mock.calls.map(args => [args[0], args[2].kind, args[2].cursor]))
      .toEqual([[ash, "ash_compatible", "expired"], [ash, "ash_compatible", undefined]]);
    expect(write).toHaveBeenCalledWith("ash_compatible", { expanded: true, cursors: [] });
    expect(compatible().querySelector("a")?.hash).toBe(entryHash(center));
    expect(compatible().textContent).toContain("View skill");
    expect(compatible().textContent).toContain("Weapon 0");
  });

  it("keeps empty and inapplicable lists out of the directory and allows a local retry", async () => {
    const { mount, read, attach } = start();
    read.mockResolvedValueOnce({ ...links("built_in", 0, 0, 0), availability: "no_data" })
      .mockRejectedValueOnce(new Error("offline"));
    mount();
    await vi.waitFor(() => expect(document.body.textContent).toContain("加载失败"));
    expect(document.querySelector<HTMLElement>('[data-kind="built_in"]')?.hidden).toBe(true);
    click("重试");
    await vi.waitFor(() => expect(compatible().querySelectorAll("li")).toHaveLength(3));
    expect(attach).toHaveBeenCalledOnce();
    document.body.replaceChildren();
    const empty = start("ash_of_war");
    empty.read.mockResolvedValue(links("ash_compatible", 0, 0, 0));
    empty.mount();
    await Promise.resolve();
    expect(empty.attach).not.toHaveBeenCalled();
  });

  it("never fetches for unrelated pages or attaches a response after leaving", async () => {
    const weapon = start("weapon");
    weapon.mount();
    expect(weapon.read).not.toHaveBeenCalled();
    const active = start();
    active.mount();
    active.abort.abort();
    await Promise.resolve();
    expect(active.read.mock.calls.every(args => args[3]?.aborted)).toBe(true);
    expect(active.attach).not.toHaveBeenCalled();
    expect(active.write).not.toHaveBeenCalled();
  });
});

describe("links transport", () => {
  const filter = { kind: "ash_compatible", direction: "in", limit: 3, weaponType: 14, cursor: "a b" } as const;
  it("encodes a single typed request", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json(links()));
    const client = new ApiClient({ fetcher });
    await expect(client.entryLinks(center, "b1", filter)).resolves.toMatchObject({ total: 21 });
    expect(fetcher.mock.calls[0]?.[0]).toBe("/v1/entries/er%3Askill%3A100/links?kind=ash_compatible&direction=in&limit=3&cursor=a+b&weapon_type=14");
  });

  it.each([
    { dataset_id: "another" }, { build_id: "b2" }, { entity_id: "other" }, { direction: "out" },
    { kind: "built_in" }, { next_cursor: "a b" }, { items: [links().items[0], links().items[0]] },
    { availability: "no_data" }, { weapon_types: [5] }, { items: links("built_in").items },
    { items: [{ ...links().items[0], bindings: [] }] }, { total: 1 },
  ])("rejects a response with mismatched scope, evidence or pagination %#", async change => {
    const data = { ...links(), ...change };
    const client = new ApiClient({ fetcher: async () => Response.json(data) });
    await expect(client.entryLinks(center, "b1", filter)).rejects.toMatchObject({ kind: "invalid-response" });
  });
});
