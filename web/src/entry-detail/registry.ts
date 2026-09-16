import type {
  DetailSection,
  DetailSourceReference,
  DetailStat,
  EntryIdentity,
  EvidenceItem,
} from "../api/types";

type SectionRenderer = (section: DetailSection, entry: EntryIdentity) => HTMLElement;

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.map(record).filter((item): item is Record<string, unknown> => item !== null) : [];
}

function text(value: unknown): string | null {
  if (typeof value === "string" && value.trim()) return value.trim();
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return null;
}

const AVAILABILITY_COPY = {
  no_data: ["暂无资料", "资料库中还没有可靠内容；这里不会用 0 或猜测补齐。"],
  not_applicable: ["不适用于此词条", "这类词条不需要这部分资料。"],
  restricted_by_profile: ["当前资料范围未开放", "此部分未包含在当前可用的数据范围中。"],
  unsupported_version: ["所选版本不可用", "换一个游戏版本，或清除版本条件后再试。"],
} as const;

function unavailable(section: DetailSection): HTMLElement | null {
  if (section.availability === "available") return null;
  const copy = AVAILABILITY_COPY[section.availability] ?? ["暂不可用", "这部分资料目前无法展示。"];
  const panel = element("div", `detail-availability detail-availability--${section.availability}`);
  panel.append(element("strong", undefined, copy[0]), element("p", undefined, copy[1]));
  return panel;
}

function sectionShell(title: string, section: DetailSection): HTMLElement {
  const shell = element("section", "detail-section");
  shell.dataset.sectionKind = section.kind;
  shell.append(element("h2", undefined, title));
  const empty = unavailable(section);
  if (empty) shell.append(empty);
  return shell;
}

function addDefinition(grid: HTMLElement, label: string, value: unknown, unit = ""): void {
  const shown = text(value);
  if (shown === null) return;
  const item = element("div", "detail-stat");
  item.append(element("dt", undefined, label), element("dd", undefined, `${shown}${unit}`));
  grid.append(item);
}

const MECHANIC_LABELS: Record<string, string> = {
  physical: "物理", magic: "魔力", fire: "火", lightning: "雷", holy: "圣",
  strength: "力气", dexterity: "灵巧", intelligence: "智力", faith: "信仰", arcane: "感应",
  str: "力气", dex: "灵巧", int: "智力", fai: "信仰", arc: "感应",
  bleed: "出血", blood_loss: "出血", frost: "冻伤", poison: "中毒", rot: "腐败", sleep: "催眠", madness: "发狂",
};

const ITEM_DESCRIPTION_KINDS = new Set([
  "weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "spell",
  "material", "consumable", "item", "ash_of_war", "spirit_ash",
]);

function addMap(grid: HTMLElement, value: unknown): number {
  const map = record(value);
  if (!map) return 0;
  let count = 0;
  for (const [key, item] of Object.entries(map)) {
    const label = MECHANIC_LABELS[key.toLowerCase()];
    if (label && text(item) !== null) {
      addDefinition(grid, label, item);
      count += 1;
    }
  }
  return count;
}

function addMechanicGroup(parent: HTMLElement, title: string, value: unknown): number {
  const group = element("section", "mechanic-group");
  const grid = element("dl", "detail-stat-grid");
  const count = addMap(grid, value);
  if (!count) return 0;
  group.append(element("h4", undefined, title), grid);
  parent.append(group);
  return count;
}

function statContext(stat: DetailStat): string {
  const parts: string[] = [];
  if (stat.upgrade_level !== null && stat.upgrade_level !== undefined) parts.push(`+${stat.upgrade_level}`);
  if (stat.affinity) parts.push(stat.affinity);
  if (stat.context === "pve") parts.push("PVE");
  if (stat.context === "pvp") parts.push("PVP");
  return parts.join(" · ") || "基础数值";
}

function renderMechanics(section: DetailSection, title: string): HTMLElement {
  const shell = sectionShell(title, section);
  if (section.availability !== "available") return shell;
  const stats = Array.isArray(section.data?.stats) ? section.data.stats as DetailStat[] : [];
  if (!stats.length) {
    shell.append(element("p", "muted", "当前条件下没有可显示的数值。"));
    return shell;
  }
  const list = element("div", "mechanic-list");
  for (const stat of stats) {
    const card = element("article", "mechanic-card");
    card.append(element("h3", undefined, statContext(stat)));
    const grid = element("dl", "detail-stat-grid");
    addDefinition(grid, "重量", stat.weight);
    addDefinition(grid, "专注消耗", stat.fp_cost, " FP");
    addDefinition(grid, "精力消耗", stat.stamina_cost);
    if (grid.childElementCount) card.append(grid);
    let mechanicCount = grid.childElementCount;
    mechanicCount += addMechanicGroup(card, "攻击力与减伤", stat.damage_types);
    mechanicCount += addMechanicGroup(card, "能力需求", stat.requirements);
    mechanicCount += addMechanicGroup(card, "能力补正", stat.scaling);
    mechanicCount += addMechanicGroup(card, "异常累积", stat.status_buildup);
    if (!mechanicCount) card.append(element("p", "muted", "这一条记录没有适合直接展示的数值。"));
    list.append(card);
  }
  shell.append(list);
  return shell;
}

function overview(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const isItemDescription = ITEM_DESCRIPTION_KINDS.has(entry.detail_kind);
  const shell = sectionShell(isItemDescription ? "物品说明" : "概览", section);
  if (section.availability !== "available") return shell;
  const description = text(section.data?.description) ?? entry.description ?? null;
  if (description) shell.append(element("p", "detail-description", description));
  if (isItemDescription) {
    if (!description) shell.append(element("p", "muted", "暂无说明文本。"));
    return shell;
  }
  const facts = records(section.data?.facts);
  if (facts.length) {
    const list = element("ul", "fact-list");
    for (const fact of facts) {
      const statement = text(fact.evidence) ?? text(fact.relation) ?? text(fact.theme) ?? text(fact.subtype);
      if (statement) list.append(element("li", undefined, statement));
    }
    if (list.childElementCount) shell.append(list);
  }
  if (!description && !facts.length) shell.append(element("p", "muted", "这条资料暂时没有概览文字。"));
  return shell;
}

const ACQUISITION_LABELS: Record<string, string> = {
  pickup: "拾取", drop: "敌人掉落", purchase: "购买", reward: "奖励", quest: "任务获得", starting: "初始获得",
};

function acquisition(section: DetailSection): HTMLElement {
  const shell = sectionShell("如何获得", section);
  if (section.availability !== "available") return shell;
  const items = records(section.data?.records);
  if (!items.length) {
    shell.append(element("p", "muted", "暂未收录可靠的获取方式。"));
    return shell;
  }
  const list = element("ol", "acquisition-list");
  for (const item of items) {
    const card = element("li", "acquisition-card");
    const kind = text(item.acquisition_type) ?? "unknown";
    card.append(element("strong", undefined, ACQUISITION_LABELS[kind] ?? "获取方式"));
    const location = [text(item.region), text(item.location)].filter(Boolean).join(" · ");
    if (location) card.append(element("p", undefined, location));
    const stage = text(item.earliest_stage);
    if (stage) card.append(element("p", "muted", `最早阶段：${stage}`));
    if (item.is_repeatable === true) card.append(element("span", "detail-tag", "可重复获得"));
    if (item.is_repeatable === false) card.append(element("span", "detail-tag", "每周目一次"));
    list.append(card);
  }
  shell.append(list);
  return shell;
}

function material(section: DetailSection): HTMLElement {
  const shell = sectionShell("物品用途", section);
  if (section.availability === "available") {
    const category = text(section.data?.category);
    shell.append(element("p", undefined, category ? `类别：${category}` : "用途资料仍在整理。"));
  }
  return shell;
}

function location(section: DetailSection): HTMLElement {
  const shell = sectionShell("地点说明", section);
  if (section.availability === "available") {
    shell.append(element("p", "detail-description", text(section.data?.description) ?? "地点说明仍在整理。"));
  }
  return shell;
}

function evidence(section: DetailSection): HTMLElement {
  const shell = sectionShell("依据与出处", section);
  if (section.availability !== "available") return shell;
  const items = Array.isArray(section.data?.items) ? section.data.items as EvidenceItem[] : [];
  if (!items.length) {
    shell.append(element("p", "muted", "暂无可展开的证据摘录。"));
    return shell;
  }
  const list = element("div", "detail-evidence-list");
  for (const item of items) {
    const disclosure = element("details", "detail-evidence");
    disclosure.append(element("summary", undefined, item.text ? "查看证据摘录" : "查看结构化依据"));
    if (item.text) disclosure.append(element("p", undefined, item.text));
    const structured = record(item.structured_fact);
    if (structured) {
      const grid = element("dl", "detail-stat-grid");
      addMap(grid, structured);
      if (grid.childElementCount) disclosure.append(grid);
    }
    list.append(disclosure);
  }
  shell.append(list);
  return shell;
}

function generic(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const shell = sectionShell("基本资料", section);
  if (section.availability === "available") {
    shell.append(element("p", "muted", `${entry.name_zh ?? entry.name_en ?? "此词条"}目前以通用资料展示，更多细节会在有可靠数据时补充。`));
  }
  return shell;
}

function relationshipSummary(section: DetailSection): HTMLElement {
  const shell = sectionShell("相关记录", section);
  if (section.availability === "available") {
    const count = typeof section.data?.relation_count === "number" ? section.data.relation_count : 0;
    shell.append(element("p", undefined, count ? `已收录 ${count} 条相关人物、地点或事件记录。` : "暂未收录关联记录。"));
  }
  return shell;
}

function craftingSummary(section: DetailSection): HTMLElement {
  const shell = sectionShell("制作信息", section);
  if (section.availability === "available") {
    const count = Array.isArray(section.data?.records) ? section.data.records.length : 0;
    shell.append(element("p", undefined, count ? `已收录 ${count} 条制作记录。` : "暂未收录制作方式。"));
  }
  return shell;
}

function unknown(section: DetailSection): HTMLElement {
  const shell = sectionShell("其他资料", section);
  if (section.availability === "available") {
    shell.append(element("p", "muted", "这部分资料暂不能在当前页面安全展示，其他内容不受影响。"));
  }
  return shell;
}

const SECTION_REGISTRY: Record<string, SectionRenderer> = {
  overview,
  acquisition,
  weapon: (section) => renderMechanics(section, "武器数值"),
  armor: (section) => renderMechanics(section, "防具数值"),
  spell: (section) => renderMechanics(section, "法术消耗与需求"),
  equipment: (section) => renderMechanics(section, "装备效果"),
  material,
  location,
  relationship_summary: relationshipSummary,
  evidence,
  crafting: craftingSummary,
  generic,
};

export function renderDetailSection(section: DetailSection, entry: EntryIdentity): HTMLElement {
  return (SECTION_REGISTRY[section.kind] ?? unknown)(section, entry);
}

export function sourceSummary(sources: DetailSourceReference[]): string[] {
  const labels = new Set<string>();
  for (const source of sources) {
    if (source.kind === "opinion") labels.add("社区整理");
    else if (source.url) labels.add("公开资料");
    else labels.add("游戏资料");
    if (source.license) labels.add(`许可：${source.license}`);
    if (source.usage_restrictions) labels.add("使用范围受限");
  }
  return [...labels];
}
