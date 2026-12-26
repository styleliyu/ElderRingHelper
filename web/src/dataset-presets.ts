import type { DatasetChoice } from "./api/types";
import { datasetFilter, datasetReferenceLabel, datasetSearchTerms, datasetShortName } from "./dataset-selection";
import { loadPresets as load, NAME_LIMIT, nameKey, savePresets as save, type Preset } from "./dataset-preset-store";
import { t } from "./i18n";
import { selectionHref } from "./router";
import "./dataset-presets.css";

function node<K extends keyof HTMLElementTagNameMap>(
  tag: K, name: string, label?: string,
): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  el.className = `dataset-presets__${name}`;
  if (label !== undefined) el.textContent = label;
  return el;
}

function action(part: string, text: string): HTMLButtonElement {
  const button = node("button", part, text);
  button.type = "button";
  return button;
}

function presetButton(preset: Preset, choices: ReadonlyMap<string, DatasetChoice>): HTMLButtonElement {
  const button = action("use", "");
  let missing = false;
  const offline: string[] = [];
  const names = preset.ids.map((id, index) => {
    const choice = choices.get(id);
    if (!choice) { missing = true; return datasetReferenceLabel(id, index + 1); }
    const name = datasetShortName(choice);
    if (!choice.available) offline.push(name);
    return name;
  });
  button.append(node("strong", "title", preset.name), node("small", "members", names.join(" · ")));
  if (missing || offline.length) {
    button.disabled = true;
    if (missing) button.append(node("small", "warning", t(
      "缺少资料库，可重新勾选后编辑组合", "A library is missing. Edit the preset to update your selection.",
    )));
    if (offline.length) button.append(node("small", "warning", t(
      `暂不可用：${offline.join("、")}`, `Unavailable: ${offline.join(", ")}`,
    )));
  }
  return button;
}

export function createDatasetPresets(
  pickerId: string,
  choices: ReadonlyMap<string, DatasetChoice>,
  readDraft: () => string[],
  stage: (ids: string[], name: string) => void,
) {
  const toggle = action("toggle", t("常用组合", "Presets"));
  const panel = node("section", "panel");
  panel.id = `${pickerId}-presets`;
  panel.hidden = true;
  panel.setAttribute("aria-label", toggle.textContent!);
  toggle.setAttribute("aria-controls", panel.id);
  toggle.setAttribute("aria-expanded", "false");
  const editor = node("div", "editor");
  editor.id = `${panel.id}-editor`;
  const form = node("div", "form");
  const name = node("input", "name");
  name.type = "text";
  name.autocomplete = "off";
  name.maxLength = NAME_LIMIT;
  name.placeholder = t("组合名称", "Preset name");
  name.setAttribute("aria-label", name.placeholder);
  const submit = action("save", t("保存组合", "Save preset"));
  const tools = node("div", "edit-tools");
  const members = node("label", "members-option");
  const replaceMembers = node("input", "update");
  replaceMembers.type = "checkbox";
  const memberLabel = node("span", "update-label");
  members.append(replaceMembers, memberLabel);
  const remove = action("remove", t("移除", "Remove"));
  tools.append(members, remove);
  const hint = node("small", "hint");
  const status = node("span", "status");
  status.setAttribute("role", "status");
  const replace = action("replace", t("用当前勾选更新", "Replace with current selection"));
  replace.hidden = true;
  const undo = action("undo", t("撤销", "Undo"));
  undo.hidden = true;
  const search = node("div", "search");
  const filter = node("input", "filter");
  filter.type = "search";
  filter.spellcheck = false;
  filter.autocomplete = "off";
  filter.placeholder = t("查找组合或库名", "Find a preset or dataset");
  filter.setAttribute("aria-label", filter.placeholder);
  filter.setAttribute("aria-keyshortcuts", "/");
  const results = node("small", "results");
  results.setAttribute("role", "status");
  search.append(filter, results);
  const list = node("ul", "list");
  form.append(name, submit);
  editor.append(form, hint, status, replace, undo);
  panel.append(editor, search, list);
  let state: ReturnType<typeof load> = { rows: [], persistent: true };
  let editing: { preset: Preset; button: HTMLButtonElement; draftName: string } | undefined;
  let sharing: HTMLElement | undefined;
  const indexed: { row: HTMLElement; use: HTMLButtonElement; terms: string[]; name: string }[] = [];

  function filterRows(): void {
    const match = datasetFilter(filter.value);
    let shown = 0;
    for (const { row, terms, name } of indexed) {
      row.hidden = !match(terms, name);
      if (!row.hidden) shown++;
    }
    results.textContent = shown ? shown + " / " + indexed.length : t("无匹配", "No match");
  }

  function focusFilter(): boolean {
    if (panel.hidden || search.hidden) return false;
    filter.focus();
    filter.select();
    return true;
  }

  filter.oninput = () => {
    clearShare();
    filterRows();
  };

  function clearShare(): void {
    sharing?.remove();
    sharing = undefined;
  }

  function shareButton(preset: Preset, row: HTMLElement, disabled: boolean): HTMLButtonElement {
    const label = t("复制组合链接", "Copy preset link");
    const privacy = t("链接不含组合名、搜索、收藏或笔记。", "Links exclude preset names, searches, saved items and notes.");
    const copy = action("copy", label);
    copy.disabled = disabled;
    copy.setAttribute("aria-label", `${label} · ${preset.name}`);
    copy.title = disabled ? t("组合内有资料库不可用，无法分享。", "Unavailable datasets prevent sharing.") : privacy;
    copy.setAttribute("aria-description", copy.title);
    copy.onclick = async () => {
      clearShare();
      const feedback = node("div", "share");
      sharing = feedback;
      const result = node("small", "copy-status");
      result.setAttribute("role", "status");
      feedback.append(result);
      row.append(feedback);
      if (preset.ids.some(id => !choices.get(id)?.available)) {
        result.textContent = t("组合内有资料库不可用，无法分享。", "Unavailable datasets prevent sharing.");
        return;
      }
      const owner = preset.ids[0]!;
      const href = new URL(location.origin + selectionHref(owner, preset.ids, "#/search"));
      href.searchParams.set("dataset", owner);
      const focused = document.activeElement;
      try {
        await navigator.clipboard.writeText(href.href);
        if (sharing === feedback) result.textContent = t("已复制组合链接。", "Preset link copied. ") + privacy;
      } catch {
        if (sharing !== feedback) return;
        result.textContent = t("请手动复制下方链接。", "Copy the link below manually. ") + privacy;
        const manual = node("input", "manual");
        manual.type = "text";
        manual.readOnly = true;
        manual.autocomplete = "off";
        manual.spellcheck = false;
        manual.dir = "ltr";
        manual.value = href.href;
        manual.setAttribute("aria-label", t("组合浏览链接", "Preset browsing link"));
        manual.onfocus = manual.onclick = () => manual.select();
        manual.onkeydown = event => {
          if (event.key !== "Escape" || event.isComposing) return;
          event.preventDefault();
          event.stopPropagation();
          clearShare();
          copy.focus();
        };
        feedback.append(manual);
        if (document.activeElement === focused) manual.focus();
      }
    };
    return copy;
  }

  function endEdit(restoreFocus = false): void {
    if (!editing) return;
    const { button, draftName, preset } = editing;
    editing = undefined;
    button.textContent = t("编辑", "Edit");
    button.setAttribute("aria-label", t(`编辑组合「${preset.name}」`, `Edit preset ${preset.name}`));
    button.setAttribute("aria-expanded", "false");
    name.value = draftName;
    name.setAttribute("aria-label", name.placeholder);
    submit.textContent = t("保存组合", "Save preset");
    tools.remove();
    status.textContent = "";
    panel.prepend(editor);
    if (restoreFocus) {
      sync();
      button.focus();
    }
  }

  function edit(preset: Preset, button: HTMLButtonElement): void {
    clearShare();
    if (editing?.button === button) return endEdit(true);
    endEdit();
    editing = { preset, button, draftName: name.value };
    button.textContent = t("取消", "Cancel");
    button.setAttribute("aria-label", t(`取消编辑「${preset.name}」`, `Cancel editing ${preset.name}`));
    button.setAttribute("aria-expanded", "true");
    button.after(editor);
    name.value = preset.name;
    name.setAttribute("aria-label", t(`重命名组合「${preset.name}」`, `Rename preset ${preset.name}`));
    submit.textContent = t("保存", "Save");
    remove.setAttribute("aria-label", t(`移除组合「${preset.name}」`, `Remove preset ${preset.name}`));
    undo.hidden = true;
    form.after(tools);
    status.textContent = "";
    sync();
    name.focus();
    name.select();
  }

  function collapse(restoreFocus = false): boolean {
    if (panel.hidden) return false;
    clearShare();
    endEdit();
    panel.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
    if (restoreFocus) toggle.focus({ preventScroll: true });
    return true;
  }

  function sync(): void {
    if (panel.hidden) return;
    search.hidden = !!editing || state.rows.length < 4;
    replace.hidden = true;
    const ids = readDraft();
    form.hidden = !editing && ids.length < 2;
    replaceMembers.checked = false;
    members.hidden = !editing || ids.length < 2 || ids.join(",") === editing.preset.ids.join(",");
    if (!members.hidden) {
      memberLabel.textContent = t(`改用已勾选的 ${ids.length} 个库`, `Use ${ids.length} selected datasets`);
      members.title = ids.map(id => datasetShortName(choices.get(id)!)).join(" · ");
    }
    const notes = [];
    if (form.hidden) notes.push(t("勾选至少两个资料库即可保存组合。", "Select at least two datasets to save a preset."));
    if (!state.persistent) notes.push(t(
      "本机存储不可用，改动仅保留至页面刷新。",
      "Local storage is unavailable. Changes last until you reload.",
    ));
    hint.textContent = notes.join(" ");
    const buttons = list.querySelectorAll<HTMLButtonElement>(".dataset-presets__use");
    buttons.forEach((button, index) => {
      button.setAttribute("aria-pressed", String(state.rows[index]?.ids.join(",") === ids.join(",")));
    });
  }

  function render(): void {
    clearShare();
    filter.value = "";
    indexed.length = 0;
    const terms = new Map([...choices].map(([id, choice]) => [id, datasetSearchTerms(choice)]));
    list.replaceChildren();
    state.rows.forEach(preset => {
      const row = node("li", "row");
      const use = presetButton(preset, choices);
      use.onclick = () => {
        if (use.disabled) return;
        collapse();
        stage([...preset.ids], preset.name);
      };
      const manage = action("edit", t("编辑", "Edit"));
      manage.setAttribute("aria-label", t(`编辑组合「${preset.name}」`, `Edit preset ${preset.name}`));
      manage.setAttribute("aria-controls", editor.id);
      manage.setAttribute("aria-expanded", "false");
      manage.onclick = () => edit(preset, manage);
      row.append(use, shareButton(preset, row, use.disabled), manage);
      list.append(row);
      indexed.push({ row, use, terms: preset.ids.flatMap(id => terms.get(id) ?? [id]), name: preset.name });
    });
    filterRows();
    sync();
  }

  function update(next: Preset[], message: string, reversible = false): void {
    endEdit();
    const previous = state.rows;
    const latest = load();
    if (JSON.stringify(previous) !== JSON.stringify(latest.rows)) {
      state = latest;
      status.textContent = t("组合已在其他页面更改，请重新选择。", "Presets changed in another tab. Choose again.");
      undo.hidden = true;
      render();
      toggle.focus();
      return;
    }
    state = { rows: next, persistent: save(next, state.persistent && latest.persistent) };
    status.textContent = message;
    undo.hidden = !reversible;
    undo.onclick = reversible ? () => update(previous, t("已恢复组合", "Preset restored")) : null;
    render();
    if (reversible) undo.focus();
    else if (form.hidden) toggle.focus();
    else name.focus();
  }

  function storeDraft(): void {
    const ids = readDraft();
    if (!editing && ids.length < 2) return;
    undo.hidden = replace.hidden = true;
    const label = name.value.trim();
    if (!label || label.length > NAME_LIMIT) {
      status.textContent = t("请输入组合名称，最多 24 个字符。", "Enter a name of up to 24 characters.");
      name.focus();
      return;
    }
    const existing = state.rows.find(row => row !== editing?.preset && nameKey(row.name) === nameKey(label));
    if (existing) {
      status.textContent = t("已有同名组合。", "That preset name is already in use.");
      replace.hidden = Boolean(editing) || existing.ids.join(",") === ids.join(",");
      replace.onclick = () => {
        if (replace.hidden) return;
        const next = state.rows.map(row => row === existing ? { ...row, ids } : row);
        name.value = "";
        update(next, t(`已更新「${existing.name}」`, `Updated “${existing.name}”`), true);
      };
      name.focus();
      name.select();
      return;
    }
    if (editing) {
      const { preset } = editing;
      const changeMembers = !members.hidden && replaceMembers.checked && ids.length >= 2;
      if (label === preset.name && !changeMembers) return endEdit(true);
      const updated = { name: label, ids: changeMembers ? ids : preset.ids };
      update(state.rows.map(row => row === preset ? updated : row), t(`已更新「${label}」`, `Updated “${label}”`), true);
      return;
    }
    name.value = "";
    update([{ name: label, ids }, ...state.rows], t(`已保存「${label}」`, `Saved “${label}”`));
  }

  toggle.onclick = () => {
    if (collapse()) return;
    state = load();
    panel.hidden = false;
    toggle.setAttribute("aria-expanded", "true");
    name.value = "";
    status.textContent = "";
    undo.hidden = true;
    render();
    if (panel.parentElement) panel.parentElement.scrollTop = 0;
    if (state.rows.length) list.querySelector<HTMLButtonElement>("button:enabled")?.focus({ preventScroll: true });
    else if (!form.hidden) name.focus();
  };
  remove.onclick = () => {
    if (!editing) return;
    const { preset } = editing;
    update(state.rows.filter(row => row !== preset), t(`已移除「${preset.name}」`, `Removed “${preset.name}”`), true);
  };
  panel.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === "Escape" && (editing || filter.value)) {
      event.preventDefault();
      event.stopPropagation();
      if (editing) endEdit(true);
      else {
        filter.value = "";
        filterRows();
        filter.focus();
      }
      return;
    }
    if (editing || event.altKey || event.metaKey || event.ctrlKey) return;
    const enabled = indexed.filter(item => !item.row.hidden && !item.use.disabled).map(item => item.use);
    const index = enabled.findIndex(button => button === event.target);
    if (event.target === filter) {
      if (!["ArrowDown", "ArrowUp", "Enter"].includes(event.key)) return;
      event.preventDefault();
      if (event.key === "Enter" && enabled.length === 1) enabled[0]?.click();
      else (event.key === "ArrowUp" ? enabled.at(-1) : enabled[0])?.focus();
    } else if (index >= 0) {
      const size = enabled.length;
      const next: Record<string, number> = {
        ArrowDown: (index + 1) % size, ArrowUp: (index + size - 1) % size, Home: 0, End: size - 1,
      };
      const target = next[event.key];
      if (target !== undefined) {
        event.preventDefault();
        enabled[target]?.focus();
      }
    }
  };
  submit.onclick = storeDraft;
  name.oninput = () => {
    replace.hidden = true;
    if (undo.hidden) status.textContent = "";
  };
  name.onkeydown = event => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      storeDraft();
    }
  };
  return { toggle, panel, sync, collapse, focusFilter };
}
