import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DetailSection } from "../api/types";
import { setLocale } from "../i18n";
import { mountEntryDetailPage } from "./page";
import { renderDetailSection } from "./registry";

afterEach(() => setLocale("zh", false));

async function renderDiff(
  status: string, coverage: string | undefined, datasetId = "sample", diffItems: unknown[] = [],
): Promise<HTMLElement> {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
  detail.sections = [{
    kind: "dataset_diff", availability: "partial", context: { context: "shared" }, source_refs: [],
    data: {
      status, coverage_kind: coverage, dataset_id: datasetId, diff_items: diffItems,
      coverage_note: "raw internal note", compared_dimensions: ["hidden field"],
    },
  }];
  const api = new ApiClient({ mode: "fixture", datasetId });
  vi.spyOn(api, "entryDetail").mockResolvedValue(detail);
  const root = document.createElement("main");
  const dispose = mountEntryDetailPage(root, {
    api, entityId: detail.entry.entity_id, query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => "",
  });
  try {
    await vi.waitFor(() => expect(root.querySelector(".entry-heading")).not.toBeNull());
    return root;
  } finally { dispose(); }
}

describe("player-facing change coverage", () => {
  it.each([
    ["modified", "description", "词条说明", "description"],
    ["modified", "description_and_parameters", "说明和参数", "description and parameters"],
    ["modified", "parameters", "参数", "parameters"],
    ["modified", "mechanic", "机制规则", "mechanic"],
    ["partial", "text_checked", "只对照了文本", "only the text"],
  ])("explains %s / %s near the badge without rendering an empty table", async (status, kind, zh, en) => {
    for (const locale of ["zh", "en"] as const) {
      setLocale(locale, false);
      const root = await renderDiff(status, kind);
      expect(root.querySelector(".detail-tag--mod-diff")).not.toBeNull();
      const note = root.querySelector(".entry-badges .dataset-diff-coverage")?.textContent?.toLowerCase();
      expect(note).toContain(locale === "zh" ? zh : en);
      expect(root.querySelector('[data-section-kind="dataset_diff"]')).toBeNull();
      expect(root.textContent).not.toMatch(/raw internal note|hidden field/);
    }
  });

  it.each([
    ["modified", undefined], ["modified", "raw internal note"], ["partial", "parameters"],
    ["unchanged", "parameters"], ["modified", "text_checked"],
  ] as const)("does not infer a note for status %s and coverage %s", async (status, kind) => {
    const root = await renderDiff(status, kind);
    expect(root.querySelector(".dataset-diff-coverage")).toBeNull();
    expect(root.textContent).not.toContain("raw internal note");
  });

  it("keeps the base game clean and preserves the field table when comparable values exist", async () => {
    const base = await renderDiff("modified", "description", "eldenring");
    expect(base.querySelector(".dataset-diff-coverage,.detail-tag--mod-diff")).toBeNull();
    const changed = await renderDiff("modified", "parameters", "sample", [
      { field: "properStrength", vanilla_value: 12, mod_value: 13 },
    ]);
    expect(changed.querySelector(".dataset-diff-coverage")).toBeNull();
    expect(changed.querySelector(".dataset-diff-table")?.textContent).toContain("力气需求");
  });
});

it.each(["zh", "en"] as const)("keeps exceptions under their own rule with a localized label in %s", locale => {
  setLocale(locale, false);
  const entry = fixtureEntryDetail("er:weapon:dark-moon-greatsword")!.entry;
  const section: DetailSection = {
    kind: "mechanic", availability: "available", source_refs: [], context: { context: "shared" },
    data: { rules: [
      { title: "First", exceptions: ["  原文保留  ", " ", {}, null, 17, "<img src=x>"] },
      { title: "Second", exceptions: ["", "  "] },
      { title: "Third" },
    ] },
  };
  const root = renderDetailSection(section, entry, [section], "sample");
  const rows = root.querySelectorAll(".mechanic-rule-item");
  expect(rows[0]?.textContent).toContain(locale === "zh" ? "例外" : "Exceptions");
  expect([...rows[0]!.querySelectorAll(".mechanic-rule-exceptions li")].map(el => el.textContent))
    .toEqual(["原文保留", "<img src=x>"]);
  expect(root.querySelector("img")).toBeNull();
  expect(rows[1]?.textContent).toBe("Second");
  expect(rows[2]?.textContent).toBe("Third");
});
