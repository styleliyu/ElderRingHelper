import { datasetRelease } from "./dataset-selection";
import { t } from "./i18n";
import { savedSource, type SavedDatasets } from "./saved-context";
import { savedTypeLabel } from "./saved-query";
import { element, type SavedRow } from "./saved-row";

// Keep each field on one Markdown line. Do not copy addresses, file paths or credentials from user-entered text.
export function field(value: string): string {
  if (typeof value !== "string") return "";
  const text = value.replace(/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]+/gu, " ").trim();
  const normalized = text.normalize("NFKC");
  if (/(?:https?|ftp|javascript|data|file|blob):|\/\/|\\|[a-z]:\/|(?:^|[\s(:="'\[])\.{0,2}\/\S|%[0-9a-f]{2}/i.test(normalized)
      || /\b(?:localhost|www\.|\d{1,3}(?:\.\d{1,3}){3})\b|\b(?:api[_-]?key|password|token|cookie|authorization)\s*[:=]|\b(?:bearer\s+|sk-)[\w.-]{10,}/i.test(normalized)) return "";
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/[`*_[\](){}!~|$^]/g, "\\$&");
}

export function heading(owner: string, choices?: SavedDatasets): string {
  const source = savedSource(owner, choices);
  const choice = choices?.find(item => item.id === owner);
  const release = choice && datasetRelease({ ...choice, label: source.name, available: source.available });
  const version = release && /^[a-z0-9._+-]{1,96}(?:\/regulation-\d+)?$/i.test(release)
    ? t("当前版本", "Current release") + " `" + release + "`" : t("版本未核对", "Release unverified");
  const name = source.name !== owner ? field(source.name) : "";
  const id = /^[a-z][a-z0-9-]{0,47}$/.test(owner) ? "`" + owner + "`" : t("未知资料库", "Unknown library");
  return "## " + [name, id, version].filter(Boolean).join(" · ");
}

function checklist(rows: readonly SavedRow[], choices: SavedDatasets | undefined, withNotes: boolean) {
  const groups = new Map<string, string[]>();
  let count = 0, completed = 0, omitted = 0;
  for (const { item, owner, label, filterType, row } of rows) {
    if (item.kind !== "entry" || row.hidden) continue;
    let group = groups.get(owner);
    if (!group) {
      group = [heading(owner, choices), ""];
      groups.set(owner, group);
    }
    const title = field(label) || t("未命名词条", "Unnamed entry");
    const type = filterType === "other" ? "" : field(savedTypeLabel(filterType));
    const id = /^[a-z0-9][\w@+.:-]{0,255}$/i.test(item.id) ? "`" + item.id + "`" : "";
    const parts = [title, type, id];
    if (withNotes && item.note) {
      const note = field(item.note);
      if (note) parts.push(t("笔记 · ", "Note · ") + note);
      else omitted++;
    }
    group.push((item.completed ? "- [x] " : "- [ ] ") + parts.filter(Boolean).join(" · "));
    count++;
    if (item.completed) completed++;
  }
  const totals = t(`待完成 ${count - completed} · 已完成 ${completed}`, `Pending ${count - completed} · Completed ${completed}`);
  const lines = ["# " + t("收藏清单", "Saved checklist"), "", totals, ""];
  for (const group of groups.values()) lines.push(...group, "");
  return { text: lines.join("\n"), count, omitted };
}

export function download(text: string, kind: "checklist" | "routes" = "checklist"): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const link = element("a", "");
  link.download = `elden-ring-${kind}-${new Date().toISOString().slice(0, 10)}.md`;
  link.href = url;
  document.body.append(link);
  try { link.click(); } finally {
    link.remove();
    URL.revokeObjectURL(url);
  }
}

export function mountChecklist(
  panel: HTMLDetailsElement, rows: readonly SavedRow[], datasets: () => SavedDatasets | undefined, signal: AbortSignal,
) {
  const caption = element("span", "", t(" · 清单", " · Checklist"));
  panel.querySelector("summary")?.append(caption);
  const section = element("section", "saved-checklist");
  const title = element("h2", "saved-checklist__title", t("导出当前清单", "Export current checklist"));
  const scope = element("span", "muted saved-checklist__scope");
  const notes = element("label", "saved-checklist__notes");
  const consent = element("input", "saved-checklist__include-notes");
  consent.type = "checkbox";
  consent.autocomplete = "off";
  notes.append(consent, t("本次清单含笔记", "Include notes in this checklist"));
  const save = element("button", "button button--secondary saved-checklist__export", t("下载清单", "Download checklist"));
  save.type = "button";
  const status = element("p", "saved-checklist__status");
  status.setAttribute("role", "status");
  section.append(title, scope, notes, save, status);
  panel.append(section);

  const empty = t("没有匹配的词条，请更换筛选或先收藏词条。", "No matching entries. Adjust your filters or save an entry first.");
  const reset = () => { consent.checked = false; status.textContent = ""; };
  panel.addEventListener("toggle", () => { if (!panel.open) reset(); }, { signal });
  save.addEventListener("click", () => {
    const withNotes = consent.checked;
    reset();
    try {
      const { count, text, omitted } = checklist(rows, datasets(), withNotes);
      if (!count) { status.textContent = empty; return; }
      download(text);
      status.textContent = t(`已导出 ${count} 个词条。`, count === 1 ? "Exported 1 entry." : `Exported ${count} entries.`);
      if (omitted) status.append(t(`已略过 ${omitted} 条含链接、路径或受限内容的笔记。`,
        ` Skipped notes with addresses, file paths or restricted text (${omitted}).`));
    } catch {
      status.textContent = t("导出失败，请检查浏览器是否允许下载。", "Export failed. Check whether your browser allows downloads.");
    }
  }, { signal });
  return (count: number) => {
    reset();
    section.hidden = caption.hidden = !rows.length;
    save.disabled = consent.disabled = !count;
    scope.textContent = count ? t(`${count} 个词条 · 不含已保存的筛选`,
      `${count} matching ${count === 1 ? "entry" : "entries"} · Saved filters excluded`) : empty;
  };
}
