import { describe, expect, it } from "vitest";

import { createStatePanel } from "./state-panel";
import { viewStateFixtures } from "../fixtures/view-states";

describe("state panel", () => {
  it("keeps loading, empty, error and restricted states distinguishable", () => {
    const kinds = viewStateFixtures.map((fixture) => createStatePanel(fixture).dataset.state);
    expect(kinds).toEqual(["loading", "empty", "error", "restricted"]);
  });

  it("uses text nodes for untrusted messages", () => {
    const panel = createStatePanel({
      kind: "error",
      title: "bad",
      message: "<img src=x onerror=alert(1)>",
    });
    expect(panel.querySelector("img")).toBeNull();
    expect(panel.textContent).toContain("<img src=x onerror=alert(1)>");
  });

  it("announces loading without treating it as a failure", () => {
    const panel = createStatePanel(viewStateFixtures[0]!);
    expect(panel.getAttribute("aria-live")).toBe("polite");
    expect(panel.getAttribute("aria-busy")).toBe("true");
  });

  it("keeps a single-line progress announcement free of empty body text", () => {
    const panel = createStatePanel({ kind: "loading", title: "正在整理词条" });
    expect(panel.querySelector("h2")?.textContent).toBe("正在整理词条");
    expect(panel.querySelector("p")).toBeNull();
  });
});
