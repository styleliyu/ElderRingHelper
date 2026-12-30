import { componentElement, textLink } from "../dom";
import { t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import {
  BASKET_OWNER, basketKey, basketSession, combineBasket, planBasket,
  type BasketItem, type BasketPlan, type BasketProduct,
} from "./merchant-basket";
import "./market-plan.css";

interface PlanContext {
  detailBuild: string;
  searchBuild: string;
  selected: string[];
  close: (link: HTMLAnchorElement) => void;
  onQuantityChange?: (amount: number) => void;
}

const node = componentElement("market-plan");

export function sellerLink(
  shop: { merchantId: string; merchant: string }, selected: string[], close: PlanContext["close"], className: string,
) {
  const link = textLink(selectionHref(BASKET_OWNER, selected, entryHash(shop.merchantId)), shop.merchant, className);
  link.onclick = event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (link.href === location.href) event.preventDefault();
    close(link);
  };
  return link;
}

function button(part: string, title: string) {
  const control = node("button", part, title);
  control.type = "button";
  return control;
}

export function runes(amount: number): string {
  return amount.toLocaleString("en-US") + t(" 卢恩", amount === 1 ? " rune" : " runes");
}

export function units(count: number, set: boolean): string {
  return count + (set ? t(" 组", count === 1 ? " set" : " sets") : t(" 件", count === 1 ? " unit" : " units"));
}

export function marketQuantity(input: HTMLInputElement): number {
  const value = input.value.trim();
  const valid = /^[1-9]\d{0,3}$/u.test(value);
  input.setAttribute("aria-invalid", String(!valid));
  return valid ? Number(value) : 0;
}

export function quantityHint(): string {
  return t("数量须为 1 至 9,999 的整数。", "Enter a whole number from 1 to 9,999.");
}

function summary(plan: BasketPlan): string {
  if (!plan.shops.length) return t("暂无无条件库存", "No unconditional stock");
  const label = plan.shortages.length ? t("可购小计", "Available subtotal") : t("采购合计", "Shopping total");
  return label + " · " + runes(plan.total);
}

function allocation(host: HTMLElement, plan: BasketPlan, ctx: PlanContext): string {
  const text = [t("重铸采购单", "Reforged shopping list"), summary(plan)];
  const scope = t("仅计无条件原价，不含誓约折扣。", "Regular prices only. Excludes conditional stock and pledge discounts.");
  text.push(scope);
  host.append(node("p", "scope", scope));
  if (plan.shortages.length) {
    const missing = node("ul", "shortages");
    for (const { title, missing: count, set } of plan.shortages) {
      const description = title + t(" · 缺 ", " · Short by ") + units(count, set);
      const row = node("li", "shortage", description);
      row.dataset.title = title;
      row.dataset.missing = String(count);
      missing.append(row);
      text.push(description);
    }
    host.append(missing);
  }
  for (const shop of plan.shops) {
    const group = node("section", "shop");
    group.dataset.merchant = shop.merchantId;
    group.dataset.subtotal = String(shop.subtotal);
    const heading = node("h3", "heading");
    const seller = sellerLink(shop, ctx.selected, ctx.close, "market-plan__seller");
    heading.append(seller, node("span", "subtotal", runes(shop.subtotal)));
    const lines = node("ul", "lines");
    text.push("", shop.merchant + " · " + runes(shop.subtotal));
    for (const { title, set, quantity, price, subtotal } of shop.lines) {
      const row = node("li", "line");
      Object.assign(row.dataset, { title, quantity, price, subtotal });
      const amount = price.toLocaleString("en-US") + " × " + units(quantity, set) + " = " + runes(subtotal);
      row.append(node("span", "product", title), node("span", "amount", amount));
      lines.append(row);
      text.push("• " + title + " · " + amount);
    }
    group.append(heading, lines);
    host.append(group);
  }
  return text.join("\n");
}

let nextPlan = 0;

export function marketPlan(products: readonly BasketProduct[], context: PlanContext) {
  const session = basketSession(context.detailBuild, context.searchBuild);
  const productsByKey = new Map<string, BasketProduct>();
  for (const product of products) {
    const lot = product.lots[0];
    if (lot) productsByKey.set(basketKey(lot), product);
  }
  const rows = new Map<string, { item: BasketItem; input: HTMLInputElement }>();
  const element = document.createElement("section");
  element.className = "market-plan";
  element.tabIndex = -1;
  element.setAttribute("aria-label", t("采购单", "Shopping list"));
  const bar = node("div", "bar");
  const add = button("add", "");
  const toggle = button("toggle", "");
  const body = node("div", "body");
  body.id = "market-plan-" + ++nextPlan;
  body.hidden = true;
  toggle.setAttribute("aria-controls", body.id);
  toggle.setAttribute("aria-expanded", "false");
  const sessionNote = node("p", "session");
  sessionNote.setAttribute("role", "status");
  const toolbar = node("div", "toolbar");
  const total = node("output", "total");
  total.setAttribute("aria-atomic", "true");
  const copy = button("copy", t("复制采购单", "Copy list"));
  const message = node("p", "message");
  message.setAttribute("role", "status");
  const manual = node("textarea", "manual");
  manual.setAttribute("aria-label", t("手动复制采购单", "Copy shopping list manually"));
  manual.readOnly = true;
  manual.hidden = true;
  const items = node("ul", "items");
  const schedule = node("div", "schedule");
  bar.append(add, toggle);
  toolbar.append(total, copy);
  body.append(toolbar, message, manual, items, schedule);
  element.append(bar, sessionNote, body);

  let currentKey = "";
  let requested = 0;
  let clipboard = "";
  let revision = 0;
  let invalid = false;
  let malformed = false;
  let plan: BasketPlan | null = null;

  function controls(): void {
    const product = productsByKey.get(currentKey);
    const old = rows.get(currentKey)?.item.quantity;
    const valid = !!product && Number.isSafeInteger(requested) && requested > 0 && requested <= 9999;
    const same = old === requested;
    add.disabled = !valid || same || invalid;
    add.hidden = !product;
    add.dataset.mode = !old ? "add" : same ? "current" : "update";
    add.textContent = !old ? t("加入清单", "Add to list") : same ? t("已加入", "In list") + " ×" + old
      : t("更新数量", "Update qty");
    add.title = !valid ? t("请选择商品并填写有效数量", "Select an item and enter a valid quantity")
      : invalid ? t("先修正采购单", "Check the list first")
      : add.textContent + " · " + product.title + " · " + (old && !same ? old + " → " : "") + requested;
    toggle.dataset.count = String(rows.size);
    toggle.textContent = invalid ? t("修正采购单 · " + rows.size, "Fix list · " + rows.size)
      : t("采购单 · " + rows.size + " 种", "List · " + rows.size);
    toggle.hidden = toggle.disabled = !rows.size;
  }

  function render(): void {
    revision++;
    clipboard = "";
    manual.hidden = true;
    manual.value = message.textContent = "";
    schedule.replaceChildren();
    copy.disabled = !plan || !rows.size;
    delete total.dataset.runes;
    delete total.dataset.complete;
    total.textContent = "";
    if (body.hidden || !rows.size) return;
    if (!plan) {
      total.textContent = malformed
        ? quantityHint()
        : t("请修改数量或移除商品。", "Adjust quantities or remove the item.");
      return;
    }
    total.dataset.runes = String(plan.total);
    total.dataset.complete = String(!plan.shortages.length);
    total.textContent = summary(plan);
    clipboard = allocation(schedule, plan, context);
  }

  function expand(open: boolean): void {
    body.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    render();
  }
  toggle.onclick = () => expand(body.hidden === true);

  function recalculate(save: boolean): void {
    const editors = [...rows.values()];
    const values = editors.map(editor => editor.item);
    malformed = editors.some(editor => editor.input.getAttribute("aria-invalid") === "true");
    // A draft may be blank while another row is removed. Persist only the last valid quantities.
    const checked = planBasket(products, values);
    plan = malformed ? null : checked;
    invalid = !plan;
    if (save && checked) {
      sessionNote.textContent = session.save(values) ? "" : t(
        "无法在本标签页保存，关闭比价窗口后修改会丢失。",
        "Tab storage unavailable. Changes will be lost when the price window closes.",
      );
    }
    controls();
    if (!rows.size || invalid) expand(invalid);
    else render();
  }

  function appendItem(item: BasketItem): void {
    const key = basketKey(item);
    const product = productsByKey.get(key)!;
    const row = node("li", "item");
    row.dataset.title = product.title;
    const input = node("input", "quantity");
    input.type = "text";
    input.inputMode = "numeric";
    input.autocomplete = "off";
    input.value = String(item.quantity);
    input.setAttribute("aria-label", t("数量 · ", "Quantity · ") + product.title);
    const remove = button("remove", t("移除", "Remove"));
    remove.setAttribute("aria-label", remove.textContent + " · " + product.title);
    row.append(node("span", "product", product.title), input, remove);
    items.append(row);
    rows.set(key, { item, input });
    input.oninput = () => {
      const value = marketQuantity(input);
      if (value) item.quantity = value;
      recalculate(!!value);
      if (value && key === currentKey) context.onQuantityChange?.(value);
    };
    remove.onclick = () => {
      const next = row.nextElementSibling ?? row.previousElementSibling;
      rows.delete(key);
      row.remove();
      recalculate(true);
      if (key === currentKey) context.onQuantityChange?.(1);
      const fallback = add.disabled ? element.parentElement?.querySelector<HTMLInputElement>(".market-query") : add;
      (next?.querySelector("input") ?? fallback ?? element).focus();
    };
  }

  function install(values: readonly BasketItem[], replace: boolean): boolean {
    const merged = combineBasket(values);
    if (!merged?.length || !planBasket(products, merged)) return false;
    rows.clear();
    items.replaceChildren();
    merged.forEach(appendItem);
    if (replace) {
      body.hidden = false;
      toggle.setAttribute("aria-expanded", "true");
    }
    recalculate(replace);
    if (replace) context.onQuantityChange?.(rows.get(currentKey)?.item.quantity ?? 1);
    return true;
  }

  add.onclick = () => {
    const product = productsByKey.get(currentKey);
    const lot = product?.lots[0];
    if (!lot || add.disabled) return;
    const editor = rows.get(currentKey);
    if (editor) {
      editor.item.quantity = requested;
      editor.input.value = String(requested);
    } else appendItem({ nameZh: lot.nameZh, nameEn: lot.nameEn, set: lot.set, quantity: requested });
    const focused = document.activeElement === add;
    recalculate(true);
    if (focused) toggle.focus({ preventScroll: true });
  };
  copy.onclick = async () => {
    if (!clipboard) return;
    const version = ++revision;
    try {
      await navigator.clipboard.writeText(clipboard);
      if (version !== revision) return;
      manual.hidden = true;
      message.textContent = t("采购单已复制。", "Shopping list copied.");
    } catch {
      if (version !== revision || !copy.isConnected) return;
      manual.value = clipboard;
      manual.hidden = false;
      message.textContent = t("请手动复制下方清单。", "Copy the list below manually.");
      if (document.activeElement === copy) {
        manual.select();
        manual.scrollIntoView?.({ block: "nearest" });
      }
    }
  };

  function keyOf(product?: BasketProduct): string {
    return product?.lots[0] ? basketKey(product.lots[0]) : "";
  }
  if (!install(session.read(), false)) recalculate(false);
  return {
    element, bar,
    get size() { return rows.size; },
    quantityFor(product?: BasketProduct) { return rows.get(keyOf(product))?.item.quantity ?? 1; },
    replace(items: readonly BasketItem[]) { return install(items, true); },
    update(current: BasketProduct | undefined, amount: number) {
      currentKey = keyOf(current);
      requested = amount;
      controls();
    },
  };
}
