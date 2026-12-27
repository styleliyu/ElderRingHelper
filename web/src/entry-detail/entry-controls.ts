import type { DatasetChoice, EntryIdentity } from "../api/types";
import { datasetVersion, linkedDatasets } from "../dataset-selection";
import { ENTITY_TYPE_LABELS_EN, isEn, t } from "../i18n";
import { acquisitionRecord, entryHash, resolveRoute, selectionHref } from "../router";
import { parseDetailState, serializeDetailState } from "./state";

const TYPE_LABELS: Record<string, string> = {
  npc: "人物与生物", other_npc: "其他 NPC",
  weapon: "武器", ammo: "弹药", shield: "盾牌", armor: "防具", talisman: "护符",
  sorcery: "魔法", incantation: "祷告", spell: "法术", character: "人物", creature: "生物",
  boss: "首领", material: "材料", consumable: "消耗品", item: "物品", location: "地点",
  ash_of_war: "战灰", spirit_ash: "骨灰",
  skill: "战技", class: "职业", mechanic: "机制",
};

export function entryTypeLabel(kind: string, fallback = kind): string {
  const labels = isEn() ? ENTITY_TYPE_LABELS_EN : TYPE_LABELS;
  return labels[kind] ?? labels[fallback] ?? t("词条", "Entry");
}

export function aliasKey(value: string | null | undefined): string {
  return (value ?? "").normalize("NFKC").toLowerCase().replace(/[\p{P}\s]/gu, "");
}

export function entryEdition(dataset?: DatasetChoice): string | null {
  if (!dataset || (dataset.release && dataset.release.dataset !== dataset.id)) return null;
  const release = (dataset.release?.release || dataset.version)?.trim();
  if (!release || !/^[a-z0-9.-]{1,72}(?:\/regulation-\d+)?$/i.test(release)
    || release.includes("..") || !/\d/.test(release)) return null;
  const value = datasetVersion(dataset);
  return /^\d/.test(value) ? "v" + value : value;
}

export function entryAliases(entry: EntryIdentity, guide: boolean): HTMLElement | null {
  const seen = new Set([aliasKey(entry.name_zh), aliasKey(entry.name_en)]);
  const aliases = entry.aliases.map(value => value.trim()).filter(alias => {
    const key = aliasKey(alias);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  if (!aliases.length) return null;
  const names = aliases.join(isEn() ? ", " : "、");
  if (!guide && aliases.length <= 2 && names.length <= 40) {
    const line = document.createElement("p");
    line.className = "entry-aliases";
    line.textContent = t("也称：", "Also known as: ") + names;
    return line;
  }
  const list = document.createElement("details");
  list.className = "entry-aliases";
  const summary = document.createElement("summary");
  summary.textContent = t("检索别名", "Search aliases") + " · " + aliases.length;
  list.append(summary, names);
  return list;
}

export function shareUrl(dataset: string, entityId: string, current: string): string {
  const source = new URL(current, location.href);
  const { route } = resolveRoute(source.hash);
  const selection = linkedDatasets(source.searchParams);
  const href = new URL(selectionHref(dataset, selection.includes(dataset) ? selection : [], entryHash(entityId)), location.href);
  if (route.kind === "entry" && route.entityId === entityId) {
    if (!route.query.has("upgrade") && route.query.has("upgrade_level")) {
      route.query.set("upgrade", route.query.get("upgrade_level") ?? "");
    }
    const query = serializeDetailState(parseDetailState(route.query));
    const anchor = route.query.get("anchor");
    if (anchor && /^(?:guide-excerpt|(?:section|skill|quest-stage)-[a-z0-9.:_-]{1,240})$/i.test(anchor)) {
      query.set("anchor", anchor);
      const record = acquisitionRecord(route.query);
      if (record && dataset === "eldenring") {
        query.set("record", record.id);
        query.set("edition", record.build);
      }
      const mention = route.query.get("mention");
      if (anchor === "section-overview" && mention && route.query.getAll("mention").length === 1
        && /^er:[a-z_]+:[a-z0-9.:_-]{1,180}$/i.test(mention)) {
        query.set("mention", mention);
      }
    }
    if (query.size) href.hash += "?" + query;
  }
  return href.href;
}

export function copyEntryLink(dataset: string, entityId: string, currentUrl: () => string): HTMLElement {
  const control = document.createElement("span");
  control.className = "save-control entry-share";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button--quiet";
  button.textContent = t("复制链接", "Copy link");
  const status = document.createElement("small");
  status.setAttribute("role", "status");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(shareUrl(dataset, entityId, currentUrl()));
      status.textContent = t("链接已复制", "Link copied");
    } catch {
      status.textContent = t("请从地址栏复制链接", "Copy the link from the address bar");
    }
  });
  control.append(button, status);
  return control;
}
