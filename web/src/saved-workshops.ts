import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntrySummaryItem } from "./api/types";
import { element, textLink } from "./dom";
import { planProfile, planQuery, savedPlans, workshopPrefix, type SavedPlan } from "./entry-detail/workshop-plans";
import { localizeAffinity } from "./i18n";
import { sendWorkshopStats } from "./player-stats";
import { entryHash } from "./router";

function readPlans(build: string) {
  const prefix = workshopPrefix(build);
  const byWeapon = new Map<string, SavedPlan[]>();
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(prefix)) continue;
      const id = key.slice(prefix.length);
      if (!/^er:weapon:[0-9]{1,10}$/.test(id)) continue;
      try {
        const plans = savedPlans(build, id);
        if (plans.length) byWeapon.set(id, plans);
      } catch { continue; }
    }
  } catch { byWeapon.clear(); }
  return byWeapon;
}

function planLink(api: ApiClient, build: string, plan: SavedPlan, names: Map<string, EntrySummaryItem>, current: () => boolean) {
  const parts = [localizeAffinity(plan.affinity) + " +" + plan.level];
  for (const id of [plan.ash, plan.coating]) {
    if (!id) continue;
    const item = names.get(id);
    const name = item?.name_zh?.trim() || item?.name_en?.trim();
    if (item?.entity_id !== id || !name) return;
    parts.push(name);
  }
  const query = planQuery(plan, build);
  query.set("context", "shared");
  query.set("anchor", "section-weapon");
  const link = textLink(entryHash(plan.id) + "?" + query, parts.join(" · "));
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
  const available = () => !signal.aborted && api.datasetId === "eldenring" && book.id === api.datasetId
    && book.available && book.capabilities?.weapon_matrix === true && book.capabilities.entry_links === true
    && (book.release?.release ?? book.version) === "1.17.1";
  if (!available() || !readPlans(build).size) return;
  const panel = element("details", "saved-workshops");
  const list = element("ul");
  const status = element("span", "muted");
  status.setAttribute("role", "status");
  panel.append(element("summary", "", "武器试配方案"), status, list);
  let pending: AbortController | undefined;
  async function load() {
    pending?.abort();
    list.replaceChildren();
    status.textContent = "";
    if (!panel.open || !available()) return;
    const request = pending = new AbortController();
    const current = () => available() && panel.open && panel.isConnected && !request.signal.aborted;
    const groups = readPlans(build);
    const ids = [...groups.values()].flatMap(plans => plans.flatMap(plan => [plan.id, plan.ash, plan.coating].filter(Boolean)));
    status.textContent = "正在读取试配方案…";
    try {
      const names = await api.entrySummaries(ids, request.signal, build);
      if (!current()) return;
      for (const [id, plans] of groups) {
        const item = names.get(id);
        const name = item?.name_zh?.trim() || item?.name_en?.trim();
        if (item?.entity_id !== id || !name || !["weapon", "shield"].includes(item.entity_type)) continue;
        const row = element("li");
        row.append(element("strong", "", name));
        for (const plan of plans) {
          const link = planLink(api, build, plan, names, current);
          if (link) row.append(link);
        }
        if (row.childElementCount > 1) list.append(row);
      }
      status.textContent = list.childElementCount ? "" : "当前版本没有可打开的试配方案";
    } catch {
      if (current()) status.textContent = "读取失败，重新展开可重试";
    }
  }
  panel.ontoggle = () => void load();
  window.addEventListener("storage", event => {
    if (event.key === null || event.key.startsWith(workshopPrefix(build))) void load();
  }, { signal });
  signal.addEventListener("abort", () => pending?.abort(), { once: true });
  host.append(panel);
}
