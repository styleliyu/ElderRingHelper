import { afterEach, expect, it } from "vitest";
import { catalogTags } from "../entry-detail/catalog-reading";
import { setLocale } from "../i18n";
import { renderCatalogFilters, toCatalogRequest } from "./catalog";
import { parseSearchState } from "./state";

afterEach(() => setLocale("zh", false));

it.each([
  ["regions", "Charo's Hidden Grave", "卡罗隐藏墓地", "Charo's Hidden Grave"],
  ["regions", "Flame Peak", "火焰之巅", "Flame Peak"],
  ["regions", "弃置恶兆的地底", "弃置恶兆的地底", "Subterranean Shunning-Grounds"],
  ["regions", "Belurat", "“塔之镇”贝瑞特", "Belurat, Tower Settlement"],
  ["regions", "Rauh Base", "劳弗下方", "Rauh Base"],
  ["regions", "Abyssal", "谷底森林", "Abyssal Woods"],
  ["place_regions", "Weeping", "啜泣半岛", "Weeping Peninsula"],
  ["place_regions", "Liurnia", "湖之利耶尼亚", "Liurnia of the Lakes"],
])("localizes %s %s from the entry to the selected filter without changing its key", (facet, value, zh, en) => {
  const type = facet === "place_regions" ? "location" : "weapon";
  const option = { value, label: facet === "place_regions" ? zh : undefined, count: 1 };
  for (const locale of ["zh", "en"] as const) {
    setLocale(locale, false);
    const title = locale === "en" ? en : zh;
    const tags = catalogTags({
      filters: [{ facet: "types", value: type }, { facet, value, label: option.label }], peers: [],
    }, true);
    const link = [...tags.querySelectorAll("a")].find(tag => tag.hash.includes(`&${facet}=`))!;
    expect(link.textContent).toBe(title);
    const state = parseSearchState(new URLSearchParams(link.hash.slice("#/search?".length)));
    expect(toCatalogRequest(state)).toMatchObject({ types: [type], [facet]: [value] });
    const host = document.createElement("div");
    renderCatalogFilters(host, {
      total: 1, offset: 0, limit: 30, items: [], facets: { [facet]: [option] },
    }, state);
    const selected = host.querySelector<HTMLInputElement>(`input[name="${facet}"]:checked`)!;
    expect(selected.value).toBe(value);
    expect(selected.dataset.label).toBe(title);
  }
});
