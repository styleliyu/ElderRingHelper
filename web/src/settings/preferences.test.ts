import { describe, expect, it, vi } from "vitest";
import { BrowserPreferences, DEFAULT_PREFERENCES, PREFERENCES_KEY } from "./preferences";

describe("browser preferences", () => {
  it("validates saved values, persists only preferences, and resets only its own key", () => {
    const values = new Map([[PREFERENCES_KEY, '{"theme":"light","textSize":"huge","sendShortcut":"ctrl-enter","reduceMotion":"true","credential":"do-not-copy"}'], ["other-feature", "keep"]]);
    const storage = {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => { values.set(key, value); },
      removeItem: (key: string) => { values.delete(key); },
    } as Storage;
    const preferences = new BrowserPreferences(storage);
    expect(preferences.value).toEqual({ theme: "light", textSize: "normal", sendShortcut: "ctrl-enter", reduceMotion: false });
    preferences.update({ textSize: "large", reduceMotion: true });
    expect(document.documentElement.dataset.textSize).toBe("large");
    expect(document.documentElement.dataset.reducedMotion).toBe("true");
    expect(values.get(PREFERENCES_KEY)).not.toContain("credential");
    const reloaded = new BrowserPreferences(storage);
    expect(reloaded.value).toEqual(preferences.value);
    reloaded.dispose();
    preferences.reset();
    expect(preferences.value).toEqual(DEFAULT_PREFERENCES);
    expect(values.has(PREFERENCES_KEY)).toBe(false);
    expect(values.get("other-feature")).toBe("keep");
    preferences.dispose();
  });

  it("keeps settings usable when storage is corrupt or unavailable", () => {
    const storage = { getItem: () => "{broken", setItem: () => { throw new Error("denied"); }, removeItem: () => { throw new Error("denied"); } } as unknown as Storage;
    const preferences = new BrowserPreferences(storage);
    expect(preferences.value).toEqual(DEFAULT_PREFERENCES);
    const listener = vi.fn();
    preferences.subscribe(listener);
    preferences.update({ theme: "light" });
    expect(preferences.value.theme).toBe("light");
    expect(preferences.persisted).toBe(false);
    expect(listener).toHaveBeenCalledOnce();
    preferences.reset();
    expect(preferences.value).toEqual(DEFAULT_PREFERENCES);
    preferences.dispose();
  });

  it("follows live system theme and motion changes and removes media listeners", () => {
    const dark = new EventTarget() as MediaQueryList;
    const motion = new EventTarget() as MediaQueryList;
    Object.defineProperty(dark, "matches", { value: true, writable: true });
    Object.defineProperty(motion, "matches", { value: true, writable: true });
    vi.stubGlobal("matchMedia", vi.fn((query: string) => query.includes("color-scheme") ? dark : motion));
    const preferences = new BrowserPreferences(null);
    preferences.update({ theme: "system" });
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.dataset.reducedMotion).toBe("true");
    Object.defineProperty(dark, "matches", { value: false });
    dark.dispatchEvent(new Event("change"));
    expect(document.documentElement.dataset.theme).toBe("light");
    preferences.dispose();
    Object.defineProperty(dark, "matches", { value: true });
    dark.dispatchEvent(new Event("change"));
    expect(document.documentElement.dataset.theme).toBe("light");
    vi.unstubAllGlobals();
  });
});
