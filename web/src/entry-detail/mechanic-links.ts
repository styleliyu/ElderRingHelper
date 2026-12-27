import type { DetailStat, EntryDetailResponse, SkillData, WeaponDetailData } from "../api/types";
import { attributes } from "../api/weapon-matrix";
import { displayEntryNames, localizeAffinity, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { element, fieldName } from "./matrix-table";
import { configLabel, currentConfig, fromArticle, weaponHref, type Config } from "./mechanic-configuration";
import { mountConnections, sameEdition, type MechanicOptions as Options } from "./mechanic-connections";
import "./mechanic-links.css";

const OWNER = "eldenring";
const RULE = "er:mechanic:vanilla-weapon-scaling";
const VERSION = "1.17.1";
const TUTORIAL = "vanilla:TutorialBody:302000,402320";
const MENU = "vanilla:MenuValueTableParam:100..106";
// These are reading examples only. Their names, configuration and slot state come from this build.
const EXAMPLES = ["er:weapon:1000000", "er:weapon:9060000"];

function readRule(detail: EntryDetailResponse) {
  const section = detail.sections.find(item => item.kind === "mechanic");
  const data = section?.data;
  if (detail.entry.entity_type !== "mechanic" || detail.entry.entity_id !== RULE || section?.availability !== "available"
    || section.context.game_version !== VERSION || section.context.context !== "shared"
    || data?.dataset_id !== OWNER || data.mode !== "standard" || data.evidence_level !== "game_param") return;
  const verified = (id: string) => section.source_refs.some(ref => ref.source_id === id && ref.kind === "fact"
    && ref.revision === VERSION && ref.game_version === VERSION);
  const row = Array.isArray(data.rules) && data.rules.length === 1 ? data.rules[0] : undefined;
  if (!verified(TUTORIAL) || typeof row?.trigger !== "string" || !row.trigger.trim()
    || typeof row.effect !== "string" || !row.effect.trim()) return;
  const grades = verified(MENU) && Array.isArray(data.thresholds) ? data.thresholds.flatMap(item => {
    const grade = typeof item?.label === "string" && /^([SABCDE])(?:\s|$)/.exec(item.label)?.[1];
    return grade && typeof item.range_display === "string" && item.range_display ? [grade] : [];
  }) : [];
  return { trigger: String(row.trigger), effect: String(row.effect), grades };
}

function weaponConfig(detail: EntryDetailResponse) {
  const section = detail.sections.find(item => item.kind === "weapon");
  const data = section?.data as WeaponDetailData | undefined;
  if (detail.entry.entity_type !== "weapon" || data?.detail_kind !== "weapon" || data.equipment_type !== "weapon"
    || !section || !["available", "partial"].includes(section.availability) || data.stats?.length !== 1) return;
  return currentConfig(detail.entry.entity_id, data.stats[0]);
}

function link(text: string, href: string) {
  const a = element("a", text, "text-link");
  a.href = href;
  return a;
}

function ruleHref(config: Config) {
  const params = new URLSearchParams({
    anchor: "section-mechanic", from_weapon: config.id, from_affinity: config.affinity, from_upgrade: String(config.level),
  });
  return entryHash(RULE) + "?" + params;
}

function gradeSearch(grades: string[], config?: Config) {
  const bar = element("div", undefined, "mechanic-links__search");
  const attribute = element("select");
  attribute.setAttribute("aria-label", t("补正属性", "Scaling attribute"));
  for (const key of attributes) attribute.append(new Option(fieldName(key), key));
  const grade = element("select");
  grade.setAttribute("aria-label", t("补正档位", "Scaling grade"));
  for (const value of grades) grade.append(new Option(value, value));
  grade.value = "C";
  const same = element("input");
  same.type = "checkbox";
  same.checked = Boolean(config);
  const jump = link(t("查看结果", "See results"), "");
  function update() {
    const stat = fieldName(attribute.value);
    const scope = config && same.checked ? t(` ${localizeAffinity(config.affinity)}质变 +${config.level}`,
      ` +${config.level} ${localizeAffinity(config.affinity).toLowerCase()} affinity`) : "";
    const q = t(`${stat}补正${grade.value}${scope}`, `weapons with ${grade.value} ${stat.toLowerCase()} scaling${scope}`);
    jump.href = selectionHref(OWNER, [OWNER], "#/search?" + new URLSearchParams({ type: "weapon", q }));
  }
  bar.append(element("span", t("按补正筛选武器", "Filter weapons by scaling")), attribute, grade);
  if (config) {
    const limit = element("label");
    limit.append(same, configLabel(config));
    bar.append(limit);
  }
  bar.append(jump);
  bar.onchange = update;
  update();
  return bar;
}

type Assessment = {
  status: "fixed" | "replaceable";
  skill: string;
  candidates: { ash: string; name: string }[];
};

async function assessSlot({ api, signal }: Options, detail: EntryDetailResponse): Promise<Assessment | undefined> {
  const skill = detail.sections.find(section => section.kind === "skill");
  const slot = (skill?.data as SkillData | undefined)?.active_slot;
  const active = slot?.default_skill;
  if (skill?.availability !== "available" || skill.context.context !== "shared" || slot?.state !== "resolved"
    || slot.capacity !== 1 || slot.active_source !== "default" || !active || active.resolution_status !== "resolved"
    || !active.is_default || active.slot_role !== "default_active" || active.binding_kind !== "built_in"
    || slot.active_skill?.entity_id !== active.entity_id || slot.is_replaceable !== active.is_replaceable
    || !active.source_refs?.some(ref => ref.kind === "fact" && ref.source_id === "local_regulation" && ref.revision)
    || !Array.isArray(slot.compatible_candidates)) return;
  const id = detail.entry.entity_id;
  const [built, available] = await Promise.all([
    api.entryLinks(id, detail.build_id, { kind: "built_in", direction: "out", limit: 1 }, signal),
    api.entryLinks(id, detail.build_id, { kind: "ash_compatible", direction: "out", limit: 3 }, signal),
  ]);
  const owner = built.items[0];
  if (built.total !== 1 || owner?.id !== active.entity_id || !owner.bindings.some(binding => binding.weapon_id === id
    && binding.skill_id === owner.id && binding.replaceable === slot.is_replaceable)) return;
  const name = displayEntryNames(owner.name, owner.name_en).primary;
  if (!slot.is_replaceable) {
    if (available.availability !== "empty" || slot.compatible_candidates.length) return;
    return { status: "fixed", skill: name, candidates: [] };
  }
  const candidates = available.items.flatMap(item => {
    const binding = item.bindings.find(row => row.weapon_id === id && row.skill_id === item.id && row.ash_id);
    const found = slot.compatible_candidates.find(row => row.entity_id === item.id && row.resolution_status === "resolved"
      && row.binding_kind === "ash_compatible" && !row.is_default && row.slot_role === "compatible_candidate");
    if (!found || !binding?.ash_id || !/^er:gem:[0-9]+$/.test(binding.ash_id)) return [];
    return [{ ash: binding.ash_id, name: displayEntryNames(item.name, item.name_en).primary }];
  });
  if (candidates.length) return { status: "replaceable", skill: name, candidates };
}

function assessmentView(result?: Assessment) {
  const area = element("div", undefined, "mechanic-links__slot");
  area.dataset.state = result?.status ?? "unknown";
  if (!result) {
    area.append(element("span", t("槽位与战灰记录未能互相核实，能否替换未知。",
      "Slot and Ash records could not be verified together. Replacement is unknown."), "muted"));
    return area;
  }
  const fixed = result.status === "fixed";
  area.append(element("strong", fixed ? t("固定战技", "Fixed skill") : t("可替换", "Replaceable")),
    element("span", t("默认 · ", "Default · ") + result.skill));
  if (!fixed) {
    const row = element("div", undefined, "mechanic-links__ashes");
    row.append(element("span", t("兼容战灰示例", "Compatible Ashes"), "muted"));
    for (const candidate of result.candidates) {
      row.append(link(candidate.name, entryHash(candidate.ash) + "?anchor=section-skill-links"));
    }
    area.append(row);
  }
  return area;
}

function note() {
  return element("p", t(`原版 ${VERSION} · 依据武器的默认战技槽和战灰绑定记录。兼容战灰仅表示可选，未指定当前装备。`,
    `Base game ${VERSION} · Checked against default slots and Ash bindings. Compatible Ashes show available choices.`),
  "mechanic-links__note");
}

async function sample(options: Options, id: string, requested?: Config) {
  const { api, detail, signal } = options;
  const query = new URLSearchParams({ include: "weapon,skill", context: "shared" });
  if (requested) {
    query.set("affinity", requested.affinity);
    query.set("upgrade_level", String(requested.level));
  }
  const weapon = await api.entryDetail<EntryDetailResponse>(id, query, signal);
  if (signal.aborted || !sameEdition(weapon, detail, id)) return;
  const config = weaponConfig(weapon);
  if (!config || (requested && (config.affinity !== requested.affinity || config.level !== requested.level))) return;
  const card = element("article", undefined, "mechanic-links__example");
  const name = displayEntryNames(weapon.entry.name_zh, weapon.entry.name_en).primary;
  const title = link(name, weaponHref(config));
  if (requested) card.append(element("span", t("正在阅读", "From your entry"), "muted"));
  card.append(title, element("span", configLabel(config), "muted"));
  card.append(assessmentView(await assessSlot(options, weapon).catch(() => undefined)));
  return { card, config };
}

async function mountExamples(host: HTMLElement, options: Options, grades: string[]) {
  const origin = fromArticle(options.query);
  const ids = origin ? [...new Set([origin.id, ...EXAMPLES])] : EXAMPLES;
  const examples = await Promise.all(ids.map(id => sample(options, id, origin?.id === id ? origin : undefined)
    .catch(() => undefined)));
  if (options.signal.aborted || options.api.datasetId !== OWNER) return;
  const group = element("div", undefined, "mechanic-links__examples");
  for (const item of examples) if (item) group.append(item.card);
  if (group.childElementCount) {
    const area = element("section", undefined, "mechanic-links");
    area.append(element("h3", t("武器实例", "Weapon examples")), group, note());
    const rules = host.querySelector(".mechanic-rule-list");
    if (rules) rules.after(area);
    else host.append(area);
  }
  if (grades.length === 6 && new Set(grades).size === 6) {
    const bar = gradeSearch(grades, origin ? examples[0]?.config : undefined);
    const table = host.querySelector(".mechanic-threshold-table")?.parentElement;
    if (table && table !== host) table.after(bar);
    else host.append(bar);
  }
}

export function mountMechanicLinks(root: HTMLElement, options: Options) {
  const { api, detail, signal } = options;
  const id = detail.entry.entity_id;
  if (api.datasetId !== OWNER || signal.aborted || !sameEdition(detail, detail, id)) return;
  const live = () => !signal.aborted && api.datasetId === OWNER;
  const ruleSection = root.querySelector<HTMLElement>('[data-section-kind="mechanic"]');
  if (ruleSection && id === RULE) {
    const rule = readRule(detail);
    if (rule) void options.linksAvailable?.then(enabled => {
      if (enabled && live()) return mountExamples(ruleSection, options, rule.grades);
    }).catch(() => undefined);
    return;
  }
  const related = mountConnections(root, options);
  const weaponSection = root.querySelector<HTMLElement>('[data-section-kind="weapon"]');
  let config = weaponConfig(detail);
  if (!weaponSection || !config) return related;
  const area = element("details", undefined, "mechanic-links mechanic-links--weapon");
  const title = element("summary");
  const jump = link(t("对照武器实例与补正档位", "Compare weapon examples and scaling grades"), "");
  function draw() {
    area.hidden = !config;
    if (!config) return;
    title.textContent = t("战灰与质变规则 · ", "Ashes & affinities · ") + configLabel(config);
    jump.href = ruleHref(config);
  }
  draw();
  void options.linksAvailable?.then(async enabled => {
    if (!enabled || !live()) return;
    const source = await api.entryDetail<EntryDetailResponse>(RULE, new URLSearchParams({ include: "mechanic" }), signal);
    if (!live() || !sameEdition(source, detail, RULE)) return;
    const rule = readRule(source);
    if (!rule) return;
    const status = element("div", t("核对战技槽…", "Checking the skill slot…"));
    status.setAttribute("role", "status");
    const body = element("div", undefined, "mechanic-links__body");
    body.append(status, element("p", t("触发条件 · ", "Trigger (Chinese source) · ") + rule.trigger),
      element("p", t("限制 · ", "Restriction (Chinese source) · ") + rule.effect), jump, note());
    area.append(title, body);
    let started = false;
    area.addEventListener("toggle", () => {
      if (!area.open || started || !live()) return;
      started = true;
      void assessSlot(options, detail).catch(() => undefined).then(result => {
        if (live()) status.replaceChildren(assessmentView(result));
      });
    }, { signal });
    weaponSection.append(area);
  }).catch(() => undefined);
  return {
    update(stat: DetailStat) {
      if (!live()) return;
      related?.update(stat);
      config = currentConfig(id, stat);
      draw();
    },
  };
}
