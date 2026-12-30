import { button as makeButton, element, statusElement } from "../dom";
import { ApiClientError, type ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import type { SavedLibrary } from "../saved";
import { detectCrops, MAX_CROP_CANDIDATES } from "./auto-crop";
import { bindIconDialog, confirmObject, createIconLookup, type LookupApi } from "./icon-lookup";
import { createIconQuery, CropReview, noIconQueryMatches, revealPickedIcon, type CropHit } from "./icon-query";
import { mountIconSave } from "./icon-saved";
import { displayedIcon, verifiedSource, type DisplayedIcon } from "./multi-icon-source";
import { mountScreenshotBatch } from "./screenshot-batch";
import type { BatchApi, BatchSource } from "./screenshot-batch-access";
import { createGridEditor, focusCrop, type GridArea } from "./screenshot-grid";
import { decodeLargeScreenshot, LARGE_SCREENSHOT_MAX_BYTES, largeScreenshotAction, largeScreenshotError } from "./large-screenshot";
import { mountScreenshotReview, type ScreenshotReviewScope } from "./screenshot-review";
import type { ScreenshotTopicsApi } from "./screenshot-topics";
import { renderVisualResults, withoutSource, type VisualResponse } from "./visual";
import "./auto-crop.css";
import "./icon-workspace.css";

type Box = { x: number; y: number; size: number };
type Point = { x: number; y: number };
type Candidate = { box: Box; grid: boolean; adjusted?: boolean };

function wholeCrop(box: Box): Box {
  const x = Math.ceil(box.x), y = Math.ceil(box.y);
  const size = Math.floor(Math.min(box.x + box.size - x, box.y + box.size - y));
  return { x, y, size: Math.max(0, size) };
}

export function squareCrop(start: Point, end: Point, width: number, height: number): Box {
  const size = Math.min(Math.max(Math.abs(end.x - start.x), Math.abs(end.y - start.y)), width, height);
  const x = Math.min(width - size, Math.max(0, end.x < start.x ? start.x - size : start.x));
  const y = Math.min(height - size, Math.max(0, end.y < start.y ? start.y - size : start.y));
  return wholeCrop({ x, y, size });
}

function initialCrop({ width, height }: ImageBitmap): Box {
  const size = Math.min(width, height);
  return { x: Math.floor((width - size) / 2), y: Math.floor((height - size) / 2), size };
}

function boundCrop(x: number, y: number, size: number, source: ImageBitmap): Box {
  return {
    x: Math.min(source.width - size, Math.max(0, Math.round(x))),
    y: Math.min(source.height - size, Math.max(0, Math.round(y))),
    size,
  };
}

function button(label: string): HTMLButtonElement {
  return makeButton(label, undefined, "button button--secondary");
}

function drawCrop(ctx: CanvasRenderingContext2D, source: ImageBitmap | HTMLImageElement, box: Box, side: number): void {
  // Interpolation can sample neighbours outside drawImage's source rectangle.
  const { x, y, size } = wholeCrop(box);
  if (!(size >= 16)) throw new Error();
  const clip = element("canvas");
  clip.width = clip.height = size;
  try {
    const copy = clip.getContext("2d")!;
    copy.imageSmoothingEnabled = false;
    copy.drawImage(source, x, y, size, size, 0, 0, size, size);
    ctx.drawImage(clip, 0, 0, side, side);
  } finally {
    clip.width = 0;
  }
}

export function encodeSelection(
  source: ImageBitmap | HTMLImageElement, box?: Box, scaled = element("canvas"),
): string {
  scaled.width = scaled.height = 224;
  const ctx = scaled.getContext("2d")!;
  ctx.fillStyle = "#222222";
  ctx.fillRect(0, 0, 224, 224);
  ctx.imageSmoothingQuality = "high";
  if (box) {
    drawCrop(ctx, source, box, 224);
  } else {
    const w = source instanceof HTMLImageElement ? source.naturalWidth : source.width;
    const h = source instanceof HTMLImageElement ? source.naturalHeight : source.height;
    const ratio = 224 / Math.max(w, h);
    ctx.drawImage(source, (224 - w * ratio) / 2, (224 - h * ratio) / 2, w * ratio, h * ratio);
  }
  const rgba = ctx.getImageData(0, 0, 224, 224).data;
  let bytes = "";
  for (let i = 0; i < rgba.length; i += 4) {
    bytes += String.fromCharCode(rgba[i]!, rgba[i + 1]!, rgba[i + 2]!);
  }
  return btoa(bytes);
}

export function matchesImageHeader(type: string, header: Uint8Array): boolean {
  const starts = (bytes: number[], offset = 0): boolean =>
    bytes.every((value, index) => header[offset + index] === value);
  switch (type) {
    case "image/png": return starts([137, 80, 78, 71, 13, 10, 26, 10]);
    case "image/jpeg": return starts([255, 216, 255]);
    case "image/webp": return starts([82, 73, 70, 70]) && starts([87, 69, 66, 80], 8);
    default: return false;
  }
}

function cropKey({ x, y, size }: Box) { return `${x},${y},${size}`; }

export function cropPrivacy(host?: string) {
  return host
    ? t(`原图留在本机。确认后只把选区发给 ${host}。`, `The original stays on this device. Confirm to send only the crop to ${host}.`)
    : t("原图留在本机，只发送你确认的选区。", "Only confirmed crops are sent. The original stays on this device.");
}

export function mountCropControls(
  dialog: HTMLDialogElement, submit: (rgb: string) => void, reset: (reading?: boolean) => void, review?: CropReview,
  saving?: ScreenshotReviewScope, lookup?: ReturnType<typeof createIconLookup>, batchSource?: BatchSource,
  headerTitle?: HTMLElement,
): () => void {
  const single = !dialog.classList.contains("multi-icon-dialog");
  const picker = element("label", "icon-source");
  const instructions = element("p", "icon-source-hint", t(
    "拖动框选一个完整图标，点按或用方向键移动。",
    "Drag to crop, tap or use arrow keys to move, +/− to resize.",
  ));
  const input = element("input");
  input.type = "file";
  input.accept = "image/png,image/jpeg,image/webp";
  const fileAction = element("strong", "", t("选择图片", "Choose image"));
  picker.append(input, fileAction,
    element("span", "", t("也可粘贴或拖入 PNG、JPEG、WebP", "Or paste or drop a PNG, JPEG or WebP")));
  if (single) {
    input.autofocus = true;
    input.title = cropPrivacy();
  }
  const canvas = element("canvas");
  canvas.tabIndex = 0;
  canvas.hidden = true;
  canvas.setAttribute("aria-label", t("框选一个图标", "Crop one icon"));
  canvas.setAttribute("aria-description", instructions.textContent!);
  canvas.setAttribute("aria-keyshortcuts", "ArrowLeft ArrowRight ArrowUp ArrowDown - = Home");
  const status = statusElement("p");
  const send = button(t("用选区搜图", "Search selection"));
  send.className = "button button--primary";
  send.disabled = true;
  const adjust = element("div", "icon-crop-tools");
  adjust.setAttribute("role", "group");
  adjust.setAttribute("aria-label", t("调整选区", "Adjust selection"));
  adjust.hidden = true;
  const shrink = button("−"), grow = button("+"), restore = button(t("重置选区", "Reset crop"));
  shrink.title = t("缩小选区", "Shrink selection");
  grow.title = t("扩大选区", "Enlarge selection");
  shrink.setAttribute("aria-label", shrink.title);
  grow.setAttribute("aria-label", grow.title);
  const dimensions = element("output");
  dimensions.setAttribute("aria-label", t("选区尺寸", "Selection size"));
  const scanLabel = t("自动框选", "Find icon cells");
  const automatic = button(scanLabel);
  automatic.title = t("仅在本机查找方格，核对后再发送选区", "Find cells on this device. Check the crop before sending.");
  automatic.setAttribute("aria-expanded", "false");
  automatic.classList.add("icon-crop-detect");
  adjust.append(shrink, dimensions, grow, restore, automatic);
  const saved = element("div", "icon-crop-saved");
  saved.setAttribute("role", "group");
  saved.setAttribute("aria-label", t("临时保留的选区", "Crops kept in this dialog"));
  saved.hidden = true;
  const keep = button(t("保留选区", "Keep crop"));
  const forget = button(t("清空选区", "Clear saved crops"));
  const slots: ReturnType<typeof thumbnail>[] = [];
  const candidates: typeof slots = [];
  const choices = element("div", "icon-crop-saved icon-crop-auto");
  choices.setAttribute("role", "group");
  choices.setAttribute("aria-label", t("候选选区", "Suggested crops"));
  choices.hidden = true;
  const notice = element("small");
  notice.setAttribute("aria-live", "polite");
  const bar = element("div", "icon-crop-review");
  bar.hidden = true;
  const summary = element("small");
  summary.setAttribute("aria-live", "polite");
  const next = button(t("下一个未查", "Next unchecked"));
  const back = button(t("选区列表", "Crop list"));
  back.onclick = () => {
    const active = [...candidates, ...slots].find(slot => slot.key === cropKey(box)) ?? slots[0] ?? candidates[0];
    dialog.removeAttribute("data-review");
    if (active && modes.hidden && modes.contains(active.select)) dialog.querySelector<HTMLButtonElement>(".icon-multiple")?.click();
    if (active) active.select.focus();
    else focusCrop(canvas);
  };
  bar.append(summary, next);
  const refreshSave = review && saving && mountIconSave(dialog, bar, review, saving);
  const navigation = element("span");
  navigation.append(back);
  bar.append(navigation);
  const picks = review && saving && mountScreenshotReview(dialog, bar, review, saving, lookup, key => {
    const slot = slots.find(slot => slot.key === key) ?? suggested.get(key);
    if (!slot || !source || canvas.inert) return;
    lookup?.clear();
    selectCrop(slot.box, () => {
      const picked = dialog.querySelector<HTMLButtonElement>('.icon-crop-pick[aria-pressed="true"]')
        ?? [...dialog.querySelectorAll<HTMLButtonElement>(".icon-crop-pick:not(:disabled)")]
          .find(control => !control.closest("[hidden]"));
      if (!picked) return;
      revealPickedIcon(picked);
      picked.focus({ preventScroll: true });
      picked.scrollIntoView?.({ block: "center" });
    });
  });
  const maxSlots = 4;
  const batch = review && batchSource && mountScreenshotBatch(dialog, batchSource, review, encodeSelection, reset, status);
  saved.append(keep, forget);
  const workspace = headerTitle ? element("div", "icon-workspace") : undefined;
  const modes = element("div", "icon-modes");
  const preview = headerTitle ? element("canvas", "icon-preview") : undefined;
  const matches = headerTitle ? element("div", "icon-matches") : undefined;
  const libraries = () => matches?.querySelector<HTMLDetailsElement>(".icon-libraries");
  if (workspace && preview && matches) {
    dialog.classList.add("icon-search");
    const editor = element("div", "icon-editor");
    const edit = button(t("调整选区", "Edit crop"));
    edit.classList.add("icon-edit");
    edit.setAttribute("aria-label", edit.textContent!);
    const multiple = button(t("多选", "Multiple"));
    multiple.classList.add("icon-multiple");
    multiple.setAttribute("aria-expanded", "false");
    multiple.onclick = () => {
      const open = multiple.getAttribute("aria-expanded") !== "true";
      multiple.setAttribute("aria-expanded", String(open));
      modes.hidden = !open;
      if (open) {
        const scope = libraries();
        if (scope) scope.open = false;
        modes.scrollIntoView?.({ block: "nearest" });
      }
    };
    headerTitle?.after(multiple);
    modes.hidden = true;
    edit.onclick = () => {
      dialog.removeAttribute("data-review");
      focusCrop(canvas);
    };
    headerTitle?.before(edit);
    const selection = element("div", "icon-selection");
    preview.setAttribute("aria-hidden", "true");
    selection.append(preview, element("h3", "", t("选区预览", "Selection")));
    modes.append(automatic, saved);
    editor.append(canvas, send, adjust);
    matches.append(selection, modes, notice, choices, bar);
    workspace.append(editor, matches);
    dialog.append(picker, status, workspace);
  } else {
    dialog.append(picker, instructions, status, canvas, send, adjust, saved, notice, choices, bar);
  }
  if (batch) choices.after(batch.panel);
  let source: ImageBitmap | undefined;
  let box: Box;
  let start: Point | undefined;
  let dragOrigin: Box | undefined;
  let dragged = false;
  let generation = 0;
  let suggested = new Map<string, Candidate & { name: string }>();
  const grid = createGridEditor(canvas, () => source, editing => {
    start = dragOrigin = undefined;
    send.hidden = notice.hidden = editing;
    workspace?.classList.toggle("is-grid", editing);
    canvas.setAttribute("aria-description", editing
      ? t("拖动框选多行图标，按 Enter 拆分，Esc 取消。", "Drag across icons. Enter splits, Escape cancels.")
      : instructions.textContent!);
    choices.hidden = editing || !candidates.length;
    adjust.classList.toggle("icon-crop-tools--grid", editing);
    canvas.setAttribute("aria-keyshortcuts", editing
      ? "ArrowLeft ArrowRight ArrowUp ArrowDown Shift+ArrowLeft Shift+ArrowRight Shift+ArrowUp Shift+ArrowDown Home Enter Escape"
      : "ArrowLeft ArrowRight ArrowUp ArrowDown - = Home");
    canvas.setAttribute("aria-label", editing
      ? t("框选整块物品。方向键移动，Shift 加方向键调整宽高。", "Crop a grid. Arrows move, Shift and arrows resize.")
      : t("框选一个图标", "Crop one icon"));
    const multiple = dialog.querySelector<HTMLButtonElement>(".icon-multiple");
    if (multiple) multiple.disabled = editing;
    if (editing) {
      batch?.clear();
      send.disabled = true;
      status.textContent = "";
      reset();
      refreshSlots();
    } else draw();
  }, applyGrid, () => [...suggested.values()].filter(item => !item.adjusted).map(item => item.box));
  if (workspace) {
    automatic.after(grid.toggle);
    modes.after(grid.panel);
  } else adjust.append(grid.toggle, grid.panel);
  if (review) review.refresh = refreshSlots;
  function canResume() {
    if (!source || !review || dialog.querySelector(".icon-query:not([hidden])")) return false;
    const hits = review.records.get(cropKey(box))?.hits;
    return !!hits?.size && [...hits.keys()].every(owner => !saving || saving.current(owner));
  }
  function refreshSlots() {
    if (grid.active) {
      picks?.clearTopics();
      saved.hidden = bar.hidden = true;
      return;
    }
    saved.hidden = !source;
    forget.hidden = !slots.length;
    keep.textContent = slots.length ? t(`保留选区 ${slots.length}/${maxSlots}`, `Keep crop ${slots.length}/${maxSlots}`) : t("保留选区", "Keep crop");
    keep.disabled = !source || box.size < 16 || slots.length === maxSlots;
    const all = [...candidates, ...slots];
    const unique = new Map<string, typeof slots[number]>();
    const pendingSearch = all.length && dialog.querySelector('section[aria-busy="true"]');
    let done = 0, active = t("手动选区", "Manual crop");
    for (const slot of all) {
      const current = slot.key === cropKey(box);
      slot.select.setAttribute("aria-pressed", String(current));
      if (current && slots.includes(slot)) keep.disabled = true;
      const result = review?.records.get(slot.key);
      const state = current && pendingSearch && !result?.hits.size
        ? t("匹配中", "Searching") : review?.label(slot.key) ?? t("未查", "Unchecked");
      if (state !== slot.badge.textContent) slot.badge.textContent = state;
      slot.select.setAttribute("aria-label", [slot.name, state, result?.pick?.name].filter(Boolean).join(" · "));
      if (unique.has(slot.key)) continue;
      unique.set(slot.key, slot);
      if (result?.hits.size && result.hits.size === review?.total) done++;
      if (current) active = [slot.name, result?.pick?.name].filter(Boolean).join(" · ");
    }
    // Folding suggested crops hides their thumbnails, but keeps their confirmed picks.
    batch?.sync(canvas.inert ? undefined : source, [...unique.values()]);
    const hasPicks = refreshSave?.(key => unique.has(key) || suggested.has(key));
    const canReview = picks?.refresh(key => slots.find(slot => slot.key === key)?.name ?? suggested.get(key)?.name);
    bar.hidden = !unique.size && !hasPicks && !canReview;
    const query = dialog.querySelector(".icon-query:not([hidden])");
    if (!query) send.textContent = canResume() ? t("查看本框结果", "View crop results") : t("用选区搜图", "Search selection");
    else if (single) {
      send.textContent = review?.records.get(review.key)?.hits.size
        ? t("重新搜图", "Search again") : t("用选区搜图", "Search selection");
    }
    next.hidden = summary.hidden = !unique.size;
    navigation.hidden = back.hidden = !query || !unique.size;
    if (query && bar.parentElement !== query) query.append(bar);
    else if (!query && bar.previousElementSibling !== (batch?.panel ?? choices)) (batch?.panel ?? choices).after(bar);
    if (!unique.size) { next.onclick = null; summary.textContent = ""; return; }
    const message = unique.size === 1 ? active
      : [t(`已查 ${done}/${unique.size} 框`, `${done}/${unique.size} crops searched`), active].filter(Boolean).join(" · ");
    if (summary.textContent !== message) summary.textContent = message;
    const list = [...unique.values()];
    const index = list.findIndex(slot => slot.key === cropKey(box));
    const remaining = [...list.slice(index + 1), ...list.slice(0, Math.max(0, index))];
    const unchecked = remaining.find(slot => (review?.records.get(slot.key)?.hits.size ?? 0) < (review?.total ?? 1));
    const pending = unchecked ?? remaining.find(slot => {
      const result = review?.records.get(slot.key);
      return result && !result.pick && [...result.hits.values()].some(hit => hit.data.cards.length);
    });
    next.textContent = pending && !unchecked ? t("下一个待确认", "Next to review") : t("下一个未查", "Next unchecked");
    next.hidden = next.disabled = !pending;
    next.onclick = () => {
      if (!pending || !source || canvas.inert) return;
      selectCrop(pending.box);
      if (!unchecked) return;
      pending.select.scrollIntoView?.({ block: "nearest" });
      focusCrop(canvas);
    };
  }
  function selectCrop(position: Box, after?: () => void) {
    if (!source || canvas.inert || grid.active) return;
    batch?.cancel();
    const image = source;
    const panel = dialog.querySelector<HTMLElement>(".icon-query:not([hidden])");
    const key = cropKey(position);
    const result = review?.records.get(key);
    const guarded = result && [...result.hits.values()].some(hit => hit.batchEdition);
    if (panel && key === cropKey(box)) {
      const reveal = () => { revealIconMatches(panel); after?.(); };
      if (batch && guarded) batch.revisit(key, reveal);
      else reveal();
      return;
    }
    change(position);
    let rgb: string | undefined;
    if (result?.hits.size) {
      const resume = () => {
        review?.resume(result, () => rgb ??= encodeSelection(image, position));
        after?.();
      };
      if (batch && guarded) batch.revisit(key, resume);
      else resume();
    }
  }
  function clearSlots(list: typeof slots) {
    for (const slot of list.splice(0)) {
      slot.select.onclick = null;
      slot.stamp.width = slot.stamp.height = 0;
      slot.select.remove();
    }
  }
  function thumbnail(image: ImageBitmap, position: Box, label: string, name = label) {
    const select = button("");
    select.onclick = () => selectCrop(position);
    const stamp = element("canvas");
    stamp.width = stamp.height = 64;
    stamp.setAttribute("aria-hidden", "true");
    drawCrop(stamp.getContext("2d")!, image, position, 64);
    const badge = element("small");
    const caption = element("span", "", label);
    caption.append(badge);
    select.append(stamp, caption);
    return { box: position, key: cropKey(position), name, select, stamp, badge };
  }
  forget.onclick = () => {
    if (canvas.inert || grid.active) return;
    for (const slot of slots) if (!suggested.has(slot.key)) review?.forget(slot.key, dialog);
    clearSlots(slots);
    if (box.size >= 16) status.textContent = "";
    refreshSlots();
    keep.focus();
  };
  function saveCrop() {
    if (!source || canvas.inert || grid.active || keep.disabled) return;
    const n = slots.length + 1;
    const slot = thumbnail(source, { ...box }, t(`选区 ${n}`, `Crop ${n}`));
    slots.push(slot);
    saved.insertBefore(slot.select, forget);
    refreshSlots();
  }
  keep.onclick = () => {
    saveCrop();
    focusCrop(canvas);
  };
  if (review) review.keep = owner => {
    if (!source || canvas.inert || grid.active || (saving && !saving.current(owner))) return false;
    if (suggested.has(review.key) || slots.some(slot => slot.key === review.key)) return true;
    if (!keep.disabled) { saveCrop(); return true; }
    status.textContent = t("已保留四个手动选区。清空后可保留新框。", "Four manual crops saved. Clear them to keep a new crop.");
    revealIconMatches(status);
    return false;
  };
  function clearCandidates() {
    clearSlots(candidates);
    choices.hidden = true;
    notice.textContent = "";
    automatic.textContent = suggested.size ? t("展开候选", "Show crops") : scanLabel;
    automatic.setAttribute("aria-expanded", "false");
  }
  function showCandidates(image: ImageBitmap, proposals: Candidate[]) {
    const prepared: typeof slots = [];
    const next = new Map<string, Candidate & { name: string }>();
    try {
      for (const item of proposals) {
        if (next.has(cropKey(item.box))) continue;
        const n = prepared.length + 1;
        const slot = thumbnail(image, item.box, String(n), t(`候选选区 ${n}`, `Suggested crop ${n}`));
        next.set(slot.key, { ...item, name: slot.name });
        prepared.push(slot);
      }
    } catch (error) {
      clearSlots(prepared);
      throw error;
    }
    clearSlots(candidates);
    for (const key of suggested.keys()) {
      if (!next.has(key) && !slots.some(slot => slot.key === key)) review?.records.delete(key);
    }
    suggested = next;
    candidates.push(...prepared);
    choices.append(...prepared.map(slot => slot.select));
    choices.hidden = false;
    choices.scrollTop = 0;
    automatic.setAttribute("aria-expanded", "true");
    automatic.textContent = t("收起候选", "Hide crops");
    const count = candidates.length;
    notice.textContent = t(`${count} 个候选，点选或拖动修正，再确认搜图。`,
      `${count} suggested. Choose a crop or drag to adjust before searching.`);
  }
  function applyGrid(area: GridArea, boxes: Box[], fullBoxes: Box[] = boxes) {
    if (!source || canvas.inert) return t("请先选择图片。", "Select an image first.");
    const extra: Candidate[] = [];
    const cells: Candidate[] = boxes.map(box => ({ box, grid: true }));
    for (const [key, item] of suggested) {
      const { x, y, size } = item.box;
      const cx = x + size / 2, cy = y + size / 2;
      if (cx < area.x || cx >= area.x + area.width || cy < area.y || cy >= area.y + area.height) {
        extra.push(item);
      } else if (item.adjusted || review?.records.get(key)?.pick) {
        // Keep the exact picked rectangle. A nearby cell never inherits its identity.
        const index = fullBoxes.findIndex(cell => x >= cell.x && y >= cell.y
          && x + size <= cell.x + cell.size && y + size <= cell.y + cell.size);
        if (index >= 0 && cells[index]!.box === boxes[index]) cells[index] = item;
        else extra.push(item);
      }
    }
    if (cells.length + extra.length > MAX_CROP_CANDIDATES) return t(
      `连同范围外和已选的框，最多保留 ${MAX_CROP_CANDIDATES} 个候选。请减少行列或框住更多原有候选。`,
      `Including retained crops, keep at most ${MAX_CROP_CANDIDATES}. Reduce the grid or cover more existing crops.`);
    try { showCandidates(source, [...cells, ...extra]); }
    catch { return t("未能拆分，已保留原选框。", "Could not split the area. Existing crops are unchanged."); }
    box = cells[0]!.box;
    notice.textContent = t(`按行拆分 ${cells.length} 格，已选框保持原位。点选后可移动或缩放，再逐框搜图。`,
      `${cells.length} cells in row order. Picks stay in place. Adjust and search each crop separately.`);
  }
  automatic.onclick = () => {
    if (!source || canvas.inert || grid.active) return;
    if (candidates.length) { clearCandidates(); refreshSlots(); return; }
    try {
      const proposals = suggested.size ? [...suggested.values()] : detectCrops(source).map(box => ({ box, grid: false }));
      if (proposals.length) {
        showCandidates(source, proposals);
        selectCrop(candidates[0]!.box);
        refreshSlots();
        return;
      }
    } catch { clearCandidates(); }
    notice.textContent = t("未找到清晰的图标格，请拖动框选。", "No clear icon cells. Drag to select an icon.");
  };
  function draw(): void {
    if (!source) return;
    batch?.cancel();
    lookup?.changeCrop?.();
    if (review) {
      if (review.key !== cropKey(box) && !suggested.has(review.key)
        && !slots.some(slot => slot.key === review.key)) review.records.delete(review.key);
      review.key = cropKey(box);
    }
    dialog.removeAttribute("data-review");
    reset();
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#222222";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(source, 0, 0);
    if (preview) {
      preview.hidden = source.width === box.size && source.height === box.size;
      const sample = preview.getContext("2d")!;
      sample.fillStyle = "#222222";
      sample.fillRect(0, 0, 224, 224);
      if (!preview.hidden && box.size) sample.drawImage(source, box.x, box.y, box.size, box.size, 0, 0, 224, 224);
    }
    ctx.fillStyle = "rgba(0,0,0,0.48)";
    ctx.fillRect(0, 0, canvas.width, box.y);
    ctx.fillRect(0, box.y + box.size, canvas.width, canvas.height - box.y - box.size);
    ctx.fillRect(0, box.y, box.x, box.size);
    ctx.fillRect(box.x + box.size, box.y, canvas.width - box.x - box.size, box.size);
    ctx.strokeStyle = "#ffd67d";
    ctx.lineWidth = Math.max(2, canvas.width / 220);
    ctx.strokeRect(box.x, box.y, box.size, box.size);
    send.disabled = box.size < 16;
    canvas.ariaInvalid = String(send.disabled);
    status.textContent = send.disabled ? t("选区至少需 16 像素。", "Select at least 16 pixels.") : "";
    adjust.hidden = false;
    const full = initialCrop(source);
    dimensions.value = `${box.size} × ${box.size}`;
    shrink.disabled = box.size <= 16;
    grow.disabled = box.size >= full.size;
    restore.disabled = box.size === full.size && box.x === full.x && box.y === full.y;
    refreshSlots();
  }
  function adjustCell(previous: Box, next: Box) {
    if (!source || next.size < 16 || grid.active) return;
    const key = cropKey(previous), replacement = cropKey(next);
    const candidate = suggested.get(key);
    if (!candidate || suggested.has(replacement) || review?.records.get(key)?.pick
      || slots.some(slot => slot.key === replacement)) return;
    const index = candidates.findIndex(slot => slot.key === key);
    const slot = candidates[index];
    if (!slot) return;
    const updated = thumbnail(source, next, String(index + 1), slot.name);
    slot.select.replaceWith(updated.select);
    clearSlots([slot]);
    candidates[index] = updated;
    const ordered = new Map<string, Candidate & { name: string }>();
    for (const [id, item] of suggested) {
      if (id === key) ordered.set(replacement, { ...candidate, box: next, adjusted: true });
      else ordered.set(id, item);
    }
    suggested = ordered;
    if (!slots.some(saved => saved.key === key)) review?.records.delete(key);
  }
  function change(next: Box, adjustCurrent = false): void {
    if (canvas.inert || grid.active || (next.size === box.size && next.x === box.x && next.y === box.y)) return;
    if (adjustCurrent) adjustCell(box, next);
    box = next;
    draw();
  }
  function resize(direction: number): void {
    if (!source) return;
    const step = Math.max(1, Math.round(box.size / 20));
    const size = Math.min(source.width, source.height, Math.max(16, box.size + direction * step));
    const shift = Math.floor(box.size / 2) - Math.floor(size / 2);
    change(boundCrop(box.x + shift, box.y + shift, size, source), true);
  }
  shrink.onclick = () => resize(-1);
  grow.onclick = () => resize(1);
  restore.onclick = () => { if (source) change(initialCrop(source)); };
  function clearPreview(): void {
    batch?.clear();
    source?.close();
    source = undefined;
    grid.reset();
    clearSlots(slots);
    suggested.clear();
    clearCandidates();
    if (review) { review.key = ""; review.records.clear(); }
    refreshSlots();
    start = dragOrigin = undefined;
    send.disabled = canvas.hidden = adjust.hidden = true;
    canvas.width = canvas.height = 0;
    if (preview) {
      preview.width = preview.height = 0;
      modes.hidden = true;
      dialog.querySelector(".icon-multiple")?.setAttribute("aria-expanded", "false");
      canvas.parentElement?.before(picker, status);
    }
    dialog.removeAttribute("data-image");
    dialog.removeAttribute("data-review");
  }
  function reading(value: boolean): void {
    if (value) picks?.clearTopics();
    canvas.inert = adjust.inert = saved.inert = choices.inert = bar.inert = value;
    modes.inert = grid.panel.inert = value;
    const results = (matches ?? dialog).querySelector<HTMLElement>(":scope > section");
    if (results) results.inert = value;
    send.disabled = value || grid.active || !source || box.size < 16;
  }
  async function load(file?: File, large = false): Promise<void> {
    if (!file || input.matches(":disabled")) return;
    batch?.clear();
    const current = ++generation;
    const previous = source;
    if (input.files?.[0] !== file) input.value = "";
    start = dragOrigin = undefined;
    reading(true);
    if (previous) {
      reset(true);
      refreshSlots();
      input.focus({ preventScroll: true });
    }
    status.textContent = t("正在读取图片…", "Reading image…");
    let failure = "无法读取图片，请选择有效的 PNG、JPEG 或 WebP。";
    let oversized = false;
    try {
      if (!input.accept.split(",").includes(file.type)) throw new Error();
      if (!large && file.size > 2 * 1024 * 1024) {
        oversized = true;
        failure = file.size > LARGE_SCREENSHOT_MAX_BYTES ? "无法读取超过 24 MiB 的图片。" : "图片超过 2 MiB，无法读取原图。缩图会保留原文件。";
        throw new Error();
      }
      const header = new Uint8Array(await file.slice(0, 12).arrayBuffer());
      if (current !== generation || !dialog.isConnected) return;
      if (!matchesImageHeader(file.type, header)) throw new Error();
      const image = large ? await decodeLargeScreenshot(file, () => current === generation && dialog.isConnected)
        : await createImageBitmap(file);
      if (current !== generation || !dialog.isConnected) { image.close(); return; }
      const { width, height } = image;
      const size = Math.min(width, height);
      if (size < 16 || Math.max(width, height) > 4096) {
        image.close();
        oversized = size >= 16;
        failure = oversized ? "图片长边超过 4096 像素。" : "图片短边至少需要 16 像素。";
        throw new Error();
      }
      clearPreview();
      source = image;
      box = initialCrop(source);
      canvas.width = width;
      canvas.height = height;
      if (workspace && preview && matches && headerTitle) {
        preview.width = preview.height = 224;
        dialog.dataset.image = width < height ? "portrait" : width === height ? "square" : "landscape";
        headerTitle.after(picker);
        modes.before(status);
        workspace.style.setProperty("--ratio", String(width / height));
        workspace.style.setProperty("--image-width", Math.max(224, width * 1.5) + "px");
        const scope = libraries();
        if (scope) scope.open = !previous && matches.offsetWidth < workspace.clientWidth;
        matches.scrollTop = 0;
      }
      canvas.hidden = false;
      reading(false);
      draw();
      fileAction.textContent = t("更换图片", "Replace image");
      focusCrop(canvas);
    } catch (error) {
      if (current !== generation || !dialog.isConnected) return;
      if (source !== previous) clearPreview();
      reading(false);
      if (source) refreshSlots();
      input.value = "";
      status.textContent = large ? largeScreenshotError(error) : t(failure, "Check file type, size and dimensions (16–4096 px).");
      if (source) status.append(t("已保留原图和选区。", " Your previous image and selection are still shown."));
      if (oversized && !large) {
        const action = largeScreenshotAction(file, () => {
          if (current === generation && dialog.isConnected) void load(file, true);
        });
        status.append(" ", action ?? "请先截取物品所在的区域。");
      }
      if (document.activeElement === document.body) input.focus({ preventScroll: true });
    }
  }
  input.onchange = () => void load(input.files?.[0]);
  dialog.onpaste = event => { if (event.clipboardData?.files.length) { event.preventDefault(); void load(event.clipboardData.files[0]); } };
  dialog.ondragover = event => event.preventDefault();
  dialog.ondrop = event => { event.preventDefault(); void load(event.dataTransfer?.files[0]); };
  let rect: DOMRect;
  const point = (event: PointerEvent): Point => {
    return { x: (event.clientX - rect.left) * canvas.width / rect.width,
      y: (event.clientY - rect.top) * canvas.height / rect.height };
  };
  canvas.onpointerdown = event => {
    if (!source || canvas.inert || start || event.button !== 0) return;
    batch?.cancel();
    rect = canvas.getBoundingClientRect();
    start = point(event);
    dragOrigin = box;
    dragged = false;
    canvas.setPointerCapture(event.pointerId);
  };
  canvas.onpointermove = event => {
    if (!start || !canvas.hasPointerCapture(event.pointerId)) return;
    if (grid.active) return grid.drag(start, point(event));
    const end = point(event);
    if (!dragged && Math.max(Math.abs(end.x - start.x) * rect.width / canvas.width,
      Math.abs(end.y - start.y) * rect.height / canvas.height) < 3) return;
    const candidate = squareCrop(start, end, canvas.width, canvas.height);
    if (candidate.size || dragged) { dragged = true; change(candidate); }
  };
  canvas.onpointerup = event => {
    if (!start || !canvas.hasPointerCapture(event.pointerId)) return;
    if (grid.active) grid.drag(start, point(event));
    else if (source && !dragged) {
      change(boundCrop(start.x - box.size / 2, start.y - box.size / 2, box.size, source), true);
    } else if (dragOrigin) {
      adjustCell(dragOrigin, box);
      refreshSlots();
    }
    start = undefined;
    dragOrigin = undefined;
  };
  canvas.onlostpointercapture = () => { start = dragOrigin = undefined; };
  canvas.onkeydown = event => {
    if (grid.active) return grid.keys(event);
    if (!source || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "+", "=", "-", "Home"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Home") return change(initialCrop(source));
    if (!event.key.startsWith("Arrow")) return resize(event.key === "-" ? -1 : 1);
    const step = Math.max(1, Math.round(box.size / 20));
    const x = box.x + (event.key === "ArrowLeft" ? -step : event.key === "ArrowRight" ? step : 0);
    const y = box.y + (event.key === "ArrowUp" ? -step : event.key === "ArrowDown" ? step : 0);
    change(boundCrop(x, y, box.size, source), true);
  };
  send.onclick = () => {
    if (!source || canvas.inert || grid.active || box.size < 16) return;
    batch?.cancel();
    status.textContent = "";
    if (canResume()) return selectCrop(box);
    try { submit(encodeSelection(source, box)); refreshSlots(); }
    catch { status.textContent = t("选区读取失败，请调整选区再试。", "Cannot read this crop. Adjust the selection and try again."); }
  };
  return () => {
    generation++;
    picks?.clearTopics();
    batch?.dispose();
    clearPreview();
    input.value = "";
  };
}

export interface IconSearchOptions {
  api: LookupApi & BatchApi & ScreenshotTopicsApi;
  library?: SavedLibrary;
  source?: EntryDetailResponse;
}

export function revealIconMatches(target: HTMLElement): void {
  const pane = target.closest<HTMLElement>(".icon-matches");
  const dialog = pane?.closest("dialog");
  const showing = target.matches(".icon-query, .multi-icon-progress");
  if (dialog && showing) {
    dialog.setAttribute("data-review", "");
    const multiple = dialog.querySelector<HTMLButtonElement>(".icon-multiple");
    if (multiple?.getAttribute("aria-expanded") === "true") multiple.click();
  }
  target.tabIndex = -1;
  target.focus({ preventScroll: true });
  if (dialog && pane && showing && pane.clientHeight) {
    dialog.scrollTop = 0;
    pane.scrollTop = target.offsetTop > pane.clientHeight * .5 ? target.offsetTop : 0;
    return;
  }
  target.scrollIntoView?.({ block: "start", behavior: "instant" });
}

export function imageFilterLabels(trigger: HTMLElement) {
  const form = trigger.closest("form");
  if (!form) return "";
  return [...new Set([...form.querySelectorAll<HTMLElement>(".selected-filters [data-image-filter]")]
    .map(chip => chip.dataset.imageFilter).filter(Boolean))].join(" · ");
}

export function iconSearchButton(
  search: ApiClient["iconSearch"], dataset: string, currentFilters: () => Record<string, unknown>, similar = false,
  pageSignal?: AbortSignal, options?: IconSearchOptions,
): HTMLButtonElement {
  const trigger = button(similar ? t("找相似图标", "Similar icons") : t("以图搜图", "Search by image"));
  trigger.classList.add("icon-trigger");
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  let closeCurrent: (() => void) | undefined;
  const source = similar ? options?.source : undefined;
  const unavailable = () => pageSignal?.aborted || (options?.api.datasetId && options.api.datasetId !== dataset)
    || (source && (typeof source.build_id !== "string" || !source.build_id.trim()
      || ("dataset_id" in source && source.dataset_id !== dataset)));
  trigger.onclick = () => {
    if (unavailable()) return;
    closeCurrent?.();
    const dialog = element("dialog", "icon-dialog");
    dialog.setAttribute("aria-label", trigger.textContent!);
    const close = button(t("关闭", "Close"));
    const header = element("header", "icon-lookup__header");
    const title = element("h2", undefined, trigger.textContent);
    header.append(title, close);
    dialog.append(header);
    trigger.setAttribute("aria-expanded", "true");
    const lookup = options ? createIconLookup({
      root: options.api, ids: [dataset], client: () => options.api, href: (_, id) => entryHash(id),
      known: source,
    }) : undefined;
    if (source?.entry && lookup) {
      const name = displayEntryNames(source.entry.name_zh ?? "", source.entry.name_en).primary;
      const check = confirmObject({ owner: dataset, build: source.build_id, id: source.entry.entity_id,
        type: source.entry.entity_type, name }, lookup.choose, true);
      title.textContent = name;
      if (check) dialog.append(check);
    }
    const progress = statusElement("p");
    const results = element("section");
    results.setAttribute("aria-live", "polite");
    let controller: AbortController | undefined;
    let readPixels: (() => string) | undefined;
    let scope: string | undefined;
    let original: VisualResponse | undefined;
    let selected: DisplayedIcon | undefined;
    const filter = createIconQuery(() => {
      lookup?.clear();
      results.replaceChildren();
      review?.restart(filter.value);
      void run(true);
    });
    filter.panel.setAttribute("role", "group");
    filter.panel.setAttribute("aria-label", t("图文检索", "Image search"));
    const review = similar ? undefined : new CropReview((result, pixels) => {
      const hit = result.hits.get(dataset);
      if (!hit) return;
      readPixels = pixels;
      original = hit.original;
      filter.reset(result.query);
      void run(false, hit);
    });
    const labels = !similar && imageFilterLabels(trigger);
    const inherit = element("input");
    inherit.type = "checkbox";
    inherit.checked = true;
    const request = () => inherit.checked ? currentFilters() : { query: "", scope: "all", types: [], offset: 0, limit: 30 };
    if (labels && review) {
      const row = element("label", "icon-filter-scope");
      row.append(inherit, element("span", "", t("沿用筛选", "Use filters") + " · " + labels));
      header.after(row);
      inherit.onchange = () => {
        clear();
        scope = undefined;
        lookup?.resetScope();
        review.clear();
      };
    }
    if (!similar && trigger.closest("form")?.querySelector("[data-player-stat]")) {
      dialog.append(element("small", "muted", "搜图不带入本机角色点数。"));
    }
    function clear(reading = false): void {
      controller?.abort();
      readPixels = undefined;
      original = undefined;
      filter.reset();
      dialog.removeAttribute("data-review");
      if (reading) lookup?.resetScope();
      else lookup?.clear();
      progress.replaceChildren();
      results.removeAttribute("aria-busy");
      if (!reading) results.replaceChildren();
    }
    async function run(refining = false, cached?: CropHit): Promise<void> {
      if (unavailable()) return dismiss();
      if (!dialog.isConnected || (!similar && !readPixels)) return;
      if (!refining && !cached && results.getAttribute("aria-busy") === "true") return;
      controller?.abort();
      if (review) lookup?.clear();
      const query = filter.value;
      if (refining && !query && !original) {
        results.removeAttribute("aria-busy");
        const confirm = button(t("重新搜图", "Search again"));
        confirm.onclick = () => void run();
        progress.replaceChildren(confirm);
        return;
      }
      filter.panel.hidden = false;
      if (progress.contains(document.activeElement)) filter.panel.querySelector("summary")?.focus();
      const active = controller = new AbortController();
      const current = () => !active.signal.aborted && dialog.isConnected;
      const discard = (error?: unknown) => {
        if (!current()) return true;
        if (unavailable() || (error instanceof ApiClientError && error.kind === "timeout" && error.code === "dataset_changed")) {
          dismiss();
        } else if (review && scope !== undefined && scope !== JSON.stringify(request())) {
          clear();
          lookup?.resetScope();
          review.clear();
        } else return false;
        return true;
      };
      progress.textContent = t("正在匹配图标…", "Matching icons…");
      results.setAttribute("aria-busy", "true");
      if (!similar && !refining) revealIconMatches(filter.panel);
      try {
        let payload = request();
        const currentScope = review && JSON.stringify(payload);
        if (review && scope !== currentScope) {
          if (scope !== undefined) lookup?.resetScope();
          scope = currentScope;
          results.replaceChildren();
          review.clear();
          original = undefined;
          if (cached || refining) { clear(); review.refresh(); return; }
        }
        if (source && payload.entity_id !== source.entry?.entity_id) throw new Error();
        if (source?.image?.alternatives?.length && options) {
          const item = verifiedSource(dataset, source);
          if (!item) throw new Error();
          selected ??= displayedIcon(trigger, options, item);
          if (!selected.current()) throw new Error();
          if (!selected.primary) {
            const book = (await options.api.datasets?.(active.signal))?.datasets.find(b => b.id === dataset && b.available);
            if (!book?.capabilities?.indexed_icon_sources?.includes(dataset)) throw new Error();
            await selected.verify(active.signal);
            if (!current()) return;
            if (!selected.current()) throw new Error();
            payload = { reference: selected.reference };
          }
        }
        if (readPixels || query || "query" in payload) {
          payload = { ...payload, query, offset: 0, limit: 12 };
          delete payload.name_only;
          delete payload.require_all_terms;
          if (readPixels && !cached && !(refining && !query && original)) payload.rgb = readPixels();
        }
        if (unavailable()) return dismiss();
        const response = cached?.data ?? (refining && !query && original ? original : await search<VisualResponse>(payload, active.signal));
        if (discard()) return;
        if (response.dataset_id !== dataset || !Array.isArray(response.cards)
          || typeof response.build_id !== "string" || !response.build_id.trim()
          || (source && response.build_id !== source.build_id) || (selected && !selected.current())) throw new Error();
        const matches = source ? withoutSource(response, source.entry.entity_id) : response;
        const next = element("div");
        renderVisualResults(next, matches, undefined, true, lookup?.choose);
        if (matches.cards.length && !next.querySelector(".visual-grid")) throw new Error();
        if (!matches.cards.length && query) {
          next.querySelector("h2")?.remove();
          next.querySelector("p")!.textContent = noIconQueryMatches();
        }
        if (!query) original = response;
        else if (original?.build_id !== response.build_id) original = undefined;
        if (lookup?.recovery && !next.querySelector('[data-match="strong"]')) {
          next.append(lookup.recovery);
        }
        progress.replaceChildren();
        results.replaceChildren(...next.childNodes);
        review?.remember(results, response, query, original);
      } catch (error) {
        if (discard(error)) return;
        const retry = button(t("重试", "Retry"));
        retry.onclick = () => { if (current()) void run(); };
        const message = selected && !selected.primary
          ? t("暂时无法核对此款式，可返回词条切换主图。", "Cannot verify this appearance. Try the primary icon.")
          : t("图标检索暂不可用，请稍后重试。", "Icon search is temporarily unavailable.");
        const retained = results.childElementCount
          ? t("已保留上次结果。", " Previous results are still shown.") : "";
        progress.replaceChildren(message + retained + " ", retry);
      } finally {
        if (current()) {
          results.setAttribute("aria-busy", "false");
          review?.refresh();
        }
      }
    }
    const disposeCrop = similar ? undefined : mountCropControls(dialog, rgb => {
      readPixels = () => rgb;
      void run();
    }, clear, review, {
      library: options?.library,
      topics: dataset === "eldenring" && options ? () => unavailable() ? undefined : options.api : undefined,
      current: owner => owner === dataset && !unavailable() && scope === JSON.stringify(request()),
    }, lookup, options && {
      api: options.api,
      targets: () => {
        const payload = request();
        return unavailable() || (scope !== undefined && scope !== JSON.stringify(payload))
          ? [] : [{ id: dataset, api: options.api, request: payload }];
      },
      scope: () => filter.value,
      prepare: () => { scope ??= JSON.stringify(request()); },
    }, title);
    const matches = dialog.querySelector<HTMLElement>(".icon-matches") ?? dialog;
    matches.append(filter.panel, progress, results);
    if (lookup) matches.append(lookup.panel);
    const dismiss = (): void => {
      if (closeCurrent !== dismiss) return;
      closeCurrent = undefined;
      unbind();
      clear();
      lookup?.dispose();
      disposeCrop?.();
      if (dialog.open && typeof dialog.close === "function") dialog.close();
      dialog.remove();
      trigger.setAttribute("aria-expanded", "false");
      if (!pageSignal?.aborted && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
    closeCurrent = dismiss;
    close.onclick = dismiss;
    const unbind = bindIconDialog(dialog, pageSignal, dismiss);
    (trigger.closest("form") ?? trigger).after(dialog);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    if (similar) void run();
  };
  return trigger;
}
