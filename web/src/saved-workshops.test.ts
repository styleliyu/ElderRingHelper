import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntrySummaryItem } from "./api/types";
import { workshopPrefix } from "./entry-detail/workshop-plans";
import { handPlans, planChoices } from "./saved-loadout-plans";
import { mountSavedWorkshops } from "./saved-workshops";

const book = {
  id: "eldenring", available: true, version: "1.17.1", label: "原版",
  capabilities: { weapon_matrix: true, entry_links: true },
} as DatasetChoice;
const build = "sample";
const base = {
  id: "er:weapon:3000000", title: "旧记录", affinity: "heavy", level: 12,
  ash: "er:gem:10000", coating: "er:goods:1400",
};

function saved() {
  const key = workshopPrefix(build);
  localStorage.setItem(key + "er:weapon:5", "{");
  localStorage.setItem(key + base.id, JSON.stringify([
    { ...base, points: { strength: 24 } }, { ...base, points: { strength: 31 } },
    { ...base, points: { strength: 100 } },
  ]));
  const summary = (entity_id: string, entity_type: string, name_zh: string): EntrySummaryItem =>
    ({ entity_id, entity_type, name_zh, name_en: null });
  return new Map([
    [base.id, summary(base.id, "weapon", "混种大剑")], [base.ash, summary(base.ash, "ash_of_war", "狮子斩")],
    [base.coating, summary(base.coating, "consumable", "火油脂")],
  ]);
}

afterEach(() => {
  document.body.replaceChildren();
  localStorage.clear();
});

it("keeps distinct workshop profiles, retries a failed summary and lists one loadout option without copying points", async () => {
  const controller = new AbortController();
  const summaries = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue(saved());
  const api = { datasetId: book.id, entrySummaries: summaries } as unknown as ApiClient;
  const host = document.createElement("div");
  host.dataset.restore = "";
  document.body.append(host);
  mountSavedWorkshops(host, api, book, build, controller.signal);
  await vi.waitFor(() => expect(host.querySelector("button")?.textContent).toBe("重试"));
  host.querySelector("button")!.click();
  await vi.waitFor(() => expect(host.querySelectorAll("a")).toHaveLength(2));
  expect(document.activeElement).toBe(host.querySelector("summary"));
  const links = [...host.querySelectorAll("a")];
  expect(links.map(link => link.querySelector("small")?.textContent)).toEqual(["力量 24", "力量 31"]);
  expect(links[0]!.hash).toBe(links[1]!.hash);
  expect(links[0]!.dataset.saved).not.toBe(links[1]!.dataset.saved);
  expect(links[0]!.dataset.saved).not.toContain("strength");
  const plans = handPlans(build);
  expect(plans.size).toBe(1);
  const choices = await planChoices(api, plans, build, controller.signal);
  expect([...choices.values()][0]?.option).toBe("混种大剑 · 厚重 +12 · 狮子斩 · 火油脂");
  expect([...plans.values()][0]).not.toHaveProperty("points");
  controller.abort();
});

it("rejects summaries with a mismatched record type in both workshop and loadout views", async () => {
  const controller = new AbortController();
  const names = saved();
  names.get(base.ash)!.entity_type = "skill";
  const api = { datasetId: book.id, entrySummaries: vi.fn().mockResolvedValue(names) } as unknown as ApiClient;
  const host = document.createElement("main");
  document.body.append(host);
  mountSavedWorkshops(host, api, book, build, controller.signal);
  host.querySelector("summary")!.click();
  await vi.waitFor(() => expect(host.textContent).toContain("当前版本没有可打开的记录"));
  expect(host.querySelector("a")).toBeNull();
  const choices = await planChoices(api, handPlans(build), build, controller.signal);
  expect(choices.size).toBe(0);
  controller.abort();
});
