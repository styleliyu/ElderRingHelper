import { afterEach, expect, it } from "vitest";
import { resolveRoute } from "./router";
import { SavedLibrary, savedSearch } from "./saved";
import { confirmBackup, exportBackup, previewBackup } from "./saved-backup";
import { savedPosition, savedTarget } from "./saved-query";
import { readMultiView } from "./search/multi-state";

const ids = ["eldenring", "convergence"];
const base = { dataset: "eldenring", ...savedSearch(new URLSearchParams("illustrated=1"), ids) };
const archive = (...records: unknown[]) => JSON.stringify({ format: "elden-rag:saved", version: 1, records });
const params = (input: string) => new URLSearchParams(input);
const query = (href: string) => resolveRoute(new URL(href, location.href).hash).route.query;

afterEach(() => {
  localStorage.clear();
});

it.each([[12, "type=weapon"], [24, "q=moonveil"]] as const)(
  "restores %i items per library only through Resume for %s", (per, filter) => {
    const value = savedSearch(params(`${filter}&per=${per}&page.convergence=4&show=convergence&page.eldenring=3`), ids);
    expect(value.id).toBe(savedSearch(params(filter), ids).id);
    expect(value.position).toBe(`show=convergence&per=${per}&page.eldenring=3&page.convergence=4`);
    const links = savedTarget(value, "eldenring", ["eldenring"]);
    expect(query(links.href).has("per")).toBe(false);
    const resume = new URL(links.resume!, location.href);
    expect(resume.searchParams.get("datasets")).toBe(ids.join(","));
    expect(readMultiView(query(links.resume!), ids)).toMatchObject({
      show: "convergence", per, pages: new Map([["eldenring", 3], ["convergence", 4]]),
    });
  },
);

it("retains a first-page size, suppresses invalid sizes and keeps single-library offsets independent", () => {
  const sized = savedSearch(params("per=12"), ids);
  expect(sized.position).toBe("per=12");
  expect(query(savedTarget(sized, "eldenring", ids).resume!).get("per")).toBe("12");
  for (const invalid of ["6", "024", "12.0", "12&per=24", "12&per=12", "24%20", "0", ""]) {
    expect(savedPosition(params(`per=${invalid}&page.convergence=100000`), ids)).toBe("page.convergence=100000");
  }
  const single = savedSearch(params("per=24&show=eldenring&page.eldenring=2&offset=60"), ["eldenring"]);
  expect(single.position).toBe("offset=60");
  const { resume } = savedTarget(single, "eldenring", ids);
  expect(resume).not.toMatch(/per=|datasets=|show=|page\./);
  expect(query(resume!).get("offset")).toBe("60");
});

it("keeps the selected tab but no page or size for visual text, including a stale separate position", () => {
  const position = "show=convergence&per=12&page.convergence=9";
  const visual = savedSearch(params("q=blue&mode=visual&" + position), ids);
  expect(visual.position).toBe("show=convergence");
  const { resume } = savedTarget({ ...visual, position }, "eldenring", ids);
  expect(Object.fromEntries(query(resume!))).toEqual({ q: "blue", mode: "visual", show: "convergence" });
  expect(savedPosition(params("mode=visual&q=++&" + position), ids)).toBe(position);
});

it.each([6, 12, 24])("uses the same maximum offset for saved URLs and imports at size %i", per => {
  const page = Math.floor(1_000_000 / per) + 1;
  const size = per === 6 ? "" : `&per=${per}`;
  const ok = `page.convergence=${page}${size}`;
  const bad = `page.convergence=${page + 1}${size}`;
  const valid = savedPosition(params(ok), ids);
  expect(valid).toContain(`page.convergence=${page}`);
  expect(savedPosition(params(bad), ids) ?? "").not.toContain("page.convergence");
  const plan = previewBackup(archive({ ...base, position: bad }, { ...base, position: ok }), new SavedLibrary());
  expect(plan.skipped).toBe(1);
  expect(plan.additions[0]?.item.position).toBe(valid);
});

it("round-trips sizes through local storage and portable backups without creating a second filter", () => {
  const library = new SavedLibrary();
  const item = savedSearch(params("q=blade&per=24&show=convergence&page.eldenring=5"), ids);
  library.set("eldenring", item, true);
  const backup = exportBackup(new SavedLibrary());
  expect(JSON.parse(backup.text).records).toEqual([{ dataset: "eldenring", ...item }]);
  localStorage.clear();
  expect(confirmBackup(previewBackup(backup.text, library), library).added).toBe(1);
  const restored = new SavedLibrary();
  expect(restored.list("eldenring")).toEqual([item]);
  const duplicate = { ...item, dataset: "eldenring", position: "per=12" };
  expect(previewBackup(archive(duplicate), restored)).toMatchObject({ duplicates: 1, skipped: 0, additions: [] });
  expect(query(savedTarget(restored.list("eldenring")[0]!, "eldenring", ids).resume!).get("per")).toBe("24");
});

it("rejects ambiguous, unsupported, single-library and visual sizes in backups", () => {
  const invalid = [
    ...["", "6", "012", "24%20", "null", "12.0", "-1", "12&per=12", "24&%70er=12"].map(size =>
      ({ ...base, position: "per=" + size })),
    { ...base, id: base.id + "&per=12", position: "per=24" },
    { ...base, id: "#/search?type=weapon", position: "per=12" },
    { ...base, id: base.id + "&mode=visual&q=red", position: "per=24" },
  ];
  const legacy = { ...base, id: base.id + "&show=eldenring&page.eldenring=2" };
  const plan = previewBackup(archive(...invalid, legacy), new SavedLibrary());
  expect(plan).toMatchObject({ skipped: invalid.length, duplicates: 0 });
  expect(plan.additions[0]?.item).toMatchObject({ id: base.id, position: "show=eldenring&page.eldenring=2" });
});
