import type { ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import { detectCrops } from "./auto-crop";
import { closeOnNavigation, confirmObject, createIconLookup, type LookupApi } from "./icon-lookup";
import { createIconQuery, noIconQueryMatches } from "./icon-query";
import { displayedIcon, verifiedSource, type DisplayedIcon } from "./multi-icon-source";
import { renderVisualResults, withoutSource, type VisualResponse } from "./visual";
import "./auto-crop.css";

type Box = { x: number; y: number; size: number };
type Point = { x: number; y: number };

export function squareCrop(start: Point, end: Point, width: number, height: number): Box {
  const size = Math.min(Math.max(Math.abs(end.x - start.x), Math.abs(end.y - start.y)), width, height);
  const x = Math.min(width - size, Math.max(0, end.x < start.x ? start.x - size : start.x));
  const y = Math.min(height - size, Math.max(0, end.y < start.y ? start.y - size : start.y));
  return { x, y, size };
}

function initialCrop({ width, height }: ImageBitmap): Box {
  const size = Math.min(width, height);
  return { x: (width - size) / 2, y: (height - size) / 2, size };
}

function boundCrop(x: number, y: number, size: number, source: ImageBitmap): Box {
  return {
    x: Math.min(source.width - size, Math.max(0, x)),
    y: Math.min(source.height - size, Math.max(0, y)),
    size,
  };
}

function button(label: string): HTMLButtonElement {
  const node = document.createElement("button");
  node.type = "button";
  node.className = "button button--secondary";
  node.textContent = label;
  return node;
}

export function encodeSelection(
  source: ImageBitmap | HTMLImageElement, box?: Box, scaled = document.createElement("canvas"),
): string {
  scaled.width = scaled.height = 224;
  const ctx = scaled.getContext("2d")!;
  ctx.fillStyle = "#222222";
  ctx.fillRect(0, 0, 224, 224);
  ctx.imageSmoothingQuality = "high";
  if (box) {
    ctx.drawImage(source, box.x, box.y, box.size, box.size, 0, 0, 224, 224);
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

export function mountCropControls(dialog: HTMLDialogElement, submit: (rgb: string) => void, reset: () => void): () => void {
  const instructions = document.createElement("p");
  instructions.textContent = t(
    "选择、粘贴或拖入 PNG、JPEG 或 WebP（最多 2 MiB）。拖动框选单个图标，点按或用方向键移动，＋／－调整大小。可临时保留四个选区，关窗即清除。确认后只发送当前选区，原图留在本机。",
    "Choose, paste or drop a PNG, JPEG or WebP (2 MiB max). Drag to select one icon, tap or use arrows to move, +/− to resize. Keep up to four crops until you close this dialog. Only the current crop is sent after confirmation. The original stays on this device.",
  );
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "image/png,image/jpeg,image/webp";
  input.setAttribute("aria-label", t("选择图标", "Select an icon"));
  const canvas = document.createElement("canvas");
  canvas.tabIndex = 0;
  canvas.hidden = true;
  canvas.setAttribute("aria-label", t("框选一个图标", "Crop one icon"));
  canvas.setAttribute("aria-keyshortcuts", "ArrowLeft ArrowRight ArrowUp ArrowDown - = Home");
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  const send = button(t("用选区搜图", "Search selection"));
  send.disabled = true;
  const adjust = document.createElement("div");
  adjust.className = "icon-crop-tools";
  adjust.setAttribute("role", "group");
  adjust.setAttribute("aria-label", t("调整选区", "Adjust selection"));
  adjust.hidden = true;
  const shrink = button("−"), grow = button("+"), restore = button(t("重置选区", "Reset crop"));
  shrink.title = t("缩小选区", "Shrink selection");
  grow.title = t("扩大选区", "Enlarge selection");
  shrink.setAttribute("aria-label", shrink.title);
  grow.setAttribute("aria-label", grow.title);
  const dimensions = document.createElement("output");
  dimensions.setAttribute("aria-label", t("选区尺寸", "Selection size"));
  const scanLabel = t("自动框选", "Find icon cells");
  const automatic = button(scanLabel);
  automatic.title = t("仅在本机查找方格，核对后再发送选区", "Find cells on this device. Check the crop before sending.");
  automatic.setAttribute("aria-expanded", "false");
  automatic.classList.add("icon-crop-detect");
  adjust.append(shrink, dimensions, grow, restore, automatic);
  const saved = document.createElement("div");
  saved.className = "icon-crop-saved";
  saved.setAttribute("role", "group");
  saved.setAttribute("aria-label", t("临时保留的选区", "Crops kept in this dialog"));
  saved.hidden = true;
  const keep = button(t("保留选区", "Keep crop"));
  const forget = button(t("清空选区", "Clear saved crops"));
  const slots: { box: Box; select: HTMLButtonElement; stamp: HTMLCanvasElement }[] = [];
  const candidates: typeof slots = [];
  const choices = document.createElement("div");
  choices.className = "icon-crop-saved icon-crop-auto";
  choices.setAttribute("role", "group");
  choices.setAttribute("aria-label", t("候选选区", "Suggested crops"));
  choices.hidden = true;
  const notice = document.createElement("small");
  notice.setAttribute("aria-live", "polite");
  const maxSlots = 4;
  saved.append(keep, forget);
  dialog.append(instructions, input, status, canvas, send, adjust, saved, notice, choices);
  let source: ImageBitmap | undefined;
  let box: Box;
  let start: Point | undefined;
  let dragged = false;
  let generation = 0;
  function refreshSlots() {
    saved.hidden = !source;
    forget.hidden = !slots.length;
    keep.textContent = t(`保留选区 ${slots.length}/${maxSlots}`, `Keep crop ${slots.length}/${maxSlots}`);
    keep.disabled = !source || slots.length === maxSlots;
    for (const slot of [...slots, ...candidates]) {
      const current = slot.box.x === box.x && slot.box.y === box.y && slot.box.size === box.size;
      slot.select.setAttribute("aria-pressed", String(current));
      if (current && slots.includes(slot)) keep.disabled = true;
    }
  }
  function clearSlots(list: typeof slots) {
    for (const slot of list.splice(0)) {
      slot.stamp.width = slot.stamp.height = 0;
      slot.select.remove();
    }
  }
  function thumbnail(image: ImageBitmap, position: Box, label: string) {
    const select = button(label);
    select.onclick = () => change(position);
    const stamp = document.createElement("canvas");
    stamp.width = stamp.height = 64;
    stamp.setAttribute("aria-hidden", "true");
    stamp.getContext("2d")?.drawImage(image, position.x, position.y, position.size, position.size, 0, 0, 64, 64);
    select.prepend(stamp);
    return { box: position, select, stamp };
  }
  forget.onclick = () => { clearSlots(slots); refreshSlots(); keep.focus(); };
  keep.onclick = () => {
    if (!source || keep.disabled) return;
    const n = slots.length + 1;
    const slot = thumbnail(source, { ...box }, t(`选区 ${n}`, `Crop ${n}`));
    slots.push(slot);
    saved.insertBefore(slot.select, forget);
    refreshSlots();
    canvas.focus({ preventScroll: true });
  };
  function clearCandidates() {
    clearSlots(candidates);
    choices.hidden = true;
    notice.textContent = "";
    automatic.textContent = scanLabel;
    automatic.setAttribute("aria-expanded", "false");
  }
  automatic.onclick = () => {
    if (!source) return;
    if (candidates.length) return clearCandidates();
    try {
      for (const position of detectCrops(source)) {
        const n = candidates.length + 1;
        const slot = thumbnail(source, position, String(n));
        slot.select.setAttribute("aria-label", t(`候选选区 ${n}`, `Suggested crop ${n}`));
        candidates.push(slot);
        choices.append(slot.select);
      }
      const count = candidates.length;
      if (count) {
        change(candidates[0]!.box);
        refreshSlots();
        choices.hidden = false;
        choices.scrollTop = 0;
        automatic.setAttribute("aria-expanded", "true");
        automatic.textContent = t("收起候选", "Hide crops");
        notice.textContent = t(`${count} 个候选，点选或拖动修正，再确认搜图。`,
          `${count} suggested. Choose a crop or drag to adjust before searching.`);
        return;
      }
    } catch { clearCandidates(); }
    notice.textContent = t("未找到清晰的图标格，请拖动框选。", "No clear icon cells. Drag to select an icon.");
  };
  function draw(): void {
    if (!source) return;
    reset();
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#222222";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(source, 0, 0);
    ctx.fillStyle = "rgba(0,0,0,0.6)";
    ctx.fillRect(0, 0, canvas.width, box.y);
    ctx.fillRect(0, box.y + box.size, canvas.width, canvas.height - box.y - box.size);
    ctx.fillRect(0, box.y, box.x, box.size);
    ctx.fillRect(box.x + box.size, box.y, canvas.width - box.x - box.size, box.size);
    ctx.strokeStyle = "#ffd67d";
    ctx.lineWidth = Math.max(2, canvas.width / 220);
    ctx.strokeRect(box.x, box.y, box.size, box.size);
    send.disabled = box.size < 16;
    adjust.hidden = false;
    const full = initialCrop(source);
    const length = Math.round(box.size);
    dimensions.value = `${length} × ${length}`;
    shrink.disabled = box.size <= 16;
    grow.disabled = box.size >= full.size;
    restore.disabled = box.size === full.size && box.x === full.x && box.y === full.y;
    refreshSlots();
  }
  function change(next: Box): void {
    if (next.size === box.size && next.x === box.x && next.y === box.y) return;
    box = next;
    draw();
  }
  function resize(direction: number): void {
    if (!source) return;
    const step = Math.max(1, Math.round(box.size / 20));
    const size = Math.min(source.width, source.height, Math.max(16, box.size + direction * step));
    const shift = (box.size - size) / 2;
    change(boundCrop(box.x + shift, box.y + shift, size, source));
  }
  shrink.onclick = () => resize(-1);
  grow.onclick = () => resize(1);
  restore.onclick = () => { if (source) change(initialCrop(source)); };
  function clearPreview(): void {
    source?.close();
    source = undefined;
    clearSlots(slots);
    clearCandidates();
    refreshSlots();
    start = undefined;
    send.disabled = canvas.hidden = adjust.hidden = true;
    canvas.width = canvas.height = 0;
  }
  async function load(file?: File): Promise<void> {
    if (!file) return;
    const current = ++generation;
    const previous = source;
    status.textContent = "";
    try {
      if (!input.accept.split(",").includes(file.type) || file.size > 2 * 1024 * 1024) throw new Error();
      const header = new Uint8Array(await file.slice(0, 12).arrayBuffer());
      if (current !== generation || !dialog.isConnected) return;
      if (!matchesImageHeader(file.type, header)) throw new Error();
      const image = await createImageBitmap(file);
      if (current !== generation || !dialog.isConnected) { image.close(); return; }
      const { width, height } = image;
      const size = Math.min(width, height);
      if (size < 16 || Math.max(width, height) > 4096) { image.close(); throw new Error(); }
      clearPreview();
      source = image;
      box = initialCrop(source);
      canvas.width = width;
      canvas.height = height;
      canvas.hidden = false;
      draw();
      canvas.focus();
    } catch {
      if (current !== generation || !dialog.isConnected) return;
      if (source !== previous) clearPreview();
      input.value = "";
      status.textContent = t("无法读取图片，请检查格式、大小和尺寸（16–4096 像素）。", "Check file type, size and dimensions (16–4096 px).");
      if (source) status.append(t("已保留原图和选区。", " Your previous image and selection are still shown."));
    }
  }
  input.onchange = () => void load(input.files?.[0]);
  dialog.onpaste = event => { if (event.clipboardData?.files.length) { event.preventDefault(); void load(event.clipboardData.files[0]); } };
  dialog.ondragover = event => event.preventDefault();
  dialog.ondrop = event => { event.preventDefault(); void load(event.dataTransfer?.files[0]); };
  const point = (event: PointerEvent): Point => {
    const rect = canvas.getBoundingClientRect();
    return { x: (event.clientX - rect.left) * canvas.width / rect.width, y: (event.clientY - rect.top) * canvas.height / rect.height };
  };
  canvas.onpointerdown = event => {
    if (!source || start || event.button !== 0) return;
    start = point(event);
    dragged = false;
    canvas.setPointerCapture(event.pointerId);
  };
  canvas.onpointermove = event => {
    if (!start || !canvas.hasPointerCapture(event.pointerId)) return;
    const candidate = squareCrop(start, point(event), canvas.width, canvas.height);
    if (candidate.size >= 16) { dragged = true; change(candidate); }
  };
  canvas.onpointerup = event => {
    if (!start || !canvas.hasPointerCapture(event.pointerId)) return;
    if (source && !dragged) {
      change(boundCrop(start.x - box.size / 2, start.y - box.size / 2, box.size, source));
    }
    start = undefined;
  };
  canvas.onlostpointercapture = () => { start = undefined; };
  canvas.onkeydown = event => {
    if (!source || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "+", "=", "-", "Home"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Home") return change(initialCrop(source));
    if (!event.key.startsWith("Arrow")) return resize(event.key === "-" ? -1 : 1);
    const step = Math.max(1, Math.round(box.size / 20));
    const x = box.x + (event.key === "ArrowLeft" ? -step : event.key === "ArrowRight" ? step : 0);
    const y = box.y + (event.key === "ArrowUp" ? -step : event.key === "ArrowDown" ? step : 0);
    change(boundCrop(x, y, box.size, source));
  };
  send.onclick = () => {
    if (!source) return;
    status.textContent = "";
    try { submit(encodeSelection(source, box)); }
    catch { status.textContent = t("选区读取失败，请调整选区再试。", "Cannot read this crop. Adjust the selection and try again."); }
  };
  return () => {
    generation++;
    clearPreview();
    input.value = "";
  };
}

export interface IconSearchOptions {
  api: LookupApi;
  source?: EntryDetailResponse;
}

export function iconSearchButton(
  search: ApiClient["iconSearch"], dataset: string, request: () => Record<string, unknown>, similar = false,
  pageSignal?: AbortSignal, options?: IconSearchOptions,
): HTMLButtonElement {
  const trigger = button(similar ? t("找相似图标", "Similar icons") : t("以图搜图", "Search by image"));
  trigger.classList.add("icon-trigger");
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  let closeCurrent: (() => void) | undefined;
  trigger.onclick = () => {
    if (pageSignal?.aborted || (options?.api.datasetId && options.api.datasetId !== dataset)) return;
    closeCurrent?.();
    const dialog = document.createElement("dialog");
    dialog.className = "icon-dialog";
    dialog.setAttribute("aria-label", trigger.textContent!);
    const close = button(t("关闭", "Close"));
    dialog.append(close);
    trigger.setAttribute("aria-expanded", "true");
    const lookup = options ? createIconLookup({
      root: options.api, ids: [dataset], client: () => options.api, href: (_, id) => entryHash(id),
      known: similar ? options.source : undefined,
    }) : undefined;
    const source = similar ? options?.source : undefined;
    if (source?.entry && lookup) {
      const name = displayEntryNames(source.entry.name_zh ?? "", source.entry.name_en).primary;
      const check = confirmObject({ owner: dataset, build: source.build_id, id: source.entry.entity_id,
        type: source.entry.entity_type, name }, lookup.choose, true);
      const current = document.createElement("h2");
      current.textContent = name;
      dialog.append(current);
      if (check) dialog.append(check);
    }
    const progress = document.createElement("p");
    progress.setAttribute("role", "status");
    const results = document.createElement("section");
    results.setAttribute("aria-live", "polite");
    let controller: AbortController | undefined;
    let pixels: string | undefined;
    let original: VisualResponse | undefined;
    let selected: DisplayedIcon | undefined;
    const filter = createIconQuery(() => {
      lookup?.clear();
      results.replaceChildren();
      void run(true);
    });
    function clear(): void {
      controller?.abort();
      pixels = undefined;
      original = undefined;
      filter.reset();
      lookup?.clear();
      progress.replaceChildren();
      results.removeAttribute("aria-busy");
      results.replaceChildren();
    }
    async function run(refining = false): Promise<void> {
      if (!dialog.isConnected || pageSignal?.aborted || (!similar && !pixels)) return;
      controller?.abort();
      const query = filter.value;
      filter.panel.hidden = false;
      const active = controller = new AbortController();
      const current = () => !active.signal.aborted && dialog.isConnected;
      progress.textContent = t("正在匹配图标…", "Matching icons…");
      results.setAttribute("aria-busy", "true");
      try {
        let payload = request();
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
            if (!current() || !selected.current()) return;
            payload = { reference: selected.reference };
          }
        }
        if (pixels || query || "query" in payload) {
          payload = { ...payload, query, offset: 0, limit: 12 };
          delete payload.name_only;
          delete payload.require_all_terms;
          if (pixels) payload.rgb = pixels;
        }
        const response = refining && !query && original ? original : await search<VisualResponse>(payload, active.signal);
        if (!current()) return;
        if (response.dataset_id !== dataset || !Array.isArray(response.cards)
          || (response.cards.length && (typeof response.build_id !== "string" || !response.build_id.trim()))
          || (source && response.build_id !== source.build_id) || (selected && !selected.current())) throw new Error();
        const matches = source ? withoutSource(response, source.entry.entity_id) : response;
        const next = document.createElement("div");
        renderVisualResults(next, matches, undefined, true, lookup?.choose);
        if (matches.cards.length && !next.querySelector(".visual-grid")) throw new Error();
        if (!matches.cards.length && query) {
          next.querySelector("h2")?.remove();
          next.querySelector("p")!.textContent = noIconQueryMatches();
        }
        if (!query) original = response;
        else if (original?.build_id !== response.build_id) original = undefined;
        if (lookup?.recovery && !next.querySelector('[data-match="strong"]')) {
          next.querySelector("p")?.after(lookup.recovery);
        }
        progress.replaceChildren();
        results.replaceChildren(...next.childNodes);
      } catch {
        if (!current()) return;
        const retry = button(t("重试", "Retry"));
        retry.onclick = () => { if (current()) void run(); };
        const error = selected && !selected.primary
          ? t("暂时无法核对此款式，可返回词条切换主图。", "Cannot verify this appearance. Try the primary icon.")
          : t("图标检索暂不可用，请稍后重试。", "Icon search is temporarily unavailable.");
        const retained = results.childElementCount
          ? t("已保留上次结果。", " Previous results are still shown.") : "";
        progress.replaceChildren(error + retained + " ", retry);
      } finally {
        if (current()) results.setAttribute("aria-busy", "false");
      }
    }
    const disposeCrop = similar ? undefined : mountCropControls(dialog, rgb => {
      pixels = rgb;
      void run();
    }, clear);
    if (lookup) dialog.append(lookup.panel);
    dialog.append(filter.panel, progress, results);
    const dismiss = (): void => {
      if (closeCurrent !== dismiss) return;
      closeCurrent = undefined;
      pageSignal?.removeEventListener("abort", dismiss);
      window.removeEventListener("pagehide", dismiss);
      dialog.removeEventListener("close", dismiss);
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
    pageSignal?.addEventListener("abort", dismiss, { once: true });
    window.addEventListener("pagehide", dismiss, { once: true });
    dialog.addEventListener("close", dismiss, { once: true });
    dialog.addEventListener("cancel", event => { event.preventDefault(); dismiss(); });
    closeOnNavigation(dialog, dismiss);
    (trigger.closest("form") ?? trigger).after(dialog);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    if (similar) void run();
  };
  return trigger;
}
