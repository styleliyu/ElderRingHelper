import { t } from "../i18n";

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
  const nav = document.createElement("nav");
  nav.className = "detail-directory";
  nav.setAttribute("aria-label", t("词条章节", "Entry sections"));
  const links = document.createElement("div");
  links.className = "detail-directory__links";
  links.addEventListener("keydown", event => moveFocus(links, event));
  const targets = new Map<string, { section: HTMLElement; button: HTMLButtonElement }>();
  const compact = document.createElement("div");
  compact.className = "detail-directory__compact";
  const picker = document.createElement("select");
  picker.setAttribute("aria-label", t("跳转到章节", "Jump to section"));
  const prompt = new Option("", "");
  prompt.disabled = true;
  prompt.hidden = true;
  prompt.selected = true;
  picker.append(prompt);
  let current = "";
  const ordered = () => [...picker.options].slice(1).map(option => option.value);
  const syncPicker = (): void => {
    const anchors = ordered();
    const selected = targets.get(current);
    prompt.textContent = selected
      ? `${anchors.indexOf(current) + 1} / ${targets.size} · ${selected.button.textContent}`
      : t(`章节目录 · ${targets.size} 节`, `Jump to section · ${targets.size}`);
    // Selecting the same section again must still reopen it after it was collapsed.
    picker.selectedIndex = 0;
  };
  const select = (anchor: string): void => {
    if (reveal(anchor)) onJump(anchor);
  };
  picker.addEventListener("change", () => select(picker.value));
  const step = (direction: -1 | 1): HTMLButtonElement => {
    const button = document.createElement("button");
    button.className = "button button--quiet detail-directory__step";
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
  compact.append(step(-1), picker, step(1));
  const reveal = (anchor: string): boolean => {
    const target = targets.get(anchor);
    if (!target) return false;
    nav.querySelector("[aria-current]")?.removeAttribute("aria-current");
    target.button.setAttribute("aria-current", "location");
    current = anchor;
    syncPicker();
    if (nav.scrollWidth > nav.clientWidth && target.button.offsetWidth) {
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
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button button--quiet";
    button.textContent = label;
    button.setAttribute("aria-controls", section.id);
    button.addEventListener("click", () => select(anchor));
    // Sections loaded asynchronously can precede an existing source or evidence section.
    const before = ordered().find(id => {
      const other = targets.get(id)!.section;
      return section.parentElement && section.parentElement === other.parentElement
        && (section.compareDocumentPosition(other) & Node.DOCUMENT_POSITION_FOLLOWING);
    });
    targets.set(anchor, { section, button });
    links.insertBefore(button, before ? targets.get(before)!.button : null);
    picker.insertBefore(new Option(label, anchor), before ? [...picker.options].find(option => option.value === before)! : null);
    for (const option of [...picker.options].slice(1)) {
      option.textContent = `${option.index} · ${targets.get(option.value)!.button.textContent}`;
    }
    syncPicker();
    // The page mounts this directory once at least two sections are available.
    if (targets.size === 1) nav.append(links);
    if (targets.size === 2) nav.append(compact);
  };

  return { nav, add, reveal };
}
