import { t } from "./i18n";
import type { SavedItem, SavedLibrary } from "./saved";
import { attachProgress } from "./saved-progress";
import { element, savedRow } from "./saved-row";
import "./saved-detail.css";

const COLLECTIBLES = new Set([
  "weapon", "shield", "ammo", "armor", "talisman", "spell", "sorcery", "incantation",
  "ash_of_war", "spirit_ash", "item", "material", "consumable", "key_item",
]);

function detailControls(library: SavedLibrary, datasetId: string, item: SavedItem) {
  const panel = element("div", "saved-detail");
  panel.dataset.dataset = datasetId;
  panel.setAttribute("role", "group");
  panel.setAttribute("aria-label", t("收藏进度与本地笔记", "Saved progress and local notes"));

  // Keep the shared autosave, limit and storage warnings. No catalog links enter the detail controls.
  const record = savedRow(item, datasetId, [datasetId], undefined, {});
  attachProgress(record, library, refresh);
  const progress = record.row.querySelector<HTMLLabelElement>(".saved-progress")!;
  const checkbox = progress.querySelector("input")!;
  const notes = record.row.querySelector<HTMLDetailsElement>(".saved-note")!;
  const warning = record.row.querySelector<HTMLElement>(".saved-progress-warning")!;
  const caption = element("span", "saved-detail__state");
  const collectible = COLLECTIBLES.has(item.entryType ?? "") || COLLECTIBLES.has(item.id.split(":")[1] ?? "");
  const goal = collectible ? t("已获得", "Obtained") : t("已完成", "Completed");
  const pending = collectible ? t("想要", "Wanted") : t("待完成", "Pending");
  const source = record.row.querySelector(".saved-item__source")?.textContent;
  let editor: HTMLTextAreaElement | undefined;
  let editorEvents: AbortController | undefined;

  function refresh(): void {
    caption.textContent = checkbox.checked ? goal : pending;
    progress.title = checkbox.checked ? t(`改为${pending}`, `Mark as ${pending}`) : t(`标记为${goal}`, `Mark as ${goal}`);
    checkbox.setAttribute("aria-label", [goal, record.label, source].filter(Boolean).join(" · "));
  }

  function releaseEditor(): void {
    if (!editor) return;
    editorEvents?.abort();
    editor.oninput = editor.onkeydown = null;
    editor.value = "";
    editor.remove();
    notes.querySelector("small")?.remove();
    editor = undefined;
  }

  const toggle = notes.ontoggle!;
  const change = checkbox.onchange!;
  checkbox.onchange = event => {
    if (library.has(datasetId, item)) change.call(checkbox, event);
  };
  notes.ontoggle = event => {
    releaseEditor();
    toggle.call(notes, event);
    if (!notes.open) return;
    const input = notes.querySelector("textarea")!;
    editor = input;
    editorEvents = new AbortController();
    const { signal } = editorEvents;
    const save = input.oninput!;
    let composing = false;
    input.addEventListener("compositionstart", () => { composing = true; }, { signal });
    input.addEventListener("compositionend", () => {
      composing = false;
      queueMicrotask(() => {
        if (input === editor && notes.open && input.value !== (item.note ?? "")) {
          input.dispatchEvent(new Event("input"));
        }
      });
    }, { signal });
    input.addEventListener("keydown", event => {
      if (event.key === "Escape" && (composing || event.isComposing || event.keyCode === 229)) {
        event.stopImmediatePropagation();
      }
    }, { capture: true, signal });
    input.oninput = event => {
      event.stopPropagation();
      if (composing || (event as InputEvent).isComposing || !library.has(datasetId, item)) return;
      save.call(input, event);
      refresh();
    };
  };
  progress.append(caption);
  panel.append(progress, notes, warning);
  refresh();
  return {
    panel,
    dispose() {
      checkbox.onchange = null;
      notes.ontoggle = null;
      releaseEditor();
      panel.remove();
    },
  };
}

export function mountSavedDetail(
  actions: HTMLElement, library: SavedLibrary, datasetId: string, entityId: string, signal?: AbortSignal,
): () => void {
  if (signal?.aborted) return () => {};
  const identity: SavedItem = { kind: "entry", id: entityId, label: "" };
  let controls: ReturnType<typeof detailControls> | undefined;
  function sync(): void {
    controls?.dispose();
    controls = undefined;
    if (!library.has(datasetId, identity)) return;
    const item = library.list(datasetId).find(entry => entry.kind === "entry" && entry.id === entityId);
    if (!item) return;
    controls = detailControls(library, datasetId, item);
    actions.append(controls.panel);
  }
  function changed(event: Event): void {
    const target = event.target instanceof HTMLElement ? event.target.closest<HTMLElement>(".save-control") : null;
    if (target?.dataset.dataset && target.dataset.dataset !== datasetId) return;
    const detail = (event as CustomEvent).detail;
    if (!detail || (detail.kind === "entry" && detail.id === entityId)) sync();
  }
  function storage(event: StorageEvent): void {
    if (event.key !== null && !event.key.endsWith(`:${encodeURIComponent(datasetId)}:entry:${entityId}`)) return;
    sync();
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
