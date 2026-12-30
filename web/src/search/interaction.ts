import "./interaction.css";

export function onSearchInput(input: HTMLInputElement, update: () => void, signal?: AbortSignal) {
  let before: string | undefined;
  input.addEventListener("compositionstart", () => { before = input.value; }, { signal });
  input.addEventListener("input", event => {
    if (before === undefined && !(event as InputEvent).isComposing) update();
  }, { signal });
  input.addEventListener("compositionend", () => {
    if (input.value !== before) update();
    before = undefined;
  }, { signal });
}

// An inert result passes a touch to its parent. The synthetic click can hit a new link on release.
export function guardPendingRows(host: HTMLElement) {
  let pending = false;
  host.addEventListener("touchstart", event => {
    pending = event.target instanceof Element && !!event.target.querySelector(":scope > [inert]");
  }, { passive: true });
  host.addEventListener("touchend", event => {
    if (pending && event.cancelable) event.preventDefault();
  }, { passive: false });
}
