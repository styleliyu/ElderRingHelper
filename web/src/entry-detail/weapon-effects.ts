import type { DetailStat, EntryDetailResponse, SkillData, WeaponDetailData } from "../api/types";
import type { ApiClient } from "../api/client";
import { button } from "../dom";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash } from "../router";
import { element } from "./matrix-table";
import { configLabel, currentConfig, ruleQuery, sharedEquipmentContext, type Config } from "./mechanic-configuration";
import { castingAttributes, castingEstimate, castingPanel, type CastingConditions } from "./workshop-casting";
import { workshopCatalyst } from "./workshop-catalyst";
import { sameEdition, type MechanicOptions } from "./mechanic-connections";
import { hasItemDescription, renderMechanicBody } from "./registry";
import type { PanelHistory } from "../entry-reading";
import { enchantmentGroup, enchantmentCount } from "../api/enchantment-medium";
import { coatingPicker, projectCoating, spellCost, type EffectLink as Reference } from "./weapon-coating";
import { weaponAction } from "./weapon-effects-actions";
import { weaponMotion } from "./weapon-effects-motions";
import { compatibleSkills } from "./skill-targets";
import { workshopPicker } from "./workshop-picker";
import { mountVanillaPlanner } from "./vanilla-planner";
import { attackAttributes, attackEstimate, strengthLimit, type AttackScaling } from "./workshop-attack";
import { estimateStatus, type StatusScaling } from "./workshop-status";
import type { InvestmentSource } from "./workshop-investment";
import type { WorkshopSelection } from "./workshop-affinities";
import type { PlayerStats } from "../player-stats";
import { planQuery, requestedPlan, type WorkshopPlan } from "./workshop-plans";
import "./weapon-effects.css";

const combat = "er:mechanic:vanilla-two-hand-and-combat";
const scope: Record<string, [string, string]> = {
  "er:accessory:8110": ["强化投掷武器的攻击。", "Boosts attacks made by throwing the weapon."],
  "er:accessory:2200": ["强化防御反击。", "Boosts guard counters."],
  "er:accessory:2180": ["强化跳跃攻击。", "Boosts jumping attacks."],
  "er:accessory:2130": ["强化蓄力攻击。", "Boosts charged attacks."],
  "er:accessory:8140": ["强化冲刺攻击。", "Boosts running attacks."],
  "er:accessory:8040": ["强化双手共持时的武器攻击。", "Boosts weapon attacks while two-handing."],
};

interface Conditions extends CastingConditions {
  member_id: string;
  source_revision: string;
  can_enchant: boolean;
  paired: boolean;
  two_hand: boolean;
  sorcery: boolean;
  incantation: boolean;
  same_motion: boolean;
  skill_id: string | null;
  ashes?: { id: string; skill_id: string }[] | null;
  links: Reference[];
  attack_scaling?: AttackScaling | null;
  two_hand_eligible?: boolean;
  status_scaling?: StatusScaling | null;
}

type Options = MechanicOptions & {
  matrixAvailable?: Promise<boolean>;
  views?: PanelHistory;
  onPlan?: (plan?: WorkshopPlan) => void;
  preview?: (stats: DetailStat[]) => void;
  gains?: (values?: PlayerStats, nextIncrease?: PlayerStats, investment?: InvestmentSource, casting?: number) => void;
  affinities?: (state?: WorkshopSelection) => void;
  bossLinks?: (state?: Pick<WorkshopSelection, "config" | "stat" | "revision">, plan?: WorkshopPlan) => void;
  requirements?: (participating?: (keyof PlayerStats)[], spell?: PlayerStats, grip?: boolean, limit?: number) => void;
};

function selected(detail: EntryDetailResponse, owner: EntryDetailResponse) {
  const id = owner.entry.entity_id;
  if (!sameEdition(detail, owner, id) || !detail.data_version || detail.mod_item
    || detail.entry.entity_type !== "weapon" || detail.entry.detail_kind !== "weapon"
    || !["available", "partial"].includes(detail.entry.availability)) return;
  const sections = detail.sections.filter(item => item.kind === "weapon");
  const section = sections[0];
  const data = section?.data as WeaponDetailData | undefined;
  if (sections.length !== 1 || !section || !["available", "partial"].includes(section.availability)
    || data?.detail_kind !== "weapon" || data.equipment_type !== "weapon" || data.stats?.length !== 1) return;
  const stat = data.stats[0];
  const config = currentConfig(id, stat);
  const ctx = section.context;
  if (config && stat?.projection_version === "p10-equipment-v1" && ctx && sharedEquipmentContext(ctx.context, data.available_contexts)
    && ctx.game_version === stat.game_version && ctx.affinity === config.affinity && ctx.upgrade_level === config.level) {
    return { config, stat, section };
  }
}

function conditions(raw: unknown, build: string, config: Config, stat: DetailStat): Conditions | undefined {
  const data = raw as Record<string, unknown> | null;
  if (data?.dataset_id !== "eldenring" || data.build_id !== build || data.entity_id !== config.id
    || data.context !== "shared" || data.affinity !== config.affinity || data.upgrade_level !== config.level
    || data.availability !== "available" || data.game_version !== stat.game_version) return;
  const row = data.conditions as Conditions | null;
  if (!row || row.member_id !== config.id || !/^sha256:[a-f0-9]{64}$/.test(row.source_revision)
    || !stat.source_refs?.some(ref => ref.source_id === "local_regulation" && (ref.kind == null || ref.kind === "fact")
      && ref.game_version === stat.game_version && ref.revision === row.source_revision)
    || ![row.can_enchant, row.paired, row.two_hand, row.sorcery, row.incantation, row.same_motion]
      .every(value => typeof value === "boolean")
    || (row.skill_id !== null && (typeof row.skill_id !== "string" || !/^er:skill:\d{1,10}$/.test(row.skill_id)))
    || !Array.isArray(row.links) || row.links.length > enchantmentCount + 2) return;
  const seen = new Set<string>();
  let accessory = false;
  for (const ref of row.links) {
    if (!ref || typeof ref.id !== "string" || seen.has(ref.id)
      || typeof ref.name !== "string" || !ref.name.trim() || (ref.name_en !== null && typeof ref.name_en !== "string")) return;
    if (ref.id === combat) {
      if (!row.two_hand) return;
    } else if (enchantmentGroup(ref.id)) {
      if (!row.can_enchant) return;
    } else {
      if (accessory || !row.same_motion || !Object.hasOwn(scope, ref.id)
        || (ref.id === "er:accessory:8040" && (!row.two_hand || row.paired))) return;
      accessory = true;
    }
    seen.add(ref.id);
  }
  return row;
}

export { selected as selectedWeapon, conditions as weaponConditions };

export function supportsTwoHanded(row: Conditions): boolean {
  return row.two_hand_eligible === true && row.two_hand && !row.paired
    && !row.sorcery && !row.incantation && row.links.some(link => link.id === combat);
}

interface ConditionsResult {
  row?: Conditions;
  failed?: boolean;
}

async function readConditions(api: ApiClient, build: string, config: Config, stat: DetailStat,
  signal: AbortSignal): Promise<ConditionsResult> {
  if (signal.aborted || api.datasetId !== "eldenring" || !api.weaponEffects) return {};
  try {
    const raw = await api.weaponEffects(config.id, config.affinity, config.level, signal);
    if (!signal.aborted && api.datasetId === "eldenring") return { row: conditions(raw, build, config, stat) };
    return {};
  } catch {
    return { failed: true };
  }
}

export async function readWorkshopConditions(api: ApiClient, detail: EntryDetailResponse, signal: AbortSignal) {
  const selection = selected(detail, detail);
  if (!selection || ("dataset_id" in detail && detail.dataset_id !== "eldenring")) return;
  const { config, stat } = selection;
  const { row } = await readConditions(api, detail.build_id, config, stat, signal);
  if (row) return { stat, row };
}

export async function readWorkshopScaling(api: ApiClient, detail: EntryDetailResponse, signal: AbortSignal) {
  const result = await readWorkshopConditions(api, detail, signal);
  if (result?.row.attack_scaling) return { ...result, scaling: result.row.attack_scaling };
}

export function ashChoices(detail: EntryDetailResponse, row: Conditions) {
  const { ashes, skill_id } = row;
  if (!skill_id || detail.profile !== "local-full" || !Array.isArray(ashes) || ashes.length > 116
    || !ashes.every(ash => ash && typeof ash.id === "string" && /^er:gem:[1-9]\d{0,9}$/.test(ash.id)
      && typeof ash.skill_id === "string" && /^er:skill:[1-9]\d{0,9}$/.test(ash.skill_id))) return;
  const ids = ashes.map(ash => ash.skill_id);
  if (new Set(ids).size !== ids.length || new Set(ashes.map(ash => ash.id)).size !== ids.length) return;
  const skills = compatibleSkills(detail, ids, skill_id);
  if (!skills) return;
  const data = detail.sections.find(s => s.kind === "skill")!.data as SkillData;
  const active = data.active_slot!.active_skill!;
  if ([active.name_zh, active.name_en].some(name => name != null && typeof name !== "string")) return;
  const name = displayEntryNames(active.name_zh, active.name_en).primary;
  const choices = skills.map((skill, index) => {
    const text = isEn() ? skill.description_en : skill.description;
    return { id: ashes[index]!.id, skill: skill.entity_id, title: displayEntryNames(skill.name_zh, skill.name_en).primary,
      note: typeof text === "string" ? text.replace(/^战技[：:].*\n/, "").trim() : "" };
  });
  return { name, choices };
}

function jump(title: string, href: string) {
  const link = element("a", title, "text-link");
  link.href = href;
  return link;
}

function reference(ref: Reference) {
  const anchor = ref.id === combat ? "section-mechanic" : "section-overview";
  return jump(displayEntryNames(ref.name, ref.name_en).primary, entryHash(ref.id) + "?anchor=" + anchor);
}

function line(list: HTMLElement, name: string, ...body: (string | Node)[]) {
  const row = element("div");
  const description = element("dd");
  description.append(...body);
  row.append(element("dt", name), description);
  list.append(row);
}

function reviewedDescription(detail: EntryDetailResponse) {
  const [overview, duplicate] = detail.sections.filter(item => item.kind === "overview");
  const language = isEn() ? "local_game_en_text" : "local_game_zh_text";
  return !duplicate && overview?.context?.context === "shared"
    && overview.context.game_version === "exe 2.7.1.0; Steam build 25080141"
    && [language, "local_regulation"].every(id => overview.source_refs?.some(ref =>
      ref.source_id === id && ref.kind === "fact" && ref.game_version === overview.context.game_version
      && /^sha256:[a-f0-9]{64}$/.test(ref.revision ?? "")))
    && hasItemDescription(overview, detail.entry, detail.sections);
}

function addActions(list: HTMLElement, detail: EntryDetailResponse, config: Config, row: Conditions,
  selectedAsh?: { skill: string; title: string }) {
  const args = new URLSearchParams({ context: "shared", affinity: config.affinity, upgrade: String(config.level) });
  const mentionsGrip = ["er:weapon:7520000", "er:weapon:67520000"].includes(row.member_id);
  const mentionsCasting = row.member_id === "er:weapon:2530000";
  const motion = row.same_motion && (!mentionsGrip || (row.paired && row.two_hand))
    && (!mentionsCasting || row.sorcery) && reviewedDescription(detail) ? weaponMotion(row.member_id) : undefined;
  if (motion) {
    const href = entryHash(config.id) + "?anchor=section-overview&" + args;
    line(list, t("武器动作", "Weapon attack"), motion.text, " ", jump(t("武器说明", "Description"), href));
    if (motion.restriction) line(list, t("战灰限制", "Ash restriction"), motion.restriction);
  }
  if (!row.two_hand) {
    line(list, t("持握限制", "Grip restriction"), t("不能双手共持这把武器。", "This weapon cannot be two-handed."));
  } else if (row.paired && !(motion && mentionsGrip)) {
    line(list, t("成对武器", "Paired weapon"), t("双手共持时改用成对动作。", "Two-hand it to use the paired moveset."));
  }
  if ((row.sorcery || row.incantation) && !(motion && mentionsCasting)) {
    const text = row.sorcery && row.incantation
      ? t("可以施放魔法和祷告。", "Casts both sorceries and incantations.")
      : row.sorcery ? t("可以施放魔法。", "Casts sorceries.") : t("可以施放祷告。", "Casts incantations.");
    line(list, t("施法触媒", "Casting"), text);
  }
  const skill = row.skill_id && weaponAction(detail, row.skill_id, row.member_id);
  if (selectedAsh) {
    line(list, "试配战技", jump(selectedAsh.title, entryHash(selectedAsh.skill)));
  } else if (skill) {
    const href = skill.href.startsWith(entryHash(config.id) + "?") ? skill.href + "&" + args : skill.href;
    line(list, t("默认战技", "Default skill"), jump(skill.label, href), " · ", skill.text);
  }
}

function actions(detail: EntryDetailResponse, config: Config, row: Conditions,
  selectedAsh?: { skill: string; title: string }) {
  const list = element("dl", undefined, "weapon-actions");
  addActions(list, detail, config, row, selectedAsh);
  const accessory = row.links.find(ref => Object.hasOwn(scope, ref.id));
  if (accessory) {
    line(list, t("加成条件", "Attack bonus"), reference(accessory), " · ", t(...scope[accessory.id]!),
      t("战技和衍生伤害是否受加成尚未确认。", " Bonuses to skills and secondary hits are unconfirmed."));
  }
  const rule = row.links.find(ref => ref.id === combat);
  if (rule) {
    const link = reference(rule);
    link.dataset.gripRule = "";
    line(list, t("持握", "Grip"), link);
  }
  return list;
}

export function mountWeaponEffects(root: HTMLElement, options: Options) {
  const { api, detail, signal, views } = options;
  const host = root.querySelector<HTMLElement>('[data-section-kind="weapon"]');
  const live = () => !signal.aborted && api.datasetId === "eldenring";
  const start = selected(detail, detail);
  if (!host || !live() || !api.weaponEffects || !options.matrixAvailable || !start) return;
  const plan = requestedPlan(options.query, detail.build_id, start.config);
  let ready: Config | undefined;
  const read = (): WorkshopPlan | undefined => ready && live() ? { ...ready, ash, coating: medium } : undefined;
  const area = element("div", undefined, "weapon-effects stat-toolbar__field");
  const allowed = Promise.all([options.matrixAvailable, options.linksAvailable])
    .then(([matrix, links]) => matrix && links).catch(() => false);
  let pending: AbortController | undefined;
  let info: HTMLElement | undefined;
  let casting: HTMLElement | undefined;
  const notice = element("div", undefined, "weapon-effects-notice");
  notice.setAttribute("role", "status");
  let latest = detail;
  let latestResult: ConditionsResult | undefined;
  let resetPreview: (() => void) | undefined;
  let points: PlayerStats | null = null;
  let useBothHands = false;
  const catalysts = new Map<string, { id: string; level: number }>();
  let refresh: (() => void) | undefined;
  let medium = views?.read("coating") ?? plan?.coating ?? "";
  let ash = views?.read("ash") ?? plan?.ash ?? "";
  const removeItems = (removeAsh: boolean, removeMedium: boolean) => {
    if (removeAsh) {
      ash = "";
      views?.write("ash", "");
    }
    if (removeMedium) {
      medium = "";
      views?.write("coating", "");
    }
  };
  const clearSummary = () => {
    for (const text of host.querySelectorAll(".workshop-ash, .workshop-coating")) text.textContent = "";
  };
  const clear = (hold = false) => {
    const keep = hold && area.closest(".weapon-workshop");
    if (keep && !area.inert) {
      area.style.minBlockSize = area.getBoundingClientRect().height + "px";
      area.inert = true;
      area.setAttribute("aria-busy", "true");
      area.dataset.enchant = "pending";
      for (const picker of area.querySelectorAll("details")) picker.open = false;
    }
    ready = undefined;
    refresh = undefined;
    pending?.abort();
    if (live()) {
      if (!keep) resetPreview?.();
      if (pending) options.onPlan?.();
    }
    if (!keep) resetPreview = undefined;
    options.gains?.();
    options.affinities?.();
    options.bossLinks?.();
    options.requirements?.();
    if (!keep) area.remove();
    notice.remove();
    notice.replaceChildren();
    if (keep && info?.isConnected) {
      info.style.minBlockSize = info.getBoundingClientRect().height + "px";
      info.inert = true;
    } else info?.remove();
    casting?.remove();
    casting = undefined;
    if (!keep) clearSummary();
  };
  signal.addEventListener("abort", () => clear(), { once: true });

  const verify = async (next: EntryDetailResponse, restore?: WorkshopPlan, cached?: ConditionsResult) => {
    const selection = selected(next, detail);
    clear(!!selection && live());
    if (next !== latest) {
      for (const note of area.querySelectorAll(".coating-note, .ash-note")) note.replaceChildren();
      info?.replaceChildren();
    }
    resetPreview?.();
    resetPreview = undefined;
    latest = next;
    latestResult = undefined;
    if (!live() || !selection) return;
    const { config, stat, section } = selection;
    const request = pending = new AbortController();
    const active = () => live() && !request.signal.aborted;
    if (restore && restore.id === config.id && restore.level === config.level && restore.affinity === config.affinity) {
      ash = restore.ash;
      medium = restore.coating;
    }
    if (!await allowed || !active()) return;
    // Reading history remembers the requested items. Only read() exposes a verified plan.
    if (ash || views?.read("ash") !== undefined) views?.write("ash", ash);
    if (medium || views?.read("coating") !== undefined) views?.write("coating", medium);
    const result = cached ?? await readConditions(api, detail.build_id, config, stat, request.signal);
    if (!active()) return;
    latestResult = result;
    const { row } = result;
    const participating = attackAttributes(stat, row?.attack_scaling);
    const eligible = row && supportsTwoHanded(row);
    if (eligible === false) useBothHands = false;
    const limit = strengthLimit(stat, row?.attack_scaling, !!eligible);
    const attributes = [...new Set([...(participating ?? []), ...castingAttributes(stat, row)])];
    if (row?.status_scaling && !attributes.includes("arcane")) attributes.push("arcane");
    const workshop = host.querySelector(".weapon-workshop .stat-toolbar");
    const summary = host.querySelector(".workshop-coating");
    const stats = () => host.querySelector(":scope > .mechanic-list");
    info?.remove();
    area.inert = false;
    area.removeAttribute("aria-busy");
    clearSummary();
    area.style.minBlockSize = "";
    area.replaceChildren();
    area.setAttribute("aria-label", configLabel(config));
    area.dataset.enchant = !row ? "unknown" : row.can_enchant ? "allowed" : "blocked";
    if (workshop) workshop.append(area);
    else if (stats()) stats()!.after(area);
    else host.append(area);
    const showActions = (choice?: { skill: string; title: string }) => {
      if (!row) return;
      info?.remove();
      info = actions(detail, config, row, choice);
      if (info.childElementCount) {
        if (workshop) stats()?.after(info);
        else area.append(info);
      }
    };
    const available = row && workshop && stat.game_version === "1.17.1" ? ashChoices(detail, row) : undefined;
    // A checked empty array excludes all ashes. A missing list or omitted medium can mean missing evidence.
    const removedAsh = !!ash && (typeof ash !== "string" || !/^er:gem:[1-9]\d{0,9}$/.test(ash)
      || (Array.isArray(row?.ashes) && row.ashes.length === 0)
      || (!!available && !available.choices.some(choice => choice.id === ash)));
    const removedMedium = !!medium && (!enchantmentGroup(medium) || row?.can_enchant === false);
    removeItems(removedAsh, removedMedium);
    const waitAsh = !!ash && !available;
    const waitMedium = !!medium && !row?.links.some(link => link.id === medium);
    const waiting = waitAsh || waitMedium;
    if (row && workshop && !waiting) ready = config;
    if (removedAsh || removedMedium || !row || waiting) {
      if (workshop) workshop.closest(".weapon-workshop")?.after(notice);
      else area.append(notice);
      if (removedAsh || removedMedium) {
        notice.append(element("span", removedAsh && removedMedium
          ? t("战灰和附魔与当前配置不符，已撤下。", "Removed the incompatible Ash of War and enchantment.")
          : removedAsh ? t("战灰与当前配置不符，已撤下。", "Removed the incompatible Ash of War.")
            : t("附魔与当前配置不符，已撤下。", "Removed the incompatible enchantment.")));
      }
      if (!row || waiting) {
        const reason = result.failed ? t("无法确认这套搭配。", "Could not load compatibility data.")
          : t("当前配置资料不足。", "Incomplete data for this configuration.");
        const held = waitAsh && waitMedium ? t("战灰和附魔", "Ash of War and enchantment")
          : waitAsh ? t("战灰", "Ash of War") : t("附魔", "Enchantment");
        notice.append(element("span", reason + (waiting
          ? t(held + "已保留，待核实后生效。", " " + held + " kept pending verification.") : "")));
        notice.append(button(t("重试", "Retry"), () => {
          if (active()) void verify(next);
        }, "text-link"));
        if (waiting) notice.append(button(t("撤下" + held, "Clear pending items"), () => {
          if (!active()) return;
          removeItems(waitAsh, waitMedium);
          void verify(next, undefined, result);
        }, "text-link"));
      }
    }
    if (available?.choices.length) {
      workshopPicker(area, "ash", t("战灰", "Ash of War"), t("默认 · ", "Default · ") + available.name,
        available.choices, ash, choice => {
          if (!active()) return;
          const next = choice?.id ?? "";
          if (next !== ash) {
            if (!waiting) notice.remove();
            views?.write("ash", next);
          }
          ash = next;
          const title = host.querySelector(".workshop-ash");
          if (title) title.textContent = choice?.title ?? "";
          showActions(choice);
          refresh?.();
        });
    } else {
      showActions();
    }
    let coating: Reference | undefined;
    let catalyst: ReturnType<typeof workshopCatalyst>;
    let catalystNeeds: PlayerStats | undefined;
    let painted = false;
    let sentPlan: WorkshopPlan | undefined;
    refresh = () => {
      if (!active()) return;
      const twoHanded = !!eligible && useBothHands;
      const estimate = attackEstimate(stat, row?.attack_scaling, points, twoHanded);
      const uncoated = estimate ? { ...stat, attack_power: estimate.attack } : stat;
      const spellAttack = catalyst?.update(points, twoHanded);
      const overlay = projectCoating(uncoated, coating, spellAttack);
      const current = overlay?.adjusted ?? uncoated;
      const status = estimateStatus(stat, row?.status_scaling, points, twoHanded);
      const spell = spellCost(coating);
      const needs: PlayerStats | undefined = spell && { ...spell.requirements };
      if (needs && catalystNeeds && !twoHanded) {
        for (const key of Object.keys(catalystNeeds) as (keyof PlayerStats)[]) {
          needs[key] = Math.max(needs[key] ?? 0, catalystNeeds[key] ?? 0);
        }
      }
      options.requirements?.(attributes, needs, eligible, limit);
      const spellPower = castingEstimate(stat, row, points, twoHanded);
      if (spellPower) options.gains?.(spellPower.gains, spellPower.increases, undefined, spellPower.value);
      else options.gains?.(estimate?.nextPoint, estimate?.nextIncrease, estimate && points && row?.attack_scaling
        ? { stat, scaling: row.attack_scaling, estimate, points, coating, twoHanded, spellAttack: overlay && spellAttack } : undefined);
      const plan = read();
      const grip = info?.querySelector<HTMLAnchorElement>("[data-grip-rule]");
      if (grip) grip.href = entryHash(combat) + "?" + ruleQuery(config.id, detail.build_id, config, plan);
      const nextCasting = castingPanel(stat, row, points, twoHanded, casting);
      casting?.remove();
      casting = nextCasting;
      if (casting) (stats() ?? area).before(casting);
      if (plan && (!sentPlan || plan.ash !== sentPlan.ash || plan.coating !== sentPlan.coating)) {
        sentPlan = plan;
        options.onPlan?.(plan);
      }
      options.bossLinks?.(row && !waiting ? { config, stat, revision: row.source_revision } : undefined, plan);
      options.affinities?.(row && !waiting ? {
        config, stat, revision: row.source_revision, points, coating, twoHanded,
        displayed: estimate && (spellAttack ? uncoated : current).attack_power,
        ash: ash ? row.ashes?.find(item => item.id === ash) : undefined,
      } : undefined);
      if (painted || overlay || estimate || status || twoHanded) {
        const body = renderMechanicBody({ ...section, data: { ...section.data, stats: [current] } },
          false, overlay?.field, estimate, { status, twoHanded });
        stats()?.replaceWith(body);
        painted = !!(overlay || estimate || status || twoHanded);
        resetPreview = painted ? () => {
          if (stats() !== body) return;
          body.replaceWith(renderMechanicBody(section, false));
          options.preview?.([stat]);
        } : undefined;
      }
      options.preview?.([current]);
    };
    if (waitMedium || !row?.can_enchant || !row.links.some(ref => enchantmentGroup(ref.id))) {
      area.append(element("span", t("附魔", "Enchantment"), "stat-toolbar__label"),
        element("span", row && !row.can_enchant ? row.sorcery || row.incantation
          ? "无法为这件触媒附魔" : t("不可附魔", "Cannot be enchanted")
          : t("尚未核实", "Unverified"), "muted"));
      refresh();
      return;
    }
    let ingredients: AbortController | undefined;
    request.signal.addEventListener("abort", () => ingredients?.abort(), { once: true });
    coatingPicker(area, row.links, medium, item => {
      if (!active()) return;
      ingredients?.abort();
      catalyst?.panel.remove();
      catalyst = undefined;
      catalystNeeds = undefined;
      const previous = medium;
      medium = item?.id ?? "";
      if (medium !== previous) {
        if (!waiting) notice.remove();
        views?.write("coating", medium);
      }
      if (summary) summary.textContent = item ? displayEntryNames(item.name, item.name_en).primary : "";
      coating = item;
      if (item && spellCost(item) && item.spell_bonus && ready) {
        ingredients = new AbortController();
        catalyst = workshopCatalyst(api, next, stat, item, ingredients.signal, needs => {
          if (!active() || coating !== item) return;
          catalystNeeds = needs;
          refresh?.();
        }, catalysts);
        if (catalyst) area.append(catalyst.panel);
      }
      refresh?.();
      const group = item && enchantmentGroup(item.id);
      if (item && (group === "grease" || group === "drawstring")) {
        ingredients = new AbortController();
        void mountVanillaPlanner(area, api, item.id, detail.build_id, ingredients.signal, "grease").catch(() => undefined);
      }
    });
  };
  const update = (next: EntryDetailResponse, restore?: WorkshopPlan) => verify(next, restore);
  const suspend = () => {
    clear(true);
    const pause = pending = new AbortController();
    return () => {
      if (!pause.signal.aborted && live()) void verify(latest, undefined, latestResult);
    };
  };
  void update(detail);
  return { update, read, suspend, setPlayer(values: PlayerStats | null, twoHanded = false) {
    points = values;
    useBothHands = twoHanded;
    refresh?.();
  }, share() {
    const selection = read();
    if (selection && (selection.ash || selection.coating)) return planQuery(selection, detail.build_id);
  } };
}
