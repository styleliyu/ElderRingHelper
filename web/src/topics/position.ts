import { topicHash } from "../router";
import type { TopicOptions, TopicView } from "./page";

export function plainClick(event: MouseEvent) {
  return !(event.defaultPrevented || event.button || event.metaKey || event.altKey || event.ctrlKey || event.shiftKey);
}

export function topicActive(api: TopicOptions["api"], signal: AbortSignal) {
  return !signal.aborted && api.datasetId === "eldenring";
}

export function markCurrent(host: HTMLElement, target: Element) {
  host.querySelector("[aria-current]")?.removeAttribute("aria-current");
  target.ariaCurrent = "true";
}

const keyed = (host: HTMLElement) => [...host.querySelectorAll<HTMLElement>("[data-topic-key]")];
const headerHeight = (host: HTMLElement) => parseFloat(getComputedStyle(host).getPropertyValue("--atlas-header-height")) || 0;

// Reading a linked article can change the window size and column widths.
export function topicOffset(target?: HTMLElement, top?: number) {
  if (!target || top === undefined) return;
  const rect = target.getBoundingClientRect();
  if (rect.height) return rect.top - Math.max(headerHeight(target), Math.min(top, innerHeight - rect.height));
}

// A selection in the sticky index can replace a long list while its heading is off screen.
export function revealStart(host: HTMLElement) {
  const delta = host.getBoundingClientRect().top - headerHeight(host);
  if (delta < 0) scrollBy({ top: delta, behavior: "instant" });
}

function restoreTopicFocus(host: HTMLElement, options: TopicOptions, build: string, selected: string, list?: HTMLElement) {
  const view = options.read();
  // Keyboard navigation parks focus on main before the linked collection arrives.
  const active = document.activeElement;
  if (active !== document.body && (active !== options.initialMain || view || scrollY)) return;
  const prior = view?.id === options.topic && view.selected === selected && view.build === build ? view : undefined;
  const saved = prior?.focus;
  const find = (key: string) => keyed(host).find(el => el.dataset.topicKey === key);
  // Acquisition data can be unavailable on return even when the article is still present.
  const target = typeof saved === "string" ? find(saved) ?? find(saved.replace(/\/get$/, "")) : undefined;
  const focus = prior?.toolbar
    ? host.closest(".app-shell")?.querySelector<HTMLElement>(prior.toolbar === "language" ? ".lang-toggle" : ".dataset-picker__trigger")
    : target ?? host.querySelector<HTMLElement>("a[aria-current]");
  focus?.focus({ preventScroll: true });
  if (!prior || (!target && !prior.toolbar)) return focus?.scrollIntoView?.({ block: "center", behavior: "instant" });
  if (list) list.scrollTop = prior.offset;
  if (prior.expanded) host.querySelector(".topic-setup")?.setAttribute("open", "");
  const offset = topicOffset(target, prior.top);
  const top = offset === undefined ? prior.y : scrollY + offset;
  const restore = () => scrollTo({ top: Math.max(0, top), behavior: "instant" });
  if (top || scrollY) restore();
  // A late footer can extend the scroll range below the last reward.
  const reached = scrollY;
  if (list && top > reached + 1) {
    void options.feedback.then(visible => {
      if (visible && document.activeElement === focus && scrollY === reached) restore();
    }, () => {});
  }
}

interface TopicControls {
  view?: "quests" | "choices";
  list: HTMLElement;
  picker: HTMLSelectElement;
  search: HTMLInputElement;
  scope: HTMLSelectElement;
  kind: HTMLSelectElement;
}

export function topicPosition(
  host: HTMLElement, options: TopicOptions, build: string, signal: AbortSignal, controls?: TopicControls,
  filters?: () => TopicView["filter"],
) {
  const selection = () => controls?.picker.value ?? options.query.get("set") ?? "";
  const save = (trigger?: HTMLElement, toolbar?: TopicView["toolbar"]) => {
    if (!topicActive(options.api, signal) || (trigger && !host.contains(trigger))) return;
    const selected = selection();
    const query = new URLSearchParams(controls ? undefined : options.query);
    if (toolbar) {
      // A visible row anchors translation reflow without changing the shared pick or taking focus.
      const header = headerHeight(host);
      if (scrollY) trigger = keyed(host).find(item => {
        const { top, height } = item.getBoundingClientRect();
        return height && top >= header && top < innerHeight;
      });
    } else if (controls) {
      const { search, scope, kind } = controls;
      if (controls.view) query.set("view", controls.view);
      const params = { q: search.value.trim(), scope: scope.value, kind: kind.value, pick: selected };
      for (const [key, value] of Object.entries(params)) if (value) query.set(key, value);
    } else if (selected && trigger?.closest(".collection-item") && query.has("pick")) {
      // A shared pick follows the article. Focus can return to any of its controls.
      const article = trigger.parentElement!.querySelector<HTMLElement>(".topic-article")!;
      query.set("pick", article.dataset.topicKey!);
      markCurrent(host, article);
    }
    options.write({
      id: options.topic, build, selected, y: scrollY, offset: controls?.list.scrollTop ?? 0,
      toolbar, focus: trigger?.dataset.topicKey, top: trigger?.getBoundingClientRect().top,
      expanded: host.querySelector<HTMLDetailsElement>(".topic-setup")?.open,
      filter: filters?.(),
    }, toolbar ? location.hash : topicHash(options.topic, query));
  };
  options.onPosition?.(locale => save(undefined, locale ? "language" : "library"));
  host.addEventListener("click", event => {
    if (!plainClick(event) || !(event.target instanceof Element)) return;
    const link = event.target.closest<HTMLAnchorElement>("a[data-topic-key]");
    if (!link) return;
    save(link);
    if (controls && link.dataset.acquisitionId) {
      event.preventDefault();
      options.openItem(link.hash, link.dataset.acquisitionId, build);
    }
  }, { signal });
  restoreTopicFocus(host, options, build, selection(), controls?.list);
  return save;
}
