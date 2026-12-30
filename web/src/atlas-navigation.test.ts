import { describe, expect, it, vi } from "vitest";
import { changeSearchScope, datasetContext, entryOwner, followAtlasLink, previousEntry, readingIndex, restoreAddress } from "./atlas-navigation";
import { resolveRoute } from "./router";

const entry = (hash: string) => {
  const { route } = resolveRoute(hash);
  if (route.kind !== "entry") throw Error("Expected an entry");
  return route;
};

describe("atlas navigation", () => {
  it("limits index returns to local reading pages", () => {
    for (const address of ["#/search?q=abc", "#/home", "?dataset=convergence#/saved", "#/compare",
      "#/dataset-comparisons/er%3Aweapon%3A9"]) {
      expect(readingIndex(address)?.address).toBe(address);
    }
    for (const address of [null, {}, "#/map", "#/entry/a", "https://example.com/#/search", "//example.org#/home",
      "#/settings", "#/feedback", "#/search-other"]) expect(readingIndex(address)).toBeUndefined();
  });

  it.each([0, 480])("stores the immediate index address and avoids a redundant top reset from %i", offset => {
    vi.stubGlobal("scrollY", offset);
    const source = new URL("/ui/?dataset=convergence#/saved", location.href);
    const link = document.createElement("a");
    link.href = new URL("?dataset=eldenring#/entry/er%3Aweapon%3A8", source).href;
    const pushState = vi.fn();
    const history = { state: {}, pushState } as unknown as History;
    const render = vi.fn();
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    link.onclick = event => followAtlasLink(event, source as unknown as Location, history,
      { selection: "convergence", owner: "convergence", hash: "#/search", position: null }, () => 3, render);
    link.click();
    expect(pushState.mock.lastCall![0].indexFrom).toBe("?dataset=convergence#/saved");
    expect(scroll).not.toHaveBeenCalled();
    render.mock.lastCall![0]?.();
    if (offset) expect(scroll).toHaveBeenCalledWith({ top: 0, behavior: "instant" });
    else expect(scroll).not.toHaveBeenCalled();
    scroll.mockRestore();
    vi.unstubAllGlobals();
  });

  it.each([
    ["?lang=zh", "", true],
    ["?dataset=eldenring&lang=en", "?lang=en", true],
    ["?dataset=convergence", "?dataset=convergence&lang=en", true],
    ["?dataset=eldenring&datasets=eldenring,convergence&lang=en", "?datasets=eldenring%2Cconvergence", true],
    ["?dataset=convergence&lang=en", "", false],
    ["?datasets=convergence,eldenring", "?dataset=eldenring&datasets=convergence,eldenring&lang=en", false],
    ["?dataset=eldenring&lang=zh", "?datasets=eldenring,convergence", false],
    ["?dataset=eldenring&ref=sky&lang=en", "?dataset=eldenring&ref=sea", false],
  ] as const)("checks the reading origin from %s to %s independently of language", (from, to, keep) => {
    const entry = "#/entry/er%3Aweapon%3A8?upgrade=4";
    const topic = "#/topic/collections?set=sky";
    const link = document.createElement("a");
    const pushState = vi.fn();
    const history = { state: {}, pushState } as unknown as History;
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const follow = (hash: string, next: string) => {
      const url = new URL("/ui/" + from + hash, location.href);
      link.href = new URL("/ui/" + to + next, url).href;
      link.onclick = event => followAtlasLink(event, url as unknown as Location, history,
        { selection: "eldenring", owner: "eldenring", hash: "#/search", position: null }, () => 1, vi.fn());
      link.click();
      expect(pushState.mock.lastCall![2]).toBe(link.href);
      return pushState.mock.lastCall![0];
    };
    expect(follow(entry, topic).topicFrom).toBe(keep ? entry : undefined);
    expect(follow("#/home", topic).topicFrom).toBe(keep ? "#/home" : undefined);
    expect(follow("#/homebrew", topic).topicFrom).toBeUndefined();
    expect(follow("#/topic/collections", topic).topicFrom).toBeUndefined();
    link.dataset.topicKey = topic;
    expect(follow("#/topic/collections", topic).topicFrom).toBe(keep ? "#/topic/collections" : undefined);
    expect(follow("#/topic/collections?set=wind", topic).topicFrom).toBe(keep ? "#/topic/collections?set=wind" : undefined);
    expect(follow("#/topic/collections-extra", topic).topicFrom).toBeUndefined();
    const quest = "#/topic/quest-choices?tab=items";
    const tabs = document.createElement("nav");
    tabs.className = "quest-tabs";
    tabs.append(link);
    expect(follow(quest, "#/topic/quest-choices").topicFrom).toBe(keep ? quest : undefined);
    expect(follow("#/saved", topic).topicFrom).toBeUndefined();
    link.className = "collection-journal__link";
    expect(follow("#/saved?view=topics", topic).topicFrom).toBe(keep ? "#/saved?view=topics" : undefined);
    expect(follow(topic, entry).acquisitionOrigin?.hash).toBe(keep ? topic : undefined);
    expect(follow(entry, "#/entry/er%3Aweapon%3A9").entryFrom).toBe(keep ? entry : undefined);
  });

  it("remembers the immediate article and configuration on the same library only", () => {
    const hash = "#/entry/er%3Aweapon%3A8?upgrade=9&anchor=section-weapon";
    const source = new URL("/ui/?dataset=eldenring" + hash, location.href);
    const link = document.createElement("a");
    const pushState = vi.fn();
    const history = { state: {}, pushState } as unknown as History;
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    link.onclick = event => {
      followAtlasLink(event, source as unknown as Location, history,
        { selection: "eldenring", owner: "eldenring", hash: "#/search?q=moon", position: null }, () => 5, vi.fn());
      event.preventDefault();
    };
    try {
      for (const owner of ["eldenring", "convergence"]) {
        link.href = new URL(`?dataset=${owner}#/entry/er%3Aweapon%3A9`, source).href;
        link.click();
        const state = pushState.mock.lastCall![0];
        expect(state.entryFrom).toBe(owner === "eldenring" ? hash : undefined);
        expect(previousEntry(state.entryFrom, owner, "er:weapon:9")).toBe(state.entryFrom);
        if (owner === "eldenring") expect(state.atlasOrigin.hash).toBe("#/search?q=moon");
      }
    } finally { scroll.mockRestore(); }
    for (const source of [null, {}, hash, "#/entry/b?entry_for=convergence", "#/map", "https://example.com/" + hash]) {
      expect(previousEntry(source, "eldenring", "er:weapon:8")).toBeUndefined();
    }
  });

  it.each([
    ["?dataset=convergence#/entry/er%3Aweapon%3A8", "convergence"],
    ["#/compare?l=er%3Aweapon%3A8&r=er%3Aweapon%3A9", undefined],
    ["?datasets=eldenring%2Cconvergence#/compare?l=er%3Aweapon%3A8&r=er%3Aweapon%3A9", undefined],
  ])("replaces a mobile library lookup when opening %s", (target, owner) => {
    const source = new URL("/ui/#/entry/er%3Aweapon%3A8?upgrade=9", location.href);
    const dialog = document.createElement("dialog");
    dialog.id = "lookup-1";
    dialog.className = "same-name-lookup";
    dialog.open = true;
    const link = document.createElement("a");
    link.href = new URL(target!, source).href;
    dialog.append(link);
    const replaceState = vi.fn();
    const pushState = vi.fn();
    const lookupFor = { href: source.href, id: dialog.id };
    const history = { state: { lookupFor }, replaceState, pushState } as unknown as History;
    const render = vi.fn();
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    let handled = false;
    dialog.onclick = event => {
      followAtlasLink(event, source as unknown as Location, history,
        { selection: "eldenring", owner: "eldenring", hash: "#/search", position: null }, () => 10, render);
      handled = event.defaultPrevented;
      event.preventDefault();
    };
    try {
      const click = (ctrlKey = false) => {
        const event = new MouseEvent("click", { button: 0, bubbles: true, ctrlKey, cancelable: true });
        link.dispatchEvent(event);
        return handled;
      };
      expect(click(true)).toBe(false);
      expect(replaceState).not.toHaveBeenCalled();
      expect(click()).toBe(true);
      expect(replaceState).toHaveBeenCalledOnce();
      const [state, , href] = replaceState.mock.calls[0]!;
      expect(href).toBe(link.href);
      expect(state.p10Navigation).toBe(10);
      expect(state.p10EntryDataset).toBe(owner);
      expect(state.lookupFor).toBeUndefined();
      expect(pushState).not.toHaveBeenCalled();
      expect(render).toHaveBeenCalledOnce();
      lookupFor.id = "another-reader";
      click();
      expect(replaceState).toHaveBeenCalledOnce();
    } finally { scroll.mockRestore(); }
  });

  it("keeps the owner when the base game is the second selected dataset", () => {
    const scope = datasetContext(new URLSearchParams("dataset=eldenring&datasets=convergence,eldenring"), []);
    expect(scope.ids).toEqual(["convergence", "eldenring"]);
    expect(scope.owner).toBe("eldenring");
    const link = restoreAddress(scope.ids, {
      selection: scope.selection, owner: "eldenring", hash: "#/search?q=sword&page.convergence=3", position: null,
    });
    const url = new URL(link, "https://example.invalid");
    expect(url.searchParams.get("dataset")).toBe("eldenring");
    expect(url.searchParams.get("datasets")).toBe("convergence,eldenring");
    expect(url.hash).toBe("#/search?q=sword&page.convergence=3");
  });

  it("rejects a mismatched origin instead of looking up a foreign entry ID", () => {
    const original = entry("#/entry/weapon%3A1?upgrade=4");
    const blocked = entry("#/entry/weapon%3A1?entry_for=convergence");
    expect(entryOwner(blocked, null, "eldenring")).toBe("convergence");
    expect(entryOwner(blocked, { p10EntryDataset: "eldenring" }, "eldenring")).toBe("convergence");
    expect(entryOwner(original, { p10EntryDataset: "base" }, "convergence")).toBe("eldenring");
  });

  it("clears only old pagination, group and implicit change filters on widening a search", () => {
    const query = new URLSearchParams("q=moon&scope=dlc&mod_diff=changed&page.convergence=3&sort=name_asc&show=convergence&offset=7&cursor=a");
    expect(changeSearchScope(query, ["convergence", "eldenring"], undefined, true)).toEqual({
      hash: "#/search?q=moon&scope=dlc&sort=name_asc", defaultDiff: false,
    });
    expect(changeSearchScope(query, ["convergence", "eldenring"], undefined, false).hash).toContain("mod_diff=changed");
    expect(query.get("cursor")).toBe("a");
  });

  it("retains the player's query but removes unsupported parameters in one guide", () => {
    const guide = { id: "clever-guide", label: "Clever", available: true, scope: "excerpt" } as const;
    const query = new URLSearchParams("q=spear&scope=dlc&mode=semantic&mod_diff=changed&stat_min=42");
    expect(changeSearchScope(query, [guide.id], guide, false).hash).toBe("#/search?q=spear");
  });

  it("keeps name search on a text guide and rejects ambiguous or disabled modes", () => {
    const guide = { id: "clever-guide", label: "Clever", available: true, scope: "excerpt" } as const;
    const switchToGuide = (mode: string) =>
      changeSearchScope(new URLSearchParams("q=spear&mode=" + mode), [guide.id], guide, false).hash;
    expect(switchToGuide("name")).toBe("#/search?q=spear&mode=name");
    for (const mode of ["visual", "name&mode=visual", "", "unknown"]) {
      expect(switchToGuide(mode)).toBe("#/search?q=spear");
    }
  });
});
