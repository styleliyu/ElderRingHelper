import { describe, expect, it } from "vitest";

import { createSearchForm, stateFromForm } from "./filters";
import { renderCatalogItem } from "./catalog";
import { parseSearchState, serializeSearchState } from "./state";

describe("v0.2.4 search filters, class category, and Mod diff controls", () => {
  it("parses and serializes class entity type and mod_diff=changed in URL state", () => {
    const parsed = parseSearchState(new URLSearchParams("type=class&category=classes&mod_diff=changed"));
    expect(parsed.entityTypes).toEqual(["class"]);
    expect(parsed.category).toBe("classes");
    expect(parsed.catalogFilters?.mod_diff).toBe("changed");

    const serialized = serializeSearchState(parsed);
    expect(serialized.getAll("type")).toEqual(["class"]);
    expect(serialized.get("category")).toBe("classes");
    expect(serialized.get("mod_diff")).toBe("changed");
  });

  it("shows '只看 Mod 新增／改动' only on Convergence and syncs form state", () => {
    const baseState = parseSearchState(new URLSearchParams());
    const vanillaForm = createSearchForm(baseState, "eldenring");
    expect(vanillaForm.querySelector('[name="mod_diff_changed"]')).toBeNull();
    expect(vanillaForm.querySelector('[name="category"][value="classes"]')).not.toBeNull();

    const modForm = createSearchForm(
      parseSearchState(new URLSearchParams("mod_diff=changed")),
      "convergence",
    );
    const checkbox = modForm.querySelector<HTMLInputElement>('[name="mod_diff_changed"]');
    expect(checkbox).not.toBeNull();
    expect(checkbox!.checked).toBe(true);
    expect(stateFromForm(modForm).catalogFilters?.mod_diff).toBe("changed");
    expect(modForm.querySelector(".selected-filters")?.textContent).toContain("只看 Mod 新增／改动");

    checkbox!.checked = false;
    checkbox!.dispatchEvent(new Event("change", { bubbles: true }));
    expect(stateFromForm(modForm).catalogFilters?.mod_diff).toBeUndefined();
  });

  it("renders lightweight Mod diff status badges on catalog items", () => {
    const added = renderCatalogItem({
      id: "er:weapon:9990000",
      name: "法魂新剑",
      type: "weapon",
      dlc: null,
      mod_diff: "added",
    });
    expect(added.querySelector(".mod-diff-badge--added")?.textContent).toBe("Mod 新增");

    const modified = renderCatalogItem({
      id: "er:weapon:3180000",
      name: "大剑",
      type: "weapon",
      dlc: null,
      mod_diff: "modified",
    });
    expect(modified.querySelector(".mod-diff-badge--modified")?.textContent).toBe("Mod 改动");
  });
});
