import type { DatasetChoice, EntryDetailResponse, SkillData } from "../api/types";
import { compareGroupForType, node, sectionByKind } from "../compare-fields";
import { compareHash } from "../compare-state";
import { datasetScopeLabel, datasetShortName, isGuideDataset, isNameOnlyCatalog } from "../dataset-selection";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import {
  acquisitionLocationLabel, formatRegionAndLocation, isActionableAcquisitionRecord, methodLabel, regionName, trackerClue,
} from "./acquisition-view";
import { citedBaseEntry, extractPublicDiffRows, publicDiffCoverage } from "./diff-view";
import { entryEdition, entryTypeLabel } from "./entry-controls";
import { guideExcerpt } from "./entry-summary";
import { appendGuideSources } from "./source-links";
import { detailHash, parseDetailState } from "./state";
import {
  fieldTitles, readableArticle, readingFields, visible, type GuideLabels, type ReadingArticle as Article, type ReadingField,
} from "./world-reading-fields";
import "./world-reading-fields.css";

export function readingLibraryName(choice: DatasetChoice) {
  return datasetShortName(choice) + (isNameOnlyCatalog(choice) ? " · " + datasetScopeLabel(choice) : "");
}

export function canCompareArticle(choice: DatasetChoice) {
  return !isNameOnlyCatalog(choice) && (!isGuideDataset(choice) || Boolean(choice.mod_collection));
}

export function currentSlot(query: URLSearchParams) {
  const state = parseDetailState(query);
  return { context: state.context || undefined, affinity: state.affinity || undefined, upgrade: state.upgradeLevel ?? undefined };
}

function content(detail: EntryDetailResponse, kind: string) {
  const section = sectionByKind(detail, kind);
  return section && ["available", "partial"].includes(section.availability) ? section.data : undefined;
}

function lines(values: string[], limit = 3) {
  const items = [...new Set(values.filter(Boolean))];
  if (!items.length) return;
  const list = node("div", "world-reading__lines");
  const more = node("details");
  const rest = items.length - limit;
  more.append(node("summary", "", t("再看 " + rest + " 项", "Show " + rest + " more")));
  items.forEach((item, i) => (i < limit ? list : more).append(node("p", "", item)));
  if (rest > 0) list.append(more);
  return list;
}

function shortOverview(body?: HTMLElement | null) {
  if (!body || body.querySelector("details")) return body;
  const text = body.textContent ?? "";
  const characters = Array.from(text);
  if (characters.length < 170) return body;
  let end = 116;
  while (end > 48 && !/[。！？.!?\n]/.test(characters[end - 1]!)) end--;
  if (end === 48) end = 116;
  const block = node("div", "world-reading__lines");
  const intro = body.querySelector("p") ?? body;
  intro.textContent = characters.slice(0, end).join("").trimEnd();
  const more = node("details");
  const rest = node("p", "detail-description", characters.slice(end).join("").trimStart());
  if (body.lang) rest.lang = body.lang;
  more.append(node("summary", "", t("继续阅读", "Read on")), rest);
  block.append(body, more);
  return block;
}

function about({ detail, choice }: Article, values: string[]) {
  if (values.length || detail.mod_item) return shortOverview(lines(values));
  const overview = sectionByKind(detail, "overview");
  if (overview && !["available", "partial"].includes(overview.availability)) return;
  const entry = { ...detail.entry, description: visible(detail.entry.description) || visible(overview?.data?.description) };
  if (isGuideDataset(choice) && detail.entry.availability !== "available") return;
  const excerpt = guideExcerpt(entry, detail.sections.filter(section => ["available", "partial"].includes(section.availability)));
  return shortOverview(excerpt);
}

function sources({ detail, choice }: Article, values: string[]) {
  const list = lines(values) ?? node("div", "world-reading__lines");
  const overview = sectionByKind(detail, "overview");
  if (isGuideDataset(choice) && overview?.availability === "available" && detail.entry.availability === "available") {
    const refs = detail.mod_item?.sources ?? overview.source_refs;
    if (Array.isArray(refs)) appendGuideSources(list, refs.filter(ref => ref && !ref.revision?.endsWith(" · local item identity and icon only")));
  }
  return list.childElementCount ? list : undefined;
}

function visiblePlace(value: string | null) {
  return value && /\bm\d{2}(?:_\d{2})+\b/.test(value) ? "" : visible(value);
}

function acquisition({ detail, choice }: Article, values: string[]) {
  const records = content(detail, "acquisition")?.records;
  if (Array.isArray(records)) {
    for (const row of records) {
      if (!row || !isActionableAcquisitionRecord(row)) continue;
      const clue = choice.id === "eldenring" && trackerClue(row);
      if (clue) {
        values.push([t("支线获取线索", "Quest clues"), visiblePlace(clue)].filter(Boolean).join(" · "));
        continue;
      }
      const method = methodLabel(row.acquisition_type, row);
      const region = visiblePlace(regionName(row));
      const place = visiblePlace(acquisitionLocationLabel(row));
      let caveat = "";
      if (!place && (row.location || row.location_zh || region)) {
        caveat = t("具体位置待确认。", "Exact location unconfirmed.");
      } else if (!place && !row.source_entity_id && row.acquisition_type === "merchant") {
        caveat = t("商人与出售地点待确认。", "Merchant and location unconfirmed.");
      }
      values.push([method, formatRegionAndLocation(region, place), caveat].filter(Boolean).join(" · "));
    }
  }
  return lines(values);
}

function defaultSkill({ detail, choice }: Article, ids: string[], values: string[]) {
  if (detail.mod_item || isGuideDataset(choice)) return lines(values);
  if (!["weapon", "shield"].includes(detail.entry.entity_type)) return;
  const data: SkillData | null | undefined = content(detail, "skill");
  const defaults = data?.records?.filter(row => row.is_default && row.slot_role === "default_active") ?? [];
  const skill = data?.active_slot ? data.active_slot.default_skill : defaults.length === 1 ? defaults[0] : undefined;
  if (!skill || data?.active_slot?.state === "unresolved" || !skill.is_default || skill.slot_role !== "default_active"
    || skill.resolution_status !== "resolved" || !skill.entity_id || (!skill.name_zh && !skill.name_en)) return;
  const link = node("a", "text-link", t("自带 · ", "Default · ") + displayEntryNames(skill.name_zh, skill.name_en).primary);
  link.href = selectionHref(choice.id, ids, entryHash(skill.entity_id));
  return link;
}

function recordedDifferences(article: Article, other: Article) {
  const { choice, detail } = article;
  if (isGuideDataset(choice) || choice.id === "eldenring" || other.choice.id !== "eldenring") return;
  const section = sectionByKind(detail, "dataset_diff");
  if (!section || citedBaseEntry(section, choice.id) !== other.detail.entry.entity_id) return;
  const coverage = publicDiffCoverage(section, choice.id);
  const entries = extractPublicDiffRows(section).filter(row => {
    if (row.canonical === "description") return false;
    return row.canonical !== (isEn() ? "name_en" : "name_zh");
  });
  if (!entries.length && !coverage) return;
  const block = node("section", "world-reading__recorded");
  block.append(node("h3", "", datasetShortName(choice) + t(" · 改动记录", " · Recorded changes from the base game")));
  if (coverage) block.append(node("p", "muted", coverage));
  if (entries.length) {
    block.append(node("p", "muted", t("原版 → Mod，按改动记录的档位显示。",
      "From the article’s own records, shown as base game then mod, independent of your current settings.")));
    const changes = lines(entries.map(row => row.label + " · " + row.vanillaDisplay + " → " + row.modDisplay));
    if (changes) block.append(changes);
  }
  return block;
}

function header({ choice, detail }: Article, ids: string[], query: URLSearchParams) {
  const cell = node("th");
  cell.scope = "col";
  const entry = detail.entry;
  const title = displayEntryNames(entry.name_zh, entry.name_en).primary;
  const link = node("a", "text-link world-reading__entry", title);
  link.href = selectionHref(choice.id, ids, detailHash(entry.entity_id, parseDetailState(query)));
  link.title = isNameOnlyCatalog(choice) ? t("打开目录条目", "Open catalog entry") : t("打开词条", "Open entry");
  const edition = entryEdition(choice);
  cell.append(node("small", "muted", [readingLibraryName(choice), edition].filter(Boolean).join(" · ")), link);
  return cell;
}

export interface ReadingView {
  swapped: boolean;
  heading: number;
  expanded: string[];
  top: number;
  left: number;
  panelTop: number;
  dialogTop: number;
  row?: { field: string; offset: number };
}

function readingLine(area: HTMLElement, panel: HTMLElement) {
  const header = area.querySelector("thead th:last-child")?.getBoundingClientRect();
  return Math.max(area.getBoundingClientRect().top, panel.getBoundingClientRect().top, header?.bottom ?? 0);
}

export function readingView(
  area: HTMLElement, panel: HTMLElement, dialog: HTMLDialogElement, swapped: boolean, heading = -1,
): ReadingView {
  const view: ReadingView = {
    swapped, heading, top: area.scrollTop, left: area.scrollLeft, panelTop: panel.scrollTop, dialogTop: dialog.scrollTop,
    expanded: [...area.querySelectorAll("details[open]")].map(item => item.getAttribute("data-reading-field") ?? "recorded"),
  };
  if (view.top || view.panelTop) {
    const line = readingLine(area, panel);
    for (const row of area.querySelectorAll<HTMLElement>("[data-reading-row]")) {
      const bounds = row.getBoundingClientRect();
      if (bounds.top <= line && bounds.bottom > line) {
        view.row = { field: row.dataset.readingRow!, offset: bounds.top - line };
        break;
      }
    }
  }
  return view;
}

export function restoreReadingView(area: HTMLElement, panel: HTMLElement, dialog: HTMLDialogElement, view: ReadingView) {
  for (const item of area.querySelectorAll("details")) {
    item.open = view.expanded.includes(item.dataset.readingField ?? "recorded");
  }
  area.scrollLeft = view.left;
  area.scrollTop = view.top;
  panel.scrollTop = view.panelTop;
  dialog.scrollTop = view.dialogTop;
  // In short landscape windows the surrounding panel owns the scroll instead of the table.
  if (view.row) {
    const row = [...area.querySelectorAll<HTMLElement>("[data-reading-row]")].find(item => item.dataset.readingRow === view.row?.field);
    if (row) {
      const scroller = area.scrollHeight > area.clientHeight ? area : panel;
      scroller.scrollTop += row.getBoundingClientRect().top - readingLine(area, panel) - view.row.offset;
    }
  }
  area.querySelectorAll<HTMLAnchorElement>(".world-reading__entry")[view.heading]?.focus({ preventScroll: true });
}

export function readTogether(
  left: Article, right: Article, ids: string[], query: URLSearchParams, rightQuery = new URLSearchParams(),
) {
  const body = node("div", "world-reading__body");
  const table = node("table");
  table.setAttribute("aria-label", t("跨库词条并读", "Read entries across libraries"));
  const headings = table.createTHead().insertRow();
  headings.append(node("th", "", t("词条", "Entry")),
    header(left, left.linkSelection ?? ids, query), header(right, right.linkSelection ?? ids, rightQuery));
  const rows = table.createTBody();
  const articles = [left, right];
  const labels: [GuideLabels, GuideLabels] = [new Map(), new Map()];
  const fields = [readingFields(left, labels[0]), readingFields(right, labels[1])] as const;
  function row(field: ReadingField | "type" | "about", title: string, shared?: { key: string; pair: [string, string] }) {
    const rowKey = shared ? field + "/" + shared.key : field;
    const cells = articles.map((article, index) => {
      const { choice, detail } = article;
      const namesOnly = !readableArticle(article);
      const values = fields[index]?.get(field) ?? [];
      let value: HTMLElement | null | undefined;
      if (field === "type") {
        const entry = detail.entry;
        const hint = namesOnly ? "" : visible(isEn() ? entry.disambiguation_hint_en : entry.disambiguation_hint);
        const type = entryTypeLabel(entry.detail_kind, entry.entity_type);
        value = lines([[...new Set([type, ...values])].join(" · "), hint]);
      } else if (!namesOnly) {
        if (shared) value = lines([shared.pair[index]!]);
        else if (field === "about") value = about(article, values);
        else if (field === "acquisition") value = acquisition(article, [...values]);
        else if (field === "skill") value = defaultSkill(article, article.linkSelection ?? ids, values);
        else if (field === "sources") value = sources(article, values);
        else value = lines(values, field === "other" ? 1 : field === "effects" ? 2 : 3);
      }
      value?.querySelectorAll("details").forEach((item, i) => {
        item.dataset.readingField = [choice.id, rowKey, i].join("/");
      });
      return { namesOnly, value, choice };
    });
    const populated = cells.filter(cell => cell.value);
    if (!populated.length) return;
    const line = rows.insertRow();
    line.dataset.readingRow = rowKey;
    const name = node("th", "", title);
    name.scope = "row";
    line.append(name);
    if (populated.length === 1 && !cells.some(cell => cell.namesOnly)) {
      line.classList.add("world-reading__single");
      name.append(node("small", "", readingLibraryName(populated[0]!.choice)));
      const value = populated[0]!.value!;
      if ((value.textContent?.length ?? 0) > 150) {
        line.classList.add("world-reading__wide");
        const cell = line.insertCell();
        cell.colSpan = 2;
        cell.append(value);
        return;
      }
    }
    for (const { namesOnly, value } of cells) {
      const cell = line.insertCell();
      if (value) {
        cell.append(value);
      } else if (namesOnly) {
        cell.append(node("span", "muted", t("未公开", "Not public")));
      } else {
        const blank = node("span", "muted", "—");
        blank.setAttribute("aria-label", t("未收录", "Not recorded"));
        blank.title = t("未收录", "Not recorded");
        cell.className = "world-reading__blank";
        cell.append(blank);
      }
    }
  }
  row("type", t("类型", "Type"));
  row("about", t("用途与说明", "Use & description"));
  for (const field of Object.keys(fieldTitles) as ReadingField[]) {
    // Exact labels can be aligned even when guide authors list them in a different order.
    // Never equate the two values or strip level and tier qualifiers from either heading.
    const a = labels[0].get(field), b = labels[1].get(field);
    if (a && b && (a.size > 1 || b.size > 1)) {
      const keys = [...a.keys()].filter(key => a.get(key) && a.get(key)?.title === b.get(key)?.title)
        .sort((x, y) => x.localeCompare(y, "zh-CN", { numeric: true }));
      if (keys.length <= 5) for (const key of keys) {
        const one = a.get(key)!, two = b.get(key)!;
        row(field, one.title, { key, pair: [one.value, two.value] });
        fields[0].set(field, fields[0].get(field)?.filter(value => value !== one.line) ?? []);
        fields[1].set(field, fields[1].get(field)?.filter(value => value !== two.line) ?? []);
      }
    }
    const [zh, en] = fieldTitles[field];
    row(field, t(zh, en));
  }
  body.append(table);
  const hasCatalog = articles.some(article => !readableArticle(article));
  const existing = !hasCatalog && (recordedDifferences(left, right) ?? recordedDifferences(right, left));
  if (existing) {
    existing.dataset.readingRow = "recorded";
    body.append(existing);
  }
  const footer = node("div", "world-reading__footer");
  footer.append(node("p", "muted", hasCatalog
    ? t("目录仅展示名称与分类，无法据此判断内容差异。", "Catalog entries show only names and categories. Other details cannot be compared.")
    : t("各库按自身资料展示。未收录不等于没有，不据此计算差值。",
      "Each library uses its own records. Missing information is unknown. No differences are calculated here.")));
  const group = compareGroupForType(left.detail.entry.entity_type);
  if (!hasCatalog && group && group === compareGroupForType(right.detail.entry.entity_type)
      && articles.every(article => canCompareArticle(article.choice))) {
    const link = node("a", "button button--secondary", t("并排对比", "Compare"));
    link.href = selectionHref(left.choice.id, ids, compareHash([
      { dataset: left.choice.id, id: left.detail.entry.entity_id, ...currentSlot(query) },
      { dataset: right.choice.id, id: right.detail.entry.entity_id, ...currentSlot(rightQuery) },
    ]));
    footer.append(link);
  }
  body.append(footer);
  return body;
}
