import { button as makeButton, element } from "../dom";
import type { DatasetChoice, EntryIdentity } from "../api/types";
import { datasetVersion, linkedDatasets } from "../dataset-selection";
import { ENTITY_TYPE_LABELS_EN, ENTRY_TYPE_LABELS_ZH, isEn, t } from "../i18n";
import { acquisitionRecord, bossMember, entryHash, relationRecord, resolveRoute, selectionHref, skillPairRecord } from "../router";
import { parseDetailState, serializeDetailState } from "./state";
import { isMentionAnchor } from "./chapter-mentions";

export function entryTypeLabel(kind: string, fallback = kind): string {
  const labels = isEn() ? ENTITY_TYPE_LABELS_EN : ENTRY_TYPE_LABELS_ZH;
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
    const line = element("p", "entry-aliases", t("也称：", "Also known as: ") + names);
    return line;
  }
  const list = element("details", "entry-aliases");
  const summary = element("summary", undefined, t("检索别名", "Search aliases"));
  list.append(summary, names);
  return list;
}

export function shareUrl(dataset: string, entityId: string, current: string, setup?: URLSearchParams): string {
  const source = new URL(current, location.href);
  const { route } = resolveRoute(source.hash);
  const selection = linkedDatasets(source.searchParams);
  const href = new URL(selectionHref(dataset, selection.includes(dataset) ? selection : [], entryHash(entityId)), location.href);
  if (route.kind === "entry" && route.entityId === entityId) {
    if (!route.query.has("upgrade") && route.query.has("upgrade_level")) {
      route.query.set("upgrade", route.query.get("upgrade_level") ?? "");
    }
    const query = serializeDetailState(parseDetailState(route.query));
    if (dataset === "eldenring" && entityId.startsWith("er:weapon:") && setup) {
      for (const [key, value] of setup) query.set(key, value);
    }
    const anchor = route.query.get("anchor");
    if (anchor && route.query.getAll("anchor").length === 1 && /^(?:guide-excerpt|(?:section|skill|quest-stage)-[a-z0-9.:_-]{1,240})$/i.test(anchor)) {
      query.set("anchor", anchor);
      const edition = route.query.get("edition") ?? "";
      const member = bossMember(route.query, edition);
      if (dataset === "eldenring" && member && /^er:[a-z_]+:[a-z0-9.:_-]{1,180}$/i.test(member)) {
        query.set("enemy", member);
        if (route.query.has("variant")) query.set("variant", route.query.get("variant")!);
        query.set("edition", edition);
      }
      const record = acquisitionRecord(route.query);
      if (record && dataset === "eldenring") {
        query.set("record", record.id);
        query.set("edition", record.build);
      }
      const relation = relationRecord(route.query);
      if (relation && !dataset.endsWith("-guide")) {
        query.set("relation", relation.id);
        query.set("edition", relation.build);
      }
      const pair = skillPairRecord(route.query);
      if (pair && !dataset.endsWith("-guide")) {
        for (const id of pair.ids) query.append("skill", id);
        query.set("edition", pair.build);
      }
      const mention = route.query.get("mention");
      if (isMentionAnchor(anchor) && mention && route.query.getAll("mention").length === 1
        && /^er:[a-z_]+:[a-z0-9.:_-]{1,180}$/i.test(mention)) {
        query.set("mention", mention);
      }
    }
    if (query.size) href.hash += "?" + query;
  }
  return href.href;
}

export function copyEntryLink(dataset: string, entityId: string, currentUrl: () => string,
  setup?: () => URLSearchParams | undefined): HTMLElement {
  const control = element("span", "save-control entry-share");
  const button = makeButton(t("复制链接", "Copy link"));
  const status = element("small");
  status.setAttribute("role", "status");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(shareUrl(dataset, entityId, currentUrl(), setup?.()));
      status.textContent = t("链接已复制", "Link copied");
    } catch {
      status.textContent = t("请从地址栏复制链接", "Copy the link from the address bar");
    }
  });
  control.append(button, status);
  return control;
}
