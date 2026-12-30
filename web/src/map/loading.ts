import { statusElement } from "../dom";
import { t } from "../i18n";

export function mapLoading(host: HTMLElement) {
  const status = host.querySelector<HTMLElement>(":scope > .map-loading") ?? statusElement("div", "map-loading");
  const label = t("正在载入地图…", "Loading map…");
  if (status.textContent !== label) status.textContent = label;
  return status;
}
