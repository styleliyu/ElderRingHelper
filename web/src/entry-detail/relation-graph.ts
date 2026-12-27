import { t } from "../i18n";
import { assertion, button, direction, element, personName } from "./relation-cards";
import { relationName, type CharacterRelations } from "./relation-data";

export interface GraphSelection {
  kind: "node" | "edge";
  id: string;
}

export interface RelationGraphController {
  select(selection: GraphSelection): void;
  destroy(): void;
}

type Point = { x: number; y: number };
type Box = Point & { w: number; h: number };
const origin = { x: 0, y: 0 };
const clamp = (value: number, bound: number) => Math.max(-bound, Math.min(bound, value));
let graphNumber = 0;

function svg<K extends keyof SVGElementTagNameMap>(tag: K, attributes: Record<string, number | string> = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
  return node;
}

function starLayout(data: CharacterRelations, width: number, height: number) {
  const halfWidth = Math.floor(Math.max(26, Math.min(width < 550 ? 53 : 75, (width - 60) / 6)));
  const radiusX = width / 2 - halfWidth - 8;
  const radiusY = height / 2 - 43;
  const neighbors = data.nodes.filter(node => !node.is_center);
  const count = neighbors.length;
  const boxes = new Map<string, Box>();
  const place = (id: string, x: number, y: number) => boxes.set(id, { x, y, w: halfWidth, h: 30 });
  place(data.center.entity_id, 0, 0);
  neighbors.forEach((node, i) => {
    // Equal angles crowd the poles on narrow displays. Space each arc by label height instead.
    if (count > 8 || (width < 810 && count >= 4)) {
      const middle = Math.ceil(count / 2);
      const right = i <= middle;
      const y = 2 * (right ? i / middle : (count - i) / (count - middle)) - 1;
      const x = i === 0 || i === middle ? 0 : (right ? 1 : -1) * (1 - .23 * y ** 2);
      place(node.entity_id, radiusX * x, radiusY * y);
    } else {
      const angle = i * 2 * Math.PI / count - (width >= 550 && count <= 2 ? 0 : Math.PI / 2);
      place(node.entity_id, radiusX * Math.cos(angle), radiusY * Math.sin(angle));
    }
  });
  return boxes;
}

function endpoints({ x, y, w, h }: Box, index: number, count: number): [Point, Point] {
  // Separate parallel facts at both ends, leaving room for the arrowheads outside each card.
  const offset = (index - (count - 1) / 2) * Math.min(24, 40 / Math.max(1, count - 1));
  if (Math.abs(x) / w >= Math.abs(y) / h) {
    const dx = Math.sign(x) * (w + 2);
    const dy = clamp(y * dx / x, h - 7 - Math.abs(offset));
    return [{ x: dx, y: dy + offset }, { x: x - dx, y: y - dy + offset }];
  }
  const dy = Math.sign(y) * (h + 2);
  const dx = clamp(x * dy / y, w - 7 - Math.abs(offset));
  return [{ x: dx + offset, y: dy }, { x: x - dx + offset, y: y - dy }];
}

function units(text: string) {
  let total = 0;
  for (const c of text) total += /[^\x00-\xff]/u.test(c) ? 1 : /[ilftj !.,']/i.test(c) ? .32 : .6;
  return total;
}

function nameLabel(name: string, box: Box) {
  const size = box.w < 53 ? 11 : 13;
  const limit = (2 * box.w - 10) / size;
  const lines: string[] = [];
  let line = "";
  for (const word of name.match(/[!-~]+|\s+|./gu) ?? []) {
    if (line && units(line + word) > limit) {
      lines.push(line.trimEnd());
      line = "";
    }
    line += line ? word : word.trimStart();
  }
  if (line) lines.push(line.trimEnd());
  if (lines.length > 4) lines.splice(3, lines.length - 3, lines[3]!.slice(0, -1) + "…");
  const text = svg("text", { "font-size": size, "text-anchor": "middle" });
  lines.forEach((label, i) => {
    const span = svg("tspan", { x: 0, y: (i - (lines.length - 1) / 2) * (size + 1) + size * .35 });
    span.textContent = label;
    text.append(span);
  });
  return text;
}

function arrows(id: string) {
  const defs = svg("defs");
  for (const type of ["direct_fact", "plot_inference", "selected"]) {
    const marker = svg("marker", {
      id: id + type, orient: "auto-start-reverse", viewBox: "0 0 7 7", markerUnits: "userSpaceOnUse",
      markerWidth: 7, markerHeight: 7, refX: 7, refY: 3.5,
    });
    marker.append(svg("path", { d: "M0 0L7 3.5L0 7Z", class: type }));
    defs.append(marker);
  }
  return defs;
}

function draw(data: CharacterRelations, stage: SVGGElement, width: number, height: number) {
  const people = new Map(data.nodes.map(node => [node.entity_id, node]));
  const boxes = starLayout(data, width, height);
  const occupied = [...boxes.values()];
  const arms = new Map<string, CharacterRelations["edges"]>();
  for (const edge of data.edges) {
    const id = edge.source_entity_id === data.center.entity_id ? edge.target_entity_id : edge.source_entity_id;
    const group = arms.get(id) ?? [];
    group.push(edge);
    arms.set(id, group);
  }
  const graph = document.createDocumentFragment();
  for (const [id, edges] of arms) {
    edges.forEach((edge, index) => {
      const pair = endpoints(boxes.get(id)!, index, edges.length);
      const [start, end] = edge.source_entity_id === id ? [pair[1], pair[0]] : pair;
      const d = `M${start.x} ${start.y}L${end.x} ${end.y}`;
      const group = svg("g", {
        "data-star-edge": edge.relationship_id, "data-assertion": edge.assertion_type,
        "data-direction": edge.directionality,
      });
      const title = svg("title");
      const label = relationName(edge.relationship_type);
      title.textContent = [direction(edge, people), label, assertion(edge)].join(" · ");
      const stroke = svg("path", { d, class: "star-line" });
      if (edge.assertion_type === "plot_inference") stroke.setAttribute("stroke-dasharray", "5 4");
      const tag = { x: (start.x + end.x) / 2, y: (start.y + end.y) / 2, w: units(label) * 6 + 6, h: 9 };
      const distance = Math.hypot(end.x - start.x, end.y - start.y);
      const angle = Math.atan2(end.y - start.y, end.x - start.x) * 180 / Math.PI;
      const hit = svg("rect", {
        class: "star-hit", x: -distance / 2, y: -10, width: distance, height: 20,
        transform: `translate(${tag.x} ${tag.y}) rotate(${angle})`,
      });
      group.append(title, hit, stroke);
      const clear = occupied.every(box => Math.abs(box.x - tag.x) > box.w + tag.w + 5
        || Math.abs(box.y - tag.y) > box.h + tag.h + 7);
      if (width >= 650 && clear) {
        const text = svg("text", { x: tag.x, y: tag.y + 4, "text-anchor": "middle" });
        text.textContent = label;
        group.append(text);
        occupied.push(tag);
      }
      graph.append(group);
    });
  }
  for (const person of data.nodes) {
    const name = personName(person);
    const box = boxes.get(person.entity_id)!;
    const group = svg("g", {
      transform: `translate(${box.x} ${box.y})`, "data-star-node": person.entity_id, "data-center": String(person.is_center),
    });
    const title = svg("title");
    title.textContent = name;
    group.append(title, svg("rect", { x: -box.w, y: -box.h, width: 2 * box.w, height: 2 * box.h, rx: 9 }),
      nameLabel(name, box));
    graph.append(group);
  }
  stage.replaceChildren(graph);
  // Font metrics vary by platform, especially for long names and the bold center.
  for (const span of stage.querySelectorAll<SVGTSpanElement>("tspan")) {
    const max = Number(span.closest("g")!.querySelector("rect")!.getAttribute("width")) - 8;
    if (span.getComputedTextLength?.() > max) {
      span.setAttribute("textLength", String(max));
      span.setAttribute("lengthAdjust", "spacingAndGlyphs");
    }
  }
}

export function createRelationGraph(
  container: HTMLElement,
  data: CharacterRelations,
  onSelect: (selection: GraphSelection) => void,
  onError: () => void,
): RelationGraphController {
  const id = `star-${++graphNumber}-`;
  const canvas = svg("svg", { "aria-hidden": "true", focusable: "false" });
  if (!(canvas instanceof SVGSVGElement)) throw new Error("SVG unavailable");
  const stage = svg("g", { class: "star-stage" });
  canvas.append(arrows(id), stage);
  const controls = element("div", "star-controls");
  const out = button("−", () => changeZoom(-.25));
  const scale = element("output");
  const into = button("+", () => changeZoom(.25));
  const reset = button(t("复位", "Reset"), () => update(1, origin));
  out.setAttribute("aria-label", t("缩小星图", "Zoom out"));
  into.setAttribute("aria-label", t("放大星图", "Zoom in"));
  controls.append(element("span", "muted", t("拖动或用方向键平移", "Drag or use arrow keys to pan")), out, scale, into, reset);
  let selection: GraphSelection | undefined;
  let width = 0;
  let height = 0;
  let zoom = 1;
  let pan = origin;
  function update(next: number, position: Point) {
    zoom = Math.min(3, Math.max(.75, next));
    const range = Math.max(.44, zoom / 2 - .06);
    pan = { x: clamp(position.x, width * range), y: clamp(position.y, height * range) };
    stage.setAttribute("transform", `translate(${pan.x} ${pan.y}) scale(${zoom})`);
    scale.value = Math.round(zoom * 100) + "%";
    out.disabled = zoom === .75;
    into.disabled = zoom === 3;
    reset.disabled = !pan.x && !pan.y && zoom === 1;
    canvas.classList.toggle("is-zoomed", zoom > 1);
  }
  function changeZoom(delta: number) {
    update(zoom + delta, pan);
  }
  function select(next?: GraphSelection) {
    selection = next;
    for (const group of stage.querySelectorAll<SVGGElement>("g")) {
      const active = !!next && group.getAttribute("data-star-" + next.kind) === next.id;
      group.classList.toggle("is-selected", active);
      if (!group.dataset.starEdge) continue;
      const line = group.querySelector(".star-line")!;
      const marker = `url(#${id}${active ? "selected" : group.dataset.assertion})`;
      line.setAttribute("marker-end", marker);
      if (group.dataset.direction === "symmetric") line.setAttribute("marker-start", marker);
    }
  }
  function resize() {
    width = container.clientWidth || 760;
    height = container.clientHeight || 420;
    canvas.setAttribute("viewBox", `${-width / 2} ${-height / 2} ${width} ${height}`);
    draw(data, stage, width, height);
    select(selection);
    update(zoom, pan);
  }
  container.replaceChildren(canvas);
  resize();
  container.before(controls);
  let drag: { pointer: number; start: Point; offset: Point } | undefined;
  let moved = false;
  canvas.onpointerdown = event => {
    if (event.button !== 0 || drag) return;
    moved = false;
    drag = { pointer: event.pointerId, start: { x: event.clientX, y: event.clientY }, offset: pan };
  };
  canvas.onpointermove = event => {
    if (!drag || event.pointerId !== drag.pointer) return;
    const dx = event.clientX - drag.start.x;
    const dy = event.clientY - drag.start.y;
    if (!moved) {
      if (Math.hypot(dx, dy) < 5) return;
      moved = true;
      canvas.setPointerCapture?.(event.pointerId);
      canvas.classList.add("is-dragging");
    }
    update(zoom, { x: drag.offset.x + dx, y: drag.offset.y + dy });
  };
  function release(event: PointerEvent) {
    if (drag?.pointer !== event.pointerId || (event.type === "lostpointercapture" && event.target !== canvas)) return;
    drag = undefined;
    canvas.classList.remove("is-dragging");
  }
  canvas.onpointerup = canvas.onpointercancel = canvas.onlostpointercapture = release;
  canvas.onpointerleave = event => { if (!moved) release(event); };
  canvas.onclick = event => {
    if (moved || !(event.target instanceof Element)) return;
    const group = event.target.closest<SVGGElement>("[data-star-node], [data-star-edge]");
    if (!group) return;
    const selected: GraphSelection = group.dataset.starNode ? { kind: "node", id: group.dataset.starNode }
      : { kind: "edge", id: group.dataset.starEdge! };
    select(selected);
    onSelect(selected);
  };
  container.onkeydown = event => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "+" || event.key === "=") changeZoom(.25);
    else if (event.key === "-") changeZoom(-.25);
    else if (event.key === "0" || event.key === "Home") update(1, origin);
    else if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) {
      const x = (Number(event.key === "ArrowRight") - Number(event.key === "ArrowLeft")) * 32;
      const y = (Number(event.key === "ArrowDown") - Number(event.key === "ArrowUp")) * 32;
      update(zoom, { x: pan.x + x, y: pan.y + y });
    } else return;
    event.preventDefault();
  };
  const observer = typeof ResizeObserver === "undefined" ? undefined : new ResizeObserver(() => {
    if (!container.clientWidth || !container.clientHeight || (width === container.clientWidth && height === container.clientHeight)) return;
    try { resize(); } catch { onError(); }
  });
  observer?.observe(container);
  return {
    select,
    destroy() {
      observer?.disconnect();
      container.onkeydown = null;
      controls.remove();
      canvas.remove();
    },
  };
}
