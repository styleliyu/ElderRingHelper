import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DatasetChoice, EntrySuggestions } from "../api/types";
import { setLocale } from "../i18n";
import { attachSuggestions } from "./suggestions";
import { createSearchForm } from "./filters";
import { parseSearchState } from "./state";

const entries = ["eldenring", "clever-guide", "foreign"].map(dataset => ({
  dataset, id: "er:weapon:moon", name: "月", name_en: "Moon", type: "weapon",
}));
const result = { items: entries, unavailable: [] };

function setup(
  suggestions = vi.fn(async (_text: string, _ids: string[], _signal: AbortSignal): Promise<EntrySuggestions> => result),
  registry: DatasetChoice[] = ["clever-guide", "eldenring"].map(id => ({ id, available: true, label: id, scope: "excerpt" })),
) {
  const form = createSearchForm(parseSearchState(new URLSearchParams()));
  document.body.append(form);
  const ids = registry.map(choice => choice.id);
  const close = attachSuggestions(form, { suggestions }, ids, () => registry);
  const input = form.querySelector<HTMLInputElement>("input[name=query]")!;
  const type = (text: string) => {
    input.focus(); input.value = text; input.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const press = (key: string, init?: KeyboardEventInit) => input.dispatchEvent(
    new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init }));
  const options = () => [...form.querySelectorAll<HTMLAnchorElement>(".suggestions a")];
  return { input, type, press, options, form, close, suggestions };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("entry suggestions", () => {
  it("keeps ten equal-name matches in server order with the right language, release and destination", async () => {
    setLocale("en", false);
    const ids = ["eldenring", "convergence", "the-hollow-throne", "reforged-guide", "onimusha-guide",
      "clever-guide", "graceborne-guide", "golden-age-guide", "erte-guide", "age-of-night-guide"];
    const registry: DatasetChoice[] = ids.map(id => ({ id, label: id, available: true, scope: "excerpt" }));
    registry[8]!.label_en = "Elden Ring Tainted Edition (ERTE)";
    registry[8]!.version = "erte-notes-2026-12-26.1";
    registry[8]!.release = { game: "eldenring", dataset: "age-of-night-guide", release: "other-dataset-release" };
    registry[9]!.label_en = "The Age of Night";
    registry[9]!.version = "1.5.0-guide-2026-12-26.1";
    const { suggestions, type, press, input, options, close } = setup(undefined, registry);
    const ordered = [ids[1]!, ids[0]!, ...ids.slice(2)];
    suggestions.mockResolvedValueOnce({ items: ordered.map(dataset => ({ ...entries[0]!, dataset })), unavailable: [] });
    type("moon"); await vi.advanceTimersByTimeAsync(200);
    expect(suggestions).toHaveBeenCalledExactlyOnceWith("moon", ids, expect.any(AbortSignal));
    const rows = options();
    expect(rows.map(row => new URL(row.href).searchParams.get("dataset") || "eldenring")).toEqual(ordered);
    expect(rows[8]!.getAttribute("aria-label")).toContain("Moon · ERTE");
    expect(rows[8]!.querySelector(".suggestions__edition")).toBeNull();
    expect(rows[8]!.textContent).not.toContain("2026-12-26.1");
    expect(rows[8]!.textContent).not.toContain("other-dataset-release");
    expect(rows[9]!.getAttribute("aria-label")).toContain("The Age of Night · 1.5.0");
    expect(rows[9]!.querySelector(".suggestions__edition")?.textContent).toBe("1.5.0");
    expect(rows[9]!.textContent).not.toContain("2026-12-26.1");
    for (const row of rows.slice(8)) {
      expect(row.getAttribute("aria-label")).not.toMatch(/2026-12-26|other-dataset-release/);
      expect(row.textContent).not.toContain("2026-12-26");
    }
    expect(new URL(rows[9]!.href).searchParams.get("datasets")).toBe(ids.join(","));
    expect(new URL(rows[9]!.href).searchParams.get("lang")).toBe("en");
    expect(press("End")).toBe(true);
    expect(press("ArrowDown")).toBe(false);
    expect(press("End")).toBe(false);
    expect(input.getAttribute("aria-activedescendant")).toBe(rows[9]!.id);
    expect(press("Home")).toBe(false);
    expect(input.getAttribute("aria-activedescendant")).toBe(rows[0]!.id);
    press("ArrowUp");
    expect(press("Enter")).toBe(true);
    press("ArrowUp");
    const open = vi.fn((event: Event) => event.preventDefault());
    rows[9]!.addEventListener("click", open);
    expect(press("Enter")).toBe(false);
    expect(open).toHaveBeenCalledOnce();
    close();
  });

  it("caps smaller selections at eight distinct entries and never borrows a different dataset's image", async () => {
    const { suggestions, type, form, options, close } = setup();
    const image = (id: string) => {
      const file = { url: `/datasets/${id}/media/entry-images/build/icon.webp`, width: 64, height: 64 };
      return { thumbnail: file, detail: file };
    };
    const rows = Array.from({ length: 9 }, (_, index) => ({
      ...entries[1]!, id: "er:weapon:" + index, hint: "同名区分 " + index, image: image(index ? "clever-guide" : "erte-guide"),
    }));
    suggestions.mockResolvedValueOnce({ items: [entries[0]!, rows[0]!, ...rows], unavailable: ["eldenring"] });
    type("月");
    window.dispatchEvent(new HashChangeEvent("hashchange", { newURL: location.href }));
    await vi.advanceTimersByTimeAsync(200);
    expect(suggestions).toHaveBeenCalledOnce();
    expect(options()).toHaveLength(8);
    expect(options()[0]!.querySelector("img")).toBeNull();
    expect(options()[1]!.querySelector("img")?.src).toContain("/datasets/clever-guide/");
    expect(options()[1]!.textContent).toContain("同名区分 1");
    expect(form.querySelector(".suggestions__status.is-unavailable")?.textContent).toContain("部分资料库暂不可用");
    close();
  });

  it("cancels a scheduled jump on Escape, ignores IME events and does not query after focus leaves", async () => {
    const { input, type, press, suggestions, close } = setup();
    type("月");
    expect(press("Escape")).toBe(false);
    expect(input.value).toBe("月");
    await vi.advanceTimersByTimeAsync(200);
    input.dispatchEvent(new InputEvent("input", { bubbles: true, isComposing: true }));
    await vi.advanceTimersByTimeAsync(200);
    input.dispatchEvent(new Event("compositionstart"));
    input.blur();
    input.dispatchEvent(new Event("compositionend"));
    await vi.advanceTimersByTimeAsync(200);
    expect(suggestions).not.toHaveBeenCalled();
    type("moon"); await vi.advanceTimersByTimeAsync(200);
    expect(press("ArrowDown", { keyCode: 229 })).toBe(true);
    expect(press("ArrowDown", { isComposing: true })).toBe(true);
    expect(input.getAttribute("aria-activedescendant")).toBeNull();
    close();
    expect(input.hasAttribute("aria-controls")).toBe(false);
  });

  it.each(["visual", "blur", "popstate", "hashchange", "pagehide", "submit", "reset", "dispose"])(
    "ignores an in-flight response after %s even if the original input regains focus", async action => {
      const { input, type, options, close, suggestions, form } = setup();
      let finish!: (response: EntrySuggestions) => void;
      suggestions.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
      type("moon"); await vi.advanceTimersByTimeAsync(200);
      if (action === "visual") {
        form.dispatchEvent(new Event("enablevisual"));
        const mode = form.querySelector<HTMLSelectElement>("[name=mode]")!;
        mode.value = "visual";
        mode.dispatchEvent(new Event("change", { bubbles: true }));
      } else if (action === "blur") {
        input.blur();
        input.focus();
      } else if (action === "dispose") close();
      else if (action === "submit" || action === "reset") form.dispatchEvent(new Event(action));
      else if (action === "pagehide") window.dispatchEvent(new Event(action));
      else {
        const original = location.href;
        history.replaceState(null, "", "#/saved");
        window.dispatchEvent(new Event(action));
        history.replaceState(null, "", original);
      }
      expect(suggestions.mock.calls[0]![2].aborted).toBe(true);
      finish(result);
      await Promise.resolve();
      expect(options()).toHaveLength(0);
      expect(input.hasAttribute("aria-activedescendant")).toBe(false);
      close();
    },
  );

  it("keeps the combobox active through middle click and clears focused options only once", async () => {
    const { input, type, options, close } = setup();
    type("月");
    await vi.advanceTimersByTimeAsync(200);
    const entry = options()[0]!;
    for (const type of ["mousedown", "auxclick", "contextmenu"]) {
      const event = new MouseEvent(type, { button: type === "contextmenu" ? 2 : 1, bubbles: true, cancelable: true });
      entry.dispatchEvent(event);
      expect(event.defaultPrevented).toBe(type === "mousedown");
    }
    expect(document.activeElement).toBe(input);
    const list = entry.parentElement!;
    const clear = list.replaceChildren.bind(list);
    const remove = vi.spyOn(list, "replaceChildren").mockImplementationOnce(() => {
      entry.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
      clear();
    });
    input.blur();
    expect(remove).toHaveBeenCalledOnce();
    expect(options()).toHaveLength(0);
    close();
  });

  it("does not search during composition or punctuation and allows Enter to submit before selecting", async () => {
    const { input, type, press, options, close, suggestions } = setup();
    type("    ！/…");
    await vi.advanceTimersByTimeAsync(200);
    input.dispatchEvent(new Event("compositionstart"));
    type("月");
    await vi.advanceTimersByTimeAsync(200);
    expect(suggestions).not.toHaveBeenCalled();
    input.dispatchEvent(new Event("compositionend"));
    await vi.advanceTimersByTimeAsync(200);
    expect(suggestions).toHaveBeenCalledExactlyOnceWith("月", ["clever-guide", "eldenring"], expect.any(AbortSignal));
    expect(options()).toHaveLength(2);
    expect(input.getAttribute("aria-expanded")).toBe("true");
    expect(press("Enter")).toBe(true);
    expect(press("ArrowDown")).toBe(false);
    expect(input.getAttribute("aria-activedescendant")).toBe(options()[0]!.id);
    const open = vi.fn((event: Event) => event.preventDefault());
    options()[0]!.addEventListener("click", open);
    expect(press("Enter")).toBe(false);
    expect(open).toHaveBeenCalledOnce();
    expect(new URL(options()[0]!.href).searchParams.get("dataset")).toBe("eldenring");
    expect(new URL(options()[1]!.href).searchParams.get("dataset")).toBe("clever-guide");
    expect(new URL(options()[1]!.href).searchParams.get("datasets")).toBe("clever-guide,eldenring");
    press("Escape");
    expect(input.value).toBe("月");
    expect(input.getAttribute("aria-expanded")).toBe("false");
    close();
  });

  it("cancels obsolete requests and never repaints after a filter change or disposal", async () => {
    const { input, type, options, close, suggestions, form } = setup();
    let complete!: (r: EntrySuggestions) => void;
    suggestions.mockImplementationOnce(() => new Promise(resolve => { complete = resolve; }));
    type("m"); await vi.advanceTimersByTimeAsync(200);
    type("moon"); await vi.advanceTimersByTimeAsync(200);
    expect(suggestions.mock.calls[0]![2].aborted).toBe(true);
    expect(options()).toHaveLength(2);
    complete({ items: [], unavailable: [] });
    await Promise.resolve();
    expect(options()).toHaveLength(2);
    form.dispatchEvent(new Event("filterschange"));
    expect(options()).toHaveLength(0);
    type("new"); close();
    await vi.advanceTimersByTimeAsync(200);
    expect(suggestions).toHaveBeenCalledTimes(2);
    expect(input.getAttribute("aria-activedescendant")).toBeNull();
  });

  it("ignores a failed suggestion service and does not repurpose a visual search", async () => {
    const { type, options, suggestions, form, close } = setup();
    suggestions.mockRejectedValueOnce(new Error("unavailable"));
    type("moon"); await vi.advanceTimersByTimeAsync(200);
    expect(options()).toHaveLength(0);
    form.dispatchEvent(new Event("enablevisual"));
    form.querySelector<HTMLSelectElement>("[name=mode]")!.value = "visual";
    type("golden"); await vi.advanceTimersByTimeAsync(200);
    expect(suggestions).toHaveBeenCalledOnce();
    close();
  });
});
