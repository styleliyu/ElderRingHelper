import { button, element, statusElement } from "../dom";
import { t } from "../i18n";
import type { CropReview } from "./icon-query";
import {
  BatchAccessChanged, batchLibraries, batchScope, searchBatchCrop, type BatchLibrary, type BatchSource,
} from "./screenshot-batch-access";
import type { GridBox } from "./screenshot-grid";
import "./screenshot-batch.css";

interface BatchCrop {
  key: string;
  name: string;
  box: GridBox;
  stamp: HTMLCanvasElement;
  select: HTMLButtonElement;
}

function canSend(image: ImageBitmap, { box, key, stamp }: BatchCrop) {
  const { x, y, size } = box;
  return [x, y, size].every(Number.isSafeInteger) && x >= 0 && y >= 0 && size >= 16
    && x + size <= image.width && y + size <= image.height && (size < image.width || size < image.height)
    && key === [x, y, size].join(",") && stamp.isConnected && stamp.width === 64 && stamp.height === 64;
}

export function mountScreenshotBatch(
  dialog: HTMLDialogElement, source: BatchSource, review: CropReview,
  encode: (image: ImageBitmap, box: GridBox) => string, reset: () => void, status: HTMLElement,
) {
  const panel = element("details", "screenshot-batch");
  panel.hidden = true;
  const title = element("summary", "", t("批量选框", "Select multiple crops"));
  const list = element("div", "screenshot-batch__list");
  const summary = element("p");
  const progress = statusElement("p");
  progress.tabIndex = -1;
  const send = button(t("确认发送所选框", "Send selected crops"), undefined, "button button--secondary");
  const stop = button(t("停止", "Stop"));
  send.disabled = stop.hidden = true;
  panel.append(title, list, summary, send, stop, progress);

  let image: ImageBitmap | undefined;
  let crops: BatchCrop[] = [];
  let signature = "";
  let libraries: BatchLibrary[] = [];
  let probe: AbortController | undefined;
  let active: AbortController | undefined;
  let viewing: AbortController | undefined;
  let consent = "";
  let completed = 0, total = 0;
  let disposed = false;
  let rows: ReturnType<typeof row>[] = [];
  const live = () => !disposed && dialog.open && dialog.isConnected && !document.hidden;
  const checking = t("正在核对本机图库…", "Checking local galleries…");
  function missing(key: string) {
    const result = review.records.get(key);
    return result?.query ? [] : libraries.filter(book => !result?.hits.has(book.id));
  }
  function row(crop: BatchCrop) {
    const label = element("label");
    const view = element("button", "screenshot-batch__view");
    view.type = "button";
    view.onclick = () => {
      if (!active && live() && view.isConnected && crop.select.isConnected) crop.select.click();
    };
    const check = element("input");
    check.type = "checkbox";
    check.autocomplete = "off";
    check.checked = false;
    check.onchange = () => {
      progress.textContent = "";
      update();
    };
    const stamp = element("canvas");
    stamp.width = stamp.height = 64;
    stamp.setAttribute("aria-hidden", "true");
    stamp.getContext("2d")!.drawImage(crop.stamp, 0, 0);
    const name = element("span", "", crop.name);
    const state = element("small");
    name.append(state);
    label.append(check, stamp, name);
    list.append(label);
    return { crop, label, view, check, stamp, name, state };
  }
  function clearRows() {
    for (const item of rows) {
      item.check.onchange = null;
      item.view.onclick = null;
      item.stamp.width = item.stamp.height = 0;
    }
    list.replaceChildren();
    rows = [];
    consent = "";
    send.disabled = true;
    summary.textContent = progress.textContent = "";
  }
  function selected() {
    return rows.filter(item => item.check.checked && !item.check.disabled).map(item => ({
      ...item, books: missing(item.crop.key),
    }));
  }
  function selectionKey(plan: ReturnType<typeof selected>) {
    return JSON.stringify(plan.map(({ crop, books }) => [crop.key, books.map(book => book.id)]));
  }
  function update() {
    if (active || panel.hidden || !panel.open) return;
    for (const { crop, check, state, label, view, stamp, name } of rows) {
      const books = missing(crop.key);
      const result = review.records.get(crop.key);
      check.disabled = !books.length;
      if (check.disabled) {
        check.checked = false;
        view.disabled = false;
        if (label.isConnected) {
          view.append(stamp, name);
          label.replaceWith(view);
        }
        state.textContent = result?.query ? t("查看筛选结果", "View filtered results") : review.label(crop.key, t("查看", "View"));
      } else {
        if (view.isConnected) {
          label.append(stamp, name);
          view.replaceWith(label);
        }
        state.textContent = books.length === libraries.length ? t("未查", "Unchecked")
          : [t("待查", "Remaining"), ...books.map(book => book.label)].join(" · ");
      }
    }
    const plan = selected();
    consent = selectionKey(plan);
    const count = plan.length;
    const requests = plan.reduce((sum, item) => sum + item.books.length, 0);
    const owners = new Set(plan.flatMap(item => item.books.map(book => book.id)));
    const names = libraries.filter(book => !count || owners.has(book.id)).map(book => book.label).join(t("、", ", "));
    send.hidden = rows.every(item => item.check.disabled);
    summary.textContent = send.hidden ? "" : t(`本机 · ${names}`, `Local · ${names}`) + (count ? t(
      `。已选 ${count} 框，发送 ${requests} 次。`, `. ${count} crops selected, ${requests} requests.`) : "");
    send.disabled = !requests;
  }
  function finish(message: string) {
    const focused = document.activeElement === stop;
    active?.abort();
    active = undefined;
    stop.hidden = true;
    for (const item of rows) item.check.checked = false;
    update();
    progress.textContent = message;
    if (focused) progress.focus();
  }
  function stopRun() {
    if (active) finish(t(`已停止（${completed}/${total}）。可逐框查看已查结果。`,
      `Stopped (${completed}/${total}). Review completed crops individually.`));
  }
  function cancel() {
    if (viewing && status.textContent === checking) status.textContent = "";
    viewing?.abort();
    viewing = undefined;
    stopRun();
  }
  function clear() {
    cancel();
    probe?.abort();
    probe = undefined;
    panel.hidden = true;
    panel.open = false;
    send.disabled = true;
    crops = [];
    libraries = [];
    image = undefined;
    signature = "";
    clearRows();
  }
  function closeIfHidden() {
    if (document.hidden) {
      if (panel.hidden) clear();
      else cancel();
    } else if (panel.hidden) review.refresh();
  }
  document.addEventListener("visibilitychange", closeIfHidden);
  function changed(event: Event) {
    const input = event.target;
    if (!(input instanceof HTMLInputElement)) return;
    if (input.closest(".multi-icon-sources")) clear();
    if (event.type === "input" && input.closest(".icon-query")) {
      clear();
      if (!input.value.trim()) queueMicrotask(() => { if (!disposed) review.refresh(); });
    }
  }
  dialog.addEventListener("input", changed, true);
  dialog.addEventListener("change", changed, true);
  panel.ontoggle = () => {
    if (!panel.open || panel.hidden) {
      stopRun();
      clearRows();
      return;
    }
    if (!rows.length) {
      try { rows = crops.map(row); }
      catch { clear(); return; }
    }
    update();
  };
  stop.onclick = stopRun;

  function warn(message: string) {
    status.textContent = message;
    if (document.activeElement === document.body || panel.contains(document.activeElement)) {
      status.tabIndex = -1;
      status.focus();
    }
  }
  function revoke(owner?: string) {
    clear();
    reset();
    review.discardBatch(owner);
    warn(t("未能核对本机图库，请重新选框。", "Cannot verify the local gallery. Select crops again."));
  }
  function revisit(key: string, resume: () => void) {
    const result = review.records.get(key);
    if (!result) return;
    const scope = batchScope(source);
    const cached = [...result.hits].filter(([, hit]) => !!hit.batchEdition);
    const targets = scope?.targets.filter(target => cached.some(([id]) => id === target.id));
    if (!scope || !targets || targets.length !== cached.length) return revoke();
    const { signal } = viewing = new AbortController();
    const current = () => !signal.aborted && live() && review.key === key && review.records.get(key) === result
      && batchScope(source)?.signature === scope.signature;
    status.textContent = checking;
    void batchLibraries(source.api, targets, signal).then(books => {
      if (!current()) return;
      for (const book of books) {
        const hit = result.hits.get(book.id);
        if (!hit || hit.batchEdition !== book.edition || hit.data.build_id !== book.build) return revoke(book.id);
      }
      status.textContent = "";
      viewing = undefined;
      resume();
    }).catch(error => {
      if (!current()) return;
      if (error instanceof BatchAccessChanged) return revoke(error.owner);
      viewing = undefined;
      reset();
      warn(t("暂时无法核对图库，请点选该框重试。", "Cannot verify the gallery. Select the crop to retry."));
    });
  }

  async function run() {
    const bitmap = image;
    const scope = batchScope(source);
    if (!live() || !bitmap || !panel.open || panel.hidden || send.disabled || active) return;
    if (!scope || signature !== scope.signature) return clear();
    const plan = selected();
    if (!plan.length || selectionKey(plan) !== consent) return update();
    cancel();
    completed = 0;
    total = plan.reduce((sum, item) => sum + item.books.length, 0);
    const { signal } = active = new AbortController();
    const current = () => !signal.aborted && live() && panel.open && !panel.hidden && image === bitmap
      && batchScope(source)?.signature === scope.signature;
    for (const item of rows) item.check.disabled = item.view.disabled = true;
    send.hidden = true;
    stop.hidden = false;
    stop.focus({ preventScroll: true });
    progress.textContent = checking;
    const verify = async () => {
      if (!current()) throw new Error();
      const fresh = await batchLibraries(source.api, scope.targets, signal);
      if (!current()) throw new Error();
      for (const [index, book] of libraries.entries()) {
        const latest = fresh[index];
        if (!latest || latest.id !== book.id || latest.edition !== book.edition || latest.label !== book.label) {
          throw new BatchAccessChanged(book.id);
        }
      }
    };
    try {
      source.prepare?.();
      reset();
      review.refresh();
      await verify();
      for (const { crop, check, books, state } of plan) {
        let rgb: string | undefined;
        for (const book of books) {
          const target = scope.targets.find(target => target.id === book.id);
          if (!current() || !check.checked || !check.isConnected || !canSend(bitmap, crop) || !target
            || !missing(crop.key).includes(book)) throw new Error();
          state.textContent = t("匹配中", "Searching");
          progress.textContent = t(`已查 ${completed}/${total} · ${crop.name} · ${book.label}`,
            `${completed}/${total} complete · ${crop.name} · ${book.label}`);
          rgb ??= encode(bitmap, crop.box);
          const data = await searchBatchCrop(target, book, rgb, signal);
          await verify();
          if (!current() || !check.checked || !review.cacheBatch(crop.key, data, book.edition)) throw new Error();
          completed++;
          state.textContent = review.label(crop.key);
        }
      }
      if (current()) finish(t(`已完成 ${completed} 次查找。`, `${completed} searches complete.`));
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof BatchAccessChanged) return revoke(error.owner);
      finish(t(`已停止（${completed}/${total}）。请核对资料库或重新选择。`,
        `Stopped (${completed}/${total}). Check the libraries or select crops again.`));
    }
  }
  send.onclick = () => void run();

  function sync(bitmap: ImageBitmap | undefined, available: BatchCrop[]) {
    if (disposed) return;
    if (!bitmap || !live() || dialog.querySelector('section[aria-busy="true"]')
      || dialog.querySelector<HTMLInputElement>(".icon-query:not([hidden]) input")?.value.trim()) return clear();
    const next = available.filter(item => canSend(bitmap, item));
    const scope = next.length >= 2 && batchScope(source);
    if (!scope) return clear();
    if (image === bitmap && signature === scope.signature && crops.length === next.length
      && next.every((item, i) => item === crops[i])) return update();
    clear();
    image = bitmap;
    signature = scope.signature;
    crops = next;
    const { signal } = probe = new AbortController();
    void batchLibraries(source.api, scope.targets, signal).then(books => {
      if (signal.aborted || !live() || batchScope(source)?.signature !== signature) return;
      for (const book of books) {
        for (const record of review.records.values()) {
          const hit = record.hits.get(book.id);
          if (hit && (hit.data.build_id !== book.build || (hit.batchEdition && hit.batchEdition !== book.edition))) {
            reset();
            review.clear(book.id);
            break;
          }
        }
      }
      if (signal.aborted) return;
      libraries = books;
      panel.hidden = false;
    }).catch(error => {
      if (signal.aborted) return;
      if (error instanceof BatchAccessChanged && [...review.records.values()].some(record =>
        [...record.hits].some(([id, hit]) => hit.batchEdition && (!error.owner || id === error.owner)))) {
        return revoke(error.owner);
      }
      clear();
    });
  }

  return {
    panel, sync, cancel, clear, revisit,
    dispose() {
      disposed = true;
      clear();
      document.removeEventListener("visibilitychange", closeIfHidden);
      dialog.removeEventListener("input", changed, true);
      dialog.removeEventListener("change", changed, true);
    },
  };
}
