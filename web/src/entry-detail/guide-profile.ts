import { element as makeElement, textLink } from "../dom";
import type { EntryDetailResponse, GuideLink, ModItemFact } from "../api/types";
import { isEn, t } from "../i18n";
import { entryHash } from "../router";
import { cardFactText } from "../search/player-display";
import { GUIDE_EXCERPT_ANCHOR } from "./guide-links";
import { checkedGuideRecipe, verifiedGuideLinks } from "./guide-link-data";
import { guideUpgrades } from "./guide-upgrades";
import { guideSmithing } from "./guide-smithing";
import { guideOutfit } from "./guide-outfit";
import { guideStock } from "./guide-stock";
import { sellerLinks } from "./merchant-reading";
import { guideFp } from "./guide-fp";
import { decorateGuideInputs } from "./guide-inputs";
import { guideExcerpt } from "./registry";
import { appendGuideSources, internalGuideText } from "./source-links";
import { relationLabel } from "./guide-links";
import "./guide-profile.css";

function clean(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

const ROUTE = new Set([
  "获取", "获取方式", "获取途径", "获取位置", "获取地点", "位置", "所在位置", "路线", "地点", "初阶路线", "宝箱路线",
  "商人", "商人位置", "兑换地点", "兑换方式", "所需追忆", "伊吉已经离开", "开局", "开局出身", "开局获取", "开局途径", "开局装备", "已有角色", "其他途径",
  "商店", "首发商店", "售价", "单件售价", "追忆来源", "交谈获取", "武器获取", "掉落", "敌人掉落", "宝箱", "出没地点",
  "支线途径", "起点", "接近路线", "战斗奖励", "奖励", "替换位置", "原版位置", "就近拾取", "交付地点", "出售价格", "地点依据",
]);
const ROUTE_DETAILS = new Set([
  "蒙流洞窟", "学院的红符", "教堂的两件武器", "错过尤拉之后", "另一条获取途径", "第一座指头遗迹", "第二座指头遗迹",
  "宝座下方", "寻找约兰", "黑暗覆眼膜", "分支奖励", "遇见食粪者", "温床的诅咒", "地底牢房", "拜师与彗星",
  "隐藏洞窟", "找卢瑟特", "源辉石", "更换躯体", "大书库的选项", "帕奇的位置", "入侵红符", "蔷薇教堂", "立誓布",
  "前往王朝", "仅掉落一次", "下层战车通道", "先取玄武戒指", "女武神的义手", "沿途对话", "腐败池", "金色召唤符",
  "红色召唤符", "两次委托", "交付琥珀星光", "交付羊膜", "傀儡室", "准备星光碎片", "取回项链", "最后一架梯子",
  "浮石平台", "通往升降机", "遗忘秘药的分支", "首次到达亚坛高原", "魔法药水",
]);
const REQUIREMENT = new Set(["能力需求", "需求", "要求", "使用条件", "装备要求", "记忆空格", "搭配限制", "起始能力值"]);
const FP_COST = new Set(["战技消耗 FP", "消耗 FP", "召唤消耗 FP", "激怒消耗 FP"]);
const COST = new Set([...FP_COST, "消耗专注值", "起手专注值", "消耗"]);
const VERSION = new Set(["适用版本", "版本", "适配范围", "核对版本", "版本记录", "版本变动", "版本区别", "资料版本", "商店版本",
  "旧攻略辨认", "旧攻略分类", "早期日志称呼", "交易修复", "旧攻略地点", "强化沿革", "旧版区别", "单体刀鞘", "旧单体左手", "资料差异",
  "整包改动", "整包沿革", "重铸改动", "名称说明", "加入版本", "同版参数表"]);
const EQUIPMENT = new Set(["武器类型", "装备部位", "部位", "防具部位", "法术流派", "招式类型", "形态", "对应武器", "装备位置"]);
const GROUPS = ["route", "use", "attack", "defense", "affinity", "steps", "version"] as const;
type FactGroup = typeof GROUPS[number];
type SectionGroup = FactGroup | "gear" | "moves";
type EntryType = EntryDetailResponse["entry"]["entity_type"];
interface FactRow {
  label: string;
  value: string;
  key: string;
  target: string | null;
  seller?: GuideLink;
  location?: string;
  series?: boolean;
  group: FactGroup;
  order: number;
}

// Both locales share the reviewed label_zh. An unknown label keeps its author's relative order.
function classify(key: string, value: string): FactGroup {
  if (VERSION.has(key)) return "version";
  if (ROUTE.has(key)) return "route";
  if (ROUTE_DETAILS.has(key)) return "steps";
  if (/^宿命(?:补正|属性|效果|异常|质变范围)$/.test(key)) return "affinity";
  if (/减伤率|防御强度|强韧度|抗性与免疫|免疫力、/.test(key)) return "defense";
  if (/攻击力|^基础(?:物理|魔力|火|雷|圣)|^能力补正|^(?:强化|强化材料|强化记录|二阶数值出处|物理属性|攻击属性|能力加成|魔法加成|祷告加成|致命一击|射程)$/.test(key)) return "attack";
  if (/^\d+\.\d+(?:\.\d+)?\s*已修复/.test(value)) return "version";
  return "use";
}

function orderInGroup(key: string, group: FactGroup): number {
  switch (group) {
    case "route":
      if (/^获取/.test(key)) return 0;
      if (/^(?:商人位置|兑换地点|路线|初阶路线|地点依据)$/.test(key)) return 1;
      return key === "首发商店" ? 3 : 2;
    case "use":
      if (REQUIREMENT.has(key)) return 0;
      if (EQUIPMENT.has(key)) return 1;
      if (/^(?:重量|单件重量|背包分类|装备对应|初阶替换位置|原版替换位置|DLC 替换位置)$/.test(key)) return 2;
      if (key === "战技") return 3;
      if (COST.has(key)) return 4;
      return 5;
    case "attack":
      if (/^强化(?:材料|记录)?$/.test(key)) return -1;
      if (key === "二阶数值出处") return 1;
      if (/攻击力|^基础/.test(key)) return upgradeLevel(key);
      return Number.MAX_SAFE_INTEGER;
    case "defense":
      if (key.includes("减伤率")) return -1;
      if (key.startsWith("防御强度")) return upgradeLevel(key);
      return Number.MAX_SAFE_INTEGER;
    case "steps":
    case "affinity": return 0;
    case "version": return key === "版本" || key === "适用版本" ? 1 : 0;
  }
}

function upgradeLevel(key: string): number {
  return Number(key.match(/[+＋]\s*(\d+)/)?.[1] ?? 0);
}

function groupTitle(group: SectionGroup, kind: EntryType): string {
  switch (group) {
    case "route": return t("获取与位置", "How to obtain");
    case "gear": return t("基础属性", "Equipment basics");
    case "moves": return t("招式与操作", "Moves & controls");
    case "use":
      if (kind === "weapon" || kind === "shield") return t("装备与招式", "Equipment & skills");
      if (kind === "armor" || kind === "talisman") return t("装备与效果", "Equipment & effects");
      return t("用法与效果", "Use & effects");
    case "attack": return t("攻击与强化", "Attack & upgrades");
    case "defense": return t("防御与抗性", "Defense & resistances");
    case "affinity": return t("宿命质变", "Fated affinity");
    case "steps": return t("路线详解", "Route details");
    case "version": return t("版本说明", "Version notes");
  }
}

function profileTitle(detail: EntryDetailResponse): string {
  if (!detail.mod_item) return t("玩法要点", "Gameplay");
  switch (detail.entry.entity_type) {
    case "weapon": case "shield": case "armor": case "talisman": case "ammo":
      return t("装备资料", "Equipment details");
    case "skill": case "ash_of_war": return t("招式与操作", "Moves & controls");
    case "sorcery": case "incantation": return t("法术资料", "Spell details");
    case "spirit_ash": return t("召唤资料", "Summoning details");
    case "consumable": case "material": case "item": return t("物品资料", "Item details");
    default: return t("玩法要点", "Gameplay");
  }
}

function statScope(fact: ModItemFact): string {
  const original = clean(t(fact.value_zh, fact.value_en));
  const scope = /^(\d+(?:\.\d+)+) · 仅限(能力需求与重量|重量)$/.exec(clean(fact.value_zh));
  if (!scope) return original;
  const version = scope[1];
  const weightOnly = scope[2] === "重量";
  const expected = version + (weightOnly ? " · Weight only" : " · Requirements and weight only");
  if (clean(fact.value_en) !== expected) return original;
  return weightOnly
    ? t("仅重量按 " + version + " 核对。", "Only weight was checked against " + version + ".")
    : t("仅能力需求和重量按 " + version + " 核对。", "Only requirements and weight were checked against " + version + ".");
}

function collectRows(
  facts: ModItemFact[], links: GuideLink[], summary: string, sources: string, sellers?: ReadonlyMap<ModItemFact, GuideLink>,
): FactRow[] {
  const seen = new Set<string>();
  const rows: FactRow[] = [];
  const sentences = new Set([summary, ...summary.split(/(?<=[。！？])|(?<=[.!?])\s+/)].map(trimSentence));
  for (const fact of facts) {
    const key = clean(fact?.label_zh);
    const version = key === "同版参数表";
    if (!version && (internalGuideText(key) || internalGuideText(clean(fact?.label_en)))) continue;
    const date = sources && /\d{4}-\d\d-\d\d/.exec(fact?.value_zh)?.[0];
    const reply = date && sources.includes(new Date(date).toUTCString().slice(5, 16) + " · no patch number in reply");
    if (reply && /^地点见作者 \S+ (?:回复，未注明游戏补丁|的答复，未标版号)。$/.test(fact.value_zh)
      && fact.value_en === "Location from the author’s " + date + " reply. Patch unspecified."
      && facts.some(f => f?.label_zh === "版本" && f.value_zh?.endsWith("日志记录，后续未核"))) continue;
    const label = version ? t("装备数值", "Gear stats") : clean(t(fact?.label_zh, fact?.label_en));
    const value = version ? statScope(fact) : reply && key === "版本" ? cardFactText(fact) : clean(t(fact?.value_zh, fact?.value_en));
    if (internalGuideText(value)) continue;
    const pair = JSON.stringify([label, value]);
    if (!label || !value || seen.has(pair)) continue;
    seen.add(pair);
    const seller = sellers?.get(fact);
    const previous = rows.at(-1);
    if (previous?.seller && !previous.location && key === previous.key.replace("商店货源", "商人位置")) {
      previous.location = value;
      continue;
    }
    const sale = sellers && /^商店货源(?: [1-9]\d*)?$/.test(key);
    const group = sale ? "route" : classify(key, clean(fact.value_zh));
    const candidates = new Set(links
      .filter(link => link.name_zh === fact.value_zh && link.name_en === fact.value_en)
      .map(link => link.entity_id));
    const target = !sale && candidates.size === 1 ? [...candidates][0]! : null;
    if (!target && /^(?:说明|效果|用途|操作|获取方式|获取|玩法|描述)$/.test(key)
      && sentences.has(trimSentence(value))) continue;
    const series = !!sellers && /^(?:商店货源|单独分解|可选原料) [1-9]\d*$/.test(key);
    const title = series ? label.replace(/ \d+$/, "") : label;
    const options = series && !target && key.startsWith("可选原料 ") ? value.split(" · ") : [value];
    for (const option of options) {
      rows.push({ label: title, value: option, key, target, seller, group, series, order: orderInGroup(key, group) });
    }
  }
  return rows;
}

function trimSentence(text: string): string {
  return text.trim().replace(/[。.！!？?]$/u, "");
}

// Reforged's Fated and cookbook cards can repeat the entire table in the intro.
// Match whole sentences only so a hand-written exception stays visible.
function repeatsReforgedFacts(summary: string, facts: ModItemFact[]): boolean {
  const field = (key: string) => {
    const fact = facts.find(row => row?.label_zh === key);
    return fact ? clean(t(fact.value_zh, fact.value_en)) : "";
  };
  const recipes = field("新增或调整配方");
  if (recipes) {
    return summary === t("解锁" + recipes + "的制作配方。", "Unlocks crafting for " + recipes.replace(/, ([^,]+)$/, " and $1") + ".");
  }
  const scaling = field("宿命补正");
  if (!scaling) return false;
  const intro = t("宿命质变后的补正为" + scaling + "。", "Fated scaling is " + scaling + ". ");
  const elements = field("宿命属性").replaceAll(" · ", t("、", ", "));
  const status = field("宿命异常").replaceAll(" · ", t("、", ", "));
  const effects = [
    elements && t(elements + "属性", elements + " damage"),
    status && t("可累积" + status, status + " buildup"),
  ].filter(Boolean);
  const suffix = effects.join(" · ") || field("宿命效果").split(" · ")[0];
  return Boolean(suffix) && summary.toLowerCase() === (intro + suffix + t("。", ".")).toLowerCase();
}

function renderList(rows: FactRow[]): HTMLDListElement {
  const list = makeElement("dl", "mod-facts");
  for (const { label, key, value, target, seller, location, series, group } of rows) {
    const last = list.lastElementChild;
    const repeat = series && last?.classList.contains("mod-fact--series") && last.firstChild?.textContent === label ? last : null;
    const row = repeat ?? makeElement("div");
    if (series) row.classList.add("mod-fact--series");
    if (value.length > (isEn() ? 30 : 16) || value.includes("\n")
      || label.length > (isEn() ? 18 : 8) || /攻击力|^基础|^防御强度/.test(key)) {
      row.classList.add("mod-fact--long");
    }
    if (group === "route") row.classList.add("mod-fact--route");
    if (REQUIREMENT.has(key) || COST.has(key)) row.classList.add("mod-fact--requirement");
    if (group === "version") row.classList.add("mod-fact--version");
    if (!repeat) {
      row.append(makeElement("dt", undefined, label));
      list.append(row);
    }
    const description = makeElement("dd");
    if (seller) {
      const name = t(seller.name_zh, seller.name_en);
      const start = isEn() ? "Sold by ".length : 0;
      description.append(value.slice(0, start), textLink(entryHash(seller.entity_id), name, "text-link mod-fact__target"),
        value.slice(start + name.length));
    } else if (target) {
      const anchor = textLink(entryHash(target), value, "text-link mod-fact__target");
      description.append(anchor);
    } else description.textContent = value;
    if (location) description.append(makeElement("p", "mod-fact__place", location));
    row.append(description);
  }
  return list;
}

function reforgedCostNote(links: GuideLink[], allowExternal = true): HTMLElement {
  const note = makeElement("p", "mod-fact__fp-note");
  note.textContent = t(
    "重铸中，原版 50 FP 对应 500 FP。实际消耗另有调整，也受强化等级影响。",
    "Reforged uses a tenfold FP scale (50 FP in the base game corresponds to 500 FP here). Costs are rebalanced and can vary with upgrade level.",
  );
  const reference = makeElement("a", "text-link mod-fact__target");
  const related = links.find(link => link.entity_id === "er:mechanic:reforged-guide-fp-and-stamina");
  if (!related && !allowExternal) return note;
  if (related) {
    reference.href = entryHash(related.entity_id);
    reference.textContent = t("FP 与精力", "FP and stamina");
  } else {
    reference.href = "https://err.fandom.com/wiki/Character_Changes#FP/Stamina_Universal_Scaling_Changes";
    reference.textContent = t("重铸 Wiki ↗", "Reforged Wiki ↗");
    reference.target = "_blank";
    reference.rel = "noopener noreferrer";
  }
  note.append(" ", reference);
  return note;
}

function factList(
  facts: ModItemFact[] | undefined, links: GuideLink[], summary: string, detail: EntryDetailResponse, dataset: string,
  shownSellers: Set<GuideLink>, citations: HTMLElement,
): HTMLElement | null {
  if (!Array.isArray(facts)) return null;
  const kind = detail.entry.entity_type;
  const sellers = dataset === "reforged-guide" ? sellerLinks(detail, dataset, links) : undefined;
  const rows = collectRows(facts, links, summary, dataset === "erte-guide" ? citations.textContent : "", sellers);
  if (!rows.length) return null;
  for (const row of rows) if (row.seller) shownSellers.add(row.seller);
  const groups: { group: SectionGroup; members: FactRow[] }[] = [];
  for (const group of GROUPS) {
    const members = rows.filter(row => row.group === group).sort((a, b) => a.order - b.order);
    if (!members.length) continue;
    // A moveset starts after requirements, equipment type, weight, skill and costs.
    const split = group === "use" && kind === "weapon" && members.some(row => row.key === "招式类型")
      ? members.findIndex(row => row.order > 4) : -1;
    if (split >= 2 && members.length - split >= 4) {
      groups.push({ group: "gear", members: members.slice(0, split) }, { group: "moves", members: members.slice(split) });
    } else {
      groups.push({ group, members });
    }
  }
  const grouped = rows.length >= 7 && groups.filter(part => part.members.length > 1).length > 1;
  const upgrades = guideUpgrades(facts, kind, dataset);
  const parts = grouped ? groups : [{ group: null, members: groups.flatMap(part => part.members) }];
  const panel = makeElement("div", "mod-fact-book");
  panel.lang = isEn() ? "en" : "zh-CN";
  const lineLength = isEn() ? 56 : 28;
  let previous: { section: HTMLElement; size: number } | undefined;
  let total = 0;
  for (const { group, members } of parts) {
    const section = makeElement("div", "mod-fact-group");
    if (group) {
      section.dataset.group = group;
      if (members.length > 1) {
        const heading = makeElement("h3", undefined, groupTitle(group, kind));
        section.append(heading);
      }
    }
    const lastCost = dataset === "reforged-guide"
      ? members.reduce((last, row, index) => FP_COST.has(row.key) ? index : last, -1) : -1;
    const firstAttack = upgrades ? members.findIndex(row => upgrades.keys.has(row.key)) : -1;
    if (upgrades && firstAttack >= 0) {
      if (firstAttack) section.append(renderList(members.slice(0, firstAttack)));
      section.append(upgrades.element);
      const remaining = members.slice(firstAttack).filter(row => !upgrades.keys.has(row.key));
      if (remaining.length) section.append(renderList(remaining));
    } else if (lastCost === -1) {
      section.append(renderList(members));
    } else {
      section.append(renderList(members.slice(0, lastCost + 1)), reforgedCostNote(links));
      if (lastCost + 1 < members.length) section.append(renderList(members.slice(lastCost + 1)));
    }
    // Only pair neighboring sections of similar length. Full rows can flow between columns.
    const size = members.reduce((sum, row) => sum + Math.ceil(row.value.length / lineLength), 0);
    total += size;
    if (group === "moves" || lastCost >= 0) previous = undefined;
    else if (previous && Math.abs(size - previous.size) <= 2
      && Math.max(size, previous.size) <= 2 * Math.min(size, previous.size)) {
      previous.section.classList.add("mod-fact-pair");
      section.classList.add("mod-fact-pair");
      previous = undefined;
    } else previous = { section, size };
    panel.append(section);
  }
  if (total >= 7) panel.classList.add("mod-fact-book--wide");
  if (links.length && links.length === shownSellers.size) {
    (panel.querySelector(".mod-fact--route:has(.mod-fact__target) dt") ?? panel).id = "section-guide-links";
  }
  return panel;
}

function displayGuideText(
  detail: EntryDetailResponse, dataset: string, original: HTMLParagraphElement, links: GuideLink[],
): HTMLElement[] {
  const body = original.textContent ?? "";
  const layout = detail.guide_layout?.[original.lang === "en" ? "en" : "zh"];
  if (!layout || !Array.isArray(layout.rows) || !Array.isArray(layout.note_ends)
    || !Number.isInteger(layout.intro_end) || layout.intro_end < 1 || body[layout.intro_end] !== " ") return [original];
  const notes: string[] = [];
  let offset = layout.intro_end + 1;
  for (const end of layout.note_ends) {
    if (!Number.isInteger(end) || end <= offset || (end !== body.length && body[end] !== " ")) return [original];
    notes.push(body.slice(offset, end));
    offset = end + 1;
  }
  const rows: FactRow[] = [];
  for (const [i, row] of layout.rows.entries()) {
    if (!Array.isArray(row) || row.length !== 3) return [original];
    const [start, split, end] = row;
    if (start !== offset || !Number.isInteger(split) || split <= start || body[split] !== " "
      || !Number.isInteger(end) || end <= split + 1 || (end !== body.length && body[end] !== " ")) return [original];
    const label = body.slice(start, split);
    const value = body.slice(split + 1, end);
    rows.push({ key: label, label, value, group: "use", order: i, target: null });
    offset = end + 1;
  }
  if (offset !== body.length + 1) return [original];
  const parts: HTMLElement[] = [original];
  const skills = links.filter(link => link.direction === "outgoing"
    && (link.kind === "default_skill" || link.kind === "fixed_skill"));
  const skill = skills.length === 1 ? skills[0] : null;
  if (skill && skill.evidence_id === detail.entry.entity_id && !skill.qualifier_en && !skill.qualifier_zh
    && skill.name_zh === skill.evidence_zh && skill.name_en === skill.evidence_en) {
    const value = original.lang === "en" ? skill.name_en : skill.name_zh;
    const index = notes.indexOf(value);
    const shared = links.some(link => link !== skill && link.evidence_id === skill.evidence_id
      && (original.lang === "en" ? link.evidence_en : link.evidence_zh) === value);
    if (index >= 0 && index === notes.lastIndexOf(value) && !shared) {
      const label = relationLabel(skill);
      notes.splice(index, 1);
      rows.unshift({ key: label, label, value, group: "use", order: -1, target: skill.entity_id });
    }
  }
  original.textContent = body.slice(0, layout.intro_end);
  for (const note of notes) {
    const paragraph = makeElement("p", original.className);
    paragraph.lang = original.lang;
    paragraph.textContent = note;
    parts.push(paragraph);
  }
  if (rows.length) parts.push(renderList(rows));
  if (dataset === "reforged-guide" && rows.some(row =>
    FP_COST.has(row.key) || /^(?:(?:Skill )?FP cost|Summon FP|Spirit Fury FP)$/.test(row.key))) {
    parts.push(reforgedCostNote(links, false));
  }
  return parts;
}

export function guideProfile(detail: EntryDetailResponse, dataset: string, iconShown = false): {
  intro: HTMLParagraphElement | null;
  overview: HTMLElement;
  excerpt: HTMLElement;
  shownSellers: Set<GuideLink>;
} {
  const overview = makeElement("section", "detail-section guide-profile");
  overview.dataset.sectionKind = "overview";
  const title = makeElement("h2", undefined, profileTitle(detail));
  overview.append(title);

  const links = verifiedGuideLinks(detail, dataset);
  const original = guideExcerpt(detail.entry, detail.sections);
  const item = detail.mod_item;
  const coveredIcon = iconShown && detail.image && item?.image_url;
  const keepReference = (source: { url?: string | null; revision?: string | null; locator?: string | null }) =>
    !coveredIcon || source?.url !== coveredIcon || !(clean(source.locator).startsWith("Native menu atlas · ")
      || clean(source.revision).endsWith(" · local item identity and icon only"));
  const references = detail.sections.find(section => section.kind === "overview"
    && (section.availability === "available" || section.availability === "partial"))?.source_refs?.filter(keepReference) ?? [];
  const summary = item ? clean(t(item.summary_zh, item.summary_en)) : "";
  const smithing = guideSmithing(detail, dataset);
  const stock = guideStock(detail, dataset);
  const outfit = guideOutfit(detail, dataset);
  const shown = new Set(stock?.keys);
  if (outfit) {
    shown.add("同套部件");
    shown.add("单件售价");
    if (detail.guide_outfit?.starting_class_zh) shown.add("开局出身");
  }
  const recipe = checkedGuideRecipe(detail, dataset, links)?.rows[0]?.link;
  const visibleFacts = Array.isArray(item?.facts) ? item.facts.filter(row => !shown.has(clean(row?.label_zh))
    && !(recipe && row?.label_zh === "制作配方"
      && row.value_zh === recipe.evidence_zh && row.value_en === recipe.evidence_en)) : undefined;
  const sources = Array.isArray(item?.sources) ? item.sources.filter(keepReference) : [];
  // New collections concatenate the summary, link evidence and index terms for retrieval.
  // Expose only the verified quotes from that generated field.
  const originalSummary = clean(original?.lang === "en" ? item?.summary_en : item?.summary_zh);
  const indexed = Boolean(originalSummary && original?.textContent?.startsWith(originalSummary + " "));
  if (indexed && original) {
    const quotes = links
      .filter(link => link.evidence_id === detail.entry.entity_id
        && original.textContent?.includes(original.lang === "en" ? link.evidence_en : link.evidence_zh))
      .map(link => t(link.evidence_zh, link.evidence_en));
    original.textContent = [...new Set(quotes)].join("\n\n");
    original.lang = isEn() ? "en" : "zh-CN";
  }
  const separateExcerpt = summary && original && original.textContent && summary !== original.textContent;
  const citations = makeElement("div");
  appendGuideSources(citations, separateExcerpt ? sources : [...sources, ...references],
    detail.image && !iconShown ? item?.image_url : null);
  const shownSellers = new Set<GuideLink>();
  const facts = factList(visibleFacts, links, summary, detail, dataset, shownSellers, citations);
  const fp = guideFp(detail, dataset);
  if (fp) facts?.querySelector(".mod-fact__fp-note")?.after(fp);
  let intro: HTMLParagraphElement | null = null;
  const tableOnly = dataset === "reforged-guide" && facts && item && repeatsReforgedFacts(summary, item.facts);
  if (summary && !tableOnly) {
    const body = makeElement("p", "detail-description");
    body.lang = isEn() ? "en" : "zh-CN";
    body.textContent = summary;
    if (facts && (separateExcerpt || (indexed && !original?.textContent))) intro = body;
    else overview.append(body);
  } else if (!summary && original) {
    overview.append(...displayGuideText(detail, dataset, original, links));
  } else if (!facts && !stock && !smithing && !outfit) {
    const empty = makeElement("p", "muted", t("暂未收录玩法说明。", "No gameplay notes yet."));
    overview.append(empty);
  }
  if (smithing) overview.append(smithing);
  if (outfit) overview.append(outfit);
  if (stock) overview.append(stock.element);
  if (facts) overview.append(facts);
  overview.append(...citations.children);

  // Existing links cite the exact guide excerpt, not the newer player summary.
  let excerpt: HTMLElement = overview;
  if (separateExcerpt) {
    const archive = makeElement("details");
    const label = makeElement("summary", undefined, indexed ? t("关联引文", "Cited passages") : t("指南原文", "Original guide"));
    archive.append(label, original);
    appendGuideSources(archive, references);
    overview.append(archive);
    excerpt = archive;
  }
  excerpt.classList.add("guide-excerpt");
  excerpt.id = GUIDE_EXCERPT_ANCHOR;
  decorateGuideInputs(overview, intro, dataset);
  return { intro, overview, excerpt, shownSellers };
}
