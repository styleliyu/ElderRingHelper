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
  const section = document.createElement("section");
  section.className = "general-settings";
  const title = document.createElement("h3");
  title.textContent = t("按你的习惯阅读", "Reading Preferences");
  const description = document.createElement("p");
  description.className = "muted";
  description.textContent = t(
    "修改立即生效，偏好只保存在当前浏览器。",
    "Changes apply immediately and are saved only in this browser.",
  );
  section.append(title, description);
  const controls: Partial<Record<keyof Preferences, HTMLSelectElement | HTMLInputElement>> = {};

  if (options.onLocaleChange) {
    const langField = document.createElement("label");
    langField.className = "preference-field";
    const langLabel = document.createElement("span");
    langLabel.className = "preference-field__title";
    langLabel.textContent = t("界面语言 / Language", "Language / 界面语言");
    const langSelect = document.createElement("select");
    langSelect.name = "locale";
    langSelect.setAttribute("aria-label", t("界面语言", "Language"));
    langSelect.add(new Option("简体中文", "zh"));
    langSelect.add(new Option("English", "en"));
    langSelect.value = getLocale();
    langSelect.addEventListener("change", () => options.onLocaleChange?.(langSelect.value === "en" ? "en" : "zh"));
    const langHelp = document.createElement("span");
    langHelp.className = "settings-field__hint";
    langHelp.textContent = t(
      "切换界面文案及词条英文优先显示。",
      "Switch UI labels and display English entry names first.",
    );
    langField.append(langLabel, langSelect, langHelp);
    section.append(langField);
  }

  function select<K extends "theme" | "textSize" | "sendShortcut">(
    key: K, label: string, optionsList: readonly (readonly [Preferences[K], string])[], hint: string,
  ): void {
    const field = document.createElement("label");
    field.className = "preference-field";
    const labelNode = document.createElement("span");
    labelNode.className = "preference-field__title";
    labelNode.textContent = label;
    const control = document.createElement("select");
    control.name = key;
    control.setAttribute("aria-label", label);
    for (const [value, text] of optionsList) control.add(new Option(text, value));
    control.addEventListener("change", () => preferences.update({ [key]: control.value }));
    const help = document.createElement("span");
    help.className = "settings-field__hint";
    help.textContent = hint;
    field.append(labelNode, control, help);
    controls[key] = control;
    section.append(field);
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
  const motionField = document.createElement("label");
  motionField.className = "preference-toggle";
  const motion = document.createElement("input");
  motion.type = "checkbox";
  motion.name = "reduceMotion";
  motion.addEventListener("change", () => preferences.update({ reduceMotion: motion.checked }));
  const motionText = document.createElement("span");
  motionText.textContent = t("减少动画与平滑滚动", "Reduce motion & smooth scrolling");
  motionField.append(motion, motionText);
  controls.reduceMotion = motion;
  section.append(motionField);
  const motionHint = document.createElement("p");
  motionHint.className = "settings-field__hint";
  motionHint.textContent = t(
    "设备已开启减少动态效果时，页面也会遵循该设置。",
    "Also respects your OS reduced-motion preference.",
  );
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
  const footer = document.createElement("div");
  footer.className = "general-settings__footer";
  const reset = document.createElement("button");
  reset.className = "button button--quiet";
  reset.type = "button";
  reset.textContent = t("恢复常规默认设置", "Reset defaults");
  reset.addEventListener("click", () => preferences.reset());
  const status = document.createElement("p");
  status.className = "settings-feedback";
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
