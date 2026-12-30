import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fixtureEntryDetail } from "./api/fixtures";
import { readAcquisitionOrigin } from "./atlas-navigation";
import { entryDirectory } from "./entry-detail/directory";
import { enemyViews, panelHistory, rememberReading } from "./entry-reading";
import { entryHash } from "./router";

const owner = "eldenring";
const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
const id = detail.entry.entity_id;
const path = "/ui/" + entryHash(id);
const view = {
  open: true, axis: "growth", attribute: "dexterity", metric: "scaling_coefficients", pinned: "3",
} as const;
let host: HTMLElement;

beforeEach(() => {
  host = document.createElement("main");
  document.body.append(host);
  history.replaceState({ unrelated: true }, "", path);
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
afterEach(() => {
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/#/home");
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("restoring the same reading session", () => {
  it.each([false, true])("restores once after translation unless the reader takes over (cancel=%s)", async cancel => {
    history.replaceState({ reading: { owner, entity: id, build: detail.build_id, y: 650 } }, "", path);
    const position = rememberReading(host, owner, detail, history, location, undefined, true);
    try {
      expect(window.scrollTo).not.toHaveBeenCalled();
      if (cancel) window.dispatchEvent(new WheelEvent("wheel", { deltaY: 10 }));
      await Promise.resolve();
      if (cancel) expect(window.scrollTo).not.toHaveBeenCalled();
      else expect(window.scrollTo).toHaveBeenCalledExactlyOnceWith({ top: 650, behavior: "instant" });
    } finally { position.dispose(); }
  });

  it("uses the first selected library for shared links without an explicit owner", () => {
    history.replaceState({}, "", "/ui/?datasets=convergence,eldenring" + entryHash(id));
    const panel = panelHistory(host, "convergence", "a", id, history, location);
    const reading = rememberReading(host, "convergence", detail, history, location);
    panel.write("matrix", view);
    reading.save();
    reading.dispose();
    expect(panel.read("matrix")).toEqual(view);
    expect(history.state.reading.owner).toBe("convergence");
    const foreign = rememberReading(host, owner, detail, history, location);
    foreign.save();
    foreign.dispose();
    expect(history.state.reading.owner).toBe("convergence");
  });

  it("records a short scroll before immediate back, without replacing history for every event", () => {
    vi.useFakeTimers();
    const position = rememberReading(host, owner, detail, history, location);
    const replace = vi.spyOn(history, "replaceState");
    const y = vi.spyOn(window, "scrollY", "get").mockReturnValue(555);
    window.dispatchEvent(new Event("scroll"));
    expect(history.state.reading?.y).toBe(555);
    for (let i = 0; i < 16; i++) {
      y.mockReturnValue(600 + i);
      window.dispatchEvent(new Event("scroll"));
    }
    expect(replace).toHaveBeenCalledOnce();
    window.dispatchEvent(new Event("scrollend"));
    expect(history.state.reading.y).toBe(615);
    position.dispose();
    history.replaceState({}, "", "#/saved");
    vi.advanceTimersByTime(200);
    expect(history.state.reading).toBeUndefined();
  });

  it.each([-300, 25, 411, 920])("skips a stage picker obscured by the header or outside the viewport at %i", top => {
    host.innerHTML = '<div class="enemy-controls"><select><option>one</option></select></div><div class="enemy-pin-bar"></div>';
    const target = host.querySelector("select")!;
    vi.spyOn(target, "getBoundingClientRect").mockReturnValue(new DOMRect(0, top, 200, 40));
    const position = rememberReading(host, owner, detail, history, location);
    target.focus();
    position.save();
    position.dispose();
    expect(history.state.reading.enemyFocus).toBe(top === 411 ? 0 : undefined);
  });

  it.each(["topic return", "stage link"])("marks the quest chapter without moving focus on %s", source => {
    const jump = vi.fn();
    const directory = entryDirectory(jump);
    host.innerHTML = '<div class="detail-sections"><section></section><details data-section-kind="questline" open>'
      + '<summary>支线</summary><article tabindex="-1" id="quest-stage-8">'
      + '<a href="#/topic/quest-choices?pick=millicent">对照这一步的分支</a></article></details><section></section></div>';
    const quest = host.querySelector("details")!;
    directory.add(host.querySelector("section")!, "biography", "人物资料");
    directory.add(quest, "questline", "支线");
    directory.add(host.querySelector("section:last-child")!, "relations", "人物关系");
    host.prepend(directory.nav);
    const link = host.querySelector("a")!;
    const stage = host.querySelector("article")!;
    const returning = source === "topic return";
    const address = path + "?anchor=" + (returning ? quest.id : stage.id);
    history.replaceState(returning ? { reading: {
      owner, entity: id, build: detail.build_id, y: 0, section: quest.id, focusSection: quest.id,
      focus: link.getAttribute("href"), collapsed: [],
    } } : null, "", address);
    if (!returning) stage.focus();
    const scroll = vi.fn();
    Object.assign(quest, { scrollIntoView: scroll });
    const reading = rememberReading(host, owner, detail, history, location);
    try {
      expect(document.activeElement).toBe(returning ? link : stage);
      expect(directory.nav.querySelector("[aria-current]")?.textContent).toBe("支线");
      const picker = directory.nav.querySelector("select")!;
      expect(picker.selectedOptions[0]?.textContent).toBe("支线");
      expect([...picker.options].slice(1).map(option => option.value)).toEqual([
        "section-biography", quest.id, "section-relations",
      ]);
      expect(jump).not.toHaveBeenCalled();
      expect(scroll).not.toHaveBeenCalled();
      expect(location.pathname + location.hash).toBe(address);
      directory.nav.querySelectorAll<HTMLButtonElement>(".detail-directory__step")[1]!.click();
      expect(jump).toHaveBeenCalledWith("section-relations");
      expect(document.activeElement?.id).toBe("section-relations");
    } finally { reading.dispose(); }
  });

  it.each([true, false])("only marks a saved, closed chapter in its own edition (same: %s)", same => {
    const directory = entryDirectory(vi.fn());
    host.innerHTML = '<div class="detail-sections"><details id="custom"><summary>支线</summary></details></div>';
    const quest = host.querySelector("details")!;
    directory.add(quest, "questline", "支线");
    host.prepend(directory.nav);
    history.replaceState({ reading: {
      owner, entity: id, build: same ? detail.build_id : "older", section: quest.id, y: 0, open: [], collapsed: [],
    } }, "", path);
    const reading = rememberReading(host, owner, detail, history, location);
    try {
      expect(directory.nav.querySelector("[aria-current]")?.getAttribute("aria-controls")).toBe(same ? quest.id : undefined);
      expect(quest.open).toBe(false);
    } finally { reading.dispose(); }
  });

  it.each([["sheet", "entry"], ["dialog", "entry"], ["sheet", "picker"], ["dialog", "picker"]])(
    "returns from a %s heading to the late %s control despite duplicate links", async (mode, origin) => {
    const fromPicker = origin === "picker";
    const button = '<button class="same-name-trigger"><span>并读</span></button>';
    const picker = '<button class="dataset-picker__trigger"></button>';
    const link = '<a href="/ui/?dataset=convergence#/entry/other"><strong>同名</strong></a>';
    const shell = document.createElement("div");
    shell.className = "app-shell";
    const header = document.createElement("header");
    header.innerHTML = picker + `<aside class="entry-switch">${button}</aside>`;
    shell.append(header, host);
    document.body.append(shell);
    host.innerHTML = button + link;
    const opener = fromPicker ? header.querySelector("aside")! : host;
    const position = rememberReading(host, owner, detail, history, location);
    try {
      opener.querySelector("span")!.click();
      expect(history.state.reading).toMatchObject({ owner, entity: id });
      // On mobile the sheet gets its own history item. Desktop saves again on the heading click.
      if (mode === "dialog") {
        opener.insertAdjacentHTML("beforeend", '<dialog class="same-name-lookup" open><table><thead><tr>'
          + `<th>${link}</th></tr></thead></table></dialog>`);
        opener.querySelector("th a")!.addEventListener("click", event => event.preventDefault());
        opener.querySelector<HTMLElement>("th strong")!.click();
      }
    } finally { position.dispose(); }
    header.innerHTML = fromPicker ? "" : picker;
    host.innerHTML = link + link + (fromPicker ? button : "");
    const parent = fromPicker ? header : host;
    const returned = rememberReading(host, owner, detail, history, location);
    try {
      expect(document.activeElement).toBe(document.body);
      if (fromPicker) parent.insertAdjacentHTML("afterbegin", picker);
      else {
        parent.insertAdjacentHTML("afterbegin", '<div><button class="entry-more"></button><div class="entry-tools" hidden></div></div>');
        const tools = parent.querySelector<HTMLElement>(".entry-tools")!;
        parent.querySelector<HTMLButtonElement>(".entry-more")!.onclick = () => { tools.hidden = !tools.hidden; };
        tools.insertAdjacentHTML("afterbegin", button);
      }
      await Promise.resolve();
      expect(document.activeElement).toBe(parent.querySelector(fromPicker ? ".dataset-picker__trigger" : ".same-name-trigger"));
      expect(parent.querySelector(".entry-tools[hidden]")).toBeNull();
      expect(window.scrollTo).not.toHaveBeenCalled();
    } finally { returned.dispose(); }
  });

  it.each(["other library", "new build", "already focused", "focus moved", "focus left"])(
    "leaves focus alone when the reader button returns (%s)", async action => {
    host.innerHTML = '<button class="same-name-trigger"></button><input>';
    const button = host.querySelector("button")!;
    const input = host.querySelector("input")!;
    const position = rememberReading(host, owner, detail, history, location);
    try { button.click(); } finally { position.dispose(); }
    button.remove();
    const dataset = action === "other library" ? "convergence" : owner;
    if (dataset !== owner) history.replaceState(history.state, "", "/ui/?dataset=" + dataset + entryHash(id));
    if (action === "already focused") input.focus();
    const next = action === "new build" ? { ...detail, build_id: "next" } : detail;
    const returned = rememberReading(host, dataset, next, history, location);
    try {
      if (action.startsWith("focus ")) input.focus();
      if (action === "focus left") input.blur();
      const before = document.activeElement;
      host.append(button);
      await Promise.resolve();
      expect(document.activeElement).toBe(before);
    } finally { returned.dispose(); }
  });

  it("tracks the active acquisition chapter beside the workshop and restores its own link", () => {
    host.innerHTML = `<div class="detail-sections">
      <section id="section-weapon" class="detail-section"><a href="#/entry/tool">工坊</a></section>
      <div class="weapon-reading">
        <section id="section-acquisition" class="detail-section"><a href="#/entry/tool">获取方式</a></section>
        <section id="section-skill" class="detail-section detail-section--collapsed"></section>
      </div></div>`;
    const link = host.querySelector<HTMLAnchorElement>(".weapon-reading a")!;
    link.getBoundingClientRect = () => new DOMRect(0, 180, 100, 40);
    link.focus();
    const position = rememberReading(host, owner, detail, history, location);
    position.save();
    position.dispose();
    expect(history.state.reading).toMatchObject({
      section: "section-acquisition", focusSection: "section-acquisition", collapsed: ["section-skill"],
    });
    link.blur();
    const returned = rememberReading(host, owner, detail, history, location);
    try { expect(document.activeElement).toBe(link); } finally { returned.dispose(); }
  });

  it.each(["wheel", "pointerdown", "keydown", "touchstart"])("keeps a deep link in view only until %s", event => {
    host.innerHTML = '<div class="detail-sections"><section class="detail-section" id="section-acquisition"><div tabindex="-1"></div></section></div>';
    const target = host.querySelector<HTMLElement>("section div")!;
    const scroll = vi.fn();
    Object.assign(target, { scrollIntoView: scroll });
    target.focus();
    history.replaceState({}, "", path + "?anchor=section-acquisition");
    let resize!: () => void;
    const disconnect = vi.fn();
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: () => void) { resize = callback; }
      observe() {}
      disconnect = disconnect;
    });
    const position = rememberReading(host, owner, detail, history, location);
    try {
      expect(position.canReveal()).toBe(true);
      resize();
      expect(scroll).toHaveBeenCalledWith({ block: "start", behavior: "instant" });
      window.dispatchEvent(new Event(event));
      expect(position.canReveal()).toBe(false);
      expect(disconnect).toHaveBeenCalled();
      resize();
      expect(scroll).toHaveBeenCalledTimes(1);
    } finally { position.dispose(); }
  });

  it("keeps the saved position when returning to an entry with a late section in its URL", () => {
    history.replaceState({ reading: { owner, entity: id, build: detail.build_id, y: 0, collapsed: [] } },
      "", path + "?anchor=section-quest-rewards");
    const position = rememberReading(host, owner, detail, history, location);
    expect(position.canReveal()).toBe(false);
    position.dispose();
  });

  it("saves the section at the scroll margin or the visible focused column", () => {
    host.innerHTML = '<nav class="detail-directory"></nav><div class="detail-sections">'
      + '<section id="weapon" class="detail-section" style="scroll-margin-top:159px"></section>'
      + '<section id="acquisition" class="detail-section" tabindex="-1"></section></div>';
    const weapon = host.querySelector<HTMLElement>("#weapon")!;
    const acquisition = host.querySelector<HTMLElement>("#acquisition")!;
    vi.spyOn(host.querySelector("nav")!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 90, 320, 55));
    const earlier = vi.spyOn(weapon, "getBoundingClientRect").mockReturnValue(new DOMRect(0, -351, 320, 500));
    const current = vi.spyOn(acquisition, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 159, 320, 500));
    const position = rememberReading(host, owner, detail, history, location);
    try {
      position.save();
      expect(history.state.reading).toMatchObject({ section: "acquisition", offset: 159 });
      earlier.mockReturnValue(new DOMRect(0, 159, 320, 500));
      acquisition.focus();
      position.save();
      expect(history.state.reading.section).toBe("acquisition");
      current.mockReturnValue(new DOMRect(0, -500, 320, 500));
      position.save();
      expect(history.state.reading.section).toBe("weapon");
    } finally { position.dispose(); }
  });

  it("keeps a restored chapter when the end of the preceding chapter is still visible", () => {
    host.innerHTML = '<div class="detail-sections"><section id="weapon" class="detail-section"></section>'
      + '<section id="acquisition" class="detail-section"></section></div>';
    const chapter = host.querySelector("#acquisition")!;
    vi.spyOn(host.querySelector("#weapon")!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, -840, 320, 1000));
    vi.spyOn(chapter, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 165.5, 320, 500));
    vi.spyOn(window, "scrollY", "get").mockReturnValue(1250);
    history.replaceState({ reading: { owner, entity: id, build: detail.build_id, y: 1250,
      section: "acquisition", offset: 165 } }, "", path + "?anchor=acquisition");
    const position = rememberReading(host, owner, detail, history, location);
    try {
      window.dispatchEvent(new Event("scroll"));
      window.dispatchEvent(new Event("scrollend"));
      expect(history.state.reading).toMatchObject({ section: "acquisition", offset: 165.5 });
      window.dispatchEvent(new WheelEvent("wheel", { deltaY: -5 }));
      position.save();
      expect(history.state.reading.section).toBe("weapon");
    } finally { position.dispose(); }
  });

  it("follows a saved section beyond the link timeout until the reader takes over", () => {
    vi.useFakeTimers();
    host.innerHTML = '<div class="detail-sections"><section id="acquisition"></section></div>';
    const section = host.querySelector("section")!;
    const rect = vi.spyOn(section, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 320, 320, 500));
    let resize!: () => void;
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: () => void) { resize = callback; }
      observe() {}
      disconnect() {}
    });
    history.replaceState({ reading: {
      owner, entity: id, build: detail.build_id, y: 161, section: "acquisition", offset: 159, focus: "#/missing",
    } }, "", path);
    const position = rememberReading(host, owner, detail, history, location);
    try {
      vi.advanceTimersByTime(2000);
      rect.mockReturnValue(new DOMRect(0, 703, 320, 500));
      resize();
      expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 544, behavior: "instant" });
      vi.mocked(window.scrollTo).mockClear();
      window.dispatchEvent(new Event("wheel"));
      resize();
      expect(window.scrollTo).not.toHaveBeenCalled();
    } finally { position.dispose(); }
  });

  it.each([true, false])("keeps a visible map source on language switch without recalling one scrolled away (visible=%s)", async visible => {
    history.replaceState({}, "", path + "?anchor=section-acquisition");
    host.innerHTML = '<div class="detail-sections"><section id="section-acquisition"><div class="acquisition-card--target"></div></section></div>';
    const card = host.querySelector<HTMLElement>(".acquisition-card--target")!;
    const bounds = vi.spyOn(card, "getBoundingClientRect").mockReturnValue(new DOMRect(0, visible ? 180 : -400, 320, 150));
    const original = rememberReading(host, owner, detail, history, location);
    original.save();
    original.dispose();
    bounds.mockReturnValue(new DOMRect(0, 600, 320, 150));
    const translated = rememberReading(host, owner, detail, history, location, undefined, true);
    try {
      await Promise.resolve();
      expect(document.activeElement).toBe(visible ? card : document.body);
      if (visible) expect(window.scrollTo).toHaveBeenCalledWith({ top: 420, behavior: "instant" });
    } finally { translated.dispose(); }
  });

  it("scopes independent panels to owner, build and article without overwriting other history", () => {
    const panel = panelHistory(host, owner, "a", id, history, location);
    panel.write("matrix", view);
    const relations = { position: { center: id, type: "serves", mode: "list", depth: 2, page: 1 } as const, trail: [] };
    panel.write("relations", relations);
    expect(panel.read("matrix")).toEqual(view);
    expect(panel.read("relations")).toEqual(relations);
    expect(history.state.unrelated).toBe(true);
    for (const [dataset, version, entry] of [["other", "a", id], [owner, "b", id], [owner, "a", "another"]] as const) {
      expect(panelHistory(host, dataset, version, entry, history, location).read("matrix")).toBeUndefined();
    }
    const replace = vi.spyOn(history, "replaceState");
    panel.write("matrix", { ...view });
    expect(replace).not.toHaveBeenCalled();
    host.remove();
    panel.write("matrix", { ...view, open: false });
    expect(replace).not.toHaveBeenCalled();
  });

  it.each(["/ui/#/map", "/ui/?dataset=another" + entryHash(id), "/ui/#/entry/other"])("ignores late updates after %s", url => {
    const panel = panelHistory(host, owner, "a", id, history, location);
    const position = rememberReading(host, owner, detail, history, location);
    history.replaceState({}, "", url);
    panel.write("matrix", view);
    position.save();
    position.dispose();
    expect(history.state).toEqual({});
  });

  it("replays dependent encounter choices, method expansion and linked focus, leaving quest stages to quest navigation", () => {
    host.innerHTML = `<div class="detail-sections">
      <details id="boss"><summary>Boss</summary><div class="enemy-controls">
        <select><option>a</option><option>b</option></select><select><option>one</option></select>
      </div></details>
      <details id="story" data-section-kind="questline"><summary>Quest</summary></details>
      <div id="clues"><div class="acquisition-filter"><select><option></option><option>pickup</option></select></div>
      <button class="acquisition-more-toggle" aria-expanded="false"></button><a href="#/entry/next">read</a></div>
    </div>`;
    const first = host.querySelector("select")!;
    first.onchange = () => { first.nextElementSibling!.innerHTML = "<option>one</option><option>two</option>"; };
    const more = host.querySelector("button")!;
    more.onclick = () => more.setAttribute("aria-expanded", "true");
    const old = { owner, entity: id, build: detail.build_id, y: 0, open: ["boss", "story"],
      enemy: ["b", "two"], acquisition: { method: "pickup", expanded: true }, focus: "#/entry/next" };
    history.replaceState({ reading: old }, "", path);
    const position = rememberReading(host, owner, detail, history, location);
    expect([...host.querySelectorAll("select")].map(select => select.value)).toEqual(["b", "two", "pickup"]);
    expect(more.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement).toBe(host.querySelector("a"));
    position.save();
    expect(history.state.reading).toMatchObject({ ...old, open: ["boss"] });
    position.dispose();
  });

  it("waits for the original asynchronous section when an earlier section links to the same stage", async () => {
    host.innerHTML = `<div class="detail-sections"><div id="item"><a href="#/entry/stage">Item</a></div>
      <section id="reward"><a href="#/entry/stage">Branch</a><a href="#/entry/stage"><span>Reward</span></a></section></div>`;
    const position = rememberReading(host, owner, detail, history, location);
    const link = host.querySelectorAll("a")[2]!;
    link.onclick = event => event.preventDefault();
    link.querySelector("span")!.click();
    position.dispose();
    const rewards = host.querySelector("section")!;
    rewards.remove();
    const next = rememberReading(host, owner, detail, history, location);
    expect(document.activeElement).toBe(document.body);
    host.querySelector(".detail-sections")!.append(rewards);
    await vi.waitFor(() => expect(document.activeElement).toBe(link));
    next.dispose();
  });

  it.each([true, false])("keeps the position of a single verified resistance row for the same member (%s)", same => {
    host.innerHTML = '<div class="detail-sections"><section id="boss"><div class="enemy-pin-bar"></div>'
      + '<article class="enemy-card"><div class="detail-stat" data-metric="poison"></div></article></section></div>';
    const bar = host.querySelector(".enemy-pin-bar")!;
    enemyViews.set(bar, { key: "second" });
    vi.spyOn(host.querySelector("section")!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, -800, 300, 2000));
    const rect = vi.spyOn(host.querySelector(".detail-stat")!, "getBoundingClientRect");
    rect.mockReturnValue(new DOMRect(0, 380, 300, 50));
    vi.spyOn(window, "scrollY", "get").mockReturnValue(1200);
    const first = rememberReading(host, owner, detail, history, location);
    first.save();
    first.dispose();
    expect(history.state.reading.enemyMetric).toEqual({ key: "poison", offset: 380 });
    rect.mockReturnValue(new DOMRect(0, 454, 300, 50));
    if (!same) enemyViews.set(bar, { key: "different" });
    const returned = rememberReading(host, owner, detail, history, location);
    try {
      if (same) expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 1274, behavior: "instant" });
      else expect(window.scrollTo).not.toHaveBeenCalled();
    } finally { returned.dispose(); }
  });

  it("anchors a visible boss comparison row when a translated header changes its height", () => {
    host.innerHTML = `<div class="detail-sections"><section id="boss"><div class="enemy-pin-bar"></div>
      <div class="enemy-comparison"><table><tbody><tr data-metric="bleed"><td>154</td></tr></tbody></table></div>
    </section></div>`;
    const bar = host.querySelector(".enemy-pin-bar")!;
    enemyViews.set(bar, { key: "second", baseline: { key: "first", choices: [] } });
    vi.spyOn(host.querySelector("section")!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, -800, 300, 2000));
    const rect = vi.spyOn(host.querySelector("tr")!, "getBoundingClientRect");
    rect.mockReturnValue(new DOMRect(0, 380, 300, 50));
    vi.spyOn(window, "scrollY", "get").mockReturnValue(1200);
    const first = rememberReading(host, owner, detail, history, location);
    first.save();
    first.dispose();
    expect(history.state.reading.enemyMetric).toEqual({ key: "bleed", offset: 380 });
    rect.mockReturnValue(new DOMRect(0, 467, 300, 50));
    const returned = rememberReading(host, owner, detail, history, location);
    try {
      expect(window.scrollTo).toHaveBeenCalledWith({ top: 1287, behavior: "instant" });
    } finally { returned.dispose(); }
  });

  it.each(["owner", "entity", "build"])("drops an encounter and its baseline when %s differs", key => {
    host.innerHTML = '<div class="enemy-controls"><select><option>0</option><option>1</option></select></div>'
      + '<div class="enemy-pin-bar"><button data-enemy-action="pin"></button></div>';
    const pin = vi.spyOn(host.querySelector("button")!, "click");
    enemyViews.set(host.querySelector(".enemy-pin-bar")!, { key: "same" });
    history.replaceState({ reading: {
      owner, entity: id, build: detail.build_id, y: 0, enemy: ["1"], [key]: "other",
      enemyView: { key: "same", baseline: { key: "same", choices: ["0"] } },
    } }, "", path);
    const position = rememberReading(host, owner, detail, history, location);
    try {
      expect(host.querySelector("select")!.value).toBe("0");
      expect(pin).not.toHaveBeenCalled();
    } finally { position.dispose(); }
  });

  it.each([false, true])("waits for a guide summary link instead of its duplicate in related entries (interrupted: %s)", async interrupted => {
    const guide = "reforged-guide";
    const here = "er:material:reforged-guide-altus-bloom";
    const target = entryHash("er:material:reforged-guide-fragrant-amalgam");
    const entry = { ...detail, entry: { ...detail.entry, entity_id: here } };
    history.replaceState({}, "", "/ui/?dataset=" + guide + entryHash(here));
    host.innerHTML = '<header class="entry-heading"><a class="reading-mention"></a></header>'
      + '<div class="detail-sections"><section id="links"><a class="guide-link__target"></a></section></div>';
    const [summary, related] = [...host.querySelectorAll("a")];
    summary!.href = related!.href = target;
    const reading = rememberReading(host, guide, entry, history, location);
    summary!.focus();
    reading.save();
    reading.dispose();
    expect(history.state.reading).toMatchObject({ focus: target, guideMention: true, focusIndex: 0 });
    summary!.remove();
    const returned = rememberReading(host, guide, entry, history, location);
    try {
      expect(document.activeElement).not.toBe(related);
      if (interrupted) window.dispatchEvent(new Event("wheel"));
      host.querySelector("header")!.append(summary!);
      await Promise.resolve();
      expect(document.activeElement).toBe(interrupted ? document.body : summary);
      expect(window.scrollTo).not.toHaveBeenCalled();
    } finally { returned.dispose(); }
  });

  it.each([["a", false], ["button", false], ["a", true]] as const)(
    "waits for the selected topic %s even if a similar entry points there (interrupted: %s)", (tag, interrupted) => {
    vi.useFakeTimers();
    host.innerHTML = '<div class="detail-sections"><section id="catalog">'
      + '<div data-passage="first"></div><div data-passage="second"></div><div class="catalog-peers"></div>'
      + '<details class="weapon-peers"><div class="weapon-peers__item"><a class="weapon-peers__read"></a></div></details>'
      + '</section></div>';
    const target = "er:weapon:4100000";
    host.querySelector("details a")!.setAttribute("href", entryHash(target));
    const links = [...host.querySelectorAll("section > div")].map(group => {
      const link = document.createElement(tag);
      if (tag === "button") link.dataset.previewId = target;
      else link.setAttribute("href", entryHash(target));
      group.append(link);
      return link;
    });
    const reading = rememberReading(host, owner, detail, history, location);
    links[1]!.focus();
    reading.save();
    reading.dispose();
    expect(history.state.reading).toMatchObject({ passage: "second", focusIndex: 0 });
    links[1]!.remove();
    const returned = rememberReading(host, owner, detail, history, location);
    try {
      window.dispatchEvent(new Event("scroll"));
      vi.advanceTimersByTime(1800);
      expect(document.activeElement).toBe(document.body);
      expect(history.state.reading.passage).toBe("second");
      if (interrupted) window.dispatchEvent(new Event("wheel"));
      host.querySelector('[data-passage="second"]')!.append(links[1]!);
      host.querySelector("section")!.dispatchEvent(new Event("entry-topics-ready", { bubbles: true }));
      expect(document.activeElement).toBe(interrupted ? document.body : links[1]);
      expect(host.querySelector("details")!.open).toBe(false);
    } finally { returned.dispose(); }
    if (!interrupted) {
      links[1]!.blur();
      const again = rememberReading(host, owner, detail, history, location);
      try { expect(document.activeElement).toBe(links[1]); }
      finally { again.dispose(); }
    }
  });

  it.each([
    ["same section", 496, 621, 42, 496],
    ["wrapped translation", 525, 650, 76, 492],
    ["near top", 22, -103, 38, 22],
    ["collection", 262, -24, 38, 262],
    ["unchanged", 264, 264, 38, 264],
  ] as const)("returns to the visible topic link after reflow (%s)", async (kind, top, moved, height, expected) => {
    vi.stubGlobal("innerHeight", 568);
    vi.stubGlobal("scrollY", 390);
    const collection = kind === "collection";
    const hash = collection ? "#/topic/collections?set=messmer-fire-knights&pick=hilde" : entryHash("er:npc:141300");
    host.innerHTML = '<div class="detail-sections"><section id="catalog" class="detail-section">'
      + '<div><a class="entry-topic-link"><small>人物</small>昆兰</a></div></section></div>';
    const link = host.querySelector("a")!;
    link.href = hash;
    if (!collection) link.parentElement!.dataset.passage = "messmer-fire-knights";
    vi.spyOn(host.querySelector("section")!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 320, 900));
    const box = vi.spyOn(link, "getBoundingClientRect").mockReturnValue(new DOMRect(0, top, 160, 38));
    const first = rememberReading(host, owner, detail, history, location);
    try {
      link.addEventListener("click", event => event.preventDefault());
      link.querySelector("small")!.click();
    } finally { first.dispose(); }
    const group = link.parentElement!;
    link.remove();
    const returned = rememberReading(host, owner, detail, history, location);
    try {
      box.mockReturnValue(new DOMRect(0, moved, 160, height));
      group.append(link);
      if (!collection) host.dispatchEvent(new Event("entry-topics-ready"));
      await Promise.resolve();
      expect(document.activeElement).toBe(link);
      if (moved === expected) expect(window.scrollTo).not.toHaveBeenCalled();
      else expect(window.scrollTo).toHaveBeenCalledExactlyOnceWith({ top: 390 + moved - expected, behavior: "instant" });
    } finally { returned.dispose(); }
  });

  it("leaves the reader's new focus in place when the topic arrives late", () => {
    host.innerHTML = '<a href="#/topic/collections">返回专题</a><div class="detail-sections">'
      + '<section id="catalog"><div data-passage="fire"></div></section></div>';
    const back = host.querySelector("a")!;
    const link = document.createElement("a");
    link.href = entryHash("er:npc:141300");
    vi.spyOn(link, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 621, 160, 42));
    history.replaceState({ reading: {
      owner, entity: id, build: detail.build_id, y: 0, collapsed: [], passage: "fire",
      focus: link.hash, focusSection: "catalog", focusOffset: 496,
    } }, "", path);
    const returned = rememberReading(host, owner, detail, history, location);
    try {
      back.focus();
      host.querySelector("[data-passage]")!.append(link);
      host.dispatchEvent(new Event("entry-topics-ready"));
      expect(document.activeElement).toBe(back);
      expect(window.scrollTo).not.toHaveBeenCalled();
    } finally { returned.dispose(); }
  });

  it.each(["return", "wheel", "other library", "new build"])(
    "restores a late weapon link at its screen offset only for the original reader (%s)", async action => {
    const hash = entryHash("er:weapon:9030000");
    host.innerHTML = '<div class="detail-sections"><section id="weapon"><a>铁陨石刀</a>'
      + '<details class="weapon-peers" open><div class="weapon-peers__item"><a class="weapon-peers__read"><strong>铁陨石刀</strong></a>'
      + '</div></details></section></div>';
    const panel = host.querySelector("details")!;
    const link = panel.querySelector("a")!;
    const section = host.querySelector("section")!;
    section.querySelector("a")!.href = link.href = "/ui/" + hash;
    const rect = vi.spyOn(link, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 260, 100, 48));
    const first = rememberReading(host, owner, detail, history, location);
    try {
      link.addEventListener("click", event => event.preventDefault());
      link.querySelector("strong")!.click();
      expect(history.state.reading).toMatchObject({ focus: hash, focusOffset: 260, focusSection: "weapon" });
    } finally { first.dispose(); }
    panel.remove();
    panel.open = false;
    link.remove();
    link.href = "/ui/?lang=en" + hash;
    const returned = rememberReading(host, owner, action === "new build" ? { ...detail, build_id: "next" } : detail, history, location);
    try {
      if (action === "wheel") window.dispatchEvent(new Event("wheel"));
      if (action === "other library") history.replaceState(history.state, "", "/ui/?dataset=convergence" + entryHash(id));
      section.append(panel);
      await Promise.resolve();
      expect(panel.open).toBe(action === "return");
      expect(document.activeElement).toBe(document.body);
      rect.mockReturnValue(new DOMRect(0, 415, 100, 48));
      panel.querySelector("div")!.append(link);
      await Promise.resolve();
      expect(document.activeElement).toBe(action === "return" ? link : document.body);
      if (action === "return") expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 155, behavior: "instant" });
      else expect(window.scrollTo).not.toHaveBeenCalled();
    } finally { returned.dispose(); }
  });

  it("returns to the exact preview button when several chapters mention the same entry", async () => {
    const button = '<button data-preview-id="er:goods:10">Preview</button>';
    host.innerHTML = `<div class="detail-sections"><section id="chapter">${button}</section>
      <section id="notes">${button}<a href="er:goods:10">Link</a>${button}</section></div>`;
    const first = rememberReading(host, owner, detail, history, location);
    const original = host.querySelectorAll("button")[2]!;
    vi.spyOn(original, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 300, 60, 38));
    first.saveOrigin(original);
    first.dispose();
    expect(history.state.reading).toMatchObject({
      focus: "er:goods:10", preview: true, focusSection: "notes", focusIndex: 1, focusOffset: 300,
    });
    const notes = host.querySelector("#notes")!;
    notes.remove();
    const next = rememberReading(host, owner, detail, history, location);
    try {
      expect(document.activeElement).toBe(document.body);
      vi.spyOn(original, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 512, 60, 38));
      host.querySelector(".detail-sections")!.append(notes);
      await vi.waitFor(() => expect(document.activeElement).toBe(original));
      expect(window.scrollTo).toHaveBeenCalledWith({ top: 212, behavior: "instant" });
    } finally { next.dispose(); }
  });

  it("does not restore a disclosure from a different release", () => {
    host.innerHTML = '<div class="detail-sections"><details id="a"></details></div>';
    history.replaceState({ reading: { owner, entity: id, build: "old", y: 0, open: ["a"] } }, "", path);
    const position = rememberReading(host, owner, detail, history, location);
    expect(host.querySelector("details")!.open).toBe(false);
    position.dispose();
  });

  it("accepts a return to the owning map or source entry only", () => {
    for (const hash of ["#/map?region=North", entryHash("er:creature:2")]) {
      expect(readAcquisitionOrigin({ hash, owner }, owner)?.hash).toEqual(hash);
      expect(readAcquisitionOrigin({ hash, owner }, "another")).toBeUndefined();
    }
    for (const hash of ["#/home", "#/search", "https://example.test/#/map", "javascript:void(0)"]) {
      expect(readAcquisitionOrigin({ hash, owner }, owner)).toBeUndefined();
    }
  });
});
