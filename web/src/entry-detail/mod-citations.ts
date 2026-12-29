import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { datasetShortName, isNameOnlyCatalog } from "../dataset-selection";
import { element, textLink } from "../dom";
import { entryHash, selectionHref } from "../router";
import { playerName } from "../search/player-display";
import { citedBaseEntry } from "./diff-view";

const base = "eldenring";
const sources = new Set(["convergence", "the-hollow-throne"]);
const originalId = /^er:(?:accessory|class|gem|goods|npc|place|protector|skill|weapon):[0-9]{1,12}$/;

function permitted(book: DatasetChoice) {
  return book.available && book.capabilities?.detail && book.capabilities.catalog && book.capabilities.entry_links
    && !isNameOnlyCatalog(book) && book.release?.dataset === book.id && book.release.game === base;
}

export function mentionsOriginal(
  left: EntryDetailResponse, right: EntryDetailResponse, current: DatasetChoice, mod: DatasetChoice,
) {
  if (current.id !== base || !sources.has(mod.id) || !permitted(current) || !permitted(mod)
      || left.profile !== "local-full" || right.profile !== "local-full") return false;
  const sections = right.sections.filter(section => section.kind === "dataset_diff");
  const section = sections[0];
  return sections.length === 1 && section?.data?.status === "modified"
    && citedBaseEntry(section, mod.id) === left.entry.entity_id
    && !!left.entry.name_zh && section.data.paired_name_zh === left.entry.name_zh;
}

export function modCitations(
  api: ApiClient, current: DatasetChoice, detail: EntryDetailResponse, targets: DatasetChoice[],
  selected: string[], signal: AbortSignal,
  read: (choice: DatasetChoice, build: string, id: string, name: string) => HTMLButtonElement,
) {
  const id = detail.entry.entity_id;
  if (current.id !== base || api.datasetId !== base || !permitted(current) || detail.profile !== "local-full"
      || !originalId.test(id) || !detail.entry.name_zh || !detail.build_id) return;
  const mods = targets.filter(book => sources.has(book.id) && permitted(book)
    && !(current.capabilities?.dataset_comparison && book.capabilities?.dataset_comparison));
  const local = api.localReader?.();
  if (!local || !mods.length) return;
  const fold = element("details", "world-reading__citations");
  const toggle = element("summary", "", "查引用本词条的 Mod 改动");
  fold.append(toggle);
  const body = element("div");
  fold.append(body);
  let pending: AbortController | undefined;
  fold.ontoggle = () => {
    toggle.textContent = fold.open ? "Mod 改动 · 返回全部候选" : "查引用本词条的 Mod 改动";
    pending?.abort();
    body.replaceChildren();
    if (signal.aborted || !fold.open || api.datasetId !== base) return;
    const task = pending = new AbortController();
    const stop = () => task.abort();
    signal.addEventListener("abort", stop, { once: true });
    task.signal.addEventListener("abort", () => signal.removeEventListener("abort", stop), { once: true });
    const valid = () => !task.signal.aborted && !signal.aborted && api.datasetId === base && fold.open;
    const owner = local.diagnostics(task.signal);
    for (const mod of mods) {
      const result = element("div");
      const title = datasetShortName(mod);
      const status = element("p", "muted", title + " · 正在查找…");
      status.setAttribute("role", "status");
      result.append(status);
      body.append(result);
      const client = local.forDataset(mod.id);
      const params = new URLSearchParams({ original_id: id, limit: "40" });
      void Promise.all([owner, client.diagnostics(task.signal), client.modChanges(params, task.signal)]).then(([home, other, page]) => {
        if (!valid()) return;
        if (home.detail?.build_id !== detail.build_id || [home, other].some(info =>
          info.status !== "ready" || info.profile !== "local-full" || info.detail?.status !== "ready")
          || !page.build_id || page.build_id !== other.detail?.build_id || page.dataset_id !== mod.id
          || page.original_id !== id || page.offset !== 0 || page.total !== page.items.length || page.next_offset !== null
          || new Set(page.items.map(item => item.entity_id)).size !== page.items.length) throw new Error();
        const rows = document.createDocumentFragment();
        for (const item of page.items) {
          if (item.original_id !== id || item.status !== "modified" || item.original_name !== detail.entry.name_zh
            || !originalId.test(item.entity_id) || !playerName(item.name_zh)) throw new Error();
          const ids = selected.length > 1 ? selected : [base, mod.id];
          const anchor = item.has_fields ? "?anchor=section-dataset-diff" : "";
          const link = textLink(selectionHref(mod.id, ids, entryHash(item.entity_id) + anchor), item.name_zh);
          const row = element("div", "world-reading__suggestion");
          const label = element("div");
          label.append(element("small", "muted", title), link);
          const values = item.examples?.map(x => x.label + " " + x.before + " → " + x.after).join(" · ");
          if (values) label.append(element("small", "", values));
          row.append(label, read(mod, page.build_id, item.entity_id, item.name_zh));
          rows.append(row);
        }
        if (rows.childElementCount) result.replaceChildren(rows);
        else status.textContent = title + " · 未找到相关改动";
      }).catch(() => {
        if (valid()) status.textContent = title + " · 暂时无法核对，收起后可重试";
      });
    }
  };
  return fold;
}
