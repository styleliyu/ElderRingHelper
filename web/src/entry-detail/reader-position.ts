const edge = 10;
const gap = 6;
const maxTravel = 48;

export function positionReader(panel: HTMLElement, origin: HTMLElement) {
  const anchor = origin.getBoundingClientRect();
  const group = origin.closest(".class-gear-grid")
    ?? origin.closest("ul, ol, .catalog-peers, .skill-list") ?? origin.parentElement;
  panel.style.removeProperty("--reader-space");
  const width = panel.offsetWidth;
  const height = panel.offsetHeight;
  const minimum = Math.min(height, 100);
  const maxLeft = (document.documentElement.clientWidth || window.innerWidth) - edge - width;
  const maxBottom = window.innerHeight - edge;
  const alignedLeft = Math.max(edge, Math.min(anchor.left, maxLeft));
  const alignedTop = Math.max(edge, Math.min(anchor.top, maxBottom - height));
  const neighbors = Array.from(group?.querySelectorAll("a[href], button") ?? [])
    .filter(item => item !== origin && !panel.contains(item))
    .map(item => item.getBoundingClientRect())
    .filter(box => box.width && box.height && box.bottom > edge && box.top < maxBottom);

  let left = alignedLeft, top = alignedTop, space = height, best = Infinity;
  function consider(x: number, start: number, upward = false) {
    if (x < edge || x > maxLeft || start < edge || start > maxBottom) return;
    const dx = Math.max(0, x - anchor.right, anchor.left - x - width);
    if (dx > maxTravel) return;
    // A short gap can still fit the toolbar and a scrollable excerpt.
    let room = Math.min(height, upward ? start - edge : maxBottom - start);
    if (room < minimum) return;
    let blocked = 0;
    for (const box of neighbors) {
      if (box.right <= x || box.left >= x + width) continue;
      if (upward ? box.top >= start : box.bottom <= start) continue;
      const clearance = (upward ? start - box.bottom : box.top - start) - gap;
      if (clearance >= minimum) room = Math.min(room, clearance);
      else if (clearance + gap < room) blocked++;
    }
    room = Math.floor(room);
    const y = upward ? start - room : start;
    const travel = dx + Math.max(0, y - anchor.bottom, anchor.top - y - room);
    if (travel < gap || travel > maxTravel) return;
    const cost = blocked * (height + maxTravel) + (height - room) + travel;
    if (cost >= best) return;
    best = cost;
    left = x;
    top = y;
    space = room;
  }

  // Slide along the trigger's edges to fit gaps between neighboring rows and columns.
  for (const box of [anchor, ...neighbors]) {
    if (best === gap) break;
    for (const x of [box.right + gap, box.left - gap - width]) {
      consider(x, alignedTop);
      consider(x, anchor.bottom + gap);
      consider(x, anchor.top - gap, true);
    }
    for (const x of [alignedLeft, anchor.right + gap, anchor.left - gap - width]) {
      consider(x, box.bottom + gap);
      consider(x, box.top - gap, true);
    }
  }
  if (space < height) panel.style.setProperty("--reader-space", `${space}px`);
  panel.style.left = `${left}px`;
  panel.style.top = `${top}px`;
}
