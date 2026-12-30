import { ApiClientError, type ApiClient } from "../api/client";
import { matchesQuery } from "./identity";
import type { DatasetChoice, DatasetComparisonItem } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { isGuideDataset, isNameOnlyCatalog } from "../dataset-selection";
import { button, element, statusElement } from "../dom";
import { detailHash, parseDetailState, serializeDetailState } from "../entry-detail/state";
import { t } from "../i18n";
import { datasetComparisonHash, datasetHref, selectionHref } from "../router";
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

function consistentPairs(items: DatasetComparisonItem[]) {
  const matched = new Set<string>();
  const removed = new Set<string>();
  for (const { target, status } of items) {
    (status === "matched" ? matched : removed).add(target.dataset_id);
  }
  return items.filter(({ target }) => !matched.has(target.dataset_id) || !removed.has(target.dataset_id));
}

export function mountDatasetComparison(container: HTMLElement, options: PageOptions): void {
  const { api, dataset, entityId, query, datasets, signal } = options;
  const active = new Map(datasets?.filter(choice => choice.available && choice.capabilities?.dataset_comparison === true
    && !isGuideDataset(choice) && !isNameOnlyCatalog(choice))
    .map(choice => [choice.id, choice]));
  const state = parseDetailState(query);
  const entry = { label: t("← 返回词条", "← Back to entry"), href: detailHash(entityId, state) };
  if (!datasets) {
    container.replaceChildren(createStatePanel({
      kind: "error", title: t("无法获取资料库列表", "Could not load datasets"),
      message: t("请检查连接后刷新。", "Check your connection and reload."),
      action: entry,
    }));
    return;
  }
  if (!active.has(dataset)) {
    container.replaceChildren(createStatePanel({
      kind: "restricted", title: t("跨库对照未启用", "Version comparison is disabled"),
      message: t("可在「对比」里手动选择两个同类词条。", "Choose two entries of the same type in Compare."),
      action: datasets.some(choice => choice.id === dataset && choice.available)
        ? entry
        : { label: t("浏览原版", "Browse the base game"), href: selectionHref("eldenring", [], "#/search") },
    }));
    return;
  }

  const actions = element("div", "versions-actions");
  const back = element("a", "text-link", entry.label);
  back.href = entry.href;
  const copied = statusElement("span");
  const copy = button(t("复制对照链接", "Copy link"), async () => {
    const path = datasetHref(dataset, datasetComparisonHash(entityId, serializeDetailState(state)));
    try {
      await navigator.clipboard.writeText(new URL(path, window.location.origin).href);
      copied.textContent = t("链接已复制", "Link copied");
    } catch {
      copied.textContent = t("请从地址栏复制链接", "Copy the link from the address bar");
    }
  });
  copy.dataset.action = "copy-url";
  actions.append(back, copied, copy);
  const content = element("div", "versions");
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
      const valid = matchesQuery(response, dataset, entityId, active);
      if (valid && !response.items.length) {
        content.replaceChildren(createStatePanel({
          kind: "empty", title: t("暂无已核验的对应词条", "No verified matches"),
          message: t("其他版本的情况尚不确定。", "Other versions remain unverified."),
        }));
        return;
      }
      const pairs = valid ? consistentPairs(response.items) : [];
      content.replaceChildren(...pairs.map(item => renderComparison(item, active, { dataset, state })));
      if (!valid || pairs.length !== response.items.length) {
        content.append(createStatePanel({
          kind: "error", title: t("对照资料不匹配", "Comparison mismatch"),
          message: t("已隐藏不一致的记录，请刷新。", "Inconsistent records hidden. Reload to check again."),
        }));
      }
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiClientError && error.status === 404) {
        content.replaceChildren(createStatePanel({
          kind: "empty", title: t("未找到词条", "Entry not found"),
          message: t("请检查词条链接和资料库。", "Check the link and library."),
          action: { label: t("返回检索", "Back to search"), href: "#/search" },
        }));
        return;
      }
      const panel = createStatePanel({
        kind: "error", title: t("跨库对照暂不可用", "Comparison temporarily unavailable"),
        message: error instanceof ApiClientError && error.status === 503
          ? t("请稍后重试。", "Try again later.")
          : t("读取失败，请重试。", "Could not load data. Try again."),
      });
      panel.querySelector("div")?.append(button(t("重试", "Retry"), load, "button button--secondary"));
      content.replaceChildren(panel);
    }
  }

  void load();
}
