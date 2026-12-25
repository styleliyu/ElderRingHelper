import { ApiClientError, type ApiClient } from "../api/client";
import type { DatasetChoice, DatasetComparisonResponse } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { detailHash, parseDetailState, serializeDetailState } from "../entry-detail/state";
import { t } from "../i18n";
import { datasetComparisonHash, datasetHref } from "../router";
import { renderComparison } from "./view";
import "./style.css";

interface PageOptions {
  api: ApiClient;
  dataset: string;
  entityId: string;
  query: URLSearchParams;
  datasets?: DatasetChoice[];
  signal: AbortSignal;
}

function matchesQuery(
  response: DatasetComparisonResponse, dataset: string, entityId: string, active: Map<string, DatasetChoice>,
): boolean {
  const current = (id: string, revision: string): boolean => {
    const release = active.get(id)?.release;
    return release?.game === "eldenring" && release.dataset === id && release.release === revision;
  };
  return response.dataset_id === dataset && response.entity_id === entityId && Array.isArray(response.items)
    && response.items.every(({ original, target, status, fields }) => {
      if (!current(original.dataset_id, original.release) || !current(target.dataset_id, target.release)
        || original.dataset_id !== "eldenring" || target.dataset_id === "eldenring"
        || !original.entity_id || !original.release || !target.release || !Array.isArray(fields)) return false;
      const origin = dataset === "eldenring" ? original : target;
      if (origin.dataset_id !== dataset || origin.entity_id !== entityId) return false;
      return status === "matched" ? Boolean(target.entity_id) : status === "removed" && target.entity_id === null;
    });
}

export function mountDatasetComparison(container: HTMLElement, options: PageOptions): void {
  const { api, dataset, entityId, query, datasets, signal } = options;
  const active = new Map(datasets?.filter(choice => choice.available && choice.capabilities?.dataset_comparison)
    .map(choice => [choice.id, choice]));
  const state = parseDetailState(query);
  const back = document.createElement("a");
  back.className = "text-link";
  back.href = detailHash(entityId, state);
  back.textContent = t("← 返回词条", "← Back to entry");
  if (!datasets) {
    container.replaceChildren(createStatePanel({
      kind: "error", title: t("无法获取资料库列表", "Could not load datasets"),
      message: t("请检查连接并刷新页面。", "Check your connection and reload the page."),
    }));
    return;
  }
  if (!active.has(dataset)) {
    container.replaceChildren(createStatePanel({
      kind: "restricted", title: t("跨库对照未启用", "Version comparison is disabled"),
      message: t("当前资料库没有启用跨库对照。", "This dataset does not offer version comparisons."),
      action: datasets.some(choice => choice.id === dataset && choice.available)
        ? { label: back.textContent, href: back.hash }
        : { label: t("浏览原版", "Browse the base game"), href: datasetHref("eldenring", "#/search") },
    }));
    return;
  }

  const actions = document.createElement("div");
  actions.className = "versions-actions";
  const copied = document.createElement("span");
  copied.setAttribute("role", "status");
  const copy = document.createElement("button");
  copy.type = "button";
  copy.className = "button button--quiet";
  copy.dataset.action = "copy-url";
  copy.textContent = t("复制对照链接", "Copy link");
  copy.onclick = async () => {
    const path = datasetHref(dataset, datasetComparisonHash(entityId, serializeDetailState(state)));
    try {
      await navigator.clipboard.writeText(new URL(path, window.location.origin).href);
      copied.textContent = t("链接已复制", "Link copied");
    } catch {
      copied.textContent = t("请从地址栏复制链接", "Copy the link from the address bar");
    }
  };
  actions.append(back, copied, copy);
  const content = document.createElement("div");
  content.className = "versions";
  container.replaceChildren(actions, content);

  async function load(): Promise<void> {
    if (signal.aborted) return;
    content.replaceChildren(createStatePanel({
      kind: "loading", title: t("正在读取对照资料", "Loading comparison"),
      message: t("正在查找已核验的对应词条。", "Looking up verified matches."),
    }));
    try {
      const response = await api.datasetComparisons(entityId, signal);
      if (signal.aborted) return;
      if (!matchesQuery(response, dataset, entityId, active)) {
        content.replaceChildren(createStatePanel({
          kind: "error", title: t("对照资料不匹配", "Comparison mismatch"),
          message: t("资料库或词条已发生变化，请刷新页面。", "The dataset or entry has changed. Reload the page."),
        }));
      } else if (!response.items.length) {
        content.replaceChildren(createStatePanel({
          kind: "empty", title: t("暂无已核验的对应词条", "No verified matches"),
          message: t("现有资料不足以判断此词条在其他版本中的情况。", "There is not enough information to compare this entry across versions."),
        }));
      } else {
        content.replaceChildren(...response.items.map(item => renderComparison(item, active)));
      }
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiClientError && error.status === 404) {
        content.replaceChildren(createStatePanel({
          kind: "empty", title: t("未找到词条", "Entry not found"),
          message: t("此词条不在当前资料库中，请检查链接。", "Check that the link points to an entry in this dataset."),
          action: { label: t("返回检索", "Back to search"), href: "#/search" },
        }));
        return;
      }
      const panel = createStatePanel({
        kind: "error", title: t("跨库对照暂不可用", "Comparison temporarily unavailable"),
        message: error instanceof ApiClientError && error.status === 503
          ? t("当前对照资料暂时不可用，请稍后重试。", "Comparison data is temporarily unavailable. Try again later.")
          : t("暂时无法读取对照资料，请重试。", "Could not load comparison data. Try again."),
      });
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "button button--secondary";
      retry.textContent = t("重试", "Retry");
      retry.onclick = () => void load();
      panel.querySelector("div")?.append(retry);
      content.replaceChildren(panel);
    }
  }

  void load();
}
