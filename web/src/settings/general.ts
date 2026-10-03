import { BrowserPreferences, type Preferences } from "./preferences";

export function mountGeneralSettings(container: HTMLElement, preferences: BrowserPreferences): () => void {
  const section = document.createElement("section");
  section.className = "general-settings";
  const title = document.createElement("h3");
  title.textContent = "按你的习惯阅读";
  const description = document.createElement("p");
  description.className = "muted";
  description.textContent = "修改立即生效，偏好只保存在当前浏览器。";
  section.append(title, description);
  const controls: Partial<Record<keyof Preferences, HTMLSelectElement | HTMLInputElement>> = {};

  function select<K extends "theme" | "textSize" | "sendShortcut">(
    key: K, label: string, options: readonly (readonly [Preferences[K], string])[], hint: string,
  ): void {
    const field = document.createElement("label");
    field.className = "preference-field";
    const labelNode = document.createElement("span");
    labelNode.className = "preference-field__title";
    labelNode.textContent = label;
    const control = document.createElement("select");
    control.name = key;
    control.setAttribute("aria-label", label);
    for (const [value, text] of options) control.add(new Option(text, value));
    control.addEventListener("change", () => preferences.update({ [key]: control.value }));
    const help = document.createElement("span");
    help.className = "settings-field__hint";
    help.textContent = hint;
    field.append(labelNode, control, help);
    controls[key] = control;
    section.append(field);
  }
  select("theme", "外观主题", [["dark", "深色 · 交界地"], ["light", "浅色 · 羊皮纸"], ["system", "跟随系统"]], "跟随系统时，随设备的深浅色外观自动切换。");
  select("textSize", "阅读字号", [["normal", "标准"], ["large", "大字"]], "调整整个页面的文字和控件大小。");
  const motionField = document.createElement("label");
  motionField.className = "preference-toggle";
  const motion = document.createElement("input");
  motion.type = "checkbox";
  motion.name = "reduceMotion";
  motion.addEventListener("change", () => preferences.update({ reduceMotion: motion.checked }));
  const motionText = document.createElement("span");
  motionText.textContent = "减少动画与平滑滚动";
  motionField.append(motion, motionText);
  controls.reduceMotion = motion;
  section.append(motionField);
  const motionHint = document.createElement("p");
  motionHint.className = "settings-field__hint";
  motionHint.textContent = "设备已开启减少动态效果时，页面也会遵循该设置。";
  section.append(motionHint);
  select("sendShortcut", "问答发送快捷键", [["enter", "Enter 发送"], ["ctrl-enter", "Ctrl / ⌘ + Enter 发送"]], "Shift + Enter 始终换行；输入法选字时不会发送。");
  const footer = document.createElement("div");
  footer.className = "general-settings__footer";
  const reset = document.createElement("button");
  reset.className = "button button--quiet";
  reset.type = "button";
  reset.textContent = "恢复常规默认设置";
  reset.addEventListener("click", () => preferences.reset());
  const status = document.createElement("p");
  status.className = "settings-feedback";
  status.setAttribute("role", "status");
  footer.append(reset, status);
  section.append(footer);
  const update = (): void => {
    for (const key of ["theme", "textSize", "sendShortcut"] as const) controls[key]!.value = preferences.value[key];
    motion.checked = preferences.value.reduceMotion;
    status.textContent = preferences.persisted
      ? "已自动保存。恢复默认只影响常规设置。"
      : "设置已生效；浏览器存储不可用，刷新后可能需要重新设置。";
  };
  update();
  const unsubscribe = preferences.subscribe(update);
  container.append(section);
  return unsubscribe;
}
