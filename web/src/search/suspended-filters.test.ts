import { describe, expect, it, vi } from "vitest";
import { changeSearchScope } from "../atlas-navigation";
import { activeSuspension, restoreFilters, suspendFilters, suspensionNotice } from "./suspended-filters";

const ids = ["eldenring", "custom-guide", "convergence"];
const target = { id: "custom-guide", label: "Guide", available: true, scope: "excerpt" } as const;
const query = new URLSearchParams("q=ice&scope=dlc&mod_diff=changed&illustrated=1&page.eldenring=6&show=convergence");
const single = changeSearchScope(query, [target.id], target, false);
const filters = suspendFilters(query, ids, target.id, single.hash)!;

describe("filters temporarily unavailable in a single library", () => {
  it("offers only unsupported filters for the original set, with no old page or group", () => {
    expect(single.hash).toBe("#/search?q=ice&illustrated=1");
    const current = new URLSearchParams("illustrated=1&q=ice&cursor=x");
    const stored = activeSuspension(filters, target.id, "#/search?" + current);
    expect(stored).toBeDefined();
    const reordered = [...ids].reverse();
    const restored = restoreFilters(current, reordered, stored);
    const result = changeSearchScope(restored, reordered, undefined, false);
    expect(result.hash).toBe("#/search?illustrated=1&q=ice&scope=dlc&mod_diff=changed");
    expect(current.has("scope")).toBe(false);
    expect(restoreFilters(current, ["eldenring", target.id], stored)).toBe(current);
    expect(restoreFilters(current, [...ids, "other"], stored)).toBe(current);
  });

  it("does not recall after changing a search or selecting another owner", () => {
    expect(activeSuspension(filters, target.id, "#/search?q=fire&illustrated=1")).toBeUndefined();
    expect(activeSuspension(filters, target.id, "#/search?q=ice")).toBeUndefined();
    expect(activeSuspension(filters, "other-guide", single.hash)).toBeUndefined();
    expect(activeSuspension(filters, target.id, "#/saved")).toBeUndefined();
    expect(suspendFilters(query, ids, "other-guide", single.hash)).toBeUndefined();
    expect(suspendFilters(new URLSearchParams("q=ice"), ids, target.id, "#/search?q=ice")).toBeUndefined();
    const manual = new URLSearchParams("q=ice&illustrated=1&scope=base");
    expect(restoreFilters(manual, ids, filters)).toBe(manual);
  });

  it("keeps repeated numeric filters together and rejects other state entries", () => {
    const params = new URLSearchParams();
    for (const value of [4, 9]) {
      params.append("numeric", JSON.stringify({ field: "weight", operator: value === 4 ? "gt" : "lt", value }));
    }
    const record = suspendFilters(params, ids, target.id, "#/search");
    expect(restoreFilters(new URLSearchParams(), ids, record).getAll("numeric")).toHaveLength(2);
    for (const invalid of [null, {}, 1, { ...filters, libraries: [target.id, target.id] },
      { ...filters, removed: "q=new" }, { ...filters, removed: "cursor=stale" }]) {
      expect(activeSuspension(invalid, target.id, single.hash)).toBeUndefined();
    }
  });

  it("allows discarding and returning without submitting a form", () => {
    const resume = vi.fn();
    const discard = vi.fn();
    const notice = suspensionNotice(filters, resume, discard);
    const buttons = notice.querySelectorAll("button");
    expect([...buttons].every(button => button.type === "button")).toBe(true);
    expect(notice.textContent).toContain("DLC");
    buttons[0]!.click();
    expect(resume).toHaveBeenCalledWith(ids);
    buttons[1]!.click();
    expect(discard).toHaveBeenCalledOnce();
  });
});
