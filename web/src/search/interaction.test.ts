import { expect, it, vi } from "vitest";
import { guardPendingRows, onSearchInput } from "./interaction";

it("waits for composition to finish and preserves an existing filter on cancellation", () => {
  const input = document.createElement("input");
  const signal = new AbortController();
  const run = vi.fn(() => input.value);
  onSearchInput(input, run, signal.signal);
  input.value = "月";
  input.dispatchEvent(new Event("input"));
  for (const text of ["月", "月隐"]) {
    input.dispatchEvent(new CompositionEvent("compositionstart"));
    input.value = "月yin";
    input.dispatchEvent(new InputEvent("input", { isComposing: true }));
    input.value = text;
    input.dispatchEvent(new InputEvent("input", { isComposing: true }));
    expect(run).toHaveBeenCalledOnce();
    input.dispatchEvent(new CompositionEvent("compositionend"));
  }
  expect(run).toHaveBeenCalledTimes(2);
  expect(run).toHaveLastReturnedWith("月隐");
  signal.abort();
  input.dispatchEvent(new Event("input"));
  expect(run).toHaveBeenCalledTimes(2);
});

it("blocks a tap that started on a loading row without blocking normal taps or the refresh button", () => {
  const host = document.createElement("section");
  const group = document.createElement("div");
  const reload = document.createElement("button");
  const rows = document.createElement("ul");
  host.append(group);
  group.append(reload, rows);
  guardPendingRows(host);
  const touch = (target: HTMLElement, pending: boolean) => {
    rows.toggleAttribute("inert", pending);
    target.dispatchEvent(new Event("touchstart", { bubbles: true }));
    rows.removeAttribute("inert");
    const end = new Event("touchend", { bubbles: true, cancelable: true });
    target.dispatchEvent(end);
    return end.defaultPrevented;
  };
  expect(touch(group, true)).toBe(true);
  expect(touch(group, false)).toBe(false);
  expect(touch(reload, true)).toBe(false);
});
