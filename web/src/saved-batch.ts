import { button, statusElement } from "./dom";
import { t } from "./i18n";
import type { SavedLibrary, SavedRecord } from "./saved";
import { savedSource, type SavedDatasets } from "./saved-context";
import { element, type SavedRow } from "./saved-row";

function action(name: string, text: string) {
  return button(text, undefined, "button button--quiet saved-batch__" + name);
}

function outcome(changed: number, failed: number): string {
  const skipped = changed ? t(` · 已变更或移除，跳过 ${changed} 条`, ` · Changed or removed, skipped ${changed}`) : "";
  return skipped + (failed ? t(` · 存储不可用，${failed} 条未改动`, ` · Storage unavailable, ${failed} untouched`) : "");
}

export function mountBatch(
  heading: HTMLElement, notice: HTMLElement, rows: readonly SavedRow[], library: SavedLibrary,
  choices: () => SavedDatasets | undefined, reload: () => void, signal: AbortSignal,
) {
  const section = heading.parentElement!;
  const title = t("批量标记", "Mark multiple");
  const toggle = action("toggle", title);
  toggle.setAttribute("aria-expanded", "false");
  const panel = element("div", "saved-batch");
  panel.hidden = true;
  panel.setAttribute("role", "group");
  panel.setAttribute("aria-label", t("批量标记收藏进度", "Mark saved progress in bulk"));
  const label = element("label", "saved-batch__all");
  const all = element("input", "");
  all.type = "checkbox";
  label.append(all, t("全选当前结果", "Select visible"));
  const scope = statusElement("span", "saved-batch__scope");
  const done = action("done", t("标为已完成", "Mark completed"));
  const pending = action("pending", t("标为待完成", "Mark pending"));
  const confirm = action("confirm", t("确认标记", "Confirm"));
  const cancel = action("cancel", t("返回选择", "Back to selection"));
  panel.append(label, scope, done, pending, confirm, cancel);
  heading.append(toggle);
  heading.after(panel);

  const picks = new Map<SavedRow, { field: HTMLInputElement; control: HTMLElement; badge: HTMLElement }>();
  let preview: { completed: boolean; targets: SavedRecord[] } | undefined;

  function selected(): SavedRow[] {
    return [...picks].filter(([record, pick]) => pick.field.checked && !record.row.hidden).map(([record]) => record);
  }

  function update(): void {
    const chosen = selected();
    const confirming = !!preview;
    const completed = chosen.filter(row => row.item.completed).length;
    all.checked = chosen.length > 0 && chosen.length === picks.size;
    all.indeterminate = chosen.length > 0 && !all.checked;
    label.hidden = done.hidden = pending.hidden = confirming;
    confirm.hidden = cancel.hidden = !confirming;
    done.disabled = chosen.length === completed;
    pending.disabled = !completed;
    for (const { field } of picks.values()) field.disabled = confirming;
    const counts = new Map<string, number>();
    const owners = preview ? preview.targets.map(row => row.dataset) : chosen.map(row => row.owner);
    for (const owner of owners) counts.set(owner, (counts.get(owner) ?? 0) + 1);
    const details = [...counts].map(([owner, n]) => savedSource(owner, choices()).short + " " + n);
    const n = owners.length;
    const summary = !preview ? t(`已选 ${n} / ${picks.size}`, `${n} of ${picks.size} selected`)
      : preview.completed ? t(`确认将 ${n} 条标为已完成？`, `Mark ${n} as completed?`)
        : t(`确认将 ${n} 条标为待完成？`, `Mark ${n} as pending?`);
    if (n < chosen.length) details.push(t(`${chosen.length - n} 条不变`, `${chosen.length - n} unchanged`));
    scope.textContent = [summary, ...details].join(" · ");
  }

  function drop(record: SavedRow): void {
    const pick = picks.get(record)!;
    if (pick.field.checked) preview = undefined;
    pick.control.remove();
    pick.badge.remove();
    picks.delete(record);
  }

  function close(): void {
    preview = undefined;
    for (const record of picks.keys()) drop(record);
    panel.hidden = true;
    section.classList.remove("saved-section--picking");
    toggle.textContent = title;
    toggle.setAttribute("aria-expanded", "false");
  }

  function refresh(): void {
    if (panel.hidden) return;
    const visible = new Set(rows.filter(record => record.item.kind === "entry" && !record.row.hidden));
    if (!visible.size) { close(); return; }
    for (const record of picks.keys()) if (!visible.has(record)) drop(record);
    for (const record of visible) {
      const { row, item } = record;
      if (!picks.has(record)) {
        const field = element("input", "");
        field.type = "checkbox";
        field.onchange = update;
        const control = element("label", "saved-batch__pick");
        control.append(field);
        const badge = element("span", "saved-batch__state");
        row.prepend(control);
        row.append(badge);
        picks.set(record, { field, control, badge });
      }
      const { field, badge } = picks.get(record)!;
      badge.textContent = item.completed ? t("已完成", "Completed") : t("待完成", "Pending");
      field.setAttribute("aria-label", [t("选择", "Select"), record.label, record.sourceLabel, badge.textContent]
        .filter(Boolean).join(" · "));
    }
    update();
  }

  function review(completed: boolean): void {
    const targets = selected().filter(row => !!row.item.completed !== completed)
      .map(row => ({ dataset: row.owner, item: { ...row.item } }));
    if (!targets.length) return;
    preview = { completed, targets };
    update();
    confirm.focus();
  }

  function back(): void {
    if (preview) {
      const button = preview.completed ? done : pending;
      preview = undefined;
      update();
      button.focus();
    } else {
      close();
      toggle.focus();
    }
  }

  toggle.addEventListener("click", () => {
    if (!panel.hidden) { close(); return; }
    panel.hidden = false;
    section.classList.add("saved-section--picking");
    toggle.textContent = t("退出批量", "Exit selection");
    toggle.setAttribute("aria-expanded", "true");
    refresh();
    all.focus();
  }, { signal });
  section.addEventListener("keydown", event => {
    if (panel.hidden || event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    event.stopPropagation();
    back();
  }, { signal });
  all.onchange = () => {
    for (const { field } of picks.values()) field.checked = all.checked;
    update();
  };
  done.onclick = () => review(true);
  pending.onclick = () => review(false);
  cancel.onclick = back;
  confirm.addEventListener("click", () => {
    if (!preview) return;
    const result = library.markProgress(preview.targets, preview.completed);
    close();
    if (result.updated || result.changed) reload();
    notice.tabIndex = -1;
    notice.textContent = t(`已更新 ${result.updated} 条进度`, `Progress updated for ${result.updated}`)
      + outcome(result.changed, result.failed);
    if (!result.updated) { notice.focus(); return; }
    const undo = action("undo", t("撤销批量标记", "Undo batch"));
    let restored = 0, skipped = 0;
    undo.addEventListener("click", () => {
      const attempt = result.undo();
      const { remaining } = attempt;
      restored += attempt.restored;
      skipped += attempt.changed;
      if (attempt.restored || attempt.changed) reload();
      notice.textContent = t(`已恢复 ${restored} 条进度`, `Progress restored for ${restored}`) + outcome(skipped, remaining);
      if (remaining) {
        undo.textContent = t("重试撤销", "Retry undo");
        notice.append(undo);
        undo.focus();
      } else notice.focus();
    }, { signal });
    notice.append(undo);
    undo.focus();
  }, { signal });
  signal.addEventListener("abort", close, { once: true });
  return refresh;
}
