import { afterEach, expect, it, vi } from "vitest";
import { ApiClientError, type ApiClient } from "./api/client";
import { mechanicPair } from "./mod-mechanic-pair";
import { mechanicsLookup, type MechanicIndex, type MechanicNote, type MechanicTitle } from "./mod-mechanics-directory";

const title: MechanicTitle = {
  id: "er:mechanic:reforged-guide-guard", name: "完美格挡", title: "完美格挡",
  href: "/ui/?dataset=reforged-guide#/entry/er%3Amechanic%3Areforged-guide-guard", readable: true,
};
const note: MechanicNote = { summary: "反击会消耗专注值", condition: "盾牌格挡", source: "图鉴摘录" };
const index: MechanicIndex = { build: "one", total: 1, loaded: 1, limited: false, rows: [title] };
let stop: AbortController;

function lookup(restore?: MechanicTitle, directory = index, restorePosition?: () => void, subject?: HTMLSelectElement) {
  stop?.abort();
  stop = new AbortController();
  const read = vi.fn(async (): Promise<MechanicNote | undefined> => note);
  const panel = mechanicsLookup({
    index: directory, current: () => !stop.signal.aborted, nextPage: async () => false,
    read, toggle: vi.fn(), signal: stop.signal, restore, restorePosition, subject,
  });
  document.body.replaceChildren(panel);
  panel.open = true;
  return { panel, read, input: panel.querySelector("input")! };
}

afterEach(() => {
  stop.abort();
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/");
  vi.unstubAllGlobals();
});

const rows = Array.from({ length: 102 }, (_, number) => {
  const name = (number < 2 ? "格挡" : "闪避") + number;
  return {
    ...title, id: title.id + number, href: title.href + number, name, title: name,
    topic: { label: number < 2 ? "防守" : "移动", titles: [] },
  };
});
const full = { ...index, total: rows.length, loaded: rows.length, rows };

it("keeps the full directory accessible and reports counts only when filtering", async () => {
  const { panel, input } = lookup(undefined, full);
  const heading = panel.querySelector("summary")!;
  const status = panel.querySelector<HTMLElement>(".mechanics-directory__status")!;
  expect(heading.textContent).toBe("查找本库机制");
  await vi.waitFor(() => expect(panel.querySelectorAll("li")).toHaveLength(rows.length));
  const topic = panel.querySelector("select")!;
  expect(status.hidden).toBe(true);
  expect(status.textContent).not.toContain("102");
  expect([...topic.options].map(item => item.text)).toEqual(["全部玩法", "防守", "移动"]);
  topic.value = "防守";
  topic.dispatchEvent(new Event("change"));
  expect(status.hidden).toBe(false);
  expect(status.textContent).toContain("匹配 2 项");
  input.value = "格挡";
  input.dispatchEvent(new Event("input"));
  panel.querySelector<HTMLDetailsElement>("li details")!.open = true;
  await vi.waitFor(() => expect(panel.querySelector("li a")!.textContent).toBe("读原文"));
  expect(status.querySelector("p")!.textContent).toBe("匹配 2 项");
  expect(status.querySelector("button")!.textContent).toBe("查说明");
  input.value = "闪避";
  input.dispatchEvent(new Event("input"));
  expect(status.textContent).toContain("匹配 0 项");
  expect(panel.querySelectorAll("li")).toHaveLength(0);
  const closed = new Promise(resolve => panel.addEventListener("toggle", resolve, { once: true }));
  panel.open = false;
  await closed;
  expect(heading.textContent).toBe("查找本库机制");
});

it("hides directory statistics until a term is committed, including when only names can be searched", async () => {
  const { panel, input } = lookup(undefined, { ...full, rows: rows.map(row => ({ ...row, readable: false })) });
  await vi.waitFor(() => expect(panel.querySelectorAll("li")).toHaveLength(rows.length));
  const status = panel.querySelector<HTMLElement>(".mechanics-directory__status")!;
  expect(status.hidden).toBe(true);
  expect(status.textContent).not.toContain("102");
  input.value = "gedang";
  input.dispatchEvent(new InputEvent("input", { isComposing: true }));
  expect(panel.querySelectorAll("li")).toHaveLength(rows.length);
  input.value = "格挡";
  input.dispatchEvent(new CompositionEvent("compositionend"));
  expect(status.textContent).toContain("匹配 2 项");
  expect(status.textContent).not.toContain("102");
  expect(panel.querySelectorAll("li")).toHaveLength(2);
});

it("offers all manual reading choices without a total until the user searches", async () => {
  stop = new AbortController();
  const api = {} as ApiClient;
  const ids = ["reforged-guide", "graceborne-guide"];
  const libraries = ids.map(id => ({
    api, book: { id, label: id, available: true, scope: "excerpt" as const }, index: full,
    current: () => true, more: async () => false,
  }));
  const { panel } = mechanicPair(api, ids, libraries, () => true, stop.signal, vi.fn())!;
  document.body.append(panel);
  panel.open = true;
  const fields = panel.querySelectorAll("select");
  await vi.waitFor(() => expect(fields[0]!.options).toHaveLength(rows.length + 1));
  for (const field of fields) expect(field.options[0]!.text).toBe("选择机制");
  const input = panel.querySelector("input")!;
  input.value = "格挡";
  input.dispatchEvent(new Event("input"));
  expect([...fields[0]!.options].map(item => item.text)).toEqual(["选择机制（2）", "格挡0", "格挡1"]);
  expect(fields[1]!.options).toHaveLength(rows.length + 1);
});

it("keeps the selected mechanic for a transient retry but clears a denied entry", async () => {
  stop = new AbortController();
  const ids = ["reforged-guide", "graceborne-guide"];
  const entryDetail = vi.fn()
    .mockRejectedValueOnce(new ApiClientError("offline", "http", 503))
    .mockRejectedValueOnce(new ApiClientError("slow", "timeout"))
    .mockRejectedValueOnce(new ApiClientError("denied", "http", 403));
  const libraries = ids.map(id => ({
    api: { datasetId: id, entryDetail } as unknown as ApiClient,
    book: { id, label: id, available: true, scope: "excerpt" as const }, index,
    current: () => true, more: async () => false,
  }));
  const { panel } = mechanicPair(libraries[0]!.api, ids, libraries, () => true, stop.signal, vi.fn())!;
  document.body.append(panel);
  panel.open = true;
  const entry = panel.querySelector("select")!;
  await vi.waitFor(() => expect(entry.options).toHaveLength(2));
  entry.value = title.id;
  entry.dispatchEvent(new Event("change"));
  for (const count of [1, 2]) {
    await vi.waitFor(() => expect(panel.querySelector("p button")?.textContent).toContain("重试"));
    expect(entry.value).toBe(title.id);
    expect(entryDetail).toHaveBeenCalledTimes(count);
    expect(panel.querySelector(".mod-reading-picker a")).toBeNull();
    const retry = panel.querySelector<HTMLButtonElement>("p button")!;
    retry.focus();
    retry.click();
    expect(document.activeElement).toBe(entry);
  }
  await vi.waitFor(() => expect(entry.value).toBe(""));
  expect(entryDetail.mock.calls.map(([id]) => id)).toEqual([title.id, title.id, title.id]);
  expect(panel.querySelector("p button")).toBeNull();
  expect(panel.querySelector("p")?.textContent).toContain("另选一项");
});

it("keeps the committed matches when a description scan finishes during composition", async () => {
  const { panel, input, read } = lookup();
  let finish!: (value: MechanicNote) => void;
  read.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const list = panel.querySelector("ul")!;
  await vi.waitFor(() => expect(list.children).toHaveLength(1));
  input.value = "格挡";
  input.dispatchEvent(new Event("input"));
  const status = panel.querySelector<HTMLElement>(".mechanics-directory__status")!;
  expect(status.querySelector("p")!.textContent).toBe("匹配 1 项");
  status.querySelector("button")!.click();
  input.dispatchEvent(new CompositionEvent("compositionstart"));
  input.value = "shanbi";
  input.dispatchEvent(new InputEvent("input", { isComposing: true }));
  finish(note);
  await vi.waitFor(() => expect(status.textContent).toContain("已查说明 1/1"));
  expect(list.hidden).toBe(false);
  expect(status.textContent).toContain("匹配 1 项");
  input.value = "闪避";
  input.dispatchEvent(new CompositionEvent("compositionend"));
  expect(list.hidden).toBe(true);
  expect(status.textContent).toContain("匹配 0 项");
});

it("restores a description-only hit with its query in memory, never across a build change", async () => {
  vi.stubGlobal("requestAnimationFrame", (fn: FrameRequestCallback) => fn(0));
  history.replaceState({ p10Navigation: 13 }, "", "/ui/?dataset=reforged-guide#/home");
  const { panel, input } = lookup();
  await vi.waitFor(() => expect(panel.querySelector("li")).not.toBeNull());
  input.value = "反击 专注值";
  input.dispatchEvent(new Event("input"));
  expect(panel.querySelector("li")).toBeNull();
  panel.querySelector<HTMLButtonElement>(".mechanics-directory__status button")!.click();
  await vi.waitFor(() => expect(panel.querySelector("mark")?.textContent).toBe("反击"));
  panel.querySelector("li details")!.setAttribute("open", "");
  await vi.waitFor(() => expect(panel.querySelector("a")!.textContent).toBe("读原文"));
  document.body.addEventListener("click", event => event.preventDefault(), { once: true });
  panel.querySelector("a")!.click();
  expect(history.state).toEqual({ p10Navigation: 13 });
  const back = lookup(title);
  expect(back.input.value).toBe(input.value);
  expect(back.panel.querySelector("li details[open] mark")!.textContent).toBe("反击");
  expect(back.panel.querySelector("a")!.textContent).toBe("读原文");
  expect(back.panel.querySelector(".mechanics-directory__note")!.textContent).toContain(note.summary);
  expect(back.read).not.toHaveBeenCalled();
  const fresh = lookup(title, { ...index, build: "two" });
  expect(fresh.input.value).toBe(title.title);
  expect(fresh.panel.querySelector("mark")).toBeNull();
  await vi.waitFor(() => expect(fresh.read).toHaveBeenCalledOnce());
});

it("retains the disclosure and its link when an excerpt needs to be retried", async () => {
  const { panel, read } = lookup();
  read.mockResolvedValueOnce(undefined);
  await vi.waitFor(() => expect(panel.querySelector("li")).not.toBeNull());
  panel.querySelector("li details")!.setAttribute("open", "");
  await vi.waitFor(() => expect(panel.querySelector("li button")?.textContent).toBe("重试"));
  expect(panel.querySelector("li a")!.textContent).toBe("打开词条");
  panel.querySelector<HTMLButtonElement>("li button")!.click();
  await vi.waitFor(() => expect(panel.querySelector("li a")!.textContent).toBe("读原文"));
  expect(read).toHaveBeenCalledTimes(2);
  expect(document.activeElement).toBe(panel.querySelector("li summary"));
  expect(panel.querySelector("li details[open]")).not.toBeNull();
});

it("keeps the selected topic and directory draft when leaving via a different home link, only on the same visit", async () => {
  const visit = { p10Navigation: 47 };
  const address = "/ui/?dataset=reforged-guide#/home";
  history.replaceState(visit, "", address);
  vi.stubGlobal("requestAnimationFrame", (fn: FrameRequestCallback) => fn(0));
  function render() {
    const subject = document.createElement("select");
    subject.append(new Option("防守"), new Option("移动"));
    return { ...lookup(undefined, full, undefined, subject), subject };
  }
  const first = render();
  await vi.waitFor(() => expect(first.panel.querySelector("select")).not.toBeNull());
  first.subject.value = "移动";
  const group = first.panel.querySelector("select")!;
  group.value = "防守";
  group.dispatchEvent(new Event("change"));
  first.input.value = "未提交的查询";
  first.input.dispatchEvent(new Event("input"));
  const restored = render();
  expect(restored.input.value).toBe(first.input.value);
  expect(restored.subject.value).toBe("移动");
  expect(restored.panel.querySelector("select")!.value).toBe("防守");
  expect(restored.panel.querySelector("li")).toBeNull();
  expect(history.state).toEqual(visit);
  expect(location.href).not.toContain(encodeURIComponent(first.input.value));
  history.replaceState(visit, "", "/ui/?dataset=clever-guide#/home");
  expect(render().input.value).toBe("");
  history.replaceState({ p10Navigation: 48 }, "", address);
  expect(render().input.value).toBe("");
});

it.each([false, true])("adjusts a returning link after a late note only while it still has focus, moved %s", async moved => {
  const restore = vi.fn();
  const { panel, read, input } = lookup(title, index, restore);
  let finish!: (value: MechanicNote) => void;
  read.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const link = panel.querySelector<HTMLAnchorElement>("li a")!;
  link.focus();
  await vi.waitFor(() => expect(read).toHaveBeenCalledOnce());
  if (moved) input.focus();
  finish(note);
  await vi.waitFor(() => expect(link.textContent).toBe("读原文"));
  expect(restore).toHaveBeenCalledTimes(moved ? 0 : 1);
  expect(document.activeElement).toBe(moved ? input : link);
});
