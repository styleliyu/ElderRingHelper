import type { ApiClient } from "../api/client";
import type { AnsweringSettingsResponse } from "../api/types";
import { t, type Locale } from "../i18n";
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
  showApiTab?: boolean;
  onLocaleChange?: (locale: Locale) => void;
}

export function mountFloatingSettings(container: HTMLElement, options: FloatingSettingsOptions): {
  open: (tab?: SettingsTab) => void;
  close: (restoreFocus?: boolean) => void;
  dispose: () => void;
} {
  const trigger = document.createElement("button");
  trigger.className = "settings-orb";
  trigger.type = "button";
  trigger.setAttribute("aria-label", t("打开设置", "Open settings"));
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  trigger.setAttribute("aria-controls", "site-settings");
  const icon = document.createElement("span");
  icon.className = "settings-orb__icon";
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = "⚙";
  const label = document.createElement("span");
  label.textContent = t("设置", "Settings");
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
  let onDocumentKeydown: ((event: KeyboardEvent) => void) | null = null;

  function close(restoreFocus = true): void {
    if (!overlay) return;
    if (onDocumentKeydown) {
      document.removeEventListener("keydown", onDocumentKeydown, true);
      onDocumentKeydown = null;
    }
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
    const showApiTab = options.showApiTab ?? true;
    const targetTab: SettingsTab = showApiTab ? tab : "general";
    if (overlay) { activateTab?.(targetTab); return; }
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
    title.textContent = t("设置", "Settings");
    const dismiss = document.createElement("button");
    dismiss.type = "button";
    dismiss.className = "button button--quiet";
    dismiss.textContent = t("关闭设置", "Close");
    dismiss.addEventListener("click", () => close());
    header.append(title, dismiss);
    const tabs = document.createElement("div");
    tabs.className = "settings-tabs";
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", t("设置分类", "Settings categories"));
    const content = document.createElement("div");
    content.id = "settings-tab-content";
    content.className = "settings-drawer__content";
    content.setAttribute("role", "tabpanel");
    const buttons = new Map<SettingsTab, HTMLButtonElement>();
    const tabEntries: readonly (readonly [SettingsTab, string])[] = showApiTab
      ? [["general", t("常规", "General")], ["api", t("API 与模型", "API & Models")]]
      : [["general", t("常规", "General")]];
    for (const [key, text] of tabEntries) {
      const button = document.createElement("button");
      button.type = "button";
      button.id = `settings-tab-${key}`;
      button.textContent = text;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-controls", content.id);
      button.addEventListener("click", () => activateTab?.(key));
      button.addEventListener("keydown", (event) => {
        if (!showApiTab || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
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
      const resolved: SettingsTab = showApiTab ? next : "general";
      if (resolved === activeTab) return;
      activeTab = resolved;
      disposeTab?.();
      content.replaceChildren();
      for (const [key, button] of buttons) {
        button.setAttribute("aria-selected", String(key === resolved));
        button.tabIndex = key === resolved ? 0 : -1;
      }
      content.setAttribute("aria-labelledby", `settings-tab-${resolved}`);
      disposeTab = resolved === "general"
        ? mountGeneralSettings(content, options.preferences, {
          showSendShortcut: showApiTab,
          onLocaleChange: options.onLocaleChange
            ? (locale) => { close(false); options.onLocaleChange?.(locale); }
            : undefined,
        })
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
    onDocumentKeydown = (event: KeyboardEvent): void => {
      if (event.key === "Escape" && overlay) {
        event.preventDefault();
        close();
      }
    };
    document.addEventListener("keydown", onDocumentKeydown, true);
    if (showApiTab) panel.append(header, tabs, content);
    else panel.append(header, content);
    overlay.append(panel);
    // A header trigger may be inside the inert page; keep the dialog outside it.
    const overlayHost = background?.contains(container) ? background.parentElement : container;
    (overlayHost ?? container).append(overlay);
    activateTab(targetTab);
    dismiss.focus({ preventScroll: true });
  }
  trigger.addEventListener("click", () => open());
  return { open, close, dispose: () => { close(false); container.replaceChildren(); } };
}
