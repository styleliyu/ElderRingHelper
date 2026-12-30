import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { GuideLink } from "../api/types";
import { guideEquipment } from "./mod-equipment-guide";
import type { ModView } from "./mod-equipment-table";

const owner = "autumn-guide";
const id = (part: string) => "er:weapon:" + owner + "-" + part;
const edge = (part: string, back = false): GuideLink => ({
  entity_id: id(part), name_zh: "武器" + part, name_en: part, entity_type: "weapon",
  kind: "related", source_type: "mod_guide", direction: back ? "incoming" : "outgoing",
  evidence_id: id("one"), evidence_zh: "同类装备", evidence_en: "Related",
  qualifier_zh: null, qualifier_en: null,
});

function detail(part: string) {
  const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  Object.assign(response.entry, { entity_type: "weapon", entity_id: id(part), name_zh: "武器" + part });
  response.guide_links = part === "one" ? [edge("two"), edge("three")] : [edge("one", true)];
  response.mod_item = {
    summary_zh: "装备", summary_en: "Gear", sources: [{ url: "#", revision: "1", locator: "a" }],
    facts: [{ label_zh: "要求", label_en: "Needs", value_zh: "力气 10", value_en: "Strength 10" }],
  };
  response.mod_stats = { "requirements.strength": 10 };
  return response;
}

function mount(state: ModView, entryDetail: ReturnType<typeof vi.fn>) {
  const host = document.createElement("div");
  document.body.replaceChildren(host);
  const api = { datasetId: owner, entryDetail } as unknown as ApiClient;
  const controller = new AbortController();
  guideEquipment(host, detail("one"), api, "guide", controller.signal,
    () => !controller.signal.aborted, state, vi.fn());
  return { controller, select: document.querySelector<HTMLSelectElement>(".mod-guide-equipment select")! };
}

afterEach(() => { document.body.replaceChildren(); });

it("restores the selected related item and retries only that item while retaining focus", async () => {
  const read = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(detail("three"));
  const { select } = mount({ open: true, points: true, related: id("three") }, read);
  const panel = document.querySelector<HTMLDetailsElement>(".mod-guide-equipment")!;
  expect(panel.open).toBe(true);
  expect(select.value).toBe(id("three"));
  expect(document.querySelector<HTMLDetailsElement>(".mod-points")?.open).toBe(true);
  await vi.waitFor(() => expect(panel.textContent).toContain("重试"));
  panel.querySelector("button")!.click();
  await vi.waitFor(() => expect(panel.querySelector(".mod-side-by-side a")?.textContent).toBe("武器three"));
  expect(document.activeElement).toBe(select);
  expect(read.mock.calls.map(args => args[0])).toEqual([id("three"), id("three")]);
});

it("ignores a stale response and an invalid selection, and never compares mismatched versions", async () => {
  let release!: (result: ReturnType<typeof detail>) => void;
  const slow = new Promise<ReturnType<typeof detail>>(resolve => { release = resolve; });
  const read = vi.fn().mockReturnValueOnce(slow).mockResolvedValueOnce(detail("three"))
    .mockResolvedValueOnce({ ...detail("two"), build_id: "other" });
  const state = { open: true, related: id("unknown") };
  const { select } = mount(state, read);
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(1));
  expect(select.value).toBe(id("two"));
  select.value = id("three");
  select.dispatchEvent(new Event("change"));
  expect(state.related).toBe(id("three"));
  release(detail("two"));
  await vi.waitFor(() => expect(document.querySelector(".mod-side-by-side a")?.textContent).toBe("武器three"));
  expect(read.mock.calls[0]![2].aborted).toBe(true);
  select.value = id("two");
  select.dispatchEvent(new Event("change"));
  await vi.waitFor(() => expect(document.querySelector(".mod-guide-equipment")?.textContent).toContain("暂无对照"));
  expect(document.querySelector(".mod-side-by-side")).toBeNull();
});
