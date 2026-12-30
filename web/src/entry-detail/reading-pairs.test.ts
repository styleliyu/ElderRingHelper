import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { followAtlasLink } from "../atlas-navigation";
import {
  discardReadingReturn, prepareReadingReturn, readingDeparture, readingReturnHref, registerReadingLink, takeReadingReturn,
} from "./reading-pairs";
import type { ReadingResume } from "./world-reading";

const api = {} as ApiClient;
const path = "/ui/?dataset=eldenring#/entry/er%3Aweapon%3A9060000";
const destination = "/ui/?dataset=onimusha-guide#/entry/er%3Aweapon%3Aonimusha-guide-buraitou";
const side = (dataset: string, id: string) => ({ dataset, id, edition: "1", build: "test", version: "1", query: "", stat: "" });
const resume: ReadingResume = {
  pair: [side("eldenring", "er:weapon:9060000"), side("onimusha-guide", "er:weapon:onimusha-guide-buraitou")],
  selected: ["eldenring"], sourceQuery: "", favorite: false, target: { basis: "手选" }, panelTop: 0, listTop: 0,
  view: { swapped: true, heading: 1, expanded: ["attack"], top: 80, left: 0, panelTop: 0, dialogTop: 0 },
};

function depart(mobile: boolean) {
  const dialog = document.createElement("dialog");
  dialog.className = "same-name-lookup";
  dialog.id = "lookup-1";
  dialog.open = true;
  const link = document.createElement("a");
  link.href = destination;
  dialog.append(link);
  document.body.append(dialog);
  const lookupFor = mobile ? { href: new URL(path, location.href).href, id: dialog.id } : undefined;
  const origin = { p10Navigation: 5, lookupFor };
  history.replaceState(origin, "", path);
  const push = vi.spyOn(history, "pushState");
  registerReadingLink(api, link, () => resume);
  link.onclick = event => followAtlasLink(event, location, history,
    { selection: "eldenring", owner: "eldenring", hash: "#/search", position: null }, () => 6, () => {}, readingDeparture);
  link.click();
  expect(push).toHaveBeenCalledOnce();
  expect(history.state.p10Navigation).toBe(6);
  expect(JSON.stringify(history.state)).not.toContain("手选");
  expect(readingReturnHref(api)).toContain("er%3Aweapon%3A9060000");
  dialog.remove();
  return origin;
}

afterEach(() => {
  discardReadingReturn(api);
  document.body.replaceChildren();
  vi.restoreAllMocks();
  history.replaceState(null, "", "/ui/");
});

it.each([true, false])("rechecks the original pair before each synchronous traversal (sheet %s)", mobile => {
  const state = depart(mobile);
  for (let i = 0; i < 2; i++) {
    history.replaceState(state, "", path);
    prepareReadingReturn(api);
    expect(readingReturnHref(api)).toBeUndefined();
    const trip = takeReadingReturn(api)!;
    expect(trip.sheet).toBe(state.lookupFor?.id);
    expect(trip.resume).toBe(resume);
    expect(takeReadingReturn(api)).toBeUndefined();
    trip.finish(true);
    expect(trip.request.signal.aborted).toBe(true);
    history.replaceState({ p10Navigation: 6 }, "", destination);
    prepareReadingReturn(api);
    expect(readingReturnHref(api)).toContain("er%3Aweapon%3A9060000");
  }
});

it.each(["id", "href", "preview", "unrelated", "intent", "failed", "closed"])(
  "does not reopen a stale or interrupted reading (%s)", reason => {
    const state = depart(true);
    const back = vi.spyOn(history, "back").mockImplementation(() => {});
    const marker = { ...state.lookupFor! };
    if (reason === "id") marker.id += "-different";
    if (reason === "href") marker.href += "&upgrade=3";
    history.replaceState({ lookupFor: marker, p10Navigation: reason === "unrelated" ? 8 : 5,
      previewFor: reason === "preview" ? marker.href : undefined }, "", path);
    prepareReadingReturn(api);
    if (reason === "intent") window.dispatchEvent(new Event("pointerdown"));
    if (reason === "failed" || reason === "closed") {
      takeReadingReturn(api)!.finish(reason === "closed");
      if (reason === "closed") discardReadingReturn(api);
    }
    expect(takeReadingReturn(api)).toBeUndefined();
    expect(back).toHaveBeenCalledTimes(reason === "intent" || reason === "failed" ? 1 : 0);
    history.replaceState({ p10Navigation: 6 }, "", destination);
    prepareReadingReturn(api);
    expect(readingReturnHref(api)).toBeUndefined();
  },
);

it("cancels a slow return on Forward and accepts only the new check on Back", () => {
  const state = depart(true);
  const back = vi.spyOn(history, "back").mockImplementation(() => {});
  history.replaceState(state, "", path);
  prepareReadingReturn(api);
  const first = takeReadingReturn(api)!;
  history.replaceState({ p10Navigation: 6 }, "", destination);
  prepareReadingReturn(api);
  expect(first.request.signal.aborted).toBe(true);
  history.replaceState(state, "", path);
  prepareReadingReturn(api);
  const next = takeReadingReturn(api)!;
  first.finish(false);
  expect(back).not.toHaveBeenCalled();
  expect(next.request.signal.aborted).toBe(false);
  next.finish(true);
  expect(back).not.toHaveBeenCalled();
});
