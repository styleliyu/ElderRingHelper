import { button, element, textLink, statusElement } from "./dom";
import { readingIntent } from "./entry-reading";
import { t } from "./i18n";
import { guardPendingRows } from "./search/interaction";
import "./mod-changes.css";

export function modOptions(
  control: HTMLSelectElement, values: string[], titles: Record<string, string>, selected: string,
  counts?: Record<string, number>,
) {
  control.replaceChildren();
  for (const value of values) {
    if (!Object.hasOwn(titles, value)) continue;
    const count = counts?.[value];
    const option = value !== selected && count !== undefined && Number.isSafeInteger(count) && count >= 0
      ? titles[value] + " · " + count : titles[value];
    control.add(new Option(option, value, false, value === selected));
  }
}

export function modPageSelect(count: number, current: number, jump: (value: number) => void, offsetStep?: number) {
  const field = element("select");
  field.ariaLabel = "选择页码";
  for (let page = 1; page <= count; ++page) {
    const value = offsetStep ? (page - 1) * offsetStep : page;
    field.add(new Option(page + " / " + count + " 页", String(value), false, value === current));
  }
  field.onchange = () => jump(Number(field.value));
  return field;
}

export function modList(kind: string, title: string) {
  const root = element("div", "mod-list " + kind);
  guardPendingRows(root);
  const header = element("header");
  const status = statusElement("span", "muted");
  const reading = element("div");
  reading.append(textLink("#/home", t("返回首页", "Home")));
  header.append(element("h1", "page-title", title), status, reading);
  root.append(header);
  const results = element("div");
  const intent = readingIntent();
  function position(nav: HTMLElement, current: () => boolean, ...versions: unknown[]) {
    const source = location.href;
    const key = JSON.stringify([source, ...versions]);
    const saved = history.state?.modPosition;
    function bind(control: HTMLElement, id: string, open?: () => void) {
      const link = control instanceof HTMLAnchorElement ? control : null;
      const expected = link?.href;
      const valid = () => current() && source === location.href && control.isConnected && link?.href === expected;
      const remember = () => {
        const modPosition = { key, id, top: control.getBoundingClientRect().top };
        history.replaceState({ ...history.state, modPosition }, "");
      };
      control.onfocus = event => {
        if (event.relatedTarget === status && valid()) remember();
      };
      control.addEventListener(control instanceof HTMLSelectElement ? "change" : "click", event => {
        if (!valid()) {
          event.preventDefault();
          event.stopImmediatePropagation();
          return;
        }
        if (event.defaultPrevented || (event instanceof MouseEvent &&
          (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey))) return;
        remember();
        open?.();
      }, true);
      if (saved?.key !== key || saved.id !== id) return;
      requestAnimationFrame(() => {
        if (intent.signal.aborted || !valid()) return;
        control.focus({ preventScroll: true });
        if (Number.isFinite(saved.top) && saved.top >= 0 && saved.top < innerHeight) {
          window.scrollBy({ top: control.getBoundingClientRect().top - saved.top, behavior: "instant" });
        } else control.scrollIntoView({ block: "center" });
      });
    }
    for (const control of nav.querySelectorAll<HTMLElement>("a,button,select")) {
      bind(control, control.ariaLabel || control.textContent!);
    }
    return bind;
  }
  function loading(jump = false) {
    results.inert = true;
    status.textContent = "查找中…";
    if (jump) {
      scrollTo({ top: 0, behavior: "instant" });
      status.tabIndex = -1;
      status.focus({ preventScroll: true });
    }
  }
  function show(label: string, ...nodes: HTMLElement[]) {
    results.replaceChildren(...nodes);
    results.inert = false;
    status.textContent = label;
    if (document.activeElement === status) {
      results.querySelector<HTMLElement>("a,button")?.focus({ preventScroll: true });
    }
  }
  function failed(input: HTMLInputElement, query: string, retry: () => void) {
    show("加载失败", button("重试", () => {
      input.focus();
      if (input.value.trim() === query) retry();
      else input.form!.requestSubmit();
    }));
  }
  return { root, reading, results, status, loading, show, failed, position, dispose: () => intent.abort() };
}
