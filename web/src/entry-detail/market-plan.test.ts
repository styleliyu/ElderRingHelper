import { afterEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { marketPlan } from "./market-plan";
import { basketSession, type BasketItem, type BasketProduct } from "./merchant-basket";

const alpha = "er:npc:reforged-guide-merchant-alpha";
const beta = "er:npc:reforged-guide-merchant-beta";
const selected = ["eldenring", "reforged-guide", "onimusha-guide"];

function goods(title: string, nameZh: string, nameEn: string, set: boolean, offers: [string, number, number | null, string?, number?][]): BasketProduct {
  return { title, lots: offers.map(([merchantId, price, limit, condition = "", discount]) => ({
    merchantId, merchant: merchantId === alpha ? "Alpha" : "Beta", nameZh, nameEn, set, condition, price, limit, discount,
  })) };
}
const stone = goods("碎石 · Shard", "碎石", "Shard", false,
  [[beta, 1, null, "DLC only"], [alpha, 6, 2], [alpha, 9, 1], [beta, 10, null, "", 2]]);
const other = goods("碎石 · Fragment", "碎石", "Fragment", false, [[beta, 70, 2]]);
const pack = goods("碎石 · 每组", "碎石", "Shard", true, [[alpha, 25, 1]]);
const gated = goods("宝珠", "宝珠", "Orb", false, [[alpha, 1500, 1, "After quest"]]);
const products = [stone, other, pack, gated];

function request(product: BasketProduct, quantity: number): BasketItem {
  const { nameZh, nameEn, set } = product.lots[0]!;
  return { nameZh, nameEn, set, quantity };
}

function setup(edition = "detail", searchBuild = "ranked", catalog = products) {
  const close = vi.fn();
  const onQuantityChange = vi.fn();
  const plan = marketPlan(catalog, { detailBuild: edition, searchBuild, selected, close, onQuantityChange });
  document.body.append(plan.element);
  const find = <T extends HTMLElement = HTMLElement>(part: string) =>
    plan.element.querySelector<T>(".market-plan__" + part)!;
  const many = (part: string) => [...plan.element.querySelectorAll<HTMLElement>(".market-plan__" + part)];
  const add = find<HTMLButtonElement>("add");
  const toggle = find<HTMLButtonElement>("toggle");
  const put = (product: BasketProduct, amount: number) => {
    plan.update(product, amount);
    expect(add.disabled).toBe(false);
    add.click();
  };
  return {
    plan, find, many, close, onQuantityChange, add, toggle, put, body: find("body"),
    total: find("total"), copy: find<HTMLButtonElement>("copy"),
  };
}

function enter(input: HTMLInputElement, value: string) {
  input.value = value;
  input.dispatchEvent(new Event("input"));
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  setLocale("zh", false);
  document.body.replaceChildren();
  window.sessionStorage.clear();
});

describe("shopping across Reforged shops", () => {
  it("adds and replaces one product explicitly and keeps the basket independent of the active offer", () => {
    const { plan, put, add, toggle, body, total, find } = setup();
    expect(body.hidden).toBe(true);
    expect(toggle.getAttribute("aria-controls")).toBe(body.id);
    expect(toggle.dataset.count).toBe("0");
    expect(toggle.hidden).toBe(true);
    for (const bad of [0, -1, 2.3, 10_000, NaN]) {
      plan.update(stone, bad);
      expect(add.disabled).toBe(true);
    }
    plan.update(undefined, 3);
    expect(add.disabled).toBe(true);
    expect(add.hidden).toBe(true);
    put(stone, 6);
    expect(add.hidden).toBe(false);
    expect(toggle.hidden).toBe(false);
    expect(toggle.dataset.count).toBe("1");
    expect(body.hidden).toBe(true);
    expect(add.dataset.mode).toBe("current");
    expect(add.disabled).toBe(true);
    expect(plan.quantityFor(stone)).toBe(6);
    expect(plan.quantityFor(pack)).toBe(1);
    plan.update(stone, 4);
    expect(add.dataset.mode).toBe("update");
    expect(add.title).toContain("6 → 4");
    add.focus();
    add.click();
    expect(document.activeElement).toBe(toggle);
    expect(plan.size).toBe(1);
    plan.update(undefined, 0);
    toggle.click();
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(find<HTMLInputElement>("quantity").value).toBe("4");
    expect(total.dataset.runes).toBe("31");
    expect(total.dataset.complete).toBe("true");
    expect(plan.quantityFor(undefined)).toBe(1);
  });

  it("keeps bilingual collisions, sets, shortages, finite price tiers and discounts separate", () => {
    const { put, many, find, toggle, total } = setup();
    put(stone, 5);
    put(pack, 2);
    put(other, 3);
    put(gated, 4);
    toggle.click();
    expect(many("item").map(row => row.dataset.title)).toEqual([stone.title, pack.title, other.title, gated.title]);
    expect(many("shop").map(row => [row.dataset.merchant, row.dataset.subtotal])).toEqual([[alpha, "46"], [beta, "160"]]);
    expect(many("line").map(row => [row.dataset.title, row.dataset.quantity, row.dataset.price, row.dataset.subtotal]))
      .toEqual([[stone.title, "2", "6", "12"], [stone.title, "1", "9", "9"], [pack.title, "1", "25", "25"],
        [stone.title, "2", "10", "20"], [other.title, "2", "70", "140"]]);
    expect(total.dataset.runes).toBe("206");
    expect(total.dataset.complete).toBe("false");
    expect(total.textContent).toContain("可购小计");
    expect(many("shortage").map(row => [row.dataset.title, row.dataset.missing]))
      .toEqual([[pack.title, "1"], [other.title, "1"], [gated.title, "4"]]);
    expect(find("shortage").textContent).toContain("1 组");
  });

  it("rejects invalid drafts without destroying focus or showing stale totals, then recovers", () => {
    const { plan, put, find, many, onQuantityChange, toggle, total, copy } = setup();
    put(gated, 1);
    put(stone, 3);
    toggle.click();
    const input = many("quantity")[1] as HTMLInputElement;
    input.focus();
    for (const value of ["", "0", "-1", "1.2", "1e3", "10000"]) {
      enter(input, value);
      expect(input.getAttribute("aria-invalid")).toBe("true");
      expect(document.activeElement).toBe(input);
      expect(total.dataset.runes).toBeUndefined();
      expect(copy.disabled).toBe(true);
      expect(many("shop")).toHaveLength(0);
      expect(onQuantityChange).not.toHaveBeenCalled();
    }
    enter(input, "5");
    expect(input.getAttribute("aria-invalid")).toBe("false");
    expect(total.dataset.runes).toBe("41");
    expect(onQuantityChange).toHaveBeenLastCalledWith(5);
    many("remove")[1]!.click();
    expect(onQuantityChange).toHaveBeenLastCalledWith(1);
    expect(plan.quantityFor(stone)).toBe(1);
    expect(document.activeElement).toBe(find("quantity"));
    expect(total.dataset.runes).toBe("0");
    expect(total.textContent).toContain("暂无无条件库存");
    expect(many("shop")).toHaveLength(0);
    find("remove").click();
    expect(plan.size).toBe(0);
    expect(toggle.disabled).toBe(true);
    expect(setup().plan.size).toBe(0);
  });

  it("keeps removals and independent edits when a different field is temporarily blank", () => {
    const { put, toggle, many, total } = setup();
    put(stone, 3);
    put(pack, 1);
    put(gated, 2);
    toggle.click();
    enter(many("quantity")[0] as HTMLInputElement, "");
    enter(many("quantity")[1] as HTMLInputElement, "2");
    many("remove")[2]!.click();
    expect(total.dataset.runes).toBeUndefined();
    expect(basketSession("detail", "ranked").read()).toEqual([request(stone, 3), request(pack, 2)]);
    enter(many("quantity")[0] as HTMLInputElement, "1");
    expect(total.dataset.runes).toBe("31");
  });

  it("validates batch imports atomically, combines duplicates and skips stale storage", () => {
    const { plan, put, toggle, body, total } = setup();
    put(stone, 8);
    expect(plan.replace([])).toBe(false);
    expect(plan.replace([{ ...request(stone, 3), nameZh: "同名" }])).toBe(false);
    expect(plan.replace([request(stone, 9999), request(stone, 1)])).toBe(false);
    expect(plan.quantityFor(stone)).toBe(8);
    expect(body.hidden).toBe(true);
    expect(plan.replace([request(stone, 1), request(stone, 2), request(pack, 1)])).toBe(true);
    expect(toggle.dataset.count).toBe("2");
    expect(body.hidden).toBe(false);
    expect(total.dataset.runes).toBe("46");
    expect(setup("other").plan.size).toBe(0);
    expect(setup("detail", "new").plan.size).toBe(0);
    expect(setup("detail", "ranked", [stone]).plan.size).toBe(0);
    const restored = setup();
    expect(restored.body.hidden).toBe(true);
    expect(restored.plan.quantityFor(stone)).toBe(3);
    expect(restored.plan.size).toBe(2);
    expect(basketSession("detail", "ranked").read()).toEqual([request(stone, 3), request(pack, 1)]);
  });

  it("retains in-memory edits when storage fails and links shops to the selected library in English", () => {
    setLocale("en", false);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("quota"); });
    const { find, toggle, close, put, total } = setup();
    put(stone, 2);
    expect(find("session").textContent).toContain("Tab storage unavailable");
    toggle.click();
    expect(total.textContent).toContain("12 runes");
    const seller = find<HTMLAnchorElement>("seller");
    const href = new URL(seller.href);
    expect(href.searchParams.get("dataset")).toBe("reforged-guide");
    expect(href.searchParams.get("datasets")).toBe(selected.join(","));
    expect(href.searchParams.get("lang")).toBe("en");
    expect(decodeURIComponent(href.hash)).toBe("#/entry/" + alpha);
    seller.addEventListener("click", event => event.preventDefault());
    seller.dispatchEvent(new MouseEvent("click", { ctrlKey: true, cancelable: true }));
    expect(close).not.toHaveBeenCalled();
    seller.click();
    expect(close).toHaveBeenCalledOnce();
  });

  it("does not interrupt a later edit when clipboard permission is denied", async () => {
    let deny!: () => void;
    const writeText = () => new Promise<void>((_, reject) => { deny = () => reject(new Error("denied")); });
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const { put, toggle, copy, find } = setup();
    put(stone, 2);
    toggle.click();
    const manual = find<HTMLTextAreaElement>("manual");
    const scroll = manual.scrollIntoView = vi.fn();
    const editor = find<HTMLInputElement>("quantity");
    copy.focus();
    copy.click();
    editor.focus();
    deny();
    await vi.waitFor(() => expect(manual.hidden).toBe(false));
    expect(manual.value).toContain("Alpha · 12 卢恩");
    expect(document.activeElement).toBe(editor);
    expect(scroll).not.toHaveBeenCalled();
    copy.focus();
    copy.click();
    deny();
    await vi.waitFor(() => expect(scroll).toHaveBeenCalledOnce());
    expect(manual.selectionEnd).toBe(manual.value.length);
  });

  it("copies tiers, exclusions and shortages, ignores late completion and offers a manual fallback", async () => {
    let complete!: () => void;
    const copyText = vi.fn(() => new Promise<void>(resolve => { complete = resolve; }));
    vi.stubGlobal("navigator", { clipboard: { writeText: copyText } });
    const { put, toggle, copy, find } = setup();
    put(stone, 4);
    put(gated, 3);
    toggle.click();
    copy.click();
    expect(copyText).toHaveBeenCalledWith(expect.stringContaining("无条件原价"));
    expect(copyText).toHaveBeenCalledWith(expect.stringContaining("Alpha · 21 卢恩"));
    expect(copyText).toHaveBeenCalledWith(expect.stringContaining("6 × 2 件 = 12 卢恩"));
    expect(copyText).toHaveBeenCalledWith(expect.stringContaining("宝珠 · 缺 3 件"));
    enter(find<HTMLInputElement>("quantity"), "2");
    complete();
    await Promise.resolve();
    expect(find("message").textContent).toBe("");
    copyText.mockRejectedValueOnce(new Error("denied"));
    copy.click();
    await vi.waitFor(() => expect(find("manual").hidden).toBe(false));
    expect(find<HTMLTextAreaElement>("manual").value).toContain("Alpha · 12 卢恩");
    copyText.mockResolvedValueOnce(undefined);
    copy.click();
    await vi.waitFor(() => expect(find("message").textContent).toContain("采购单已复制"));
    expect(find("manual").hidden).toBe(true);
  });
});
