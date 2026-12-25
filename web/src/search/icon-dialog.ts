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

function button(label: string): HTMLButtonElement {
  const node = document.createElement("button");
  node.type = "button";
  node.className = "button button--secondary";
  node.textContent = label;
  return node;
}

function encodeSelection(source: ImageBitmap, box: Box): string {
  const scaled = document.createElement("canvas");
  scaled.width = scaled.height = 224;
  const ctx = scaled.getContext("2d")!;
  ctx.fillStyle = "#222222";
  ctx.fillRect(0, 0, 224, 224);
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, box.x, box.y, box.size, box.size, 0, 0, 224, 224);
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

function mountCropControls(dialog: HTMLDialogElement, submit: (rgb: string) => void, reset: () => void): () => void {
  const instructions = document.createElement("p");
  instructions.textContent = t(
    "选择、粘贴或拖入 PNG、JPEG 或 WebP（最多 2 MiB）。拖动框选单个图标，方向键移动，＋／－调整大小。确认后仅向当前服务发送 224 × 224 的选区像素。",
    "Choose, paste or drop a PNG, JPEG or WebP (2 MiB max). Drag to select one icon, move with arrow keys and resize with +/−. Only the 224 × 224 selection is sent to this service on confirmation.",
  );
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "image/png,image/jpeg,image/webp";
  input.setAttribute("aria-label", t("选择图标", "Select an icon"));
  const canvas = document.createElement("canvas");
  canvas.tabIndex = 0;
  canvas.hidden = true;
  canvas.setAttribute("aria-label", t("框选一个图标", "Crop one icon"));
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  const send = button(t("用选区搜图", "Search selection"));
  send.disabled = true;
  dialog.append(instructions, input, status, canvas, send);
  let source: ImageBitmap | undefined;
  let box: Box;
  let start: Point | undefined;
  let generation = 0;
  function draw(): void {
    if (!source) return;
    reset();
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#222222";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(source, 0, 0);
    ctx.strokeStyle = "#ffd67d";
    ctx.lineWidth = Math.max(2, canvas.width / 220);
    ctx.strokeRect(box.x, box.y, box.size, box.size);
    send.disabled = box.size < 16;
  }
  function clearPreview(): void {
    source?.close();
    source = undefined;
    start = undefined;
    send.disabled = canvas.hidden = true;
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
      box = { x: (width - size) / 2, y: (height - size) / 2, size };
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
  canvas.onpointerdown = event => { start = point(event); canvas.setPointerCapture(event.pointerId); };
  canvas.onpointermove = event => {
    if (!start) return;
    const candidate = squareCrop(start, point(event), canvas.width, canvas.height);
    if (candidate.size >= 16) { box = candidate; draw(); }
  };
  canvas.onlostpointercapture = () => { start = undefined; };
  canvas.onkeydown = event => {
    if (!source || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "+", "=", "-"].includes(event.key)) return;
    event.preventDefault();
    const step = Math.max(1, Math.round(box.size / 20));
    const x = box.x + (event.key === "ArrowLeft" ? -step : event.key === "ArrowRight" ? step : 0);
    const y = box.y + (event.key === "ArrowUp" ? -step : event.key === "ArrowDown" ? step : 0);
    const size = Math.max(16, box.size + (event.key === "-" ? -step : ["+", "="].includes(event.key) ? step : 0));
    box = squareCrop({ x, y }, { x: x + size, y: y + size }, source.width, source.height);
    draw();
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
