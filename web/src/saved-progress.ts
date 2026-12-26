import { t } from "./i18n";
import type { SavedLibrary } from "./saved";
import type { SavedRow } from "./saved-row";

export const NOTE_LIMIT = 240;

export function attachProgress(record: SavedRow, library: SavedLibrary, refresh: () => void) {
  const { owner, item, row } = record;
  if (item.kind !== "entry") return;
  const check = document.createElement("label");
  check.className = "saved-progress";
  const done = document.createElement("input");
  done.type = "checkbox";
  done.checked = !!item.completed;
  check.append(done);
  const notes = document.createElement("details");
  notes.className = "saved-note";
  const toggle = document.createElement("summary");
  notes.append(toggle);
  const warning = document.createElement("small");
  warning.className = "saved-progress-warning";
  warning.setAttribute("role", "status");
  row.prepend(check);
  record.remove.parentElement!.before(notes);
  row.append(warning);

  function update(): void {
    done.checked = !!item.completed;
    row.classList.toggle("saved-item--completed", done.checked);
    check.title = done.checked ? t("已完成", "Completed") : t("待完成", "Pending");
    const label = [record.label, row.querySelector(".saved-item__source")?.textContent].filter(Boolean).join(" · ");
    done.setAttribute("aria-label", t(`已完成 · ${label}`, `Completed · ${label}`));
    toggle.textContent = item.note ? t("有笔记", "Edit note") : t("笔记", "Note");
    toggle.setAttribute("aria-label", `${toggle.textContent} · ${label}`);
    notes.classList.toggle("saved-note--filled", !!item.note);
  }
  function save(): void {
    const persisted = library.set(owner, item, true);
    warning.textContent = persisted ? "" : t("更改仅在本次使用中生效", "Saved for this session only");
    update();
  }
  update();
  done.onchange = () => {
    if (done.checked) item.completed = true;
    else delete item.completed;
    save();
    refresh();
  };
  notes.ontoggle = () => {
    if (!notes.open) {
      for (const node of notes.querySelectorAll("textarea, small")) node.remove();
      refresh();
      return;
    }
    const input = document.createElement("textarea");
    input.maxLength = NOTE_LIMIT;
    input.rows = 2;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.placeholder = t("记下位置、路线或下一步", "Location, route or next step");
    input.setAttribute("aria-label", t(`${record.label}的本地笔记`, `Local note for ${record.label}`));
    input.value = item.note ?? "";
    const hint = document.createElement("small");
    const count = () => {
      hint.textContent = t("自动保存在本机", "Autosaved locally") + ` · ${input.value.length}/${NOTE_LIMIT}`;
    };
    count();
    input.oninput = () => {
      if (input.value.length > NOTE_LIMIT) input.value = input.value.slice(0, NOTE_LIMIT);
      if (input.value.trim()) item.note = input.value;
      else delete item.note;
      save();
      count();
    };
    input.onkeydown = event => {
      if (event.key === "Escape" && !event.isComposing) {
        event.stopPropagation();
        notes.open = false;
        toggle.focus();
      }
    };
    notes.append(input, hint);
    input.focus();
  };
  return update;
}
