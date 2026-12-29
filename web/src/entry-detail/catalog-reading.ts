import { button as makeButton, element, textLink } from "../dom";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import { filterLabel } from "../search/catalog";
import { CATEGORIES, coveredCategoryLabel } from "../search/categories";
import { ownsEntry } from "../search/multi-icon-source";
import { entryTypeLabel } from "./entry-controls";

type Navigation = NonNullable<EntryDetailResponse["catalog_navigation"]>;

export function catalogOnly(detail: EntryDetailResponse) {
  return !detail.entry.description?.trim() && !detail.mod_item && !detail.guide_links?.length
    && !detail.sections.some(section => ["available", "partial"].includes(section.availability) && section.data)
    && (Boolean(detail.catalog_navigation) || detail.sections.some(section =>
      section.availability === "restricted_by_profile" || section.availability === "restricted"));
}

export function catalogNavigation(detail: EntryDetailResponse, dataset: string): Navigation | undefined {
  const catalog = detail.catalog_navigation;
  if (!catalog?.filters.length) return;
  const typeTag = catalog.filters.find(link => link.facet === "types");
  if (!typeTag?.value) return;
  const type = typeTag.value;
  const guide = dataset.endsWith("-guide");
  // Guide NPCs retain er:npc:… IDs but appear in the other_npc catalog filter.
  const identityType = guide ? detail.entry.entity_type : type;
  const matchesType = type === identityType || (identityType === "npc" && type === "other_npc");
  if (guide && (!catalogOnly(detail) || !matchesType || !ownsEntry(dataset, detail.entry.entity_id, identityType))) return;
  const seen = new Set([detail.entry.entity_id]);
  const peers = catalog.peers.filter(peer => {
    if (!peer.name?.trim() || seen.has(peer.id) || !ownsEntry(dataset, peer.id, identityType)) return false;
    seen.add(peer.id);
    return true;
  });
  return { filters: guide ? [typeTag] : catalog.filters, peers };
}

export function catalogNotice() {
  const note = element("p", "muted catalog-notice", t("此页暂无词条说明。", "No description is available for this entry."));
  return note;
}

export function sourceOnlyReading(detail: EntryDetailResponse, book: DatasetChoice) {
  const summary = book.catalog_summary;
  if (!book.available || !book.capabilities?.catalog || !summary || book.mod_collection) return;
  const kind = detail.entry.detail_kind;
  const line = catalogNotice();
  // An unspecialized NPC can occur in either directory. Offer both without assigning an identity.
  for (const category of CATEGORIES) {
    const [id, , types] = category;
    const relevant = kind === "npc" ? id === "characters" || id === "creatures" : types.some(type => type === kind);
    if (!relevant || (summary.category_counts?.[id] ?? 0) <= 0) continue;
    const label = coveredCategoryLabel(category, summary.type_counts);
    line.append(textLink("#/search?category=" + id, t(`浏览${label}`, `Browse ${label}`), "text-link"));
  }
  if (line.childElementCount) return line;
}

export function relatedEntry(id: string, name: string, kind?: string) {
  const link = element("a", "text-link entry-topic-link");
  link.href = entryHash(id);
  if (kind) {
    const label = element("small", "muted", entryTypeLabel(kind));
    link.append(label, " ");
  }
  link.append(name);
  const preview = makeButton(t("预览", "Preview"));
  preview.dataset.previewId = id;
  preview.setAttribute("aria-label", t("预览", "Preview ") + link.textContent);
  preview.setAttribute("aria-haspopup", "dialog");
  const row = element("div");
  row.append(link, preview);
  return row;
}

export function appendCatalogPeers(host: HTMLElement, catalog: Navigation, preview = false) {
  if (!catalog.peers.length) return;
  const heading = element("h3", undefined, t("同类词条", "Similar entries"));
  const peers = element("div", "catalog-peers");
  for (const peer of catalog.peers) {
    const name = displayEntryNames(peer.name, peer.name_en).primary;
    if (preview) peers.append(relatedEntry(peer.id, name));
    else {
      const link = textLink(entryHash(peer.id), name, "text-link entry-topic-link");
      peers.append(link);
    }
  }
  host.append(heading, peers);
}

export function hasAcquisitionTags(catalog?: Navigation) {
  return catalog?.filters.some(link => link.facet === "acquisition_types");
}

export function catalogTags(catalog: Navigation, interactive: boolean) {
  const tags = element("div", "catalog-tags");
  const type = catalog.filters.find(link => link.facet === "types")?.value;
  if (!type) return tags;
  const rows = new Map<string, HTMLElement>();
  for (const { facet, value, label } of catalog.filters) {
    const group = facet === "acquisition_types" ? t("获取标签", "Acquisition tags")
      : facet === "regions" || facet === "place_regions" ? t("地区标签", "Region tags") : t("分类与特征", "Attributes");
    let row = rows.get(group);
    if (!row) {
      row = element("div");
      row.className = "detail-tag-list";
      const title = element("small", undefined, group);
      row.append(title);
      tags.append(row);
      rows.set(group, row);
    }
    const tag = element(interactive ? "a" : "span");
    tag.className = "detail-tag";
    tag.textContent = facet === "types" ? entryTypeLabel(value)
      : filterLabel(facet, { value, count: 1, label: label ?? undefined });
    if (tag instanceof HTMLAnchorElement) {
      const params = new URLSearchParams({ type });
      if (facet !== "types") params.set(facet, value);
      tag.classList.add("text-link");
      tag.href = "#/search?" + params;
    }
    row.append(tag);
  }
  if (hasAcquisitionTags(catalog) || catalog.filters.some(link => link.facet === "regions")) {
    const note = element("small", "muted", t("标签仅供分类查找，不能据此确定获取路线。", "These tags are separate filters, not a confirmed route."));
    tags.append(note);
  }
  return tags;
}
