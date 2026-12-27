import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { QuestChoiceStage, QuestChoiceTopic, RemembranceTopic } from "../api/wiki-topics";
import { setLocale } from "../i18n";
import { resolveRoute } from "../router";
import { mountTopic } from "./page";

const base = { dataset_id: "eldenring", build_id: "v-test", availability: "available" } as const;
const exchange: RemembranceTopic = {
  ...base, id: "remembrances", total: 2, article_total: 3, relation_total: 3,
  items: [{
    entity_id: "er:goods:1", scope: "base", name: "甲追忆", name_en: "First Memory", pending_custom_rewards: 0,
    rewards: [
      { entity_id: "er:weapon:3", name: "斧", name_en: "Axe", scope: "base", entity_type: "weapon",
        acquisitions: [{ member_id: "er:weapon:4", acquisition_id: "p10-shop:10:er:weapon:4",
          requirements: [{ entity_id: "er:goods:1", currency: null, quantity: 1 }, { entity_id: null, currency: "runes", quantity: 2000 }] }] },
      { entity_id: "er:goods:7", name: "魔法", name_en: "Magic", scope: "base", entity_type: "sorcery",
        acquisitions: [{ member_id: "er:goods:7", acquisition_id: "p10-shop:11:er:goods:7",
          requirements: [{ entity_id: "er:goods:1", currency: null, quantity: 1 }] }] },
    ],
  }, {
    entity_id: "er:goods:2", scope: "dlc", name: "乙追忆", name_en: "Second Memory", pending_custom_rewards: 1,
    rewards: [{
      entity_id: "er:weapon:5", name: "剑", name_en: "Blade", scope: "dlc", entity_type: "weapon",
      acquisitions: [{ member_id: "er:weapon:5", acquisition_id: "p10-shop:12:er:weapon:5",
        requirements: [{ entity_id: "er:goods:2", currency: null, quantity: 1 }] }],
    }],
  }],
};

const stage = (index: number): QuestChoiceStage => ({
  stage_id: "er:quest:fork:stage:" + index, display_order: index, evidence_level: "guide",
  title_zh: "阶段" + index, title_en: "Step " + index, recap_zh: null, recap_en: null, next_zh: null, next_en: null,
  warning_zh: index > 1 ? "相同警告" : null, warning_en: null, script_verification_status: "unverified",
});
const choices: QuestChoiceTopic = {
  ...base, id: "quest-choices", total: 1, article_total: 1, relation_total: 2,
  items: [{
    scope: "base_game", quest_id: "er:quest:fork", quest_name: "测试", quest_name_en: "Test",
    characters: [{ entity_id: "er:npc:1", member_id: "er:npc:2", name: "人物", name_en: "Actor" }],
    source: stage(1),
    choices: [
      { target: stage(2), transition_id: "er:quest-transition:t2", kind: "failure", label_zh: "放弃",
        label_en: "Leave", evidence_level: "reviewed_derivation" },
      { target: stage(3), transition_id: "er:quest-transition:t3", kind: "exclusive", label_zh: "继续",
        label_en: "Continue", evidence_level: "guide" },
    ],
  }],
};

type Settings = Parameters<typeof mountTopic>[1];
let stop: (() => void) | undefined;
afterEach(() => {
  stop?.();
  document.body.replaceChildren();
  vi.restoreAllMocks();
  setLocale("zh", false);
});

function setup(data: RemembranceTopic | QuestChoiceTopic = exchange, query = "", overrides: Partial<Settings> = {}) {
  const api = new ApiClient({ mode: "fixture" });
  const list = vi.spyOn(api, "wikiTopics").mockResolvedValue({
    dataset_id: data.dataset_id, build_id: data.build_id, items: [data],
  });
  const read = vi.spyOn(api, "readTopic").mockResolvedValue(data);
  const summaries = vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map());
  const write = vi.fn<Settings["write"]>();
  const openItem = vi.fn<Settings["openItem"]>();
  const settings: Settings = {
    api, topic: data.id, feedback: Promise.resolve(false), query: new URLSearchParams(query),
    openItem, read: () => undefined, write, ...overrides,
  };
  const mount = () => { stop = mountTopic(document.body, settings); };
  return { mount, list, read, write, openItem, summaries, settings, api };
}

function get<T extends HTMLElement = HTMLElement>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) throw new Error("Missing " + selector);
  return element;
}
function filter(selector: string, value: string) {
  const el = get<HTMLInputElement | HTMLSelectElement>(selector);
  el.value = value;
  el.dispatchEvent(new Event(el.tagName === "INPUT" ? "input" : "change"));
}
async function ready() {
  await vi.waitFor(() => expect(document.querySelector(".topic-detail")).not.toBeNull());
}

it("keeps both rewards available but matches type and name on the same reward", async () => {
  const { mount, summaries } = setup();
  mount();
  await ready();
  expect(summaries).toHaveBeenCalledTimes(1);
  expect(summaries).toHaveBeenCalledWith(expect.arrayContaining(["er:goods:1", "er:weapon:3"]), expect.any(AbortSignal), base.build_id);
  filter(".topic-search", "ＡＸＥ");
  expect(document.querySelectorAll(".topic-row")).toHaveLength(1);
  expect(document.querySelectorAll(".topic-option")).toHaveLength(2);
  expect(get(".topic-option.is-match").textContent).toContain("2,000");
  expect(get<HTMLAnchorElement>(".topic-reward a").hash).toBe("#/entry/er%3Aweapon%3A3");
  filter(".topic-kind", "sorcery");
  expect(get(".topic-detail").textContent).toContain("没有符合条件");
  expect(document.querySelector(".topic-option")).toBeNull();
  get(".topic-filters button").click();
  expect(document.querySelectorAll(".topic-row")).toHaveLength(2);
  filter(".topic-scope", "dlc");
  expect(get(".topic-caution").textContent).toContain("1 项定制组合");
  expect(document.querySelectorAll(".topic-acquisition")).toHaveLength(1);
  expect(document.querySelector(".entry-feedback")).toBeNull();
});

it("opens the exact acquisition member, persists its query and restores the same link", async () => {
  const { mount, write, openItem, settings } = setup(exchange, "kind=weapon&q=斧&ignored=private");
  mount();
  await ready();
  const source = get<HTMLAnchorElement>(".topic-acquisition");
  source.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ctrlKey: true }));
  expect(openItem).not.toHaveBeenCalled();
  source.click();
  expect(openItem).toHaveBeenCalledWith(
    "#/entry/er%3Aweapon%3A4?anchor=section-acquisition&record=p10-shop%3A10%3Aer%3Aweapon%3A4&edition=v-test",
    "p10-shop:10:er:weapon:4", base.build_id,
  );
  const [view, hash] = write.mock.calls.at(-1)!;
  const { route } = resolveRoute(hash);
  if (route.kind !== "topic") throw new Error("missing return path");
  expect(route.query.get("pick")).toBe("er:goods:1");
  expect(route.query.get("q")).toBe("斧");
  expect(route.query.has("ignored")).toBe(false);
  stop?.();
  settings.read = () => view;
  settings.query = route.query;
  setLocale("en", false);
  mount();
  await ready();
  expect(get(".topic-reward").textContent).toContain("Axe");
  expect(document.activeElement).toBe(get(".topic-acquisition"));
  expect(get<HTMLSelectElement>(".topic-kind").value).toBe("weapon");
});

it("chooses a deep link on load, moves both ways, and resets invalid lookups", async () => {
  const { mount } = setup(exchange, "pick=er%3Agoods%3A2&scope=other&kind=invalid");
  mount();
  await ready();
  expect(get(".topic-detail h2").textContent).toBe("乙追忆");
  get(".topic-move button:first-child").click();
  expect(get(".topic-detail h2").textContent).toBe("甲追忆");
  get(".topic-move button:last-child").click();
  expect(get<HTMLSelectElement>(".topic-picker").value).toBe("er:goods:2");
  filter(".topic-picker", "er:goods:1");
  expect(get(".topic-row[aria-current]").textContent).toContain("甲追忆");
});

it("links all quest stages to the exact member, keeps shared warnings once, and labels inferences", async () => {
  const { mount } = setup(choices, "kind=failure&q=Actor");
  mount();
  await ready();
  const links = [...document.querySelectorAll<HTMLAnchorElement>(".topic-step-link")];
  expect(links.map(link => link.hash)).toEqual([1, 2, 3].map(n =>
    "#/entry/er%3Anpc%3A2?anchor=quest-stage-er%3Aquest%3Afork%3Astage%3A" + n));
  expect(document.querySelectorAll(".topic-caution")).toHaveLength(1);
  expect(get(".is-match").textContent).toContain("审核推断");
  expect(get(".topic-detail").textContent).toContain("尚未全部通过游戏脚本核实");
  filter(".topic-kind", "exclusive");
  expect(get(".is-match").textContent).toContain("继续");
});

it("binds corrections to the current article with the current build", async () => {
  const { api, mount } = setup(exchange, "scope=dlc", { feedback: Promise.resolve(true) });
  const submit = vi.spyOn(api, "entryFeedback").mockResolvedValue({ receipt_id: "local", status: "submitted" });
  mount();
  await ready();
  get<HTMLTextAreaElement>("[name=feedback-content]").value = "补充本项材料";
  get<HTMLFormElement>(".entry-feedback form").requestSubmit();
  await vi.waitFor(() => expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({ build_id: base.build_id, entity_id: "er:goods:2", content: "补充本项材料" }),
    expect.any(String), expect.any(AbortSignal),
  ));
});

it.each(["different build", "wrong totals", "wrong topic"] as const)("rejects stale content and retries after %s", async mode => {
  const { mount, read } = setup();
  read.mockResolvedValueOnce(mode === "wrong topic" ? choices : { ...exchange,
    ...(mode === "wrong totals" ? { relation_total: 7 } : { build_id: "other" }),
  });
  mount();
  await vi.waitFor(() => expect(get(".topic-title").textContent).toContain("暂时无法读取"));
  expect(document.querySelector(".topic-detail")).toBeNull();
  get(".topic-page button").click();
  await ready();
  expect(read).toHaveBeenCalledTimes(2);
});

it("keeps links without optional icons and does not apply a stale focus after a build change", async () => {
  const { mount, summaries } = setup(exchange, "", { read: () => ({
    id: "remembrances", build: "old", focus: "p10-shop:10:er:weapon:4", selected: "er:goods:1", y: 80, offset: 0,
  }) });
  summaries.mockRejectedValueOnce(new Error("No icons"));
  mount();
  await ready();
  expect(document.activeElement).not.toBe(get(".topic-acquisition"));
  expect(get(".topic-reward .entry-sigil")).toBeTruthy();
});

it("does not fetch withdrawn topics or resume loading after disposal", async () => {
  const { mount, list, read } = setup();
  list.mockResolvedValueOnce({ dataset_id: "eldenring", build_id: base.build_id, items: [] });
  mount();
  await vi.waitFor(() => expect(get(".topic-title").textContent).toContain("暂无可查记录"));
  stop?.();
  mount();
  stop?.();
  await Promise.resolve();
  expect(read).not.toHaveBeenCalled();
});
