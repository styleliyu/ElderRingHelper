import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntrySummaryItem } from "../api/types";
import type { QuestChoiceStage, QuestChoiceTopic, RemembranceTopic } from "../api/wiki-topics";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import { entryHash, resolveRoute } from "../router";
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
  localStorage.removeItem("atlas.recent");
  history.replaceState(null, "", "/ui/#/search");
  delete document.documentElement.dataset.focusModality;
  vi.unstubAllGlobals();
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

it.each(["initial", "scroll", "focus"])("opens the keyboard-linked article unless the reader moved (%s)", async action => {
  const id = "er:weapon:dark-moon-greatsword";
  const detail = fixtureEntryDetail(id);
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
    { id: "eldenring", label: "原版", available: true, capabilities: { reading_collections: true } },
  ] });
  vi.spyOn(api, "wikiCollections").mockResolvedValue({ dataset_id: "eldenring", build_id: detail.build_id, items: [{
    slug: "stars", title: "群星", title_en: "Stars", lead: "阅读", lead_en: "Read", target: 0,
    chapters: [{ label: "月", label_en: "Moon", blurb: "起点", blurb_en: "Start", entries: ["first", id] }],
  }] });
  vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map<string, EntrySummaryItem>([
    ["first", { entity_id: "first", entity_type: "weapon", name_zh: "剑" }],
    [id, detail.entry],
  ]));
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  history.replaceState(null, "", entryHash(id));
  stop = createApp(document.body, { api });
  await vi.dynamicImportSettled();
  await vi.waitFor(() => expect(document.querySelector(".entry-topic-link")).not.toBeNull());
  const related = get<HTMLDetailsElement>(".entry-topics");
  expect(related.open).toBe(false);
  related.querySelector("summary")!.click();
  expect(related.open).toBe(true);
  const link = get(".entry-topic-link");
  link.focus();
  link.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  link.click();
  const main = get("#main-content");
  expect(document.activeElement).toBe(main);
  if (action === "scroll") vi.stubGlobal("scrollY", 80);
  if (action === "focus") get(".lang-toggle").focus();
  await vi.waitFor(() => expect(document.querySelector(".topic-article[aria-current]")).not.toBeNull());
  const picked = get<HTMLAnchorElement>(".topic-article[aria-current]");
  expect(picked.hash).toBe(entryHash(id));
  expect(document.activeElement).toBe(action === "initial" ? picked : action === "scroll" ? main : get(".lang-toggle"));
});

it("keeps both rewards available but matches type and name on the same reward", async () => {
  const { mount, summaries } = setup();
  mount();
  expect(get(".topic-title [role=status]").textContent).toContain("正在读取");
  await ready();
  expect(get(".topic-title").textContent).toBe("追忆兑换表");
  expect(document.querySelector(".topic-title .topic-note")).toBeNull();
  expect(get(".topic-position").role).toBe("status");
  expect(summaries).toHaveBeenCalledTimes(1);
  expect(summaries).toHaveBeenCalledWith(expect.arrayContaining(["er:goods:1", "er:weapon:3"]), expect.any(AbortSignal), base.build_id);
  filter(".topic-search", "ＡＸＥ");
  expect(document.querySelectorAll(".topic-row")).toHaveLength(1);
  expect(document.querySelectorAll(".topic-option")).toHaveLength(2);
  expect(get(".topic-option.is-match").textContent).toContain("2,000");
  expect(get(".topic-option.is-match .topic-costs").textContent).toContain("× 1");
  expect(get(".topic-option.is-match .topic-acquisition").textContent).toBe("兑换方式");
  expect(get<HTMLAnchorElement>(".topic-reward a").hash).toBe("#/entry/er%3Aweapon%3A3");
  filter(".topic-kind", "sorcery");
  expect(get(".topic-detail").textContent).toBe("没有匹配的追忆或奖励");
  expect(document.querySelector(".topic-option")).toBeNull();
  get(".topic-filters button").click();
  expect(document.querySelectorAll(".topic-row")).toHaveLength(2);
  filter(".topic-scope", "dlc");
  expect(get(".topic-caution").textContent).toBe("未核实的定制组合未列入兑换表。");
  expect(get(".topic-caution").textContent).not.toMatch(/\d/);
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
  expect(get(".topic-title").textContent).toBe("Remembrance exchanges");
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

it("keeps the desktop row, narrow picker and history in sync as filters change the row index", async () => {
  const { mount, write } = setup();
  mount();
  await ready();
  expect(write).not.toHaveBeenCalled();
  get(".topic-row:last-child").click();
  const verify = (id: string, count: string) => {
    const [view, hash] = write.mock.calls.at(-1)!;
    expect(view.selected).toBe(id);
    expect(new URLSearchParams(hash.split("?")[1]).get("pick")).toBe(id || null);
    expect(get<HTMLSelectElement>(".topic-picker").value).toBe(id);
    expect(get(".topic-position").textContent).toBe(count);
    expect(document.querySelectorAll(".topic-row[aria-current]")).toHaveLength(id ? 1 : 0);
  };
  verify("er:goods:2", "2 / 2");
  filter(".topic-scope", "dlc");
  verify("er:goods:2", "1 / 1");
  expect(get(".topic-move").hidden).toBe(true);
  filter(".topic-scope", "");
  verify("er:goods:2", "2 / 2");
  expect(get(".topic-move").hidden).toBe(false);
  filter(".topic-search", "missing");
  verify("", "0 / 0");
  expect(get(".topic-index").hidden).toBe(true);
  get(".topic-filters button").click();
  verify("er:goods:1", "1 / 2");
  expect(document.activeElement).toBe(get(".topic-search"));
});

it.each([
  ["zh", exchange, "没有匹配的追忆或奖励"],
  ["en", choices, "No matching records"],
] as const)("announces an empty filter once without repeating the article on reset (%s)", async (locale, data, message) => {
  setLocale(locale, false);
  const { mount, write } = setup(data);
  mount();
  await ready();
  const input = get(".topic-search");
  input.focus();
  const statuses = [...document.querySelectorAll(".topic-page [role=status]")];
  filter(".topic-search", "missing");
  const heading = get(".topic-detail h2");
  expect(heading.textContent).toBe(message);
  const live = statuses.find(el => !el.closest("[hidden]") && el.textContent?.includes(message));
  expect(live?.contains(heading)).toBe(true);
  expect(get(".topic-page").textContent!.split(message)).toHaveLength(2);
  filter(".topic-search", "missing again");
  expect(get(".topic-detail h2")).toBe(heading);
  expect(new URLSearchParams(write.mock.lastCall![1].split("?")[1]).get("q")).toBe("missing again");
  expect(document.activeElement).toBe(input);
  get(".topic-filters button").click();
  expect(live?.childNodes).toHaveLength(0);
  expect(get(".topic-index").hidden).toBe(false);
  expect(get(".topic-page").textContent).not.toContain(message);
  expect(document.activeElement).toBe(input);
});

it.each([false, true])("restores the exact reward preview across languages without overriding a later scroll (%s)", async moved => {
  vi.stubGlobal("innerWidth", 320);
  vi.spyOn(history, "pushState").mockImplementation(() => {});
  const { mount, settings, write } = setup(exchange, "kind=weapon");
  mount();
  await ready();
  filter(".topic-picker", "er:goods:2");
  get(".topic-list").scrollTop = 82;
  vi.stubGlobal("scrollY", 420);
  const reward = '.topic-option [data-preview-id="er:weapon:5"]';
  get(reward).click();
  const [view, hash] = write.mock.calls.at(-1)!;
  expect(view).toMatchObject({ selected: "er:goods:2", offset: 82, y: 420 });
  stop?.();

  vi.stubGlobal("scrollY", 0);
  let reveal!: (visible: boolean) => void;
  settings.feedback = new Promise(resolve => { reveal = resolve; });
  const titlesAtScroll: string[] = [];
  vi.stubGlobal("scrollTo", ({ top = 0 }: ScrollToOptions) => {
    titlesAtScroll.push(get(".topic-title").textContent!);
    vi.stubGlobal("scrollY", Math.min(top, document.querySelector(".entry-feedback") ? 420 : 329));
  });
  settings.query = new URLSearchParams(hash.split("?")[1]);
  settings.read = () => view;
  setLocale("en", false);
  mount();
  await ready();
  expect(get<HTMLSelectElement>(".topic-kind").value).toBe("weapon");
  expect(get(".topic-list").scrollTop).toBe(82);
  expect(document.activeElement).toBe(get(reward));
  expect(titlesAtScroll).toEqual(["Remembrance exchanges"]);
  expect(window.scrollY).toBe(329);
  if (moved) vi.stubGlobal("scrollY", 120);
  reveal(true);
  await Promise.resolve();
  expect(window.scrollY).toBe(moved ? 120 : 420);
});

it("links all quest stages to the exact member, keeps shared warnings once, and labels inferences", async () => {
  const { mount } = setup(choices, "kind=failure&q=Actor");
  mount();
  await ready();
  expect(get(".topic-title").textContent).toBe("人物支线");
  expect(get(".topic-heading small").textContent).toContain("第 1 步");
  const links = [...document.querySelectorAll<HTMLAnchorElement>(".topic-step-link")];
  expect(links.map(link => link.hash)).toEqual([1, 2, 3].map(n =>
    "#/entry/er%3Anpc%3A2?anchor=quest-stage-er%3Aquest%3Afork%3Astage%3A" + n));
  expect([...document.querySelectorAll(".topic-caution")].map(node => node.textContent)).toEqual(["相同警告"]);
  expect(get(".is-match .topic-branch-kind").textContent).toBe("可能错过 · 据攻略推测");
  expect(get(".topic-detail > .topic-note").textContent).toBe("部分选择可能还有其他条件。");
  expect(get(".topic-detail").textContent).not.toContain("游戏内已确认");
  filter(".topic-kind", "exclusive");
  expect(get(".is-match .topic-branch-kind").textContent).toBe("互斥选择 · 攻略记载");
  expect(get(".is-match").textContent).toContain("继续");
});

it("remembers a quest tab departure along with the open condition and current branch filter", async () => {
  const group = choices.items[0]!;
  const data = { ...choices, items: [{ ...group, source: { ...group.source, next_zh: "先取得钥匙" } }] };
  const { api, mount, settings, write } = setup(data, "view=choices", {
    questDirectory: true, from: "#/topic/quest-choices?view=quests&q=人物",
  });
  vi.spyOn(api, "localReader").mockReturnValue(api);
  mount();
  await ready();
  expect(get(".topic-home").textContent).toBe("← 全部支线");
  expect(document.activeElement).toBe(document.body);
  filter(".topic-kind", "exclusive");
  get<HTMLDetailsElement>(".topic-setup").open = true;
  const tab = '.quest-tabs a[href*="items=all"]';
  get(tab).dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const [view, hash] = write.mock.lastCall!;
  expect(view.expanded).toBe(true);
  expect(hash).toContain("kind=exclusive");
  expect(hash).not.toContain("items");
  stop?.();
  settings.query = new URLSearchParams(hash.split("?")[1]);
  settings.read = () => view;
  mount();
  await ready();
  expect(get<HTMLDetailsElement>(".topic-setup").open).toBe(true);
  expect(get<HTMLSelectElement>(".topic-kind").value).toBe("exclusive");
  expect(document.activeElement).toBe(get(tab));
});

it("keeps quest item filters usable after a partial failure and only reloads the missing source", async () => {
  const { api, mount } = setup(choices, "items=all&edition=v-test", { questDirectory: true });
  const empty = { ...base, availability: "empty", total: 0, items: [] };
  vi.spyOn(api, "localReader").mockReturnValue(api);
  const rewards = vi.spyOn(api, "questItems").mockRejectedValueOnce(new Error()).mockResolvedValue(empty);
  const text = vi.spyOn(api, "questTextItems").mockResolvedValue(empty);
  mount();
  await vi.waitFor(() => expect(document.querySelector(".quest-items__status button")).toBeTruthy());
  filter(".quest-items__search", "海妲");
  const retry = get<HTMLButtonElement>(".quest-items__status button");
  retry.focus();
  retry.click();
  expect(document.activeElement).toBe(get(".quest-items__search"));
  await vi.waitFor(() => expect(get(".quest-items__status").textContent).toContain("未找到"));
  expect(get<HTMLInputElement>(".quest-items__search").value).toBe("海妲");
  expect(rewards).toHaveBeenCalledTimes(2);
  expect(text).toHaveBeenCalledTimes(1);
});

it("keeps a quest item search and returns to its tab after leaving the items panel", async () => {
  const { api, mount, write, settings } = setup(choices, "items=all&edition=v-test", {
    questDirectory: true, from: "#/topic/quest-choices?kind=exclusive",
  });
  const empty = { ...base, availability: "empty", total: 0, items: [] };
  vi.spyOn(api, "localReader").mockReturnValue(api);
  vi.spyOn(api, "questItems").mockResolvedValue(empty);
  vi.spyOn(api, "questTextItems").mockResolvedValue(empty);
  mount();
  await vi.waitFor(() => expect(document.querySelector(".quest-items:not([aria-busy])")).toBeTruthy());
  expect(get(".topic-home").textContent).toBe("← 关键选择");
  filter(".quest-items__search", "米莉森");
  const tab = '.quest-tabs a[href*="view=quests"]';
  const scroll = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
  const position = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");
  position.mockReturnValue({ top: 210, height: 44 } as DOMRect);
  get(tab).dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const [view] = write.mock.lastCall!;
  stop?.();
  settings.read = () => view;
  position.mockReturnValue({ top: 252, height: 44 } as DOMRect);
  mount();
  await vi.waitFor(() => expect(document.querySelector(".quest-items:not([aria-busy])")).toBeTruthy());
  expect(get<HTMLInputElement>(".quest-items__search").value).toBe("米莉森");
  expect(document.activeElement).toBe(get(tab));
  expect(scroll).toHaveBeenCalledWith({ top: 42, behavior: "instant" });
});

it("reopens the conditions before restoring a quest branch, without sharing them in the URL", async () => {
  const group = choices.items[0]!;
  const data = { ...choices, items: [{ ...group, source: { ...group.source, next_zh: "先取得钥匙", next_en: "Get the key" } }] };
  const { mount, settings, write } = setup(data, "kind=failure");
  mount();
  await ready();
  get<HTMLDetailsElement>(".topic-setup").open = true;
  const branch = ".topic-branches .topic-step-link";
  get(branch).dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const [view, hash] = write.mock.calls.at(-1)!;
  expect(hash).toBe("#/topic/quest-choices?kind=failure&pick=" + encodeURIComponent(group.source.stage_id));
  stop?.();
  settings.read = () => view;
  settings.query = new URLSearchParams(hash.split("?")[1]);
  setLocale("en", false);
  mount();
  await ready();
  expect(get<HTMLDetailsElement>(".topic-setup").open).toBe(true);
  expect(document.activeElement).toBe(get(branch));
  stop?.();
  settings.read = () => ({ ...view, build: "old" });
  mount();
  await ready();
  expect(get<HTMLDetailsElement>(".topic-setup").open).toBe(false);
  expect(document.activeElement).not.toBe(get(branch));
});

it("keeps the list offset on a toolbar return and respects a new focus while loading", async () => {
  let save: ((locale?: boolean) => void) | undefined;
  const { mount, settings, write } = setup(exchange, "kind=weapon", { onPosition: fn => { save = fn; } });
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  mount();
  await ready();
  filter(".topic-picker", "er:goods:2");
  const hash = write.mock.calls.at(-1)![1];
  history.replaceState({}, "", hash);
  get(".topic-list").scrollTop = 82;
  vi.stubGlobal("scrollY", 320);
  save?.();
  const [view, savedHash] = write.mock.calls.at(-1)!;
  expect(savedHash).toBe(hash);
  expect(view).toMatchObject({ toolbar: "library", selected: "er:goods:2", offset: 82, y: 320 });
  stop?.();
  write.mockClear();
  save?.(true);
  expect(write).not.toHaveBeenCalled();

  settings.query = new URLSearchParams(hash.split("?")[1]);
  settings.read = () => view;
  vi.stubGlobal("scrollY", 0);
  mount();
  await ready();
  expect(get(".topic-list").scrollTop).toBe(82);
  expect(scroll).toHaveBeenCalledWith({ top: 320, behavior: "instant" });
  stop?.();
  scroll.mockClear();
  mount();
  const input = document.body.appendChild(document.createElement("input"));
  input.focus();
  await ready();
  expect(document.activeElement).toBe(input);
  expect(scroll).not.toHaveBeenCalled();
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
  await vi.waitFor(() => expect(get(".topic-title").textContent).toContain("专题暂时无法打开。"));
  expect(document.querySelector(".topic-detail")).toBeNull();
  get(".topic-page button").click();
  await ready();
  expect(read).toHaveBeenCalledTimes(2);
  expect(document.querySelector(".topic-title [role=status]")).toBeNull();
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
  await vi.waitFor(() => expect(get(".topic-title").textContent).toContain("当前版本暂无相关内容。"));
  stop?.();
  mount();
  stop?.();
  await Promise.resolve();
  expect(read).not.toHaveBeenCalled();
});
