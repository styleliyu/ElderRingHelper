import { afterEach, expect, it, vi } from "vitest";
import { modList, modPageSelect } from "./mod-list";

const cleanup: (() => void)[] = [];
function mount(build = "a", current = () => true) {
  const page = modList("mod-changes", "改动");
  cleanup.push(page.dispose);
  const nav = document.createElement("nav");
  const select = modPageSelect(3, 1, vi.fn());
  const next = document.createElement("button");
  next.textContent = "下一页";
  nav.append(select, next);
  const row = document.createElement("a");
  row.href = "#/entry/er:weapon:1";
  const read = vi.fn();
  page.position(nav, current, build)(row, "weapon:1", read);
  page.root.append(page.results);
  document.body.replaceChildren(page.root);
  page.show("", row, nav);
  return { page, select, next, row, read };
}

afterEach(() => {
  for (const dispose of cleanup.splice(0)) dispose();
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/");
  vi.unstubAllGlobals();
});

it.each(["select", "next"] as const)("returns to the initiating %s and restores the destination row on Forward", key => {
  const frames: FrameRequestCallback[] = [];
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => frames.push(callback));
  vi.stubGlobal("scrollBy", vi.fn());
  vi.stubGlobal("scrollTo", vi.fn());
  history.replaceState(null, "", "/ui/");
  const page = mount();
  page[key].dispatchEvent(new Event(key === "select" ? "change" : "click"));
  const origin = history.state;
  history.replaceState(null, "", "#/mod-changes?offset=24");
  const nextPage = mount();
  nextPage.page.loading(true);
  nextPage.page.show("", nextPage.row);
  expect(document.activeElement).toBe(nextPage.row);
  const destination = history.state;
  history.replaceState(origin, "", "/ui/");
  const previous = mount();
  frames.splice(0).forEach(render => render(0));
  expect(document.activeElement).toBe(previous[key]);
  history.replaceState(destination, "", "#/mod-changes?offset=24");
  const forward = mount();
  frames.splice(0).forEach(render => render(0));
  expect(document.activeElement).toBe(forward.row);
});

it("ignores modified clicks, changed links, another build and movement during a late response", () => {
  const frames: FrameRequestCallback[] = [];
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => frames.push(callback));
  const { next, row, read } = mount();
  row.addEventListener("click", event => event.preventDefault());
  row.dispatchEvent(new MouseEvent("click", { ctrlKey: true, cancelable: true }));
  expect(read).not.toHaveBeenCalled();
  expect(history.state?.modPosition).toBeUndefined();
  row.href = "#/entry/er:weapon:2";
  row.click();
  expect(read).not.toHaveBeenCalled();
  next.click();
  mount("other");
  expect(frames).toHaveLength(0);
  const current = mount();
  expect(frames).toHaveLength(1);
  current.select.focus();
  window.dispatchEvent(new Event("wheel"));
  frames[0]!(0);
  expect(document.activeElement).toBe(current.select);
});
