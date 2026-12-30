import type { ApiClient } from "./api/client";
import { button, statusElement } from "./dom";
import { t } from "./i18n";
import { download } from "./saved-checklist";
import type { SavedDatasets } from "./saved-context";
import { element, type SavedRow } from "./saved-row";

type Reader = Partial<Pick<ApiClient, "datasetId" | "entryDetail">>;
export type RouteApi = Reader & { forDataset?: (owner: string) => Reader };
export type RouteTarget = { owner: string; id: string; title: string; completed: boolean; available: boolean };

export function mountRoutes(
  panel: HTMLDetailsElement, rows: readonly SavedRow[], datasets: () => SavedDatasets | undefined,
  api: RouteApi | undefined, signal: AbortSignal,
): (count: number, changed: boolean) => void {
  if (!api || (!api.forDataset && !api.entryDetail)) return () => {};
  const section = element("section", "saved-routes");
  const title = element("h2", "saved-routes__title", t("获取路线", "Acquisition routes"));
  const scope = element("span", "muted saved-routes__scope");
  const label = t("下载获取路线", "Download routes");
  const action = button(label, undefined, "button button--quiet saved-routes__export");
  const status = statusElement("p", "saved-routes__status");
  section.append(title, scope, action, status);
  panel.append(section);

  let job: AbortController | undefined;
  let visible = 0;
  function update(): void {
    section.hidden = !rows.length;
    action.disabled = !visible || !datasets();
    scope.textContent = !visible ? t("没有匹配的词条。", "No matching entries.")
      : !datasets() ? t("资料库尚未就绪，暂时无法导出。", "Waiting for library information.")
      : t(`${visible} 个词条 · 含出处和站内链接，不含笔记。`,
        `Check entries on export (${visible}). Includes sources and local links. Notes excluded.`);
  }
  function stop(): void {
    job?.abort();
    job = undefined;
    action.textContent = label;
    status.textContent = "";
    update();
  }
  signal.addEventListener("abort", stop, { once: true });
  panel.addEventListener("toggle", () => { if (!panel.open) stop(); }, { signal });
  action.addEventListener("click", async () => {
    if (job) {
      stop();
      status.textContent = t("已取消路线导出。", "Route export canceled.");
      return;
    }
    const registry = datasets();
    if (!registry) return;
    // Snapshot only the visible entry fields needed for this export. Never copy a saved search or note.
    const targets = rows.filter(row => row.item.kind === "entry" && !row.row.hidden).map(row => ({
      owner: row.owner, id: row.item.id, title: row.label, completed: !!row.item.completed,
      available: !row.row.classList.contains("saved-item--unavailable"),
    }));
    if (!targets.length) return;
    job = new AbortController();
    const token = job.signal;
    action.textContent = t("取消路线导出", "Cancel route export");
    const report = (count: number) => {
      if (!token.aborted) status.textContent = t(`正在查找获取方式 ${count} / ${targets.length}`,
        `Checking original libraries · ${count} / ${targets.length}`);
    };
    report(0);
    try {
      const { routeDocument } = await import("./saved-route-data");
      if (token.aborted) return;
      const { text, verified, unavailable } = await routeDocument(targets, registry, api, token, report);
      if (token.aborted) return;
      download(text, "routes");
      const unknown = targets.length - verified - unavailable;
      status.textContent = [
        t("已导出路线", "Routes exported"), verified && t(`有获取说明 ${verified}`, `With evidence ${verified}`),
        unknown && t(`未确认 ${unknown}`, `Unconfirmed ${unknown}`),
        unavailable && t(`暂不可用 ${unavailable}`, `Unavailable ${unavailable}`),
      ].filter(Boolean).join(" · ");
    } catch {
      if (!token.aborted) status.textContent = t("无法导出路线，请重试。", "Could not export routes. Try again.");
    } finally {
      if (!token.aborted) {
        job = undefined;
        action.textContent = label;
        update();
      }
    }
  }, { signal });

  return (count: number, changed: boolean) => {
    if (!job && (changed || count !== visible)) status.textContent = "";
    visible = count;
    if (job) return;
    update();
  };
}
