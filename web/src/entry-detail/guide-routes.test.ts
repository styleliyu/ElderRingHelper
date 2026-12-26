import { afterEach, expect, it } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { resolveRoute } from "../router";
import { toCatalogRequest } from "../search/catalog";
import { readMultiView } from "../search/multi-state";
import { parseSearchState } from "../search/state";
import { guideRoutes } from "./guide-routes";

const dataset = "onimusha-guide";
const purchase = { region: "Roundtable Hold", method: "merchant" };
const pickup = { region: "Limgrave", method: "pickup" };

function detail(routes?: EntryDetailResponse["mod_routes"]): EntryDetailResponse {
  const result = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  Object.assign(result.entry, { entity_id: "er:armor:onimusha-guide-normal-armor", entity_type: "armor" });
  result.mod_routes = routes;
  result.mod_item = {
    acquisition_types: ["merchant", "starting_equipment", "pickup"],
    summary_zh: "圆桌厅堂购买，也可在宁姆格福拾取。",
    summary_en: "Buy at Roundtable Hold or pick up in Limgrave.", facts: [], sources: [],
  };
  return result;
}

afterEach(() => {
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

it("uses the two exact reviewed pairs in order without combining unrelated evidence or stale filters", () => {
  history.replaceState(null, "", "/ui/?dataset=onimusha-guide&unused=hidden#/search?q=old&offset=30&type=weapon");
  const nav = guideRoutes(detail([purchase, pickup, { ...purchase }]), dataset, [dataset])!;
  expect(nav.getAttribute("aria-label")).toBe("同地区获取");
  const links = [...nav.querySelectorAll("a")];
  expect(links.map(link => link.textContent)).toEqual(["圆桌厅堂 · 购买", "宁姆格福 · 拾取"]);
  for (const [index, pair] of [purchase, pickup].entries()) {
    const link = links[index]!;
    expect(link.search).toBe("?dataset=onimusha-guide");
    const { route } = resolveRoute(link.hash);
    expect(route.kind).toBe("search");
    expect([...route.query.keys()]).toEqual(["regions", "acquisition_types"]);
    expect(toCatalogRequest(parseSearchState(route.query))).toMatchObject({
      query: "", types: [], scope: "all", offset: 0, regions: [pair.region], acquisition_types: [pair.method],
    });
  }
});

it("preserves owner, active libraries, language and the multi-library show filter", () => {
  setLocale("en", false);
  const ids = ["eldenring", "reforged-guide", dataset] as const;
  const region = "Charo's Hidden Grave";
  const nav = guideRoutes(detail([{ region, method: "enemy_drop" }]), dataset, ids)!;
  const link = nav.querySelector("a")!;
  expect(link.textContent).toBe("Charo's Hidden Grave · Enemy Drop");
  expect(nav.textContent).not.toMatch(/[\u3400-\u9fff]/);
  const params = new URL(link.href).searchParams;
  expect(params.get("dataset")).toBe(dataset);
  expect(params.get("datasets")).toBe(ids.join(","));
  expect(params.get("lang")).toBe("en");
  const view = readMultiView(resolveRoute(link.hash).route.query, [...ids]);
  expect(view.show).toBe(dataset);
  expect(view.pages.size).toBe(0);
  expect(view.state.catalogFilters).toEqual({ regions: [region], acquisition_types: ["enemy_drop"] });
});

it("retains distinct routes with one shared field and restores an omitted owner exactly once", () => {
  const nav = guideRoutes(detail([pickup, { ...pickup, method: "chest" }, { ...pickup, region: "Caelid" }]),
    dataset, ["eldenring", "base", "bad?name"])!;
  const links = [...nav.querySelectorAll("a")];
  expect(links.map(link => link.textContent)).toEqual(["宁姆格福 · 拾取", "宁姆格福 · 宝箱", "盖利德 · 拾取"]);
  const params = new URL(links[0]!.href).searchParams;
  expect(params.get("datasets")).toBe("onimusha-guide,eldenring");
  expect(resolveRoute(links[0]!.hash).route.query.get("show")).toBe(dataset);
});

it("never infers regions from acquisition tags, text or an entry belonging to another dataset", () => {
  expect(guideRoutes(detail(), dataset, [])).toBeUndefined();
  expect(guideRoutes(detail([]), dataset, [dataset])).toBeUndefined();
  expect(guideRoutes(detail([pickup]), "reforged-guide", [dataset])).toBeUndefined();
  expect(guideRoutes(detail([pickup]), "eldenring", [dataset])).toBeUndefined();
  expect(guideRoutes(detail([pickup]), "onimusha-guide?bad", [dataset])).toBeUndefined();
});

it("filters unsupported regions, placeholder methods and malformed values without an empty wrapper", () => {
  const invalid = [
    null, {}, { ...pickup, region: "" }, { ...pickup, method: "" }, { ...pickup, region: "weapon" },
    { ...pickup, region: "Unknown" }, { ...pickup, region: "__proto__" }, { ...pickup, method: "unknown" },
    { ...pickup, region: "Limgrave&show=eldenring" }, { ...pickup, method: "pickup&category=tools" },
    { ...pickup, method: "author_guide" }, { ...pickup, method: "constructor" },
  ] as NonNullable<EntryDetailResponse["mod_routes"]>;
  expect(guideRoutes(detail(invalid), dataset, [])).toBeUndefined();
  const nav = guideRoutes(detail([...invalid, pickup]), dataset, [])!;
  expect(nav.querySelectorAll("a")).toHaveLength(1);
  expect(nav.querySelector("a")!.search).toBe("?dataset=onimusha-guide");
});
