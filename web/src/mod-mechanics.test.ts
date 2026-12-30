import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import { mountModRules } from "./entry-detail/mod-rules";
import { readingSide } from "./entry-detail/reading-pairs";
import { loadModMechanics, mechanicDirectory, mechanicRevision, modMechanicNote } from "./mod-mechanics";
import { modReadingPicker, savedMechanicPair } from "./mod-reading-picker";

const book: DatasetChoice = {
  id: "convergence", label: "法魂", scope: "snapshot", available: true, capabilities: { catalog: true, detail: true },
  release: { game: "eldenring", dataset: "convergence", release: "1" },
};
const row = { id: "er:mechanic:conv-guard", type: "mechanic", name: "格挡", mod_diff: "modified" };
const page = { build_id: "b", dataset_id: book.id, items: [row], offset: 0, total: 2 };
const summary = { entity_id: row.id, entity_type: "mechanic", name_zh: row.name };

afterEach(() => {
  window.dispatchEvent(new Event("pagehide"));
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/");
});

function directory(choice: DatasetChoice, comparison?: string[]) {
  const catalog = vi.fn().mockResolvedValue(page);
  const entrySummaries = vi.fn().mockResolvedValue(new Map([[row.id, summary]]));
  const stale = vi.fn();
  const api = { catalog, entrySummaries } as unknown as ApiClient;
  const result = mechanicDirectory({
    api, book: choice, signal: new AbortController().signal, current: () => true, stale,
  }, comparison);
  return { ...result, stale, catalog, entrySummaries };
}

it("limits unreadable mechanics to title-only directory links and checks each comparison page against its build", async () => {
  const single = directory(book);
  single.entrySummaries.mockResolvedValueOnce(new Map([[row.id, { ...summary, name_zh: "另一项" }]]));
  expect(await single.nextPage()).toBe(true);
  expect(single.index.rows).toMatchObject([{ id: row.id, readable: false }]);
  const multi = directory(book, [book.id, "the-hollow-throne"]);
  multi.entrySummaries.mockResolvedValueOnce(new Map([[row.id, { ...summary, name_zh: "另一项" }]]));
  expect(await multi.nextPage()).toBe(true);
  expect(multi.index.rows).toHaveLength(0);
  expect(multi.index.limited).toBe(true);
  multi.catalog.mockResolvedValueOnce({ ...page, build_id: "changed", offset: 1 });
  expect(await multi.nextPage()).toBe(false);
  expect(multi.stale).toHaveBeenCalledOnce();
  expect(multi.entrySummaries).toHaveBeenCalledTimes(1);
  expect(multi.index.loaded).toBe(1);
});

it("rejects duplicate rows and unverified subcategories in guide pairs", async () => {
  const id = "reforged-guide";
  const guide = { ...book, id, scope: "excerpt" as const, release: { game: "eldenring", dataset: id, release: "1" } };
  const multi = directory(guide, [id, book.id]);
  const item = { ...row, id: "er:mechanic:reforged-guide-guard" };
  multi.catalog.mockResolvedValueOnce({ ...page, dataset_id: id, items: [item, item] });
  expect(await multi.nextPage()).toBe(false);
  expect(multi.entrySummaries).not.toHaveBeenCalled();
  multi.catalog.mockResolvedValueOnce({ ...page, dataset_id: id, items: [item] });
  multi.entrySummaries.mockResolvedValueOnce(new Map([[item.id, { ...summary, entity_id: item.id, mod_item: {} }]]));
  expect(await multi.nextPage()).toBe(true);
  expect(multi.index.rows).toHaveLength(0);
});

it("allows a single verified field for manual choices only, never a different library or version", () => {
  const section = {
    kind: "mechanic", availability: "available", source_refs: ["record"],
    context: { context: "shared", game_version: "1" },
    data: { dataset_id: book.id, mode: "standard", summary: "可在攻击前格挡", evidence_level: "game_text" },
  };
  const detail = {
    dataset_id: book.id, entry: { ...summary, availability: "available" }, sections: [section],
  } as unknown as EntryDetailResponse;
  expect(modMechanicNote(detail, book)).toBeUndefined();
  expect(modMechanicNote(detail, book, undefined, true)?.summary).toBe(section.data.summary);
  section.context.game_version = "2";
  expect(modMechanicNote(detail, book, undefined, true)).toBeUndefined();
  section.context.game_version = "1";
  section.data.dataset_id = "the-hollow-throne";
  expect(modMechanicNote(detail, book, undefined, true)).toBeUndefined();
});

it("groups different evidence descriptions only when they name the exact registered Clever pack", () => {
  const id = "clever-guide";
  const choice = { ...book, id, release: { game: "eldenring", dataset: id, release: "26.2-guide-2026-12-26.1" } };
  const sample = "整包 26.2 的获取清单与作者更新记录。";
  const other = "装备与战灰归属按整包 26.2，动作参照单体版说明。";
  expect(mechanicRevision(choice, sample)).toBe(mechanicRevision(choice, other));
  const changes = "整包 26.2，依据 17.0 改动和当前装备表。操作参考各自独立版。";
  expect(mechanicRevision(choice, changes)).toBe("整包 26.2");
  for (const text of ["整包 26.3", "整包 26.2b", "整包 26.2.1", "整包 26.2 和 26.1", "单体 26.2",
    "整包 26.2，依据 17.0 版本", changes + "另适用 26.1", changes.replace("26.2", "26.3")]) {
    expect(mechanicRevision(choice, text)).toBe(text);
  }
  expect(mechanicRevision(book, sample)).toBe(sample);
  choice.release.release += "/private";
  expect(mechanicRevision(choice, sample)).toBe(sample);
});

it("keeps a reply date in the expanded attribution without treating it as a mechanic version", () => {
  const id = "erte-guide";
  const guide = { ...book, id, scope: "excerpt" as const, release: { game: "eldenring", dataset: id, release: "erte-notes-2026-12-26.4" } };
  const entry = { ...summary, entity_id: "er:mechanic:erte-guide-shield", subcategory: "mod_guide", availability: "available" };
  const detail = {
    entry, dataset_id: id, sections: [{ kind: "overview", availability: "available" }],
    mod_item: { summary_zh: "按住防御", facts: [] },
  } as unknown as EntryDetailResponse;
  const source = { label_zh: "资料依据", label_en: "Source", value_zh: "2026-12-13 作者回复 · 未标版号",
    value_en: "Author reply 2026-12-13 · no patch stated" };
  const note = modMechanicNote(detail, guide, source);
  expect(note?.guideVersion).toBe("未注明版本");
  expect(note?.source).toContain(source.value_zh);
  detail.mod_item!.facts = [{ ...source, label_zh: "版本", label_en: "Version" }];
  const fallback = modMechanicNote(detail, guide);
  expect(fallback?.guideVersion).toBe("未注明版本");
  expect(fallback?.source).toContain(source.value_zh);
});

it("keeps the game rule in a preview and reserves the scope and attribution for the expanded note", async () => {
  const rule = { ...row, name: "职业之路与路线笔记" };
  const entry = { ...summary, name_zh: rule.name, availability: "available" };
  const text = "为每个初始职业提供专属防具。";
  const api = {
    datasetId: book.id, catalog: async () => ({ ...page, items: [rule], total: 1 }),
    entrySummaries: async () => new Map([[rule.id, entry]]),
    entryDetail: async () => ({
      status: "found", build_id: page.build_id, dataset_id: book.id, entry, sections: [{
        kind: "mechanic", availability: "available", source_refs: ["record"],
        context: { context: "shared", game_version: "1" },
        data: { dataset_id: book.id, mode: "standard", summary: text, evidence_level: "game_text", applies_to: ["全部 27 个初始职业"] },
      }],
    }),
  } as unknown as ApiClient;
  const stop = new AbortController();
  const host = document.createElement("section");
  document.body.append(host);
  await loadModMechanics(host, api, book, stop.signal);
  expect(host.querySelector(".mod-mechanics__link")?.textContent).toBe(rule.name + text);
  host.querySelector("details")!.open = true;
  await vi.waitFor(() => expect(host.querySelector("li details")).not.toBeNull());
  host.querySelector<HTMLDetailsElement>("li details")!.open = true;
  await vi.waitFor(() => expect(host.querySelector(".mechanics-directory__note small")?.textContent).toBe("标准模式 · 游戏说明"));
  expect(host.querySelector(".mechanics-directory__note")?.textContent).toContain("全部 27 个初始职业");
  stop.abort();
});

it("offers a real retry for a missing directory and keeps excerpt attribution in expanded notes", async () => {
  const id = "reforged-guide";
  const guide = { ...book, id, scope: "excerpt" as const, release: { game: "eldenring", dataset: id, release: "1" } };
  const item = { ...row, id: "er:mechanic:reforged-guide-guard" };
  const entry = { ...summary, entity_id: item.id, subcategory: "mod_guide", availability: "available", mod_item: {} };
  const api = {
    datasetId: id,
    catalog: vi.fn().mockRejectedValueOnce(new Error()).mockResolvedValue({ ...page, dataset_id: id, items: [item], total: 1 }),
    entrySummaries: async () => new Map([[item.id, entry]]),
    entryDetail: async () => ({
      status: "found", build_id: page.build_id, dataset_id: id, entry, sections: [{ kind: "overview", availability: "available" }],
      mod_item: { summary_zh: "在敌人命中前格挡", facts: [] },
    }),
  } as unknown as ApiClient;
  const stop = new AbortController();
  const host = document.createElement("section");
  document.body.append(host);
  await loadModMechanics(host, api, guide, stop.signal);
  expect(host.hidden).toBe(false);
  expect(host.querySelector("button")?.textContent).toBe("重试");
  host.querySelector("button")!.click();
  await vi.waitFor(() => expect(host.querySelector(".mod-mechanics__link p")?.textContent).toContain("命中前格挡"));
  expect(host.querySelector(".mod-mechanics__link")!.textContent).not.toContain("图鉴摘录");
  host.querySelector("details")!.open = true;
  await vi.waitFor(() => expect(host.querySelector("li details")).not.toBeNull());
  host.querySelector<HTMLDetailsElement>("li details")!.open = true;
  await vi.waitFor(() => expect(host.querySelector(".mechanics-directory__note small")?.textContent).toBe("图鉴摘录"));
  stop.abort();
});

it.each([
  ["鬼武者 10", "职业限制 · 仅限布朗"],
  ["鬼武者 10.1", "职业限制 · 仅限布朗 · 鬼武者 10.1"],
  ["鬼武者 10 · 仅适用于新存档", "职业限制 · 仅限布朗 · 仅适用于新存档"],
])("keeps complementary rules and only suppresses the matching home edition in %s", async (edition, expected) => {
  const id = "onimusha-guide";
  const guide = { ...book, id, label: "鬼武者 · Mod 图鉴", scope: "excerpt" as const,
    release: { game: "eldenring", dataset: id, release: "10-guide-2026-12-26.5" } };
  const item = { ...row, id: "er:mechanic:onimusha-guide-starting-kit", name: "初始职业与能力值" };
  const entry = { ...summary, entity_id: item.id, name_zh: item.name, subcategory: "mod_guide", availability: "available", mod_item: {} };
  const api = {
    datasetId: id, catalog: async () => ({ ...page, dataset_id: id, items: [item], total: 1 }),
    entrySummaries: async () => new Map([[item.id, entry]]),
    entryDetail: async () => ({
      status: "found", build_id: page.build_id, dataset_id: id, entry, sections: [{ kind: "overview", availability: "available" }],
      mod_item: { summary_zh: "初始等级统一为 1。", facts: [
        { label_zh: "初始等级", value_zh: "1" }, { label_zh: "职业限制", value_zh: "仅限布朗" },
        { label_zh: "适用版本", value_zh: edition + " · Wiki 资料" },
      ] },
    }),
  } as unknown as ApiClient;
  const stop = new AbortController();
  const host = document.createElement("section");
  document.body.append(host);
  await loadModMechanics(host, api, guide, stop.signal);
  const link = host.querySelector(".mod-mechanics__link")!;
  expect(link.querySelector("p")?.textContent).toBe("初始等级统一为 1。");
  expect(link.querySelector("small")?.textContent).toBe(expected);
  stop.abort();
});

it("holds the previous list in place while switching topics and ignores a late topic", async () => {
  const id = "reforged-guide";
  const guide = { ...book, id, scope: "excerpt" as const, release: { game: "eldenring", dataset: id, release: "1" } };
  const items = ["完美格挡", "下蹲闪避", "主命运与副命运", "等级上限与成长"].map((name, i) => ({
    ...row, id: "er:mechanic:reforged-guide-topic-" + i, name,
  }));
  const entries = new Map(items.map(item => [item.id, {
    ...summary, entity_id: item.id, name_zh: item.name, subcategory: "mod_guide", availability: "available", mod_item: {},
  }]));
  let resume!: () => void;
  const delay = new Promise<void>(resolve => { resume = resolve; });
  const api = {
    datasetId: id, catalog: async () => ({ ...page, dataset_id: id, items, total: items.length }),
    entrySummaries: async () => entries,
    entryDetail: async (entity: string) => {
      if (entity === items[3]!.id) await delay;
      return {
        status: "found", build_id: page.build_id, dataset_id: id, entry: entries.get(entity),
        sections: [{ kind: "overview", availability: "available" }],
        mod_item: { summary_zh: entries.get(entity)!.name_zh + "说明", facts: [] },
      };
    },
  } as unknown as ApiClient;
  const stop = new AbortController();
  const host = document.createElement("section");
  document.body.append(host);
  await loadModMechanics(host, api, guide, stop.signal);
  const list = host.querySelector<HTMLUListElement>(":scope > ul")!;
  const select = host.querySelector<HTMLSelectElement>(".mod-mechanics__topic")!;
  const choose = (index: number) => {
    select.selectedIndex = index;
    select.dispatchEvent(new Event("change"));
  };
  const first = list.textContent;
  expect(first).toContain("完美格挡说明");
  choose(1);
  await Promise.resolve();
  expect(list.inert).toBe(true);
  expect(list.textContent).toBe(first);
  choose(0);
  await vi.waitFor(() => expect(list.inert).toBe(false));
  resume();
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(list.textContent).toBe(first);
  choose(1);
  await vi.waitFor(() => expect(list.inert).toBe(false));
  expect(list.textContent).toContain("主命运与副命运说明");
  expect(list.textContent).toContain("等级上限与成长说明");
  stop.abort();
});

it("offers further reading only for related titles with a compatible edition", async () => {
  const id = "onimusha-guide";
  const guide = { ...book, id, scope: "excerpt" as const, release: { game: "eldenring", dataset: id, release: "1" } };
  const items = ["初始职业与能力值", "机关马", "界面常显设置", "开局装备"].map((name, i) => ({
    id: "er:mechanic:onimusha-guide-rule-" + i, type: "mechanic", name,
  }));
  const details = items.map(item => ({
    status: "found", build_id: page.build_id, dataset_id: id,
    entry: {
      ...summary, entity_id: item.id, name_zh: item.name, subcategory: "mod_guide",
      availability: "available", mod_item: {},
    },
    sections: [{ kind: "overview", availability: "available" }],
    mod_item: {
      summary_zh: item.name,
      facts: item.name === "开局装备" ? [{ label_zh: "职业限制", value_zh: "仅限初始职业" }] : [],
    },
  }));
  const entries = new Map(details.slice(0, 3).map(record => [record.entry.entity_id, record.entry]));
  const related = details[3]!;
  const entryDetail = vi.fn().mockResolvedValue(related);
  const api = {
    datasetId: id,
    catalog: async () => ({ ...page, dataset_id: id, items: items.slice(0, entries.size), total: entries.size }),
    entrySummaries: async () => entries, entryDetail,
  } as unknown as ApiClient;
  const stop = new AbortController();
  const content = document.createElement("article");
  content.dataset.dataset = id;
  content.innerHTML = '<div class="detail-sections"><section class="guide-profile" data-section-kind="overview"></section></div>';
  const mount = () => mountModRules({
    api, book: guide, content, signal: stop.signal, detail: details[0] as unknown as EntryDetailResponse,
  });
  await mount();
  expect(entryDetail).not.toHaveBeenCalled();
  expect(content.querySelector(".mod-rules")).toBeNull();
  entries.set(related.entry.entity_id, {
    ...related.entry, mod_item: { source_version: { label_zh: "适用版本", value_zh: "其他版本" } },
  });
  await mount();
  expect(content.querySelector(".mod-rules")).toBeNull();
  entries.set(related.entry.entity_id, related.entry);
  await mount();
  expect(entryDetail).not.toHaveBeenCalled();
  const panel = content.querySelector<HTMLDetailsElement>("details.mod-rules")!;
  expect(panel.open).toBe(false);
  expect(panel.querySelector("a")).toBeNull();
  panel.open = true;
  await vi.waitFor(() => expect(entryDetail).toHaveBeenCalledOnce());
  expect(entryDetail.mock.calls[0]![0]).toBe(related.entry.entity_id);
  expect(content.querySelector(".mod-rules a")?.textContent).toBe("开局装备");
  expect(content.querySelector(".mod-rules p")?.textContent).toContain("职业限制 · 仅限初始职业");
  expect(panel.textContent).not.toContain("开局与成长");
  panel.open = false;
  panel.open = true;
  await new Promise(resolve => setTimeout(resolve, 10));
  expect(entryDetail).toHaveBeenCalledOnce();
  stop.abort();
});

it("reads matching status mechanics on demand and retries only unavailable titles without mixing editions", async () => {
  const id = "erte-guide";
  const guide = { ...book, id, release: { game: "eldenring", dataset: id, release: "1" } };
  const items = ["中毒后接出血", "冻伤后接雷击", "旧存档武器伤害异常", "敌人隐身与弹反处决异常", "出血与中毒"].map((name, i) => ({
    id: "er:mechanic:erte-guide-topic-" + i, type: "mechanic", name,
  }));
  const records = items.map((item, i) => ({
    status: "found", build_id: page.build_id, dataset_id: id,
    entry: {
      ...summary, entity_id: item.id, name_zh: item.name, subcategory: "mod_guide", availability: "available",
      mod_item: { facts: [{ label_zh: "适用版本", value_zh: "35.2" }] },
    },
    sections: [{ kind: "overview", availability: "available" }],
    mod_item: { summary_zh: item.name, facts: [{
      label_zh: "适用版本", value_zh: i === 4 ? "35.3" : "35.2",
    }, { label_zh: "触发条件编号", value_zh: "17" }, { label_zh: "触发条件", value_zh: "目标先冻伤" }] },
  }));
  let offline = true;
  const entryDetail = vi.fn(async (key: string) => {
    if (offline && key === items[1]!.id) throw new Error("offline");
    return records.find(x => x.entry.entity_id === key);
  });
  const api = {
    datasetId: id,
    catalog: async () => ({ ...page, dataset_id: id, items, total: items.length }),
    entrySummaries: async () => new Map(records.map(record => [record.entry.entity_id, record.entry])),
    entryDetail,
  } as unknown as ApiClient;
  const signal = new AbortController();
  const content = document.createElement("article");
  content.dataset.dataset = id;
  content.innerHTML = '<div class="detail-sections"><section class="guide-profile" data-section-kind="overview"></section></div>';
  document.body.append(content);
  await mountModRules({ api, book: guide, content, signal: signal.signal, detail: records[0] as unknown as EntryDetailResponse });
  const panel = content.querySelector<HTMLDetailsElement>("details.mod-rules")!;
  expect(entryDetail).not.toHaveBeenCalled();
  panel.open = true;
  await vi.waitFor(() => expect(panel.querySelector("button")).not.toBeNull());
  expect(entryDetail).toHaveBeenCalledTimes(2);
  expect(panel.querySelector("a")).toBeNull();
  offline = false;
  panel.querySelector("button")!.click();
  await vi.waitFor(() => expect(panel.querySelector("a")?.textContent).toBe("冻伤后接雷击"));
  expect(entryDetail).toHaveBeenCalledTimes(3);
  expect(panel.querySelectorAll("a")).toHaveLength(1);
  expect(panel.textContent).toContain("35.2");
  expect(panel.textContent).toContain("目标先冻伤");
  expect(panel.textContent).not.toContain("条件编号");
  expect(panel.textContent).not.toContain("35.3");
  expect(panel.textContent).not.toContain("图鉴摘录");
  expect(panel.querySelector("button")).toBeNull();
  expect(document.activeElement).toBe(panel.querySelector("summary"));
  panel.querySelector("a")!.focus();
  const link = panel.querySelector("a")!.cloneNode(true);
  content.append(link);
  await vi.waitFor(() => expect(panel.hidden).toBe(true));
  expect(document.activeElement).toBe(link);
  content.removeChild(link);
  await vi.waitFor(() => expect(panel.hidden).toBe(false));
  expect(panel.querySelector("a")?.textContent).toBe("冻伤后接雷击");
  expect(entryDetail).toHaveBeenCalledTimes(3);
  signal.abort();
});

it("distinguishes a reading pair from a card sharing its URL and reselects only the same edition", () => {
  history.replaceState({ p10Navigation: 52 }, "", "/ui/#/home");
  const ids = [book.id, "the-hollow-throne", "reforged-guide"];
  const options = ids.map(id => {
    const choice = { ...book, id, release: { game: "eldenring", dataset: id, release: "1" } };
    const detail = {
      schema_version: "entry-detail-v1", status: "found", profile: "local-full", dataset_id: id, build_id: "a",
      entry: { ...summary, entity_id: "er:mechanic:" + id + "-guard", availability: "available" }, sections: [],
    } as unknown as EntryDetailResponse;
    return { book: choice, side: readingSide(choice, detail, new URLSearchParams())!, name: row.name };
  });
  const render = () => modReadingPicker({} as ApiClient, ids, options, () => true, () => true)!;
  const picker = render();
  document.body.append(picker);
  const [a, b] = picker.querySelectorAll("select");
  a!.value = book.id;
  b!.value = ids[2]!;
  b!.dispatchEvent(new Event("change"));
  const open = picker.querySelector("a")!;
  document.body.addEventListener("click", event => event.preventDefault(), { once: true });
  open.click();
  const key = open.dataset.homePairKey;
  expect(key).toBeTruthy();
  expect(key).not.toContain("er:");
  history.replaceState({ ...history.state, homeView: { key } }, "");
  expect(savedMechanicPair(true)).toBeUndefined();
  const restored = render();
  expect([...restored.querySelectorAll("select")].map(select => select.value)).toEqual([book.id, ids[2]]);
  expect(restored.querySelector("a")!.dataset.homePairKey).toBe(key);
  options[2]!.side = { ...options[2]!.side, build: "b" };
  expect(render().querySelector("a[href]")).toBeNull();
});
