import type { ApiClient } from "../api/client";
import type { DetailStat, EntryDetailResponse } from "../api/types";
import { renderNow } from "../dom";
import { displayEntryNames, t } from "../i18n";
import { entryHash, selectionHref, topicHash } from "../router";
import { element } from "./matrix-table";
import { configLabel, currentConfig, fromArticle, originPlan, ruleQuery, sameOriginBuild, weaponHref, type Config } from "./mechanic-configuration";
import { confirmsRule, mechanics, type Evidence, type Mechanic } from "./mechanic-evidence";
import { loadControl } from "./mechanic-load";
import type { WorkshopPlan } from "./workshop-plans";
import { strengthRequirement } from "./workshop-attack";

const OWNER = "eldenring";
const EXCHANGE = "er:mechanic:vanilla-remembrance-and-reinforcement";
const LOAD = "er:mechanic:vanilla-equip-load";
const COMBAT = "er:mechanic:vanilla-two-hand-and-combat";
const PHYSICK = "er:mechanic:vanilla-wondrous-physick";

export interface MechanicOptions {
  updateLayout?: typeof renderNow;
  api: ApiClient;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  linksAvailable?: Promise<boolean>;
  matrixAvailable?: Promise<boolean>;
  query?: URLSearchParams;
}

export function sameEdition(detail: EntryDetailResponse, owner: EntryDetailResponse, id: string) {
  return detail.schema_version === "entry-detail-v1" && detail.status === "found" && detail.profile === "local-full"
    && (!("dataset_id" in detail) || detail.dataset_id === OWNER)
    && !detail.mod_item && detail.entry?.entity_id === id && !!detail.build_id && detail.build_id === owner.build_id
    && !!detail.data_version && detail.data_version === owner.data_version;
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

function origin(mechanic: Mechanic, { query, detail }: MechanicOptions) {
  const id = query?.get("from_entry");
  if (!id || !sameOriginBuild(query, detail.build_id)) return;
  if (["from_affinity", "from_upgrade", "from_ash", "from_coating"].some(key => query?.has(key))
    && !fromArticle(query, "from_entry", detail.build_id)) return;
  if (mechanic.id === LOAD) return /^er:(?:weapon|protector|accessory):\d{1,10}$/.test(id) ? id : undefined;
  if (mechanic.id === COMBAT) return /^er:(?:weapon|accessory):\d{1,10}$/.test(id) ? id : undefined;
  if (mechanic.id === EXCHANGE) return /^er:(?:goods|weapon|gem|accessory):\d{1,10}$/.test(id) ? id : undefined;
  if (/^er:goods:\d{1,10}$/.test(id)) return id;
}

interface Example {
  detail: EntryDetailResponse;
  evidence: Evidence;
  config?: Config;
  plan?: WorkshopPlan;
  setup?: string;
}

interface WeaponEvidence {
  plan?: WorkshopPlan;
  setup?: string;
  combat?: Evidence;
  ashes?: ReadonlyArray<{ id: string; skill: string; title: string }>;
}

export async function readWeaponEvidence(
  options: MechanicOptions, detail: EntryDetailResponse, requested?: Config,
): Promise<WeaponEvidence | undefined> {
  if (detail.entry.entity_type !== "weapon" || !(await options.matrixAvailable) || !live(options)) return;
  const local = options.api.localReader?.();
  if (!local || local.datasetId !== OWNER) return;
  const { selectedWeapon, weaponConditions, ashChoices, supportsTwoHanded } = await import("./weapon-effects");
  const selected = selectedWeapon(detail, detail);
  if (!selected || !live(options)) return;
  const { config, stat } = selected;
  const raw = await local.weaponEffects(config.id, config.affinity, config.level, options.signal);
  if (!live(options)) return;
  const row = weaponConditions(raw, detail.build_id, config, stat);
  if (!row) return;
  const ashes = ashChoices(detail, row)?.choices;
  const result: WeaponEvidence = { ashes };
  const plan = requested && originPlan(options.query, detail.build_id, config);
  if (plan && (plan.ash || plan.coating)) {
    const ash = ashes?.find(item => item.id === plan.ash);
    const coating = row.can_enchant && row.links.find(item => item.id === plan.coating);
    if ((!plan.ash || ash) && (!plan.coating || coating)) {
      result.plan = plan;
      result.setup = [ash?.title, coating && displayEntryNames(coating.name, coating.name_en).primary]
        .filter(Boolean).join(" · ");
    }
  }
  if (row.two_hand && row.links.some(link => link.id === COMBAT)) {
    const need = !Array.isArray(stat.requirements) && stat.requirements?.strength;
    let note = row.paired ? "双手共持时改用成对动作。" : "可双手共持。";
    if (supportsTwoHanded(row) && typeof need === "number" && Number.isSafeInteger(need) && need > 0
      && !stat.not_applicable_fields?.some(field => field === "requirements" || field === "requirements.strength")) {
      note = `单手需 ${need} 力气，双手共持需 ${strengthRequirement(need, true)} 力气。其他能力要求不变。`;
    }
    result.combat = { note, anchor: "section-weapon" };
  }
  return result;
}

export function defaultStat(detail: EntryDetailResponse): DetailStat | undefined {
  const [section, duplicate] = detail.sections.filter(item => item.kind === "weapon");
  const stats = section?.data?.stats;
  if (!duplicate && Array.isArray(stats) && stats.length === 1) return stats[0];
}

async function readExample(options: MechanicOptions, mechanic: Mechanic, id: string, from?: string): Promise<Example | undefined> {
  const config = from === id ? fromArticle(options.query, "from_entry", options.detail.build_id) : undefined;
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
  const needsPlan = config && (options.query?.has("from_ash") || options.query?.has("from_coating"));
  const extras = needsPlan || mechanic.id === COMBAT
    ? await readWeaponEvidence(options, detail, config).catch(() => undefined) : undefined;
  const evidence = mechanic.id === COMBAT && detail.entry.entity_type === "weapon" ? extras?.combat : mechanic.match(detail);
  if (evidence) return { detail, evidence, config, plan: extras?.plan,
    setup: extras?.setup ?? (needsPlan ? "仅带回质变和强化等级" : undefined) };
}

function sampleCard({ detail, evidence, config, plan, setup }: Example, from: string | undefined, tryOn: boolean) {
  const card = element("article", undefined, "mechanic-links__example");
  if (from === detail.entry.entity_id) card.append(element("span", t("正在阅读", "From your entry"), "muted"));
  const query = new URLSearchParams({ anchor: evidence.anchor });
  card.append(link(name(detail), config ? weaponHref(config, detail.build_id, plan, evidence.anchor)
    : entryHash(detail.entry.entity_id) + "?" + query));
  if (config) card.append(element("span", [configLabel(config), setup].filter(Boolean).join(" · "), "muted"));
  if (tryOn && ["talisman", "armor"].includes(detail.entry.entity_type)) {
    const trial = new URLSearchParams({ try: detail.entry.entity_id, edition: detail.build_id });
    card.append(link("试装", "#/saved?" + trial));
  }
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
  category(t("浏览护符", "Browse talismans"), "talisman");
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
  host.append(link(t("对照追忆的兑换条件", "Compare Remembrance costs"),
    topicHash("remembrances", query)));
}

async function showExamples(host: HTMLElement, options: MechanicOptions, mechanic: Mechanic) {
  const from = origin(mechanic, options);
  const ids = new Set(from ? [from, ...mechanic.examples] : mechanic.examples);
  const results = await Promise.all([...ids].map(id => readExample(options, mechanic, id, from).catch(() => undefined)));
  const loadout = (mechanic.id === LOAD || mechanic.id === COMBAT) && !!options.api.localReader?.()
    && (await options.matrixAvailable?.catch(() => false)) === true;
  if (!live(options)) return;
  const examples = results.filter((item): item is Example => !!item);
  const selected = examples.find(item => item.detail.entry.entity_id === from);
  const mix = mechanic.id === PHYSICK ? await import("./mechanic-physick")
    .then(({ physickPanel }) => physickPanel(options, selected?.detail)).catch(() => undefined) : undefined;
  if (!live(options)) return;
  const area = element("details", undefined, "mechanic-links mechanic-links--related");
  const browse = categoryLinks(mechanic.id, examples);
  if (mix) area.append(mix);
  const cards = mix ? examples.filter(item => item.detail.entry.subcategory !== "items.tears") : examples;
  if (cards.length) {
    const group = element("div", undefined, "mechanic-links__examples");
    group.append(...cards.map(item => sampleCard(item, from, loadout)));
    area.append(group);
  }
  if (mechanic.id === LOAD) {
    const control = loadControl(options.detail, examples.map(item => item.detail));
    if (control) area.prepend(control);
  }
  if (loadout) browse.append(link("打开配装", "#/saved?loadout=1"));
  if (browse.childElementCount) area.append(browse);
  function insert() {
    if (!live(options) || !area.childElementCount || area.parentNode) return;
    const title = mix ? t("调配灵药", "Mix the Wondrous Physick")
      : area.querySelector(".mechanic-links__load") ? t("负重试算与配装", "Check equip load")
      : mechanic.id === EXCHANGE ? t("查看追忆与强化材料", "Remembrances and materials")
      : t("查看相关词条", "Related examples");
    area.prepend(element("summary", title));
    host.append(area);
  }
  insert();
  if (mechanic.id === EXCHANGE) {
    await topicLink(browse, options, selected).catch(() => undefined);
    if (browse.childElementCount) area.append(browse);
    insert();
  }
}

interface Connection extends Pick<Mechanic, "id" | "match"> {
  verify: (detail: EntryDetailResponse) => boolean;
  weapon?: boolean;
}

function relatedRule(root: HTMLElement, options: MechanicOptions, mechanic: Connection, groups: Map<HTMLElement, HTMLElement>) {
  const evidence = mechanic.match(options.detail);
  if (!evidence) return;
  const kind = evidence.anchor.slice("section-".length);
  const host = root.querySelector<HTMLElement>(`[data-section-kind="${kind}"]:not(.entry-catalog)`);
  if (!host) return;
  const area = element("div", undefined, "mechanic-links mechanic-links--related mechanic-links--inline");
  const group = groups.get(host) ?? element("div", undefined, "mechanic-guides");
  groups.set(host, group);
  const note = kind === "weapon" || kind === "armor" || mechanic.id === LOAD || evidence.label ? undefined
    : element("span", evidence.note, "mechanic-links__reason");
  const id = options.detail.entry.entity_id;
  let jump = element("a", undefined, "text-link");
  let stat = defaultStat(options.detail);
  let plan: WorkshopPlan | undefined;
  let original: string | undefined;
  function setTarget() {
    if (area.hidden && original) {
      jump.href = original;
      return;
    }
    const config = currentConfig(id, stat);
    jump.href = entryHash(mechanic.id) + "?" + ruleQuery(id, options.detail.build_id, config, plan,
      mechanic.weapon ? "from_weapon" : "from_entry");
  }
  setTarget();
  const position = document.createComment("");
  group.append(position);
  void options.linksAvailable?.then(async enabled => {
    if (!enabled || !live(options)) return;
    if (mechanic.weapon && (!(await options.matrixAvailable) || !live(options))) return;
    const header = Array.from(root.querySelectorAll<HTMLAnchorElement>(".mechanic-reading a"))
      .find(link => link.hash === entryHash(mechanic.id));
    const detail = await options.api.entryDetail<EntryDetailResponse>(mechanic.id,
      new URLSearchParams({ include: "mechanic" }), options.signal);
    if (!live(options) || !sameEdition(detail, options.detail, mechanic.id) || !readable(detail) || !mechanic.verify(detail)) return;
    if (header) {
      original = header.href;
      jump = header;
      setTarget();
      return;
    }
    const weight = mechanic.id === LOAD && root.querySelector(".entry-scalar-strip dt");
    if (weight && weight.textContent === t("重量", "Weight")) {
      jump.title = name(detail);
      jump.textContent = weight.textContent;
      weight.replaceChildren(jump);
      return;
    }
    jump.textContent = mechanic.weapon ? t("补正等级与战灰质变", "Scaling and affinities") : evidence.label ?? name(detail);
    area.append(jump);
    if (note) area.append(note);
    (options.updateLayout ?? renderNow)(() => {
      position.replaceWith(area);
      if (!group.parentNode) host.insertBefore(group, host.querySelector(":scope > .entry-topics"));
    });
  }).catch(() => undefined);
  if (stat || kind === "weapon") return {
    update(next: DetailStat) {
      stat = next;
      if (kind === "weapon") {
        const current = mechanic.match(options.detail, next);
        area.hidden = !current;
      }
      setTarget();
    },
    plan(next?: WorkshopPlan) {
      plan = next;
      setTarget();
    },
  };
}

export function mountConnections(root: HTMLElement, options: MechanicOptions, scaling?: Connection) {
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
  const rules: Connection[] = mechanics.map(item => ({ ...item, verify: detail => confirmsRule(detail, item) }));
  if (scaling) rules.push(scaling);
  const groups = new Map<HTMLElement, HTMLElement>();
  const updates = rules.map(item => relatedRule(root, options, item, groups)).filter(update => !!update);
  if (updates.length) return {
    update(stat: DetailStat) {
      if (live(options)) updates.forEach(item => item.update(stat));
    },
    plan(plan?: WorkshopPlan) {
      if (live(options)) updates.forEach(item => item.plan(plan));
    },
  };
}
