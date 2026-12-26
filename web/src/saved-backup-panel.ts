import { t } from "./i18n";
import type { SavedLibrary } from "./saved";
import { BACKUP_LIMIT, BackupError, RECORD_LIMIT, confirmBackup, exportBackup, previewBackup, type SavedPlan } from "./saved-backup";
import { savedSource, type SavedDatasets } from "./saved-context";
import { element } from "./saved-row";

function action(className: string, label: string): HTMLButtonElement {
  const button = element("button", "button " + className, label);
  button.type = "button";
  return button;
}

function downloadBackup(text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `elden-ring-saved-${new Date().toISOString().slice(0, 10)}.json`;
  document.body.append(link);
  try { link.click(); } finally {
    link.remove();
    URL.revokeObjectURL(url);
  }
}

function errorText(error: unknown): string {
  if (error instanceof BackupError) {
    if (error.code === "version") return t("此备份版本暂不支持。请更新应用后重试。", "This backup version is unsupported. Update the app and try again.");
    if (error.code === "count" || error.code === "size") {
      return t(`单个备份上限约为 2 MB，最多 ${RECORD_LIMIT} 条记录。`, `Backups are limited to about 2 MB and ${RECORD_LIMIT} records.`);
    }
  }
  return t("无法读取此文件。请选择从收藏页导出的备份。", "Could not read this file. Choose a backup exported from Saved.");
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
    const n = unavailable.length;
    const label = registry
      ? t(`暂不可用的资料库（${n}），仍可导入收藏`, `Saves from unavailable libraries (${n}) can still be imported`)
      : t(`查看尚未核对的资料库（${n}）`, `View unverified libraries (${n})`);
    details.append(element("summary", "", label), element("p", "", unavailable.join(" · ")));
    list.append(details);
  }
  return list;
}

function previewPresets(plan: NonNullable<SavedPlan["presets"]>, registry?: SavedDatasets) {
  const { additions, duplicates, conflicts, skipped } = plan;
  const info = element("div", "saved-backup__preset-preview");
  info.append(element("p", "", t(
    `常用组合 · 新增 ${additions.length} 个 · 重复 ${duplicates} 个 · 同名冲突 ${conflicts} 个 · 跳过 ${skipped} 个`,
    `Presets · ${additions.length} new · ${duplicates} duplicate · ${conflicts} name conflicts · ${skipped} skipped`,
  )));
  if (plan.blocked) info.append(element("p", "muted", t(
    "本机组合暂不可写或数据不完整，本次仅导入收藏。", "Local presets are unavailable or damaged. Only saved items can be imported.",
  )));
  if (conflicts) info.append(element("p", "muted", t(
    "同名但成员或顺序不同的组合保留本机版本。", "Existing presets win if the same name has a different list or order.",
  )));
  if (!additions.length) return info;
  const details = element("details", "saved-backup__other-sources");
  details.append(element("summary", "", t(
    "查看新增组合和库顺序，首项为首选库", "View new presets in order, preferred library first",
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
    "本机备份所有库的收藏、进度和已保存筛选。文件含搜索词，默认不含笔记和常用组合。",
    "Back up saves, progress and filters from all libraries locally. Search terms are included. Notes and presets are optional.",
  ));
  const controls = element("div", "saved-backup__controls");
  const notes = element("label", "saved-backup__notes");
  const includeNotes = element("input", "saved-backup__include-notes");
  includeNotes.type = "checkbox";
  includeNotes.autocomplete = "off";
  notes.append(includeNotes, t("本次导出包含笔记", "Include notes this time"));
  const presets = element("label", "saved-backup__notes saved-backup__presets");
  const includePresets = element("input", "saved-backup__include-presets");
  includePresets.type = "checkbox";
  includePresets.autocomplete = "off";
  presets.append(includePresets, t("本次包含常用组合及名称", "Include presets and names this time"));
  panel.addEventListener("toggle", () => {
    if (!panel.open) includePresets.checked = includeNotes.checked = false;
  }, { signal });
  const save = action("button--secondary saved-backup__export", t("导出备份", "Export backup"));
  const pick = element("input", "saved-backup__file");
  pick.type = "file";
  pick.accept = ".json,application/json";
  pick.hidden = true;
  const upload = action("button--quiet saved-backup__import", t("选择备份文件", "Choose backup"));
  const limit = element("small", "muted", t(
    `兼容旧版备份 · 文件大小上限约 2 MB，最多 ${RECORD_LIMIT} 条记录`,
    `Older backups supported · About 2 MB and up to ${RECORD_LIMIT} records per file`,
  ));
  controls.append(notes, presets, save, upload, pick, limit);
  const status = element("p", "saved-backup__status");
  status.setAttribute("role", "status");
  const preview = element("div", "saved-backup__preview");
  const receipt = element("div", "saved-backup__receipt");
  receipt.setAttribute("role", "status");
  body.append(help, controls, status, preview, receipt);
  panel.append(summary, body);
  let generation = 0;

  function reset(): number {
    preview.replaceChildren();
    status.textContent = "";
    pick.value = "";
    return ++generation;
  }

  save.onclick = () => {
    reset();
    try {
      const { text, count, skipped, omittedNotes, presetCount, omittedPresets, presetsLimited } =
        exportBackup(library, includeNotes.checked, includePresets.checked);
      if (count || presetCount) downloadBackup(text);
      const message = presetCount ? t(`已导出 ${count} 条记录和 ${presetCount} 个组合。`,
        `Exported ${count} saved items and ${presetCount} presets.`)
        : count ? t(`已导出 ${count} 条记录。`, `Exported ${count} items.`)
        : t("暂无可导出的收藏。", "No saved items to export.");
      status.textContent = message + (skipped
        ? t(`跳过 ${skipped} 条无效或重复记录。`, ` Skipped ${skipped} invalid or duplicate items.`) : "");
      if (omittedNotes) status.append(t(`${omittedNotes} 条笔记含链接、路径或受限字符，未写入文件。`,
        ` ${omittedNotes} notes with links, paths or restricted content were omitted.`));
      if (omittedPresets) status.append(t(`跳过 ${omittedPresets} 个无效、重复或含受限内容的组合。`,
        ` Skipped ${omittedPresets} invalid, duplicate or restricted presets.`));
      if (presetsLimited) status.append(t("组合存储异常，仅导出当前可读的组合。",
        " Preset storage is unavailable or damaged. Only readable presets were included."));
    } catch (error) {
      status.textContent = error instanceof BackupError ? errorText(error)
        : t("导出失败，请检查浏览器是否允许下载。", "Export failed. Check whether your browser allows downloads.");
    } finally {
      includeNotes.checked = includePresets.checked = false;
    }
  };

  function commit(plan: SavedPlan): void {
    reset();
    const result = confirmBackup(plan, library);
    if (!result.added) {
      status.textContent = result.failed
        ? t("浏览器无法写入收藏或组合，原记录已保留。请检查可用空间或存储权限。",
          "Could not save the import. Your original items are intact. Check storage space and permissions.")
        : t("没有新增记录，本机收藏与组合已保留。", "Nothing added. Local saves and presets were kept.");
      upload.focus();
      return;
    }
    changed();
    const undo = action("button--quiet saved-backup__undo", t("撤销本次导入", "Undo import"));
    const report = element("span", "", result.failed
      ? t(`写入中断，仍有 ${result.added} 条新增可撤销。原收藏已保留。`,
          `Import stopped with ${result.added} additions. Undo to remove them. Original saves were kept.`)
      : t(`已合并 ${result.added} 条。离开收藏页或再次导入前，可撤销本次新增。`,
          `Added ${result.added} items. You can undo before leaving Saved or importing again.`));
    if (result.addedPresets) report.append(t(`其中常用组合 ${result.addedPresets} 个。`,
      ` Includes ${result.addedPresets} presets.`));
    if (result.changedPresets) report.append(t(`另有 ${result.changedPresets} 个组合已变更，保留本机版本。`,
      ` Kept ${result.changedPresets} presets changed since the preview.`));
    receipt.replaceChildren(report, undo);
    undo.onclick = () => {
      if (signal.aborted) return;
      reset();
      const { removed, remaining, changed: edited } = result.undo();
      if (removed) changed();
      if (remaining) {
        report.textContent = t(`还有 ${remaining} 条无法撤销，请检查浏览器存储权限后重试。`,
          `Could not undo ${remaining} additions. Check storage permissions and retry.`);
      } else {
        receipt.textContent = t(`已撤销 ${removed} 条新增。`, `Undid ${removed} additions.`)
          + (edited ? t(`另有 ${edited} 条已发生变化，未作处理。`, ` Left ${edited} changed items untouched.`) : "");
        upload.focus();
      }
    };
    undo.focus();
  }

  function review(plan: SavedPlan, step: number): void {
    const { additions, skipped, duplicates } = plan;
    status.textContent = t(`新增 ${additions.length} 条 · 重复 ${duplicates} 条 · 跳过 ${skipped} 条`,
      `${additions.length} new · ${duplicates} duplicate · ${skipped} skipped`);
    if (skipped) preview.append(element("p", "muted", t(
      "已跳过格式不符或包含无效链接的记录。", "Skipped invalid records or unsupported links.",
    )));
    if (plan.presets) preview.append(previewPresets(plan.presets, datasets()));
    const total = additions.length + (plan.presets?.additions.length ?? 0);
    if (!total) return;
    const list = previewSources(additions, datasets());
    const note = element("p", "muted", t(
      "只添加新记录，保留本机已有收藏、进度、笔记和组合。", "Only new items are added. Current saves, progress, notes and presets are kept.",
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
  }

  upload.onclick = () => pick.click();
  pick.onchange = async () => {
    const file = pick.files?.[0];
    const step = reset();
    if (!file) return;
    try {
      if (file.size > BACKUP_LIMIT) throw new BackupError("size");
      if (!/\.json$/i.test(file.name)) throw new BackupError("format");
      status.textContent = t("正在读取备份…", "Reading backup…");
      const bytes = await file.arrayBuffer();
      if (signal.aborted || generation !== step) return;
      const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      review(previewBackup(text, library), step);
    } catch (error) {
      if (!signal.aborted && generation === step) status.textContent = errorText(error);
    }
  };
  return panel;
}
