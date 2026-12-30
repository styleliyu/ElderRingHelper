import { afterEach, expect, it, vi } from "vitest";
import { restorePicker } from "./workshop-picker";

afterEach(() => document.body.replaceChildren());

it.each(["visible", "behind header", "below", "moved"])("restores a late picker only while relevant (%s)", state => {
  const picker = document.createElement("select");
  const other = document.createElement("button");
  document.body.append(picker, other);
  picker.style.scrollMarginTop = "64px";
  const top = state === "behind header" ? 10 : state === "below" ? innerHeight : 120;
  picker.getBoundingClientRect = () => new DOMRect(0, top, 200, 44);
  const reveal = picker.scrollIntoView = vi.fn();
  if (state === "moved") other.focus();
  const previous = document.activeElement;
  restorePicker(picker);
  expect(document.activeElement).toBe(state === "visible" ? picker : previous);
  expect(reveal).toHaveBeenCalledTimes(Number(state === "visible"));
});
