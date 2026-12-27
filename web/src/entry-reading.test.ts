import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fixtureEntryDetail } from "./api/fixtures";
import { readAcquisitionOrigin } from "./atlas-navigation";
import { panelHistory, rememberReading } from "./entry-reading";
import { entryHash } from "./router";

const owner = "eldenring";
const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
const id = detail.entry.entity_id;
const path = "/ui/" + entryHash(id);
const view = {
  open: true, axis: "growth", attribute: "dexterity", metric: "scaling_coefficients", pinned: "3",
} as const;
let host: HTMLElement;

beforeEach(() => {
  host = document.createElement("main");
  document.body.append(host);
  history.replaceState({ unrelated: true }, "", path);
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
afterEach(() => {
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/#/home");
  vi.restoreAllMocks();
});

describe("restoring the same reading session", () => {
  it("scopes independent panels to owner, build and article without overwriting other history", () => {
    const panel = panelHistory(host, owner, "a", id, history, location);
    panel.write("matrix", view);
    const relations = { position: { center: id, type: "serves", mode: "list", depth: 2, page: 1 } as const, trail: [] };
    panel.write("relations", relations);
    expect(panel.read("matrix")).toEqual(view);
    expect(panel.read("relations")).toEqual(relations);
    expect(history.state.unrelated).toBe(true);
    for (const [dataset, version, entry] of [["other", "a", id], [owner, "b", id], [owner, "a", "another"]] as const) {
      expect(panelHistory(host, dataset, version, entry, history, location).read("matrix")).toBeUndefined();
    }
    const replace = vi.spyOn(history, "replaceState");
    panel.write("matrix", { ...view });
    expect(replace).not.toHaveBeenCalled();
    host.remove();
    panel.write("matrix", { ...view, open: false });
    expect(replace).not.toHaveBeenCalled();
  });

  it.each(["/ui/#/map", "/ui/?dataset=another" + entryHash(id), "/ui/#/entry/other"])("ignores late updates after %s", url => {
    const panel = panelHistory(host, owner, "a", id, history, location);
    const position = rememberReading(host, owner, detail, history, location);
    history.replaceState({}, "", url);
    panel.write("matrix", view);
    position.save();
    position.dispose();
    expect(history.state).toEqual({});
  });

  it("replays dependent encounter choices, method expansion and linked focus, leaving quest stages to quest navigation", () => {
    host.innerHTML = `<div class="detail-sections">
      <details id="boss"><summary>Boss</summary><div class="enemy-controls">
        <select><option>a</option><option>b</option></select><select><option>one</option></select>
      </div></details>
      <details id="story" data-section-kind="questline"><summary>Quest</summary></details>
      <div id="clues"><div class="acquisition-filter"><select><option></option><option>pickup</option></select></div>
      <button class="acquisition-more-toggle" aria-expanded="false"></button><a href="#/entry/next">read</a></div>
    </div>`;
    const first = host.querySelector("select")!;
    first.onchange = () => { first.nextElementSibling!.innerHTML = "<option>one</option><option>two</option>"; };
    const more = host.querySelector("button")!;
    more.onclick = () => more.setAttribute("aria-expanded", "true");
    const old = { owner, entity: id, build: detail.build_id, y: 0, open: ["boss", "story"],
      enemy: ["b", "two"], acquisition: { method: "pickup", expanded: true }, focus: "#/entry/next" };
    history.replaceState({ reading: old }, "", path);
    const position = rememberReading(host, owner, detail, history, location);
    expect([...host.querySelectorAll("select")].map(select => select.value)).toEqual(["b", "two", "pickup"]);
    expect(more.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement).toBe(host.querySelector("a"));
    position.save();
    expect(history.state.reading).toMatchObject({ ...old, open: ["boss"] });
    position.dispose();
  });

  it("waits for the original asynchronous section when an earlier section links to the same stage", async () => {
    host.innerHTML = `<div class="detail-sections"><div id="item"><a href="#/entry/stage">Item</a></div>
      <section id="reward"><a href="#/entry/stage">Branch</a><a href="#/entry/stage"><span>Reward</span></a></section></div>`;
    const position = rememberReading(host, owner, detail, history, location);
    const link = host.querySelectorAll("a")[2]!;
    link.onclick = event => event.preventDefault();
    link.querySelector("span")!.click();
    position.dispose();
    const rewards = host.querySelector("section")!;
    rewards.remove();
    const next = rememberReading(host, owner, detail, history, location);
    expect(document.activeElement).toBe(document.body);
    host.querySelector(".detail-sections")!.append(rewards);
    await vi.waitFor(() => expect(document.activeElement).toBe(link));
    next.dispose();
  });

  it("does not restore a disclosure from a different release", () => {
    host.innerHTML = '<div class="detail-sections"><details id="a"></details></div>';
    history.replaceState({ reading: { owner, entity: id, build: "old", y: 0, open: ["a"] } }, "", path);
    const position = rememberReading(host, owner, detail, history, location);
    expect(host.querySelector("details")!.open).toBe(false);
    position.dispose();
  });

  it("accepts a return to the owning map or source entry only", () => {
    for (const hash of ["#/map?region=North", entryHash("er:creature:2")]) {
      expect(readAcquisitionOrigin({ hash, owner }, owner)?.hash).toEqual(hash);
      expect(readAcquisitionOrigin({ hash, owner }, "another")).toBeUndefined();
    }
    for (const hash of ["#/home", "#/search", "https://example.test/#/map", "javascript:void(0)"]) {
      expect(readAcquisitionOrigin({ hash, owner }, owner)).toBeUndefined();
    }
  });
});
