import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import type { DatasetChoice } from "./api/types";
import { mountModReplacementIndex } from "./mod-replacement-index";
import type { ReplacementPage } from "./mod-replacement-intent";

const owner = "onimusha-guide";
const books: DatasetChoice[] = ["eldenring", owner].map(id => ({
  id, label: id, available: true, scope: id === owner ? "excerpt" : "snapshot",
  capabilities: { catalog: true, detail: true, mod_replacements: true },
  release: { dataset: id, game: "eldenring", release: "1" },
}));
const page: ReplacementPage = {
  dataset_id: owner, build_id: owner, base_build_id: "eldenring", base_version: "1", version: "1",
  total: 1, limit: 20, offset: 0, counts: { weapon: 1 }, items: [{
    original: { entity_id: "er:weapon:9060000", entity_type: "weapon", name_zh: "名刀月隐", name_en: "Moonveil", is_dlc: false },
    mod: { entity_id: "er:weapon:onimusha-guide-buraitou", entity_type: "weapon", name_zh: "舞雷刀", name_en: "Buraitou", is_dlc: null },
  }],
};

let dispose: () => void;
function setup(query = "") {
  history.replaceState(null, "", "/ui/?dataset=" + owner + "#/mod-replacements" + query);
  const modReplacements = vi.fn<(params: URLSearchParams, signal: AbortSignal) => Promise<ReplacementPage>>();
  modReplacements.mockResolvedValue(page);
  const forDataset = (datasetId: string) => ({
    datasetId, modReplacements,
    diagnostics: async () => ({ status: "ready", profile: "local-full", detail: { status: "ready", build_id: datasetId } }),
  });
  const api = { datasetId: owner, localReader: () => ({ forDataset }) } as unknown as ApiClient;
  const navigate = vi.fn<(params: URLSearchParams, record?: boolean) => void>();
  dispose = mountModReplacementIndex(document.body, api, books, [owner], new URLSearchParams(query), navigate);
  return { modReplacements, navigate, input: document.querySelector("input")! };
}
afterEach(() => {
  dispose();
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/");
});

it("only displays counts after narrowing the replacements and clears them together with the search", async () => {
  const { input } = setup();
  const status = document.querySelector('[role="status"]')!;
  const weapon = () => document.querySelector("option[value=weapon]")!.textContent;
  await vi.waitFor(() => expect(status.textContent).toBe(""));
  expect(weapon()).toBe("武器");
  input.value = "月";
  input.form!.requestSubmit();
  await vi.waitFor(() => expect(status.textContent).toBe("共 1 对"));
  expect(weapon()).toBe("武器 · 1");
  expect(document.querySelector("option[value=shield]")?.textContent).toBe("盾牌");
  document.querySelector<HTMLButtonElement>("header button")!.click();
  await vi.waitFor(() => expect(status.textContent).toBe(""));
  expect(weapon()).toBe("武器");
  expect(document.querySelectorAll("tbody a")).toHaveLength(3);
});

it("records explicit searches and reset, without adding history for a retry or page normalization", async () => {
  const { modReplacements, navigate, input } = setup("?page=3");
  await vi.waitFor(() => expect(document.querySelector(".mod-list > div > button")).not.toBeNull());
  modReplacements.mockResolvedValueOnce({ ...page, offset: 40, items: [] });
  document.querySelector<HTMLButtonElement>(".mod-list > div > button")!.click();
  expect(document.activeElement).toBe(input);
  await vi.waitFor(() => expect(document.querySelectorAll("tbody a")).toHaveLength(3));
  expect(navigate.mock.calls.map(([params, record]) => [params.toString(), record])).toEqual([
    ["page=3", false], ["page=3", false], ["", false],
  ]);
  input.value = "月";
  input.dispatchEvent(new Event("input"));
  expect(navigate).toHaveBeenCalledTimes(3);
  input.form!.requestSubmit();
  input.value = "";
  input.dispatchEvent(new Event("input"));
  expect(navigate.mock.calls.slice(-2).map(([params, record]) => [params.get("q"), record])).toEqual([
    ["月", true], [null, true],
  ]);
  expect(modReplacements.mock.calls.at(-2)![1].aborted).toBe(true);
  await vi.waitFor(() => expect(document.querySelector("table")!.parentElement!.inert).toBe(false));
});

it("submits the current replacement name instead of retrying an obsolete page", async () => {
  const { modReplacements, navigate, input } = setup("?q=old&page=3");
  await vi.waitFor(() => expect(document.querySelector(".mod-list > div > button")).not.toBeNull());
  input.value = " 舞雷刀 ";
  document.querySelector<HTMLButtonElement>(".mod-list > div > button")!.click();
  expect(document.activeElement).toBe(input);
  await vi.waitFor(() => expect(document.querySelectorAll("tbody a")).toHaveLength(3));
  const [params, record] = navigate.mock.calls.at(-1)!;
  expect(Object.fromEntries(params)).toEqual({ q: "舞雷刀" });
  expect(record).toBe(true);
  const request = modReplacements.mock.calls[1]![0];
  expect(request.get("q")).toBe("舞雷刀");
  expect(request.get("offset")).toBe("0");
});
