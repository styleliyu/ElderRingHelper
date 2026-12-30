import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { mountFloatingSettings } from "./floating";
import { BrowserPreferences } from "./preferences";

describe("floating settings", () => {
  it("restores the inline settings trigger when opened directly with no previous focus", () => {
    const preferences = new BrowserPreferences(null);
    const host = document.createElement("div");
    const inline = document.createElement("button");
    inline.setAttribute("aria-controls", "site-settings");
    document.body.prepend(inline, host);
    (document.activeElement as HTMLElement)?.blur();
    const settings = mountFloatingSettings(host, {
      api: new ApiClient({ mode: "fixture" }), preferences, background: () => null, onAnsweringChange: vi.fn(),
    });
    settings.open();
    settings.close();
    expect(document.activeElement).toBe(inline);
    settings.dispose();
    preferences.dispose();
    inline.remove();
    host.remove();
  });

  it("opens general settings offline and restores focus, scrolling and background interaction", () => {
    const api = new ApiClient({ mode: "fixture" });
    const diagnostics = vi.spyOn(api, "diagnostics");
    const background = document.createElement("main");
    const host = document.createElement("div");
    document.body.append(background, host);
    const preferences = new BrowserPreferences(null);
    const settings = mountFloatingSettings(host, { api, preferences, background: () => background, onAnsweringChange: vi.fn() });
    const trigger = host.querySelector<HTMLButtonElement>(".settings-orb")!;
    trigger.focus(); trigger.click();
    expect(background.inert).toBe(true);
    expect(document.body.style.overflow).toBe("hidden");
    expect(host.querySelector('[role="dialog"]')).not.toBeNull();
    expect(diagnostics).not.toHaveBeenCalled();
    const theme = host.querySelector<HTMLSelectElement>('[name="theme"]')!;
    theme.value = "light";
    theme.dispatchEvent(new Event("change", { bubbles: true }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(host.textContent).toContain("浏览器存储不可用");
    const close = host.querySelector<HTMLButtonElement>(".settings-drawer__header button")!;
    close.focus();
    close.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true, cancelable: true }));
    expect(document.activeElement?.textContent).toBe("恢复常规默认设置");
    document.activeElement?.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true }));
    expect(document.activeElement).toBe(close);
    close.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(host.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(trigger);
    expect(background.inert).toBe(false);
    expect(document.body.style.overflow).toBe("");
    settings.dispose(); preferences.dispose();
  });

  it("keeps general settings available when API configuration is unavailable", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "diagnostics").mockResolvedValue({ ...await api.diagnostics(), profile: null });
    const requestSettings = vi.spyOn(api, "answeringSettings");
    const host = document.createElement("div");
    document.body.append(host);
    const preferences = new BrowserPreferences(null);
    const settings = mountFloatingSettings(host, { api, preferences, background: () => null, onAnsweringChange: vi.fn() });
    settings.open("api");
    await vi.waitFor(() => expect(host.textContent).toContain("请在本机助手中修改问答设置"));
    expect(requestSettings).not.toHaveBeenCalled();
    expect(host.querySelector('input[type="password"]')).toBeNull();
    const apiTab = host.querySelector<HTMLButtonElement>("#settings-tab-api")!;
    apiTab.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true, cancelable: true }));
    expect(document.activeElement?.id).toBe("settings-tab-general");
    expect(host.querySelector('[name="textSize"]')).not.toBeNull();
    host.querySelector<HTMLElement>(".settings-overlay")!.click();
    expect(host.querySelector('[role="dialog"]')).toBeNull();
    settings.dispose(); preferences.dispose();
  });
});
