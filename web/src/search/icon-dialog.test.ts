import { expect, it, vi } from "vitest";
import { iconSearchButton, matchesImageHeader, squareCrop } from "./icon-dialog";

it("keeps a square inside the source for reverse drags and edge overflow", () => {
  expect(squareCrop({ x: 110, y: 20 }, { x: -100, y: 120 }, 150, 100))
    .toEqual({ x: 10, y: 0, size: 100 });
  expect(squareCrop({ x: 80, y: 60 }, { x: 50, y: 50 }, 100, 100))
    .toEqual({ x: 50, y: 30, size: 30 });
});

it("does not send any image when opening the chooser or dropping a non-image", async () => {
  const search = vi.fn();
  const trigger = iconSearchButton(search, "eldenring", () => ({}));
  document.body.append(trigger);
  try {
    trigger.click();
    const dialog = trigger.nextElementSibling as HTMLDialogElement;
    const event = new Event("drop", { cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { files: [new File(["bad"], "test.txt", { type: "text/plain" })] } });
    dialog.dispatchEvent(event);
    expect(dialog.querySelector("[role=status]")?.textContent).toContain("无法读取");
    expect(search).not.toHaveBeenCalled();
    dialog.dispatchEvent(new Event("close"));
  } finally { trigger.remove(); }
});

it("uses only the source entity for similar icons and aborts on close", async () => {
  const search = vi.fn().mockResolvedValue({ dataset_id: "eldenring", cards: [] });
  const trigger = iconSearchButton(search, "eldenring", () => ({ entity_id: "one" }), true);
  document.body.append(trigger);
  try {
    trigger.click();
    const dialog = trigger.nextElementSibling as HTMLDialogElement;
    expect(dialog.querySelector("input")).toBeNull();
    expect(JSON.stringify(search.mock.calls[0]![0])).toBe('{"entity_id":"one"}');
    dialog.dispatchEvent(new Event("close"));
    expect(search.mock.calls[0]![1].aborted).toBe(true);
  } finally { trigger.remove(); }
});

it("requires matching signatures for all three image formats", () => {
  const png = Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10);
  const jpeg = Uint8Array.of(255, 216, 255);
  const webp = Uint8Array.of(82, 73, 70, 70, 0, 0, 0, 0, 87, 69, 66, 80);
  expect(matchesImageHeader("image/png", png)).toBe(true);
  expect(matchesImageHeader("image/jpeg", jpeg)).toBe(true);
  expect(matchesImageHeader("image/webp", webp)).toBe(true);
  expect(matchesImageHeader("image/webp", webp.slice(0, 11))).toBe(false);
  expect(matchesImageHeader("image/png", jpeg)).toBe(false);
  expect(matchesImageHeader("image/svg+xml", png)).toBe(false);
});

it("rejects a selection above 2 MiB before reading it", () => {
  const trigger = iconSearchButton(vi.fn(), "eldenring", () => ({}));
  document.body.append(trigger);
  try {
    trigger.click();
    const dialog = trigger.nextElementSibling as HTMLDialogElement;
    const event = new Event("drop", { cancelable: true });
    const file = { type: "image/png", size: 2097153, slice: vi.fn() };
    Object.defineProperty(event, "dataTransfer", { value: { files: [file] } });
    dialog.dispatchEvent(event);
    expect(file.slice).not.toHaveBeenCalled();
    expect(dialog.querySelector("[role=status]")?.textContent).toContain("无法读取");
    dialog.dispatchEvent(new Event("close"));
  } finally { trigger.remove(); }
});
