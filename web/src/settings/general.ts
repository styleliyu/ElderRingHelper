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
  const title = element("h3", undefined, t("按你的习惯阅读", "Reading Preferences"));
  const description = element("p", "muted", t(
    "修改立即生效，偏好只保存在当前浏览器。",
    "Changes apply immediately and are saved only in this browser.",
  ));
  section.append(title, description);
  const controls: Partial<Record<keyof Preferences, HTMLSelectElement | HTMLInputElement>> = {};

  function selectField(
    key: string, title: string, choices: readonly (readonly [string, string])[], hint: string, label = title,
  ) {
    const field = element("label", "preference-field");
    const control = element("select");
    control.name = key;
    control.setAttribute("aria-label", label);
    for (const [value, text] of choices) control.add(new Option(text, value));
    field.append(
      element("span", "preference-field__title", title), control, element("span", "settings-field__hint", hint),
    );
    section.append(field);
    return control;
  }

  if (options.onLocaleChange) {
    const langSelect = selectField(
      "locale", t("界面语言 / Language", "Language / 界面语言"),
      [["zh", "简体中文"], ["en", "English"]],
      t("切换界面文案及词条英文优先显示。", "Switch UI labels and display English entry names first."),
      t("界面语言", "Language"),
    );
    langSelect.value = getLocale();
    langSelect.addEventListener("change", () => options.onLocaleChange?.(langSelect.value === "en" ? "en" : "zh"));
  }

  function select<K extends "theme" | "textSize" | "sendShortcut">(
    key: K, label: string, optionsList: readonly (readonly [Preferences[K], string])[], hint: string,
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
    t("跟随系统时，随设备的深浅色外观自动切换。", "Automatically matches your system appearance."),
  );
  select(
    "textSize",
    t("阅读字号", "Text Size"),
    [
      ["normal", t("标准", "Normal")],
      ["large", t("大字", "Large")],
    ],
    t("调整整个页面的文字和控件大小。", "Adjust text and control size across the site."),
  );
  const motionField = element("label", "preference-toggle");
  const motion = element("input");
  motion.type = "checkbox";
  motion.name = "reduceMotion";
  motion.addEventListener("change", () => preferences.update({ reduceMotion: motion.checked }));
  const motionText = element("span", undefined, t("减少动画与平滑滚动", "Reduce motion & smooth scrolling"));
  motionField.append(motion, motionText);
  controls.reduceMotion = motion;
  section.append(motionField);
  const motionHint = element("p", "settings-field__hint", t(
    "设备已开启减少动态效果时，页面也会遵循该设置。",
    "Also respects your OS reduced-motion preference.",
  ));
  section.append(motionHint);
  if (showSendShortcut) {
    select(
      "sendShortcut",
      t("问答发送快捷键", "QA Send Shortcut"),
      [
        ["enter", t("Enter 发送", "Enter to send")],
        ["ctrl-enter", t("Ctrl / ⌘ + Enter 发送", "Ctrl / ⌘ + Enter to send")],
      ],
      t("Shift + Enter 始终换行；输入法选字时不会发送。", "Shift + Enter always inserts a newline."),
    );
  }
  const footer = element("div", "general-settings__footer");
  const reset = makeButton(t("恢复常规默认设置", "Reset defaults"));
  reset.addEventListener("click", () => preferences.reset());
  const status = element("p", "settings-feedback");
  status.setAttribute("role", "status");
  footer.append(reset, status);
  section.append(footer);
  const update = (): void => {
    for (const key of ["theme", "textSize", "sendShortcut"] as const) {
      if (controls[key]) controls[key]!.value = preferences.value[key];
    }
    motion.checked = preferences.value.reduceMotion;
    status.textContent = preferences.persisted
      ? t("已自动保存。恢复默认只影响常规设置。", "Saved automatically. Reset only affects display preferences.")
      : t(
          "设置已生效；浏览器存储不可用，刷新后可能需要重新设置。",
          "Applied for this session; browser storage is unavailable.",
        );
  };
  update();
  const unsubscribe = preferences.subscribe(update);
  container.append(section);
  return unsubscribe;
}
