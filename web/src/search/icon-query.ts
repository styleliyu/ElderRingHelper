import { t } from "../i18n";
import "./icon-query.css";

export const noIconQueryMatches = () => t(
  "没有同时匹配图片和文字的词条。可换个词，或清空文字查看原图结果。",
  "No entries match both the icon and text. Try another term or clear the text to see all image matches.",
);

export function createIconQuery(refresh: () => void) {
  const panel = document.createElement("div");
  panel.className = "icon-query";
  const label = document.createElement("small");
  const input = document.createElement("input");
  input.type = "search";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.maxLength = 200;
  input.placeholder = t("中英文名、别名或描述", "Name, alias or description");
  const title = t("给本次搜图加文字条件", "Refine this image search");
  input.setAttribute("aria-label", title);
  const apply = document.createElement("button");
  const clear = document.createElement("button");
  apply.type = clear.type = "button";
  apply.className = "button button--secondary";
  clear.className = "button button--quiet";
  apply.textContent = t("筛选", "Refine");
  clear.textContent = t("清空", "Clear");
  panel.append(label, input, apply, clear);
  let value = "";
  function update(): void {
    label.textContent = value ? t(`当前文字条件 · ${value}`, `Text filter · ${value}`) : title;
    apply.disabled = input.value.trim() === value;
    clear.disabled = !input.value && !value;
  }
  function submit(): void {
    const next = input.value.trim();
    if (next === value) return;
    value = next;
    update();
    refresh();
  }
  function restore(): void {
    input.value = "";
    submit();
    update();
    input.focus({ preventScroll: true });
  }
  input.oninput = event => {
    if (event instanceof InputEvent && event.isComposing) return;
    if (!input.value) submit();
    update();
  };
  input.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === "Enter" || (event.key === "Escape" && (input.value || value))) {
      event.preventDefault();
      event.stopPropagation();
      if (event.key === "Enter") submit();
      else restore();
    }
  };
  apply.onclick = submit;
  clear.onclick = restore;
  function reset(): void {
    panel.hidden = true;
    value = input.value = "";
    update();
  }
  reset();
  return { panel, reset, get value() { return value; } };
}
