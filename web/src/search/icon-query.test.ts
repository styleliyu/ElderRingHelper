import { afterEach, expect, it, vi } from "vitest";
import { entryHash } from "../router";
import { CropReview } from "./icon-query";
import { verifiedCropItem } from "./icon-saved";
import type { VisualEntry, VisualResponse } from "./visual";

const item = { id: "er:goods:123", type: "material", name: "果实" };
const base = "eldenring";
const peer = "convergence";
const scope = { current: () => true };

function setupReview() {
  const dialog = document.createElement("dialog");
  document.body.append(dialog);
  const review = new CropReview(vi.fn());
  review.key = "8,4,48";
  const selected = () => review.records.get(review.key)?.pick;
  function render(query: string, entries: VisualEntry[] = [item], owner = base, build = "one") {
    const data: VisualResponse = { dataset_id: owner, build_id: build, cards: entries.length
      ? [{ thumbnail: "/thumb.webp", match: "strong", entries }] : [] };
    const host = document.createElement("section");
    for (const entry of entries) {
      const link = document.createElement("a");
      link.className = "visual-entry";
      link.href = "?dataset=" + owner + entryHash(entry.id);
      host.append(link);
    }
    dialog.replaceChildren(host);
    review.remember(host, data, query);
    return host.querySelector("button");
  }
  render("")!.click();
  const first = selected()!;
  expect(verifiedCropItem(review, review.key, first, scope)?.id).toBe(item.id);
  return { review, render, selected, first, dialog };
}

afterEach(() => document.body.replaceChildren());

it("restores a confirmed pick only after checking the same crop and entry in the original library", () => {
  const { review, render, selected, first } = setupReview();
  const key = review.key;
  review.key = "60,4,48";
  render("")!.click();
  const other = selected();
  review.key = key;
  review.restart("果");
  expect(selected()).toBeUndefined();
  expect(verifiedCropItem(review, key, first, scope)).toBeUndefined();
  expect(render("果", [item], peer)!.ariaPressed).toBe("false");
  expect(selected()).toBeUndefined();
  expect(render("果")!.ariaPressed).toBe("true");
  expect(selected()).toBe(first);
  review.restart("不匹配");
  render("不匹配", []);
  expect(selected()).toBeUndefined();
  expect(verifiedCropItem(review, key, first, scope)).toBeUndefined();
  review.restart("");
  expect(render("")!.ariaPressed).toBe("true");
  expect(verifiedCropItem(review, key, first, scope)?.owner).toBe(base);
  expect(review.records.get("60,4,48")?.pick).toBe(other);
});

it.each(["version", "name", "type", "conflict", "library", "crop", "manual"])(
  "never restores a stale screenshot choice after a %s change", reason => {
    const { review, render, selected, first, dialog } = setupReview();
    review.restart("果");
    if (reason === "library") review.clear(base);
    if (reason === "crop") review.forget(review.key, dialog);
    if (reason === "manual") {
      const button = render("果", [item], peer)!;
      button.click();
      expect(selected()?.owner).toBe(peer);
      button.click();
    }
    const alternate = { ...item, name: "其他" };
    const rows = reason === "name" ? [alternate] : reason === "type" ? [{ ...item, type: "item" }]
      : reason === "conflict" ? [item, alternate] : [item];
    render("果", rows, base, reason === "version" ? "two" : "one");
    expect(selected()).toBeUndefined();
    expect(verifiedCropItem(review, review.key, first, scope)).toBeUndefined();
    review.restart("");
    expect(render("")!.ariaPressed).toBe("false");
  },
);
