import { button as makeButton, element } from "../dom";
import { sectionMarkers } from "../entry-reading";
import { t } from "../i18n";

export function scrollToEntryTop() {
  window.scrollTo?.({
    top: 0,
    behavior: document.documentElement.dataset.reducedMotion === "true" ? "auto" : "smooth",
  });
}

export function focusSection(section: HTMLElement): void {
  section.closest(".detail-section--collapsed")
    ?.querySelector<HTMLButtonElement>(":scope > .detail-section__header .section-collapse-toggle")?.click();
  for (let node: HTMLElement | null = section; node; node = node.parentElement) {
    if (node instanceof HTMLDetailsElement) node.open = true;
  }
  section.tabIndex = -1;
  section.focus({ preventScroll: true });
  section.scrollIntoView?.({ block: "start", behavior: "instant" });
}

function moveFocus(nav: HTMLElement, event: KeyboardEvent): void {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || !(event.target instanceof HTMLButtonElement)) return;
  const buttons = [...nav.querySelectorAll("button")];
  const index = buttons.indexOf(event.target);
  const last = buttons.length - 1;
  const next = {
    ArrowLeft: index > 0 ? index - 1 : last,
    ArrowRight: index < last ? index + 1 : 0,
    Home: 0, End: last,
  }[event.key];
  if (typeof next !== "number") return;
  event.preventDefault();
  buttons[next]?.focus();
}

export function entryDirectory(onJump: (anchor: string) => void) {
  const nav = element("nav", "detail-directory");
  nav.setAttribute("aria-label", t("词条章节", "Entry sections"));
  const links = element("div", "detail-directory__links");
  links.addEventListener("keydown", event => moveFocus(links, event));
  const targets = new Map<string, { section: HTMLElement; button: HTMLButtonElement }>();
  const compact = element("div", "detail-directory__compact");
  const picker = element("select");
  picker.setAttribute("aria-label", t("跳转到章节", "Jump to section"));
  const prompt = new Option("", "");
  prompt.disabled = true;
  prompt.hidden = true;
  prompt.selected = true;
  picker.append(prompt);
  let current = "";
  const ordered = () => [...picker.options].slice(1).map(option => option.value);
  const syncPicker = (): void => {
    prompt.textContent = [...picker.options].find(option => !option.disabled && option.value === current)?.textContent
      ?? t("章节目录", "Jump to section");
    // Selecting the same section again must still reopen it after it was collapsed.
    picker.selectedIndex = 0;
  };
  const select = (anchor: string): void => {
    if (reveal(anchor)) onJump(anchor);
  };
  picker.addEventListener("change", () => select(picker.value));
  const step = (direction: -1 | 1): HTMLButtonElement => {
    const button = element("button", "button button--quiet detail-directory__step");
    button.type = "button";
    button.setAttribute("aria-label", direction < 0 ? t("上一节", "Previous section") : t("下一节", "Next section"));
    button.addEventListener("click", () => {
      const anchors = ordered();
      const index = anchors.indexOf(current);
      const next = index < 0 ? (direction < 0 ? anchors.length - 1 : 0)
        : (index + direction + anchors.length) % anchors.length;
      select(anchors[next]!);
    });
    return button;
  };
  const top = makeButton("↑", undefined, "button button--quiet detail-directory__top");
  top.title = t("返回页面顶部", "Back to top");
  top.setAttribute("aria-label", top.title);
  top.addEventListener("click", scrollToEntryTop);
  compact.append(step(-1), picker, step(1), top);
  let resize: ResizeObserver | undefined;
  const observe = (signal: AbortSignal): void => {
    if (typeof ResizeObserver === "undefined") return;
    resize = new ResizeObserver(() => {
      if (!links.clientWidth || targets.size < 2) return;
      const small = links.scrollWidth > links.clientWidth;
      if (nav.classList.contains("is-compact") === small) return;
      const focus = document.activeElement;
      nav.classList.toggle("is-compact", small);
      if (small && links.contains(focus)) picker.focus({ preventScroll: true });
      if (!small && focus !== top && compact.contains(focus)) {
        (targets.get(current)?.button ?? links.querySelector("button"))?.focus({ preventScroll: true });
      }
    });
    resize.observe(links);
    for (const { button } of targets.values()) resize.observe(button);
    signal.addEventListener("abort", () => resize?.disconnect(), { once: true });
  };
  const markCurrent = (anchor: string, button: HTMLButtonElement) => {
    nav.querySelector("[aria-current]")?.removeAttribute("aria-current");
    button.setAttribute("aria-current", "location");
    current = anchor;
    syncPicker();
  };
  const reveal = (anchor: string): boolean => {
    const target = targets.get(anchor);
    if (!target) return false;
    markCurrent(anchor, target.button);
    if ((links.scrollWidth > links.clientWidth || nav.scrollWidth > nav.clientWidth) && target.button.offsetWidth) {
      target.button.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    }
    focusSection(target.section);
    return true;
  };

  const add = (section: HTMLElement, kind: string, label: string): void => {
    const base = "section-" + kind.replaceAll("_", "-");
    let anchor = base;
    for (let suffix = 2; targets.has(anchor); suffix++) anchor = base + "-" + suffix;
    if (!section.id) section.id = anchor;
    const button = makeButton(label);
    button.setAttribute("aria-controls", section.id);
    sectionMarkers.set(section, () => markCurrent(anchor, button));
    button.addEventListener("click", () => select(anchor));
    // Sections loaded asynchronously can precede an existing source or evidence section.
    const chapters = section.closest(".detail-sections");
    const before = ordered().find(id => {
      const other = targets.get(id)!.section;
      return section.parentElement && (section.parentElement === other.parentElement || chapters?.contains(other))
        && (section.compareDocumentPosition(other) & Node.DOCUMENT_POSITION_FOLLOWING);
    });
    targets.set(anchor, { section, button });
    links.insertBefore(button, before ? targets.get(before)!.button : null);
    resize?.observe(button);
    picker.insertBefore(new Option(label, anchor), before ? [...picker.options].find(option => option.value === before)! : null);
    const same = [...picker.options].slice(1).filter(option => targets.get(option.value)!.button.textContent === label);
    if (same.length > 1) same.forEach((option, i) => { option.textContent = `${label} (${i + 1})`; });
    syncPicker();
    // The page mounts this directory once at least two sections are available.
    if (targets.size === 1) nav.append(links);
    if (targets.size === 2) nav.append(compact);
  };

  return { nav, add, reveal, observe };
}
