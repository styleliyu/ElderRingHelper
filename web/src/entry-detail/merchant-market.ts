import { button as makeButton, element as node, statusElement } from "../dom";
import { permanentError } from "../api/client";
import { MARKET_OWNER, type MarketContext } from "../components/merchant-button";
import { isEn, t } from "../i18n";
import { onSearchInput } from "../search/interaction";
import { inventory, stockNameKey, type Offer, type StockDetail } from "./guide-stock-data";
import { cheapestLots } from "./merchant-prices";
import { basketKey } from "./merchant-basket";
import { marketPlan, marketQuantity, quantityHint, runes, sellerLink, units } from "./market-plan";
import { marketIngredients, type IngredientOffer } from "./market-ingredients";
import "./merchant-market.css";

type StockPage = {
  dataset_id: string; build_id: string; search_build_id: string; shops: StockDetail[];
  ingredient_offers?: IngredientOffer[];
};
type Lot = Offer & { merchantId: string; merchant: string };
type Product = { title: string; keywords: string; lots: Lot[]; merchants: Set<string> };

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
          keywords: stockNameKey(row.nameZh) + "\n" + stockNameKey(row.nameEn), merchants: new Set(), lots: [],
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

function priceLabel(lot: Lot) {
  return runes(lot.price) + (lot.set ? t(" / 组", " / set") : "");
}

function stockLabel(lot: Lot) {
  const cap = lot.limit === null ? t("不限量", "Unlimited") : t("限购 ", "Limit ") + lot.limit;
  const discount = lot.discount ? t("取得誓约后咖列售价 ", "At Kalé with pledge ") + runes(lot.discount) : "";
  return [cap, lot.condition, discount].filter(Boolean).join(" · ");
}

type Visit = (item: Product, merchantId: string, trigger: HTMLButtonElement) => void;
type Selection = { item: number; query: string; quantity: string; open: Set<string> };
type ReadingPosition = Selection & { shop: string; target: number; top: number };
type MarketView = Selection & {
  trail: ReadingPosition[]; top: number; control: string; focus: number; list: boolean;
  build: string; search: string;
};
type Follow = (link: HTMLAnchorElement) => void;
// History identifies a visit. The unfinished search and quantities stay in this tab's memory.
const returns = new Map<number, { key: string; sheet: boolean; view?: MarketView }>();
let nextVisit = Date.now();

function otherGoods(data: Index, current: Product, seller: Lot, visit: Visit, open: boolean) {
  const { merchantId, merchant } = seller;
  const goods = data.list.filter(item => item !== current && item.merchants.has(merchantId));
  if (!goods.length) return;
  const details = node("details", "market-other");
  details.dataset.shop = merchantId;
  const title = t("同店另售", "Other goods");
  const summary = node("summary", "", title);
  summary.setAttribute("aria-label", title + " · " + merchant);
  details.append(summary);
  const show = () => {
    if (!details.open || details.childElementCount > 1) return;
    const list = node("ul", "market-shelf");
    for (const item of goods) {
      const row = node("li");
      const pick = makeButton(item.title, undefined, "market-pick");
      pick.onclick = () => visit(item, merchantId, pick);
      pick.dataset.product = String(data.list.indexOf(item));
      pick.setAttribute("aria-label", t("比价 · ", "Compare prices · ") + item.title);
      const tiers = node("span", "market-tiers");
      for (const lot of item.lots) {
        if (lot.merchantId === merchantId) tiers.append(node("span", "", priceLabel(lot) + " · " + stockLabel(lot)));
      }
      row.append(pick, tiers);
      list.append(row);
    }
    details.append(list);
  };
  details.ontoggle = show;
  details.open = open;
  if (open) show();
  return details;
}

function displayPrices(
  host: HTMLElement, product: Product, amount: number, ctx: MarketContext, close: Follow,
  shelf: (seller: Lot) => HTMLElement | undefined,
) {
  const { lots } = product;
  const budget = cheapestLots(lots, amount);
  const summary = node("output", "market-total");
  if (!budget) {
    summary.textContent = quantityHint();
  } else {
    summary.dataset.total = String(budget.total);
    summary.dataset.missing = String(budget.missing);
    const available = amount - budget.missing;
    summary.textContent = budget.missing === 0
      ? t("最低原价合计 ", "Lowest regular total ") + runes(budget.total)
      : available ? t("可购小计 ", "Available subtotal ") + runes(budget.total)
        : t("暂无无条件库存", "No unconditional stock");
    if (budget.missing) summary.append(node("span", "market-short",
      t("还缺 ", "Short by ") + units(budget.missing, !!lots[0]?.set)));
  }
  const list = node("ul", "market-offers");
  const picks = new Map(budget?.picks.map(pick => [pick.index, pick]));
  const shown = new Set<string>();
  lots.forEach((lot, index) => {
    const row = node("li", "market-lot");
    row.dataset.merchant = lot.merchantId;
    row.dataset.price = String(lot.price);
    row.dataset.limit = lot.limit === null ? "" : String(lot.limit);
    const name = sellerLink(lot, ctx.selected, close, "market-seller");
    const price = node("span", "market-price", priceLabel(lot));
    const stock = node("span", "market-stock", stockLabel(lot));
    row.append(name, price, stock);
    const take = picks.get(index);
    if (take) {
      row.dataset.chosen = "true";
      row.append(node("strong", "market-take", "× " + take.quantity + " · " + runes(take.subtotal)));
    }
    if (!shown.has(lot.merchantId)) {
      shown.add(lot.merchantId);
      const more = shelf(lot);
      if (more) row.append(more);
    }
    list.append(row);
  });
  host.replaceChildren(summary, list);
}

function renderMarket(host: HTMLElement, data: Index, ctx: MarketContext, close: Follow, saved?: MarketView) {
  const version = node("p", "market-meta", t("重铸 ", "Reforged ") + data.version);
  const controls = node("div", "market-controls");
  const query = node("input", "market-query");
  query.type = "search";
  query.name = "market-query";
  query.maxLength = 150;
  query.placeholder = t("输入中英文商品名", "Chinese or English item name");
  query.setAttribute("aria-label", query.placeholder);
  const product = node("select", "market-product");
  product.name = "market-product";
  product.setAttribute("aria-label", t("选择商品", "Select item"));
  const choice = node("div", "market-choice");
  const name = node("span");
  name.setAttribute("aria-hidden", "true");
  choice.append(name, product);
  const quantity = node("input", "market-quantity");
  quantity.name = "market-quantity";
  quantity.type = "text";
  quantity.inputMode = "numeric";
  quantity.value = "1";
  quantity.maxLength = 5;
  const label = node("label", "market-amount", t("数量", "Qty"));
  label.append(quantity);
  const empty = node("p", "market-empty", t(
    "没找到商品。试试更短的名称。", "No matches. Try a shorter name.",
  ));
  controls.append(query, choice, empty);
  const guide = node("p", "market-help", t(
    "按未购买时的原价计算，条件商品和誓约折扣仅供参考。",
    "Assumes no prior purchases. Conditional stock and pledge discounts are for reference only.",
  ));
  const offers = node("div", "market-results");
  const back = makeButton("", undefined, "market-back");
  back.hidden = true;
  const trail = saved?.trail ?? [];
  const expanded = () => new Set([...offers.querySelectorAll<HTMLDetailsElement>(".market-other[open]")]
    .map(details => details.dataset.shop!));
  const updateBack = () => {
    const last = trail.at(-1);
    back.hidden = !last;
    back.textContent = last ? t("← 返回 ", "← Back to ") + data.list[last.item]!.title : "";
  };
  const plan = marketPlan(data.list, {
    detailBuild: data.detailBuild, searchBuild: data.searchBuild, selected: ctx.selected, close,
    onQuantityChange(amount) {
      quantity.value = String(amount);
      display();
    },
  });
  plan.bar.prepend(label);
  const materials = ctx.needs?.length && ctx.detailBuild === data.detailBuild
    ? marketIngredients(ctx.needs, data.ingredients, data, plan) : null;
  let previous: Product | undefined;
  const display = (restore?: Selection) => {
    const current = product.value ? data.list[Number(product.value)] : undefined;
    choice.hidden = label.hidden = guide.hidden = !current;
    empty.hidden = !!current;
    name.textContent = current?.title ?? "";
    label.firstChild!.textContent = current?.lots[0]?.set ? t("组数", "Sets") : t("数量", "Qty");
    const open = restore?.open ?? (current === previous ? expanded() : new Set<string>());
    if (restore) quantity.value = restore.quantity;
    else if (current !== previous) quantity.value = String(plan.quantityFor(current));
    previous = current;
    const amount = marketQuantity(quantity);
    quantity.disabled = !current;
    plan.update(current, amount);
    if (current) displayPrices(offers, current, amount, ctx, close,
      seller => otherGoods(data, current, seller, visit, open.has(seller.merchantId)));
    else offers.replaceChildren();
  };
  const filter = (selected?: Product, restore?: Selection) => {
    const term = stockNameKey(query.value);
    const options: HTMLOptionElement[] = [];
    const local = node("optgroup");
    // Group the picker by the shop being read. Price comparisons still use every verified lot.
    const shop = !term && (trail.at(-1)?.shop ?? ctx.shop);
    data.list.forEach((item, index) => {
      if (!item.keywords.includes(term)) return;
      const option = new Option(item.title, String(index));
      if (shop && item.merchants.has(shop)) {
        local.label ||= item.lots.find(lot => lot.merchantId === shop)!.merchant;
        local.append(option);
      } else if (term && item.keywords.split("\n").includes(term)) options.unshift(option);
      else options.push(option);
    });
    if (local.childElementCount) {
      const others = node("optgroup");
      others.label = t("其他商店的商品", "Other shops’ goods");
      others.append(...options);
      product.replaceChildren(local);
      if (options.length) product.append(others);
    } else product.replaceChildren(...options);
    product.disabled = !product.options.length;
    if (selected) product.value = String(data.list.indexOf(selected));
    display(restore);
  };
  const selection = (): Selection => ({
    item: product.value ? Number(product.value) : -1, query: query.value, quantity: quantity.value, open: expanded(),
  });
  const visit: Visit = (item, shop, trigger) => {
    if (!previous || !trigger.isConnected) return;
    trail.push({
      ...selection(),
      shop, target: data.list.indexOf(item), top: trigger.getBoundingClientRect().top,
    });
    updateBack();
    query.value = "";
    filter(item);
    product.focus({ preventScroll: true });
    back.scrollIntoView?.({ block: "start" });
  };
  back.onclick = () => {
    const last = trail.pop();
    if (!last) return;
    updateBack();
    query.value = last.query;
    filter(data.list[last.item], last);
    const target = offers.querySelector<HTMLButtonElement>(
      `[data-shop="${last.shop}"] [data-product="${last.target}"]`,
    );
    const dialog = host.closest("dialog");
    if (target && dialog) {
      dialog.scrollTop += target.getBoundingClientRect().top - last.top;
      target.scrollIntoView?.({ block: "nearest" });
    }
    (target ?? product).focus({ preventScroll: true });
  };
  onSearchInput(query, () => {
    filter();
    query.scrollIntoView?.({ block: "nearest" });
  });
  product.onchange = () => display();
  quantity.oninput = () => display();
  host.replaceChildren(version);
  if (materials) host.append(materials);
  host.append(back, controls, plan.element, guide, offers);
  query.value = saved?.query ?? ctx.query ?? "";
  filter(saved && data.list[saved.item], saved);
  const dialog = host.closest("dialog")!;
  // The basket may have changed in another shop. Match each seller and its price tier independently.
  const key = (control: HTMLElement) => control.className + (control instanceof HTMLAnchorElement ? control.hash : "");
  const targets = (name: string) => [...host.querySelectorAll<HTMLElement>("a,button,summary,input,select,textarea")]
    .filter(control => key(control) === name && !control.matches(":disabled") && !control.closest("[hidden]"));
  if (saved) {
    updateBack();
    if (saved.list) plan.element.querySelector<HTMLButtonElement>(".market-plan__toggle")!.click();
  }
  const target = saved && targets(saved.control)[saved.focus];
  if (target) dialog.scrollTop += target.getBoundingClientRect().top - saved.top;
  (target || materials || query).focus({ preventScroll: !!target });
  if (target) target.scrollIntoView?.({ block: "nearest" });
  return (active = document.activeElement as HTMLElement): MarketView => {
    const control = key(active);
    return {
      ...selection(), trail, top: active.getBoundingClientRect().top, control, focus: targets(control).indexOf(active),
      list: !!plan.element.querySelector('[aria-expanded="true"]'), build: data.detailBuild, search: data.searchBuild,
    };
  };
}

export function openMerchantMarket(ctx: MarketContext, trigger: HTMLButtonElement, restore = false): void {
  if (ctx.signal.aborted || !ctx.selected.includes(MARKET_OWNER) || document.querySelector(".merchant-market[open]")) return;
  const visit = restore ? history.state?.marketVisit : ++nextVisit;
  const saved = returns.get(visit);
  const sheet = saved?.sheet ?? innerWidth < 960;
  const state = () => ({ ...history.state, marketVisit: visit });
  if (sheet && !restore) history.pushState(state(), "");
  const key = JSON.stringify([window.navigation?.currentEntry?.key ?? history.state?.p10Navigation, location.href,
    ctx.selected, ctx.detailBuild, ctx.shop, ctx.query, ctx.needs, isEn()]);
  if (restore && saved?.key !== key) return;
  let read: ((active?: HTMLElement) => MarketView) | undefined;
  let following: HTMLAnchorElement | undefined;
  const controller = new AbortController();
  const dialog = node("dialog", "merchant-market");
  const title = t("重铸商店比价", "Reforged shop prices");
  dialog.setAttribute("aria-label", title);
  const header = node("header", "market-heading");
  const dismiss = makeButton(t("关闭", "Close"));
  dismiss.dataset.action = "market-close";
  header.append(node("h2", "market-title", title), dismiss);
  const body = node("div", "market-body");
  dialog.append(header, body);
  const follow: Follow = link => {
    if (link.href !== location.href) following = link;
    if (following && !sheet) history.replaceState(state(), "");
    close();
  };
  function close() {
    if (controller.signal.aborted) return;
    if (following || sheet && !ctx.signal.aborted) {
      returns.set(visit, { key, sheet, view: read?.(following) ?? saved?.view });
      if (returns.size > 12) returns.delete(returns.keys().next().value!);
    } else if (!ctx.signal.aborted) returns.delete(visit);
    controller.abort();
    ctx.signal.removeEventListener("abort", close);
    if (dialog.open && typeof dialog.close === "function") dialog.close();
    dialog.remove();
    if (!ctx.signal.aborted && trigger.isConnected) {
      trigger.focus({ preventScroll: true });
      if (sheet && !following && history.state?.marketVisit === visit) history.back();
    }
  }
  const status = statusElement("p", "market-meta");
  const retry = makeButton(t("重新读取", "Retry"), load, "button button--secondary");
  body.append(status);
  async function load() {
    if (retry.ariaBusy) return;
    retry.ariaBusy = "true";
    status.textContent = t("正在读取商店库存…", "Loading shop inventories…");
    try {
      const page = await ctx.load<StockPage>(controller.signal);
      if (controller.signal.aborted) return;
      const data = priceIndex(page, ctx);
      if (saved?.view && (data?.detailBuild !== saved.view.build || data.searchBuild !== saved.view.search)) {
        close();
        returns.delete(visit);
        return;
      }
      if (data) {
        read = renderMarket(body, data, ctx, follow, saved?.view);
        return;
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      const message = permanentError(error);
      if (message) {
        status.textContent = message;
        if (document.activeElement === retry) dismiss.focus();
        retry.remove();
        return;
      }
    }
    status.textContent = t("无法核对这版的完整库存，请重试。", "Could not verify this edition’s stock. Retry.");
    retry.removeAttribute("aria-busy");
    if (!retry.parentNode) body.append(retry);
  }
  dismiss.onclick = close;
  dialog.oncancel = event => { event.preventDefault(); close(); };
  dialog.onclose = close;
  if (sheet) window.addEventListener("popstate", () => {
    if (history.state?.marketVisit !== visit) close();
  }, { signal: controller.signal });
  window.addEventListener("resize", () => {
    const active = document.activeElement;
    if (body.contains(active)) active?.scrollIntoView?.({ block: "nearest" });
  }, { signal: controller.signal });
  ctx.signal.addEventListener("abort", close, { once: true });
  (trigger.closest(".app-shell") ?? document.body).append(dialog);
  if (dialog.showModal) dialog.showModal();
  else dialog.setAttribute("open", "");
  void load();
}
