import { afterEach, expect, it } from "vitest";
import { catalogTags } from "../entry-detail/catalog-reading";
import { ACQUISITION_LABELS_EN, setLocale } from "../i18n";
import { SavedLibrary, savedSearch } from "../saved";
import { savedTarget } from "../saved-query";
import { filterLabel, toCatalogRequest } from "./catalog";
import { createSearchForm, stateFromForm } from "./filters";
import { parseSearchState, toSearchRequest } from "./state";

const owner = "eldenring";
const value = "quest_reward";
const query = (href: string) => new URLSearchParams(href.slice("#/search?".length));

afterEach(() => {
  localStorage.clear();
  document.body.replaceChildren();
  setLocale("zh", false);
});

it.each(["zh", "en"] as const)("keeps the quest clue label on entry, selection and saved browse in %s", locale => {
  setLocale(locale, false);
  const title = locale === "en" ? "Quest clues" : "支线获取线索";
  const tags = catalogTags({
    filters: [{ facet: "types", value: "consumable" }, { facet: "acquisition_types", value }], peers: [],
  }, true);
  const link = tags.querySelector<HTMLAnchorElement>("a[href*='acquisition_types=']")!;
  expect(link.textContent).toBe(title);
  const original = query(link.hash);
  expect(original.get("acquisition_types")).toBe(value);
  expect(new SavedLibrary().set(owner, savedSearch(original), true)).toBe(true);
  const restored = savedTarget(new SavedLibrary().list(owner)[0]!, owner, [owner]);
  expect(restored.caption).toBe(title);
  const state = parseSearchState(query(restored.href));
  const form = createSearchForm(state);
  document.body.append(form);
  const option = { value, count: 16, label: "支线奖励" };
  const detail = { facets: { acquisition_types: [option] }, type_counts: { consumable: 16 }, showCounts: true };
  form.dispatchEvent(new CustomEvent("facetdata", { detail }));
  const selected = form.querySelector<HTMLInputElement>("input[name=acquisition_types]:checked")!;
  expect(selected.value).toBe(value);
  expect(selected.closest("label")?.textContent).toBe(`${title} (16)`);
  expect([...form.querySelectorAll(".filter-chip")].map(chip => chip.textContent)).toContain(`${title} ×`);
  expect(toCatalogRequest(stateFromForm(form))).toMatchObject({ types: ["consumable"], acquisition_types: [value] });
  expect(filterLabel("acquisition_types", { value: "boss_reward", count: 1 }))
    .toBe(locale === "en" ? "Boss Reward" : "首领奖励");
  expect(ACQUISITION_LABELS_EN.quest_reward).toBe("Quest Reward");
});

it("localizes a saved route filter after switching languages while preserving the player's query", () => {
  const saved = savedSearch(new URLSearchParams({ q: "支线奖励", acquisition_type: value }));
  expect(savedTarget(saved, owner, [owner]).caption).toBe("支线获取线索");
  setLocale("en", false);
  const restored = savedTarget(saved, owner, [owner]);
  expect(restored.caption).toBe("Quest clues");
  expect(toSearchRequest(parseSearchState(query(restored.href)))).toMatchObject({
    query: "支线奖励", filters: { acquisition_type: value },
  });
});
