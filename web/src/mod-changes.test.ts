import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import { mountChanges, type ModChanges } from "./mod-changes";

const owner = "convergence";
const build = "mod-build";
const item: ModChanges["items"][number] = {
  entity_id: "er:weapon:33280000", entity_type: "weapon", name_zh: "丧失杖", status: "modified",
  kinds: ["modified", "requirement"], has_fields: true, labels: ["力气需求"],
  examples: [{ label: "力气需求", before: "6", after: "0" }],
};
const page: ModChanges = {
  dataset_id: owner, build_id: build, entity_type: "all", kind: "all", q: "",
  entity_types: ["weapon"], kinds: ["all", "modified", "requirement"],
  entity_type_counts: { all: 1, weapon: 1 }, kind_counts: { all: 1, modified: 1, requirement: 1 },
  total: 1, limit: 24, offset: 0, next_offset: null, items: [item],
};

let dispose: () => void;
function setup(query = "") {
  history.replaceState(null, "", "/ui/?dataset=" + owner + "#/mod-changes" + query);
  const modChanges = vi.fn<(request: URLSearchParams, signal: AbortSignal) => Promise<ModChanges>>();
  const pending: ((value: ModChanges) => void)[] = [];
  modChanges.mockImplementation(() => new Promise(resolve => pending.push(resolve)));
  const local = { datasetId: owner, modChanges };
  const api = { datasetId: owner, localReader: () => local } as unknown as ApiClient;
  const push = vi.fn((hash: string) => history.pushState({}, "", hash));
  dispose = mountChanges(document.body, api, build, new URLSearchParams(query), [owner], push);
  const input = document.querySelector("input")!;
  const type = document.querySelector("select")!;
  return { modChanges, pending, push, input, type };
}

afterEach(() => {
  dispose();
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/");
});

it("retains the controls, draft and focus while a newer lookup supersedes a category change", async () => {
  const { modChanges, pending, input, type, push } = setup();
  pending[0]!(page);
  await Promise.resolve();
  expect(type.disabled).toBe(false);
  expect(type.textContent).not.toContain(" · 1");
  expect(document.querySelector('[role="status"]')!.textContent).toBe("");
  type.focus();
  type.value = "weapon";
  type.dispatchEvent(new Event("change"));
  expect(document.activeElement).toBe(type);
  expect(document.querySelector(".mod-changes__row")!.closest("div")!.inert).toBe(true);
  input.focus();
  input.value = "  丧失　 杖  ";
  input.form!.requestSubmit();
  input.value = "另一把武器";
  expect(modChanges.mock.calls[1]![1].aborted).toBe(true);
  expect(modChanges.mock.calls[2]![0].get("q")).toBe("丧失 杖");
  expect(push).toHaveBeenCalledTimes(2);
  pending[2]!({ ...page, entity_type: "weapon", q: "丧失 杖" });
  pending[1]!({ ...page, build_id: "stale" });
  await Promise.resolve();
  expect(document.querySelector('[role="status"]')!.textContent).toBe("共 1 条");
  expect(type.querySelector("option[value=all]")?.textContent).toBe("全部类型 · 1");
  expect(document.activeElement).toBe(input);
  expect(input.value).toBe("另一把武器");
  expect(type.value).toBe("weapon");
  expect(document.querySelector(".mod-changes__row")!.closest("div")!.inert).toBe(false);
  expect(document.querySelector(".mod-changes__row")!.textContent).toContain("力气需求6→0");
  dispose();
  expect(modChanges.mock.calls[2]![1].aborted).toBe(true);
});

it("keeps the URL and an editable form on invalid data, retries and clears a failed deep link", async () => {
  const { modChanges, pending, input, type, push } = setup("?kind=requirement&entity_type=weapon");
  const filtered = { ...page, entity_type: "weapon", kind: "requirement" as const };
  pending[0]!({ ...filtered, build_id: "wrong" });
  await Promise.resolve();
  expect(document.querySelector(".mod-changes__row")).toBeNull();
  document.querySelector<HTMLButtonElement>(".mod-list > div > button")!.click();
  expect(document.activeElement).toBe(input);
  expect(push).not.toHaveBeenCalled();
  expect(modChanges.mock.calls[1]![0].get("kind")).toBe("requirement");
  document.querySelector<HTMLButtonElement>("header div button")!.click();
  expect(type.value).toBe("all");
  expect(modChanges.mock.calls[1]![1].aborted).toBe(true);
  expect(push).toHaveBeenCalledWith("#/mod-changes");
  pending[2]!(page);
  pending[1]!(filtered);
  await Promise.resolve();
  expect(document.querySelector<HTMLAnchorElement>(".mod-changes__row")!.hash).toMatch(/\?anchor=section-dataset-diff$/);
  expect(document.querySelector(".mod-list > div > button")).toBeNull();
  expect(document.querySelector('[role="status"]')!.textContent).toBe("");
  expect(type.textContent).not.toContain(" · 1");
});

it("retries with the edited keyword from page one while retaining the active change type", async () => {
  const { modChanges, pending, input, push } = setup("?kind=requirement&q=old&offset=24");
  pending[0]!({ ...page, build_id: "wrong" });
  await Promise.resolve();
  input.value = "  丧失　 杖 ";
  document.querySelector<HTMLButtonElement>(".mod-list > div > button")!.click();
  expect(document.activeElement).toBe(input);
  expect(push).toHaveBeenCalledTimes(1);
  const request = modChanges.mock.calls[1]![0];
  expect(request.get("q")).toBe("丧失 杖");
  expect(request.get("kind")).toBe("requirement");
  expect(request.has("offset")).toBe(false);
  pending[1]!({ ...page, kind: "requirement", q: "丧失 杖" });
  await Promise.resolve();
  expect(document.querySelector(".mod-changes__row")?.textContent).toContain("丧失杖");
});
