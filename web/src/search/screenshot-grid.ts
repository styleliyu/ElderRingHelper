import { button, element, statusElement } from "../dom";
import { t } from "../i18n";
import { detectCrops } from "./auto-crop";
import {
  gridBoxes, MAX_CROP_CANDIDATES, MAX_GRID_INSET, suggestGrid, type GridArea, type GridBox, type GridPlan,
} from "./crop-grid";

export { gridBoxes, type GridArea, type GridBox };

type Point = { x: number; y: number };

export function focusCrop(canvas: HTMLCanvasElement) {
  const dialog = canvas.closest("dialog");
  if (dialog) dialog.scrollTop = 0;
  canvas.focus({ preventScroll: true });
}

function bound(n: number, max: number) {
  return Math.max(0, Math.min(max, n));
}

export function gridArea(a: Point, b: Point, width: number, height: number): GridArea {
  const x = bound(Math.ceil(Math.min(a.x, b.x)), width);
  const y = bound(Math.ceil(Math.min(a.y, b.y)), height);
  const right = bound(Math.floor(Math.max(a.x, b.x)), width);
  const bottom = bound(Math.floor(Math.max(a.y, b.y)), height);
  return { x, y, width: Math.max(0, right - x), height: Math.max(0, bottom - y) };
}

function countField(text: string) {
  const label = element("label", "", text);
  const input = element("input");
  input.type = "number";
  input.inputMode = "numeric";
  input.min = "1";
  input.max = String(MAX_CROP_CANDIDATES);
  input.step = "1";
  input.value = "2";
  label.append(input);
  return { label, input };
}

export function createGridEditor(
  canvas: HTMLCanvasElement, source: () => ImageBitmap | undefined, mode: (editing: boolean) => void,
  commit: (area: GridArea, boxes: GridBox[], fullBoxes: GridBox[]) => string | undefined,
  candidates?: () => readonly GridBox[],
) {
  const title = t("按行列框选", "Crop a grid");
  const toggle = button(title, undefined, "button button--secondary icon-crop-grid-toggle");
  toggle.setAttribute("aria-expanded", "false");
  const panel = element("div", "icon-crop-grid");
  panel.hidden = true;
  const rows = countField(t("行", "Rows")), columns = countField(t("列", "Columns"));
  const margin = element("label", "icon-crop-inset", t("每边内缩", "Inset per side"));
  const inset = element("input");
  inset.type = "range";
  inset.min = "0";
  inset.max = String(MAX_GRID_INSET);
  inset.step = "1";
  inset.value = "0";
  const percent = element("span");
  percent.setAttribute("aria-hidden", "true");
  margin.append(inset, percent);
  const fit = button("", undefined, "button button--secondary");
  const whole = button(t("框住全图", "Use full image"), undefined, "button button--secondary");
  const apply = button(t("生成选框", "Make crops"), undefined, "button button--secondary");
  const message = statusElement("small");
  panel.append(rows.label, columns.label, margin, fit, whole, apply, message);
  let area: GridArea | undefined;
  let suggestion: ReturnType<typeof suggestGrid>;
  let lastApplied: GridPlan | undefined;

  function preview() {
    const image = source();
    if (!image || !area || canvas.inert) return;
    const { x, y, width, height } = area;
    const r = rows.input.valueAsNumber, c = columns.input.valueAsNumber;
    const boxes = gridBoxes(area, r, c, inset.valueAsNumber);
    percent.textContent = `${inset.value}%`;
    inset.setAttribute("aria-valuetext", percent.textContent);
    apply.disabled = !boxes.length;
    canvas.ariaInvalid = String(apply.disabled);
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#222222";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0);
    ctx.fillStyle = "rgba(0,0,0,0.6)";
    ctx.fillRect(0, 0, image.width, image.height);
    ctx.fillStyle = "#222222";
    for (const box of boxes) {
      ctx.fillRect(box.x, box.y, box.size, box.size);
      ctx.drawImage(image, box.x, box.y, box.size, box.size, box.x, box.y, box.size, box.size);
    }
    ctx.lineWidth = Math.max(1, image.width / 500);
    ctx.strokeStyle = "#ffffff";
    ctx.strokeRect(x, y, width, height);
    ctx.strokeStyle = "#ffd67d";
    for (const box of boxes) ctx.strokeRect(box.x, box.y, box.size, box.size);
    const max = MAX_CROP_CANDIDATES;
    const hint = boxes.length
      ? t(`框选整个网格。金框 ${boxes.length} 格，可能含空格。保留已调整和已选的框，确认搜图后才发送。`,
        `Drag around the grid. ${boxes.length} slots may include blanks. Edits and picks stay. Confirm to send.`)
      : !Number.isInteger(r) || !Number.isInteger(c) || r < 1 || c < 1 || r * c < 2 || r * c > max
        ? t(`行列须为正整数，共 2–${max} 格。`, `Use whole rows and columns for 2–${max} cells.`)
        : t("每格至少 16 × 16 像素。请减小内缩或扩大选区。", "Each crop needs 16 × 16 pixels. Reduce the inset or enlarge the area.");
    if (message.textContent !== hint) message.textContent = hint;
  }
  function close() {
    if (!area) return;
    area = undefined;
    suggestion = undefined;
    panel.hidden = true;
    toggle.textContent = title;
    toggle.setAttribute("aria-expanded", "false");
    mode(false);
  }
  function full() {
    area = { x: 0, y: 0, width: canvas.width, height: canvas.height };
    preview();
  }
  function showPlan(plan: GridPlan) {
    area = { ...plan.area };
    rows.input.value = String(plan.rows);
    columns.input.value = String(plan.columns);
    inset.value = String(plan.inset);
    preview();
  }
  fit.onclick = () => {
    if (suggestion && !canvas.inert) showPlan(suggestion);
  };
  whole.onclick = () => { if (area && !canvas.inert) full(); };
  toggle.onclick = () => {
    const image = source();
    if (!image || canvas.inert) return;
    if (area) return close();
    const boxes = candidates?.();
    try {
      suggestion = suggestGrid(boxes?.length ? boxes : detectCrops(image), image.width, image.height);
    } catch { suggestion = undefined; }
    fit.hidden = !suggestion;
    if (suggestion) {
      fit.textContent = t(`建议 ${suggestion.rows} 行 × ${suggestion.columns} 列`, `Suggested ${suggestion.rows} × ${suggestion.columns}`);
      fit.title = t(`按 ${suggestion.matched} 个候选的间距恢复预览`, `Restore the spacing from ${suggestion.matched} crops`);
    }
    panel.hidden = false;
    toggle.textContent = t("取消拆分", "Cancel grid");
    toggle.setAttribute("aria-expanded", "true");
    const plan = lastApplied ?? suggestion;
    if (plan) showPlan(plan);
    else {
      rows.input.value = columns.input.value = "2";
      inset.value = "0";
      full();
    }
    mode(true);
    focusCrop(canvas);
  };
  function split() {
    if (!area || !source() || canvas.inert || apply.disabled) return;
    const r = rows.input.valueAsNumber, c = columns.input.valueAsNumber;
    const boxes = gridBoxes(area, r, c, inset.valueAsNumber);
    if (!boxes.length) return preview();
    const error = commit(area, boxes, gridBoxes(area, r, c));
    if (error) { message.textContent = error; return; }
    lastApplied = { area, rows: r, columns: c, inset: inset.valueAsNumber };
    close();
    focusCrop(canvas);
  }
  function keys(event: KeyboardEvent) {
    if (!area || canvas.inert || event.isComposing) return;
    if (event.key === "Enter" && event.target instanceof HTMLButtonElement) return;
    if (event.key === "Escape" || event.key === "Enter") {
      event.preventDefault();
      event.stopPropagation();
      if (event.key === "Enter") split();
      else { close(); toggle.focus(); }
      return;
    }
    if (event.target !== canvas || !["Home", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Home") return full();
    const dx = Number(event.key === "ArrowRight") - Number(event.key === "ArrowLeft");
    const dy = Number(event.key === "ArrowDown") - Number(event.key === "ArrowUp");
    const step = event.ctrlKey ? 1 : Math.max(1, Math.round(Math.min(canvas.width, canvas.height) / 50));
    if (event.shiftKey) {
      area.width = bound(area.width + step * dx, canvas.width - area.x);
      area.height = bound(area.height + step * dy, canvas.height - area.y);
    } else {
      area.x = bound(area.x + step * dx, canvas.width - area.width);
      area.y = bound(area.y + step * dy, canvas.height - area.height);
    }
    preview();
  }
  apply.onclick = split;
  toggle.onkeydown = event => { if (event.key === "Escape") keys(event); };
  rows.input.oninput = columns.input.oninput = inset.oninput = preview;
  panel.onkeydown = keys;
  return {
    panel, toggle, keys, get active() { return !!area; },
    drag(start: Point, end: Point) {
      if (!area || canvas.inert) return;
      area = gridArea(start, end, canvas.width, canvas.height);
      preview();
    },
    reset() {
      lastApplied = undefined;
      close();
    },
  };
}
