import type { ApiClient } from "../api/client";
import type { IngredientNeed } from "../entry-detail/market-ingredients";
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
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button--quiet merchant-button";
  button.dataset.action = "merchant-market";
  button.setAttribute("aria-haspopup", "dialog");
  const label = context.needs
    ? t("查看缺料货源", "Price missing ingredients")
    : t("商店比价", "Shop prices");
  button.textContent = label;
  button.title = t("在重铸已收录的商店中查找商品和价格", "Find goods and compare prices at documented Reforged shops");
  button.onclick = async () => {
    if (button.disabled || context.signal.aborted) return;
    button.disabled = true;
    try {
      const { openMerchantMarket } = await import("../entry-detail/merchant-market");
      if (button.isConnected && !context.signal.aborted) openMerchantMarket(context, button);
      button.textContent = label;
    } catch {
      button.textContent = t("重试加载比价", "Retry shop prices");
    } finally {
      button.disabled = false;
    }
  };
  return button;
}
