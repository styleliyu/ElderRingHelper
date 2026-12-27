import type { EntryIdentity } from "../api/types";
import { isEn, t } from "../i18n";
import "./location-reference.css";

interface MapReference {
  uri: string;
  alt: string;
  caption: string;
  kind: "landmark" | "pickup" | "reference";
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, className: string, text?: string): HTMLElementTagNameMap[K] {
  const result = document.createElement(tag);
  result.className = className;
  if (text) result.textContent = text;
  return result;
}

function readReference(row: Record<string, unknown>, entry: EntryIdentity): MapReference | null {
  const uri = typeof row.data_uri === "string" ? row.data_uri.trim() : "";
  if (uri.length > 2_000_000 || !/^data:image\/(?:png|webp);base64,[A-Za-z0-9+/=]+$/.test(uri)) return null;
  let alt = typeof row.alt === "string" ? row.alt.trim() : "";
  let caption = typeof row.caption === "string" ? row.caption.trim() : "";
  // Images have no position IDs. A nearby position in the section cannot identify the crop's center.
  const description = `${alt} ${caption}`;
  const landmark = caption === "大地图地标" || /红圈(?:为|标示)大地图地标|red circle marks (?:a |the )?landmark/i.test(description);
  const pickup = /红圈标示(?:已核对的原版)?物品位置|red circle marks (?:a |the )?(?:base[- ]game )?pickup/i.test(description);
  const kind = landmark === pickup ? "reference" : landmark ? "landmark" : "pickup";
  if (isEn()) {
    const name = (label: string) => label === entry.name_zh && entry.name_en ? entry.name_en : label;
    const template = /^(.+)附近的原版游戏地图，红圈标示(大地图地标|物品位置)$/.exec(alt);
    if (template) {
      const marked = template[2] === "大地图地标" ? "a landmark" : "the item location";
      alt = `Base game map near ${name(template[1]!)}. The red circle marks ${marked}.`;
    }
    caption = caption
      .replace(/^(.+?) · 原版游戏地图。/, (_, label: string) => `${name(label)} · Base game map. `)
      .replace("红圈为大地图地标；具体入口路线需结合地形。", "The red circle marks a landmark. Check the terrain for the entrance.")
      .replace("红圈标示已核对的原版物品位置；动态条件参见获取方式。", "The red circle marks a verified base game pickup. See Acquisition for conditions.")
      .replace("红圈标示已核对的原版物品位置；触发条件未确认。", "The red circle marks a verified base game pickup. Trigger conditions are unconfirmed.");
    if (caption === "大地图地标") caption = "World map landmark";
  }
  const fallback = t("地图参考", "Map reference");
  return { uri, kind, alt: alt || caption || fallback, caption: caption || alt || fallback };
}

function referenceLabel(kind: MapReference["kind"]): string {
  if (kind === "landmark") return t("地标参考", "Landmark");
  if (kind === "pickup") return t("拾取参考", "Pickup");
  return t("地图参考", "Map reference");
}

function picture(host: HTMLElement, reference: MapReference): HTMLImageElement {
  const image = document.createElement("img");
  image.alt = reference.alt;
  image.draggable = false;
  host.replaceChildren(image);
  if (reference.kind !== "reference") {
    const pin = node("span", "location-map__pin");
    pin.setAttribute("aria-hidden", "true");
    host.append(pin);
  }
  return image;
}

const unavailable = () => t("地图暂时无法显示", "Map unavailable");
const orientation = () => t("图幅仅供辨认方位，无法据此确定楼层或到达路线。", "Use the map for orientation. It does not establish a floor or a route.");

export function appendLocationReferences(shell: HTMLElement, rows: Record<string, unknown>[], entry: EntryIdentity): void {
  const references = rows.map(row => readReference(row, entry)).filter((row): row is MapReference => row !== null);
  if (!references.length) return;
  shell.append(node("p", "muted location-map__scope", orientation()));
  references.forEach((reference, index) => {
    const figure = node("figure", "location-map");
    const button = node("button", "location-map__frame");
    button.type = "button";
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-label", t(`查看大图，${reference.alt}`, `Enlarge map, ${reference.alt}`));
    const image = picture(button, reference);
    image.loading = "lazy";
    image.onerror = () => {
      button.disabled = true;
      button.setAttribute("aria-label", unavailable());
      button.replaceChildren(node("span", "location-map__error", unavailable()));
    };
    image.src = reference.uri;
    button.append(node("span", "location-map__enlarge", t("查看大图", "Enlarge")));
    button.onclick = () => openReference(shell, button, references, index);
    const caption = node("figcaption", "muted");
    if (reference.kind !== "reference") {
      caption.append(node("strong", "location-map__kind", referenceLabel(reference.kind)), " ");
    }
    caption.append(reference.caption);
    figure.append(button, caption);
    shell.append(figure);
  });
}

interface Point { x: number; y: number }
const center = { x: 0, y: 0 };

function viewer(viewport: HTMLElement, plane: HTMLElement, ratio: HTMLElement, controls: HTMLButtonElement[]) {
  let width = 0;
  let height = 0;
  let scale = 1;
  let offset = center;
  let fitted = true;
  const pointers = new Map<number, Point>();
  const fit = () => Math.min(1, (viewport.clientWidth || width) / width, (viewport.clientHeight || height) / height);
  const limit = (value: number, size: number, available: number) => {
    const edge = Math.max(0, (size * scale - available) / 2);
    return Math.max(-edge, Math.min(edge, value));
  };
  const paint = () => {
    if (!width || !height) return;
    if (fitted) scale = fit();
    offset = { x: limit(offset.x, width, viewport.clientWidth), y: limit(offset.y, height, viewport.clientHeight) };
    plane.style.width = `${width * scale}px`;
    plane.style.height = `${height * scale}px`;
    plane.style.transform = `translate(-50%, -50%) translate(${offset.x}px, ${offset.y}px)`;
    const label = `${Math.round(scale * 100)}%`;
    if (ratio.textContent !== label) ratio.textContent = label;
    viewport.classList.toggle("can-pan", scale > fit());
  };
  const zoom = (requested: number, from = center, to = from) => {
    if (!width) return;
    fitted = false;
    const next = Math.max(Math.min(0.25, fit()), Math.min(6, requested));
    offset = { x: to.x + (offset.x - from.x) * next / scale, y: to.y + (offset.y - from.y) * next / scale };
    scale = next;
    paint();
  };
  const reset = (original = false) => {
    fitted = !original;
    scale = 1;
    offset = center;
    paint();
  };
  const relative = (event: MouseEvent): Point => {
    const box = viewport.getBoundingClientRect();
    return { x: event.clientX - box.left - box.width / 2, y: event.clientY - box.top - box.height / 2 };
  };
  const gesture = () => {
    const [a, b] = pointers.values();
    if (!a || !b) return { point: a ?? center, distance: 0 };
    return { point: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, distance: Math.hypot(a.x - b.x, a.y - b.y) };
  };
  viewport.onpointerdown = event => {
    if (!width || event.button !== 0 || pointers.size >= 2) return;
    viewport.focus({ preventScroll: true });
    viewport.setPointerCapture?.(event.pointerId);
    pointers.set(event.pointerId, relative(event));
  };
  viewport.onpointermove = event => {
    if (!pointers.has(event.pointerId)) return;
    const before = gesture();
    pointers.set(event.pointerId, relative(event));
    const after = gesture();
    zoom(before.distance ? scale * after.distance / before.distance : scale, before.point, after.point);
  };
  const release = (event: PointerEvent) => { pointers.delete(event.pointerId); };
  viewport.onpointerup = viewport.onpointercancel = viewport.onlostpointercapture = release;
  // A fast drag can otherwise consume the next tap as a stop-scroll gesture in Chromium.
  viewport.addEventListener("touchmove", event => {
    if (width && event.cancelable) event.preventDefault();
  }, { passive: false });
  viewport.onwheel = event => {
    if (!width || !event.deltaY || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    zoom(scale * (event.deltaY < 0 ? 1.2 : 1 / 1.2), relative(event));
  };
  viewport.ondblclick = event => {
    if (scale > fit()) reset();
    else zoom(Math.max(1, scale * 2), relative(event));
  };
  const load = (image?: HTMLImageElement) => {
    pointers.clear();
    width = image?.naturalWidth ?? 0;
    height = image?.naturalHeight ?? 0;
    if (!width && controls.some(control => control === document.activeElement)) viewport.focus({ preventScroll: true });
    for (const control of controls) control.disabled = !width;
    plane.hidden = !width;
    ratio.textContent = "—";
    reset();
  };
  return {
    load, paint, reset,
    step: (factor: number) => zoom(scale * factor),
    pan: (x: number, y: number) => zoom(scale, center, { x, y }),
  };
}

function openReference(shell: HTMLElement, trigger: HTMLButtonElement, references: MapReference[], start: number) {
  const dialog = node("dialog", "location-reference");
  dialog.setAttribute("aria-label", t("查看地图", "Map viewer"));
  const action = (name: string, label: string, short = label) => {
    const button = node("button", "button button--quiet", short);
    button.type = "button";
    button.dataset.action = name;
    button.setAttribute("aria-label", label);
    button.title = label;
    return button;
  };
  const header = node("div", "location-reference__header");
  const heading = node("strong", "location-reference__title");
  const previous = action("previous", t("上一张", "Previous map"), "‹");
  const next = action("next", t("下一张", "Next map"), "›");
  const count = node("span", "location-reference__count");
  count.setAttribute("role", "status");
  const close = action("close", t("关闭", "Close"));
  header.append(heading);
  if (references.length > 1) header.append(previous, count, next);
  header.append(close);

  const viewport = node("div", "location-reference__viewport");
  viewport.tabIndex = 0;
  viewport.setAttribute("role", "group");
  viewport.setAttribute("aria-label", t("拖动或使用方向键平移，按加减键缩放", "Drag or use arrow keys to pan. Use plus or minus to zoom."));
  const plane = node("div", "location-reference__plane");
  const message = node("span", "location-reference__message");
  message.setAttribute("role", "status");
  viewport.append(plane, message);
  const tools = node("div", "location-reference__tools");
  const minus = action("zoom-out", t("缩小", "Zoom out"), "−");
  const plus = action("zoom-in", t("放大", "Zoom in"), "+");
  const ratio = node("output", "location-reference__ratio");
  ratio.setAttribute("aria-label", t("缩放比例", "Zoom level"));
  const original = action("original", t("原尺寸", "Actual size"));
  const reset = action("reset", t("复位", "Reset"));
  tools.append(minus, ratio, plus, original, reset);
  const hint = t("拖动或方向键平移 · 滚轮缩放", "Drag or use arrow keys to pan · Scroll to zoom")
    + (references.length > 1 ? t(" · 翻页键切换", " · PgUp/PgDn to switch") : "");
  tools.append(node("span", "location-reference__hint muted", hint));
  const view = viewer(viewport, plane, ratio, [minus, plus, original, reset]);
  minus.onclick = () => view.step(0.8);
  plus.onclick = () => view.step(1.25);
  original.onclick = () => view.reset(true);
  reset.onclick = () => view.reset();

  const notes = node("div", "location-reference__notes");
  const caption = node("p", "location-reference__caption");
  caption.setAttribute("aria-live", "polite");
  notes.append(caption, node("p", "muted", orientation()));
  const coverage = shell.querySelector(".geography-coverage")?.textContent;
  if (coverage) notes.append(node("p", "muted", coverage));
  dialog.append(header, viewport, tools, notes);
  let index = start;
  const select = (change: number) => {
    index = (index + change + references.length) % references.length;
    const reference = references[index]!;
    view.load();
    heading.textContent = referenceLabel(reference.kind);
    count.textContent = `${index + 1} / ${references.length}`;
    caption.textContent = reference.caption;
    message.textContent = t("正在载入地图…", "Loading map…");
    const image = picture(plane, reference);
    image.onload = () => {
      if (!plane.contains(image)) return;
      view.load(image);
      message.textContent = "";
    };
    image.onerror = () => {
      if (plane.contains(image)) message.textContent = unavailable();
    };
    image.src = reference.uri;
  };
  previous.onclick = () => select(-1);
  next.onclick = () => select(1);
  const observer = typeof ResizeObserver === "undefined" ? undefined : new ResizeObserver(() => {
    if (dialog.isConnected) view.paint();
    else observer?.disconnect();
  });
  const finish = () => {
    observer?.disconnect();
    dialog.open = false;
    dialog.remove();
    if (trigger.isConnected) trigger.focus({ preventScroll: true });
  };
  const dismiss = () => {
    if (typeof dialog.close === "function") dialog.close();
    else finish();
  };
  close.onclick = dismiss;
  dialog.onclose = finish;
  dialog.oncancel = event => {
    event.preventDefault();
    dismiss();
  };
  dialog.onclick = event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) dismiss();
  };
  dialog.onkeydown = event => {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    switch (event.key) {
      case "Escape": dismiss(); break;
      case "+":
      case "=": view.step(1.25); break;
      case "-": view.step(0.8); break;
      case "0": view.reset(); break;
      case "1": view.reset(true); break;
      case "ArrowLeft": view.pan(48, 0); break;
      case "ArrowRight": view.pan(-48, 0); break;
      case "ArrowUp": view.pan(0, 48); break;
      case "ArrowDown": view.pan(0, -48); break;
      case "PageUp":
      case "PageDown":
        if (references.length === 1) return;
        select(event.key === "PageUp" ? -1 : 1);
        break;
      default: return;
    }
    event.preventDefault();
    event.stopPropagation();
  };
  shell.append(dialog);
  if (typeof dialog.showModal === "function") dialog.showModal();
  else dialog.open = true;
  observer?.observe(viewport);
  select(0);
  close.focus({ preventScroll: true });
}
