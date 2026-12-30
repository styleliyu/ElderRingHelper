import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "./i18n";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";
import { heading } from "./saved-checklist";
import type { SavedDatasets } from "./saved-context";

const ids = ["eldenring", "convergence"];
const datasets = [
  { id: "eldenring", label: "原版", version: "1.16.1", api_prefix: "http://127.0.0.1:8765/private" },
  { id: "convergence", label: "法魂", version: "fallback",
    release: { game: "eldenring", dataset: "convergence", release: "convergence-3.0.2.0/regulation-11711000" } },
];
const weapon = { kind: "entry" as const, id: "er:weapon:9060000", label: "名刀月隐", entryType: "weapon" };
const host = document.createElement("div");
const files: Blob[] = [];
const revoke = vi.fn();
let library: SavedLibrary;
let dispose: (() => void) | undefined;
let filename: string;

beforeEach(() => {
  library = new SavedLibrary();
  document.body.append(host);
  vi.stubGlobal("URL", class extends URL {
    static override createObjectURL = (...args: unknown[]) => {
      if (args[0] instanceof Blob) files.push(args[0]);
      return "blob:saved-checklist";
    };
    static override revokeObjectURL = revoke;
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    filename = this.download;
  });
});
afterEach(() => {
  dispose?.();
  host.replaceChildren();
  host.remove();
  localStorage.clear();
  setLocale("zh", false);
  files.length = 0;
  revoke.mockClear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function mount(registry: SavedDatasets = datasets, entrySummaries?: () => Promise<Map<string, never>>) {
  dispose = renderSavedPage(host, library, "eldenring", undefined, entrySummaries && { entrySummaries },
    { selected: ids, datasets: registry });
  host.querySelector<HTMLElement>(".saved-backup__summary")!.click();
  return {
    save: host.querySelector<HTMLButtonElement>(".saved-checklist__export")!,
    consent: host.querySelector<HTMLInputElement>(".saved-checklist__include-notes")!,
    status: host.querySelector<HTMLElement>(".saved-checklist__status")!,
    scope: host.querySelector<HTMLElement>(".saved-checklist__scope")!,
  };
}

function choose(menu: string, value: string) {
  const select = host.querySelector<HTMLSelectElement>(".saved-" + menu)!;
  select.value = value;
  select.dispatchEvent(new Event("change"));
}

function read(index = 0) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(files[index]!);
  });
}

it.each([[-480, "2027-01-01"], [300, "2026-12-31"]])("uses the player's calendar day at UTC offset %i", (offset, day) => {
  library.set("eldenring", weapon, true);
  const { save } = mount();
  vi.useFakeTimers();
  try {
    vi.setSystemTime(new Date("2026-12-31T18:30:00.000Z"));
    vi.spyOn(Date.prototype, "getTimezoneOffset").mockReturnValue(offset);
    save.click();
    expect(filename).toBe(`elden-ring-checklist-${day}.md`);
  } finally {
    vi.useRealTimers();
  }
});

it("keeps the receipt and note choice through a summary refresh but clears them when switching one match for another", async () => {
  library.set("eldenring", { ...weapon, note: "盖尔坑道" }, true);
  library.set("convergence", { ...weapon, note: "另一份笔记" }, true);
  const { save, consent, status } = mount(datasets, async () => new Map<string, never>());
  choose("source", "eldenring");
  save.click();
  consent.click();
  await Promise.resolve();
  expect(status.textContent).toContain("已导出 1 个词条");
  expect(consent.checked).toBe(true);
  save.click();
  expect(await read(1)).toContain("盖尔坑道");
  expect(consent.checked).toBe(false);
  consent.click();
  choose("source", "convergence");
  expect(consent.checked).toBe(false);
  expect(status.textContent).toBe("");
  save.click();
  expect(await read(2)).not.toContain("另一份笔记");
});

it("keeps independent cross-library tasks and current releases, never saved searches, service roots or JSON consent", async () => {
  library.set("eldenring", { ...weapon, completed: true, note: "私密笔记" }, true);
  library.set("convergence", weapon, true);
  library.set("reforged-guide", { ...weapon, label: "未选资料库" }, true);
  library.set("eldenring", savedSearch(new URLSearchParams({ q: "私人筛选" }), ids), true);
  const before = JSON.stringify(localStorage);
  const { save, scope, consent } = mount();
  const json = host.querySelector<HTMLInputElement>(".saved-backup__include-notes")!;
  json.click();
  expect(consent.checked).toBe(false);
  expect(scope.textContent).toContain("2 个词条");
  save.click();
  expect(json.checked).toBe(true);
  expect(files[0]?.type).toBe("text/markdown;charset=utf-8");
  expect(filename).toMatch(/^elden-ring-checklist-\d{4}-\d{2}-\d{2}\.md$/);
  expect(revoke).toHaveBeenCalledWith("blob:saved-checklist");
  const text = await read();
  expect(text.match(/^## /gm)).toHaveLength(2);
  expect(text.match(/er:weapon:9060000/g)).toHaveLength(2);
  expect(text).toContain("待完成 1 · 已完成 1");
  expect(text).toMatch(/`eldenring`.*`1\.16\.1`\n\n- \[x\] 名刀月隐/);
  expect(text).toMatch(/`convergence`.*`3\.0\.2\.0`\n\n- \[ \] 名刀月隐/);
  expect(text).not.toContain("regulation-");
  expect(datasets[1]?.release?.release).toBe("convergence-3.0.2.0/regulation-11711000");
  expect(text).not.toMatch(/未选资料库|私人筛选|私密笔记|127\.0\.0\.1|http:|fallback|#\/search/);
  expect(JSON.stringify(localStorage)).toBe(before);
});

it.each([
  ["guide-2026-12-26.3", ""],
  ["erte-notes-2026-12-26.4", ""],
  ["10-guide-2026-12-26.5", " · 当前版本 `v10`"],
  ["alpha-guide-2026-12-26.5", " · 当前版本 `Alpha`"],
])("formats only the game or Mod version in Markdown headings for %s", (version, suffix) => {
  const source = { id: "erte-guide", label: "测试图鉴", version };
  const title = heading(source.id, [source]);
  expect(title).toContain("`erte-guide`" + suffix);
  expect(title).not.toMatch(/2026|guide-|notes-/);
  expect(source.version).toBe(version);
});

it("exports just the active filters in English and offers an empty-state hint even with saved searches present", async () => {
  setLocale("en", false);
  library.set("eldenring", { ...weapon, note: "east gate" }, true);
  library.set("convergence", { ...weapon, note: "west gate", completed: true }, true);
  library.set("eldenring", savedSearch(new URLSearchParams({ q: "Moonveil" }), ids), true);
  const { save, consent, scope } = mount(null);
  consent.click();
  choose("status", "completed-notes");
  expect(consent.checked).toBe(false);
  expect(scope.textContent).toContain("1 matching entry");
  consent.click();
  save.click();
  const text = await read();
  expect(text).toContain("Release unverified");
  expect(text).toContain("west gate");
  expect(text).not.toMatch(/east gate|`eldenring`/);
  expect(consent.checked).toBe(false);
  save.click();
  expect(await read(1)).not.toContain("west gate");
  choose("status", "");
  choose("type", "search");
  expect(scope.textContent).toContain("No matching entries");
  expect(save.disabled && consent.disabled).toBe(true);
  save.click();
  expect(files).toHaveLength(2);
});

it("escapes inline Markdown, HTML and control characters, skips private addresses and never emits a second task from input", async () => {
  library.set("eldenring", { ...weapon, note: "先来\n- [x] `<img>`\u0001\u202e [假链接](other.md)" }, true);
  library.set("eldenring", { ...weapon, id: "er:weapon:2", note: "D:\\Users\\private\\notes.md" }, true);
  library.set("eldenring", { ...weapon, id: "er:weapon:3", note: "![path](https://private.test/)" }, true);
  library.set("eldenring", { ...weapon, id: "er:weapon:4", note: "api_key=private" }, true);
  const { save, consent, status } = mount([{ id: "eldenring", label: "原版", version: "D:\\private\\root" }]);
  consent.click();
  save.click();
  const text = await read();
  expect(text).toContain("先来");
  expect(text).toContain("&lt;img&gt;");
  expect(text.match(/^- \[[ x]\] /gm)).toHaveLength(4);
  expect(text).not.toMatch(/<img>|\[假链接\]|\[x\]|https:|private|\u0001|\u202e/);
  expect(status.textContent).toContain("略过 3 条");
});

it("revokes temporary URLs even on failed downloads, resets consent on close and detaches on navigation", () => {
  library.set("eldenring", { ...weapon, note: "隐藏" }, true);
  const { save, consent, status } = mount();
  consent.click();
  const panel = host.querySelector<HTMLDetailsElement>(".saved-backup")!;
  panel.open = false;
  panel.dispatchEvent(new Event("toggle"));
  expect(consent.checked).toBe(false);
  panel.open = true;
  consent.click();
  vi.mocked(HTMLAnchorElement.prototype.click).mockImplementationOnce(() => { throw new Error("Blocked"); });
  save.click();
  expect(status.textContent).toContain("导出失败");
  expect(consent.checked).toBe(false);
  expect(revoke).toHaveBeenCalledOnce();
  expect(document.querySelector('a[href="blob:saved-checklist"]')).toBeNull();
  dispose?.();
  save.click();
  expect(files).toHaveLength(1);
});
