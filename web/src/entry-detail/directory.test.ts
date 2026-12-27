import { afterEach, describe, expect, it, vi } from "vitest";

import { setLocale } from "../i18n";
import { entryDirectory, focusSection } from "./directory";
import { renderMechanicBody } from "./registry";

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh");
});

describe("entry section navigation", () => {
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
    expect([...picker.options].map(o => o.textContent)).toEqual(["3 / 3 · 来源", "1 · 战技", "2 · 关联装备", "3 · 来源"]);
    expect(view.nav.querySelector(".detail-directory__links")?.textContent).toBe("战技关联装备来源");
    view.nav.querySelector<HTMLButtonElement>(".detail-directory__step")!.click();
    expect(document.activeElement).toBe(links);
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
    const crafting = document.createElement("section");
    document.body.append(crafting);
    view.add(crafting, "crafting", "制作关系");
    expect(picker.options[3]?.textContent).toContain("制作关系");
    picker.value = "section-crafting";
    picker.dispatchEvent(new Event("change"));
    expect(document.activeElement).toBe(crafting);
    expect(onJump).toHaveBeenCalledWith("section-crafting");
    expect(view.nav.querySelector("[aria-current]")?.textContent).toBe("制作关系");
    expect(picker.selectedOptions[0]?.textContent).toBe("3 / 3 · 制作关系");
    first.focus();
    picker.value = "section-crafting";
    picker.dispatchEvent(new Event("change"));
    expect(document.activeElement).toBe(crafting);
    expect(view.reveal("section-weapon")).toBe(true);
    expect(picker.selectedOptions[0]?.textContent).toBe("1 / 3 · 武器数值");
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
    const next = view.nav.querySelector<HTMLButtonElement>('[aria-label="Next section"]')!;
    const prev = view.nav.querySelector<HTMLButtonElement>('[aria-label="Previous section"]')!;
    next.click();
    expect(document.activeElement).toBe(sections[0]);
    prev.click();
    expect(document.activeElement).toBe(sections[2]);
    prev.click();
    expect(document.activeElement).toBe(sections[1]);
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
