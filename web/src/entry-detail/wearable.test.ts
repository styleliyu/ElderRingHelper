import { expect, it, onTestFinished, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import type { WearableItem } from "../api/wearable-effects";
import { mountWearable } from "./wearable";

const version = "1.17.1";
const book: DatasetChoice = {
  id: "eldenring", label: "游戏原版", available: true,
  release: { game: "eldenring", dataset: "eldenring", release: version },
  capabilities: { entry_links: true, weapon_matrix: true, detail: true },
};
const context = { game_version: version, context: "shared" as const };
const source_refs = [{ kind: "fact" as const, source_id: "local_regulation", game_version: version,
  revision: "sha256:" + "a".repeat(64) }];
const detail: EntryDetailResponse = {
  schema_version: "entry-detail-v1", profile: "local-full", status: "found", build_id: "current", data_version: "edition",
  entry: { entity_id: "er:accessory:1231", entity_type: "talisman", detail_kind: "talisman", availability: "available",
    name_zh: "测试护符", name_en: null, is_dlc: false, subcategory: "talisman", aliases: [] },
  links: { self: "", legacy_entity: "" },
  sections: [{ kind: "equipment", availability: "available", context, source_refs,
    data: { equipment_type: "talisman", stats: [{ ...context, source_refs }] } }],
};

function setup() {
  const api = new ApiClient({ datasetId: book.id });
  vi.spyOn(api, "localReader").mockReturnValue(api);
  const request = vi.spyOn(api, "wearableEffects").mockRejectedValueOnce(new Error("offline"));
  const controller = new AbortController();
  const root = document.createElement("div");
  root.innerHTML = '<div class="entry-heading-text"><div class="entry-scalar-strip">重量 0.9</div></div>';
  document.body.append(root);
  onTestFinished(() => { controller.abort(); root.remove(); });
  const tryOn = vi.fn();
  const mount = (source = book, updateLayout?: (run: () => void) => void) =>
    mountWearable(root, { api, detail, signal: controller.signal, book: source, tryOn, updateLayout });
  return { root, request, mount, tryOn, controller };
}

it.each(["正常", "首屏离开", "重试离开"])("按压期间照常读取，松手时仅更新当前页（%s）", async mode => {
  const { root, request, mount, controller, tryOn } = setup();
  const queue: (() => void)[] = [];
  const release = () => queue.splice(0).forEach(run => run());
  await mount(book, run => queue.push(run));
  expect(request).toHaveBeenCalledTimes(1);
  expect(root.querySelector(".wearable-strip, .wearable-facts")).toBeNull();
  if (mode === "首屏离开") controller.abort();
  release();
  if (mode === "首屏离开") {
    expect(root.querySelector(".wearable-strip, .wearable-facts")).toBeNull();
    return;
  }
  const retry = root.querySelector<HTMLButtonElement>(".wearable-facts button")!;
  retry.focus();
  request.mockResolvedValueOnce(new Map());
  retry.click();
  retry.click();
  expect(request).toHaveBeenCalledTimes(2);
  await vi.waitFor(() => expect(queue).toHaveLength(2));
  expect(retry.isConnected).toBe(true);
  expect(document.activeElement).toBe(retry);
  if (mode === "重试离开") controller.abort();
  release();
  expect(retry.isConnected).toBe(mode === "重试离开");
  expect(document.activeElement).toBe(mode === "重试离开" ? retry : root.querySelector(".wearable-try"));
  expect(tryOn).not.toHaveBeenCalled();
});

it.each([false, true])("重试期间保留护符效果位置，玩家已移开焦点时不抢回（%s）", async moved => {
  const { root, request, mount, tryOn } = setup();
  let finish!: (items: Map<string, WearableItem>) => void;
  request.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
  await mount();
  const trial = root.querySelector<HTMLButtonElement>(".wearable-try")!;
  const notice = root.querySelector<HTMLElement>(".wearable-facts")!;
  const reveal = trial.scrollIntoView = vi.fn();
  Object.defineProperty(notice, "offsetHeight", { value: 44 });
  notice.querySelector("button")!.click();
  expect(notice.isConnected).toBe(true);
  expect(notice.style.minHeight).toBe("44px");
  expect(notice.textContent).toContain("正在读取装备效果");
  expect(notice.querySelector("button")).toBeNull();
  expect(document.activeElement).toBe(notice);
  expect(tryOn).not.toHaveBeenCalled();
  if (moved) trial.focus();
  finish(new Map());
  await vi.waitFor(() => expect(notice.isConnected).toBe(false));
  expect(document.activeElement).toBe(trial);
  expect(reveal).toHaveBeenCalledTimes(moved ? 0 : 1);
  expect(request).toHaveBeenCalledTimes(2);
  expect(root.querySelector(".wearable-facts")).toBeNull();
  trial.click();
  expect(tryOn).toHaveBeenCalledExactlyOnceWith(detail.entry.entity_id);
});

it("本库未开放装备资料时不挂载试配空行", async () => {
  const { root, request, mount } = setup();
  await mount({ ...book, capabilities: { ...book.capabilities, entry_links: false } });
  await mount({ ...book, release: undefined, version });
  expect(root.querySelector(".wearable-strip, .wearable-facts, .wearable-try")).toBeNull();
  expect(root.textContent).toBe("重量 0.9");
  expect(request).not.toHaveBeenCalled();
});

it("等待护符效果重试时向下滚动，迟到结果不把视口拉回已被目录挡住的按钮", async () => {
  const { root, request, mount } = setup();
  request.mockResolvedValueOnce(new Map());
  await mount();
  const notice = root.querySelector<HTMLElement>(".wearable-facts")!;
  const trial = root.querySelector<HTMLButtonElement>(".wearable-try")!;
  const reveal = trial.scrollIntoView = vi.fn();
  notice.style.scrollMarginTop = "117px";
  vi.spyOn(notice, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 48, 100, 44));
  const height = vi.spyOn(document.documentElement, "scrollHeight", "get").mockReturnValueOnce(1300).mockReturnValue(1422);
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  onTestFinished(() => { height.mockRestore(); scroll.mockRestore(); });
  notice.querySelector("button")!.click();
  expect(document.activeElement).toBe(notice);
  await vi.waitFor(() => expect(notice.isConnected).toBe(false));
  expect(document.activeElement).not.toBe(trial);
  expect(reveal).not.toHaveBeenCalled();
  expect(scroll).toHaveBeenCalledExactlyOnceWith({ top: 122, behavior: "instant" });
});
