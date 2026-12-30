import { afterEach, expect, it, vi } from "vitest";
import { ApiClientError } from "./api/client";
import { elementalWeaponsPanel, type ElementalWeaponsOptions } from "./elemental-weapons";

const response = (level: number, count = 1) => ({
  dataset_id: "eldenring", game_version: "1.17.1", build_id: "test", field: "magic", level,
  items: Array.from({ length: count }, (_, i) => ({
    entity_id: "er:weapon:" + (i + 1), name_zh: "短剑" + (i + 1), attack: 200 - i, affinity: "standard",
    upgrade_level: level, requirements: { strength: 8, dexterity: 8, intelligence: 0, faith: 0, arcane: 0 },
  })),
});

function panel(elementalWeapons: ElementalWeaponsOptions["api"]["elementalWeapons"], search = false) {
  const controller = new AbortController();
  const root = elementalWeaponsPanel({
    api: { datasetId: "eldenring", elementalWeapons }, signal: controller.signal,
    build: "test", version: "1.17.1", field: "magic",
    search: search ? { rules: [], manualTypes: [], fixedLevel: false } : undefined,
  })!;
  document.body.append(root);
  const selects = root.querySelectorAll("select");
  return {
    root, controller, tier: selects[1]!, scope: selects[0]!, search: root.querySelector<HTMLInputElement>("input[type=search]")!,
    summary: root.querySelector("summary"), links: () => [...root.querySelectorAll<HTMLAnchorElement>("li a")],
  };
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  history.replaceState(null, "", "/");
  document.body.replaceChildren();
});

it("allows a direct retry in an open resistance record and retains the chosen upgrade", async () => {
  const request = vi.fn().mockRejectedValueOnce(new Error()).mockResolvedValueOnce(response(7));
  const { root, summary, tier, links } = panel(request);
  tier.value = "7";
  summary!.click();
  const retry = root.querySelector<HTMLButtonElement>(".elemental-weapons__pages button:last-child")!;
  await vi.waitFor(() => expect(retry.hidden).toBe(false));
  expect(root.textContent).toContain("暂时无法读取");
  retry.click();
  expect(document.activeElement).toBe(summary);
  await vi.waitFor(() => expect(links()).toHaveLength(1));
  expect(request).toHaveBeenLastCalledWith("magic", expect.anything(), 7);
  expect(retry.hidden).toBe(true);
  expect(links()[0]!.href).toContain("upgrade=7");
});

it("explains a restricted read without offering the same forbidden request again", async () => {
  const { root } = panel(vi.fn().mockRejectedValue(new ApiClientError("当前无法访问", "http", 403)), true);
  await root.load();
  expect(root.querySelector("[role=status]")?.textContent).toBe("当前无法访问");
  expect(root.querySelector(".elemental-weapons__pages button:not([hidden])")).toBeNull();
});

it("keeps the pending filters editable and applies a Chinese name only on composition end", async () => {
  let finish!: (result: unknown) => void;
  const request = vi.fn().mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockRejectedValueOnce(new Error()).mockResolvedValueOnce(response(5, 3));
  const { root, tier, scope, search, links } = panel(request, true);
  vi.spyOn(root, "offsetHeight", "get").mockReturnValue(720);
  const loaded = root.load();
  expect(root.style.minHeight).toBe("720px");
  expect(search.disabled || scope.disabled).toBe(false);
  search.value = "短剑2";
  search.dispatchEvent(new Event("input"));
  scope.value = "standard";
  scope.dispatchEvent(new Event("change"));
  finish(response(0, 3));
  await loaded;
  expect(root.style.minHeight).toBe("");
  expect(links().map(link => link.id)).toEqual(["elemental-2-0-standard"]);
  search.dispatchEvent(new Event("compositionstart"));
  search.value = "duan";
  search.dispatchEvent(new Event("input"));
  expect(links()).toHaveLength(1);
  search.value = "短剑3";
  search.dispatchEvent(new Event("compositionend"));
  expect(links().map(link => link.id)).toEqual(["elemental-3-0-standard"]);
  tier.value = "5";
  tier.dispatchEvent(new Event("change"));
  expect(links()).toHaveLength(0);
  const retry = root.querySelector<HTMLButtonElement>(".elemental-weapons__pages button:last-child")!;
  await vi.waitFor(() => expect(retry.hidden).toBe(false));
  expect(root.style.minHeight).toBe("");
  retry.click();
  expect(document.activeElement).toBe(root.querySelector("h2"));
  await vi.waitFor(() => expect(links().map(link => link.id)).toEqual(["elemental-3-5-standard"]));
  expect(scope.value).toBe("standard");
});

it("discards late tiers, keeps empty filters usable, and aborts pending requests on navigation", async () => {
  let finish!: (value: unknown) => void;
  const pending = new Promise(resolve => { finish = resolve; });
  const request = vi.fn().mockReturnValueOnce(pending).mockResolvedValueOnce(response(5, 7)).mockReturnValue(pending);
  const { root, summary, tier, links, search, controller } = panel(request);
  summary!.click();
  await vi.waitFor(() => expect(request).toHaveBeenCalledTimes(1));
  tier.value = "5";
  tier.dispatchEvent(new Event("change"));
  await vi.waitFor(() => expect(links()).toHaveLength(6));
  expect(request.mock.calls[0]![1].aborted).toBe(true);
  finish(response(0));
  await pending;
  expect(links().every(link => link.href.includes("upgrade=5"))).toBe(true);
  const next = root.querySelector<HTMLButtonElement>(".elemental-weapons__pages button:nth-of-type(2)")!;
  next.focus();
  next.click();
  expect(links()).toHaveLength(1);
  expect(document.activeElement).toBe(links()[0]);
  search.value = "不存在";
  search.dispatchEvent(new Event("input"));
  expect(links()).toHaveLength(0);
  expect(root.textContent).toContain("没有符合筛选条件");
  search.value = "";
  search.dispatchEvent(new Event("input"));
  expect(links()).toHaveLength(6);
  tier.value = "6";
  tier.dispatchEvent(new Event("change"));
  await vi.waitFor(() => expect(request).toHaveBeenCalledTimes(3));
  controller.abort();
  expect(request.mock.calls[2]![1].aborted).toBe(true);
  expect(links()).toHaveLength(0);
});

it("drops superseded tiers immediately and reads only the last choice while stepping through levels", async () => {
  vi.useFakeTimers();
  const request = vi.fn().mockResolvedValueOnce(response(0)).mockResolvedValueOnce(response(10));
  const { root, tier, links, controller } = panel(request, true);
  await root.load();
  const list = root.querySelector("ul")!;
  expect(links()).toHaveLength(1);
  for (const value of ["max", "5", "10"]) {
    tier.value = value;
    tier.dispatchEvent(new Event("change"));
    expect(links()).toHaveLength(0);
    expect(list.getAttribute("aria-busy")).toBe("true");
    await vi.advanceTimersByTimeAsync(50);
  }
  expect(request).toHaveBeenCalledTimes(1);
  await vi.runAllTimersAsync();
  expect(request).toHaveBeenCalledTimes(2);
  expect(request).toHaveBeenLastCalledWith("magic", expect.anything(), 10);
  expect(list.getAttribute("aria-busy")).toBe("false");
  expect(links()[0]!.href).toContain("upgrade=10");
  tier.value = "7";
  tier.dispatchEvent(new Event("change"));
  controller.abort();
  await vi.runAllTimersAsync();
  expect(request).toHaveBeenCalledTimes(2);
  expect(links()).toHaveLength(0);
});

it.each([true, false])("restores filters and the right page for a workshop return (search=%s)", async search => {
  history.replaceState(null, "", search ? "/ui/#/search?q=魔力属性的武器" : "/ui/?datasets=eldenring,other#/boss-resistances?field=magic");
  const request = vi.fn(async (_field, _signal, tier) => response(Number(tier), 8));
  const first = panel(request, search);
  first.tier.value = "5";
  first.scope.value = "standard";
  first.search.value = "短剑";
  if (search) await first.root.load();
  else first.summary!.click();
  await vi.waitFor(() => expect(first.links()).toHaveLength(6));
  first.root.querySelector<HTMLButtonElement>(".elemental-weapons__pages button:nth-of-type(2)")!.click();
  const target = first.links()[1]!;
  expect(new URL(target.href).searchParams.get("datasets")).toBe(search ? null : "eldenring,other");
  first.root.addEventListener("click", event => event.preventDefault(), { once: true });
  target.click();
  if (!search) {
    const spot = { source: location.href, href: target.href, build: "test", top: 200, section: "forms" };
    history.replaceState({ ...history.state, bossPosition: spot }, "");
  }
  first.controller.abort();
  first.root.remove();
  const scroll = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
  const next = panel(request, search);
  if (search) await next.root.load(target.id);
  await vi.waitFor(() => expect(next.links()).toHaveLength(2));
  expect(next.tier.value).toBe("5");
  expect(next.scope.value).toBe("standard");
  expect(next.search.value).toBe("短剑");
  expect(next.links()[1]!.href).toBe(target.href);
  if (!search) {
    expect(document.activeElement).toBe(next.links()[1]);
    expect(scroll).toHaveBeenCalledWith({ top: -200, behavior: "instant" });
  }
  expect(history.state?.elementalPick).toBeFalsy();
});

it("does not reopen a previous build, filter or destination", () => {
  const request = vi.fn();
  const saved = { source: location.href, href: "/ui/#/entry/er:weapon:1", field: "magic", build: "test" };
  for (const changed of [{ field: "holy" }, { source: "/ui/#/search" }, { build: "old" }, { href: "/ui/#/entry/er:weapon:2" }]) {
    history.replaceState({ bossPosition: { ...saved, section: "forms" }, elementalPick: { ...saved, ...changed } }, "");
    const { root, controller } = panel(request);
    expect(root.hasAttribute("open")).toBe(false);
    controller.abort();
    root.remove();
  }
  expect(request).not.toHaveBeenCalled();
});
