import type { ApiClient } from "../api/client";
import { t } from "../i18n";
import { renderVisualResults, type VisualResponse } from "./visual";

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
    "选择、粘贴或拖入 PNG、JPEG 或 WebP（最多 2 MiB）。拖动框选单个图标，点按或用方向键移动，＋／－调整大小。确认后只发送选中的部分，原图留在本机。",
    "Choose, paste or drop a PNG, JPEG or WebP (2 MiB max). Drag to select one icon, tap or use arrows to move, +/− to resize. Only the crop is sent after you confirm. The original stays on this device.",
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
  adjust.append(shrink, dimensions, grow, restore);
  dialog.append(instructions, input, status, canvas, send, adjust);
  let source: ImageBitmap | undefined;
  let box: Box;
  let start: Point | undefined;
  let dragged = false;
  let generation = 0;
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
    start = undefined;
    send.disabled = canvas.hidden = adjust.hidden = true;
    canvas.width = canvas.height = 0;
  }
  async function load(file?: File): Promise<void> {
    if (!file) return;
    const current = ++generation;
    reset();
    clearPreview();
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
      source = image;
      if (size < 16 || Math.max(width, height) > 4096) throw new Error();
      box = initialCrop(source);
      canvas.width = width;
      canvas.height = height;
      canvas.hidden = false;
      draw();
      canvas.focus();
    } catch {
      if (current !== generation || !dialog.isConnected) return;
      clearPreview();
      input.value = "";
      status.textContent = t("无法读取图片，请检查格式、大小和尺寸（16–4096 像素）。", "Check file type, size and dimensions (16–4096 px).");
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
  send.onclick = () => { if (source) submit(encodeSelection(source, box)); };
  return () => {
    generation++;
    clearPreview();
    input.value = "";
  };
}

export function iconSearchButton(
  search: ApiClient["iconSearch"], dataset: string, request: () => Record<string, unknown>, similar = false,
  pageSignal?: AbortSignal,
): HTMLButtonElement {
  const trigger = button(similar ? t("找相似图标", "Similar icons") : t("以图搜图", "Search by image"));
  trigger.classList.add("icon-trigger");
  trigger.setAttribute("aria-haspopup", "dialog");
  let closeCurrent: (() => void) | undefined;
  trigger.onclick = () => {
    if (pageSignal?.aborted) return;
    closeCurrent?.();
    const dialog = document.createElement("dialog");
    dialog.className = "icon-dialog";
    dialog.setAttribute("aria-label", trigger.textContent!);
    const close = button(t("关闭", "Close"));
    dialog.append(close);
    const results = document.createElement("section");
    results.setAttribute("aria-live", "polite");
    let controller: AbortController | undefined;
    function clear(): void {
      controller?.abort();
      results.replaceChildren();
    }
    async function run(rgb?: string): Promise<void> {
      clear();
      const active = controller = new AbortController();
      results.textContent = t("正在匹配图标…", "Matching icons…");
      try {
        const response = await search<VisualResponse>({ ...request(), rgb }, active.signal);
        if (active.signal.aborted || !dialog.isConnected) return;
        if (response.dataset_id !== dataset) throw new Error();
        renderVisualResults(results, response, undefined, true);
      } catch {
        if (!active.signal.aborted) results.textContent = t("图标检索暂不可用，请稍后重试。", "Icon search is temporarily unavailable.");
      }
    }
    const disposeCrop = similar ? undefined : mountCropControls(dialog, rgb => void run(rgb), clear);
    dialog.append(results);
    const dismiss = (): void => {
      if (closeCurrent !== dismiss) return;
      closeCurrent = undefined;
      pageSignal?.removeEventListener("abort", dismiss);
      window.removeEventListener("pagehide", dismiss);
      dialog.removeEventListener("close", dismiss);
      clear();
      disposeCrop?.();
      if (dialog.open && typeof dialog.close === "function") dialog.close();
      dialog.remove();
    };
    closeCurrent = dismiss;
    close.onclick = dismiss;
    pageSignal?.addEventListener("abort", dismiss, { once: true });
    window.addEventListener("pagehide", dismiss, { once: true });
    dialog.addEventListener("close", dismiss, { once: true });
    results.onclick = event => { if ((event.target as Element).closest("a")) dismiss(); };
    trigger.after(dialog);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    if (similar) void run();
  };
  return trigger;
}
