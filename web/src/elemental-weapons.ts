import { permanentError, type ApiClient } from "./api/client";
import { attributes, type Attribute } from "./api/weapon-matrix";
import { readPlayerStats } from "./player-stats";
import { fields, text } from "./api/wiki-validation";
import { button, element, statusElement, textLink } from "./dom";
import { describeRequirement, meetsRequirements, type ElementalRequirement } from "./elemental-requirements";
import { planQuery } from "./entry-detail/workshop-plans";
import { AFFINITIES, AFFINITY_LABELS_ZH, MECHANIC_LABELS_ZH, WEAPON_TYPE_LABELS_ZH } from "./i18n";
import { datasetHref, entryHash } from "./router";
import { onSearchInput } from "./search/interaction";
import { floorDisplayedStat } from "./stat-display";
import "./elemental-weapons.css";

const elements = ["magic", "fire", "lightning", "holy"];
const pageSize = 6;
type Level = number | "max";
const levelLabel = (level: Level) => level === "max" ? "满强化" : "+" + level;

export interface ElementalWeaponsOptions {
  api: Pick<ApiClient, "datasetId" | "elementalWeapons">;
  build: string;
  version: string | null | undefined;
  signal: AbortSignal;
  field: string;
  standardOnly?: boolean;
  level?: Level;
  affinity?: string;
  search?: { rules: ElementalRequirement[]; fixedLevel: boolean; weaponType?: number; manualTypes: number[] };
}

interface Weapon {
  id: string;
  name: string;
  level: number;
  attacks: Map<string, AttackRow>;
}

interface AttackRow {
  attack: number;
  needs: Record<Attribute, number> | null;
  weight: number | null;
  weaponType: number | null;
}

function requirements(value: unknown): value is Record<Attribute, number> {
  return fields(value, attributes) && attributes.every(key => {
    const n = value[key];
    return typeof n === "number" && Number.isSafeInteger(n) && n >= 0 && n <= 99;
  });
}

function readWeapons(raw: unknown, build: string, field: string, level: Level, requireTraits: boolean) {
  if (!fields(raw, ["dataset_id", "build_id", "game_version", "field", "level", "items"])
    || raw.dataset_id !== "eldenring" || raw.build_id !== build || raw.game_version !== "1.17.1"
    || raw.field !== field || raw.level !== level || !Array.isArray(raw.items)) return;
  const weapons = new Map<string, Weapon>();
  const names = new Map<string, Weapon[]>();
  const basic = ["entity_id", "name_zh", "affinity", "upgrade_level", "attack", "requirements"];
  // Accept an older response only as a whole, and only when neither new field is needed.
  const legacy = !requireTraits && fields(raw.items[0], basic);
  const keys = legacy ? basic : [...basic, "weight", "weapon_type"];
  for (const item of raw.items) {
    if (!fields(item, keys)) return;
    const { entity_id: id, name_zh: name, affinity, upgrade_level: tier, attack, requirements: needs } = item;
    const weight = legacy ? null : item.weight;
    const weaponType = legacy ? null : item.weapon_type;
    if (typeof tier !== "number" || !Number.isSafeInteger(tier)
      || (level === "max" ? tier !== 10 && tier !== 25 : tier !== level)
      || (weight !== null && (typeof weight !== "number" || !Number.isFinite(weight) || weight < 0))
      || (weaponType !== null && (typeof weaponType !== "number" || !Number.isSafeInteger(weaponType) || weaponType < 1))
      || (needs !== null && !requirements(needs))) return;
    if (typeof id !== "string" || !/^er:weapon:[1-9]\d{0,9}$/.test(id) || !text(name)
      || typeof affinity !== "string" || !Object.hasOwn(AFFINITY_LABELS_ZH, affinity)
      || typeof attack !== "number" || !Number.isFinite(attack) || attack <= 0) return;
    let weapon = weapons.get(id);
    if (!weapon) {
      weapon = { id, name, level: tier, attacks: new Map() };
      weapons.set(id, weapon);
      const group = names.get(name) ?? [];
      group.push(weapon);
      names.set(name, group);
    }
    if (weapon.name !== name || weapon.level !== tier || weapon.attacks.has(affinity)) return;
    weapon.attacks.set(affinity, { attack, needs, weight, weaponType });
  }
  for (const group of names.values()) {
    if (group.length > 1) group.forEach((weapon, index) => { weapon.name += " · 词条 " + (index + 1); });
  }
  return [...weapons.values()];
}

function workshopLink(weapon: Weapon, affinity: string, field: string, build: string) {
  const query = planQuery({ id: weapon.id, affinity, level: weapon.level, ash: "", coating: "" }, build);
  query.set("context", "shared");
  query.set("anchor", "section-weapon");
  const href = datasetHref("eldenring", entryHash(weapon.id) + "?" + query);
  const { attack } = weapon.attacks.get(affinity)!;
  const title = AFFINITY_LABELS_ZH[affinity];
  const displayed = floorDisplayedStat(attack) || "<1";
  const link = textLink(href, title + " " + displayed);
  link.setAttribute("aria-label", [weapon.name, title + " +" + weapon.level, MECHANIC_LABELS_ZH[field] + "攻击力 " + displayed, "打开工坊"].join(" · "));
  return link;
}

const nameKey = (value: string) => value.normalize("NFKC").replace(/\s+/gu, "").toLowerCase();
const linkId = (weapon: Weapon, affinity: string) =>
  ["elemental", weapon.id.replace("er:weapon:", ""), weapon.level, affinity].join("-");

function requirementLabel(row: AttackRow, rules: ElementalRequirement[]) {
  const needs = row.needs!;
  const values = attributes.filter(key => needs[key] > 0 || rules.some(rule => rule.field === key))
    .map(key => MECHANIC_LABELS_ZH[key] + " " + needs[key]);
  return [
    row.weaponType === null ? "" : WEAPON_TYPE_LABELS_ZH[row.weaponType],
    row.weight === null ? "" : "重量 " + row.weight,
    values.length ? "需求 " + values.join("、") : "无属性需求",
  ].filter(Boolean).join(" · ");
}

export function elementalWeaponsPanel({
  api, build, version, signal, field, standardOnly, level = 0, affinity, search,
}: ElementalWeaponsOptions) {
  if (signal.aborted || api.datasetId !== "eldenring" || typeof api.elementalWeapons !== "function"
    || version !== "1.17.1" || !build || !/^[A-Za-z0-9._-]{1,96}$/.test(build)
    || !elements.includes(field)
    || (level !== "max" && (!Number.isInteger(level) || level < 0 || level > 25))
    || (affinity !== undefined && (!Object.hasOwn(AFFINITY_LABELS_ZH, affinity) || (standardOnly && affinity !== "standard")))) return;
  const disclosure = search ? undefined : element("details", "elemental-weapons");
  const panel = disclosure ?? element("section", "elemental-weapons elemental-weapons--results");
  const summary = search ? element("h2") : element("summary");
  const kind = search?.weaponType === undefined ? "武器" : WEAPON_TYPE_LABELS_ZH[search.weaponType];
  const requireTraits = !!search && (search.weaponType !== undefined || search.manualTypes.length > 0
    || search.rules.some(rule => rule.field === "weight"));
  if (search) {
    const header = element("div", "results-header");
    summary.tabIndex = -1;
    header.append(summary);
    panel.append(header);
    const bounds = search.rules.map(describeRequirement);
    if (search.manualTypes.length) {
      bounds.unshift("已选类型 " + search.manualTypes.map(id => WEAPON_TYPE_LABELS_ZH[id]).join("、"));
    }
    if (bounds.length) panel.append(element("p", "elemental-weapons__bounds", bounds.join(" · ")));
  } else panel.append(summary);
  const filters = element("div", "elemental-weapons__filters");
  const name = element("input");
  name.type = "search";
  name.placeholder = "筛选武器名称";
  name.setAttribute("aria-label", name.placeholder);
  const scope = element("select");
  scope.setAttribute("aria-label", "筛选普通或质变档位");
  scope.append(new Option("全部档位", ""), new Option("仅普通", "standard"), new Option("仅质变", "infused"));
  for (const [id, zh] of AFFINITIES) if (id !== "standard") scope.append(new Option(zh, id));
  const fixedScope = standardOnly ? "standard" : search && affinity;
  scope.value = fixedScope ?? affinity ?? "";
  scope.hidden = !!fixedScope;
  const tier = element("select");
  tier.setAttribute("aria-label", "选择强化等级");
  tier.append(new Option("未强化 +0", "0"), new Option("满强化", "max"));
  for (let i = 1; i <= 25; i++) tier.append(new Option("+" + i, String(i)));
  tier.value = String(level);
  tier.hidden = !!search?.fixedLevel;
  const filter = element("label", "elemental-weapons__fit");
  const fit = element("input");
  fit.type = "checkbox";
  filter.append(fit, "仅看属性达标");
  filter.hidden = true;
  filters.append(name, scope, tier, filter);
  const guide = element("p", "elemental-weapons__note", "按基础" + MECHANIC_LABELS_ZH[field] + "攻击力从高到低");
  const list = element("ul", "elemental-weapons__list");
  const pages = element("div", "elemental-weapons__pages");
  const status = statusElement("span");
  const previous = button("上一页", () => changePage(page - 1), "text-link");
  const next = button("下一页", () => changePage(page + 1), "text-link");
  const retry = button("重新读取", () => {
    summary.focus({ preventScroll: true });
    void load();
  }, "text-link");
  pages.append(previous, status, next, retry);
  panel.append(filters, guide, pages, list);

  // The same weapon can be reached from different filters or pages in the same record.
  const origin = disclosure && history.state?.bossPosition;
  let saved = history.state?.elementalPick;
  if (saved?.source !== location.href || saved.build !== build || saved.field !== field
    || (disclosure && origin?.href !== saved.href)) saved = null;
  list.onclick = event => {
    const link = event.target;
    if (!(link instanceof HTMLAnchorElement) || event.defaultPrevented || event.button || event.ctrlKey
      || event.metaKey || event.altKey || event.shiftKey || !live()) return;
    history.replaceState({ ...history.state, elementalPick: {
      source: location.href, build, field, href: link.href, id: link.id,
      name: name.value, scope: scope.value, tier: tier.value, fit: fit.checked,
    } }, "");
  };

  let pending: AbortController | undefined;
  let tierTimer: number | undefined;
  let weapons: Weapon[] = [];
  let page = 0;
  const selectedLevel = (): Level => search?.fixedLevel ? level : tier.value === "max" ? "max" : Number(tier.value);
  const selectedScope = () => fixedScope ?? scope.value;
  function describe() {
    const label = selectedScope() === "infused" ? "质变" : AFFINITY_LABELS_ZH[selectedScope()] ?? "";
    const type = MECHANIC_LABELS_ZH[field];
    const subject = search ? type + "属性" + kind : "按" + type + "攻击力找武器";
    summary.textContent = subject + " · " + [label, levelLabel(selectedLevel())].filter(Boolean).join(" ");
  }
  const live = () => (!disclosure || disclosure.open) && !signal.aborted && api.datasetId === "eldenring" && panel.isConnected;
  function reset(message = "", failed = false, loading = false) {
    window.clearTimeout(tierTimer);
    panel.style.minHeight = loading ? panel.offsetHeight + "px" : "";
    pending?.abort();
    pending = undefined;
    weapons = [];
    retry.hidden = !failed;
    previous.hidden = next.hidden = list.hidden = true;
    list.setAttribute("aria-busy", String(loading));
    guide.hidden = !loading;
    describe();
    status.textContent = message;
    list.replaceChildren();
  }
  function changePage(index: number) {
    const control = document.activeElement;
    render(index);
    if ((control === previous && previous.disabled) || (control === next && next.disabled)) {
      list.querySelector("a")?.focus({ preventScroll: true });
    }
  }
  function render(index: number, focus?: string | null) {
    if (!live()) return;
    describe();
    if (!weapons.length) return;
    const term = nameKey(name.value);
    const selectedAffinity = selectedScope();
    const points = readPlayerStats();
    const valid = points && attributes.some(attr => (points[attr] ?? 0) > 0);
    filter.hidden = !valid && !fit.checked;
    const matches = weapons.flatMap(weapon => {
      if (!nameKey(weapon.name).includes(term)) return [];
      const slots = AFFINITIES.filter(([id]) => {
        const row = weapon.attacks.get(id);
        if (!row) return false;
        if (search) {
          if (search.weaponType !== undefined && row.weaponType !== search.weaponType) return false;
          if (search.manualTypes.length && (row.weaponType === null || !search.manualTypes.includes(row.weaponType))) return false;
          if (!row.needs || !meetsRequirements(row.needs, row.weight, search.rules)) return false;
        }
        if (fit.checked && (!valid || !row.needs || !attributes.every(attr => {
          const n = points?.[attr];
          return row.needs![attr] === 0 || (n !== undefined && Number.isInteger(n) && n <= 99 && n >= row.needs![attr]);
        }))) return false;
        if (selectedAffinity === "infused") return id !== "standard";
        return !selectedAffinity || id === selectedAffinity;
      });
      if (!slots.length) return [];
      const highest = Math.max(...slots.map(([id]) => weapon.attacks.get(id)!.attack));
      return [{ weapon, slots, highest }];
    }).sort((a, b) => b.highest - a.highest);
    const total = Math.ceil(matches.length / pageSize);
    if (focus) {
      const found = matches.findIndex(({ weapon, slots }) => slots.some(([id]) => linkId(weapon, id) === focus));
      if (found >= 0) index = Math.floor(found / pageSize);
    }
    page = Math.max(0, Math.min(index, total - 1));
    previous.hidden = next.hidden = total < 2;
    previous.disabled = page === 0;
    next.disabled = page + 1 >= total;
    status.textContent = matches.length
      ? matches.length + " 把" + (total > 1 ? " · 第 " + (page + 1) + " / " + total + " 页" : "")
      : fit.checked ? "没有能确认属性达标的武器，请核对点数和筛选条件。"
        : search ? "没有能在同一档位核实全部条件的武器。" : "没有符合筛选条件的武器。";
    list.hidden = !matches.length;
    list.setAttribute("aria-busy", "false");
    list.replaceChildren();
    for (const { weapon, slots } of matches.slice(page * pageSize, (page + 1) * pageSize)) {
      const item = element("li");
      const links = element("div");
      const groups = new Map<string, HTMLElement>();
      for (const [id] of slots) {
        const link = workshopLink(weapon, id, field, build);
        link.id = linkId(weapon, id);
        if (!search) {
          links.append(link);
          continue;
        }
        const label = requirementLabel(weapon.attacks.get(id)!, search.rules);
        let group = groups.get(label);
        if (!group) {
          group = element("div", "elemental-weapons__slots");
          groups.set(label, group);
          const needs = element("span", "elemental-weapons__needs", label);
          needs.id = link.id + "-needs";
          group.append(needs);
          links.append(group);
        }
        link.setAttribute("aria-describedby", group.firstElementChild!.id);
        group.append(link);
      }
      item.append(element("span", undefined, weapon.name + " +" + weapon.level), links);
      list.append(item);
    }
  }
  async function load(focus?: string | null, defer = false) {
    const back = (disclosure || saved?.id === focus) && saved;
    saved = null;
    const active = document.activeElement;
    const top = window.scrollY;
    if (back) {
      history.replaceState({ ...history.state, elementalPick: null }, "");
      if (!fixedScope && [...scope.options].some(o => o.value === back.scope)) scope.value = back.scope;
      if (!search?.fixedLevel && [...tier.options].some(o => o.value === back.tier)) tier.value = back.tier;
      if (typeof back.name === "string") name.value = back.name;
      fit.checked = back.fit === true;
    }
    if (!live()) return;
    if (search?.weaponType !== undefined && search.manualTypes.length && !search.manualTypes.includes(search.weaponType)) {
      return reset("已选武器类型不含" + kind + "，请调整类型筛选。");
    }
    reset("正在读取武器档位…", false, true);
    if (defer) {
      tierTimer = window.setTimeout(() => void load(), 160);
      return;
    }
    const request = pending = new AbortController();
    try {
      const target = selectedLevel();
      const raw = await api.elementalWeapons(field, request.signal, target);
      if (!live() || request.signal.aborted || target !== selectedLevel()) return;
      const result = readWeapons(raw, build, field, target, requireTraits);
      if (!result) return reset("无法核对当前版次的武器档位。", true);
      if (!result.length) return reset("暂无该元素攻击力大于零的 " + levelLabel(target) + " 档位。");
      weapons = result;
      panel.style.minHeight = "";
      render(0, back?.id ?? focus);
      if (back && origin && Number.isFinite(origin.top) && document.activeElement === active && window.scrollY === top) {
        const link = [...list.querySelectorAll("a")].find(a => a.href === origin.href);
        if (link) {
          link.focus({ preventScroll: true });
          window.scrollBy({ top: link.getBoundingClientRect().top - origin.top, behavior: "instant" });
        }
      }
    } catch (error) {
      const message = permanentError(error);
      if (live() && !request.signal.aborted) reset(message || "暂时无法读取武器档位。", !message);
    } finally {
      if (pending === request) pending = undefined;
    }
  }
  reset();
  tier.onchange = () => void load(null, true);
  scope.onchange = fit.onchange = () => render(0);
  onSearchInput(name, () => render(0), signal);
  if (disclosure) {
    disclosure.open = !!saved;
    disclosure.ontoggle = () => disclosure.open ? void load() : reset();
  }
  signal.addEventListener("abort", () => reset(), { once: true });
  return Object.assign(panel, { load });
}
