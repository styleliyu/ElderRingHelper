import type { ApiClient } from "../api/client";
import type { IngredientNeed } from "../entry-detail/market-ingredients";
import { button as makeButton } from "../dom";
import { t } from "../i18n";

export const MARKET_OWNER = "reforged-guide";
export interface MarketContext {
  selected: string[];
  signal: AbortSignal;
  load: ApiClient["merchantStock"];
  count?: number;
  detailBuild?: string;
  shop?: string;
  query?: string;
  needs?: readonly IngredientNeed[];
}

export function merchantButton(context: MarketContext): HTMLButtonElement {
  const label = context.needs
    ? t("查看缺料货源", "Price missing ingredients")
    : t("商店比价", "Shop prices");
  const button = makeButton(label, undefined, "button button--quiet merchant-button");
  button.dataset.action = "merchant-market";
  button.setAttribute("aria-haspopup", "dialog");
  button.title = t("在重铸已收录的商店中查找商品和价格", "Find goods and compare prices at documented Reforged shops");
  const open = async (restore: boolean) => {
    if (button.ariaBusy || context.signal.aborted) return;
    const focus = document.activeElement;
    button.ariaBusy = "true";
    try {
      const { openMerchantMarket } = await import("../entry-detail/merchant-market");
      if (button.isConnected && !context.signal.aborted && (restore || document.activeElement === focus)) {
        openMerchantMarket(context, button, restore);
      }
    } catch {
      button.removeAttribute("aria-haspopup");
      button.title = t("比价加载失败", "Shop prices failed to load");
      button.textContent = t("刷新页面", "Refresh page");
      button.onclick = () => location.reload();
    } finally {
      button.removeAttribute("aria-busy");
    }
  };
  button.onclick = () => open(false);
  const resume = () => {
    if (history.state?.marketVisit && button.isConnected) void open(true);
  };
  queueMicrotask(resume);
  window.addEventListener("popstate", resume, { signal: context.signal });
  return button;
}
