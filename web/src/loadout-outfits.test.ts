import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { loadoutOutfits } from "./loadout-outfits";

let controller: AbortController;
beforeEach(() => { controller = new AbortController(); });
afterEach(() => {
  controller.abort();
  document.body.replaceChildren();
  localStorage.clear();
});

function mount() {
  const current = new Map([["head", "er:protector:1"]]);
  const emptied = vi.fn();
  const { panel, refresh } = loadoutOutfits({
    build: "test", signal: controller.signal, names: new Map([["head", "头部"]]),
    current: () => current, active: () => true, label: () => "头罩", emptied,
    check: () => true, preview: vi.fn(), apply: vi.fn(),
  });
  document.body.append(panel);
  refresh();
  panel.open = true;
  const field = panel.querySelector("input")!;
  field.value = "法师";
  panel.querySelector("form")!.requestSubmit();
  panel.dispatchEvent(new Event("toggle"));
  return { panel, field, current, emptied };
}

it.each(["same", "changed", "missing"])("resumes a visit only if its saved outfit still matches (%s)", state => {
  const { current } = mount();
  const key = localStorage.key(0)!;
  if (state === "changed") {
    const saved = JSON.parse(localStorage.getItem(key)!);
    saved.outfits[0].gear.head = "er:protector:2";
    localStorage.setItem(key, JSON.stringify(saved));
  } else if (state === "missing") localStorage.clear();
  const stored = localStorage.getItem(key);
  const preview = vi.fn(), apply = vi.fn();
  const view = loadoutOutfits({
    build: "test", signal: controller.signal, names: new Map([["head", "头部"]]), preview, apply,
    active: () => true, check: () => true, current: () => new Map(), label: () => "头罩", emptied: vi.fn(),
  }, { name: "法师", gear: current });
  view.panel.open = true;
  view.refresh();
  view.refresh();
  if (state === "same") {
    expect(view.preview).toEqual({ name: "法师", gear: current });
    expect(view.selector.value).toBe("法师");
    expect(preview).toHaveBeenCalledExactlyOnceWith(current);
    expect(view.panel.querySelector<HTMLInputElement>(".loadout-outfits__manage input")?.value).toBe("法师");
  } else {
    expect(view.preview).toBeUndefined();
    expect(view.selector.value).toBe("");
    expect(preview).not.toHaveBeenCalled();
  }
  expect(apply).not.toHaveBeenCalled();
  expect(localStorage.getItem(key)).toBe(stored);
});

it("keeps the save receipt when the opening toggle arrives after submit, and detects changed storage", () => {
  const { panel, field } = mount();
  expect(panel.querySelector("summary")?.textContent).toBe("本机配装");
  expect(panel.querySelector('option[value="法师"]')?.textContent).toBe("法师 · 1 件");
  expect(panel.querySelector(".loadout-outfits__status")?.textContent).toContain("已保存「法师」");
  localStorage.clear();
  field.value = "法师 2";
  panel.querySelector("form")!.requestSubmit();
  expect(panel.textContent).toContain("本机配装已更新，请重新选择");
  expect(localStorage.length).toBe(0);
});

it("rereads changed storage on reopening and clears the old receipt", () => {
  const { panel } = mount();
  panel.open = false;
  panel.dispatchEvent(new Event("toggle"));
  localStorage.clear();
  panel.open = true;
  panel.dispatchEvent(new Event("toggle"));
  expect(panel.querySelector("select")?.hidden).toBe(true);
  expect(panel.querySelector(".loadout-outfits__status")?.textContent).toBe("");
});

it("dismisses an unfinished rename on Escape outside composition and restores the name", () => {
  const { panel } = mount();
  const selector = panel.querySelector("select")!;
  selector.value = "法师";
  selector.dispatchEvent(new Event("change"));
  const manage = panel.querySelector<HTMLDetailsElement>(".loadout-outfits__manage")!;
  manage.open = true;
  const input = manage.querySelector("input")!;
  input.focus();
  input.value = " ";
  manage.querySelector("form")!.requestSubmit();
  expect(panel.textContent).toContain("请输入配装名称");
  input.value = "草稿";
  const escape = (isComposing = false) => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, isComposing }));
  escape(true);
  expect(manage.open).toBe(true);
  escape();
  expect(manage.open).toBe(false);
  expect(document.activeElement).toBe(manage.querySelector("summary"));
  manage.dispatchEvent(new Event("toggle"));
  expect(input.value).toBe("法师");
  expect(panel.textContent).not.toContain("请输入配装名称");
  manage.open = true;
  input.value = "改名";
  manage.querySelector("form")!.requestSubmit();
  expect(selector.value).toBe("改名");
  expect(document.activeElement).toBe(selector);
});

it("keeps the active rename for unrelated updates and clears a changed selection before any write", () => {
  const { panel } = mount();
  const selector = panel.querySelector("select")!;
  selector.value = "法师";
  selector.dispatchEvent(new Event("change"));
  const manage = panel.querySelector<HTMLDetailsElement>(".loadout-outfits__manage")!;
  manage.open = true;
  const field = manage.querySelector("input")!;
  field.focus();
  field.value = "改名草稿";
  const key = localStorage.key(0)!;
  const change = (...names: string[]) => {
    localStorage.setItem(key, JSON.stringify({
      build: "test", outfits: names.map(name => ({ name, gear: { head: "er:protector:1" } })),
    }));
    window.dispatchEvent(new StorageEvent("storage", { key }));
  };
  change("法师", "骑士");
  expect(selector.value).toBe("法师");
  expect(selector.textContent).toContain("骑士");
  expect(field.value).toBe("改名草稿");
  expect(document.activeElement).toBe(field);
  change("重装", "骑士");
  expect(manage.open).toBe(false);
  expect(selector.value).toBe("");
  expect(document.activeElement).toBe(selector);
  expect(panel.textContent).toContain("本机配装已更新");
  manage.querySelector("form")!.requestSubmit();
  expect(localStorage.getItem(key)).not.toContain("改名草稿");
});

it("cancels a delete confirmation on Escape and returns keyboard focus", () => {
  const { panel, current, emptied } = mount();
  current.clear();
  const selector = panel.querySelector("select")!;
  selector.value = "法师";
  selector.dispatchEvent(new Event("change"));
  const manage = panel.querySelector<HTMLDetailsElement>(".loadout-outfits__manage")!;
  manage.open = true;
  const remove = manage.querySelector<HTMLButtonElement>("form .text-link")!;
  remove.click();
  expect(manage.textContent).toContain("删除「法师」？");
  expect(document.activeElement?.textContent).toBe("取消");
  document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(document.activeElement).toBe(remove);
  expect(selector.value).toBe("法师");
  expect(localStorage.length).toBe(1);
  expect(emptied).not.toHaveBeenCalled();
  remove.click();
  manage.querySelector<HTMLButtonElement>("div > button")!.click();
  expect(panel.hidden).toBe(true);
  expect(emptied).toHaveBeenCalledWith("已删除配装");
  expect(localStorage.length).toBe(0);
});
