import type { DetailStat, EntryDetailResponse, WeaponDetailData } from "../api/types";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash } from "../router";
import { element } from "./matrix-table";
import { configLabel, currentConfig, type Config } from "./mechanic-configuration";
import { sameEdition, type MechanicOptions } from "./mechanic-connections";
import { hasItemDescription } from "./registry";
import { weaponAction } from "./weapon-effects-actions";
import { weaponMotion } from "./weapon-effects-motions";
import "./weapon-effects.css";

const combat = "er:mechanic:vanilla-two-hand-and-combat";
const goods = ["er:goods:1400", "er:goods:4460", "er:goods:6960"];
const scope: Record<string, [string, string]> = {
  "er:accessory:8110": ["强化投掷武器的攻击。", "Boosts attacks made by throwing the weapon."],
  "er:accessory:2200": ["强化防御反击。", "Boosts guard counters."],
  "er:accessory:2180": ["强化跳跃攻击。", "Boosts jumping attacks."],
  "er:accessory:2130": ["强化蓄力攻击。", "Boosts charged attacks."],
  "er:accessory:8140": ["强化冲刺攻击。", "Boosts running attacks."],
  "er:accessory:8040": ["强化双手共持时的武器攻击。", "Boosts weapon attacks while two-handing."],
};

interface Reference {
  id: string;
  name: string;
  name_en: string | null;
}

interface Conditions {
  member_id: string;
  source_revision: string;
  can_enchant: boolean;
  paired: boolean;
  two_hand: boolean;
  sorcery: boolean;
  incantation: boolean;
  same_motion: boolean;
  skill_id: string | null;
  links: Reference[];
}

type Options = MechanicOptions & { matrixAvailable?: Promise<boolean> };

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
  if (config && stat?.projection_version === "p10-equipment-v1" && ctx?.context === "shared"
    && ctx.game_version === stat.game_version && ctx.affinity === config.affinity && ctx.upgrade_level === config.level) {
    return { config, stat };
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
    || !Array.isArray(row.links) || row.links.length > 5) return;
  const seen = new Set<string>();
  let accessory = false;
  for (const ref of row.links) {
    if (!ref || typeof ref.id !== "string" || seen.has(ref.id)
      || typeof ref.name !== "string" || !ref.name.trim() || (ref.name_en !== null && typeof ref.name_en !== "string")) return;
    if (ref.id === combat) {
      if (!row.two_hand) return;
    } else if (goods.includes(ref.id)) {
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

function addActions(list: HTMLElement, detail: EntryDetailResponse, config: Config, row: Conditions) {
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
  if (skill) {
    const href = skill.href.startsWith(entryHash(config.id) + "?") ? skill.href + "&" + args : skill.href;
    line(list, t("默认战技", "Default skill"), jump(skill.label, href), " · ", skill.text);
  }
}

function addEffects(list: HTMLElement, row: Conditions) {
  const label = t("普通附魔", "Enchantment");
  if (row.can_enchant) {
    const body: (string | Node)[] = [element("strong", t("可附魔", "Enchantable")), t("。", ".")];
    const grease = row.links.find(ref => ref.id === "er:goods:1400");
    if (grease) body.push(t("涂抹", " Apply "), reference(grease), t("可附加火属性攻击力。", " for fire damage."));
    const spells = row.links.filter(ref => ref.id === "er:goods:4460" || ref.id === "er:goods:6960");
    if (spells.length) {
      body.push(t("右手持武器时，可选择", " For a right-hand weapon, use "));
      spells.forEach((ref, i) => {
        if (i) body.push(t("或", " or "));
        body.push(reference(ref));
      });
      body.push(t("，需满足施法条件。", " if you meet the casting requirements."));
    }
    line(list, label, ...body);
  } else {
    line(list, label, element("strong", t("不可附魔", "Cannot be enchanted")),
      t("。此限制仅适用于油脂、法术等外加的武器附魔。",
        ". This limit applies to external coatings and weapon enchantment spells."));
  }
  const accessory = row.links.find(ref => Object.hasOwn(scope, ref.id));
  if (accessory) {
    line(list, t("加成条件", "Attack bonus"), reference(accessory), " · ", t(...scope[accessory.id]!),
      t("战技和衍生伤害是否受加成尚未确认。", " Bonuses to skills and secondary hits are unconfirmed."));
  }
}

function draw(area: HTMLElement, detail: EntryDetailResponse, config: Config, row?: Conditions) {
  const head = element("div", undefined, "weapon-effects__head");
  const title = t("动作与效果", "Moves & effects");
  head.append(element("h3", title), element("span", configLabel(config)));
  area.setAttribute("aria-label", title + " · " + configLabel(config));
  area.dataset.enchant = !row ? "unknown" : row.can_enchant ? "allowed" : "blocked";
  area.replaceChildren(head);
  if (!row) {
    area.append(element("p", t("当前配置的动作与附魔条件尚未核实。", "Moves and enchantment conditions are unverified for this configuration.")));
    return;
  }
  const list = element("dl");
  addActions(list, detail, config, row);
  addEffects(list, row);
  const note = element("p", t("原版 1.17.1 · 武器参数", "Base game 1.17.1 · Weapon parameters"));
  if (config.affinity !== "standard") {
    note.append(t("。哪些战灰能赋予此质变仍需核对。", ". Whether a given Ash allows this affinity is unverified."));
  }
  const rule = row.links.find(ref => ref.id === combat);
  if (rule) note.append(" ", reference(rule));
  area.append(list, note);
}

export function mountWeaponEffects(root: HTMLElement, options: Options) {
  const { api, detail, signal } = options;
  const host = root.querySelector<HTMLElement>('[data-section-kind="weapon"]');
  const live = () => !signal.aborted && api.datasetId === "eldenring";
  if (!host || !live() || !api.weaponEffects || !options.matrixAvailable || !selected(detail, detail)) return;
  const area = element("section", undefined, "weapon-effects");
  const allowed = Promise.all([options.matrixAvailable, options.linksAvailable])
    .then(([matrix, links]) => matrix && links).catch(() => false);
  let pending: AbortController | undefined;
  signal.addEventListener("abort", () => { pending?.abort(); area.remove(); }, { once: true });

  const update = async (next: EntryDetailResponse) => {
    pending?.abort();
    area.remove();
    const selection = selected(next, detail);
    if (!live() || !selection) return;
    const { config, stat } = selection;
    const request = pending = new AbortController();
    const active = () => live() && !request.signal.aborted;
    if (!await allowed || !active()) return;
    const raw = await api.weaponEffects(config.id, config.affinity, config.level, request.signal).catch(() => undefined);
    if (!active()) return;
    draw(area, detail, config, conditions(raw, detail.build_id, config, stat));
    const stats = host.querySelector(":scope > .mechanic-list");
    if (stats) stats.after(area);
    else host.append(area);
  };
  void update(detail);
  return { update };
}
