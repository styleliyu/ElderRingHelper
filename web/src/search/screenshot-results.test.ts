import { expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import type { TopicCollections } from "../api/wiki-topics";
import { mountScreenshotRecipes } from "./screenshot-recipes";
import { entryLink, readFailure, type Picked } from "./screenshot-results";
import { mountScreenshotTopics } from "./screenshot-topics";

const owner = "eldenring", build = "edition-A";
const picks: Picked[] = ["蘑菇", "火星蝶", "根脂"].map((name, index) => ({
  crop: "选区 " + (index + 1),
  target: { owner, build, name, type: "material", id: "er:goods:" + (index + 1) },
}));

function gallery() {
  const fault = { status: 200, build };
  const fetcher = vi.fn<typeof fetch>(async url => {
    const path = decodeURIComponent(new URL(String(url), location.origin).pathname);
    if (path === "/v1/datasets") return Response.json({ default: owner, datasets: [{
      id: owner, available: true, api_prefix: "",
      capabilities: { entry_links: true, wiki_topics: true, catalog: true, detail: true },
    }] });
    if (path === "/v1/diagnostics") return Response.json({
      profile: "local-full", status: "ready", capabilities: { detail: true },
      detail: { status: "ready", build_id: fault.build, crafting_ready: true, recipes: 3, recipe_ingredients: 6 },
    }, { status: fault.status });
    const item = picks.find(pick => path.includes(pick.target.id))!.target;
    if (path.endsWith("/detail")) return Response.json({
      schema_version: "entry-detail-v1", profile: "local-full", status: "found", build_id: build, data_version: "1",
      entry: { entity_id: item.id, entity_type: item.type, name_zh: item.name, availability: "available" },
      links: { crafting: true },
    });
    if (path.endsWith("/crafting")) return Response.json({
      schema_version: "crafting-links-v1", profile: "local-full", build_id: build, entity_id: item.id,
      direction: "outputs", status: "empty", relationship_state: "empty", links: [],
      total_links: 0, is_truncated: false, next_cursor: null,
    });
    throw new Error(path);
  });
  return { api: new ApiClient({ fetcher }), fault, fetcher };
}

it("retries a temporary topic failure, labels a shared chapter once and invalidates links after a new crop", async () => {
  const { api } = gallery();
  const chapter = { label: "火焰道具", label_en: "Fire", blurb: "", blurb_en: "", entries: picks.map(pick => pick.target.id) };
  const collection = { title: "制作", title_en: "Crafting", slug: "craft", lead: "", lead_en: "", target: 3 };
  const data: TopicCollections = { dataset_id: owner, build_id: build, items: [
    { ...collection, chapters: [chapter] },
    { ...collection, slug: "separate", chapters: picks.map(({ crop, target }) => ({
      ...chapter, entries: [target.id], label: "章节" + crop,
    })) },
  ] };
  const directory = vi.spyOn(api, "wikiDirectory")
    .mockRejectedValueOnce(new ApiClientError("", "http", 503))
    .mockResolvedValue({ ...data, names: {} });
  const view = mountScreenshotTopics(document.body, () => api);
  view.sync(picks, () => true);
  const area = document.querySelector("details")!;
  await vi.waitFor(() => expect(area.hidden).toBe(false));
  expect(directory).not.toHaveBeenCalled();
  area.open = true;
  const status = area.querySelector<HTMLElement>('[role="status"]')!;
  await vi.waitFor(() => expect(status.textContent).toContain("重试"));
  const retry = status.querySelector("button")!;
  retry.click();
  retry.click();
  expect(document.activeElement).toBe(status);
  await vi.waitFor(() => expect(area.querySelectorAll("a")).toHaveLength(6));
  expect(directory).toHaveBeenCalledTimes(2);
  const items = area.querySelectorAll("li");
  expect(items[0]!.textContent!.match(/火焰道具/g)).toHaveLength(1);
  expect([...items[1]!.querySelectorAll("a")].map(link => link.lastElementChild!.textContent))
    .toEqual(picks.map(({ crop }) => crop + " · 章节" + crop));
  const link = items[0]!.querySelector("a")!;
  expect(link.target).toBe("_blank");
  expect(link.title).toBe("在新标签页打开");
  expect(document.activeElement).toBe(link);
  expect(status.textContent).toBe("");
  expect(link.rel).toBe("noopener noreferrer");
  expect(decodeURIComponent(link.href)).toContain("pick=er:goods:1");
  expect(link.dispatchEvent(new MouseEvent("auxclick", { cancelable: true, button: 1 }))).toBe(true);
  view.sync(picks.slice(0, 1), () => true);
  expect(area.hidden).toBe(true);
  expect(link.dispatchEvent(new MouseEvent("auxclick", { cancelable: true, button: 1 }))).toBe(false);
  expect(link.dispatchEvent(new MouseEvent("click", { cancelable: true, ctrlKey: true }))).toBe(false);
});

it.each([true, false])("keeps picks still through touch release while the topic check finishes (unpick=%s)", async unpick => {
  const { api } = gallery();
  const dialog = document.createElement("dialog");
  const host = document.createElement("div");
  const control = document.createElement("button");
  dialog.append(host, control);
  document.body.append(dialog);
  const view = mountScreenshotTopics(host, () => api);
  const area = host.querySelector("details")!;
  const current = vi.fn(() => true);
  view.sync(picks, current);
  const touch = (type: string) => control.dispatchEvent(new PointerEvent(type, {
    bubbles: true, isPrimary: true, pointerId: 1, pointerType: "touch",
  }));
  touch("pointerdown");
  await vi.waitFor(() => expect(current).toHaveBeenCalled());
  expect(area.hidden).toBe(true);
  touch("pointerup");
  expect(area.hidden).toBe(true);
  if (unpick) control.onclick = () => view.sync(picks.slice(0, 1), current);
  control.click();
  expect(area.hidden).toBe(unpick);
  view.clear();
});

it("requires a complete recipe read before showing no match, including after a retry", async () => {
  const { api, fault, fetcher } = gallery();
  const view = mountScreenshotRecipes(document.body, {
    recipeClient: () => api, canPair: () => true, clear: vi.fn(),
  });
  view.sync([...picks.slice(0, 2), picks[0]!], () => true);
  expect(document.querySelector("details")).toBeNull();
  view.sync(picks, () => true);
  expect(fetcher).not.toHaveBeenCalled();
  fault.status = 503;
  const panel = document.querySelector("details")!;
  const status = panel.querySelector('[role="status"]')!;
  panel.open = true;
  await vi.waitFor(() => expect(status.textContent).toContain("重试"));
  expect(status.textContent).not.toContain("没有同时用到");
  fault.status = 200;
  status.querySelector("button")!.click();
  await vi.waitFor(() => expect(status.textContent).toContain("没有同时用到"));
  expect(fetcher.mock.calls.filter(([url]) => String(url).includes("/crafting?"))).toHaveLength(3);
  panel.open = false;
  await vi.waitFor(() => expect(status.textContent).toBe(""));
  fault.build = "different-edition";
  panel.open = true;
  await vi.waitFor(() => expect(status.textContent).toContain("无法核实"));
  expect(status.querySelector("button")).toBeNull();
  view.clear();
});

it("prevents stale, altered and out-of-library entry links and retries only temporary failures", () => {
  let valid = true;
  const link = entryLink("#/entry/1", "物品", () => valid);
  const status = document.createElement("div");
  document.body.append(link, status);
  const follows = () => link.dispatchEvent(new MouseEvent("auxclick", { cancelable: true, button: 1 }));
  link.href = "#/entry/2";
  expect(follows()).toBe(false);
  link.href = "#/entry/1";
  expect(follows()).toBe(true);
  valid = false;
  expect(follows()).toBe(false);
  const reload = vi.fn();
  for (const code of [408, 429, 502]) {
    readFailure(status, new ApiClientError("", "http", code), reload, "无法核实");
    expect(status.querySelector("button")).not.toBeNull();
  }
  const stale = status.querySelector("button")!;
  readFailure(status, new ApiClientError("", "http", 404), reload, "无法核实");
  stale.click();
  expect(reload).not.toHaveBeenCalled();
  expect(status.textContent).toBe("无法核实");
  expect(status.querySelector("button")).toBeNull();
});
