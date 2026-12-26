import { MARKET_OWNER, type MarketContext } from "../components/merchant-button";
import { isEn, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { inventory, type Offer, type StockDetail } from "./guide-stock-data";
import { cheapestLots } from "./merchant-prices";
import { basketKey } from "./merchant-basket";
import { marketPlan } from "./market-plan";
import { marketIngredients, type IngredientOffer } from "./market-ingredients";
import "./merchant-market.css";

type StockPage = {
  dataset_id: string; build_id: string; search_build_id: string; shops: StockDetail[];
  ingredient_offers?: IngredientOffer[];
};
type Lot = Offer & { merchantId: string; merchant: string };
type Product = { title: string; keywords: string; lots: Lot[]; merchants: Set<string> };

function node<K extends keyof HTMLElementTagNameMap>(tag: K, className: string, text?: string) {
  const item = document.createElement(tag);
  item.className = className;
  if (text) item.textContent = text;
  return item;
}

function normalized(text: string): string {
  return text.normalize("NFKC").toLowerCase().replace(/[’‘]/gu, "'").replace(/[\s【】[\]]/gu, "");
}

function runes(value: number): string {
  return value.toLocaleString("en-US") + t(" 卢恩", " runes");
}

export function priceIndex(page: StockPage, context: Pick<MarketContext, "count" | "shop" | "detailBuild">) {
  if (page.dataset_id !== MARKET_OWNER || !page.build_id?.trim() || !page.search_build_id?.trim()
      || (context.detailBuild && context.detailBuild !== page.build_id) || !Array.isArray(page.shops)
      || !page.shops.length || (context.count !== undefined && page.shops.length !== context.count)) return;
  let version = "", revision = "";
  const merchants = new Set<string>();
  const products = new Map<string, Product>();
  for (const shop of page.shops) {
    const merchantId = shop?.entry?.entity_id;
    if (!merchantId || merchants.has(merchantId)) return;
    const stock = inventory(shop, MARKET_OWNER);
    if (!stock || stock.partial || (version && (version !== stock.version || revision !== stock.revision))) return;
    merchants.add(merchantId);
    version = stock.version;
    revision = stock.revision;
    const merchant = t(shop.entry.name_zh!, shop.entry.name_en!);
    for (const row of stock.rows) {
      // Translation collisions and single items vs bundles must never share a budget.
      const key = basketKey(row);
      let product = products.get(key);
      if (!product) {
        product = {
          title: row.name + (row.set ? t(" · 每组", " · per set") : ""),
          keywords: normalized(row.nameZh) + "\n" + normalized(row.nameEn), merchants: new Set(), lots: [],
        };
        products.set(key, product);
      }
      product.lots.push({ ...row, merchantId, merchant });
      product.merchants.add(merchantId);
    }
  }
  if (context.shop && !merchants.has(context.shop)) return;
  const collator = new Intl.Collator(isEn() ? "en" : "zh-CN", { numeric: true });
  const seen = new Set<string>(), shared = new Set<string>();
  for (const { title } of products.values()) {
    if (seen.has(title)) shared.add(title);
    seen.add(title);
  }
  for (const product of products.values()) {
    if (shared.has(product.title)) {
      const item = product.lots[0]!;
      product.title += " · " + t(item.nameEn, item.nameZh);
    }
  }
  const list = [...products.values()].sort((a, b) => b.merchants.size - a.merchants.size
    || collator.compare(a.title, b.title));
  for (const product of list) {
    product.lots.sort((a, b) => Number(!!a.condition) - Number(!!b.condition) || a.price - b.price);
  }
  return {
    version, revision, list, shops: merchants.size, detailBuild: page.build_id,
    searchBuild: page.search_build_id, ingredients: page.ingredient_offers,
  };
}

type Index = NonNullable<ReturnType<typeof priceIndex>>;

function displayPrices(host: HTMLElement, product: Product, amount: number, ctx: MarketContext, close: () => void) {
  const { lots } = product;
  const budget = cheapestLots(lots, amount);
  const summary = node("output", "market-total");
  const unit = lots[0]?.set ? t("组", " sets") : t("件", " units");
  if (!budget) {
    summary.textContent = t("请填写 1 至 9,999 的整数。", "Enter a whole number from 1 to 9,999.");
  } else {
    summary.dataset.total = String(budget.total);
    summary.dataset.missing = String(budget.missing);
    const available = amount - budget.missing;
    summary.textContent = budget.missing === 0
      ? t("最低原价合计 ", "Lowest regular total ") + runes(budget.total)
      : available ? t("可购小计 ", "Available subtotal ") + runes(budget.total)
        : t("仅有附带条件的库存", "No unconditional stock");
    if (budget.missing) summary.append(node("span", "market-short",
      t("还缺 ", "Short by ") + budget.missing + unit));
  }
  const list = node("ul", "market-offers");
  const picks = new Map(budget?.picks.map(pick => [pick.index, pick]));
  lots.forEach((lot, index) => {
    const row = node("li", "market-lot");
    row.dataset.merchant = lot.merchantId;
    row.dataset.price = String(lot.price);
    row.dataset.limit = lot.limit === null ? "" : String(lot.limit);
    const name = node("a", "market-seller", lot.merchant);
    name.href = selectionHref(MARKET_OWNER, ctx.selected, entryHash(lot.merchantId));
    name.onclick = event => {
      if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) close();
    };
    const price = node("span", "market-price", runes(lot.price) + (lot.set ? t(" / 组", " / set") : ""));
    const cap = lot.limit === null ? t("不限量", "Unlimited") : t("限购 ", "Limit ") + lot.limit;
    const stock = node("span", "market-stock", cap);
    if (lot.condition) stock.append(" · " + lot.condition);
    if (lot.discount) stock.append(t(" · 取得誓约后咖列售价 ", " · At Kalé with pledge ") + runes(lot.discount));
    row.append(name, price, stock);
    const take = picks.get(index);
    if (take) {
      row.dataset.chosen = "true";
      row.append(node("strong", "market-take", "× " + take.quantity + " · " + runes(take.subtotal)));
    }
    list.append(row);
  });
  host.replaceChildren(summary, list);
}

function renderMarket(host: HTMLElement, data: Index, ctx: MarketContext, close: () => void) {
  const count = node("p", "market-meta", t(
    "重铸 " + data.version + " · " + data.shops + " 家商店 · " + data.list.length + " 种商品",
    "Reforged " + data.version + " · " + data.shops + " shops · " + data.list.length + " products",
  ));
  count.title = data.revision;
  const controls = node("div", "market-controls");
  const query = node("input", "market-query");
  query.type = "search";
  query.name = "market-query";
  query.maxLength = 150;
  query.placeholder = t("输入中英文商品名", "Chinese or English item name");
  query.setAttribute("aria-label", query.placeholder);
  const found = node("span", "market-found");
  const product = node("select", "market-product");
  product.name = "market-product";
  product.setAttribute("aria-label", t("选择商品", "Select item"));
  const quantity = node("input", "market-quantity");
  quantity.name = "market-quantity";
  quantity.type = "text";
  quantity.inputMode = "numeric";
  quantity.value = "1";
  quantity.maxLength = 5;
  const label = node("label", "market-amount", t("数量", "Qty"));
  label.append(quantity);
  controls.append(query, found, product, label);
  const guide = node("p", "market-help", t(
    "按尚未购买、各店原价计算。附带条件的货源和誓约折扣只列出供参考。点击商人查看完整库存。",
    "Assumes no prior purchases. Conditional stock and pledge discounts are shown only for reference. Open a merchant to see the full inventory.",
  ));
  const offers = node("div", "market-results");
  const plan = marketPlan(data.list, {
    detailBuild: data.detailBuild, searchBuild: data.searchBuild, selected: ctx.selected, close,
    onQuantityChange(amount) {
      quantity.value = String(amount);
      display();
    },
  });
  const materials = ctx.needs?.length && ctx.detailBuild === data.detailBuild
    ? marketIngredients(ctx.needs, data.ingredients, data, plan) : null;
  let previous: Product | undefined;
  const display = () => {
    const current = product.value ? data.list[Number(product.value)] : undefined;
    if (current !== previous) {
      quantity.value = String(plan.quantityFor(current));
      previous = current;
    }
    const raw = quantity.value.trim();
    const valid = /^[1-9]\d{0,3}$/u.test(raw);
    quantity.setAttribute("aria-invalid", String(!valid));
    quantity.disabled = !current;
    plan.update(current, valid ? Number(raw) : 0);
    if (current) displayPrices(offers, current, valid ? Number(raw) : 0, ctx, close);
    else offers.replaceChildren(node("p", "market-empty", t(
      "已收录的库存里未找到该商品。试试名称中的几个字。", "No recorded stock for that name. Try a shorter phrase.",
    )));
  };
  const filter = () => {
    const term = normalized(query.value);
    const options: HTMLOptionElement[] = [];
    data.list.forEach((item, index) => {
      if (!item.keywords.includes(term)) return;
      const option = new Option(item.title + t(" · " + item.merchants.size + " 家", " · " + item.merchants.size + (item.merchants.size === 1 ? " shop" : " shops")), String(index));
      if (term && item.keywords.split("\n").includes(term)) options.unshift(option);
      else options.push(option);
    });
    found.textContent = t(options.length + " 种", options.length + " found");
    product.replaceChildren(...options);
    product.disabled = !options.length;
    display();
  };
  query.oninput = filter;
  product.onchange = display;
  quantity.oninput = display;
  host.replaceChildren(count);
  if (materials) host.append(materials);
  host.append(controls, plan.element, guide, offers);
  query.value = ctx.query ?? "";
  filter();
  (materials ?? query).focus();
}

export function openMerchantMarket(ctx: MarketContext, trigger: HTMLButtonElement): void {
  if (ctx.signal.aborted || !ctx.selected.includes(MARKET_OWNER)) return;
  const controller = new AbortController();
  const dialog = node("dialog", "merchant-market");
  const title = t("重铸商店比价", "Reforged shop prices");
  dialog.setAttribute("aria-label", title);
  const header = node("header", "market-heading");
  const dismiss = node("button", "button button--quiet", t("关闭", "Close"));
  dismiss.type = "button";
  dismiss.dataset.action = "market-close";
  header.append(node("h2", "market-title", title), dismiss);
  const body = node("div", "market-body");
  dialog.append(header, body);
  function close() {
    if (controller.signal.aborted) return;
    controller.abort();
    ctx.signal.removeEventListener("abort", close);
    if (dialog.open && typeof dialog.close === "function") dialog.close();
    dialog.remove();
    if (!ctx.signal.aborted && trigger.isConnected) trigger.focus({ preventScroll: true });
  }
  async function load() {
    body.replaceChildren(node("p", "market-meta", t("正在读取商店库存…", "Loading shop inventories…")));
    try {
      const page = await ctx.load<StockPage>(controller.signal);
      if (controller.signal.aborted) return;
      const data = priceIndex(page, ctx);
      if (data) {
        renderMarket(body, data, ctx, close);
        return;
      }
    } catch {
      if (controller.signal.aborted) return;
    }
    const retry = node("button", "button button--secondary", t("重新读取", "Retry"));
    retry.type = "button";
    retry.onclick = load;
    body.replaceChildren(node("p", "market-meta", t(
      "无法核对同版完整库存，请重试或刷新页面。", "Could not verify a complete inventory for this edition. Retry or refresh the page.",
    )), retry);
  }
  dismiss.onclick = close;
  dialog.oncancel = event => { event.preventDefault(); close(); };
  dialog.onclose = close;
  ctx.signal.addEventListener("abort", close, { once: true });
  document.body.append(dialog);
  if (dialog.showModal) dialog.showModal();
  else dialog.setAttribute("open", "");
  void load();
}
