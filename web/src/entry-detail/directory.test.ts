import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { setLocale } from "../i18n";
import { entryDirectory, focusSection } from "./directory";
import { renderMechanicBody } from "./registry";

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh");
});

describe("entry section navigation", () => {
  it.each(["control", "anchor", "no directory"])("reserves space for the sticky directory on Tab (%s)", kind => {
    const style = document.createElement("style");
    style.textContent = readFileSync(resolve(import.meta.dirname, "entry-detail.css"), "utf8");
    const root = document.createElement("div");
    root.className = "entry-detail-content";
    root.innerHTML = '<div class="detail-sections"><section class="detail-section"><button>Report</button></section></div>';
    const button = root.querySelector("button")!;
    if (kind === "anchor") button.tabIndex = -1;
    if (kind !== "no directory") root.prepend(entryDirectory(vi.fn()).nav);
    document.body.append(style, root);
    button.focus();
    const margin = getComputedStyle(button).scrollMarginTop;
    if (kind === "control") expect(margin).toBe("var(--entry-scroll-offset)");
    else expect(margin).not.toBe("var(--entry-scroll-offset)");
  });

  it("keeps the mobile top control separate from chapter navigation", () => {
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const previous = document.documentElement.dataset.reducedMotion;
    try {
      document.documentElement.dataset.reducedMotion = "true";
      const jump = vi.fn();
      const view = entryDirectory(jump);
      for (const id of ["weapon", "acquisition", "relations"]) view.add(document.createElement("section"), id, id);
      const top = view.nav.querySelector<HTMLButtonElement>(".detail-directory__top")!;
      expect(top.getAttribute("aria-label")).toBe("返回页面顶部");
      top.click();
      expect(scroll).toHaveBeenCalledWith({ top: 0, behavior: "auto" });
      expect(jump).not.toHaveBeenCalled();
      expect(view.nav.querySelectorAll("option")).toHaveLength(4);
    } finally {
      if (previous === undefined) delete document.documentElement.dataset.reducedMotion;
      else document.documentElement.dataset.reducedMotion = previous;
      scroll.mockRestore();
    }
  });

  it("keeps late lists between the article and the evidence on both directory layouts", () => {
    const view = entryDirectory(vi.fn());
    const skill = document.createElement("section");
    const links = document.createElement("section");
    const evidence = document.createElement("section");
    document.body.append(view.nav, skill, evidence);
    view.add(skill, "skill", "战技");
    view.add(evidence, "evidence", "来源");
    view.reveal("section-evidence");
    evidence.before(links);
    view.add(links, "skill_links", "关联装备");
    const picker = view.nav.querySelector("select")!;
    expect([...picker.options].map(o => o.textContent)).toEqual(["来源", "战技", "关联装备", "来源"]);
    expect([...picker.options].map(o => o.value)).toEqual(["", "section-skill", "section-skill-links", "section-evidence"]);
    expect(view.nav.querySelector(".detail-directory__links")?.textContent).toBe("战技关联装备来源");
    view.nav.querySelector<HTMLButtonElement>(".detail-directory__step")!.click();
    expect(document.activeElement).toBe(links);
  });

  it("keeps keyboard focus when a late chapter or a font change overflows the row", () => {
    let measure!: () => void;
    const observe = vi.fn(), disconnect = vi.fn();
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: () => void) { measure = callback; }
      observe = observe;
      disconnect = disconnect;
    });
    const controller = new AbortController();
    try {
      const view = entryDirectory(vi.fn());
      document.body.append(view.nav);
      view.add(document.createElement("section"), "skill", "战技");
      view.add(document.createElement("section"), "description", "物品说明");
      view.observe(controller.signal);
      const links = view.nav.querySelector<HTMLElement>(".detail-directory__links")!;
      let width = 230;
      Object.defineProperties(links, { clientWidth: { get: () => width }, scrollWidth: { value: 230 } });
      const focus = links.querySelector("button")!;
      focus.focus();
      measure();
      expect(document.activeElement).toBe(focus);
      view.add(document.createElement("section"), "equipment", "关联装备");
      expect(observe).toHaveBeenCalledWith(links.lastElementChild);
      width = 218;
      measure();
      expect(document.activeElement).toBe(view.nav.querySelector("select"));
      width = 360;
      measure();
      expect(document.activeElement).toBe(focus);
      controller.abort();
      expect(disconnect).toHaveBeenCalledOnce();
    } finally { vi.unstubAllGlobals(); }
  });

  it("only mounts a directory for multiple targets and keeps late crafting links reachable", () => {
    const onJump = vi.fn();
    const view = entryDirectory(onJump);
    const first = document.createElement("section");
    view.add(first, "weapon", "武器数值");
    expect(view.nav.childElementCount).toBe(1);
    const second = document.createElement("section");
    view.add(second, "skill", "战技");
    expect(view.nav.childElementCount).toBeGreaterThan(1);
    document.body.append(view.nav, first, second);
    const picker = view.nav.querySelector("select")!;
    expect(picker.value).toBe("");
    expect(picker.selectedOptions[0]?.textContent).toBe("章节目录");
    const crafting = document.createElement("section");
    document.body.append(crafting);
    view.add(crafting, "crafting", "制作关系");
    expect(picker.options[3]?.textContent).toContain("制作关系");
    picker.value = "section-crafting";
    picker.dispatchEvent(new Event("change"));
    expect(document.activeElement).toBe(crafting);
    expect(onJump).toHaveBeenCalledWith("section-crafting");
    expect(view.nav.querySelector("[aria-current]")?.textContent).toBe("制作关系");
    expect(picker.selectedOptions[0]?.textContent).toBe("制作关系");
    first.focus();
    picker.value = "section-crafting";
    picker.dispatchEvent(new Event("change"));
    expect(document.activeElement).toBe(crafting);
    expect(view.reveal("section-weapon")).toBe(true);
    expect(picker.selectedOptions[0]?.textContent).toBe("武器数值");
    expect(onJump).toHaveBeenCalledTimes(2);
    expect(view.reveal("section-missing")).toBe(false);
    expect(document.activeElement).toBe(first);
  });

  it("cycles through repeated section names, preserving distinct anchors and real target IDs", () => {
    setLocale("en");
    const onJump = vi.fn();
    const view = entryDirectory(onJump);
    const sections = Array.from({ length: 3 }, () => document.createElement("section"));
    sections[1]!.id = "custom-target";
    for (const section of sections) view.add(section, "skill", "Skill");
    document.body.append(view.nav, ...sections);
    const picker = view.nav.querySelector("select")!;
    expect([...picker.options].map(o => o.textContent)).toEqual(["Jump to section", "Skill (1)", "Skill (2)", "Skill (3)"]);
    const next = view.nav.querySelector<HTMLButtonElement>('[aria-label="Next section"]')!;
    const prev = view.nav.querySelector<HTMLButtonElement>('[aria-label="Previous section"]')!;
    next.click();
    expect(document.activeElement).toBe(sections[0]);
    prev.click();
    expect(document.activeElement).toBe(sections[2]);
    prev.click();
    expect(document.activeElement).toBe(sections[1]);
    expect(picker.selectedOptions[0]?.textContent).toBe("Skill (2)");
    expect(view.nav.querySelector("[aria-current]")?.getAttribute("aria-controls")).toBe("custom-target");
    expect(onJump.mock.calls.map(args => args[0])).toEqual(["section-skill", "section-skill-3", "section-skill-2"]);
  });

  it("reveals a nested disclosure and uncollapses its section before moving focus", () => {
    const root = document.createElement("section");
    root.className = "detail-section--collapsed";
    const header = document.createElement("header");
    header.className = "detail-section__header";
    const button = document.createElement("button");
    button.className = "section-collapse-toggle";
    button.onclick = () => root.classList.remove("detail-section--collapsed");
    header.append(button);
    const outer = document.createElement("details");
    const inner = document.createElement("details");
    outer.append(inner);
    root.append(header, outer);
    document.body.append(root);
    focusSection(inner);
    expect(root.classList.contains("detail-section--collapsed")).toBe(false);
    expect(outer.open && inner.open).toBe(true);
    expect(document.activeElement).toBe(inner);
  });
});

describe("compact attribute labels", () => {
  it("retains full spoken labels and stat comparison keys beside the English abbreviations", () => {
    const render = (requirements: Record<string, number>) => renderMechanicBody({
      kind: "weapon", availability: "available", source_refs: [], context: {},
      data: { stats: [{
        projection_version: "p10-equipment-v1",
        requirements,
      }] },
    });
    setLocale("en");
    const attributes = { strength: 12, dexterity: 18, intelligence: 23, faith: 0, arcane: 0 };
    const cells = [...render(attributes).querySelectorAll<HTMLElement>(".mechanic-group dt")];
    expect(cells.map(cell => cell.getAttribute("data-compact"))).toEqual(["STR", "DEX", "INT", "FAI", "ARC"]);
    for (const cell of cells) {
      expect(cell.getAttribute("aria-label")).toBe(cell.textContent);
      expect(cell.title).toBe(cell.textContent);
    }
    expect(cells[2]?.textContent).toBe("Intelligence");
    const abbreviated = render({ int: 23 }).querySelector(".mechanic-group dt");
    expect(abbreviated?.textContent).toBe("INT");
    expect(abbreviated?.getAttribute("aria-label")).toBe("Intelligence");
    setLocale("zh");
    expect(render(attributes).querySelector(".mechanic-group [data-compact]")).toBeNull();
  });
});
