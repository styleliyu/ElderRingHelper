import type { DatasetChoice, DetailSection, DetailStat, EntryDetailResponse, ModItemFact, SkillData } from "../api/types";
import { matrixFields } from "../api/weapon-matrix";
import { sectionByKind, weaponData } from "../compare-fields";
import { datasetRelease, isGuideDataset, isNameOnlyCatalog } from "../dataset-selection";
import { isEn, t } from "../i18n";
import { playerText, showCardFact } from "../search/player-display";
import { floorDisplayedStat } from "../stat-display";
import { DAMAGE_TYPES, mechanicLabel, statContext } from "./entry-summary";
import { internalGuideText } from "./source-links";

export interface ReadingArticle {
  detail: EntryDetailResponse;
  choice: DatasetChoice;
  linkSelection?: string[];
}

export const fieldTitles = {
  conditions: ["档位与强化", "Upgrades"],
  requirements: ["能力需求", "Requirements"],
  equipment: ["装备", "Equipment"],
  cost: ["消耗与记忆", "Costs & slots"],
  skill: ["战技", "Skill"],
  ash: ["战灰与质变", "Ashes & affinities"],
  scope: ["适用范围", "Scope"],
  trigger: ["触发条件", "Conditions"],
  controls: ["操作", "Controls"],
  effects: ["效果与用途", "Effects & uses"],
  limits: ["限制与例外", "Restrictions"],
  acquisition: ["获取", "How to obtain"],
  crafting: ["材料与制作", "Materials & crafting"],
  attack: ["攻击力", "Attack"],
  scaling: ["能力补正", "Scaling"],
  buildup: ["异常累积", "Status buildup"],
  guard: ["格挡", "Guard"],
  armor: ["减伤与抗性", "Protection"],
  affinity: ["宿命质变", "Fated affinity"],
  tiers: ["档位分界", "Thresholds"],
  changes: ["改动说明", "Changes"],
  other: ["补充资料", "More details"],
  sources: ["版本与来源", "Edition & sources"],
} as const;

export type ReadingField = keyof typeof fieldTitles;
type Field = ReadingField | "type" | "about";
type Add = (field: Field, value: string) => void;
export type GuideLabels = Map<ReadingField, Map<string, { title: string; line: string; value: string } | null>>;

export function visible(value: unknown) {
  return typeof value === "string" && !internalGuideText(value) ? playerText(value) : "";
}

function guideField(key: string): ReadingField | "type" {
  if (/^(武器类型|防具部位|装备部位|部位|法术流派|法术分类|招式类型|类型)$/.test(key)) return "type";
  if (/适用版本|资料版本|核对版本|商店版本|资料范围|数值口径|^版本$|^依据$/.test(key)) return "sources";
  if (/改动|变更|旧版|旧攻略|版本区别|版本变动|版本记录|版本变化|资料差异|原版区别|相较原版|原版差异/.test(key)) return "changes";
  if (/获取|路线|位置|所在地|出没地点|商店|商人|掉落|奖励|售价|出售价格|交付地点|兑换|来源|宝箱|^地点$|开局(?:出身|途径|装备|$)/.test(key)) return "acquisition";
  if (/^宿命(补正|属性|效果|异常|质变范围)$/.test(key)) return "affinity";
  if (/^(能力需求|属性需求|装备要求|需求|要求|起始能力值)$/.test(key)) return "requirements";
  if (/叠加|限制|注意|互斥|例外|风险|不可|禁用/.test(key)) return "limits";
  if (/条件|触发|时机|前提|启用/.test(key)) return "trigger";
  if (/消耗|专注值|记忆空格|所需记忆|FP 单位/.test(key)) return "cost";
  if (/^(强化|强化材料|强化记录|强化方式|等级上限)$/.test(key)) return "conditions";
  if (/^基础(?:物理|魔力|火|雷|圣)|攻击力|^致命一击$|^攻击属性$|^射程$/.test(key)) return "attack";
  if (/能力加成|能力补正|魔法加成|祷告加成/.test(key)) return "scaling";
  if (/积累|累积/.test(key)) return "buildup";
  if (/防御强度|格挡减伤|防御时?减伤/.test(key)) return "guard";
  if (/减伤率|抗性|免疫力|强韧度/.test(key)) return "armor";
  if (/^(战技|原配战技|专属战技|专用战技|武器战技|固有战技|默认战技|自带战技)$/.test(key)) return "skill";
  if (/战灰|质变|燃火词缀/.test(key)) return "ash";
  if (/适用|适配|兼容/.test(key)) return "scope";
  if (/重量|搭配|装备|配装|对应武器|配套武器|战技武器|自带此战技|同套|套装|武器$/.test(key)) return "equipment";
  if (/操作|输入|按键|形态|追击|连段|蓄力|手持|单手|双手|打法|切换|联机|菜单路径/.test(key)) return "controls";
  if (/配方|制作|材料|分解|合成/.test(key)) return "crafting";
  if (/效果|用法|用途|规则|使用|恢复|增幅|伤害/.test(key)) return "effects";
  return "other";
}

interface Fact {
  key: string;
  label: string;
  value: string;
}

function cardFact(fact: ModItemFact): Fact | undefined {
  if (!fact || typeof fact.label_zh !== "string" || typeof fact.label_en !== "string") return;
  const value = visible(t(fact.value_zh, fact.value_en));
  if (!value) return;
  if (fact.label_zh === "同版参数表" && /^\d+(?:\.\d+)+ · 仅限(能力需求与重量|重量)$/.test(fact.value_zh)) {
    return { key: "数值口径", label: t("数值版本", "Stat version"), value };
  }
  const key = visible(fact.label_zh);
  if (key && visible(fact.label_en) && showCardFact(fact)) return { key, label: t(key, fact.label_en), value };
}

// Public excerpts contain approved text and offsets only. Do not infer columns
// from punctuation or look up a local card when the projection has no layout.
function excerptFields(detail: EntryDetailResponse) {
  const body = detail.entry.description;
  const layout = detail.guide_layout?.zh;
  const section = sectionByKind(detail, "overview");
  if (isEn() || !layout || !body || detail.entry.availability !== "available" || section?.availability !== "available"
    || !section.source_refs?.length || section.data?.description !== body || !Array.isArray(layout.rows)
    || !Array.isArray(layout.note_ends) || !Number.isSafeInteger(layout.intro_end)
    || layout.intro_end < 1 || body[layout.intro_end] !== " ") return;
  const notes = [visible(body.slice(0, layout.intro_end))];
  let offset = layout.intro_end + 1;
  for (const end of layout.note_ends) {
    if (!Number.isSafeInteger(end) || end <= offset || (end !== body.length && body[end] !== " ")) return;
    notes.push(visible(body.slice(offset, end)));
    offset = end + 1;
  }
  const facts: Fact[] = [];
  for (const row of layout.rows) {
    if (!Array.isArray(row) || row.length !== 3) return;
    const [start, split, end] = row;
    if (offset !== start || !Number.isSafeInteger(split) || split <= start || body[split] !== " "
      || !Number.isSafeInteger(end) || end <= split + 1 || (end !== body.length && body[end] !== " ")) return;
    const key = visible(body.slice(start, split));
    const value = visible(body.slice(split + 1, end));
    if (key && value) facts.push({ key, label: key, value });
    offset = end + 1;
  }
  if (offset === body.length + 1 && notes.every(Boolean)) return { summary: notes.join("\n"), facts };
}

function guideFacts(detail: EntryDetailResponse, add: Add, labels: GuideLabels) {
  const item = detail.mod_item;
  const section = sectionByKind(detail, "overview");
  if (section && !["available", "partial"].includes(section.availability)) return;
  const excerpt = item ? undefined : excerptFields(detail);
  if (!item && !excerpt) return;
  const summary = item ? visible(t(item.summary_zh, item.summary_en)) : excerpt!.summary;
  add("about", summary);
  const facts: (Fact | undefined)[] = item && Array.isArray(item.facts) ? item.facts.map(cardFact) : excerpt?.facts ?? [];
  if (item?.source_version) facts.push(cardFact(item.source_version));
  let skill = false, explicit = false, location = false, ashNote = false;
  for (const fact of facts) {
    if (!fact || /^(?:中文名|.*英文名)$/.test(fact.key)) continue;
    const { key, label, value } = fact;
    const field = guideField(key);
    if (field === "type") {
      add(field, value);
      continue;
    }
    if (field === "skill") {
      skill = true;
      if (/^(原配|固有|默认|自带)/.test(key)) explicit = true;
    }
    if (key === "战灰" && /固定使用|自带战技|不能换装战灰/.test(value)) ashNote = true;
    if (field === "acquisition" && /获取|路线|商人|掉落|奖励|地点/.test(key)) location = true;
    if (value === summary && /^(效果|说明|用途|描述)$/.test(key)) continue;
    const title = fieldTitles[field];
    const line = label === t(title[0], title[1]) ? value : label + " · " + value;
    add(field, line);
    if (field === "skill" || field === "acquisition" || field === "sources") continue;
    const group = labels.get(field) ?? new Map();
    group.set(key, group.has(key) ? null : { title: label, line, value });
    labels.set(field, group);
  }
  if (skill && !explicit && !ashNote) add("skill", t("图鉴未标明默认槽位。", "The guide does not identify a default slot."));
  if (!location) {
    for (const row of item?.acquisition_evidence ?? []) add("acquisition", visible(t(row.evidence_zh, row.evidence_en)));
  }
}

function releaseMatches(choice: DatasetChoice, version?: string | null) {
  const release = datasetRelease(choice);
  return !!version && (release === version || release.replace(/\/regulation-\d+$/, "") === version);
}

function rules({ choice, detail }: ReadingArticle, add: Add) {
  const section = sectionByKind(detail, "mechanic");
  const data = section?.data;
  if (!data || section?.availability !== "available" || data.dataset_id !== choice.id
    || data.mode !== "standard" || section.context?.context !== "shared" || !section.source_refs?.length
    || !releaseMatches(choice, section.context.game_version)) return;
  const basis = data.evidence_level === "author_manual" ? t("作者教程", "Author guide")
    : data.evidence_level === "game_text" ? t("游戏说明", "Game text")
    : data.evidence_level === "game_param" ? t("游戏数值", "Game data") : "";
  if (!basis || !Array.isArray(data.applies_to) || !data.applies_to.length || !data.applies_to.every(visible)) return;
  add("sources", t("标准模式", "Standard mode") + " · " + basis);
  add("scope", data.applies_to.map(visible).join(t("、", ", ")));
  add("about", visible(data.summary));
  if (Array.isArray(data.rules)) for (const rule of data.rules) {
    const title = visible(rule?.title);
    const description = visible(rule?.description);
    if (!description || (rule.title && !title)) continue;
    const trigger = visible(rule.trigger);
    const effect = visible(rule.effect);
    const exceptions = Array.isArray(rule.exceptions) ? rule.exceptions.map(visible) : [];
    if ((rule.trigger && !trigger) || (rule.effect && !effect) || exceptions.some((text: string) => !text)) continue;
    const prefix = title ? title + " · " : "";
    if (trigger) add("trigger", prefix + trigger);
    const effects = [description, effect].filter(value => value && value !== data.summary);
    if (effects.length) add("effects", prefix + [...new Set(effects)].join(" "));
    for (const item of exceptions) add("limits", prefix + item);
  }
  if (Array.isArray(data.limitations)) for (const limit of data.limitations) add("limits", visible(limit));
  if (Array.isArray(data.thresholds)) for (const row of data.thresholds) {
    const parts = [row?.label, row?.range_display, row?.value_display, row?.note].filter(Boolean);
    if (parts.length > 1 && parts.every(visible)) add("tiers", parts.map(visible).join(" · "));
  }
}

function stats({ choice, detail }: ReadingArticle, section: DetailSection, add: Add) {
  const rows = section.data?.stats;
  if (!["available", "partial"].includes(section.availability) || !Array.isArray(rows)
    || rows.length !== 1 || !rows[0]) return;
  const stat: DetailStat = rows[0];
  const context = section.context;
  if ((context?.game_version && stat.game_version !== context.game_version)
    || (choice.id !== "eldenring" && stat.game_version && !releaseMatches(choice, stat.game_version))
    || (choice.id === "eldenring" && stat.game_version && !stat.game_version.startsWith("exe ")
      && !releaseMatches(choice, stat.game_version))
    || (context?.context && context.context !== stat.context && stat.context !== "shared")
    || (context?.upgrade_level != null && context.upgrade_level !== stat.upgrade_level)
    || (context?.affinity && context.affinity !== stat.affinity)) return;
  const allowed = (field: string) => !stat.not_applicable_fields?.includes(field);
  const number = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
  const scalar = (field: ReadingField, key: keyof DetailStat, label: string) => {
    const value = stat[key];
    if (allowed(key) && number(value) && value >= 0) add(field, label + " · " + Number(value.toFixed(3)));
  };
  const group = (field: ReadingField, key: keyof DetailStat, keys: readonly string[], label: string, unit = "") => {
    const values = stat[key];
    if (!allowed(key) || !values || Array.isArray(values) || typeof values !== "object") return;
    const pairs: string[] = [];
    for (const channel of keys) {
      const amount = (values as Record<string, unknown>)[channel];
      const name = mechanicLabel(channel);
      if (!name || !allowed(key + "." + channel) || !number(amount)) continue;
      if (!amount && key !== "guard_absorption" && key !== "damage_negation") continue;
      const value = key === "attack_power" ? floorDisplayedStat(amount) : Number(amount.toFixed(3));
      pairs.push(name + " " + value + unit);
    }
    if (pairs.length) add(field, [label, ...pairs].filter(Boolean).join(" · "));
    else if ((field === "buildup" || field === "requirements")
      && keys.every(channel => allowed(key + "." + channel) && (values as Record<string, unknown>)[channel] === 0)) {
      add(field, t("各项均为 0", "All values are 0"));
    }
  };
  if (section.kind === "weapon") {
    const levels = weaponData(detail)?.available_upgrade_levels;
    const cap = levels?.length && levels.every(level => Number.isSafeInteger(level) && level >= 0)
      ? t("已收录至 +", "Recorded up to +") + Math.max(...levels) : "";
    add("conditions", [statContext(stat), stat.context === "shared" ? t("通用", "Shared") : "", cap].filter(Boolean).join(" · "));
    const skill = sectionByKind(detail, "skill");
    const slot = (skill?.data as SkillData | undefined)?.active_slot;
    const current = slot?.default_skill;
    if (skill && ["available", "partial"].includes(skill.availability)
      && slot?.state === "resolved" && slot.active_source === "default" && current?.resolution_status === "resolved"
      && current.is_default && current.slot_role === "default_active" && typeof slot.is_replaceable === "boolean"
      && current.is_replaceable === slot.is_replaceable) {
      add("ash", slot.is_replaceable ? t("可更换战技", "Replaceable skill") : t("战技固定", "Fixed skill"));
    }
  }
  scalar("equipment", "weight", t("重量", "Weight"));
  scalar("cost", "fp_cost", t("专注值", "FP"));
  scalar("cost", "stamina_cost", t("精力", "Stamina"));
  group("requirements", "requirements", matrixFields.requirements, "");
  if (stat.projection_version !== "p10-equipment-v1") return;
  if (section.kind === "armor") {
    scalar("armor", "poise", t("强韧度", "Poise"));
    group("armor", "damage_negation", DAMAGE_TYPES, t("减伤率", "Negation"), "%");
    group("armor", "resistances", matrixFields.status_buildup, t("抗性", "Resistance"));
  } else if (section.kind === "weapon") {
    group("attack", "attack_power", matrixFields.attack_power, t("基础", "Base"));
    group("scaling", "scaling_coefficients", matrixFields.scaling_coefficients, t("补正系数", "Coefficients"));
    group("buildup", "status_buildup", matrixFields.status_buildup, t("基础", "Base"));
    group("guard", "guard_absorption", matrixFields.attack_power, t("减伤率", "Negation"), "%");
    if (allowed("guard_boost") && number(stat.guard_boost)) {
      const boost = section.data?.equipment_type === "shield" ? Number(stat.guard_boost.toFixed(5)) : floorDisplayedStat(stat.guard_boost);
      add("guard", t("防御强度", "Guard boost") + " · " + boost);
    }
  }
}

export function readableArticle({ choice, detail }: ReadingArticle) {
  return choice.available && !isNameOnlyCatalog(choice) && choice.capabilities?.detail !== false
    && choice.capabilities?.catalog !== false && ["available", "partial"].includes(detail.entry.availability)
    && (!choice.release || (choice.release.dataset === choice.id && choice.release.game === "eldenring"))
    && (!("dataset_id" in detail) || detail.dataset_id === choice.id);
}

export function readingFields(article: ReadingArticle, labels: GuideLabels) {
  const fields = new Map<Field, string[]>();
  const add: Add = (field, value) => {
    if (!value) return;
    const lines = fields.get(field) ?? [];
    if (!lines.includes(value)) lines.push(value);
    fields.set(field, lines);
  };
  const { choice, detail } = article;
  if (!readableArticle(article)) return fields;
  if (isGuideDataset(choice)) guideFacts(detail, add, labels);
  else if (!detail.mod_item) {
    if (detail.entry.entity_type === "mechanic") rules(article, add);
    for (const section of detail.sections) {
      if (["weapon", "armor", "equipment", "spell"].includes(section.kind)) stats(article, section, add);
    }
  }
  return fields;
}
