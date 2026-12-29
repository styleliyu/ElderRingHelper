import type { DetailStat, EntryDetailResponse, SkillData, WeaponDetailData } from "../api/types";
import { attributes, type Attribute } from "../api/weapon-matrix";
import { displayEntryNames, localizeAffinity, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { element, fieldName } from "./matrix-table";
import { configLabel, currentConfig, fromArticle, weaponHref, type Config } from "./mechanic-configuration";
import { defaultStat, mountConnections, readWeaponEvidence, sameEdition, type MechanicOptions as Options } from "./mechanic-connections";
import "./mechanic-links.css";

const OWNER = "eldenring";
const RULE = "er:mechanic:vanilla-weapon-scaling";
const VERSION = "1.17.1";
const TUTORIAL = "vanilla:TutorialBody:302000,402320";
const MENU = "vanilla:MenuValueTableParam:100..106";
// These are reading examples only. Their names, configuration and slot state come from this build.
const EXAMPLES = ["er:weapon:1000000", "er:weapon:9060000"];

function readGrades(detail: EntryDetailResponse) {
  const [section, duplicate] = detail.sections.filter(item => item.kind === "mechanic");
  const data = section?.data;
  if (duplicate || detail.entry.entity_id !== RULE || detail.entry.detail_kind !== "mechanic"
    || detail.entry.entity_type !== "mechanic" || section?.availability !== "available"
    || section.context.game_version !== VERSION || section.context.context !== "shared"
    || data?.dataset_id !== OWNER || data.mode !== "standard" || data.evidence_level !== "game_param") return;
  const verified = (id: string) => section.source_refs.some(ref => ref.source_id === id && ref.kind === "fact"
    && ref.revision === VERSION && ref.game_version === VERSION);
  const row = Array.isArray(data.rules) && data.rules.length === 1 ? data.rules[0] : undefined;
  if (!verified(TUTORIAL) || typeof row?.trigger !== "string" || !row.trigger.trim()
    || typeof row.effect !== "string" || !row.effect.trim()) return;
  return verified(MENU) && Array.isArray(data.thresholds) ? data.thresholds.flatMap(item => {
    const grade = typeof item?.label === "string" && /^([SABCDE])(?:\s|$)/.exec(item.label)?.[1];
    return grade && typeof item.range_display === "string" && item.range_display ? [grade] : [];
  }) : [];
}

function weaponConfig(detail: EntryDetailResponse, current?: DetailStat) {
  const [section, duplicate] = detail.sections.filter(item => item.kind === "weapon");
  const data = section?.data as WeaponDetailData | undefined;
  if (duplicate || detail.entry.entity_type !== "weapon" || detail.entry.detail_kind !== "weapon"
    || data?.detail_kind !== "weapon" || data.equipment_type !== "weapon"
    || !section || !["available", "partial"].includes(section.availability) || data.stats?.length !== 1) return;
  const config = currentConfig(detail.entry.entity_id, current ?? data.stats[0]);
  if (!config || (!current && (section.context?.game_version !== VERSION || section.context.context !== "shared"
    || section.context.affinity !== config.affinity || section.context.upgrade_level !== config.level))) return;
  return config;
}

function scalingEvidence(detail: EntryDetailResponse, current?: DetailStat) {
  const config = weaponConfig(detail, current);
  const stat = current ?? defaultStat(detail);
  if (!config || stat?.projection_version !== "p10-equipment-v1" || stat.not_applicable_fields?.includes("scaling_coefficients")
    || !attributes.some(key => {
      const value = stat.scaling_coefficients?.[key];
      return typeof value === "number" && Number.isFinite(value) && value > 0
        && !stat.not_applicable_fields?.includes("scaling_coefficients." + key);
    })) return;
  return { anchor: "section-weapon", note: configLabel(config) };
}

function link(text: string, href: string) {
  const a = element("a", text, "text-link");
  a.href = href;
  return a;
}

type Grade = { key: Attribute; grade: string; value: number };

function gradeSearch(grades: string[], config?: Config, selected?: Grade) {
  const bar = element("div", undefined, "mechanic-links__search");
  const attribute = element("select");
  attribute.setAttribute("aria-label", t("补正属性", "Scaling attribute"));
  for (const key of attributes) attribute.append(new Option(fieldName(key), key));
  const grade = element("select");
  grade.setAttribute("aria-label", t("补正档位", "Scaling grade"));
  for (const value of grades) grade.append(new Option(value, value));
  if (selected) attribute.value = selected.key;
  grade.value = selected && grades.includes(selected.grade) ? selected.grade : "C";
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
  if (signal.aborted || api.datasetId !== OWNER || built.kind !== "built_in" || available.kind !== "ash_compatible"
    || [built, available].some(result => result.dataset_id !== OWNER || result.build_id !== detail.build_id
      || result.entity_id !== id || result.direction !== "out")) return;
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

type VerifiedWeapon = Awaited<ReturnType<typeof readWeaponEvidence>>;

function assessmentView(config: Config, build: string, result?: Assessment, verified?: VerifiedWeapon) {
  const area = element("div", undefined, "mechanic-links__slot");
  area.dataset.state = result?.status ?? "unknown";
  if (!result) {
    area.append(element("span", t("暂不确定能否更换战技。", "Replacement is unknown."), "muted"));
    return area;
  }
  const fixed = result.status === "fixed";
  area.append(element("strong", fixed ? t("固定战技", "Fixed skill") : t("可替换", "Replaceable")),
    element("span", t("默认 · ", "Default · ") + result.skill));
  if (!fixed) {
    const row = element("div", undefined, "mechanic-links__ashes");
    if (verified?.ashes?.length) {
      const { ashes, plan } = verified;
      const chosen = ashes.find(item => item.id === plan?.ash);
      const picks = chosen ? [chosen, ...ashes.filter(item => item !== chosen)] : ashes;
      row.append(element("span", "按此质变试装", "muted"));
      for (const item of picks.slice(0, 3)) {
        const next = { ...config, ash: item.id, coating: plan?.coating ?? "" };
        row.append(link(item.title, weaponHref(config, build, next)));
      }
    } else if (!verified?.ashes) {
      row.append(element("span", t("可选战灰，质变另查", "Ashes for this weapon, affinity varies"), "muted"));
      for (const candidate of result.candidates) {
        row.append(link(candidate.name, entryHash(candidate.ash) + "?anchor=section-skill-links"));
      }
    } else {
      row.append(element("span", "此质变下没有可选战灰。", "muted"));
    }
    area.append(row);
  }
  return area;
}

async function readScaling(options: Options, weapon: EntryDetailResponse, config: Config) {
  if (!(await options.matrixAvailable) || options.signal.aborted || options.api.datasetId !== OWNER) return;
  const local = options.api.localReader?.();
  if (!local || local.datasetId !== OWNER || !scalingEvidence(weapon)) return;
  const matrix = await local.weaponMatrix(config.id, weapon.build_id, VERSION, options.signal);
  const row = matrix.rows.find(item => item.affinity === config.affinity && item.upgrade_level === config.level);
  if (row?.applicability !== "recorded" || row.member_id !== config.id) return;
  const stat = defaultStat(weapon);
  if (!stat) return;
  const grades: Grade[] = [];
  for (const key of attributes) {
    const grade = row.scaling_grades[key];
    const value = stat.scaling_coefficients?.[key];
    if (typeof value !== "number" || value <= 0 || value !== row.scaling_coefficients[key]
      || stat.not_applicable_fields?.includes("scaling_coefficients." + key) || !grade || !/^[SABCDE]$/.test(grade)) continue;
    grades.push({ key, grade, value });
  }
  return grades;
}

async function sample(options: Options, id: string, requested?: Config) {
  const { api, detail, signal } = options;
  const query = new URLSearchParams({ include: "weapon,skill", context: "shared" });
  if (requested) {
    query.set("affinity", requested.affinity);
    query.set("upgrade_level", String(requested.level));
  }
  const weapon = await api.entryDetail<EntryDetailResponse>(id, query, signal);
  if (signal.aborted || api.datasetId !== OWNER || !sameEdition(weapon, detail, id)
    || !["available", "partial"].includes(weapon.entry.availability)) return;
  const config = weaponConfig(weapon);
  if (!config || (requested && (config.affinity !== requested.affinity || config.level !== requested.level))) return;
  const card = element("article", undefined, "mechanic-links__example");
  const name = displayEntryNames(weapon.entry.name_zh, weapon.entry.name_en).primary;
  const [slot, extras, grades] = await Promise.all([
    assessSlot(options, weapon).catch(() => undefined),
    readWeaponEvidence(options, weapon, requested).catch(() => undefined),
    readScaling(options, weapon, config).catch(() => undefined),
  ]);
  if (signal.aborted || api.datasetId !== OWNER) return;
  const title = link(name, weaponHref(config, detail.build_id, extras?.plan));
  const selected = requested && (options.query?.has("from_ash") || options.query?.has("from_coating"));
  const setup = selected ? extras?.setup ?? "仅带回质变和强化等级" : undefined;
  if (requested) card.append(element("span", t("正在阅读", "From your entry"), "muted"));
  card.append(title, element("span", [configLabel(config), setup].filter(Boolean).join(" · "), "muted"));
  if (grades?.length) {
    card.append(element("span", grades.map(item => fieldName(item.key) + " " + item.grade).join(" · "), "mechanic-links__grades"));
  }
  card.append(assessmentView(config, detail.build_id, slot, extras));
  return { card, config, strongest: grades?.reduce<Grade | undefined>((best, item) =>
    !best || item.value > best.value ? item : best, undefined) };
}

async function mountExamples(host: HTMLElement, options: Options, grades: string[]) {
  const origin = fromArticle(options.query, "from_weapon", options.detail.build_id);
  const ids = origin ? [...new Set([origin.id, ...EXAMPLES])] : EXAMPLES;
  const examples = await Promise.all(ids.map(id => sample(options, id, origin?.id === id ? origin : undefined)
    .catch(() => undefined)));
  if (options.signal.aborted || options.api.datasetId !== OWNER) return;
  const group = element("div", undefined, "mechanic-links__examples");
  for (const item of examples) if (item) group.append(item.card);
  if (group.childElementCount) {
    const area = element("section", undefined, "mechanic-links");
    area.append(element("h3", t("武器实例", "Weapon examples")), group);
    const rules = host.querySelector(".mechanic-rule-list");
    if (rules) rules.after(area);
    else host.append(area);
  }
  if (grades.length === 6 && new Set(grades).size === 6) {
    const active = origin ? examples[0] : undefined;
    const bar = gradeSearch(grades, active?.config, active?.strongest);
    const table = host.querySelector(".mechanic-threshold-table")?.parentElement;
    if (table && table !== host) {
      if (examples.some(item => item?.strongest)) {
        table.before(element("p", "工坊显示的补正系数乘以 100 后，对照下表看等级。", "muted"));
      }
      table.after(bar);
    } else host.append(bar);
  }
}

export function mountMechanicLinks(root: HTMLElement, options: Options) {
  const { api, detail, signal } = options;
  const id = detail.entry.entity_id;
  if (api.datasetId !== OWNER || signal.aborted || !sameEdition(detail, detail, id)) return;
  if (id !== RULE) return mountConnections(root, options, {
    id: RULE, weapon: true, match: scalingEvidence,
    verify: rule => readGrades(rule)?.join("") === "SABCDE",
  });
  const host = root.querySelector<HTMLElement>('[data-section-kind="mechanic"]');
  if (!host) return;
  const grades = readGrades(detail);
  if (grades) void options.linksAvailable?.then(enabled => {
    if (enabled && !signal.aborted && api.datasetId === OWNER) return mountExamples(host, options, grades);
  }).catch(() => undefined);
}
