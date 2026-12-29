import { element } from "../dom";
import { t } from "../i18n";

export function mapLoading(host: HTMLElement) {
  const status = host.querySelector<HTMLElement>(":scope > .map-loading") ?? element("div", "map-loading");
  status.setAttribute("role", "status");
  const label = t("正在载入地图…", "Loading map…");
  if (status.textContent !== label) status.textContent = label;
  return status;
}
