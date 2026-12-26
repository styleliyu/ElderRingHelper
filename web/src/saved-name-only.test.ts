import { afterEach, expect, it } from "vitest";
import { setLocale } from "./i18n";
import { resolveRoute } from "./router";
import { SavedLibrary, savedSearch } from "./saved";
import { confirmBackup, exportBackup, previewBackup } from "./saved-backup";
import { savedTarget } from "./saved-query";
import { readMultiView } from "./search/multi-state";

const owner = "eldenring";
const ids = [owner, "convergence"];
const params = (value: string) => new URLSearchParams(value);
const query = (href: string) => resolveRoute(new URL(href, location.href).hash).route.query;

afterEach(() => {
  localStorage.clear();
  setLocale("zh", false);
});

it("keeps name-only sort and resumes a single-library offset without changing the saved identity", () => {
  const key = "q=Moonveil&mode=name&sort=name_en_desc&illustrated=1";
  const saved = savedSearch(params(key + "&offset=48&per=24&page.convergence=5&cursor=old"), [owner]);
  expect(saved.id).toBe(savedSearch(params(key)).id);
  expect(saved.position).toBe("offset=48");
  const links = savedTarget(saved, owner, ids);
  expect(links.caption).toContain("按名称");
  expect(links.caption).toContain("英文名 ↓");
  expect(Object.fromEntries(query(links.href))).toEqual(Object.fromEntries(params(key)));
  expect(Object.fromEntries(query(links.resume!))).toEqual({ ...Object.fromEntries(params(key)), offset: "48" });
  expect(links.resume).not.toMatch(/cursor|per=|page\.|datasets=/);
  setLocale("en", false);
  expect(savedTarget(saved, owner, ids).caption).toContain("Name only");
});

it("restores the name filter with sort, selected group, size and independent pages from a backup", () => {
  const input = params("q=blade&mode=name&sort=name_asc&show=convergence&per=24&page.eldenring=3&page.convergence=7");
  const item = savedSearch(input, ids);
  const library = new SavedLibrary();
  library.set(owner, item, true);
  const backup = exportBackup(library);
  expect(backup).toMatchObject({ count: 1, skipped: 0 });
  localStorage.clear();
  expect(confirmBackup(previewBackup(backup.text, library), library).added).toBe(1);
  const restored = new SavedLibrary().list(owner)[0]!;
  const links = savedTarget(restored, owner, [owner]);
  expect(new URL(links.resume!, location.href).searchParams.get("datasets")).toBe(ids.join(","));
  expect(readMultiView(query(links.resume!), ids)).toMatchObject({
    state: { query: "blade", nameOnly: true, sort: "name_asc" },
    show: "convergence", per: 24, pages: new Map([[owner, 3], ["convergence", 7]]),
  });
  expect(Object.fromEntries(query(links.href))).toEqual({ q: "blade", mode: "name", sort: "name_asc" });
});

it("keeps the same query in three separate modes and does not resume text or visual offsets", () => {
  const library = new SavedLibrary();
  for (const suffix of ["", "&mode=visual", "&mode=name"]) {
    const item = savedSearch(params("q=blue&offset=60" + suffix));
    library.set(owner, item, true);
    if (suffix !== "&mode=name") {
      expect(item.position).toBeUndefined();
      expect(savedTarget({ ...item, position: "offset=60" }, owner, ids).resume).toBeUndefined();
    }
  }
  const backup = exportBackup(library);
  expect(backup.count).toBe(3);
  localStorage.clear();
  const plan = previewBackup(backup.text, library);
  expect(plan).toMatchObject({ duplicates: 0, skipped: 0 });
  expect(plan.additions.map(row => row.item.id).sort()).toEqual([
    "#/search?q=blue", "#/search?q=blue&mode=name", "#/search?q=blue&mode=visual",
  ]);
  expect(plan.additions.find(row => row.item.id.includes("mode=name"))?.item.position).toBe("offset=60");
});

it("rejects a mode switch in position, unknown modes and repeated modes in archived records", () => {
  const base = { dataset: owner, kind: "search", label: "刀", id: "#/search?q=blade&mode=name" };
  const records = [{ ...base, position: "mode=visual&offset=10" }, { ...base, position: "offset=1000001" },
    { ...base, id: base.id + "&mode=name" }, { ...base, id: base.id + "&mode=visual" },
    { ...base, id: base.id + "s" }, { ...base, position: "offset=1000000" }];
  const plan = previewBackup(JSON.stringify({ format: "elden-rag:saved", version: 2, records }), new SavedLibrary());
  expect(plan).toMatchObject({ skipped: 5, duplicates: 0, additions: [{ item: { position: "offset=1000000" } }] });
});
