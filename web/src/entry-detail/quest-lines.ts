interface Row {
  article: HTMLElement;
  depth: number;
  childCount: number;
  sources: number[];
}

interface Point extends Row {
  x: number;
  y: number;
  radius: number;
  headingBottom: number;
}

const timelines = new WeakMap<HTMLElement, Row[]>();
const svgNS = "http://www.w3.org/2000/svg";

// Crossing another step on the same lane would make that step look compulsory.
export function canTrace(rows: Row[], source: number, target: number) {
  const from = rows[source], to = rows[target];
  if (!from || !to || source >= target) return false;
  return rows.slice(source + 1, target).every(row => row.depth > Math.min(from.depth, to.depth));
}

export function registerQuestLines(rows: Row[]) {
  const list = rows[0]?.article.parentElement;
  if (list && rows.length === list.childElementCount && rows.some(row => row.depth)) timelines.set(list, rows);
}

function bend(x: number, next: number, start: number, end: number) {
  const middle = (start + end) / 2;
  return `V${start} C${x} ${middle} ${next} ${middle} ${next} ${end}`;
}

function joinPaths(lanes: Point[], last: Point, to: Point) {
  const [outer, ...inner] = lanes.sort((a, b) => b.depth - a.depth);
  if (!outer) return "";
  const end = to.y - to.radius;
  const start = Math.max(last.y + last.radius, end - 44);
  const move = `M${outer.x} ${outer.y}`;
  if (!inner.length) return move + bend(outer.x, to.x, start, end) + `V${to.y}`;

  // Nested paths meet above the next title. The inner stems land on the
  // straight part of the shared diagonal, between the two rounded ends.
  const width = outer.x - to.x;
  const height = end - start;
  const inset = Math.min(12, width / 4);
  const rise = height * inset / width;
  const line = move + `V${start} Q${outer.x} ${start + rise / 2} ${outer.x - inset} ${start + rise}`
    + ` L${to.x + inset} ${end - rise} Q${to.x} ${end - rise / 2} ${to.x} ${end} V${to.y}`;
  return [line, ...inner.map(p => `M${p.x} ${p.y} V${start + (outer.x - p.x) * height / width}`)].join(" ");
}

function paths(points: Point[], stacked: boolean) {
  const track: string[] = [];
  const branches: string[] = [];
  for (const [index, to] of points.entries()) {
    const returns = new Map<number, Point>();
    for (const source of to.sources) {
      const from = points[source];
      if (!from || !canTrace(points, source, index)) continue;
      const move = `M${from.x} ${from.y}`;
      if (from.depth === to.depth) {
        (to.depth ? branches : track).push(move + `V${to.y}`);
      } else if (from.depth < to.depth) {
        if (from.childCount > 1) {
          // Peers hang off the same stem. Keep the space after every number clear.
          branches.push(move + `V${to.y} H${to.x}`);
        } else if (stacked || source + 1 < index) {
          // Turn inside the gap above the number, clear of the preceding paragraph.
          branches.push(move + `V${to.y - 12} Q${from.x} ${to.y} ${from.x + 12} ${to.y} H${to.x}`);
        } else {
          const start = Math.max(from.y + from.radius, from.headingBottom);
          const end = Math.min(start + 44, to.y - to.radius);
          branches.push(move + bend(from.x, to.x, start, end) + `V${to.y}`);
        }
      } else {
        // Each sibling occupies the same column. Only the last can turn back
        // from there without crossing the other steps.
        returns.set(from.depth, from);
      }
    }

    const last = points[index - 1];
    if (!returns.size || !last) continue;
    const parent = last.sources[0];
    const fork = parent === undefined ? undefined : points[parent];
    if (fork && fork.depth === to.depth && fork.childCount > 1 && fork.childCount === to.sources.length
        && to.sources.every(i => points[i]?.sources.length === 1 && points[i]?.sources[0] === parent
          && points[i]?.depth === to.depth + 1) && to.sources.includes(index - 1)) {
      branches.push(`M${to.x} ${last.y} V${to.y}`);
      continue;
    }
    branches.push(joinPaths([...returns.values()], last, to));
  }
  return { track: track.join(" "), branches: branches.join(" ") };
}

export function observeQuestLines(root: HTMLElement, signal: AbortSignal) {
  if (typeof ResizeObserver === "undefined" || signal.aborted) return;
  for (const list of root.querySelectorAll<HTMLElement>(".questline-stages")) {
    const rows = timelines.get(list);
    if (!rows) continue;
    const dots = rows.map(row => row.article.querySelector<HTMLElement>(".quest-step__index"));
    if (dots.some(dot => !dot)) continue;
    const drawing = document.createElementNS(svgNS, "svg");
    drawing.setAttribute("class", "quest-lines");
    drawing.setAttribute("aria-hidden", "true");
    const main = document.createElementNS(svgNS, "path");
    const side = document.createElementNS(svgNS, "path");
    drawing.append(main, side);
    const wrapper = document.createElement("div");
    wrapper.className = "quest-track";
    list.replaceWith(wrapper);
    wrapper.append(drawing, list);
    const draw = () => {
      const origin = drawing.getBoundingClientRect();
      if (!origin.width || !origin.height) return;
      const points = rows.map((row, i) => {
        const rect = dots[i]!.getBoundingClientRect();
        const heading = dots[i]!.closest(".questline-stage__heading");
        return {
          ...row, x: rect.left + rect.width / 2 - origin.left, y: rect.top + rect.height / 2 - origin.top,
          radius: rect.width / 2, headingBottom: (heading?.getBoundingClientRect().bottom ?? rect.bottom) - origin.top,
        };
      });
      const lines = paths(points, getComputedStyle(rows[0]!.article).display !== "grid");
      main.setAttribute("d", lines.track);
      side.setAttribute("d", lines.branches);
    };
    const resize = new ResizeObserver(draw);
    for (const { article } of rows) {
      resize.observe(article);
      const heading = article.querySelector(".questline-stage__heading");
      if (heading) resize.observe(heading);
    }
    signal.addEventListener("abort", () => resize.disconnect(), { once: true });
    draw();
  }
}
