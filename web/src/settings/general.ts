import { element, button as makeButton } from "../dom";
import { getLocale, t, type Locale } from "../i18n";
import { BrowserPreferences, type Preferences } from "./preferences";

export interface GeneralSettingsOptions {
  showSendShortcut?: boolean;
  onLocaleChange?: (locale: Locale) => void;
}

export function mountGeneralSettings(
  container: HTMLElement,
  preferences: BrowserPreferences,
  options: GeneralSettingsOptions = {},
): () => void {
  const showSendShortcut = options.showSendShortcut ?? true;
  const section = element("section", "general-settings");
  const controls: Partial<Record<keyof Preferences, HTMLSelectElement | HTMLInputElement>> = {};

  function selectField(
    key: string, title: string, choices: readonly (readonly [string, string])[], hint = "", label = title,
  ) {
    const field = element("label", "preference-field");
    const control = element("select");
    control.name = key;
    control.setAttribute("aria-label", label);
    for (const [value, text] of choices) control.add(new Option(text, value));
    field.append(element("span", "preference-field__title", title), control);
    if (hint) field.append(element("span", "settings-field__hint", hint));
    section.append(field);
    return control;
  }

  if (options.onLocaleChange) {
    const langSelect = selectField(
      "locale", t("语言 / Language", "Language / 语言"),
      [["zh", "简体中文"], ["en", "English"]],
      "",
      t("界面语言", "Language"),
    );
    langSelect.value = getLocale();
    langSelect.addEventListener("change", () => options.onLocaleChange?.(langSelect.value === "en" ? "en" : "zh"));
  }

  function select<K extends "theme" | "textSize" | "sendShortcut">(
    key: K, label: string, optionsList: readonly (readonly [Preferences[K], string])[], hint?: string,
  ): void {
    const control = selectField(key, label, optionsList, hint);
    control.addEventListener("change", () => preferences.update({ [key]: control.value }));
    controls[key] = control;
  }
  select(
    "theme",
    t("外观主题", "Theme"),
    [
      ["dark", t("深色 · 交界地", "Dark · Lands Between")],
      ["light", t("浅色 · 羊皮纸", "Light · Parchment")],
      ["system", t("跟随系统", "Follow System")],
    ],
  );
  select(
    "textSize",
    t("阅读字号", "Text Size"),
    [
      ["normal", t("标准", "Normal")],
      ["large", t("大字", "Large")],
    ],
  );
  const motionField = element("label", "preference-toggle");
  const motion = element("input");
  motion.type = "checkbox";
  motion.name = "reduceMotion";
  motion.addEventListener("change", () => preferences.update({ reduceMotion: motion.checked }));
  const motionText = element("span", undefined, t("减少动画与平滑滚动", "Reduce motion & smooth scrolling"));
  controls.reduceMotion = motion;
  const motionHint = element("span", "settings-field__hint", t(
    "同时遵循系统的减弱动态效果设置。",
    "Also respects your OS reduced-motion preference.",
  ));
  motionText.append(motionHint);
  motionField.append(motion, motionText);
  section.append(motionField);
  if (showSendShortcut) {
    select(
      "sendShortcut",
      t("问答发送快捷键", "QA Send Shortcut"),
      [
        ["enter", t("Enter 发送", "Enter to send")],
        ["ctrl-enter", t("Ctrl / ⌘ + Enter 发送", "Ctrl / ⌘ + Enter to send")],
      ],
      t("Shift + Enter 换行，选字时不会发送。", "Shift + Enter always inserts a newline."),
    );
  }
  const footer = element("div", "general-settings__footer");
  const reset = makeButton(t("恢复常规默认设置", "Reset defaults"));
  reset.addEventListener("click", () => preferences.reset());
  const status = element("p", "settings-feedback");
  status.setAttribute("role", "status");
  footer.append(status, reset);
  section.append(footer);
  const update = (): void => {
    for (const key of ["theme", "textSize", "sendShortcut"] as const) {
      if (controls[key]) controls[key]!.value = preferences.value[key];
    }
    motion.checked = preferences.value.reduceMotion;
    status.textContent = preferences.persisted
      ? t("常规设置仅保存在此浏览器。", "Preferences apply immediately and are saved in this browser.")
      : t(
          "浏览器存储不可用，刷新后可能需要重新设置。",
          "Applied for this session; browser storage is unavailable.",
        );
  };
  update();
  const unsubscribe = preferences.subscribe(update);
  container.append(section);
  return unsubscribe;
}
