import { isEn, t } from "../i18n";
import type { EntryDetailPageOptions } from "./page";

function publicChapter(options: EntryDetailPageOptions) {
  const owner = options.api.datasetId;
  const anchors = options.query.getAll("readFrom");
  const anchor = anchors[0];
  if (anchors.length !== 1 || !anchor || !/^section-(?:catalog-navigation|overview|biography|dataset-diff|starting-class|equipment|weapon|armor|spell|acquisition|skill|mechanic|guide-links|evidence)$/.test(anchor)
    || !/^[a-z][a-z0-9-]{0,47}$/.test(owner) || !/^er:[a-z_]+:[a-z0-9.:_-]{1,240}$/i.test(options.entityId)
    || (options.selectedDatasets?.length ?? 1) !== 1) return;
  const prefix = owner === "eldenring" ? "" : "/datasets/" + owner;
  return prefix + "/entries/" + encodeURIComponent(options.entityId) + (isEn() ? "?lang=en" : "") + "#" + anchor;
}

export function configureEntryBack(back: HTMLAnchorElement, options: EntryDetailPageOptions) {
  if (!options.acquisitionOrigin && !options.returnEntryHash && !options.returnIndexTitle) {
    const chapter = publicChapter(options);
    if (chapter) {
      back.href = chapter;
      back.textContent = t("← 返回阅读页", "← Back to article");
      return;
    }
  }
  back.href = options.acquisitionOrigin?.hash ?? options.returnEntryHash ?? options.returnSearchHash ?? "#/search";
  if (options.acquisitionOrigin) {
    const from = options.acquisitionOrigin.hash;
    back.textContent = from.startsWith("#/map") ? options.api.datasetId === "eldenring"
      ? t("← 返回地点查询", "← Back to locations") : t("← 返回获取指引", "← Back to acquisition guide")
      : from.startsWith("#/topic/") ? t("← 返回专题", "← Back to topic") : t("← 返回物品来源", "← Back to source");
  } else if (options.returnEntryHash) {
    back.textContent = options.returnSection === "skill_links" ? t("← 返回关联装备", "← Back to equipment")
      : options.returnSection === "skill" ? t("← 返回战技", "← Back to skills")
      : options.returnSection === "mentions" ? t("← 返回正文提及", "← Back to mentions")
      : options.returnSection === "crafting-links" ? t("← 返回制作配方", "← Back to crafting")
      : options.returnSection === "cookbook" ? t("← 返回笔记配方", "← Back to cookbook")
      : t("← 返回上一词条", "← Back to previous entry");
  } else if (options.returnIndexTitle) {
    back.textContent = t("← 返回", "← Back to ") + options.returnIndexTitle;
  }
  back.addEventListener("click", (event) => {
    if (options.returnToSearch && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey && !event.defaultPrevented && event.button === 0) {
      event.preventDefault();
      options.returnToSearch();
    }
  });
}
