import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, EntryLinks, EntrySuggestions, SkillLinkKind } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { createIconLookup, entryLookupButton, objectLookupButton } from "./icon-lookup";
import { renderVisualResults, withoutSource, type VisualResponse } from "./visual";

const owner = "eldenring", mod = "convergence";
const base: DatasetChoice = { id: owner, label: "原版", available: true, capabilities: { entry_links: true, icon_search: false } };
const overlay: DatasetChoice = { ...base, id: mod, label: "法环", label_en: "Convergence" };
const skill = { id: "er:skill:100", type: "skill", name: "测试战技", name_en: "Example skill" };
const ash = { id: "er:gem:10000", type: "ash_of_war", name: "测试战灰", name_en: "Example ash" };
const weapon = { id: "er:weapon:101", type: "weapon", name: "测试武器", name_en: "Example sword" };
const version = "detail-1";
const shared: VisualResponse = {
  dataset_id: owner, build_id: version, cards: [{
    match: "possible", thumbnail: "/media/entry-images/ei-0123456789abcdef/thumb/00100.webp", entries: [ash, skill, skill],
  }],
};
const controllers: AbortController[] = [];

function touch(target: Element, type: string, pointerId = 1): boolean {
  return target.dispatchEvent(new PointerEvent(type, {
    bubbles: true, cancelable: true, pointerType: "touch", pointerId, isPrimary: pointerId === 1,
    detail: type === "click" ? 1 : 0,
  }));
}

function detail(item = skill) {
  const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  response.build_id = version;
  Object.assign(response.entry, { entity_id: item.id, entity_type: item.type, name_zh: item.name, name_en: item.name_en });
  response.image = null;
  return response;
}

function links(id: string, kind: SkillLinkKind, dataset = owner, cursor?: string): EntryLinks {
  const incoming = id !== weapon.id;
  const next = !cursor && kind === "ash_compatible";
  const item = incoming ? weapon : skill;
  return {
    dataset_id: dataset, build_id: version, entity_id: id, kind, direction: incoming ? "in" : "out",
    total: kind === "ash_compatible" ? 2 : 1, availability: "available", next_cursor: next ? "next" : null,
    weapon_types: [],
    items: [{
      id: item.id + (cursor ? "2" : ""), entity_type: incoming ? "weapon" : "skill",
      name: item.name, name_en: item.name_en, weapon_type: null, bindings: [],
    }],
  };
}

function setup() {
  const api = new ApiClient({ mode: "fixture" });
  const other = api.forDataset(mod);
  vi.spyOn(api, "forDataset").mockImplementation(ownerId => ownerId === owner ? api : other);
  const suggestions = vi.spyOn(api, "suggestions");
  const load = vi.spyOn(api, "entryDetail").mockImplementation(async id => detail(id === ash.id ? ash : skill));
  const read = vi.spyOn(api, "entryLinks").mockImplementation(async (id, _, filter) => links(id, filter.kind, owner, filter.cursor));
  const image = vi.spyOn(api, "iconSearch");
  const controller = new AbortController();
  controllers.push(controller);
  const picker = () => {
    const lookup = createIconLookup({
      root: api, choices: [base], ids: [owner], client: () => api, href: (_, id) => entryHash(id),
    });
    document.body.append(lookup.panel);
    controller.signal.addEventListener("abort", lookup.dispose);
    const cards = document.createElement("div");
    document.body.append(cards);
    renderVisualResults(cards, shared, undefined, true, lookup.choose);
    return { lookup, cards };
  };
  const home = (choices: DatasetChoice[] = [base, overlay]) => {
    const trigger = objectLookupButton(api, choices, controller.signal);
    document.body.append(trigger);
    trigger.click();
    const dialog = document.querySelector<HTMLDialogElement>(".icon-lookup-dialog")!;
    const input = dialog.querySelector("input")!;
    const find = (text: string) => {
      input.value = text;
      input.dispatchEvent(new Event("input"));
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    };
    return { dialog, input, find, trigger };
  };
  return { api, other, controller, suggestions, load, read, image, picker, home };
}

function skillHeadings(root: ParentNode) {
  return [...root.querySelectorAll(".icon-lookup__group[data-kind] > strong")].map(title => title.textContent);
}

function boundWeapon(article: string, member: string, useSkill = skill.id, useAsh = ash.id) {
  const item = links(useSkill, "ash_compatible").items[0]!;
  item.id = article;
  item.bindings.push({
    edge_id: "edge-" + article, weapon_id: member, skill_id: useSkill, ash_id: useAsh,
    slot_role: "compatible_candidate", source_kind: "equipment_binding",
    weapon_type: null, replacement_basis: "slot", replaceable: true,
  });
  return item;
}

async function checkSkillPages(root: ParentNode) {
  const builtIn = root.querySelector('[data-kind="built_in"]')!;
  const optional = root.querySelector('[data-kind="ash_compatible"]')!;
  expect(builtIn.querySelectorAll("li")).toHaveLength(1);
  expect(optional.querySelectorAll("li")).toHaveLength(1);
  const more = optional.querySelector<HTMLButtonElement>(".icon-lookup__more button")!;
  expect(more.hidden).toBe(false);
  more.click();
  await vi.waitFor(() => expect(optional.querySelectorAll("li")).toHaveLength(2));
  expect(more.hidden).toBe(true);
}

function scrolledPicker() {
  const f = setup();
  const { lookup } = f.picker();
  const dialog = document.createElement("dialog");
  dialog.open = true;
  const column = document.createElement("div");
  column.className = "multi-icon-setup";
  document.body.append(dialog);
  dialog.append(column);
  column.append(lookup.panel);
  const input = lookup.panel.querySelector("input")!;
  const result = lookup.panel.querySelector<HTMLElement>(".icon-lookup__result")!;
  const shown: string[] = [];
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    if (this === dialog || this === column) return new DOMRect(0, 0, 320, 600);
    return new DOMRect(0, 580 - dialog.scrollTop - column.scrollTop, 320, 44);
  });
  result.scrollIntoView = options => {
    if (typeof options === "object" && options.block === "start") {
      shown.push(result.textContent!);
      dialog.scrollTop = 100;
    }
  };
  const choose = (item = skill) => lookup.choose({ ...item, owner }, input);
  return { ...f, choose, input, result, dialog, column, shown };
}

afterEach(() => {
  for (const controller of controllers.splice(0)) controller.abort();
  document.body.replaceChildren();
  setLocale("zh", false);
  vi.restoreAllMocks();
});

describe("reverse lookup by object", () => {
  for (const type of ["material", "skill"]) {
    it.each(["normal", "first", "second", "alias", "blank", "empty", "space", "absent"])(
      "checks both confirmed " + type + " crops before reading relations (%s)", async mode => {
        const targets = [1, 2].map(i => ({
          id: (type === "material" ? "er:goods:" : "er:skill:") + i, type, owner, build: version,
          name: "选区" + i, name_en: "Crop " + i,
        }));
        const calls: string[] = [];
        const api = new ApiClient({ fetcher: async input => {
          const path = decodeURIComponent(new URL(String(input), location.origin).pathname);
          const id = path.split("/")[3]!;
          calls.push(path);
          const reply = (data: unknown) => new Response(JSON.stringify(data));
          if (path.endsWith("/detail")) {
            const item = targets.find(target => target.id === id)!;
            const response = detail(item);
            if (type === "material") response.links.crafting = "/crafting";
            if (mode === "empty") response.data_version = "";
            if (mode === "space") response.data_version = " \t";
            if (mode === "absent") delete response.data_version;
            if (mode === "blank") Object.assign(response.entry, { name_zh: " ", name_en: null });
            if ((mode === "first" && item === targets[0]) || (["second", "alias"].includes(mode) && item === targets[1])) {
              response.entry.name_zh = "其他条目";
              if (mode === "alias") response.entry.aliases = [item.name];
            }
            return reply(response);
          }
          return reply(type === "skill" ? {
            ...links(id, "ash_compatible"), availability: "empty", total: 0, items: [], next_cursor: null,
          } : {
            schema_version: "crafting-links-v1", build_id: version, profile: "local-full", entity_id: id, direction: "outputs",
            status: "empty", relationship_state: "empty", total_links: 0, links: [], is_truncated: false, next_cursor: null,
          });
        } });
        const book = { ...base, capabilities: { detail: true, entry_links: true, icon_search: true } };
        const lookup = createIconLookup({ root: api, choices: [book], ids: [owner], client: () => api, href: (_, id) => entryHash(id) });
        document.body.append(lookup.panel);
        try {
          lookup.inspectCrops(targets[0]!, lookup.panel, { other: targets[1]!, current: () => true });
          await vi.waitFor(() => expect(lookup.panel.textContent).toMatch(/没有|无法核实/), { interval: 5 });
          expect(calls.filter(path => !path.endsWith("/detail"))).toHaveLength(mode === "normal" ? 2 : 0);
          expect(lookup.panel.textContent).toContain(mode === "normal" ? "没有" : "无法核实");
        } finally { lookup.dispose(); }
      },
    );
  }

  it("checks a single confirmed crop in the active language while allowing a text alias", async () => {
    const f = setup();
    const { lookup } = f.picker();
    const target = { ...skill, name: "另一招", owner, build: version };
    lookup.inspectCrops(target, lookup.panel, { current: () => true });
    await vi.waitFor(() => expect(lookup.panel.textContent).toMatch(/未能核对|自带此战技/));
    expect(f.read).not.toHaveBeenCalled();
    lookup.choose(target, lookup.panel);
    await vi.waitFor(() => expect(lookup.panel.textContent).toContain("自带此战技"));
    expect(f.read).toHaveBeenCalledTimes(2);
    setLocale("en", false);
    lookup.inspectCrops({ ...target, name: target.name_en }, lookup.panel, { current: () => true });
    await vi.waitFor(() => expect(lookup.panel.textContent).toContain("Default skill on"));
    expect(f.read).toHaveBeenCalledTimes(4);
  });

  it.each(["a", "button"])("does not activate a replacement candidate's %s under a held finger", async tag => {
    const f = setup();
    let reply!: (data: EntrySuggestions) => void;
    f.suggestions.mockResolvedValueOnce({ items: [{ ...skill, dataset: owner }], unavailable: [] })
      .mockImplementationOnce(() => new Promise(resolve => { reply = resolve; }));
    const { dialog, find, input } = f.home([base]);
    const candidate = () => dialog.querySelector<HTMLElement>(".icon-lookup__option " + tag)!;
    find(skill.name);
    await vi.waitFor(() => expect(candidate()).not.toBeNull());
    find(ash.name);
    const old = candidate();
    touch(old, "pointerdown");
    touch(input, "pointerdown", 2);
    touch(input, "pointercancel", 2);
    reply({ items: [{ ...ash, dataset: owner }], unavailable: [] });
    await vi.waitFor(() => expect(old.isConnected).toBe(false));
    const replacement = candidate();
    touch(replacement, "pointerup");
    expect(touch(replacement, "click")).toBe(false);
    await Promise.resolve();
    expect(dialog.isConnected).toBe(true);
    expect(f.load).not.toHaveBeenCalled();
    const activate = vi.fn((event: Event) => event.preventDefault());
    replacement.addEventListener("click", activate);
    touch(replacement, "pointerdown");
    touch(replacement, "pointerup");
    touch(replacement, "click");
    expect(activate).toHaveBeenCalledOnce();
  });

  it("keeps touches independent and leaves keyboard and nested control activation intact", () => {
    const { dialog, input } = setup().home();
    const button = dialog.querySelector<HTMLButtonElement>(".icon-lookup__line button")!;
    const label = document.createElement("span");
    button.append(label);
    const activate = vi.fn();
    button.addEventListener("click", activate);
    touch(input, "pointerdown");
    touch(label, "pointerdown", 2);
    button.click();
    expect(activate).toHaveBeenCalledOnce();
    expect(touch(button, "click", 2)).toBe(true);
    expect(touch(button, "click")).toBe(false);
    touch(input, "pointerdown");
    touch(input, "pointercancel");
    expect(touch(button, "click")).toBe(true);
    expect(activate).toHaveBeenCalledTimes(3);
  });

  it("reveals the first readable group before slower groups finish, without moving a visible row again", async () => {
    const f = scrolledPicker();
    let finish!: (data: EntryLinks) => void;
    f.read.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    f.choose();
    await vi.waitFor(() => expect(f.shown[0]).toContain("可安装此战灰"));
    expect(f.result.textContent).toContain("正在核对关联");
    finish(links(skill.id, "built_in"));
    await vi.waitFor(() => expect(f.result.textContent).toContain("自带此战技"));
    expect(f.shown).toHaveLength(1);
    expect(document.activeElement).toBe(f.result);
  });

  it.each(["dialog", "column", "focus"] as const)("leaves a manual %s change alone while reading links", async move => {
    const f = scrolledPicker();
    f.choose();
    if (move === "focus") f.input.focus();
    else f[move].scrollTop = 10;
    await vi.waitFor(() => expect(f.result.textContent).toContain("可安装此战灰"));
    expect(f.shown).toEqual([]);
    expect(document.activeElement).toBe(move === "focus" ? f.input : f.result);
  });

  it("reveals a failed check, a retry without links, and an empty pair only after writing their messages", async () => {
    const f = scrolledPicker();
    f.load.mockRejectedValueOnce(new Error("offline"));
    f.read.mockImplementation(async (id, _, filter) => ({
      ...links(id, filter.kind), items: [], total: 0, next_cursor: null,
      availability: filter.limit === 100 ? "empty" : "not_applicable",
    }));
    f.choose();
    await vi.waitFor(() => expect(f.shown[0]).toContain("未能核对全部关联"));
    f.dialog.scrollTop = 0;
    f.result.querySelector<HTMLButtonElement>("[role=status] button")!.click();
    await vi.waitFor(() => expect(f.shown[1]).toContain("暂无可核对的关联"));
    f.result.querySelector<HTMLButtonElement>(".icon-lookup__pair-start")!.click();
    const second = { ...skill, id: "er:skill:801" };
    f.load.mockResolvedValueOnce(detail(second));
    f.dialog.scrollTop = 0;
    f.choose(second);
    await vi.waitFor(() => expect(f.shown[2]).toContain("没有两种战技都能装的"));
  });

  it.each(["member", "selected skill", "selected ash", "ash skill"])(
    "does not publish a single lookup with conflicting %s evidence", async fault => {
      const f = setup();
      const { lookup, cards } = f.picker();
      const byAsh = fault.includes("ash");
      f.read.mockImplementation(async (id, _, filter) => {
        if (filter.kind === "built_in") return links(id, filter.kind);
        const items = [
          boundWeapon(weapon.id, "er:weapon:201"),
          boundWeapon("er:weapon:102", fault === "member" ? "er:weapon:201" : "er:weapon:202",
            fault.endsWith("skill") ? "er:skill:999" : skill.id,
            fault === "selected ash" ? "er:gem:999" : ash.id),
        ];
        return { ...links(id, filter.kind), items, next_cursor: null };
      });
      cards.querySelectorAll<HTMLButtonElement>(".icon-lookup-confirm")[byAsh ? 0 : 1]!.click();
      await vi.waitFor(() => expect(lookup.panel.textContent).toMatch(/未能核对|可安装此战灰/));
      expect(lookup.panel.querySelector('[data-kind="ash_compatible"]')).toBeNull();
      expect(lookup.panel.textContent).toContain("重试");
      if (!byAsh) {
        expect(skillHeadings(lookup.panel)).toEqual(["自带此战技"]);
        expect(lookup.panel.querySelectorAll('[data-kind="built_in"] li')).toHaveLength(1);
      }
    },
  );

  it("discards a conflicting page without reserving its members or advancing the cursor", async () => {
    const f = setup();
    const { lookup, cards } = f.picker();
    const first = { ...links(ash.id, "ash_compatible"), total: 3, items: [boundWeapon(weapon.id, "er:weapon:201")] };
    const last = { ...first, next_cursor: null };
    f.read.mockResolvedValueOnce(first).mockResolvedValueOnce({
      ...last, items: [boundWeapon("er:weapon:102", "er:weapon:202"), boundWeapon("er:weapon:103", "er:weapon:201")],
    }).mockResolvedValueOnce({
      ...last, items: [boundWeapon("er:weapon:104", "er:weapon:202"), boundWeapon("er:weapon:103", "er:weapon:203")],
    });
    cards.querySelector<HTMLButtonElement>(".icon-lookup-confirm")!.click();
    const rows = () => [...lookup.panel.querySelectorAll<HTMLAnchorElement>("li > a")].map(a => a.hash);
    await vi.waitFor(() => expect(rows()).toEqual([entryHash(weapon.id)]));
    const more = lookup.panel.querySelector<HTMLButtonElement>(".icon-lookup__more button")!;
    more.click();
    await vi.waitFor(() => expect(more.hidden || more.textContent!.includes("重试")).toBe(true));
    expect(rows()).toEqual([entryHash(weapon.id)]);
    more.click();
    await vi.waitFor(() => expect(rows()).toEqual([weapon.id, "er:weapon:104", "er:weapon:103"].map(id => entryHash(id))));
    expect(f.read.mock.calls.map(([, , q]) => [q.limit, q.cursor])).toEqual([[4, undefined], [12, "next"], [12, "next"]]);
  });

  it("restores an unmatched screenshot's name action and collapses stale candidates while checking one", async () => {
    const f = setup();
    const { lookup } = f.picker();
    const open = lookup.recovery!.querySelector("button")!;
    document.body.append(lookup.recovery!);
    const picker = lookup.panel.querySelector("details")!;
    const field = picker.querySelector("input")!;
    const choices = picker.querySelector<HTMLElement>(".icon-lookup__candidates")!;
    const result = lookup.panel.querySelector<HTMLElement>(".icon-lookup__result")!;
    open.click();
    expect(document.activeElement).toBe(field);
    picker.querySelector("summary")!.click();
    expect(picker.open).toBe(false);
    expect(document.activeElement).toBe(open);
    open.click();
    f.suggestions.mockResolvedValue({ items: [skill, ash].map(item => ({ ...item, dataset: owner })), unavailable: [] });
    field.value = "ceshi";
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", isComposing: true }));
    expect(f.suggestions).not.toHaveBeenCalled();
    field.value = "测试";
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await vi.waitFor(() => expect(choices.querySelectorAll("a")).toHaveLength(2));
    const check = choices.querySelector("button")!;
    check.click();
    expect(choices.hidden).toBe(true);
    expect(document.activeElement).toBe(result);
    await vi.waitFor(() => expect(result.textContent).toContain("自带此战技"));
    result.querySelector<HTMLButtonElement>(".icon-lookup__header button")!.click();
    expect(choices.hidden).toBe(false);
    expect(document.activeElement).toBe(check);
    check.click();
    field.value = "战灰";
    field.dispatchEvent(new Event("input"));
    expect(choices.hidden).toBe(false);
    expect(result.hidden).toBe(true);
    expect(lookup.panel.textContent).toContain("上次查找的候选");
    let finish!: (data: EntrySuggestions) => void;
    f.suggestions.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    lookup.changeCrop!();
    expect(f.suggestions.mock.calls.at(-1)![2].aborted).toBe(true);
    finish({ items: [{ ...skill, dataset: owner }], unavailable: [] });
    await Promise.resolve();
    expect(picker.open).toBe(false);
    expect(field.value).toBe("");
    expect(choices.childElementCount).toBe(0);
    open.click();
    field.value = "测试";
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await vi.waitFor(() => expect(choices.querySelectorAll("a")).toHaveLength(2));
    field.value = "";
    field.dispatchEvent(new Event("input"));
    picker.querySelector("summary")!.click();
    expect(picker.open).toBe(false);
    expect(choices.childElementCount).toBe(2);
    lookup.changeCrop!();
    expect(choices.childElementCount).toBe(0);
    expect(f.image).not.toHaveBeenCalled();
  });

  it("keeps a confirmed screenshot match when an earlier name lookup finishes late", async () => {
    const f = setup();
    let finish!: (data: EntrySuggestions) => void;
    f.suggestions.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    const { lookup, cards } = f.picker();
    const input = lookup.panel.querySelector("input")!;
    input.value = "先按名称查找";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    expect(lookup.panel.textContent).toContain("正在查找");

    cards.querySelectorAll<HTMLButtonElement>(".icon-lookup-confirm")[1]!.click();
    await vi.waitFor(() => expect(lookup.panel.textContent).toContain("自带此战技"));
    finish({ items: [{ ...ash, dataset: owner }], unavailable: [] });
    await Promise.resolve();
    expect(lookup.panel.textContent).toContain("自带此战技");
    expect(lookup.panel.textContent).not.toContain("正在查找");
    expect(lookup.panel.querySelector(".icon-lookup__option")).toBeNull();
    expect(f.suggestions.mock.calls[0]![2].aborted).toBe(true);
  });

  it("keeps a partial-library warning beside the remaining choices after confirming an image", async () => {
    const f = setup();
    f.suggestions.mockResolvedValue({ items: [{ ...ash, dataset: owner }], unavailable: [mod] });
    const { lookup, cards } = f.picker();
    const input = lookup.panel.querySelector("input")!;
    input.value = "战灰";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await vi.waitFor(() => expect(lookup.panel.textContent).toContain("部分资料库未响应"));
    cards.querySelectorAll<HTMLButtonElement>(".icon-lookup-confirm")[1]!.click();
    await vi.waitFor(() => expect(lookup.panel.textContent).toContain("自带此战技"));
    expect(lookup.panel.querySelector(".icon-lookup__option")).not.toBeNull();
    expect(lookup.panel.textContent).toContain("部分资料库未响应");
  });

  it("keeps shared-image alternatives distinct and does not resolve a possible match before confirmation", async () => {
    const f = setup();
    const { lookup, cards } = f.picker();
    const checks = cards.querySelectorAll<HTMLButtonElement>(".icon-lookup-confirm");
    expect(checks).toHaveLength(2);
    expect(cards.querySelector("details")?.open).toBe(true);
    expect(cards.textContent).toContain("可能相关");
    expect(f.read).not.toHaveBeenCalled();
    expect(f.load).not.toHaveBeenCalled();
    checks[0]!.click();
    await vi.waitFor(() => expect(skillHeadings(lookup.panel)).toEqual(["可安装此战灰"]));
    expect(lookup.panel.querySelectorAll(".icon-lookup__group li")).toHaveLength(1);
    expect(lookup.panel.querySelector<HTMLButtonElement>(".icon-lookup__more button")?.hidden).toBe(false);
    expect(f.read).toHaveBeenCalledOnce();
    expect(f.read.mock.calls[0]!.slice(0, 2)).toEqual([ash.id, version]);
    expect(lookup.panel.textContent).not.toContain("自带此战技");
    checks[1]!.click();
    await vi.waitFor(() => expect(skillHeadings(lookup.panel)).toEqual(["自带此战技", "可安装此战灰"]));
    expect(f.read.mock.calls.slice(1).map(([id, , filter]) => [id, filter.direction, filter.kind])).toEqual([
      [skill.id, "in", "built_in"], [skill.id, "in", "ash_compatible"],
    ]);
    expect(lookup.panel.querySelectorAll(".icon-lookup__group li")).toHaveLength(2);
    const more = lookup.panel.querySelector<HTMLButtonElement>('[data-kind="ash_compatible"] button')!;
    expect(more.hidden).toBe(false);
    more.click();
    await vi.waitFor(() => expect(lookup.panel.querySelectorAll(".icon-lookup__group li")).toHaveLength(3));
    const added = lookup.panel.querySelector<HTMLAnchorElement>('[data-kind="ash_compatible"] li:last-child a');
    expect(added?.hash).toBe(entryHash(weapon.id + "2"));
    expect(document.activeElement).toBe(added);
    expect(f.read.mock.calls.at(-1)?.[2].cursor).toBe("next");
    expect(f.image).not.toHaveBeenCalled();
    expect(cards.querySelectorAll(".icon-lookup-confirm")).toHaveLength(2);
  });

  it("removes just the originating object from a shared icon and suppresses duplicates and foreign owners", () => {
    const host = document.createElement("div");
    const choose = vi.fn();
    renderVisualResults(host, withoutSource(shared, ash.id), undefined, true, choose);
    expect(host.querySelectorAll(".result-link")).toHaveLength(1);
    expect(host.querySelector("a")?.hash).toBe(entryHash(skill.id));
    expect(shared.cards[0]!.entries).toHaveLength(3);
    const entries = [{ ...skill, id: "er:skill:other-guide-hidden" }];
    renderVisualResults(host, { ...shared, cards: [{ ...shared.cards[0]!, entries }] }, undefined, true, choose);
    expect(host.querySelector(".icon-lookup-confirm")).toBeNull();
    expect(host.textContent).toContain("没有找到足够相似");
    expect(choose).not.toHaveBeenCalled();
  });

  it("uses the selected edition and preserves it in every link even without an image collection", async () => {
    setLocale("en", false);
    const f = setup();
    const lookup = vi.spyOn(f.other, "entryDetail").mockResolvedValue(detail());
    const read = vi.spyOn(f.other, "entryLinks").mockImplementation(async (id, _, filter) => links(id, filter.kind, mod, filter.cursor));
    f.suggestions.mockResolvedValue({ items: [owner, owner, mod, "offline"].map(dataset => ({ ...skill, dataset })), unavailable: [] });
    const { find, input, dialog, trigger } = f.home();
    find("Example");
    await vi.waitFor(() => expect(dialog.querySelectorAll(".icon-lookup__option")).toHaveLength(2));
    expect(f.suggestions.mock.calls[0]![1]).toEqual([owner, mod]);
    expect(dialog.querySelector("input[type=file]")).toBeNull();
    expect(lookup).not.toHaveBeenCalled();
    const row = dialog.querySelectorAll(".icon-lookup__option")[1]!;
    row.querySelector("button")!.click();
    await vi.waitFor(() => expect(skillHeadings(dialog)).toEqual(["Default skill on", "Compatible equipment"]));
    expect(dialog.querySelector(".icon-lookup__group li a")?.textContent).toBe("Example sword");
    expect(f.read).not.toHaveBeenCalled();
    expect(read).toHaveBeenCalledTimes(2);
    await checkSkillPages(dialog);
    expect(input.value).toBe("Example");
    for (const result of dialog.querySelectorAll<HTMLAnchorElement>(".icon-lookup__result a")) {
      const params = new URL(result.href).searchParams;
      expect(params.get("dataset")).toBe(mod);
      expect(params.get("datasets")).toBe([owner, mod].join(","));
    }
    dialog.dispatchEvent(new Event("cancel"));
    expect(document.activeElement).toBe(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
  });

  it("skips title-only catalogs in mixed lookup without changing the reader's selection", async () => {
    const f = setup();
    const guide = { ...base, id: "age-of-night-guide", capabilities: { detail: true, catalog_names_only: true } };
    const hidden = { ...weapon, id: "er:weapon:age-of-night-guide-example", dataset: guide.id };
    f.suggestions.mockResolvedValue({ items: [hidden, { ...weapon, dataset: owner }], unavailable: [] });
    const { find, dialog } = f.home([guide, base]);
    find(weapon.name);
    await vi.waitFor(() => expect(dialog.querySelectorAll(".icon-lookup__option")).toHaveLength(1));
    expect(f.suggestions.mock.calls[0]![1]).toEqual([owner]);
    const row = dialog.querySelector(".icon-lookup__option")!;
    expect(row.querySelector("button")).not.toBeNull();
    const url = new URL(row.querySelector("a")!.href);
    expect(url.hash).toBe(entryHash(weapon.id));
    expect(url.searchParams.get("datasets")).toBe([guide.id, owner].join(","));
  });

  it("checks each shared icon target and ignores stale selections from a title-only catalog", () => {
    const f = setup();
    const guide = { ...base, id: "age-of-night-guide", capabilities: { detail: true, catalog_names_only: true } };
    const vanilla = { ...base, capabilities: { detail: true, entry_links: false } };
    const client = vi.fn(() => f.api);
    const lookup = createIconLookup({
      root: f.api, choices: [vanilla, guide], ids: [owner, guide.id], client, href: (_, id) => entryHash(id),
    });
    document.body.append(lookup.panel);
    const cards = document.createElement("div");
    renderVisualResults(cards, { ...shared, cards: [{ ...shared.cards[0]!, entries: [skill, weapon] }] },
      undefined, true, lookup.choose);
    expect(cards.querySelectorAll(".result-link")).toHaveLength(2);
    expect(cards.querySelectorAll(".icon-lookup-confirm")).toHaveLength(1);
    expect(cards.querySelector(".icon-lookup-confirm")?.getAttribute("aria-label")).toContain(weapon.name);
    const stale = { ...weapon, id: "er:weapon:age-of-night-guide-example" };
    renderVisualResults(cards, { ...shared, dataset_id: guide.id, cards: [{
      ...shared.cards[0]!, thumbnail: `/datasets/${guide.id}/media/entry-images/asset/thumb/1.webp`, entries: [stale],
    }] }, undefined, true, lookup.choose);
    expect(cards.querySelector(".result-link")).not.toBeNull();
    expect(cards.querySelector(".icon-lookup-confirm")).toBeNull();
    lookup.choose({ ...stale, owner: guide.id, build: version }, lookup.panel);
    expect(lookup.panel.querySelector<HTMLElement>(".icon-lookup__result")!.hidden).toBe(true);
    expect(client).not.toHaveBeenCalled();
    expect(f.load).not.toHaveBeenCalled();
    expect(f.read).not.toHaveBeenCalled();
    lookup.dispose();
  });

  it("folds both name choices and their prompt, then returns to the exact option on collapse", async () => {
    const f = setup();
    const second = { ...skill, id: "er:skill:801", name: "另一战技" };
    f.suggestions.mockResolvedValue({ items: [skill, second].map(item => ({ ...item, dataset: owner })), unavailable: [] });
    const { find, dialog, input } = f.home([base]);
    const items = dialog.querySelector<HTMLElement>(".icon-lookup__candidates")!;
    const result = dialog.querySelector<HTMLElement>(".icon-lookup__result")!;
    for (const item of [skill, second]) {
      find(item.name);
      await vi.waitFor(() => expect(items.querySelector("button")).toBeTruthy());
      expect(items.hidden).toBe(false);
      const option = items.querySelector("button")!;
      f.load.mockResolvedValueOnce(detail(item));
      option.click();
      expect(items.hidden).toBe(true);
      expect(dialog.querySelector("[aria-live]")!.textContent).toBe("");
      expect(document.activeElement).toBe(result);
      if (item === skill) {
        await vi.waitFor(() => expect(result.querySelector(".icon-lookup__pair-start")).toBeTruthy());
        result.querySelector<HTMLButtonElement>(".icon-lookup__pair-start")!.click();
        expect(document.activeElement).toBe(input);
      } else {
        result.querySelector<HTMLButtonElement>(".icon-lookup__header button")!.click();
        expect(items.hidden).toBe(false);
        expect(document.activeElement).toBe(option);
      }
    }
    expect(f.suggestions).toHaveBeenCalledTimes(2);
  });

  it.each(["zh", "en"] as const)("uses an open weapon without fetching images, detail or names (%s)", async locale => {
    setLocale(locale, false);
    const f = setup();
    const trigger = entryLookupButton(f.api, base, detail(weapon), f.controller.signal)!;
    document.body.append(trigger);
    expect(f.read).not.toHaveBeenCalled();
    trigger.click();
    await vi.waitFor(() => expect(skillHeadings(document)).toEqual(locale === "zh"
      ? ["自带战技", "可通过战灰安装的战技"] : ["Default skill", "Skills available via ashes"]));
    expect(f.read.mock.calls.map(([, , filter]) => filter.direction)).toEqual(["out", "out"]);
    await checkSkillPages(document);
    expect(f.load).not.toHaveBeenCalled();
    expect(f.suggestions).not.toHaveBeenCalled();
    expect(f.image).not.toHaveBeenCalled();
    expect(entryLookupButton(f.api, overlay, detail(), f.controller.signal)).toBeNull();
    expect(entryLookupButton(f.api, { ...base, capabilities: {} }, detail(), f.controller.signal)).toBeNull();
    f.controller.abort();
    expect(document.querySelector("dialog")).toBeNull();
  });

  it("refuses a stale visual match and a foreign link group without losing the selection or the verified group", async () => {
    const f = setup();
    f.load.mockResolvedValueOnce({ ...detail(), build_id: "obsolete" });
    f.read.mockResolvedValueOnce(links(skill.id, "built_in", mod));
    const { lookup, cards } = f.picker();
    cards.querySelectorAll<HTMLButtonElement>(".icon-lookup-confirm")[1]!.click();
    await vi.waitFor(() => expect(lookup.panel.textContent).toContain("未能核对"));
    expect(f.read).not.toHaveBeenCalled();
    lookup.panel.querySelector<HTMLButtonElement>("[role=status] button")!.click();
    await vi.waitFor(() => expect(lookup.panel.textContent).toContain("可安装此战灰"));
    expect(lookup.panel.textContent).not.toContain("自带此战技");
    expect(lookup.panel.textContent).toContain("重试");
    expect(cards.querySelectorAll(".icon-lookup-confirm")).toHaveLength(2);
  });

  it("retains previous candidates after failure, allows reporting an unknown object, and ignores a late response", async () => {
    const f = setup();
    let finish!: (data: EntrySuggestions) => void;
    f.suggestions.mockResolvedValueOnce({ items: [{ ...skill, dataset: owner }], unavailable: [] })
      .mockRejectedValueOnce(new Error()).mockResolvedValueOnce({ items: [], unavailable: [] })
      .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    const { find, dialog } = f.home([base]);
    find("测试");
    await vi.waitFor(() => expect(dialog.querySelector(".icon-lookup__option")).not.toBeNull());
    find("重试");
    await vi.waitFor(() => expect(dialog.textContent).toContain("已保留上次候选"));
    expect(dialog.textContent).toContain(skill.name);
    find("未入库");
    await vi.waitFor(() => expect(dialog.querySelector("a[href='#/feedback']")).not.toBeNull());
    find("待返回");
    f.controller.abort();
    expect(f.suggestions.mock.calls.at(-1)?.[2].aborted).toBe(true);
    finish({ items: [{ ...ash, dataset: owner }], unavailable: [] });
    await Promise.resolve();
    expect(dialog.textContent).not.toContain(ash.name);
    expect(f.read).not.toHaveBeenCalled();
  });

  it("offers a name fallback but never triggers a link query for an unknown icon or a library without links", async () => {
    const f = setup();
    const choices = [base, { ...overlay, capabilities: {} }];
    let selected = [owner];
    const lookup = createIconLookup({
      root: f.api, choices, ids: [owner, mod], client: () => f.api, href: (_, id) => entryHash(id), selectedIds: () => selected,
    });
    document.body.append(lookup.panel, lookup.recovery!);
    lookup.recovery!.querySelector("button")!.click();
    const input = lookup.panel.querySelector("input")!;
    expect(document.activeElement).toBe(input);
    f.suggestions.mockResolvedValue({ items: [owner, mod].map(dataset => ({ ...skill, dataset })), unavailable: [] });
    input.value = "示例";
    const submit = lookup.panel.querySelector<HTMLButtonElement>(".icon-lookup__line button")!;
    submit.click();
    await vi.waitFor(() => expect(lookup.panel.querySelector(".icon-lookup__option button")).not.toBeNull());
    expect(f.suggestions.mock.calls[0]?.[1]).toEqual([owner]);
    selected = [mod];
    lookup.resetScope();
    expect(input.value).toBe("示例");
    expect(lookup.panel.querySelector(".icon-lookup__option")).toBeNull();
    submit.click();
    await vi.waitFor(() => expect(lookup.panel.querySelector(".icon-lookup__option")).not.toBeNull());
    expect(f.suggestions.mock.calls[1]?.[1]).toEqual([mod]);
    expect(lookup.panel.querySelector(".icon-lookup__option button")).toBeNull();
    expect(f.read).not.toHaveBeenCalled();
    expect(f.load).not.toHaveBeenCalled();
    lookup.dispose();
  });

  it.each(["no_data", "empty"] as const)("keeps verified pages on cursor failure and identifies %s", async availability => {
    const f = setup();
    const { lookup, cards } = f.picker();
    f.read.mockImplementationOnce(async () => ({
      ...links(skill.id, "built_in"), availability, total: 0, items: [],
    }));
    cards.querySelectorAll<HTMLButtonElement>(".icon-lookup-confirm")[1]!.click();
    await vi.waitFor(() => expect(skillHeadings(lookup.panel)).toEqual(["自带此战技", "可安装此战灰"]));
    expect(lookup.panel.querySelector('[data-kind="built_in"] p')?.textContent)
      .toBe(availability === "empty" ? "当前没有符合条件的记录。" : "当前资料不足。");
    if (availability === "empty") {
      f.read.mockResolvedValueOnce({ ...links(skill.id, "ash_compatible", owner, "next"), total: 3 });
    } else {
      f.read.mockRejectedValueOnce(new Error("offline"));
    }
    const next = lookup.panel.querySelector<HTMLButtonElement>(".icon-lookup__more button")!;
    next.click();
    await vi.waitFor(() => expect(next.textContent).toContain("加载失败"));
    expect(lookup.panel.querySelectorAll(".icon-lookup__group li")).toHaveLength(1);
    next.click();
    await vi.waitFor(() => expect(lookup.panel.querySelectorAll(".icon-lookup__group li")).toHaveLength(2));
    expect(f.read.mock.calls.at(-1)?.[2].cursor).toBe("next");
  });

  it("rejects an early last page and retries the same cursor without losing a verified row", async () => {
    const f = setup();
    const { lookup, cards } = f.picker();
    const first = { ...links(ash.id, "ash_compatible"), total: 3 };
    const last = { ...links(ash.id, "ash_compatible", owner, "next"), total: 3 };
    f.read.mockResolvedValueOnce(first).mockResolvedValueOnce(last).mockResolvedValueOnce({
      ...last, items: [...last.items, { ...last.items[0]!, id: weapon.id + "3" }],
    });
    cards.querySelector<HTMLButtonElement>(".icon-lookup-confirm")!.click();
    await vi.waitFor(() => expect(skillHeadings(lookup.panel)).toEqual(["可安装此战灰"]));
    const more = lookup.panel.querySelector<HTMLButtonElement>(".icon-lookup__more button")!;
    const hashes = () => [...lookup.panel.querySelectorAll<HTMLAnchorElement>("li > a")].map(a => a.hash);
    more.click();
    await vi.waitFor(() => expect(more.textContent).toBe("加载失败，重试"));
    expect(hashes()).toEqual([entryHash(weapon.id)]);
    more.click();
    await vi.waitFor(() => expect(hashes()).toEqual(["", "2", "3"].map(suffix => entryHash(weapon.id + suffix))));
    expect(f.read.mock.calls.map(([, , q]) => [q.limit, q.cursor])).toEqual([[4, undefined], [12, "next"], [12, "next"]]);
    expect(more.hidden).toBe(true);
  });
});
