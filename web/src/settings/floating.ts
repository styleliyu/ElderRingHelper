import type { ApiClient } from "../api/client";
import type { AnsweringSettingsResponse } from "../api/types";
import { mountGeneralSettings } from "./general";
import { mountSettingsPage } from "./page";
import type { BrowserPreferences } from "./preferences";

type SettingsTab = "general" | "api";
interface FloatingSettingsOptions {
  api: ApiClient;
  preferences: BrowserPreferences;
  background: () => HTMLElement | null;
  onAnsweringChange: (state: AnsweringSettingsResponse) => void;
  returnToChat?: () => void;
}

export function mountFloatingSettings(container: HTMLElement, options: FloatingSettingsOptions): {
  open: (tab?: SettingsTab) => void;
  close: (restoreFocus?: boolean) => void;
  dispose: () => void;
} {
  const trigger = document.createElement("button");
  trigger.className = "settings-orb";
  trigger.type = "button";
  trigger.setAttribute("aria-label", "打开设置");
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  trigger.setAttribute("aria-controls", "site-settings");
  const icon = document.createElement("span");
  icon.className = "settings-orb__icon";
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = "⚙";
  const label = document.createElement("span");
  label.textContent = "设置";
  trigger.append(icon, label);
  container.append(trigger);
  let overlay: HTMLElement | null = null;
  let panel: HTMLElement | null = null;
  let restoreTarget: HTMLElement | null = null;
  let background: HTMLElement | null = null;
  let previousInert = false;
  let previousOverflow = "";
  let disposeTab: (() => void) | null = null;
  let activateTab: ((tab: SettingsTab) => void) | null = null;

  function close(restoreFocus = true): void {
    if (!overlay) return;
    disposeTab?.();
    disposeTab = null;
    overlay.remove();
    overlay = null;
    panel = null;
    activateTab = null;
    if (background) background.inert = previousInert;
    background = null;
    document.body.style.overflow = previousOverflow;
    trigger.inert = false;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) (restoreTarget?.isConnected ? restoreTarget : trigger).focus({ preventScroll: true });
  }

  function open(tab: SettingsTab = "general"): void {
    if (overlay) { activateTab?.(tab); return; }
    restoreTarget = document.activeElement instanceof HTMLElement ? document.activeElement : trigger;
    background = options.background();
    previousInert = background?.inert ?? false;
    if (background) background.inert = true;
    previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    trigger.inert = true;
    trigger.setAttribute("aria-expanded", "true");
    overlay = document.createElement("div");
    overlay.className = "settings-overlay";
    overlay.addEventListener("click", (event) => { if (event.target === overlay) close(); });
    panel = document.createElement("aside");
    panel.id = "site-settings";
    panel.className = "settings-drawer";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
    panel.setAttribute("aria-labelledby", "site-settings-title");
    const header = document.createElement("div");
    header.className = "settings-drawer__header";
    const title = document.createElement("h2");
    title.id = "site-settings-title";
    title.textContent = "设置";
    const dismiss = document.createElement("button");
    dismiss.type = "button";
    dismiss.className = "button button--quiet";
    dismiss.textContent = "关闭设置";
    dismiss.addEventListener("click", () => close());
    header.append(title, dismiss);
    const tabs = document.createElement("div");
    tabs.className = "settings-tabs";
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", "设置分类");
    const content = document.createElement("div");
    content.id = "settings-tab-content";
    content.className = "settings-drawer__content";
    content.setAttribute("role", "tabpanel");
    const buttons = new Map<SettingsTab, HTMLButtonElement>();
    for (const [key, text] of [["general", "常规"], ["api", "API 与模型"]] as const) {
      const button = document.createElement("button");
      button.type = "button";
      button.id = `settings-tab-${key}`;
      button.textContent = text;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-controls", content.id);
      button.addEventListener("click", () => activateTab?.(key));
      button.addEventListener("keydown", (event) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === "Home" ? "general" : event.key === "End" ? "api" : key === "general" ? "api" : "general";
        activateTab?.(next);
        buttons.get(next)?.focus();
      });
      buttons.set(key, button);
      tabs.append(button);
    }
    let activeTab: SettingsTab | null = null;
    activateTab = (next): void => {
      if (next === activeTab) return;
      activeTab = next;
      disposeTab?.();
      content.replaceChildren();
      for (const [key, button] of buttons) {
        button.setAttribute("aria-selected", String(key === next));
        button.tabIndex = key === next ? 0 : -1;
      }
      content.setAttribute("aria-labelledby", `settings-tab-${next}`);
      disposeTab = next === "general"
        ? mountGeneralSettings(content, options.preferences)
        : mountSettingsPage(content, {
          api: options.api, onChange: options.onAnsweringChange,
          onReturnToChat: options.returnToChat ? () => { close(); options.returnToChat?.(); } : undefined,
        });
    };
    panel.addEventListener("keydown", (event) => {
      if (event.key === "Escape") { event.preventDefault(); close(); return; }
      if (event.key !== "Tab" || !panel) return;
      const focusable = [...panel.querySelectorAll<HTMLElement>(
        'button:not([disabled]):not([tabindex="-1"]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled])',
      )];
      const first = focusable[0];
      const last = focusable.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    });
    panel.append(header, tabs, content);
    overlay.append(panel);
    // A header trigger may be inside the inert page; keep the dialog outside it.
    const overlayHost = background?.contains(container) ? background.parentElement : container;
    (overlayHost ?? container).append(overlay);
    activateTab(tab);
    dismiss.focus({ preventScroll: true });
  }
  trigger.addEventListener("click", () => open());
  return { open, close, dispose: () => { close(false); container.replaceChildren(); } };
}
