import { afterEach, expect, it, vi } from "vitest";
import { ApiClientError } from "../api/client";
import { setLocale } from "../i18n";
import { renderCatalogFilters, renderCatalogItem } from "./catalog";
import { createGroup, renderFailure } from "./multi-results";
import { renderSearchResult } from "./page";
import { playerText } from "./player-display";
import { parseSearchState } from "./state";

afterEach(() => setLocale("zh", false));

it("does not mistake a gameplay cost or version for a backend key", () => {
  for (const value of ["FP:340", "v1.17.1", "+25", "R1", "习得条件：击败首领"]) {
    expect(playerText(value)).toBe(value);
  }
  expect(playerText("来源：/home/player/project/build.tsv")).toBe("");
});

const internal = {
  label_zh: "骨灰编号", label_en: "Spirit ash ID", value_zh: "92876", value_en: "92876",
};
const version = {
  label_zh: "适用版本", label_en: "Version", value_zh: "v1.17.1", value_en: "v1.17.1",
};
const unitCost = {
  label_zh: "召唤消耗 FP", label_en: "Summon FP", value_zh: "340", value_en: "340",
};

it.each(["zh", "en"] as const)("shows the next gameplay fact, preserves versions and leaves technical labels out of %s cards", locale => {
  setLocale(locale, false);
  const facts = [
    internal, { ...internal, label_zh: "同版参数表", label_en: "Same-release parameters" },
    { ...unitCost, value_zh: "D:\\source\\local.tsv", value_en: "/home/user/local.tsv" }, unitCost,
  ];
  const row = renderCatalogItem({
    id: "er:spirit_ash:astral", name: "星", name_en: "Star", type: "spirit_ash", dlc: null,
    matched_name: "er:spirit_ash:astral", disambiguation_hint: "D:\\build\\source.csv",
    mod_item: { source_version: version, summary_zh: "", summary_en: "", matched_fact: internal, facts },
  }, undefined, undefined, "reforged-guide");
  expect(row.querySelector(".catalog-source-version")?.textContent).toBe("v1.17.1");
  expect(row.querySelector(".catalog-facts")?.textContent).toContain("340");
  expect(row.querySelector(".catalog-matched-fact")).toBeNull();
  const link = row.querySelector<HTMLAnchorElement>("a.result-link")!;
  expect(decodeURIComponent(link.href)).toContain("er:spirit_ash:astral");
  expect([row.textContent, link.title, link.getAttribute("aria-description")].join(" "))
    .not.toMatch(/92876|同版参数表|parameters|\.tsv|\.csv|er:|骨灰编号|\bID\b/);
});

it.each(["zh", "en"] as const)("keeps the matched upgrade and stats in %s without showing rank, automatic branches or backend keys", locale => {
  setLocale(locale, false);
  const row = renderSearchResult({
    entity_id: "er:weapon:42", article_entity_id: "er:weapon:12", group_id: "weapon_12",
    display_name: "er:weapon:42", article_name: "长剑", name_en: "Longsword",
    entity_type: "unlisted_kind", same_name_hint: "score=0.72", hit_channels: ["keyword_index"],
    matching_configurations: [{
      entity_name: "er:weapon:42", affinity: "standard", upgrade_level: 6, context: "pve",
      branches: [1, 2], scaling_grades: { strength: "S++", dexterity: "U", hidden_key: "Z" },
      values: { requirements: { strength: 12 }, internal_stat: 213, internal_block: { faith: 984 } },
    }],
  });
  expect(row.dataset.articleId).toBe("er:weapon:12");
  expect(row.querySelector("a.result-link")?.textContent).toBe(locale === "en" ? "Longsword" : "长剑");
  expect(row.textContent).toContain(locale === "en" ? "Strength Req 12" : "力量需求 12");
  expect(row.textContent).toContain("+6");
  expect(row.textContent).toContain("S++");
  expect(row.textContent).toContain(locale === "en" ? "Dexterity scaling U" : "灵巧补正 U");
  expect(row.textContent).not.toMatch(/er:|weapon_|0\.72|keyword_index|unlisted_kind|branch|分支|hidden_key|internal|213|984/i);
});

it("preserves selected options even if the original caption is no longer available", () => {
  const root = document.createElement("div");
  const state = parseSearchState(new URLSearchParams());
  state.entityTypes = ["item", "weapon"];
  state.catalogFilters = { subcategories: ["items.old_collection"], weapon_types: ["94231"] };
  renderCatalogFilters(root, {
    items: [], total: 0, offset: 0, limit: 1,
    facets: { regions: [{ value: "Limgrave", count: 2 }], acquisition_types: [{ value: "enemy_drop", count: 2 }] },
  }, state);
  expect(root.textContent).toContain("宁姆格福");
  expect(root.textContent).toContain("敌人或 NPC 掉落");
  expect(root.textContent).not.toMatch(/items\.old_collection|94231|enemy_drop/);
  for (const value of ["items.old_collection", "94231"]) {
    const input = root.querySelector<HTMLInputElement>('input[value="' + value + '"]')!;
    expect(input.checked).toBe(true);
    expect(input.disabled).toBe(false);
    expect(input.dataset.label).toBeTruthy();
    input.click();
    expect(input.checked).toBe(false);
  }
});

it("retains the previous group and allows retry without echoing technical errors", () => {
  const group = createGroup({ id: "eldenring", label: "原版", available: true }, vi.fn(), vi.fn());
  group.body.append(document.createElement("ul"));
  const retry = vi.fn(), restart = vi.fn();
  const message = "HTTP 500 · /v1/query · D:\\private\\build.db";
  renderFailure(group, new ApiClientError(message, "http", 500), retry, restart);
  expect(group.section.textContent).toContain("保留上一页");
  expect(group.section.textContent).not.toMatch(/500|private|v1\/query/);
  group.notice.querySelector("button")!.click();
  expect(retry).toHaveBeenCalledOnce();
  renderFailure(group, new ApiClientError(message, "http", 400, "invalid_cursor"), retry, restart);
  expect(group.notice.textContent).toContain("返回第一页");
  group.notice.querySelector("button")!.click();
  expect(restart).toHaveBeenCalledOnce();
  expect(retry).toHaveBeenCalledOnce();
});
