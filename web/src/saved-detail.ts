import { t } from "./i18n";
import type { DatasetChoice } from "./api/types";
import type { SavedItem, SavedLibrary } from "./saved";
import { attachProgress } from "./saved-progress";
import { element, savedRow } from "./saved-row";
import "./saved-detail.css";

const COLLECTIBLES = new Set([
  "weapon", "shield", "ammo", "armor", "talisman", "spell", "sorcery", "incantation",
  "ash_of_war", "spirit_ash", "item", "material", "consumable", "key_item",
]);

function detailControls(library: SavedLibrary, datasetId: string, item: SavedItem, dataset?: DatasetChoice) {
  const panel = element("div", "saved-detail");
  panel.dataset.dataset = datasetId;
  panel.setAttribute("role", "group");
  panel.setAttribute("aria-label", t("收藏进度与本地笔记", "Saved progress and local notes"));

  // Keep the shared autosave, limit and storage warnings. No catalog links enter the detail controls.
  const record = savedRow(item, datasetId, [datasetId], undefined, {});
  if (dataset?.id === datasetId) record.setSources([dataset]);
  attachProgress(record, library, refresh, refresh);
  const progress = record.row.querySelector<HTMLLabelElement>(".saved-progress")!;
  const checkbox = progress.querySelector("input")!;
  const notes = record.row.querySelector<HTMLDetailsElement>(".saved-note")!;
  const warning = record.row.querySelector<HTMLElement>(".saved-progress-warning")!;
  const caption = element("span", "saved-detail__state");
  const collectible = COLLECTIBLES.has(item.entryType ?? "") || COLLECTIBLES.has(item.id.split(":")[1] ?? "");
  const goal = collectible ? t("已获得", "Obtained") : t("已完成", "Completed");
  const pending = collectible ? t("想要", "Wanted") : t("待完成", "Pending");

  function refresh(): void {
    caption.textContent = checkbox.checked ? goal : pending;
    progress.title = checkbox.checked ? t(`改为${pending}`, `Mark as ${pending}`) : t(`标记为${goal}`, `Mark as ${goal}`);
    checkbox.setAttribute("aria-label", [goal, record.label, record.sourceLabel].filter(Boolean).join(" · "));
  }

  progress.append(caption);
  panel.append(progress, notes, warning);
  refresh();
  return {
    panel,
    dispose() {
      checkbox.onchange = null;
      notes.ontoggle = null;
      const editor = notes.querySelector("textarea");
      if (editor) editor.value = "";
      panel.remove();
    },
  };
}

export function mountSavedDetail(
  actions: HTMLElement, library: SavedLibrary, datasetId: string, entityId: string, signal?: AbortSignal, dataset?: DatasetChoice,
): () => void {
  if (signal?.aborted) return () => {};
  const identity: SavedItem = { kind: "entry", id: entityId, label: "" };
  let controls: ReturnType<typeof detailControls> | undefined;
  function sync(event?: Event): void {
    if (event && !controls?.panel.contains(event.target as Node)) return;
    const focused = controls?.panel.querySelector(":focus")?.tagName;
    controls?.dispose();
    const item = library.get(datasetId, identity);
    controls = item ? detailControls(library, datasetId, item, dataset) : undefined;
    if (controls) actions.append(controls.panel);
    if (focused) (controls?.panel.querySelector<HTMLElement>(focused)
      ?? actions.querySelector<HTMLElement>(".save-toggle"))?.focus({ preventScroll: true });
  }
  function changed(event: Event): void {
    const target = event.target instanceof HTMLElement ? event.target.closest<HTMLElement>(".save-control") : null;
    if (target?.dataset.dataset && target.dataset.dataset !== datasetId) return;
    const detail = (event as CustomEvent).detail;
    if (!detail || (detail.kind === "entry" && detail.id === entityId)) sync();
  }
  function storage(event: StorageEvent): void {
    if (event.key !== null && !event.key.endsWith(`:${encodeURIComponent(datasetId)}:entry:${entityId}`)) return;
    const editor = controls?.panel.querySelector("textarea")?.parentElement;
    if (editor) editor.addEventListener("toggle", sync, { once: true, signal });
    else sync();
    for (const control of actions.querySelectorAll<HTMLElement>(".save-control")) {
      if (control.dataset.dataset === datasetId) control.dispatchEvent(new Event("refreshsaved"));
    }
  }
  function dispose(): void {
    actions.removeEventListener("savedchange", changed);
    window.removeEventListener("storage", storage);
    signal?.removeEventListener("abort", dispose);
    controls?.dispose();
    controls = undefined;
  }
  sync();
  actions.addEventListener("savedchange", changed);
  window.addEventListener("storage", storage);
  signal?.addEventListener("abort", dispose, { once: true });
  return dispose;
}
