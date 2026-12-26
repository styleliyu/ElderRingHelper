import { t } from "../i18n";
import type { BasketItem, BasketProduct } from "./merchant-basket";
import "./market-ingredients.css";

export interface IngredientNeed {
  id: string;
  nameZh: string;
  nameEn: string;
  missing: number;
}

export interface IngredientOffer {
  entity_id: string;
  name_zh: string;
  name_en: string;
  merchant_id: string;
  version: string;
  revision: string;
  price: number;
  limit: number | null;
}

type Market = { list: readonly BasketProduct[]; version: string; revision: string };
type Plan = { readonly size: number; replace(items: readonly BasketItem[]): boolean };
const MAX_QUANTITY = 9999;

function node<K extends keyof HTMLElementTagNameMap>(tag: K, part: string, text?: string) {
  const element = document.createElement(tag);
  element.className = "market-ingredients__" + part;
  if (text) element.textContent = text;
  return element;
}

function validText(value: string): boolean {
  return typeof value === "string" && !!value && value === value.trim() && !/[\p{Cc}\p{Cs}]/u.test(value);
}

function positive(value: number): boolean {
  return Number.isSafeInteger(value) && value > 0;
}

function runes(value: number): string {
  return value.toLocaleString("en-US") + t(" 卢恩", " runes");
}

function hasRestrictions(row: object): boolean {
  return ("set" in row && row.set !== false) || ("pack" in row && row.pack !== false)
    || ("condition" in row && row.condition !== "");
}

function quote(need: IngredientNeed, needs: readonly IngredientNeed[], offers: readonly IngredientOffer[], data: Market) {
  const { id, nameZh, nameEn, missing } = need;
  if (![id, nameZh, nameEn, data.version, data.revision].every(validText) || !positive(missing)
    || !/^er:material:reforged-guide-[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id)) return;

  // A shopping-list line has no entry ID. Reject competing bindings in either
  // direction before reducing a reviewed material to its bilingual item key.
  const matches = offers.filter(row => row && (row.entity_id === id || row.name_zh === nameZh && row.name_en === nameEn));
  const proof = matches[0];
  if (matches.length !== 1 || !proof || proof.entity_id !== id || proof.name_zh !== nameZh || proof.name_en !== nameEn
    || proof.version !== data.version || proof.revision !== data.revision || !validText(proof.merchant_id) || hasRestrictions(proof)
    || !/^er:npc:reforged-guide-merchant-[a-z0-9]+(?:-[a-z0-9]+)*$/.test(proof.merchant_id)
    || !positive(proof.price) || (proof.limit !== null && (!positive(proof.limit)
      || !Number.isSafeInteger(proof.price * proof.limit)))) return;
  if (needs.filter(row => row.id === id || row.nameZh === nameZh && row.nameEn === nameEn).length !== 1) return;
  const products = data.list.filter(product => Array.isArray(product?.lots)
    && product.lots.some(lot => lot?.nameZh === nameZh && lot.nameEn === nameEn));
  const product = products[0];
  const lot = product?.lots[0];
  if (products.length !== 1 || !product || !validText(product.title) || product.lots.length !== 1
    || !lot || lot.set !== false || lot.condition !== "" || hasRestrictions(lot)
    || lot.merchantId !== proof.merchant_id || !validText(lot.merchant)
    || lot.price !== proof.price || lot.limit !== proof.limit) return;
  const available = Math.min(missing, lot.limit ?? missing);
  const quantity = Math.min(available, MAX_QUANTITY);
  const subtotal = lot.price * quantity;
  if (!Number.isSafeInteger(subtotal)) return;
  const item: BasketItem = { nameZh, nameEn, set: false, quantity };
  return { lot, item, subtotal, capped: quantity < available };
}

function ingredientRow(need: IngredientNeed, offer: ReturnType<typeof quote>) {
  const row = node("li", "row");
  row.dataset.ingredient = need.id;
  const name = t(need.nameZh, need.nameEn);
  row.append(node("strong", "name", (validText(name) ? name : t("未识别原料", "Unknown ingredient"))
    + (positive(need.missing) ? t(" · 缺 ", " · Need ") + need.missing : "")));
  if (!offer) {
    row.dataset.state = "unverified";
    row.append(node("span", "unknown", t("货源未核实 · 不计价", "Unverified · excluded")));
    return row;
  }
  const { lot, item, subtotal, capped } = offer;
  const short = need.missing - item.quantity;
  row.dataset.state = short ? "partial" : "verified";
  row.dataset.quantity = String(item.quantity);
  const cap = lot.limit === null ? t("不限量", "Unlimited") : t("限购 ", "Limit ") + lot.limit;
  const status = capped ? t("本单可列 ", "List allows ") : t("可购 ", "Buy ");
  const unit = t("单价 " + runes(lot.price), runes(lot.price) + " each");
  row.append(
    node("strong", "buy", status + item.quantity + " · " + runes(subtotal)),
    node("span", "seller", lot.merchant + " · " + unit + " · " + cap),
  );
  if (short) row.append(node("span", "short", t("仍缺 ", "Still short ") + short));
  return row;
}

function actions(items: readonly BasketItem[], plan: Plan) {
  const area = node("div", "actions");
  const status = node("p", "status");
  status.setAttribute("role", "status");
  const button = (part: string, title: string) => {
    const control = node("button", part, title);
    control.type = "button";
    control.classList.add("button", part === "cancel" ? "button--quiet" : "button--secondary");
    return control;
  };
  const apply = button("apply", t("导入可购原料", "Import available ingredients"));
  const cancel = button("cancel", t("取消", "Cancel"));
  const confirm = button("confirm", t("确认替换", "Confirm replacement"));
  apply.disabled = !items.length;
  cancel.hidden = confirm.hidden = true;
  area.append(status, apply, cancel, confirm);
  let pending: number | null = null;

  function finish(message: string, focus = true) {
    pending = null;
    status.textContent = message;
    apply.hidden = false;
    cancel.hidden = confirm.hidden = true;
    if (focus) apply.focus({ preventScroll: true });
  }

  function replace() {
    let updated = false;
    try { updated = plan.replace(items); } catch { /* Keep the panel usable for a retry. */ }
    finish(updated ? t("已更新采购单，制作清单保持不变。", "Shopping list updated. Crafting list unchanged.")
      : t("未能导入，请核对数量后重试。", "Import failed. Check the quantities and try again."));
  }

  apply.onclick = () => {
    if (!items.length || pending !== null) return;
    if (plan.size === 0) return replace();
    pending = plan.size;
    status.textContent = t("采购单已有 " + pending + " 种商品。要全部替换为本次可购原料吗？",
      "Replace " + (pending === 1 ? "the existing shopping list item" : "all " + pending + " shopping list items")
      + " with the available ingredients?");
    apply.hidden = true;
    cancel.hidden = confirm.hidden = false;
    cancel.focus({ preventScroll: true });
  };
  cancel.onclick = () => finish(t("已保留原采购单。", "Existing shopping list kept."));
  confirm.onclick = () => {
    if (pending === null) return;
    if (pending !== plan.size) return finish(t("采购单已变更，请重新确认。", "Shopping list changed. Please confirm again."));
    replace();
  };
  area.addEventListener("focusout", event => {
    if (pending !== null && event.relatedTarget instanceof Node && !area.contains(event.relatedTarget)) finish("", false);
  });
  return area;
}

export function marketIngredients(
  needs: readonly IngredientNeed[], offers: readonly IngredientOffer[] | undefined, data: Market, plan: Plan,
): HTMLElement {
  const section = document.createElement("section");
  section.className = "market-ingredients";
  section.tabIndex = -1;
  const title = t("制作缺料", "Missing ingredients");
  section.setAttribute("aria-label", title);
  const header = node("div", "header");
  header.append(node("h3", "title", title));
  section.append(header);
  const requested = needs.filter(need => need && need.missing !== 0);
  if (!requested.length) {
    section.append(node("p", "note", t("制作清单没有缺料。", "No missing ingredients.")));
    return section;
  }

  const verified = node("ul", "list");
  const unknown = node("ul", "list");
  const items: BasketItem[] = [];
  let total = 0;
  for (const need of requested) {
    const result = Array.isArray(offers) && Array.isArray(data.list) ? quote(need, requested, offers, data) : undefined;
    if (result) {
      items.push(result.item);
      total += result.subtotal;
      verified.append(ingredientRow(need, result));
    } else unknown.append(ingredientRow(need, undefined));
  }
  if (items.length) section.append(verified);
  if (unknown.childElementCount > 3) {
    const extra = node("details", "extra");
    extra.append(node("summary", "summary", t("货源未核实 · ", "Unverified ingredients · ") + unknown.childElementCount), unknown);
    section.append(extra);
  } else if (unknown.childElementCount) section.append(unknown);
  const valid = items.length && Number.isSafeInteger(total);
  if (valid) header.append(node("strong", "subtotal", t("可购小计 ", "Available subtotal ") + runes(total)));
  const note = !items.length
    ? t("没有已核实的同版单件货源，采购单保持不变。", "No verified single-item offers for this edition. Shopping list unchanged.")
    : !valid ? t("金额超出可计算范围，无法导入。", "The total is too large to import.")
      : t("按尚未购买时的限量和原价估算。只导入可购数量。", "Uses starting stock and regular prices. Only available quantities are imported.");
  section.append(node("p", "note", note), actions(valid ? items : [], plan));
  return section;
}
