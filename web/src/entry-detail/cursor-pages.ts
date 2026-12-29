import { button, element } from "../dom";
import { t } from "../i18n";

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
