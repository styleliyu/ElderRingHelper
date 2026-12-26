import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "./i18n";
import { resolveRoute } from "./router";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";
import { routeDocument } from "./saved-route-data";
import type { RouteApi } from "./saved-routes";

const entry = { kind: "entry" as const, id: "er:weapon:9060000", label: "名刀月隐", entryType: "weapon" };
const target = (owner: string) => ({ owner, id: entry.id, title: entry.label, completed: owner === "eldenring", available: true });
const choices = (ids: string[]) => ids.map(id => ({ id, available: true, label: id, version: "1.16.1" }));
const detail = {
  schema_version: "entry-detail-v1", status: "found", profile: "local-full", entry: { entity_id: entry.id }, sections: [],
};
const reach = {
  kind: "acquisition", availability: "available",
  source_refs: [{ source_id: "private", url: "https://wiki.example.org/path", revision: "2.1" }],
  data: { records: [{ acquisition_type: "boss_reward", region: "Caelid", region_zh: "盖利德",
    location: "Gael Tunnel", location_zh: "盖尔坑道", requirements: [{ summary_zh: "击败熔岩土龙", summary_en: "Defeat the Magma Wyrm" }] }] },
};
const ids = ["eldenring", "convergence"];
const calls: [string, string, string][] = [];
const host = document.createElement("div");
let dispose: (() => void) | undefined;

function apiReply(response: (owner: string, signal?: AbortSignal) => unknown): RouteApi {
  return { forDataset(owner) {
    return { datasetId: owner, async entryDetail<T>(id: string, query?: URLSearchParams, signal?: AbortSignal) {
      calls.push([owner, id, String(query)]);
      return await response(owner, signal) as T;
    } };
  } };
}

function routes(libraries: string[], api: RouteApi) {
  return routeDocument(libraries.map(target), choices(libraries), api, new AbortController().signal, () => {});
}

beforeEach(() => {
  history.replaceState(null, "", "/private/profile?api_key=private&dataset=wrong#/saved?note=private");
  document.body.append(host);
});
afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.replaceChildren();
  host.remove();
  calls.length = 0;
  setLocale("zh", false);
  localStorage.clear();
  history.replaceState(null, "", "/ui/#/search");
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("preserves ten identical IDs, their owners and releases in portable links without private paths", async () => {
  const libraries = [...ids, ...Array.from({ length: 8 }, (_, index) => "test-library-" + index)];
  const registry = choices(libraries).map((choice, index) => ({ ...choice,
    release: { game: "eldenring", dataset: choice.id, release: `3.0.2.0/regulation-${1100 + index}` } }));
  const api = apiReply(owner => ({ ...detail, dataset_id: owner, sections: [reach] }));
  const result = await routeDocument(libraries.map(target), registry, api, new AbortController().signal, () => {});
  expect(result).toMatchObject({ verified: 10, unavailable: 0 });
  expect(result.text).not.toMatch(/https?:|private|api_key|wrong|#\/saved/);
  expect(result.text).toContain("首领奖励 · 盖利德 · 盖尔坑道 · 击败熔岩土龙");
  expect(result.text).toContain("wiki.example.org · 2.1");
  expect(result.text.match(/^- \[x\]/gm)).toHaveLength(1);
  expect(result.text.match(/^- \[ \]/gm)).toHaveLength(9);
  const links = [...result.text.matchAll(/\[查看原库词条\]\((.*?)\)/g)];
  expect(links).toHaveLength(10);
  for (const [index, link] of links.entries()) {
    const url = new URL(link[1]!, "http://127.0.0.1:9876");
    expect(url.pathname).toBe("/ui/");
    expect(url.searchParams.get("dataset")).toBe(libraries[index]);
    expect(url.searchParams.get("datasets")).toBe(libraries.join(","));
    expect(resolveRoute(url.hash).route).toMatchObject({ kind: "entry", entityId: entry.id });
    expect(result.text).toContain("3.0.2.0/regulation-" + (1100 + index));
  }
});

it("keeps paired Mod evidence and public references while stripping private addresses and credentials", async () => {
  setLocale("en", false);
  const item = {
    summary_zh: "从商人处购买。", summary_en: "Buy from the merchant.", facts: [],
    acquisition_types: ["merchant", "chest"],
    acquisition_evidence: [
      { method: "merchant", evidence_zh: "从商人处购买", evidence_en: "Buy from the merchant" },
      { method: "chest", evidence_zh: "不存在", evidence_en: "unverified chest" },
    ],
    sources: [
      { url: "https://www.nexusmods.com/eldenring/mods/1", locator: "Merchant", revision: "2.7" },
      { url: "https://user:password@private.test/docs", revision: "unsafe" },
      { url: "https://private.test/docs?token=abc" }, { url: "file:///private/folder" },
      { url: "https://127.0.0.1/root" }, { url: "https://docs.example.org/safe", locator: "D:\\private\\folder" },
    ],
  };
  const result = await routes(["reforged-guide"], apiReply(() => ({ ...detail, mod_item: item })));
  expect(result.text).toContain("Merchant · Buy from the merchant");
  expect(result.text).toContain("nexusmods.com · Merchant · 2.7");
  expect(result.text).toContain("docs.example.org");
  expect(result.text).toContain("lang=en");
  expect(result.text).not.toMatch(/unverified|private|password|127\.0|unsafe|token=|file:/);
});

it("distinguishes empty acquisition data from unavailable, foreign or failed responses without retrying another library", async () => {
  const libraries = [...ids, "offline", "blocked", "other", "broken"];
  const results = await routeDocument(libraries.map(target), choices(libraries).map(choice =>
    ({ ...choice, available: choice.id !== "offline" })), apiReply(owner => {
      if (owner === "broken") throw new Error("private failure");
      if (owner === "other") return { ...detail, entry: { entity_id: "er:weapon:1" }, sections: [reach] };
      if (owner === "blocked") return { ...detail, sections: [{ ...reach, availability: "restricted_by_profile" }] };
      return { ...detail, dataset_id: "eldenring", sections: [reach] };
    }), new AbortController().signal, () => {});
  expect(results).toMatchObject({ verified: 1, unavailable: 4 });
  expect(results.text.match(/盖尔坑道/g)).toHaveLength(1);
  expect(results.text).toContain("暂未确认获取方式");
  expect(results.text).not.toContain("private");
  expect(calls.map(call => call[0])).not.toContain("offline");
  expect(calls).toHaveLength(5);
});

function mount(api: RouteApi, owners = ids) {
  const library = new SavedLibrary();
  for (const owner of owners) library.set(owner, { ...entry, note: "private-note" }, true);
  library.set("eldenring", savedSearch(new URLSearchParams({ q: "private-search" }), owners), true);
  dispose = renderSavedPage(host, library, "eldenring", undefined, api, { selected: owners, datasets: choices(owners) });
  host.querySelector<HTMLElement>(".saved-backup__summary")!.click();
  return host.querySelector<HTMLButtonElement>(".saved-routes__export")!;
}

it("requests only the click-time filtered entries, excludes notes even with checklist consent, and revokes the URL", async () => {
  const revoke = vi.fn();
  let file: Blob | undefined;
  vi.stubGlobal("URL", class extends URL {
    static override createObjectURL = (...args: unknown[]) => { file = args[0] as Blob; return "blob:route"; };
    static override revokeObjectURL = revoke;
  });
  let name = "";
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { name = this.download; });
  const button = mount(apiReply(() => ({ ...detail, sections: [reach] })));
  const source = host.querySelector<HTMLSelectElement>(".saved-source")!;
  source.value = "convergence";
  source.dispatchEvent(new Event("change"));
  host.querySelector<HTMLInputElement>(".saved-checklist__include-notes")!.click();
  expect(calls).toHaveLength(0);
  button.click();
  source.value = "";
  source.dispatchEvent(new Event("change"));
  await vi.waitFor(() => expect(file).toBeInstanceOf(Blob));
  expect(calls).toEqual([["convergence", entry.id, ""]]);
  expect(name).toMatch(/^elden-ring-routes-.*\.md$/);
  expect(revoke).toHaveBeenCalledWith("blob:route");
  const text = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(file!);
  });
  expect(text).toContain("dataset=convergence");
  expect(text).not.toMatch(/private|eldenring|datasets=/);
});

it.each(["cancel", "dispose"])("bounds in-flight work and stops a pending export on %s", async mode => {
  const signals: AbortSignal[] = [];
  const button = mount(apiReply((_owner, signal) => new Promise(resolve => {
    signals.push(signal!);
    signal!.addEventListener("abort", () => resolve(detail), { once: true });
  })), [...ids, "reforged-guide"]);
  button.click();
  await vi.waitFor(() => expect(signals).toHaveLength(2));
  if (mode === "cancel") button.click();
  else dispose?.();
  expect(signals.every(signal => signal.aborted)).toBe(true);
  expect(calls).toHaveLength(2);
});
