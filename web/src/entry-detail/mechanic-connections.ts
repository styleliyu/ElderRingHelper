import type { ApiClient } from "../api/client";
import type { DetailStat, EntryDetailResponse } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { entryHash, selectionHref, topicHash } from "../router";
import { element } from "./matrix-table";
import { configLabel, currentConfig, fromArticle, weaponHref, type Config } from "./mechanic-configuration";
import { confirmsRule, mechanics, type Evidence, type Mechanic } from "./mechanic-evidence";
import { loadControl } from "./mechanic-load";

const OWNER = "eldenring";
const EXCHANGE = "er:mechanic:vanilla-remembrance-and-reinforcement";
const LOAD = "er:mechanic:vanilla-equip-load";
const COMBAT = "er:mechanic:vanilla-two-hand-and-combat";

export interface MechanicOptions {
  api: ApiClient;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  linksAvailable?: Promise<boolean>;
  query?: URLSearchParams;
}

export function sameEdition(detail: EntryDetailResponse, owner: EntryDetailResponse, id: string) {
  return detail.schema_version === "entry-detail-v1" && detail.status === "found" && detail.profile === "local-full"
    && detail.entry.entity_id === id && detail.build_id && detail.build_id === owner.build_id
    && detail.data_version === owner.data_version;
}

function readable(detail: EntryDetailResponse) {
  return !!detail.data_version && !detail.mod_item && ["available", "partial"].includes(detail.entry.availability)
    && Array.isArray(detail.sections) && Boolean(detail.entry.name_zh?.trim() || detail.entry.name_en?.trim());
}

function live({ signal, api }: MechanicOptions) {
  return !signal.aborted && api.datasetId === OWNER;
}

function link(label: string, href: string) {
  const a = element("a", label, "text-link");
  a.href = href;
  return a;
}

function name({ entry }: EntryDetailResponse) {
  return displayEntryNames(entry.name_zh, entry.name_en).primary;
}

function origin(mechanic: Mechanic, query?: URLSearchParams) {
  const id = query?.get("from_entry");
  if (!id) return;
  if ((mechanic.id === LOAD || mechanic.id === COMBAT) && (query?.has("from_affinity") || query?.has("from_upgrade"))
    && !fromArticle(query, "from_entry")) return;
  if (mechanic.id === LOAD) return /^er:(?:weapon|protector):\d{1,10}$/.test(id) ? id : undefined;
  if (mechanic.id === COMBAT) return /^er:weapon:\d{1,10}$/.test(id) ? id : undefined;
  if (mechanic.id === EXCHANGE) return /^er:(?:goods|weapon|gem|accessory):\d{1,10}$/.test(id) ? id : undefined;
  if (/^er:goods:\d{1,10}$/.test(id)) return id;
}

interface Example {
  detail: EntryDetailResponse;
  evidence: Evidence;
  config?: Config;
}

function defaultStat(detail: EntryDetailResponse): DetailStat | undefined {
  const stats = detail.sections.find(section => section.kind === "weapon")?.data?.stats;
  if (Array.isArray(stats) && stats.length === 1) return stats[0];
}

async function readExample(options: MechanicOptions, mechanic: Mechanic, id: string): Promise<Example | undefined> {
  const selected = mechanic.id === LOAD || mechanic.id === COMBAT ? fromArticle(options.query, "from_entry") : undefined;
  const config = selected?.id === id ? selected : undefined;
  const query = new URLSearchParams();
  if (config) {
    query.set("context", "shared");
    query.set("affinity", config.affinity);
    query.set("upgrade_level", String(config.level));
  }
  const detail = await options.api.entryDetail<EntryDetailResponse>(id, query, options.signal);
  if (!live(options) || !sameEdition(detail, options.detail, id) || !readable(detail)) return;
  if (config) {
    const returned = currentConfig(id, defaultStat(detail));
    if (returned?.affinity !== config.affinity || returned.level !== config.level) return;
  }
  const evidence = mechanic.match(detail);
  if (evidence) return { detail, evidence, config };
}

function sampleCard({ detail, evidence, config }: Example, from?: string) {
  const card = element("article", undefined, "mechanic-links__example");
  if (from === detail.entry.entity_id) card.append(element("span", t("正在阅读", "From your entry"), "muted"));
  const query = new URLSearchParams({ anchor: evidence.anchor });
  card.append(link(name(detail), config ? weaponHref(config) : entryHash(detail.entry.entity_id) + "?" + query));
  if (config) card.append(element("span", configLabel(config), "muted"));
  card.append(element("span", evidence.note, "mechanic-links__reason"));
  return card;
}

function categoryLinks(id: string, examples: Example[]) {
  const row = element("div", undefined, "mechanic-links__browse");
  function category(label: string, type: string, subcategory?: string) {
    if (!examples.some(({ detail: { entry } }) =>
      entry.entity_type === type && (!subcategory || entry.subcategory === subcategory))) return;
    const query = new URLSearchParams({ type });
    if (subcategory) query.set("subcategories", subcategory);
    row.append(link(label, selectionHref(OWNER, [OWNER], "#/search?" + query)));
  }
  if (id === LOAD) {
    category(t("浏览武器", "Browse weapons"), "weapon");
    category(t("浏览防具", "Browse armor"), "armor");
  }
  category(t("浏览盾牌", "Browse shields"), "shield");
  category(t("浏览骨灰", "Browse Spirit Ashes"), "spirit_ash");
  category(t("浏览制作笔记", "Browse cookbooks"), "item", "items.cookbooks");
  category(t("浏览结晶露滴", "Browse Crystal Tears"), "item", "items.tears");
  category(t("浏览调灵材料", "Browse spirit tuning materials"), "material", "items.reinforcement.glovewort");
  return row;
}

async function topicLink(host: HTMLElement, options: MechanicOptions, from?: Example) {
  const data = await options.api.readTopic("remembrances", options.detail.build_id, options.signal);
  if (!live(options) || data.dataset_id !== OWNER || data.build_id !== options.detail.build_id
    || data.id !== "remembrances" || data.availability !== "available" || !data.items.length) return;
  const query = new URLSearchParams();
  const material = from?.evidence.material;
  if (material && data.items.some(group => group.entity_id === material && (from.detail.entry.entity_id === material
    || group.rewards.some(item => item.acquisitions.some(record => record.member_id === from.detail.entry.entity_id))))) {
    query.set("pick", material);
  }
  host.append(link(t(`对照 ${data.items.length} 份追忆的兑换条件`, `Compare costs for ${data.items.length} Remembrances`),
    topicHash("remembrances", query)));
}

async function showExamples(host: HTMLElement, options: MechanicOptions, mechanic: Mechanic) {
  const from = origin(mechanic, options.query);
  const ids = new Set(from ? [from, ...mechanic.examples] : mechanic.examples);
  const results = await Promise.all([...ids].map(id => readExample(options, mechanic, id).catch(() => undefined)));
  if (!live(options)) return;
  const examples = results.filter((item): item is Example => !!item);
  const area = element("section", undefined, "mechanic-links mechanic-links--related");
  const browse = categoryLinks(mechanic.id, examples);
  if (examples.length) {
    const group = element("div", undefined, "mechanic-links__examples");
    group.append(...examples.map(item => sampleCard(item, from)));
    area.append(element("h3", t("相关词条示例", "Related examples")), group);
  }
  if (mechanic.id === LOAD) {
    const control = loadControl(options.detail, examples.map(item => item.detail));
    if (control) area.append(control);
  }
  if (browse.childElementCount) area.append(browse);
  function insert() {
    if (!live(options) || !area.childElementCount || area.parentNode) return;
    const list = host.querySelector(".mechanic-rule-list");
    if (list) list.after(area);
    else host.append(area);
  }
  insert();
  if (mechanic.id === EXCHANGE) {
    const selected = examples.find(item => item.detail.entry.entity_id === from);
    await topicLink(browse, options, selected).catch(() => undefined);
    if (browse.childElementCount) area.append(browse);
    insert();
  }
}

function relatedRule(root: HTMLElement, options: MechanicOptions, mechanic: Mechanic) {
  const evidence = mechanic.match(options.detail);
  if (!evidence) return;
  const kind = evidence.anchor.slice("section-".length);
  const host = root.querySelector<HTMLElement>(`[data-section-kind="${kind}"]`);
  if (!host) return;
  const area = element("div", undefined, "mechanic-links mechanic-links--related");
  const note = element("span", evidence.note, "mechanic-links__reason");
  const query = new URLSearchParams({ anchor: "section-mechanic", from_entry: options.detail.entry.entity_id });
  const jump = element("a", undefined, "text-link");
  function setTarget(stat?: DetailStat) {
    const config = currentConfig(options.detail.entry.entity_id, stat);
    if (config) {
      query.set("from_affinity", config.affinity);
      query.set("from_upgrade", String(config.level));
    } else {
      query.delete("from_affinity");
      query.delete("from_upgrade");
    }
    jump.href = entryHash(mechanic.id) + "?" + query;
  }
  setTarget(kind === "weapon" ? defaultStat(options.detail) : undefined);
  void options.linksAvailable?.then(async enabled => {
    if (!enabled || !live(options)) return;
    const detail = await options.api.entryDetail<EntryDetailResponse>(mechanic.id,
      new URLSearchParams({ include: "mechanic" }), options.signal);
    if (!live(options) || !sameEdition(detail, options.detail, mechanic.id) || !readable(detail) || !confirmsRule(detail, mechanic)) return;
    jump.textContent = t("查看规则 · ", "See rules · ") + name(detail);
    area.append(jump, note);
    host.append(area);
  }).catch(() => undefined);
  if (kind === "weapon") return (stat: DetailStat) => {
    const current = mechanic.match(options.detail, stat);
    area.hidden = !current;
    note.textContent = current?.note ?? "";
    setTarget(stat);
  };
}

export function mountConnections(root: HTMLElement, options: MechanicOptions) {
  const { detail } = options;
  if (!readable(detail) || !options.linksAvailable) return;
  if (detail.entry.entity_type === "mechanic") {
    const mechanic = mechanics.find(item => item.id === detail.entry.entity_id);
    const host = root.querySelector<HTMLElement>('[data-section-kind="mechanic"]');
    if (host && mechanic && confirmsRule(detail, mechanic)) {
      void options.linksAvailable.then(enabled => {
        if (enabled && live(options)) return showExamples(host, options, mechanic);
      }).catch(() => undefined);
    }
    return;
  }
  const updates = mechanics.map(item => relatedRule(root, options, item)).filter(update => !!update);
  if (updates.length) return { update(stat: DetailStat) {
    if (live(options)) updates.forEach(update => update(stat));
  } };
}
