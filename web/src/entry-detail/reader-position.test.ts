import { afterEach, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import { entryHash } from "../router";
import { mountReader } from "./reader";
import { positionReader } from "./reader-position";

afterEach(() => { vi.unstubAllGlobals(); });

function layout(width = 1440, height = 900, panelWidth = 352) {
  vi.stubGlobal("innerWidth", width);
  vi.stubGlobal("innerHeight", height);
  const list = document.createElement("ul");
  const panel = document.createElement("dialog");
  document.body.append(list, panel);
  vi.spyOn(panel, "offsetWidth", "get").mockReturnValue(panelWidth);
  const panelHeight = vi.spyOn(panel, "offsetHeight", "get").mockImplementation(() =>
    Math.min(261, parseFloat(panel.style.getPropertyValue("--reader-space")) || 261));
  function link(left: number, top: number, w: number, h = 30) {
    const row = document.createElement("li");
    const a = document.createElement("a");
    a.href = "#/entry/item";
    vi.spyOn(a, "getBoundingClientRect").mockReturnValue(new DOMRect(left, top, w, h));
    row.append(a);
    list.append(row);
    return a;
  }
  function checkPlacement(dialog: HTMLElement) {
    const rect = new DOMRect(parseFloat(dialog.style.left), parseFloat(dialog.style.top), dialog.offsetWidth, dialog.offsetHeight);
    expect(rect.left).toBeGreaterThanOrEqual(0);
    expect(rect.top).toBeGreaterThanOrEqual(0);
    expect(rect.right).toBeLessThanOrEqual(width);
    expect(rect.bottom).toBeLessThanOrEqual(height);
    for (const target of document.querySelectorAll("a, button")) {
      if (dialog.contains(target)) continue;
      const box = target.getBoundingClientRect();
      const overlaps = rect.left < box.right && rect.right > box.left && rect.top < box.bottom && rect.bottom > box.top;
      expect(overlaps, `covered control at (${box.left}, ${box.top})`).toBe(false);
    }
    return rect;
  }
  function place(origin: HTMLElement) {
    positionReader(panel, origin);
    return checkPlacement(panel);
  }
  return { link, place, panelHeight, checkPlacement };
}

it("positions the mounted reader clear of the next link when a catalog preview loads", async () => {
  const { link, checkPlacement } = layout();
  const trigger = link(141, 435, 84);
  link(141, 474, 84);
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  detail.entry.description = null;
  detail.sections = [{ kind: "overview", availability: "restricted_by_profile", context: {}, source_refs: [] }];
  detail.catalog_navigation = { filters: [{ facet: "types", value: "weapon" }], peers: [] };
  trigger.href = entryHash(detail.entry.entity_id);
  const api = new ApiClient();
  vi.spyOn(api, "entryDetail").mockResolvedValue(detail);
  const owner = new AbortController();
  vi.useFakeTimers();
  try {
    mountReader(document.body, trigger.closest("ul")!, api, { build_id: detail.build_id }, owner.signal);
    trigger.focus();
    vi.advanceTimersByTime(350);
    const reader = document.querySelector<HTMLDialogElement>(".wiki-reader--floating[open]")!;
    vi.spyOn(reader, "offsetWidth", "get").mockReturnValue(352);
    vi.spyOn(reader, "offsetHeight", "get").mockReturnValue(211);
    await vi.advanceTimersByTimeAsync(0);
    expect(reader.querySelector(".catalog-notice")).not.toBeNull();
    expect(document.activeElement).toBe(trigger);
    checkPlacement(reader);
  } finally {
    owner.abort();
    vi.useRealTimers();
  }
});

it.each([
  [1440, 900, 141, 460, 586],
  [960, 640, 123, 305, 420],
])("clears the sword above the bow, the longer shield below and the adjacent armor at %i px", (w, h, x, y, armor) => {
  const { link, place, panelHeight } = layout(w, h);
  panelHeight.mockReturnValue(211);
  link(x, y - 39, 70);
  const bow = link(x, y, 70);
  link(x + 3, y + 39, 99);
  const grid = document.createElement("div");
  const armorList = document.createElement("ul");
  grid.className = "class-gear-grid";
  grid.append(bow.closest("ul")!, armorList);
  document.body.append(grid);
  for (const offset of [-39, 0, 39, 78]) armorList.append(link(armor, y + offset, 160).closest("li")!);
  place(bow);
});

it("keeps both instances of the same sword independently reachable", () => {
  const { link, place } = layout();
  const right = link(141, 435, 84);
  const left = link(141, 474, 84);
  place(right);
  place(left);
});

it("makes room above wrapped English gear and armor links on a short desktop", () => {
  const { link, place } = layout(960, 540, 307);
  link(126, 216, 115);
  const bow = link(123, 255, 102);
  link(58, 321, 194);
  link(420, 216, 172);
  link(355, 282, 240);
  link(355, 345, 199);
  link(355, 408, 189);
  link(729, 216, 155);
  const preview = place(bow);
  expect(preview.bottom).toBeLessThanOrEqual(216);
  expect(preview.bottom).toBeGreaterThanOrEqual(207);
});

it("opens to the left for the first spell near the right edge", () => {
  const { link, place } = layout();
  const spell = link(1031, 435, 99);
  link(1031, 474, 99);
  link(1031, 513, 99);
  expect(place(spell).right).toBeLessThanOrEqual(1031);
});

it("uses a free vertical gap beside a row of skill links and preview buttons", () => {
  const { link, place } = layout(960, 640);
  link(52, 289, 221, 62);
  const target = link(349, 289, 221, 62);
  const button = document.createElement("button");
  vi.spyOn(button, "getBoundingClientRect").mockReturnValue(new DOMRect(574, 300, 42, 40));
  target.after(button);
  link(646, 289, 221, 62);
  link(349, 478, 221, 62);
  expect(place(target).bottom).toBeLessThanOrEqual(289);
});

it("uses the left margin for a wide collection row between two other entries", () => {
  const { link, place } = layout(960, 640, 307);
  link(334, 201, 519, 78);
  const middle = link(334, 281, 519, 78);
  link(334, 360, 519, 78);
  expect(place(middle).right).toBeLessThan(334);
});

it("checks links inside adjacent skill cards, beyond the current heading", () => {
  const { link, place, panelHeight } = layout(960, 640, 307);
  panelHeight.mockReturnValue(201);
  const skills = document.createElement("div");
  skills.className = "skill-list";
  document.body.append(skills);
  const current = link(41, 305, 150);
  for (const a of [
    link(41, 130, 90), link(485, 130, 120),
    current, link(485, 305, 105),
    link(41, 479, 75), link(485, 479, 105),
  ]) {
    const heading = document.createElement("h3");
    heading.append(a);
    skills.append(heading);
  }
  const preview = place(current);
  expect(preview.left).toBeLessThanOrEqual(current.getBoundingClientRect().right);
});

it("keeps controls on screen after a short loading message grows near the bottom edge", () => {
  const { link, place, panelHeight } = layout(1024, 550);
  const target = link(940, 503, 70);
  panelHeight.mockReturnValue(110);
  place(target);
  panelHeight.mockReturnValue(336);
  place(target);
});

it("uses the gap between rows instead of making the pointer cross another skill", () => {
  const { link, place } = layout();
  const origin = link(59, 435, 104);
  for (const top of [85, 260, 435, 609, 784]) {
    if (top !== 435) link(59, top, 104);
    link(426, top, 104);
  }
  const preview = place(origin);
  expect(preview.left).toBe(59);
  expect(preview.height).toBeGreaterThan(100);
  expect(preview.height).toBeLessThan(144);
});

it("limits only the floating reader when neither side of a wide link has enough room", () => {
  const { link, place } = layout(960, 480);
  const wide = link(240, 210, 500, 60);
  expect(place(wide).height).toBeLessThan(210);
  wide.remove();
  expect(place(link(48, 210, 120)).height).toBe(261);
});
