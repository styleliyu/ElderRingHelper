import { componentElement, textLink } from "../dom";
import type { EntryDetailResponse } from "../api/types";
import { t } from "../i18n";
import { entryHash } from "../router";
import { inventory, type Offer } from "./guide-stock-data";
import { stockItemLinks } from "./merchant-reading";
import "./guide-stock.css";

function purchaseCost({ limit, price }: Offer, amount: unknown): number | null {
  if (typeof amount !== "number" || !Number.isSafeInteger(amount) || amount < 0
    || (limit !== null && amount > limit)) return null;
  const cost = amount * price;
  return Number.isSafeInteger(cost) ? cost : null;
}

function budgetSession(detail: EntryDetailResponse, dataset: string, shop: NonNullable<ReturnType<typeof inventory>>) {
  const { build_id, data_version, entry } = detail;
  if (shop.partial || typeof build_id !== "string" || !build_id.trim()
    || (data_version != null && (typeof data_version !== "string" || !data_version.trim()))) return;
  const key = "guideStock:v1:" + JSON.stringify([
    dataset, build_id, data_version, shop.version, shop.revision, entry.entity_id,
  ]);
  // Keep the exact bilingual tier order. A name alone cannot distinguish two prices or packs.
  const stock = JSON.stringify([key, entry.name_en, entry.name_zh, shop.pledge,
    shop.raw.map(f => [f.label_zh, f.label_en, f.value_zh, f.value_en])]);

  function clear(): boolean {
    try { window.sessionStorage.removeItem(key); return true; }
    catch { return false; }
  }

  function read(): number[] | undefined {
    let raw: string | null;
    try { raw = window.sessionStorage.getItem(key); }
    catch { return; }
    if (raw === null) return;
    try {
      const saved = raw.length <= 65536 ? JSON.parse(raw) : null;
      const amounts: unknown = saved?.quantities;
      if (saved?.stock === stock && Array.isArray(amounts) && amounts.length === shop.rows.length) {
        const total = shop.rows.reduce((sum, row, i) => sum + (purchaseCost(row, amounts[i]) ?? NaN), 0);
        if (total > 0 && Number.isSafeInteger(total)) return amounts;
      }
    } catch { /* Ignore damaged records and discard them below. */ }
    clear();
  }

  function save(quantities: number[]): boolean {
    if (!quantities.some(Boolean)) return clear();
    try {
      window.sessionStorage.setItem(key, JSON.stringify({ stock, quantities }));
      return true;
    } catch {
      clear();
      return false;
    }
  }
  return { read, save };
}

const node = componentElement("guide-stock");

function runes(amount: number): string {
  return amount.toLocaleString("en-US") + t(" 卢恩", " runes");
}

function offerRow(offer: Offer, index: number, itemId?: string) {
  const { name, price, limit, set, condition, discount } = offer;
  const row = node("li", "row");
  row.dataset.offerIndex = String(index + 1);
  const product = node("div", "product");
  const cap = limit === null ? t("不限量", "Unlimited")
    : set ? t("限购 " + limit + " 组", "Stock " + limit + (limit === 1 ? " set" : " sets"))
      : t("限购 " + limit, "Stock " + limit);
  const unit = set ? t("每组 " + runes(price), runes(price) + " per set")
    : t("单价 " + runes(price), runes(price) + " each");
  const title = node("strong", "name");
  title.append(itemId ? textLink(entryHash(itemId), name, "text-link mod-fact__target") : name);
  product.append(title, node("span", "price", cap + " · " + unit));
  if (condition) product.append(node("span", "condition", condition));
  if (discount) product.append(node("span", "condition", t(
    "持誓约在咖列处 " + runes(discount), "At Kalé with the pledge · " + runes(discount),
  )));
  const input = node("input", "quantity");
  input.type = "number";
  input.inputMode = "numeric";
  input.min = "0";
  if (limit !== null) input.max = String(limit);
  input.step = "1";
  input.value = "0";
  input.autocomplete = "off";
  const label = set ? t("购买组数", "Sets") : t("购买数量", "Quantity");
  input.setAttribute("aria-label", [label, index + 1, name, unit, cap, condition].filter(Boolean).join(" · "));
  input.addEventListener("focus", () => input.select());
  const subtotal = node("span", "subtotal");
  row.append(product, input, subtotal);

  function update(): number | null {
    const quantity = input.value || "0";
    const amount = Number(quantity);
    const cost = !input.validity.badInput && /^\d+$/.test(quantity) ? purchaseCost(offer, amount) : null;
    input.setAttribute("aria-invalid", String(cost === null));
    subtotal.textContent = cost !== null ? runes(cost) : (limit !== null && amount > limit
      ? t("最多 " + limit, "Max " + limit) : t("请检查数量", "Check quantity"));
    return cost;
  }
  return { offer, row, input, update };
}

export function guideStock(
  detail: EntryDetailResponse, dataset: string,
): { element: HTMLElement; keys: Set<string> } | null {
  const shop = inventory(detail, dataset);
  if (!shop) return null;
  const { rows, version, keys, pledge, partial } = shop;
  const element = document.createElement("details");
  element.className = "guide-stock";
  const summary = node("summary", "summary");
  const finite = rows.filter(row => row.limit !== null);
  const preview = node("span", "preview");
  const session = budgetSession(detail, dataset, shop);
  const notice = node("span", "session");
  notice.setAttribute("aria-live", "polite");
  summary.append(node("strong", "title", t("商店库存与预算", "Shop inventory & budget")),
    node("span", "info", t("库存版本 ", "Inventory ") + version), preview, notice);
  element.append(summary);
  if (partial) element.append(node("p", "notice", t(
    "仅列已确认的库存，其他商品见原文。",
    "Only verified stock is included. See the entry text for the remaining goods.",
  )));
  const hasPack = finite.some(row => row.pack);
  if (pledge) {
    const threshold = t("从零买齐指定限量商品需 " + runes(pledge) + "，可领取供货誓约。",
      "Buying the required limited stock from scratch costs " + runes(pledge) + " and unlocks the Supply Pledge.");
    const pack = hasPack ? t("扩展专属商品不计入。", " Tarnished Pack goods are exempt.") : "";
    element.append(node("p", "pledge", threshold + pack));
  }
  if (rows.some(row => row.discount)) element.append(node("p", "notice", t(
    "合计按本店原价。持有该商人的誓约后，可参考咖列折后价。",
    "Totals use this shop’s prices. Prices at Kalé require this merchant’s pledge and are shown for reference.",
  )));
  const targets = stockItemLinks(detail, dataset, shop);
  const controls = rows.map((offer, index) => offerRow(offer, index, targets.get(offer)));
  const actions = node("div", "actions");
  function action(label: string, quantity: (item: Offer) => number | null): HTMLButtonElement {
    const button = node("button", "action", label);
    button.type = "button";
    button.onclick = () => {
      for (const { input, offer } of controls) {
        const value = quantity(offer);
        if (value !== null) input.value = String(value);
      }
      update();
    };
    return button;
  }
  if (!partial && finite.length) {
    if (pledge) actions.append(action(t("只选誓约所需", "Select pledge requirements only"),
      offer => offer.pack ? 0 : offer.limit ?? 0));
    if (!pledge || hasPack) actions.append(action(
      finite.some(row => row.condition)
        ? t("选满限量（含条件商品）", "Select all limited stock, including conditional items")
        : t("选满限量商品", "Select all limited stock"),
      offer => offer.limit,
    ));
  }
  if (actions.childElementCount) element.append(actions);

  for (const limited of [true, false]) {
    const offers = controls.filter(control => (control.offer.limit !== null) === limited);
    if (!offers.length) continue;
    const title = limited ? t("限量商品", "Limited stock") : t("不限量商品", "Unlimited stock");
    const header = node("div", "header");
    header.append(node("strong", "group", title), node("span", "qty", t("数量", "Quantity")),
      node("span", "amount", t("小计", "Subtotal")));
    const list = node("ul", "list");
    list.setAttribute("aria-label", title);
    list.append(...offers.map(control => control.row));
    element.append(header, list);
  }
  const footer = node("div", "footer");
  const status = node("strong", "total");
  status.setAttribute("role", "status");
  status.tabIndex = -1;
  const clear = action(t("清空数量", "Clear quantities"), () => 0);
  footer.append(status, clear);
  element.append(footer);

  function update(save = true): void {
    let total = 0;
    for (const control of controls) total += control.update() ?? NaN;
    const valid = Number.isSafeInteger(total);
    status.textContent = valid ? t("合计 ", "Total ") + runes(total) : t(
      "请输入 0 或正整数，且不超过限购量。", "Enter whole quantities within the stock limits.",
    );
    preview.textContent = total === 0 ? "" : status.textContent;
    if (valid && !total && document.activeElement === clear) status.focus({ preventScroll: true });
    clear.disabled = valid && total === 0;
    if (save && valid) {
      const stored = session?.save(controls.map(control => Number(control.input.value)));
      notice.textContent = stored || (!session && total === 0) ? "" : t(
        "仅本页可用，刷新后不保留。", "Changes won’t survive a reload.",
      );
    }
  }
  const restored = session?.read();
  if (restored) {
    controls.forEach((control, i) => { control.input.value = String(restored[i]); });
    notice.textContent = t("已恢复本标签页的选购数量。", "Restored shopping quantities for this tab.");
  }
  for (const control of controls) control.input.addEventListener("input", () => update());
  update(false);
  return { element, keys };
}
