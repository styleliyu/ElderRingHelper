import { element, statusElement } from "./dom";
import { t } from "./i18n";
import type { SavedLibrary } from "./saved";
import type { SavedRow } from "./saved-row";

export const NOTE_LIMIT = 240;

export function sessionWarning(persisted = false) {
  return persisted ? "" : t("更改仅在本次使用中生效", "Saved for this session only");
}

export function attachProgress(record: SavedRow, library: SavedLibrary, refresh: () => void, noteSaved?: () => void) {
  const { owner, item, row } = record;
  if (item.kind !== "entry") return;
  const check = element("label", "saved-progress");
  const done = element("input");
  done.type = "checkbox";
  check.append(done);
  const notes = element("details", "saved-note");
  const toggle = element("summary");
  notes.append(toggle);
  const warning = statusElement("small", "saved-progress-warning");
  row.prepend(check);
  record.remove.parentElement!.before(notes);
  row.append(warning);

  const title = () => [record.label, record.sourceLabel].filter(Boolean).join(" · ");
  const editorLabel = () => t("本地笔记 · ", "Local note · ") + title();

  function update(): void {
    done.checked = !!item.completed;
    row.classList.toggle("saved-item--completed", done.checked);
    check.title = done.checked ? t("已完成", "Completed") : t("待完成", "Pending");
    const label = title();
    done.setAttribute("aria-label", t(`已完成 · ${label}`, `Completed · ${label}`));
    toggle.textContent = item.note ? t("有笔记", "Edit note") : t("笔记", "Note");
    toggle.setAttribute("aria-label", `${toggle.textContent} · ${label}`);
    notes.querySelector("textarea")?.setAttribute("aria-label", editorLabel());
    notes.classList.toggle("saved-note--filled", !!item.note);
  }
  const conflict = t("笔记未保存，请先复制再重开。", "Note not saved. Copy your draft and reopen.");
  let previous: string | undefined;
  function read() {
    const latest = library.get(owner, item);
    if (latest) Object.assign(item, { completed: latest.completed, note: latest.note }, latest);
    return latest;
  }
  function save(note?: string): void {
    if (!read() || (note !== undefined && previous !== item.note)) {
      warning.textContent = note === undefined ? t("进度未保存，请刷新后重试", "Refresh to retry saving progress.") : conflict;
      update();
      warning.scrollIntoView?.({ block: "nearest" });
      return;
    }
    if (note === undefined) item.completed = done.checked || undefined;
    else previous = item.note = note.trim() ? note : undefined;
    const persisted = library.set(owner, item, true);
    if (!notes.open || previous === item.note) {
      warning.textContent = sessionWarning(persisted);
    }
    update();
  }
  update();
  done.onchange = () => {
    save();
    refresh();
  };
  notes.ontoggle = () => {
    for (const node of notes.querySelectorAll("textarea, small")) node.remove();
    if (!notes.open) return refresh();
    if (!read()) warning.textContent = conflict;
    else if (warning.textContent === conflict) warning.textContent = "";
    previous = item.note;
    update();
    const input = element("textarea");
    input.maxLength = NOTE_LIMIT;
    input.rows = 2;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.placeholder = t("记下位置、路线或下一步", "Location, route or next step");
    input.setAttribute("aria-label", editorLabel());
    input.value = item.note ?? "";
    const hint = element("small");
    const count = () => {
      hint.textContent = (warning.textContent ? "" : t("自动保存在本机", "Autosaved locally") + " · ")
        + `${input.value.length}/${NOTE_LIMIT}`;
    };
    count();
    let composing = false;
    const commit = () => {
      if (!notes.open || !input.isConnected) return;
      if (input.value.length > NOTE_LIMIT) input.value = input.value.slice(0, NOTE_LIMIT);
      save(input.value);
      count();
      noteSaved?.();
    };
    input.addEventListener("compositionstart", () => { composing = true; });
    input.addEventListener("compositionend", () => {
      composing = false;
      queueMicrotask(() => {
        if (!composing && input.value !== (item.note ?? "")) commit();
      });
    });
    input.oninput = event => {
      event.stopPropagation();
      if (!composing && !(event as InputEvent).isComposing) commit();
    };
    input.onkeydown = event => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      if (composing || event.isComposing || event.keyCode === 229) return;
      notes.open = false;
      toggle.focus();
    };
    notes.append(input, hint);
    input.focus();
  };
  return update;
}
