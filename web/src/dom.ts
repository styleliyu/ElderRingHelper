export function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function componentElement(component: string) {
  return <K extends keyof HTMLElementTagNameMap>(tag: K, part: string, text?: string) =>
    element(tag, `${component}__${part}`, text);
}

export function button(label: string, action?: () => void, className = "button button--quiet") {
  const control = element("button", className, label);
  control.type = "button";
  if (action) control.onclick = action;
  return control;
}

export function textLink(href: string, text: string, className = "text-link") {
  const link = element("a", className, text);
  link.href = href;
  return link;
}

/** Touch browsers may hit-test the release coordinates again when they synthesize a click. */
export function deferWhilePressed(host: HTMLElement, signal: AbortSignal) {
  const pending = new Set<() => void>();
  let press: PointerEvent | undefined;
  let timer: number;
  const release = () => {
    clearTimeout(timer);
    press = undefined;
    for (const apply of pending) if (!signal.aborted) apply();
    pending.clear();
  };
  host.addEventListener("pointerdown", event => {
    if (!event.isPrimary || event.button) return;
    clearTimeout(timer);
    press = event;
  }, { capture: true, signal });
  addEventListener("pointerup", event => {
    if (press?.pointerId === event.pointerId) timer = window.setTimeout(release, 400);
  }, { signal });
  for (const type of ["click", "pointercancel", "blur"]) addEventListener(type, release, { signal });
  signal.addEventListener("abort", release);
  return {
    pressed: () => press?.target,
    run(apply: () => void) {
      if (signal.aborted) return;
      if (press) pending.add(apply);
      else apply();
    },
  };
}
