import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import { datasetShortName } from "./dataset-selection";
import { element } from "./dom";
import { readingPairTitle, sameEdition, takeReadingPreview, type PreviewCheck, type ReadingPair } from "./entry-detail/reading-pairs";
import { t } from "./i18n";

interface Picker {
  api: ApiClient;
  current: DatasetChoice;
  others: DatasetChoice[];
  selected: string[];
  signal: AbortSignal;
  snapshot: () => { detail: EntryDetailResponse; query: URLSearchParams };
}

interface PreviewTarget {
  choice: DatasetChoice;
  id: string;
  build: string;
  name: string;
  basis: string;
  previewPair: ReadingPair;
  previewCheck: PreviewCheck;
  preview: (signal: AbortSignal) => Promise<readonly [EntryDetailResponse, EntryDetailResponse]>;
}

export function offerHomeReadingPreview(
  pair: ReadingPair | undefined, options: Picker, picker: HTMLElement, pick: (target: PreviewTarget) => HTMLButtonElement,
) {
  if (!pair) return false;
  const read = takeReadingPreview(pair);
  if (!read) return false;
  const { api, current, others, selected, signal, snapshot } = options;
  const other = others.find(item => item.id === pair[1].dataset);
  if (!other) return true;
  const ready = () => !signal.aborted && api.datasetId === current.id
    && selected.includes(current.id) && selected.includes(other.id)
    && sameEdition(pair[0], current, snapshot().detail) && sameEdition(pair[1], other);
  if (!ready()) return true;
  const row = element("div", "world-reading__suggestion");
  const title = element("strong", "", datasetShortName(other));
  const target: PreviewTarget = {
    choice: other, id: pair[1].id, build: pair[1].build, name: t("手选词条", "Manual pick"),
    previewPair: pair,
    previewCheck: read.check,
    basis: t("手选并读 · 未确认对应关系", "Manual pick · identity unconfirmed"),
    async preview(request) {
      if (!ready()) throw new Error("Selection changed");
      const details = await read(api, current, other, request, snapshot());
      if (!ready() || request.aborted) throw new Error("Selection changed");
      target.name = readingPairTitle(details[1])!;
      title.textContent = datasetShortName(other) + " · " + target.name;
      action.setAttribute("aria-label", t("并读", "Read together") + " · " + title.textContent);
      return details;
    },
  };
  const action = pick(target);
  row.append(title, action);
  picker.append(row);
  // The parent attaches its list and opens the dialog in the same turn.
  queueMicrotask(() => {
    if (action.isConnected && ready()) action.click();
  });
  return true;
}
