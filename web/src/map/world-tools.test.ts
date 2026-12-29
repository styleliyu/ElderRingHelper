import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, expect, it } from "vitest";
import { testMap } from "./atlas-fixture.test-support";
import { mountWorldAtlas } from "./world-atlas";

let dispose: (() => void) | undefined;
afterEach(() => dispose?.());

function openTools() {
  const style = document.createElement("style");
  style.textContent = readFileSync(resolve(import.meta.dirname, "world-atlas.css"), "utf8");
  const root = document.createElement("div");
  document.body.append(style, root);
  dispose = mountWorldAtlas(root, { basemap: testMap, regions: [], select: () => {} });
  const controls = root.querySelector<HTMLDetailsElement>(".world-controls")!;
  const summary = controls.querySelector("summary")!;
  summary.focus();
  expect(document.activeElement).toBe(summary);
  summary.click();
  expect(controls.open).toBe(true);
  return controls;
}

it("lets the entire zoom readout target the disclosure summary", () => {
  const summary = openTools().querySelector("summary")!;
  const zoom = summary.querySelector("output")!;
  expect(summary.title).toMatch(/\S/);
  expect(summary.getAttribute("aria-label")).toContain(summary.title);
  expect(zoom.textContent).toMatch(/\d+×/);
  expect(summary.getAttribute("aria-label")).toContain(zoom.textContent);
  expect(getComputedStyle(zoom).pointerEvents).toBe("none");
  expect(getComputedStyle(summary).pointerEvents).toBe("auto");
});

it("keeps the zoom summary and each visible action at least 40px across", () => {
  const targets = openTools().querySelectorAll("summary, button:not([hidden])");
  expect(targets).toHaveLength(4);
  for (const target of targets) {
    const style = getComputedStyle(target);
    expect(parseFloat(style.minWidth)).toBeGreaterThanOrEqual(40);
    expect(parseFloat(style.minHeight)).toBeGreaterThanOrEqual(40);
  }
});
