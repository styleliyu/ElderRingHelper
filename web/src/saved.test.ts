import { afterEach, expect, it } from "vitest";
import { SavedLibrary, renderSavedPage, savedSearch, savedToggle } from "./saved";

afterEach(() => window.localStorage.clear());

it("restores saved entries and search filters for their own dataset", () => {
  const library = new SavedLibrary();
  const entry = { kind: "entry", id: "er:weapon:123", label: "短剑" } as const;
  const search = savedSearch(new URLSearchParams("type=weapon&offset=60&q=%E5%89%91"));
  const control = savedToggle(library, "convergence", () => entry);
  control.querySelector("button")?.click();
  expect(control.querySelector("button")?.getAttribute("aria-pressed")).toBe("true");
  library.set("convergence", search, true);
  expect(search.id).not.toMatch(/offset|page/);
  const restored = new SavedLibrary();
  expect(restored.list("eldenring")).toEqual([]);
  const page = document.createElement("div");
  renderSavedPage(page, restored, "convergence");
  expect([...page.querySelectorAll("a")].map(link => link.getAttribute("href"))).toEqual(["#/entry/er%3Aweapon%3A123", search.id]);
  page.querySelector<HTMLButtonElement>('button[aria-label="移除：短剑"]')?.click();
  expect(new SavedLibrary().list("convergence")).toEqual([search]);
});
