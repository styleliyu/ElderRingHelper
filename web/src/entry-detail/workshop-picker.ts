import { button, element, textLink } from "../dom";
import { t } from "../i18n";
import { entryHash } from "../router";

interface Choice {
  id: string;
  title: string;
  group?: string;
  note?: string;
}

export function workshopPicker<T extends Choice>(host: HTMLElement, kind: "ash" | "coating", label: string,
  reset: string, options: T[], selected: string, choose: (item?: T) => void) {
  const picker = element("details", kind + "-picker");
  picker.name = "weapon-options";
  const summary = element("summary");
  const search = element("input");
  search.type = "search";
  search.placeholder = t("查找", "Find ") + label;
  search.setAttribute("aria-label", search.placeholder);
  const list = element("div", "workshop-options");
  const note = element("div", kind + "-note");
  note.setAttribute("role", "status");
  const empty = element("span", "muted", t("没有匹配项", "No matches"));
  const buttons = [undefined, ...options].map(item => {
    if (item?.group) list.append(element("strong", undefined, item.group));
    const control = button(item?.title ?? reset, () => {
      picker.open = false;
      render(item);
      summary.focus({ preventScroll: true });
    }, kind + "-option");
    control.value = item?.id ?? "";
    list.append(control);
    return control;
  });
  list.append(empty);
  function filter() {
    const key = search.value.trim().toLowerCase();
    for (const control of buttons) control.hidden = !control.textContent?.toLowerCase().includes(key);
    for (const heading of list.querySelectorAll("strong")) heading.hidden = !!key;
    empty.hidden = buttons.some(control => !control.hidden);
    list.scrollTop = 0;
  }
  search.oninput = filter;
  picker.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      picker.open = false;
      summary.focus();
    } else if (event.target === search && event.key === "Enter") {
      event.preventDefault();
      const matches = buttons.filter(control => !control.hidden);
      if (matches.length === 1) matches[0]!.click();
    }
  };
  function render(item?: T) {
    summary.textContent = item?.title ?? reset;
    for (const control of buttons) control.setAttribute("aria-pressed", String(control.value === (item?.id ?? "")));
    search.value = "";
    filter();
    note.replaceChildren();
    if (item) note.append(item.note ?? "", textLink(entryHash(item.id) + "?anchor=section-overview", t("词条", "Entry")));
    choose(item);
  }
  picker.append(summary);
  if (options.length > 10) picker.append(search);
  picker.append(list);
  host.append(element("span", "stat-toolbar__label", label), picker, note);
  render(options.find(item => item.id === selected));
}
