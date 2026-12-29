import { afterEach, expect, it } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { placeVariants } from "./place-variants";

const region = { entity_id: "er:place:10", kind: "region" } as const;
const landmark = { entity_id: "er:place:11", kind: "landmark" } as const;
const grace = { entity_id: "er:place:12", kind: "grace" } as const;

function detail(variants: unknown, id: string = region.entity_id) {
  const value = structuredClone(fixtureEntryDetail("er:location:moonlight-altar"));
  value.entry.entity_id = id;
  value.place_variants = variants as EntryDetailResponse["place_variants"];
  return value;
}

afterEach(() => setLocale("zh", false));

it("links only to the supplied same-name place in the current library", () => {
  const { nav } = placeVariants(detail([region, grace]))!;
  expect(nav.matches('nav[aria-label="同名地点"]')).toBe(true);
  expect(nav.querySelector('[aria-current="page"]')?.textContent).toBe("当前 · 区域");
  const links = nav.querySelectorAll("a");
  expect(links).toHaveLength(1);
  expect(links[0]?.getAttribute("href")).toBe(entryHash(grace.entity_id));
  expect(links[0]?.textContent).toBe("赐福 →");
  expect(nav.textContent).not.toContain("地图地标");
});

it("uses the member role rather than its ID length or position in the group", () => {
  setLocale("en", false);
  const { nav } = placeVariants(detail([region, landmark, grace], grace.entity_id))!;
  expect(nav.getAttribute("aria-label")).toBe("Same place name");
  expect(nav.querySelector('[aria-current="page"]')?.textContent).toBe("Current · Site of Grace");
  expect([...nav.querySelectorAll("a")].map(a => [a.textContent, a.getAttribute("href")])).toEqual([
    ["Area →", entryHash(region.entity_id)], ["Landmark →", entryHash(landmark.entity_id)],
  ]);
});

it("omits ambiguous, incomplete or foreign groups instead of showing a partial selection", () => {
  for (const variants of [
    undefined, null, {}, [], [region], [landmark, grace], [region, null], [region, grace, grace],
    [region, { ...grace, entity_id: region.entity_id }], [region, grace, { ...landmark, kind: "grace" }],
    [region, grace, { ...landmark, kind: "unknown" }], [region, { ...grace, kind: "constructor" }],
    [region, { ...grace, kind: ["grace"] }],
  ]) expect(placeVariants(detail(variants))).toBeUndefined();
  for (const entity_id of [
    null, [grace.entity_id], "er:weapon:10", "er:place:0", "er:place:012", "er:place:" + "1".repeat(21),
    "er:place:12?anchor=section-weapon", "er:place:12#fragment", "er:place:12\n", "javascript:alert(1)",
  ]) expect(placeVariants(detail([region, { entity_id, kind: "grace" }]))).toBeUndefined();
  const other = detail([region, grace]);
  other.entry.entity_type = "weapon";
  expect(placeVariants(other)).toBeUndefined();
});
