const loading = ".content-panel > .state-panel--loading, .search-results > .state-panel--loading, .map-loading";
const captureTimeout = 150;

export function pageTransitions(root: HTMLElement) {
  let active: { key: string; drawn: boolean; fading: boolean; cancel: () => void } | undefined;
  const snapshot = (shown: boolean) => document.documentElement.classList.toggle("previous-page", shown);

  function cancel() {
    active?.cancel();
  }

  function present(key: string, draw: () => void, animate = true) {
    if (active?.key === key && !active.drawn) return;
    // A second choice during the fade should not capture another intermediate page.
    const immediate = active?.fading || !animate;
    cancel();
    if (immediate || !document.startViewTransition || document.hidden || document.documentElement.dataset.reducedMotion === "true"
        || !root.querySelector(".app-shell")) {
      draw();
      return;
    }
    let turn: ViewTransition | undefined;
    let release: (() => void) | undefined;
    let top: number;
    const request = { key, drawn: false, fading: false, cancel: () => end("cancel") };
    active = request;

    // Background tabs can stop capturing frames before the browser calls update.
    const fallback = () => end("skip");
    const hidden = () => { if (document.hidden) fallback(); };
    const moved = () => { if (window.scrollY !== top) fallback(); };
    const deadline = window.setTimeout(fallback, captureTimeout);
    document.addEventListener("visibilitychange", hidden);

    function clearDeadline() {
      window.clearTimeout(deadline);
      document.removeEventListener("visibilitychange", hidden);
    }

    function end(reason: "cancel" | "skip" | "finish") {
      if (active !== request) return;
      // Invalidate before skipping: a skipped transition may still call update.
      active = undefined;
      clearDeadline();
      window.removeEventListener("scroll", moved);
      release?.();
      snapshot(false);
      if (reason !== "finish") turn?.skipTransition();
      if (reason !== "cancel" && !request.drawn) draw();
    }

    function update() {
      if (active !== request || request.drawn) return;
      request.drawn = true;
      clearDeadline();
      // Only fade out the old snapshot. Capturing the new root as well makes
      // Chromium hit-test the whole page as HTML until the animation ends.
      snapshot(true);
      draw();
      if (active !== request || !root.querySelector(loading)) return;
      // Waiting inside the update callback suppresses hit-testing, even on the header.
      // Pause only the old image while a quick read finishes.
      const classes = document.documentElement.classList;
      classes.add("page-waiting");
      const done = () => {
        clearTimeout(timer);
        observer.disconnect();
        classes.remove("page-waiting");
        release = undefined;
      };
      const observer = new MutationObserver(() => { if (!root.querySelector(loading)) done(); });
      const timer = window.setTimeout(done, 130);
      release = done;
      observer.observe(root, { childList: true, subtree: true });
    }

    try {
      turn = document.startViewTransition(update);
    } catch (error) {
      fallback();
      if (request.drawn) throw error;
      return;
    }
    void turn.updateCallbackDone?.catch(fallback);
    void turn.ready.then(() => {
      if (active !== request) return;
      request.fading = true;
      top = window.scrollY;
      window.addEventListener("scroll", moved);
    }, fallback);
    const finish = () => end("finish");
    void turn.finished.then(finish, finish);
  }
  return { present, cancel };
}
