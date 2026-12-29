import { ApiClientError, type ApiClient } from "./api/client";
import { mountComparison, type CompareDatasetChoice, type CompareSlot, type MountComparisonOptions } from "./compare";
import { createStatePanel } from "./components/state-panel";
import { datasetReferenceLabel } from "./dataset-selection";
import { t } from "./i18n";
import { isGuideDataset } from "./datasets";

type Registry = Promise<{ datasets: CompareDatasetChoice[] } | null>;

async function comparisonChoices(request: Registry, current: string) {
  let legacy = false;
  try {
    const registry = await request;
    if (Array.isArray(registry?.datasets)) {
      return {
        datasets: registry.datasets.filter(choice =>
          choice.available && (!isGuideDataset(choice) || Boolean(choice.mod_collection?.items))),
        notice: "",
      };
    }
    legacy = registry === null;
  } catch (error) {
    legacy = error instanceof ApiClientError && (error.status === 404 || error.status === 405);
  }
  const datasets: CompareDatasetChoice[] = current.endsWith("-guide") ? []
    : [{ id: current, label: datasetReferenceLabel(current), available: true }];
  const notice = legacy
    ? t("当前服务仅支持同库对比。", "This service supports comparisons within the current dataset only.")
    : t("暂时无法读取资料库列表。可先在当前库中对比，或刷新页面重试。",
      "The dataset list is temporarily unavailable. Compare entries here or refresh to try again.");
  return { datasets, notice };
}

export function mountRegisteredComparison(
  host: HTMLElement, api: ApiClient, request: Registry, options: Omit<MountComparisonOptions, "datasets">,
): () => void {
  let disposed = false;
  let unmount: (() => void) | undefined;
  host.replaceChildren(createStatePanel({
    kind: "loading", title: t("正在读取对比资料", "Loading comparison"),
    message: t("正在核对可用的资料库。", "Checking available datasets."),
  }));
  void comparisonChoices(request, options.defaultDataset).then(({ datasets, notice }) => {
    if (disposed) return;
    if (!datasets.length) {
      host.replaceChildren(createStatePanel({
        kind: "restricted", title: t("暂无可用的对比资料库", "No datasets available for comparison"),
        message: t("请稍后刷新页面重试。", "Please refresh and try again later."),
      }));
      if (options.returnLink) host.querySelector(".state-panel > div")?.append(options.returnLink);
      return;
    }
    const available = new Set(datasets.map(choice => choice.id));
    const keep = (slot: CompareSlot | null) => slot && available.has(slot.dataset) ? slot : null;
    const slots: [CompareSlot | null, CompareSlot | null] = [keep(options.slots[0]), keep(options.slots[1])];
    const skipped = options.slots.some((slot, index) => slot && !slots[index]);
    let note: HTMLParagraphElement | undefined;
    unmount = mountComparison(host, api, {
      ...options, datasets, slots,
      onSlotsChange: (next, hash) => {
        if (!notice) note?.remove();
        options.onSlotsChange?.(next, hash);
      },
    });
    if (notice || skipped) {
      note = document.createElement("p");
      note.className = "search-notice";
      note.setAttribute("role", "status");
      note.textContent = notice || t(
        "部分词条所属的资料库不可用，已留空。请选择其他词条。",
        "Some entries belong to unavailable datasets. Choose replacements in the empty slots.",
      );
      host.prepend(note);
    }
  });
  return () => { disposed = true; unmount?.(); };
}
