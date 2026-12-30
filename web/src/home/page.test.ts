import { afterEach, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, EntrySummaryItem } from "../api/types";
import { createApp } from "../app";
import { libraryTools } from "../atlas-header";
import { setLocale } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { mountHome } from "./page";
import { homePosition } from "./position";
import { forgetVisits, readingLink, recentVisits, recordVisit } from "./reading";

const choice: DatasetChoice = {
  id: "eldenring", label: "游戏原版", available: true, scope: "snapshot", capabilities: { detail: true },
  release: { game: "eldenring", dataset: "eldenring", release: "1.17.1" },
  catalog_summary: {
    total: 9, illustrated: 3, category_counts: { weapons: 4, armor: 0 }, type_counts: { weapon: 4 },
    facets: {}, numeric_fields: {}, category_labels: {}, mod_diff_applicable: false,
  },
};
let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
  localStorage.clear();
  history.replaceState(null, "", "/ui/#/search");
  setLocale("zh", false);
});

it("routes a bare visit through the Wiki home, then mounts search on submit", async () => {
  history.replaceState(null, "", "/ui/");
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: choice.id, datasets: [choice] });
  dispose = createApp(document.body, { api });
  await vi.waitFor(() => expect(document.querySelector(".wiki-home")).not.toBeNull());
  expect(location.hash).toBe("#/home");
  expect(document.querySelector(".brand")?.getAttribute("href")).toBe("#/home");
  expect(document.querySelector("h1")?.textContent).toBe("艾尔登法环");
  expect(document.querySelector(".wiki-home__edition p")?.textContent).toBe("原版图鉴 · 1.17.1");
  expect(document.querySelector('.wiki-home__edition button[aria-haspopup="dialog"]')?.textContent).toBe("收录范围");
  expect(document.querySelector('.wiki-home a[href="#/search?category=weapons"]')?.textContent).toBe("武器");
  expect(document.querySelector(".wiki-directory")?.textContent).not.toMatch(/\d/);
  expect(document.querySelector(".wiki-directory [title],.wiki-directory [aria-label*='条']")).toBeNull();
  expect(document.querySelector(".wiki-home__directory li small")).toBeNull();
  expect(document.querySelector('.wiki-home a[href*="category=armor"]')).toBeNull();
  const input = document.querySelector<HTMLInputElement>(".wiki-home input")!;
  expect(input.form?.getAttribute("role")).toBe("search");
  expect(input.placeholder).toBe("名称或描述");
  expect(input.ariaDescription).toBe("词条名称或描述");
  expect(input.getAttribute("aria-keyshortcuts")).toBe("/");
  expect(input.form?.querySelector("kbd")?.getAttribute("aria-hidden")).toBe("true");
  document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "/", bubbles: true }));
  expect(document.activeElement).toBe(input);
  input.value = "Moon +12";
  input.form!.requestSubmit();
  expect(location.hash).toBe("#/search?q=Moon+%2B12");
  expect(document.querySelector(".wiki-home")).toBeNull();
  await vi.waitFor(() => expect(document.querySelector(".result-link")).not.toBeNull());
});

it("keeps the index at one link per category and moves dataset tools out of the search area", async () => {
  const base = { ...choice, capabilities: { catalog: true, detail: true, entry_links: true }, catalog_summary: {
    ...choice.catalog_summary!, category_counts: { weapons: 4, spells: 2, items: 3 },
    type_counts: { weapon: 2, shield: 1, ammo: 1, sorcery: 1, incantation: 1, material: 2, consumable: 1 },
  } };
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: base.id, datasets: [base] });
  history.replaceState(null, "", "/ui/#/home");
  dispose = createApp(document.body, { api });
  await vi.waitFor(() => expect(document.querySelector('.header-menu a[href="#/boss-resistances"]')).not.toBeNull());
  expect(document.querySelector(".wiki-home__tools a")).toBeNull();
  const rows = [...document.querySelectorAll(".wiki-directory li")];
  expect(rows.length).toBeGreaterThanOrEqual(3);
  for (const row of rows) expect(row.querySelectorAll("a")).toHaveLength(1);
});

it("only offers replacements for a selected, readable Onimusha library", () => {
  const capabilities = { catalog: true, detail: true, mod_replacements: true };
  const mod: DatasetChoice = { ...choice, id: "onimusha-guide", scope: "excerpt", capabilities,
    release: { game: "eldenring", dataset: "onimusha-guide", release: "1" } };
  const registry = [{ ...choice, capabilities }, mod];
  const links = (ids: string[], local = true) => libraryTools(registry, ids, local).map(a => a.hash);
  expect(links([choice.id])).toEqual([]);
  expect(links([mod.id])).toEqual(["#/mod-replacements"]);
  expect(links([mod.id, choice.id])).toEqual(["#/mod-replacements"]);
  expect(links([mod.id], false)).toEqual([]);
  mod.available = false;
  expect(links([mod.id])).toEqual([]);
});

function follow(source: Element, options: MouseEventInit = {}) {
  document.body.addEventListener("click", event => event.preventDefault(), { once: true });
  source.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ...options }));
}

it("restores the selected Mod index row even if the same entry is recommended above it", async () => {
  history.replaceState({ p10Navigation: 7 }, "", "/ui/?dataset=convergence#/home");
  const home = document.createElement("main");
  document.body.append(home);
  const controller = new AbortController();
  dispose = () => controller.abort();
  const mount = () => {
    home.innerHTML = '<input><section class="mod-mechanics-shelf"><a href="#/entry/er%3Amechanic%3Aone">推荐</a>'
      + '<details open class="mechanics-directory"><a href="#/entry/er%3Amechanic%3Aone">完整目录</a></details></section>';
    homePosition(home, home.querySelector("input")!, controller.signal);
    return home.querySelector<HTMLAnchorElement>(".mechanics-directory a")!;
  };
  follow(mount());
  controller.abort();
  const next = new AbortController();
  dispose = () => next.abort();
  homePosition(home, home.querySelector("input")!, next.signal);
  await Promise.resolve();
  expect(document.activeElement).toBe(home.querySelector(".mechanics-directory a"));
});

it("keeps links inside nested dialogs out of the home history entry", () => {
  history.replaceState({ p10Navigation: 7 }, "", "/ui/#/home");
  dispose = mountHome(document.body, new ApiClient({ mode: "fixture" }), [choice], [choice.id], vi.fn());
  const directory = document.querySelector(".wiki-home__directory")!;
  follow(directory.querySelector("a")!);
  const saved = history.state;
  const dialog = document.createElement("dialog");
  dialog.open = true;
  dialog.innerHTML = '<a class="icon-lookup__entry" href="#/entry/er%3Aweapon%3A5"><span>刀</span></a>';
  directory.append(dialog);
  follow(dialog.querySelector("span")!);
  expect(history.state).toEqual(saved);
});

it("keeps map and catalog links in order and allows browsing a category missing from one library's summary", () => {
  const mod = { ...choice, id: "convergence", catalog_summary: undefined };
  const base = { ...choice, capabilities: { map_routes: true } };
  const ids = [base.id, mod.id];
  dispose = mountHome(document.body, new ApiClient({ mode: "fixture" }), [base, mod], ids, vi.fn());
  const section = document.querySelector(".wiki-home__directory")!;
  expect([...section.querySelectorAll(".wiki-home__line a")].map(a => a.getAttribute("href")))
    .toEqual([selectionHref(base.id, ids, "#/map"), "#/search"]);
  expect(section.querySelector('a[href*="category=weapons"]')?.textContent).toBe("武器");
  expect(section.querySelector('a[href*="category=armor"]')?.textContent).toBe("防具");
  expect(section.querySelector("li small")).toBeNull();
  expect(document.querySelector(".wiki-home__edition p")?.textContent).not.toContain("篇词条");
});

it("shows the selected library names without adding their catalog sizes or reserving an empty edition row", () => {
  const books = [choice, { ...choice, id: "convergence", label: "法魂" }];
  const ids = books.map(book => book.id);
  const api = new ApiClient({ mode: "fixture" });
  dispose = mountHome(document.body, api, books, ids, vi.fn());
  expect(document.querySelector(".wiki-home__edition p")?.textContent).toBe("游戏原版 · 法魂");
  expect(document.querySelector('.wiki-home a[href*="category=weapons"]')?.textContent).toBe("武器");
  expect(document.querySelector('.wiki-home a[href*="category=armor"]')).toBeNull();
  dispose();
  document.body.replaceChildren();
  dispose = mountHome(document.body, api, [{ ...choice, available: false }], [choice.id], vi.fn());
  expect(document.querySelector(".wiki-home__intro h1")?.textContent).toBe("交界地手记");
  expect(document.querySelector(".wiki-home__edition")).toBeNull();
  expect(document.querySelector(".wiki-home--split")).toBeNull();
});

it("restores the original home link even when a dialog offers the same destination first", async () => {
  const api = new ApiClient({ mode: "fixture" });
  const mount = () => {
    dispose = mountHome(document.body, api, [choice], [choice.id], vi.fn());
    return document.querySelector<HTMLAnchorElement>('.wiki-home__directory a[href*="category=weapons"]')!;
  };
  follow(mount());
  dispose?.();
  document.body.replaceChildren();
  const link = mount();
  const panel = document.createElement("div");
  panel.setAttribute("role", "dialog");
  panel.append(link.cloneNode(true));
  link.before(panel);
  await Promise.resolve();
  expect(document.activeElement).toBe(link);
});

it.each(["ready", "stale", "missing", "offline"])(
  "reserves local recent reading only for matching builds and shows a count only during filtering (%s)", async state => {
    const api = new ApiClient({ mode: "fixture" });
    const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
    const book = { ...choice, capabilities: { detail: true, batch_icon_build: state === "stale" ? "other" : detail.build_id } };
    const items = new Map<string, EntrySummaryItem>();
    for (let i = 1; i <= 6; i++) {
      const item = { ...detail.entry, entity_id: "er:weapon:" + i, name_zh: "长剑" + i };
      items.set(item.entity_id, item);
      recordVisit(choice.id, { ...detail, entry: item }, new URLSearchParams());
    }
    let finish!: () => void;
    vi.spyOn(api, "entrySummaries").mockImplementation(() => new Promise((resolve, reject) => {
      finish = () => state === "offline" ? reject(new Error()) : resolve(state === "ready" ? items : new Map());
    }));
    dispose = mountHome(document.body, api, [book], [choice.id], vi.fn());
    const panel = () => document.querySelector<HTMLElement>(".wiki-home__recent")!;
    expect(panel().hidden).toBe(state === "stale");
    expect(panel().querySelector("a,button")).toBeNull();
    finish();
    if (state !== "ready") {
      await vi.waitFor(() => expect(panel().hidden).toBe(true));
      expect(recentVisits()).toHaveLength(6);
      return;
    }
    await vi.waitFor(() => expect(panel().querySelectorAll("a")).toHaveLength(4));
    const more = panel().querySelector("button")!;
    expect(more.textContent).toBe("全部记录");
    more.click();
    const status = panel().querySelector<HTMLElement>("[role=status]")!;
    const input = panel().querySelector("input")!;
    expect(status.hidden).toBe(true);
    input.dispatchEvent(new Event("compositionstart"));
    input.value = "jian";
    input.dispatchEvent(new InputEvent("input", { isComposing: true }));
    expect(panel().querySelectorAll("a")).toHaveLength(6);
    input.value = "剑2";
    input.dispatchEvent(new Event("compositionend"));
    expect(status.hidden).toBe(false);
    expect(status.textContent).toBe("匹配 1");
    expect(panel().querySelector("a")?.textContent).toContain("长剑2");
  },
);

it.each(["none", "wheel", "touchstart", "keydown", "scroll"])(
  "keeps the category in place as recent reading arrives unless the user intervenes (%s)", async action => {
    history.replaceState({ p10Navigation: 9 }, "", "/ui/#/home");
    const api = new ApiClient({ mode: "fixture" });
    const mount = () => {
      dispose = mountHome(document.body, api, [choice], [choice.id], vi.fn());
      const link = document.querySelector<HTMLAnchorElement>('a[href*="category=weapons"]')!;
      vi.spyOn(link, "getBoundingClientRect").mockImplementation(() => {
        const y = document.querySelector(".wiki-home__recent a") ? 545 : 400;
        return new DOMRect(0, y - window.scrollY, 120, 52);
      });
      return link;
    };
    vi.stubGlobal("scrollY", 230);
    const source = mount().querySelector(".entry-sigil")!;
    follow(source, { ctrlKey: true });
    expect(history.state).toEqual({ p10Navigation: 9 });
    follow(source);
    expect(history.state.p10Navigation).toBe(9);
    expect(location.hash).toBe("#/home");
    dispose?.();
    document.body.replaceChildren();

    const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
    recordVisit(choice.id, detail, new URLSearchParams());
    let finish!: (data: Map<string, EntrySummaryItem>) => void;
    vi.spyOn(api, "entrySummaries").mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    vi.stubGlobal("scrollY", 0);
    vi.stubGlobal("scrollTo", ({ top }: ScrollToOptions) => vi.stubGlobal("scrollY", top));
    const target = mount();
    await Promise.resolve();
    expect(document.activeElement).toBe(target);
    expect(target.getBoundingClientRect().top).toBe(170);
    window.dispatchEvent(new Event("scroll"));
    const input = document.querySelector<HTMLInputElement>("[name=query]")!;
    if (action !== "none") {
      if (action === "scroll") vi.stubGlobal("scrollY", 70);
      window.dispatchEvent(new Event(action));
      input.focus();
    }
    const id = detail.entry.entity_id;
    finish(new Map([[id, { entity_id: id, entity_type: "weapon", name_zh: "暗月大剑" }]]));
    await vi.waitFor(() => expect(document.querySelector(".wiki-home__recent a")).not.toBeNull());
    expect(document.activeElement).toBe(action === "none" ? target : input);
    expect(window.scrollY).toBe(action === "none" ? 375 : action === "scroll" ? 70 : 230);
  },
);

it.each(["click", "no click", "pointercancel", "blur", "unmount"])(
  "keeps the directory stable while holding a link until %s", async end => {
    const api = new ApiClient({ mode: "fixture" });
    const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
    recordVisit(choice.id, detail, new URLSearchParams());
    const entry = detail.entry;
    vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map([[entry.entity_id, entry]]));
    const edition = { dataset_id: "eldenring", build_id: detail.build_id } as const;
    vi.spyOn(api, "wikiCollections").mockResolvedValue({ ...edition, items: [] });
    vi.spyOn(api, "wikiTopics").mockResolvedValue({ ...edition, items: [
      { id: "remembrances", availability: "available", total: 2, article_total: 4, relation_total: 4 },
    ] });
    const book = { ...choice, capabilities: { wiki_topics: true } };
    dispose = mountHome(document.body, api, [book], [book.id], vi.fn());
    const all = document.querySelector<HTMLAnchorElement>('.wiki-home__directory a[href="#/search"]')!;
    const loaded = () => document.querySelectorAll(".wiki-home__recent button, .home-topic");
    const pointer = (type: string) => all.dispatchEvent(new PointerEvent(type, {
      bubbles: true, isPrimary: true, pointerId: 7,
    }));
    pointer("pointerdown");
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(loaded()).toHaveLength(0);
    if (end === "click") {
      pointer("pointerup");
      await Promise.resolve();
      expect(loaded()).toHaveLength(0);
      follow(all, { detail: 1 });
      expect(history.state.homeView.key).toContain("#/search");
    } else if (end === "no click") {
      vi.useFakeTimers();
      try {
        pointer("pointerup");
        pointer("pointerdown");
        vi.runOnlyPendingTimers();
        expect(loaded()).toHaveLength(0);
        pointer("pointerup");
        vi.runOnlyPendingTimers();
      } finally {
        vi.useRealTimers();
      }
    } else if (end === "unmount") {
      dispose();
      follow(all);
    } else {
      window.dispatchEvent(new Event(end));
    }
    await Promise.resolve();
    expect([...loaded()].map(node => node.className)).toEqual(
      end === "unmount" ? [] : ["recent-more", "recent-clear", "home-topic"],
    );
    expect(recentVisits()).toHaveLength(1);
  },
);

function openRecentControls() {
  const manage = document.querySelector<HTMLButtonElement>(".wiki-home__recent .recent-more")!;
  const clear = document.querySelector<HTMLButtonElement>(".wiki-home__recent .recent-clear")!;
  expect(manage.getAttribute("aria-expanded")).toBe("false");
  expect(clear.closest("[hidden]")).not.toBeNull();
  manage.click();
  expect(manage.getAttribute("aria-expanded")).toBe("true");
  expect(clear.closest("[hidden]")).toBeNull();
  return clear;
}

it.each(["pointer", "keyboard"])("rejects a retargeted clear but accepts deliberate %s activation", async method => {
  const { id, detail, mount, links } = recentHome();
  recordVisit(choice.id, detail, new URLSearchParams());
  mount();
  await vi.waitFor(() => expect(links()).toHaveLength(1));
  const clear = openRecentControls();
  expect(recentVisits().map(v => v.id)).toEqual([id]);
  const all = document.querySelector<HTMLAnchorElement>('.wiki-home__directory a[href="#/search"]')!;
  const press = (target: HTMLElement) => {
    for (const type of ["pointerdown", "pointerup"]) {
      target.dispatchEvent(new PointerEvent(type, { bubbles: true, isPrimary: true, pointerId: 1 }));
    }
  };
  press(all);
  clear.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
  clear.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1 }));
  expect(recentVisits().map(v => v.id)).toEqual([id]);
  expect(clear.isConnected).toBe(true);
  if (method === "pointer") {
    press(clear);
    clear.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1 }));
  } else clear.click();
  expect(recentVisits()).toHaveLength(0);
  expect(document.activeElement).toBe(document.querySelector(".wiki-home__query input"));
});

it.each(["en", "zh", "other library"])("restores a category across language changes only in the same scope (%s)", async mode => {
  const mount = (book = choice) => {
    dispose?.();
    document.body.replaceChildren();
    const api = new ApiClient({ mode: "fixture", datasetId: book.id });
    dispose = mountHome(document.body, api, [book], [book.id], vi.fn());
    return document.querySelector<HTMLAnchorElement>('.wiki-home__directory a[href*="category=weapons"]')!;
  };
  setLocale(mode === "zh" ? "en" : "zh", false);
  history.replaceState(null, "", mode === "zh" ? "/ui/?lang=en#/home" : "/ui/#/home");
  follow(mount());
  setLocale(mode === "en" ? "en" : "zh", false);
  const query = mode === "other library" ? "?dataset=convergence" : mode === "en" ? "?lang=en" : "";
  history.replaceState(history.state, "", "/ui/" + query + "#/home");
  const category = mount(mode === "other library" ? { ...choice, id: "convergence" } : choice);
  await Promise.resolve();
  expect(category.textContent).toBe(mode === "en" ? "Weapons" : "武器");
  if (mode === "en") expect(document.querySelector(".wiki-home__edition p")?.textContent).toBe("Base game · 1.17.1");
  expect(document.activeElement).toBe(mode === "other library" ? document.body : category);
});

function topicHome() {
  const api = new ApiClient({ mode: "fixture" });
  const enabled = { ...choice, capabilities: { wiki_topics: true } };
  const edition = { dataset_id: "eldenring", build_id: "base" } as const;
  vi.spyOn(api, "wikiCollections").mockResolvedValue({ ...edition, items: [] });
  vi.spyOn(api, "wikiTopics").mockResolvedValue({ ...edition, items: [
    { id: "remembrances", availability: "available", total: 2, article_total: 4, relation_total: 4 },
  ] });
  return { api, enabled };
}

it.each([false, true])("reserves the topic column before the first paint (multiple libraries: %s)", async multiple => {
  const { api, enabled } = topicHome();
  const books = multiple ? [enabled, { id: "convergence", label: "法魂", available: true }] : [enabled];
  dispose = mountHome(document.body, api, books, books.map(book => book.id), vi.fn());
  const directory = document.querySelector(".wiki-home--split .wiki-directory")!;
  expect(directory).not.toBeNull();
  expect(document.querySelector(".wiki-home__topics[hidden]")?.childElementCount).toBe(0);
  await vi.waitFor(() => expect(document.querySelector(".wiki-home__topics:not([hidden]) .home-topic")).not.toBeNull());
  expect(document.querySelector(".wiki-home--split .wiki-directory")).toBe(directory);
});

it.each(["empty", "failed"])("reclaims the topic column after an %s response without moving a held link", async state => {
  const { api, enabled } = topicHome();
  if (state === "empty") vi.mocked(api.wikiTopics).mockResolvedValue({ dataset_id: "eldenring", build_id: "base", items: [] });
  else vi.mocked(api.wikiTopics).mockRejectedValue(new Error("unavailable"));
  dispose = mountHome(document.body, api, [enabled], [enabled.id], vi.fn());
  const link = document.querySelector(".wiki-home--split .wiki-directory a")!;
  link.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true, pointerId: 7 }));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(document.querySelector(".wiki-home--split .wiki-directory a")).toBe(link);
  window.dispatchEvent(new Event("pointercancel"));
  expect(document.querySelector(".wiki-home--split")).toBeNull();
  expect(document.querySelector(".wiki-home__topics[hidden]")?.childElementCount).toBe(0);
});

it("reserves a column for a Mod index only when mechanics can be available", async () => {
  const book = { id: "convergence", label: "法魂", available: true };
  const api = new ApiClient({ datasetId: book.id, mode: "fixture" });
  const id = "er:mechanic:conv-start";
  const catalog = vi.spyOn(api, "catalog").mockResolvedValue({
    build_id: "mod", total: 1, offset: 0, items: [{ type: "mechanic", id, name: "职业与开局" }],
  });
  vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map([[id, { entity_id: id, entity_type: "mechanic" }]]));
  const empty = { ...book, catalog_summary: { ...choice.catalog_summary!, type_counts: { mechanic: 0 } } };
  dispose = mountHome(document.body, api, [empty], [book.id], vi.fn());
  expect(document.querySelector(".wiki-home--split")).toBeNull();
  dispose();
  document.body.replaceChildren();
  dispose = mountHome(document.body, api, [book], [book.id], vi.fn());
  expect(document.querySelector(".wiki-home--split")).not.toBeNull();
  await vi.waitFor(() => expect(document.querySelector(".wiki-home--split .mod-mechanics__link")?.textContent).toBe("职业与开局"));
  expect(catalog).toHaveBeenCalledOnce();
});

it("keeps a playstyle page and its focused tile on return only in the same edition", async () => {
  history.replaceState({ p10Navigation: 7 }, "", "/ui/#/home");
  const { api, enabled } = topicHome();
  const slugs = ["shield-offense", "whip-tricks", "katanas", "twinblades", "storm-skills"];
  const items = slugs.map((slug, i) => ({
    slug, title: slug, title_en: slug, lead: "导读", lead_en: "Guide", target: 0,
    chapters: [{ label: "起点", label_en: "Start", blurb: "入口", blurb_en: "Intro", entries: ["er:weapon:" + i] }],
  }));
  const group = () => document.querySelector<HTMLSelectElement>(".topic-picks__select")!;
  const tiles = () => [...document.querySelectorAll<HTMLAnchorElement>(".topic-picks__list a")];
  const titles = () => tiles().map(a => a.querySelector("h3")!.textContent);
  const mount = async (build_id: string) => {
    dispose?.();
    document.body.replaceChildren();
    vi.mocked(api.wikiCollections).mockResolvedValue({ dataset_id: "eldenring", build_id, items });
    vi.mocked(api.wikiTopics).mockResolvedValue({ dataset_id: "eldenring", build_id, items: [] });
    dispose = mountHome(document.body, api, [enabled], [enabled.id], vi.fn());
    await vi.waitFor(() => expect(group()).not.toBeNull());
  };
  await mount("one");
  expect(titles()).toEqual(["shield-offense", "storm-skills"]);
  expect(document.querySelector<HTMLAnchorElement>(".topic-picks__title a")!.hash).toBe("#/topic/collections");
  group().value = "melee";
  group().dispatchEvent(new Event("change"));
  expect(titles()).toEqual(slugs.slice(0, 3));
  expect(document.querySelector<HTMLAnchorElement>(".topic-picks__title a")!.hash).toBe("#/topic/collections?group=melee");
  document.querySelector<HTMLButtonElement>('.topic-picks__pages [aria-label="下一页专题"]')!.click();
  expect(titles()).toEqual(["twinblades"]);
  expect(api.wikiCollections).toHaveBeenCalledOnce();
  expect(api.wikiTopics).toHaveBeenCalledOnce();
  follow(tiles()[0]!);
  expect(history.state.p10Navigation).toBe(7);
  await mount("one");
  expect(group().value).toBe("melee");
  expect(titles()).toEqual(["twinblades"]);
  expect(document.activeElement).toBe(tiles()[0]);
  await mount("two");
  expect(group().value).toBe("");
  expect(titles()).toEqual(["shield-offense", "storm-skills"]);
});

it("does not revisit a topic after scrolling back to the top and translating home", async () => {
  const { api, enabled } = topicHome();
  vi.spyOn(api, "datasets").mockResolvedValue({ default: choice.id, datasets: [enabled] });
  history.replaceState({ p10Navigation: 7, homeView: { key: "#/topic/remembrances", top: 140 } }, "", "/ui/#/home");
  vi.stubGlobal("scrollY", 0);
  vi.stubGlobal("scrollTo", ({ top }: ScrollToOptions) => vi.stubGlobal("scrollY", top));
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return this.matches(".home-topic") ? new DOMRect(0, 840 - scrollY, 300, 60) : new DOMRect();
  });
  dispose = createApp(document.body, { api });
  await vi.waitFor(() => expect(window.scrollY).toBe(700));
  expect(document.activeElement).toBe(document.querySelector(".home-topic"));
  window.dispatchEvent(new Event("scroll"));
  expect(history.state.homeView.key).toBe("#/topic/remembrances");
  vi.stubGlobal("scrollY", 0);
  window.dispatchEvent(new Event("scroll"));
  document.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
  await vi.waitFor(() => expect(document.querySelector(".home-topic")?.textContent).toBe("Remembrance exchanges"));
  expect(window.scrollY).toBe(0);
  expect(document.activeElement).not.toBe(document.querySelector(".home-topic"));
  expect(history.state.p10Navigation).toBe(7);
});

it("keeps a newer home destination when a delayed scroll arrives", async () => {
  const key = "#/search?category=weapons";
  history.replaceState({ homeView: { key, top: 0 } }, "", "/ui/#/home");
  dispose = mountHome(document.body, new ApiClient({ mode: "fixture" }), [choice], [choice.id], vi.fn());
  await Promise.resolve();
  expect(document.activeElement).toBe(document.querySelector(`a[href="${key}"]`));
  follow(document.querySelector('.wiki-home__directory a[href="#/search"]')!);
  vi.stubGlobal("scrollY", 40);
  window.dispatchEvent(new Event("scroll"));
  expect(history.state.homeView.key).toBe("#/search");
});

it("waits for the original topic link after changing language and ignores a fresh home history entry", async () => {
  history.replaceState(null, "", "/ui/#/home");
  const { api, enabled } = topicHome();
  const mount = async () => {
    dispose = mountHome(document.body, api, [enabled], [choice.id], vi.fn());
    await vi.waitFor(() => expect(document.querySelector(".home-topic")).not.toBeNull());
    return document.querySelector<HTMLAnchorElement>(".home-topic")!;
  };
  const first = await mount();
  follow(first.querySelector("h3")!);
  const saved = history.state;
  dispose?.();
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/#/home");
  expect(await mount()).not.toBe(document.activeElement);
  dispose?.();
  document.body.replaceChildren();
  setLocale("en", false);
  history.replaceState(saved, "", "/ui/?lang=en#/home");
  const restored = await mount();
  expect(restored).toBe(document.activeElement);
  expect(restored.textContent).toBe("Remembrance exchanges");
});

function recentHome() {
  history.replaceState({ p10Navigation: 9 }, "", "/ui/#/home");
  const api = new ApiClient({ mode: "fixture" });
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  const id = detail.entry.entity_id;
  const other = { ...choice, id: "convergence", label: "法魂" };
  const ids = [choice.id, other.id];
  const summaries = vi.spyOn(ApiClient.prototype, "entrySummaries").mockImplementation(async keys =>
    new Map(keys.map(entity_id => [entity_id, { entity_id, entity_type: "weapon", name_zh: "同名", name_en: "Same" }])));
  const mount = () => {
    dispose?.();
    document.body.replaceChildren();
    dispose = mountHome(document.body, api, [choice, other], ids, vi.fn());
  };
  const links = () => [...document.querySelectorAll<HTMLAnchorElement>(".wiki-home__recent a")];
  const open = async () => {
    recordVisit(choice.id, detail, new URLSearchParams("upgrade=4"));
    mount();
    await vi.waitFor(() => expect(links()).toHaveLength(1));
    const source = links()[0]!;
    vi.spyOn(source, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 160, 180, 54));
    follow(source.querySelector("small")!);
    expect(history.state.p10Navigation).toBe(9);
    return source.href;
  };
  return { detail, id, ids, other, summaries, open, mount, links };
}

it.each([403, 408, 429, 503])("only retries a temporary history error, once per request (%s)", async status => {
  const { detail, id, summaries, mount, links } = recentHome();
  recordVisit(choice.id, detail, new URLSearchParams());
  summaries.mockRejectedValueOnce(new ApiClientError("failed", "http", status));
  mount();
  const retry = () => document.querySelector<HTMLButtonElement>(".wiki-home__recent > button");
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(recentVisits()).toHaveLength(1);
  expect(links()).toHaveLength(0);
  if (status === 403) {
    expect(retry()).toBeNull();
    expect(document.querySelector<HTMLElement>(".wiki-home__recent")!.hidden).toBe(true);
    return;
  }
  const action = retry()!;
  expect(action.textContent).toBe("重新加载阅读记录");
  action.focus();
  summaries.mockRejectedValueOnce(new ApiClientError("offline", "network"));
  action.click();
  action.click();
  expect(summaries).toHaveBeenCalledTimes(2);
  await vi.waitFor(() => expect(action.ariaDisabled).toBeNull());
  expect(document.activeElement).toBe(action);
  action.click();
  await vi.waitFor(() => expect(links()).toHaveLength(1));
  expect(retry()).toBeNull();
  expect(links()[0]!.hash).toContain(encodeURIComponent(id));
  expect(document.activeElement).toBe(links()[0]);
});

it("retries only the missing library and preserves an active filter and held link", async () => {
  const { detail, summaries, mount, links, other } = recentHome();
  recordVisit(choice.id, detail, new URLSearchParams());
  recordVisit(choice.id, { ...detail, entry: { ...detail.entry, entity_id: "er:weapon:98" } }, new URLSearchParams());
  recordVisit(other.id, { ...detail, entry: { ...detail.entry, entity_id: "er:weapon:99" } }, new URLSearchParams());
  const read = summaries.getMockImplementation()!;
  summaries.mockImplementationOnce(read).mockRejectedValueOnce(new ApiClientError("network", "network"));
  mount();
  await vi.waitFor(() => expect(links()).toHaveLength(2));
  document.querySelector<HTMLButtonElement>(".recent-more")!.click();
  const filter = document.querySelector<HTMLInputElement>(".recent-filter input")!;
  filter.value = "同名";
  filter.dispatchEvent(new Event("input"));
  document.querySelector<HTMLButtonElement>(".wiki-home__recent > button")!.click();
  const held = links()[1]!;
  held.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true, pointerId: 2 }));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(links()[1]).toBe(held);
  window.dispatchEvent(new Event("pointercancel"));
  expect(summaries).toHaveBeenCalledTimes(3);
  expect(summaries.mock.calls[2]![0]).toEqual(["er:weapon:99"]);
  expect(filter.value).toBe("同名");
  expect(document.activeElement).toBe(filter);
  expect(links()).toHaveLength(3);
});

it("restores the same library, edition and article at its new position with its latest configuration", async () => {
  const { detail, id, ids, other, open, mount, links } = recentHome();
  await open();
  const latest = "context=pve&upgrade=5&affinity=heavy";
  recordVisit(choice.id, detail, new URLSearchParams(latest + "&q=private"));
  recordVisit(other.id, detail, new URLSearchParams("upgrade=4"));
  recordVisit(choice.id, { ...detail, entry: { ...detail.entry, entity_id: "er:weapon:99" } }, new URLSearchParams());
  setLocale("en", false);
  vi.spyOn(HTMLAnchorElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 420, 180, 54));
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  mount();
  await vi.waitFor(() => expect(links()).toHaveLength(3));
  const target = links()[2]!;
  expect(target.getAttribute("href")).toBe(selectionHref(choice.id, ids, entryHash(id) + "?" + latest));
  expect(document.activeElement === target).toBe(true);
  expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 260 }));
});

it.each(["edition", "owner", "article", "focus", "wheel"])(
  "does not redirect focus or scroll when continuing a visit after a change of %s", async change => {
    const { detail, other, open, mount, links } = recentHome();
    const original = await open();
    forgetVisits([choice.id]);
    const next = change === "edition" ? { ...detail, build_id: detail.build_id + "-2" }
      : change === "article" ? { ...detail, entry: { ...detail.entry, entity_id: "er:weapon:99" } } : detail;
    recordVisit(change === "owner" ? other.id : choice.id, next, new URLSearchParams("upgrade=4"));
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    mount();
    if (change === "focus") document.querySelector<HTMLInputElement>("[name=query]")!.focus();
    if (change === "wheel") window.dispatchEvent(new Event("wheel"));
    const active = document.activeElement;
    await vi.waitFor(() => expect(links()).toHaveLength(1));
    if (change === "edition") expect(links()[0]!.href).toBe(original);
    expect(document.activeElement === active).toBe(true);
    expect(scroll).not.toHaveBeenCalled();
  },
);

it("cannot render a second edition's configuration using the same article's current summary", async () => {
  const { id, detail, mount, links, summaries } = recentHome();
  const row = { owner: choice.id, id, build: detail.build_id, config: "upgrade=5" };
  localStorage.setItem("atlas.recent", JSON.stringify([row, { ...row, build: "old", config: "upgrade=4" }]));
  mount();
  await vi.waitFor(() => expect(links().length).toBeGreaterThan(0));
  expect(summaries).toHaveBeenCalledWith([id], expect.any(AbortSignal), detail.build_id);
  expect(links().map(a => a.hash)).toEqual([entryHash(id) + "?upgrade=5"]);
});

it("shows only available topic indexes and keeps history scoped to the exact edition", async () => {
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  recordVisit(choice.id, detail, new URLSearchParams("upgrade=12&affinity=heavy&q=private"));
  const api = new ApiClient();
  const read = vi.spyOn(api, "entrySummaries").mockImplementation(async ids => {
    const found = new Map<string, EntrySummaryItem>();
    for (const id of ids) {
      if (id.includes(":npc:")) continue;
      const type = id.includes(":skill:") ? "skill" : id.includes(":gem:") ? "ash_of_war" : "weapon";
      found.set(id, { entity_id: id, entity_type: type, name_zh: "题名" + id });
    }
    return found;
  });
  vi.spyOn(api, "wikiTopics").mockResolvedValue({
    dataset_id: "eldenring", build_id: detail.build_id,
    items: [
      { id: "remembrances", availability: "available", total: 2, article_total: 4, relation_total: 4 },
      { id: "quest-choices", availability: "empty", total: 0, article_total: 0, relation_total: 0 },
    ],
  });
  const library = vi.spyOn(api, "wikiCollections").mockResolvedValue({
    dataset_id: "eldenring", build_id: detail.build_id, items: [],
  });
  const enabled = { ...choice, capabilities: { ...choice.capabilities, wiki_topics: true, reading_collections: true } };
  dispose = mountHome(document.body, api, [enabled], [choice.id], vi.fn());
  await vi.waitFor(() => expect(document.querySelector(".wiki-home__recent a")).not.toBeNull());
  expect(read).toHaveBeenCalledWith([detail.entry.entity_id], expect.any(AbortSignal), detail.build_id);
  expect(library).toHaveBeenCalledWith(expect.any(AbortSignal), undefined, false);
  expect(document.querySelector<HTMLAnchorElement>(".wiki-home__recent a")?.hash).toContain("upgrade=12&affinity=heavy");
  expect(document.querySelectorAll(".wiki-home__topics a")).toHaveLength(1);
  expect(document.querySelector<HTMLAnchorElement>(".home-topic")?.hash).toBe("#/topic/remembrances");
  expect(document.querySelector(".home-topic")?.textContent).toBe("追忆兑换表");
  expect(document.querySelector(".home-topic small")).toBeNull();
  expect(document.querySelector(".wiki-home__topics")?.textContent).not.toMatch(/战灰适用与质变|米莉森/);
  expect(localStorage.getItem("atlas.recent")).not.toContain("private");
  const clear = openRecentControls();
  expect(recentVisits().map(v => v.id)).toEqual([detail.entry.entity_id]);
  clear.click();
  expect(recentVisits()).toHaveLength(0);
  expect(document.activeElement).toBe(document.querySelector(".wiki-home__query input"));
});

it("loads only public collections and binds their covers to the reading edition", async () => {
  const id = "er:goods:7240";
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({
    dataset_id: "eldenring", build_id: "detail-1", items: [{
      slug: "scarlet-rot", title: "猩红腐败武器与祷告", title_en: "Scarlet Rot Weapons and Incantations",
      lead: "阅读", lead_en: "Read", target: 0,
      chapters: [{ label: "起点", label_en: "Start", blurb: "入口", blurb_en: "Intro", entries: ["er:weapon:3", id] }],
    }],
  }));
  const api = new ApiClient({ fetcher });
  const covers = vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map());
  const reading = { ...choice, capabilities: { reading_collections: true } };
  dispose = mountHome(document.body, api, [reading], [choice.id], vi.fn());
  expect(document.querySelector(".wiki-home--split")).not.toBeNull();
  await vi.waitFor(() => expect(covers).toHaveBeenCalledWith([id], expect.any(AbortSignal), "detail-1"));
  expect(fetcher.mock.calls.map(([path]) => path)).toEqual(["/v1/reading/collections"]);
  expect([...document.querySelectorAll<HTMLAnchorElement>(".wiki-home__topics a")].map(a => a.hash))
    .toEqual(["#/topic/collections", "#/topic/collections?set=scarlet-rot"]);
  expect(document.querySelector(".wiki-home__topics")?.textContent).not.toContain("→");
  expect(document.querySelector(".home-topic .entry-sigil")).toBeNull();
  expect(document.querySelector(".home-topic small")?.textContent).toBe("阅读");
});

it("does not fall back to private indexes when the public edition is empty", async () => {
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({
    dataset_id: "eldenring", build_id: "detail-1", items: [],
  }));
  const api = new ApiClient({ fetcher });
  const library = vi.spyOn(api, "wikiCollections");
  const index = vi.spyOn(api, "wikiTopics");
  const reading = { ...choice, capabilities: { reading_collections: true, wiki_topics: false } };
  dispose = mountHome(document.body, api, [reading], [choice.id], vi.fn());
  await vi.waitFor(() => expect(library).toHaveBeenCalledOnce());
  await expect(library.mock.results[0]?.value).rejects.toMatchObject({ kind: "invalid-response" });
  expect(library).toHaveBeenCalledWith(expect.any(AbortSignal), undefined, true);
  expect(index).not.toHaveBeenCalled();
  await vi.waitFor(() => expect(document.querySelector(".wiki-home--split")).toBeNull());
  expect(fetcher.mock.calls.map(([path]) => path)).toEqual(["/v1/reading/collections"]);
  expect(document.querySelector<HTMLElement>(".wiki-home__topics")!.hidden).toBe(true);
});

it("does not import vanilla topics into a guide, or show an unavailable edition in history", async () => {
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  const guide: DatasetChoice = {
    id: "onimusha-guide", label: "鬼武者", available: true, scope: "excerpt", capabilities: { reading_collections: true },
  };
  recordVisit(choice.id, detail, new URLSearchParams());
  recordVisit(guide.id, detail, new URLSearchParams());
  const api = new ApiClient({ datasetId: guide.id });
  const library = vi.spyOn(api, "wikiCollections");
  const read = vi.spyOn(api, "entrySummaries").mockRejectedValue(new Error("edition unavailable"));
  dispose = mountHome(document.body, api, [guide], [guide.id], vi.fn());
  await vi.waitFor(() => expect(read).toHaveBeenCalledOnce());
  expect(document.querySelector<HTMLElement>(".wiki-home__recent")!.hidden).toBe(true);
  expect(document.querySelector<HTMLElement>(".wiki-home__topics")!.hidden).toBe(true);
  expect(library).not.toHaveBeenCalled();
  forgetVisits([guide.id]);
  expect(recentVisits().map(v => v.owner)).toEqual([choice.id]);
});

it("deduplicates by library, drops replaced builds and ignores malformed browser data", () => {
  localStorage.setItem("atlas.recent", "{}");
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  recordVisit(choice.id, detail, new URLSearchParams("upgrade=4"));
  recordVisit(choice.id, detail, new URLSearchParams("upgrade=5"));
  expect(recentVisits()).toHaveLength(1);
  expect(readingLink(recentVisits()[0]!)).toMatch(/\?upgrade=5$/);
  recordVisit(choice.id, { ...detail, build_id: "new", entry: { ...detail.entry, entity_id: "other" } }, new URLSearchParams());
  expect(recentVisits()).toEqual([{ owner: choice.id, build: "new", id: "other", config: "" }]);
});

const indexed = { ...choice, capabilities: { detail: true, icon_search: true } };
const overlay = { ...indexed, id: "convergence", label: "法魂", label_en: "Convergence" };
const nameOnly = { ...choice, id: "onimusha-guide", label: "鬼武者", capabilities: {
  detail: true, similar_icons: true, visual_search: true, indexed_icon_sources: ["eldenring"],
} };

function imageHome(books: DatasetChoice[], ids = books.map(book => book.id)) {
  const api = new ApiClient({ mode: "fixture", datasetId: ids[0] });
  const upload = vi.spyOn(api, "iconSearch").mockResolvedValue(matches(api.datasetId));
  const navigate = vi.fn();
  const actions = vi.fn((_owner: string) => () => document.createElement("span"));
  dispose = mountHome(document.body, api, books, ids, navigate, {
    entryHref: (owner, id) => selectionHref(owner, ids, entryHash(id)), resultActions: actions,
  });
  return { api, navigate, actions, upload, input: document.querySelector<HTMLInputElement>(".wiki-home [name=query]")!,
    trigger: document.querySelector<HTMLButtonElement>(".wiki-home .icon-trigger") };
}

it.each([[indexed], [indexed, overlay]].map(books => ({ books })))("returns to image search after opening a result ($books.length libraries)", async ({ books }) => {
  const first = imageHome(books);
  first.input.value = "你好";
  first.trigger!.click();
  expect(history.state.homeView.key).toBe("image");
  dispose?.();
  document.body.replaceChildren();
  const back = imageHome(books);
  await Promise.resolve();
  expect(document.activeElement).toBe(back.trigger);
  expect(back.input.value).toBe("你好");
});

it("positions the home lookup button without taking focus from the returned dialog", async () => {
  const mount = () => {
    imageHome([indexed]);
    return document.querySelector<HTMLButtonElement>(".wiki-home__tools > .icon-lookup-trigger")!;
  };
  const opener = mount();
  vi.spyOn(opener, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 265, 120, 44));
  opener.click();
  expect(history.state.homeView).toEqual({ key: "lookup", top: 265 });
  dispose?.();
  document.body.replaceChildren();

  vi.stubGlobal("scrollY", 151);
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const trigger = mount();
  vi.spyOn(trigger, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 114, 120, 44));
  const dialog = document.createElement("dialog");
  dialog.open = true;
  const result = document.createElement("a");
  result.href = "#/entry/er%3Aweapon%3A5";
  dialog.append(result);
  document.body.append(dialog);
  result.focus();
  await Promise.resolve();
  expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 0 }));
  expect(document.activeElement).toBe(result);
});

async function crop(trigger: HTMLButtonElement) {
  const bitmap = { width: 128, height: 128, close: vi.fn() };
  vi.stubGlobal("createImageBitmap", vi.fn().mockResolvedValue(bitmap));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: vi.fn(), fillRect: vi.fn(), strokeRect: vi.fn(),
    getImageData: () => ({ data: new Uint8ClampedArray(224 * 224 * 4) }),
  } as unknown as CanvasRenderingContext2D);
  trigger.click();
  await vi.waitFor(() => expect(document.querySelector("dialog.icon-dialog[open]")).not.toBeNull());
  const dialog = document.querySelector<HTMLDialogElement>("dialog.icon-dialog[open]")!;
  const input = dialog.querySelector<HTMLInputElement>("input[type=file]")!;
  expect(input.form).toBeNull();
  const header = Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10);
  const image = { type: "image/png", size: 128, slice: () => ({ arrayBuffer: async () => header.buffer }) };
  Object.defineProperty(input, "files", { value: [image] });
  input.dispatchEvent(new Event("change", { bubbles: true }));
  const send = dialog.querySelector<HTMLButtonElement>("canvas + button")!;
  await vi.waitFor(() => expect(send.disabled).toBe(false));
  return { dialog, send, bitmap };
}

function matches(dataset_id: string) {
  return { dataset_id, build_id: "sample", cards: [{
    match: "possible", thumbnail: `/datasets/${dataset_id}/media/entry-images/asset/thumb/1.webp`,
    entries: [
      { id: "er:goods:1", type: "material", name: "果实", name_en: "Fruit" },
      { id: "er:goods:2", type: "item", name: "饰品", name_en: "Trinket" },
    ],
  }] };
}

it("does not offer screenshot search for an offline, unselected, empty or reference-only index", () => {
  const empty = { ...indexed, id: "empty", catalog_summary: { ...choice.catalog_summary!, illustrated: 0 } };
  const offline = { ...overlay, available: false };
  const { trigger, navigate } = imageHome([indexed, empty, offline, nameOnly], [empty.id, overlay.id, nameOnly.id]);
  expect(trigger).toBeNull();
  const lookup = document.querySelector<HTMLButtonElement>(".icon-lookup-trigger")!;
  lookup.click();
  expect(document.querySelector(".icon-lookup-dialog input[type=search]")).not.toBeNull();
  expect(navigate).not.toHaveBeenCalled();
});

it("sends only a confirmed crop from the single-library home and checks the chosen object before opening links", async () => {
  const { api, navigate, trigger, input, upload } = imageHome([indexed]);
  expect(trigger?.textContent).toBe("以图搜图");
  expect(trigger?.form).toBeNull();
  expect(document.querySelectorAll(".wiki-home .icon-trigger")).toHaveLength(1);
  expect(document.querySelector(".icon-lookup-trigger")?.textContent).toBe("以物查关联");
  vi.spyOn(api, "datasets").mockResolvedValue({ default: choice.id, datasets: [indexed] });
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  detail.entry = { ...detail.entry, entity_id: "er:goods:2", entity_type: "item" };
  detail.build_id = "sample";
  detail.links.crafting = null;
  const read = vi.spyOn(api, "entryDetail").mockResolvedValue(detail);
  input.value = "保留输入";
  const { dialog, send, bitmap } = await crop(trigger!);
  expect(upload).not.toHaveBeenCalled();
  send.click();
  await vi.waitFor(() => expect(dialog.querySelectorAll(".icon-lookup-confirm")).toHaveLength(2));
  expect(upload).toHaveBeenCalledOnce();
  expect(upload.mock.calls[0]?.[0]).toMatchObject({ rgb: expect.any(String), query: "", types: [], scope: "all" });
  expect(read).not.toHaveBeenCalled();
  dialog.querySelectorAll<HTMLButtonElement>(".icon-lookup-confirm")[1]!.click();
  await vi.waitFor(() => expect(dialog.querySelector(".icon-lookup__related")).not.toBeNull());
  expect(read.mock.calls[0]?.[0]).toBe("er:goods:2");
  expect(navigate).not.toHaveBeenCalled();
  dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
  expect(document.activeElement).toBe(trigger);
  expect(bitmap.close).toHaveBeenCalledOnce();
  expect(input.value).toBe("保留输入");
  input.form!.requestSubmit();
  expect(navigate).toHaveBeenCalledWith("#/search?" + new URLSearchParams({ q: "保留输入" }));
});

it("keeps the multi-library home scope and actions in English, skips unsupported indexes and cleans up when leaving", async () => {
  setLocale("en", false);
  const { api, navigate, trigger, actions, input, upload } = imageHome([indexed, overlay, nameOnly]);
  expect(trigger?.textContent).toBe("Search by image");
  expect(trigger?.classList.contains("multi-icon-trigger")).toBe(true);
  expect(document.querySelectorAll(".wiki-home .icon-trigger")).toHaveLength(1);
  const mod = api.forDataset(overlay.id);
  const unsupported = api.forDataset(nameOnly.id);
  vi.spyOn(api, "forDataset").mockImplementation(id => id === overlay.id ? mod : id === nameOnly.id ? unsupported : api);
  const second = vi.spyOn(mod, "iconSearch").mockResolvedValue(matches(overlay.id));
  const skipped = vi.spyOn(unsupported, "iconSearch");
  input.value = "ignore this text";
  const { dialog, send, bitmap } = await crop(trigger!);
  expect(upload).not.toHaveBeenCalled();
  expect(second).not.toHaveBeenCalled();
  send.click();
  await vi.waitFor(() => expect(dialog.querySelectorAll(".icon-lookup-confirm")).toHaveLength(4));
  expect(skipped).not.toHaveBeenCalled();
  expect(upload).toHaveBeenCalledOnce();
  expect(second).toHaveBeenCalledOnce();
  expect(second.mock.calls[0]?.[0]).toMatchObject({ query: "", rgb: expect.any(String) });
  expect(second.mock.calls[0]?.[0]).toEqual(upload.mock.calls[0]?.[0]);
  expect(actions.mock.calls.map(call => call[0])).toEqual([choice.id, overlay.id]);
  const link = dialog.querySelector<HTMLAnchorElement>('[data-dataset-id="convergence"] .result-link')!;
  expect(new URL(link.href).searchParams.get("dataset")).toBe(overlay.id);
  expect(new URL(link.href).searchParams.get("datasets")).toBe("eldenring,convergence,onimusha-guide");
  expect(link.hash).toBe(entryHash("er:goods:1"));
  expect(navigate).not.toHaveBeenCalled();
  dispose!();
  expect(bitmap.close).toHaveBeenCalledOnce();
  expect(dialog.isConnected).toBe(false);
  expect(input.value).toBe("ignore this text");
});
