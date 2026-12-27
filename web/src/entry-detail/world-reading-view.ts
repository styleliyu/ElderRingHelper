import type { DatasetChoice, EntryDetailResponse, ModItemFact, SkillData } from "../api/types";
import { compareGroupForType, node, sectionByKind, weaponData, weaponStat } from "../compare-fields";
import { compareHash } from "../compare-state";
import { datasetShortName, isGuideDataset } from "../dataset-selection";
import { ACQUISITION_LABELS_EN, displayEntryNames, isEn, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { LABELS } from "../search/catalog";
import { acquisitionLocationLabel, formatRegionAndLocation, isActionableAcquisitionRecord } from "./acquisition-view";
import { extractPublicDiffRows, publicDiffCoverage } from "./diff-view";
import { entryEdition, entryTypeLabel } from "./entry-controls";
import { guideExcerpt, statContext } from "./registry";
import { internalGuideText } from "./source-links";
import { detailHash, parseDetailState } from "./state";

interface Article {
  detail: EntryDetailResponse;
  choice: DatasetChoice;
}

export function currentSlot(query: URLSearchParams) {
  const state = parseDetailState(query);
  return { context: state.context || undefined, affinity: state.affinity || undefined, upgrade: state.upgradeLevel ?? undefined };
}

const visible = (value: unknown) => typeof value === "string" && !internalGuideText(value) ? value.trim() : "";

function content(detail: EntryDetailResponse, kind: string) {
  const section = sectionByKind(detail, kind);
  return section && ["available", "partial"].includes(section.availability) ? section.data : undefined;
}

function visibleFacts(detail: EntryDetailResponse) {
  const rows: ModItemFact[] = [...(detail.mod_item?.facts ?? [])];
  const version = detail.mod_item?.source_version;
  if (version) rows.push(version);
  return rows.filter(row => row && visible(row.label_zh) && visible(row.label_en)
    && visible(t(row.value_zh, row.value_en)));
}

function factLines(detail: EntryDetailResponse, match: RegExp) {
  return visibleFacts(detail).filter(row => match.test(row.label_zh.trim())).map(row =>
    [t(row.label_zh, row.label_en), t(row.value_zh, row.value_en)].join(" · "));
}

function lines(values: string[]) {
  const items = [...new Set(values.filter(Boolean))];
  if (!items.length) return;
  const list = node("div", "world-reading__lines");
  const more = node("details");
  more.append(node("summary", "", t("其余 " + (items.length - 3) + " 条", "Show " + (items.length - 3) + " more")));
  items.forEach((item, i) => (i < 3 ? list : more).append(node("p", "", item)));
  if (items.length > 3) list.append(more);
  return list;
}

function about({ detail, choice }: Article) {
  const overview = sectionByKind(detail, "overview");
  if (overview && !["available", "partial"].includes(overview.availability)) return;
  const item = detail.mod_item;
  if (item) {
    const summary = visible(t(item.summary_zh, item.summary_en));
    return lines([summary, ...factLines(detail, /^(效果|用途|使用效果|用法|特殊效果|主要效果|装备效果|使用条件)$/)]);
  }
  const entry = { ...detail.entry, description: visible(detail.entry.description) || visible(overview?.data?.description) };
  if (isGuideDataset(choice) && detail.entry.availability !== "available") return;
  return guideExcerpt(entry, detail.sections.filter(section => ["available", "partial"].includes(section.availability)));
}

function acquisition({ detail }: Article) {
  const values = factLines(detail, /^(获取.*|.*路线|所在地|所在位置|位置|出没地点|商人位置|掉落|敌人掉落|兑换地点|初阶替换位置|原版替换位置|开局获取|奖励|售价)$/);
  if (!values.length) {
    for (const row of detail.mod_item?.acquisition_evidence ?? []) {
      values.push(visible(t(row.evidence_zh, row.evidence_en)));
    }
  }
  const records = content(detail, "acquisition")?.records;
  if (Array.isArray(records)) {
    for (const row of records) {
      if (!row || !isActionableAcquisitionRecord(row)) continue;
      const labels = isEn() ? ACQUISITION_LABELS_EN : LABELS;
      const method = Object.hasOwn(labels, row.acquisition_type) ? labels[row.acquisition_type] : "";
      const region = visible(t(row.region_zh, row.region)) || visible(row.region) || visible(row.region_zh);
      const place = visible(acquisitionLocationLabel(row));
      const location = formatRegionAndLocation(/\bm\d{2}(?:_\d{2})+\b/.test(region) ? "" : region, place);
      values.push([method, location].filter(Boolean).join(" · "));
    }
  }
  return lines(values);
}

function defaultSkill({ detail, choice }: Article, ids: string[]) {
  if (detail.mod_item) {
    const explicit = factLines(detail, /^(默认战技|固有战技|自带战技)$/);
    if (explicit.length) return lines(explicit);
    const recorded = factLines(detail, /^(战技|专属战技|武器战技)$/);
    if (recorded.length) return lines([...recorded, t("图鉴未标明默认槽位。", "The guide does not identify a default slot.")]);
    return;
  }
  const data: SkillData | null | undefined = content(detail, "skill");
  const defaults = data?.records?.filter(row => row.is_default && row.slot_role === "default_active") ?? [];
  const skill = data?.active_slot ? data.active_slot.default_skill : defaults.length === 1 ? defaults[0] : undefined;
  if (!skill || data?.active_slot?.state === "unresolved" || !skill.is_default || skill.slot_role !== "default_active"
    || skill.resolution_status !== "resolved" || !skill.entity_id || (!skill.name_zh && !skill.name_en)) return;
  const link = node("a", "text-link", t("自带 · ", "Default · ") + displayEntryNames(skill.name_zh, skill.name_en).primary);
  link.href = selectionHref(choice.id, ids, entryHash(skill.entity_id));
  return link;
}

function conditions({ detail }: Article) {
  const values = factLines(detail, /^(强化|适用版本|版本|资料版本|核对版本|适配范围|能力需求|装备要求|搭配限制)$/);
  const stat = content(detail, "weapon") && weaponStat(detail);
  if (stat) {
    const label = statContext(stat);
    const context = stat.context === "shared" ? t("通用", "Shared") : "";
    const levels = weaponData(detail)?.available_upgrade_levels;
    const cap = levels?.length ? t("已收录至 +", "Recorded up to +") + Math.max(...levels) : "";
    values.unshift([label, context, cap].filter(Boolean).join(" · "));
    if (stat.weight != null && Number.isFinite(stat.weight) && !stat.not_applicable_fields?.includes("weight")) {
      values.push(t("重量", "Weight") + " · " + stat.weight);
    }
  }
  return lines(values);
}

function guideChanges({ detail }: Article) {
  return lines(factLines(detail, /改动|变更|新增|旧版|整包|版本区别|版本变动|版本记录|替换(?!位置)|资料差异|变动|调整|原版区别|相较原版|原版差异/));
}

function recordedDifferences(article: Article, other: Article) {
  const { choice, detail } = article;
  if (isGuideDataset(choice) || choice.id === "eldenring" || other.choice.id !== "eldenring") return;
  const section = sectionByKind(detail, "dataset_diff");
  const data = content(detail, "dataset_diff");
  if (!section || data?.dataset_id !== choice.id || data.paired_dataset_id !== other.choice.id
    || data.paired_entity_id !== other.detail.entry.entity_id || data.status === "removed") return;
  const coverage = publicDiffCoverage(section, choice.id);
  const entries = extractPublicDiffRows(section);
  if (!entries.length && !coverage) return;
  const block = node("section", "world-reading__recorded");
  block.append(node("h3", "", datasetShortName(choice) + t("已收录的原版对照", " · Recorded changes from the base game")));
  if (coverage) block.append(node("p", "muted", coverage));
  if (entries.length) {
    block.append(node("p", "muted", t("以下为词条原有记录，按原版、Mod 顺序列出，独立于当前档位。",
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
  const link = node("a", "text-link", title);
  link.href = selectionHref(choice.id, ids, detailHash(entry.entity_id, parseDetailState(query)));
  link.title = t("打开完整词条", "Open full entry");
  const edition = entryEdition(choice);
  cell.append(node("small", "muted", [datasetShortName(choice), edition].filter(Boolean).join(" · ")), link);
  return cell;
}

export function readTogether(left: Article, right: Article, ids: string[], query: URLSearchParams) {
  const body = node("div", "world-reading__body");
  const table = node("table");
  table.setAttribute("aria-label", t("跨库词条并读", "Read entries across libraries"));
  const headings = table.createTHead().insertRow();
  headings.append(node("th", "", t("词条", "Entry")), header(left, ids, query), header(right, ids, new URLSearchParams()));
  const rows = table.createTBody();
  function row(title: string, render: (article: Article, ids: string[]) => HTMLElement | null | undefined) {
    const a = render(left, ids);
    const b = render(right, ids);
    if (!a && !b) return;
    const line = rows.insertRow();
    const name = node("th", "", title);
    name.scope = "row";
    line.append(name);
    for (const value of [a, b]) line.insertCell().append(value || node("span", "muted", t("未收录", "Not recorded")));
  }
  row(t("类型", "Type"), ({ detail }) => {
    const entry = detail.entry;
    const hint = visible(isEn() ? entry.disambiguation_hint_en : entry.disambiguation_hint);
    return lines([entryTypeLabel(entry.detail_kind, entry.entity_type), hint, ...factLines(detail, /^(武器类型|防具部位|装备部位|法术流派|招式类型)$/)]);
  });
  row(t("用途与说明", "Use & description"), about);
  row(t("获取", "How to obtain"), acquisition);
  row(t("战技", "Skill"), defaultSkill);
  row(t("档位与条件", "Settings & requirements"), conditions);
  row(t("图鉴改动", "Guide changes"), guideChanges);
  body.append(table);
  const existing = recordedDifferences(left, right) ?? recordedDifferences(right, left);
  if (existing) body.append(existing);
  const footer = node("div", "world-reading__footer");
  footer.append(node("p", "muted", t("各库按自身资料展示。未收录不等于没有，不据此计算差值。",
    "Each library uses its own records. Missing information is unknown. No differences are calculated here.")));
  const group = compareGroupForType(left.detail.entry.entity_type);
  if (group && group === compareGroupForType(right.detail.entry.entity_type)
      && [left, right].every(article => !isGuideDataset(article.choice) || article.choice.mod_collection)) {
    const link = node("a", "button button--secondary", t("并排对比", "Compare"));
    link.href = selectionHref(left.choice.id, ids, compareHash([
      { dataset: left.choice.id, id: left.detail.entry.entity_id, ...currentSlot(query) },
      { dataset: right.choice.id, id: right.detail.entry.entity_id },
    ]));
    footer.append(link);
  }
  body.append(footer);
  return body;
}
