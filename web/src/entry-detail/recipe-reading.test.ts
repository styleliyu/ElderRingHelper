import { expect, it } from "vitest";
import { setLocale } from "../i18n";
import { mountRecipeRows } from "./recipe-reading";

it("reports only filtered recipe counts and leaves the list in place during composition", () => {
  setLocale("zh", false);
  const list = document.createElement("ul");
  const container = document.createElement("section");
  container.append(list);
  document.body.append(container);
  const controller = new AbortController();
  try {
    const rows = Array.from({ length: 8 }, (_, i) => {
      const item = document.createElement("li");
      item.textContent = i < 6 ? "火箭" : "雷箭";
      list.append(item);
      return { item, id: String(i), names: [item.textContent] };
    });
    mountRecipeRows(list, rows, "outputs", controller.signal);
    const field = container.querySelector("input")!;
    const count = container.querySelector<HTMLElement>('[role="status"]')!;
    const more = container.querySelector("button")!;
    const visible = () => rows.filter(row => !row.item.hidden);
    expect(count.hidden).toBe(true);
    expect(visible()).toHaveLength(6);
    expect(more.textContent).toBe("查看全部成品");
    more.click();
    expect(visible()).toHaveLength(8);
    expect(document.activeElement).toBe(rows[6]?.item);
    field.dispatchEvent(new Event("compositionstart"));
    field.value = "雷";
    field.dispatchEvent(new Event("input"));
    expect(visible()).toHaveLength(8);
    field.dispatchEvent(new Event("compositionend"));
    expect(visible()).toHaveLength(2);
    expect(count.textContent).toBe("共 2 项");
    expect(more.hidden).toBe(true);
    field.value = "空";
    field.dispatchEvent(new Event("input"));
    expect(list.hidden).toBe(true);
    expect(count.textContent).toBe("没有匹配的成品");
    more.click();
    expect(document.activeElement).toBe(field);
    expect(count.hidden).toBe(true);
    expect(visible()).toHaveLength(6);
  } finally {
    controller.abort();
    container.remove();
  }
});
