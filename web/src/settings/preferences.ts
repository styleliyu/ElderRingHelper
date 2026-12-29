export interface Preferences {
  theme: "dark" | "light" | "system";
  textSize: "normal" | "large";
  reduceMotion: boolean;
  sendShortcut: "enter" | "ctrl-enter";
}

export const PREFERENCES_KEY = "elden-rag:preferences:v1";
export const DEFAULT_PREFERENCES: Readonly<Preferences> = {
  theme: "dark",
  textSize: "normal",
  reduceMotion: false,
  sendShortcut: "enter",
};

function browserStorage(): Storage | null {
  try { return window.localStorage; } catch { return null; }
}

function parsePreferences(raw: string | null): Preferences {
  let value: Partial<Preferences> = {};
  try {
    const parsed: unknown = JSON.parse(raw ?? "null");
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) value = parsed;
  } catch { /* Invalid preferences use the existing defaults. */ }
  return {
    theme: value.theme === "light" || value.theme === "system" ? value.theme : "dark",
    textSize: value.textSize === "large" ? "large" : "normal",
    reduceMotion: value.reduceMotion === true,
    sendShortcut: value.sendShortcut === "ctrl-enter" ? "ctrl-enter" : "enter",
  };
}

export class BrowserPreferences {
  private current: Preferences;
  private readonly listeners = new Set<() => void>();
  private readonly darkMedia = window.matchMedia?.("(prefers-color-scheme: dark)");
  private readonly motionMedia = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  private readonly onMediaChange = (): void => this.apply();
  persisted = true;

  constructor(private readonly storage: Storage | null = browserStorage()) {
    let raw: string | null = null;
    try { raw = storage?.getItem(PREFERENCES_KEY) ?? null; } catch { this.persisted = false; }
    if (!storage) this.persisted = false;
    this.current = parsePreferences(raw);
    this.apply();
    this.darkMedia?.addEventListener("change", this.onMediaChange);
    this.motionMedia?.addEventListener("change", this.onMediaChange);
  }

  get value(): Readonly<Preferences> { return { ...this.current }; }

  update(change: Partial<Preferences>): void {
    this.current = parsePreferences(JSON.stringify({ ...this.current, ...change }));
    try {
      if (!this.storage) throw new Error("Storage unavailable");
      this.storage.setItem(PREFERENCES_KEY, JSON.stringify(this.current));
      this.persisted = true;
    } catch { this.persisted = false; }
    this.changed();
  }

  reset(): void {
    this.current = { ...DEFAULT_PREFERENCES };
    try {
      if (!this.storage) throw new Error("Storage unavailable");
      this.storage.removeItem(PREFERENCES_KEY);
      this.persisted = true;
    } catch { this.persisted = false; }
    this.changed();
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  dispose(): void {
    this.darkMedia?.removeEventListener("change", this.onMediaChange);
    this.motionMedia?.removeEventListener("change", this.onMediaChange);
    this.listeners.clear();
  }

  private changed(): void {
    this.apply();
    for (const listener of this.listeners) listener();
  }

  private apply(): void {
    const root = document.documentElement;
    root.dataset.theme = this.current.theme === "system"
      ? (this.darkMedia?.matches ? "dark" : "light") : this.current.theme;
    root.dataset.textSize = this.current.textSize;
    root.dataset.reducedMotion = String(this.current.reduceMotion || Boolean(this.motionMedia?.matches));
    const header = getComputedStyle(root).getPropertyValue("--header-bg").trim();
    if (header) document.querySelector('meta[name="theme-color"]')?.setAttribute("content", header);
  }
}
