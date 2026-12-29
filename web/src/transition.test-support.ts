import { vi } from "vitest";

export function pausePageChange() {
  const updates: Array<() => void | Promise<void>> = [];
  const skip = vi.fn();
  const waiting = new Promise<void>(() => {});
  Object.defineProperty(document, "startViewTransition", {
    configurable: true,
    value(update: () => void | Promise<void>) {
      updates.push(update);
      return { ready: waiting, finished: waiting, skipTransition: skip };
    },
  });
  return { updates, skip };
}

export function moveTo(hash: string) {
  history.replaceState(null, "", hash);
  window.dispatchEvent(new PopStateEvent("popstate"));
}
