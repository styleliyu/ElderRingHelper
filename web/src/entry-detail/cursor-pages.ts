import { button, element, renderNow } from "../dom";
import { t } from "../i18n";
import { weaponTypeLabel } from "../search/catalog";

export function beginPageChange(area: HTMLElement, active: () => boolean, updateLayout = renderNow) {
  const start = scrollY;
  area.setAttribute("aria-busy", "true");
  return (apply: (focus: boolean) => void) => updateLayout(() => {
    if (!active()) return;
    area.removeAttribute("aria-busy");
    const focus = document.activeElement;
    apply(Math.abs(scrollY - start) < 5 && (focus === document.body || area.contains(focus)));
  });
}

export function weaponTypeSelect(types: number[], label = t("武器类型", "Weapon type")) {
  const filter = element("select", "text-select");
  filter.setAttribute("aria-label", label);
  filter.append(new Option(t("全部武器类型", "All weapon types"), ""));
  for (const id of types) {
    const name = weaponTypeLabel(id);
    if (name) filter.append(new Option(name, String(id)));
  }
  return filter;
}

export function appendCursorPages(
  nav: HTMLElement,
  cursors: readonly string[],
  result: { total: number; next_cursor: string | null },
  pageSize: number,
  changePage: (cursors: string[]) => void,
  announce = true,
): void {
  const prev = button(t("上一页", "Previous"), () => changePage(cursors.slice(0, -1)));
  const next = button(t("下一页", "Next"), () => {
    if (result.next_cursor) changePage([...cursors, result.next_cursor]);
  });
  prev.disabled = !cursors.length;
  next.disabled = !result.next_cursor;
  const count = element("span", undefined, `${cursors.length + 1} / ${Math.ceil(result.total / pageSize)}`);
  if (announce) count.setAttribute("role", "status");
  nav.append(prev, count, next);
}
