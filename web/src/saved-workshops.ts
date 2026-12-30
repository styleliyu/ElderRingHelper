import type { ApiClient } from "./api/client";
import type { DatasetChoice } from "./api/types";
import { button, element, statusElement, textLink } from "./dom";
import { weaponHref } from "./entry-detail/mechanic-configuration";
import { planProfile, workshopPrefix, type SavedPlan } from "./entry-detail/workshop-plans";
import { workshopAvailable } from "./loadout-source";
import { sendWorkshopStats } from "./player-stats";
import { planLabels, workshopGroups } from "./saved-loadout-plans";

function planLink(api: ApiClient, build: string, plan: SavedPlan, setup: string, current: () => boolean) {
  const link = textLink(weaponHref(plan, build, plan), setup);
  const stats = planProfile(plan.points);
  if (stats) link.append(element("small", "muted", stats));
  link.onclick = event => {
    if (!current()) { event.preventDefault(); return; }
    if (!plan.points || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey
      || event.shiftKey || event.altKey) return;
    sendWorkshopStats(api, plan.points, link.hash);
  };
  return link;
}

export function mountSavedWorkshops(host: HTMLElement, api: ApiClient, book: DatasetChoice, build: string, signal: AbortSignal) {
  const available = () => !signal.aborted && api.datasetId === "eldenring" && workshopAvailable(book);
  if (!available() || !workshopGroups(build).size) return;
  const panel = element("details", "saved-workshops");
  const list = element("ul");
  const status = statusElement("span", "muted");
  const heading = element("summary", "", "工坊记录");
  panel.append(heading, status, list);
  let pending: AbortController | undefined;
  async function load() {
    pending?.abort();
    list.replaceChildren();
    status.textContent = "";
    if (!panel.open || !available()) return;
    const request = pending = new AbortController();
    const current = () => available() && panel.open && panel.isConnected && !request.signal.aborted;
    const groups = workshopGroups(build);
    const ids = [...groups.values()].flatMap(plans => plans.flatMap(plan => [plan.id, plan.ash, plan.coating].filter(Boolean)));
    status.textContent = "正在读取工坊记录…";
    try {
      const names = await api.entrySummaries(ids, request.signal, build);
      if (!current()) return;
      for (const plans of groups.values()) {
        const row = element("li");
        for (const [index, plan] of plans.entries()) {
          const title = planLabels(plan, names);
          if (!title) continue;
          if (!row.childElementCount) row.append(element("strong", "", title.label));
          const link = planLink(api, build, plan, title.setup, current);
          link.dataset.saved = "plan:" + link.hash + ":" + index;
          row.append(link);
        }
        if (row.childElementCount > 1) list.append(row);
      }
      status.textContent = list.childElementCount ? "" : "当前版本没有可打开的记录";
    } catch {
      if (current()) status.replaceChildren("读取失败。", button("重试", () => {
        heading.focus({ preventScroll: true });
        void load();
      }, "text-link"));
    }
  }
  panel.ontoggle = () => void load();
  window.addEventListener("storage", event => {
    if (event.key === null || event.key.startsWith(workshopPrefix(build))) void load();
  }, { signal });
  signal.addEventListener("abort", () => pending?.abort(), { once: true });
  host.append(panel);
  panel.open = host.hasAttribute("data-restore");
}
