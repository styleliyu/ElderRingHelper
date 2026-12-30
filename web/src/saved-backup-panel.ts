import { button, statusElement } from "./dom";
import { t } from "./i18n";
import type { SavedLibrary } from "./saved";
import { BACKUP_LIMIT, BackupError, RECORD_LIMIT, confirmBackup, exportBackup, previewBackup, type SavedPlan } from "./saved-backup";
import { savedSource, type SavedDatasets } from "./saved-context";
import { download, downloadError, exportOption, skippedNotes } from "./saved-checklist";
import { element } from "./saved-row";

function action(className: string, label: string): HTMLButtonElement {
  return button(label, undefined, "button " + className);
}

function errorText(error: unknown): string {
  if (error instanceof BackupError) {
    if (error.code === "version") return t("备份版本不兼容，请更新后重试。", "Unsupported backup version. Update and retry.");
    if (error.code === "count" || error.code === "size") {
      return t(`每份备份上限约 2 MB，最多 ${RECORD_LIMIT} 条记录。`, `Backups are limited to about 2 MB and ${RECORD_LIMIT} records.`);
    }
  }
  return t("无法读取文件，请选择收藏页导出的备份。", "Unreadable file. Choose a backup from Saved.");
}

function previewSources(additions: SavedPlan["additions"], registry?: SavedDatasets) {
  const counts = new Map<string, number>();
  for (const { dataset } of additions) counts.set(dataset, (counts.get(dataset) ?? 0) + 1);
  const local: string[] = [];
  const unavailable: string[] = [];
  for (const [id, count] of counts) {
    const source = savedSource(id, registry, local.length + unavailable.length + 1);
    const group = registry && source.available ? local : unavailable;
    group.push(`${source.short} × ${count}`);
  }
  const list = element("div", "saved-backup__sources");
  if (local.length) list.append(element("p", "", local.join(" · ")));
  if (unavailable.length) {
    const details = element("details", "saved-backup__other-sources");
    const label = registry
      ? t("暂不可用的资料库，仍可导入收藏", "Saves from unavailable libraries can still be imported")
      : t("查看尚未核对的资料库", "View unverified libraries");
    details.append(element("summary", "", label), element("p", "", unavailable.join(" · ")));
    list.append(details);
  }
  return list;
}

function previewCounts(plan: SavedPlan | NonNullable<SavedPlan["presets"]>) {
  const presets = "conflicts" in plan;
  const count = (n: number, zh: string, en: string) => n && t(`${zh} ${n} ${presets ? "个" : "条"}`, n + " " + en);
  return [count(plan.additions.length, "新增", "new"), count(plan.duplicates, "重复", "duplicate"),
    presets && count(plan.conflicts, "同名冲突", "name conflicts"), count(plan.skipped, "跳过", "skipped")]
    .filter(Boolean).join(" · ");
}

function previewPresets(plan: NonNullable<SavedPlan["presets"]>, registry?: SavedDatasets) {
  const { additions, conflicts } = plan;
  const info = element("div", "saved-backup__preset-preview");
  const summary = previewCounts(plan);
  if (summary) info.append(element("p", "", t("常用组合 · ", "Presets · ") + summary));
  if (plan.blocked) info.append(element("p", "muted", t(
    "本机组合不可用，本次只导入收藏。", "Local presets unavailable. Only saves can be imported.",
  )));
  if (conflicts) info.append(element("p", "muted", t(
    "同名组合的资料库或顺序不同时，保留本机版本。", "Conflicts in library lists or order keep the local preset.",
  )));
  if (!additions.length) return info;
  const details = element("details", "saved-backup__other-sources");
  details.append(element("summary", "", t(
    "查看新增组合，首项为首选资料库", "View new presets in order, preferred library first",
  )));
  details.ontoggle = () => {
    if (!details.open || details.childElementCount > 1) return;
    for (const preset of additions) {
      const labels = preset.ids.map((id, index) => {
        const source = savedSource(id, registry, index + 1);
        return source.short + (source.available ? "" : t("（暂不可用）", " (unavailable)"));
      });
      details.append(element("p", "", [preset.name, labels.join(" → ")].join(" · ")));
    }
  };
  info.append(details);
  return info;
}

export function backupPanel(
  library: SavedLibrary, datasets: () => SavedDatasets | undefined, changed: () => void, signal: AbortSignal,
): HTMLDetailsElement {
  const panel = element("details", "saved-backup");
  const summary = element("summary", "saved-backup__summary", t("备份与导入", "Backup & import"));
  const body = element("div", "saved-backup__body");
  const help = element("p", "muted", t(
    "备份所有资料库的收藏、进度、筛选和搜索词。",
    "Includes saves, progress, filters and search terms from all libraries.",
  ));
  const controls = element("div", "saved-backup__controls");
  const [notes, includeNotes] = exportOption("backup", t("本次导出笔记", "Include notes this time"));
  const [presets, includePresets] = exportOption("backup", t("本次导出常用组合及名称", "Include presets and names this time"), "presets");
  const save = action("button--secondary saved-backup__export", t("导出备份", "Export backup"));
  const pick = element("input", "saved-backup__file");
  pick.type = "file";
  pick.accept = ".json,application/json";
  pick.hidden = true;
  const upload = action("button--quiet saved-backup__import", t("选择备份文件", "Choose backup"));
  controls.append(notes, presets, save, upload, pick);
  const status = statusElement("p", "saved-backup__status");
  const preview = element("div", "saved-backup__preview");
  const receipt = statusElement("div", "saved-backup__receipt");
  body.append(help, controls, status, preview, receipt);
  panel.append(summary, body);
  let generation = 0;
  let reading = false;

  function reset(): number {
    reading = false;
    preview.replaceChildren();
    status.textContent = "";
    pick.value = "";
    return ++generation;
  }

  panel.addEventListener("toggle", () => {
    if (panel.open) return;
    includeNotes.checked = includePresets.checked = false;
    reset();
  }, { signal });
  panel.addEventListener("keydown", event => {
    if (event.key !== "Escape" || (!reading && !preview.childElementCount)) return;
    event.preventDefault();
    event.stopPropagation();
    reset();
    upload.focus();
  }, { signal });

  save.onclick = () => {
    reset();
    try {
      const { text, count, skipped, omittedNotes, limited, presetCount, omittedPresets, presetsLimited } =
        exportBackup(library, includeNotes.checked, includePresets.checked);
      if (count || presetCount) download(text, "saved");
      const totals = [count && t(count + " 条记录", count + " items"),
        presetCount && t(presetCount + " 个组合", presetCount + " presets")].filter(Boolean).join(t("和", " and "));
      const message = totals ? t(`已导出 ${totals}。`, `Exported ${totals}.`)
        : limited ? "" : t("暂无可导出的收藏。", "No saved items to export.");
      status.textContent = message + (skipped
        ? t(`跳过 ${skipped} 条无效或重复记录。`, ` Skipped ${skipped} invalid or duplicate items.`) : "");
      if (limited) status.append(t("有收藏无法读取，请重试。", " Some saves could not be read. Retry the export."));
      if (omittedNotes) status.append(skippedNotes(omittedNotes));
      if (omittedPresets) status.append(t(`跳过 ${omittedPresets} 个无效、重复或含受限内容的组合。`,
        ` Skipped ${omittedPresets} invalid, duplicate or restricted presets.`));
      if (presetsLimited) status.append(t("部分组合无法读取，只导出可用的组合。",
        " Preset storage is unavailable or damaged. Only readable presets were included."));
    } catch (error) {
      status.textContent = error instanceof BackupError ? errorText(error) : downloadError();
    } finally {
      includeNotes.checked = includePresets.checked = false;
      status.scrollIntoView?.({ block: "nearest" });
    }
  };

  function commit(plan: SavedPlan): void {
    reset();
    const result = confirmBackup(plan, library);
    if (!result.added) {
      status.textContent = result.failed
        ? t("无法保存收藏或组合，原记录已保留。请检查剩余空间和存储权限。",
          "Could not save the import. Your original items are intact. Check storage space and permissions.")
        : t("没有新增记录，本机收藏与组合已保留。", "Nothing added. Local saves and presets were kept.");
      upload.focus();
      return;
    }
    changed();
    const undo = action("button--quiet saved-backup__undo", t("撤销本次导入", "Undo import"));
    const report = element("span", "", result.failed
      ? t(`导入中断。原收藏已保留，仍可撤销新增的 ${result.added} 条。`,
          `Import stopped with ${result.added} additions. Undo to remove them. Original saves were kept.`)
      : t(`已合并 ${result.added} 条。离开收藏页或再次导入前，可撤销本次新增。`,
          `Added ${result.added} items. You can undo before leaving Saved or importing again.`));
    if (result.addedPresets) report.append(t(`其中常用组合 ${result.addedPresets} 个。`,
      ` Includes ${result.addedPresets} presets.`));
    if (result.changedPresets) report.append(t(`另有 ${result.changedPresets} 个组合已变更，保留本机版本。`,
      ` Kept ${result.changedPresets} presets changed since the preview.`));
    receipt.replaceChildren(report, undo);
    let removed = 0, edited = 0;
    undo.onclick = () => {
      if (signal.aborted) return;
      reset();
      const attempt = result.undo();
      const { remaining } = attempt;
      removed += attempt.removed;
      edited += attempt.changed;
      if (attempt.removed || attempt.changed) changed();
      if (remaining) {
        undo.textContent = t("重试撤销", "Retry undo");
        report.textContent = t(`还有 ${remaining} 条无法撤销，请检查存储权限。`,
          `Could not undo ${remaining} additions. Check storage permissions.`);
      } else {
        receipt.textContent = t(`已撤销 ${removed} 条新增。`, `Undid ${removed} additions.`)
          + (edited ? t(`另有 ${edited} 条已更改，未撤销。`, ` Left ${edited} changed items untouched.`) : "");
        upload.focus();
      }
    };
    undo.focus();
  }

  function review(plan: SavedPlan, step: number): void {
    const { additions, skipped } = plan;
    status.textContent = previewCounts(plan);
    if (skipped) preview.append(element("p", "muted", t(
      "已跳过格式不符或包含无效链接的记录。", "Skipped invalid records or unsupported links.",
    )));
    if (plan.presets) preview.append(previewPresets(plan.presets, datasets()));
    const total = additions.length + (plan.presets?.additions.length ?? 0);
    if (!total) {
      if (!status.textContent && !preview.textContent) status.textContent = t("没有可导入的记录。", "No items to import.");
      return;
    }
    const list = previewSources(additions, datasets());
    const note = element("p", "muted", t(
      "只添加新记录，保留已有收藏、进度、笔记和组合。", "Existing saves, progress, notes and presets are kept.",
    ));
    const notesCount = additions.filter(({ item }) => item.note).length;
    if (notesCount) note.append(t(`其中 ${notesCount} 条含笔记。`, ` Includes ${notesCount} notes.`));
    const add = action("button--primary saved-backup__confirm", t(`确认添加 ${total} 条`, `Add ${total} items`));
    const cancel = action("button--quiet saved-backup__cancel", t("取消", "Cancel"));
    add.onclick = () => { if (!signal.aborted && generation === step) commit(plan); };
    cancel.onclick = () => { reset(); upload.focus(); };
    const buttons = element("div", "saved-backup__controls");
    buttons.append(add, cancel);
    preview.append(list, note, buttons);
    if (document.activeElement === upload) preview.scrollIntoView?.({ block: "nearest" });
  }

  upload.onclick = () => pick.click();
  pick.onchange = async () => {
    const file = pick.files?.[0];
    const step = reset();
    if (!file) return;
    try {
      if (file.size > BACKUP_LIMIT) throw new BackupError("size");
      if (!/\.json$/i.test(file.name)) throw new BackupError("format");
      reading = true;
      status.textContent = t("正在读取备份…", "Reading backup…");
      const bytes = await file.arrayBuffer();
      if (signal.aborted || generation !== step) return;
      const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      review(previewBackup(text, library), step);
    } catch (error) {
      if (!signal.aborted && generation === step) status.textContent = errorText(error);
    } finally {
      if (generation === step) reading = false;
    }
  };
  return panel;
}
