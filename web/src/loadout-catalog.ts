import type { ApiClient } from "./api/client";
import { originalGameSource } from "./api/local-crafting";
import type { EntrySummaryItem } from "./api/types";
import { validWearableModifiers, wearableId, type WearableModifiers } from "./api/wearable-effects";
import { entryThumbnail } from "./components/entry-image";
import { button, element, renderNow, statusElement } from "./dom";
import { finishPicker } from "./entry-detail/workshop-picker";
import { isEn, MECHANIC_LABELS_ZH } from "./i18n";
import { resourceRates, wearableAttributes, wearableTraitValue, wearableValues } from "./loadout-effects";
import { armorParts as parts, resistanceGroups, workshopAvailable } from "./loadout-source";
import type { SavedDatasets } from "./saved-context";
import { entryLabel, readableEntryText } from "./saved-label";
import type { LoadoutItem } from "./saved-loadout-plans";
import type { CatalogResponse } from "./search/catalog";
import "./loadout-catalog.css";

const size = 8;
const equipment = new Map([
  ["weapon", "武器"], ["shield", "盾牌"], ["armor", "防具"], ["talisman", "护符"],
]);
type Slot = "head" | "body" | "arms" | "legs";
type SlotContext = (slot?: Slot) => { slot?: Slot; maxWeight?: number } | undefined;
export const armorMeasures: ReadonlyMap<string, string> = new Map([
  ["negation.physical", "物理减伤"], ["negation.strike", "打击减伤"], ["negation.slash", "斩击减伤"],
  ["negation.pierce", "突刺减伤"], ["negation.magic", "魔力减伤"], ["negation.fire", "火减伤"],
  ["negation.lightning", "雷减伤"], ["negation.holy", "圣减伤"], ["poise", "强韧度"],
  ...resistanceGroups.map(([label, name]) => ["resistance." + name.toLowerCase(), label] as const),
]);

export function armorPart(type: unknown): Slot | undefined {
  if (type === "head" || type === "body" || type === "arms" || type === "legs") return type;
}

// Vanilla 1.17.1 has one empty placeholder per armor slot.
const excludedArmor = new Set(["er:protector:10000", "er:protector:10100", "er:protector:10200", "er:protector:10300"]);

export function excludedLoadoutArmor(id: string): boolean {
  return excludedArmor.has(id);
}

type Defense = {
  negation: Record<string, number>; resistance: Record<string, number>; statuses: Record<string, number>; poise: number;
};

export function defenseLabel(armor: Defense | null | undefined, key: string) {
  const title = armorMeasures.get(key);
  if (!armor || !title) return;
  const [category, field] = key.split(".");
  const value = category === "poise" ? armor.poise : field
    && (category === "negation" ? armor.negation : armor.resistance)?.[field];
  if (typeof value !== "number" || !Number.isFinite(value)) return;
  if (category === "negation") return value <= 100 ? title + " " + value.toFixed(1) + "%" : undefined;
  if (Number.isSafeInteger(value) && value >= 0) return title + " " + value;
}

export type WearablePage = Omit<CatalogResponse, "items"> & {
  build_id: string; dataset_id?: string; game_version?: string; effect?: string;
  sort?: string; max_weight?: number | null; match_traits?: boolean;
  items: (CatalogResponse["items"][number] & {
    armor_slot?: string | null; modifiers?: WearableModifiers; weight?: number; defense?: Defense | null;
  })[];
};

type Benefit = { group: string; option: string; describe: (m: WearableModifiers) => string | undefined };

function benefitsByEffect(): ReadonlyMap<string, Benefit> {
  const benefits = new Map<string, Benefit>();
  function group(title: string) {
    return (key: string, label: string, read: (m: WearableModifiers) => number | undefined | null,
      mode: "points" | "increase" | "reduce", option = label) => {
      const describe = (m: WearableModifiers) => {
        if (m?.scope !== "passive" && m?.scope !== "partial") return;
        const value = read(m);
        if (value == null || !Number.isFinite(value) || value <= 0) return;
        if (mode === "points") return Number.isSafeInteger(value) ? label + " +" + value : undefined;
        const percent = Number(((value - 1) * 100).toFixed(3));
        if (mode === "reduce") return percent < 0 ? label + " −" + Math.abs(percent) + "%" : undefined;
        return percent > 0 ? label + " +" + percent + "%" : undefined;
      };
      benefits.set(key, { group: title, option, describe });
    };
  }
  const attribute = group("提升属性");
  for (const [key, label] of wearableAttributes) attribute(key, label, m => m.attributes?.[key], "points");
  const limit = group("提升上限");
  limit("equip_load_rate", "负重上限", m => m.equip_load_rate, "increase");
  for (const [key, label] of resourceRates) limit(key, label, m => m[key], "increase");
  const resist = group("额外提升异常抗性");
  for (const [label, , keys] of resistanceGroups) {
    const [key, paired] = keys;
    const option = paired ? label + " · " + keys.map(k => MECHANIC_LABELS_ZH[k]).join("、") : label;
    resist("resistances." + key, label, m => {
      const values = m.resistances;
      return values && (!paired || values[key] === values[paired]) ? values[key] : undefined;
    }, "points", option);
  }
  const poise = group("减少削韧");
  poise("poise_damage_rate", "受到的削韧伤害", m => m.poise_damage_rate, "reduce");
  for (const [field, source] of [["damage_rates_pve", "敌人"], ["damage_rates_pvp", "玩家"]] as const) {
    const damage = group("额外减少来自" + source + "的伤害");
    for (const [key, label] of [
      ["physical", "物理"], ["magic", "魔力"], ["fire", "火"], ["lightning", "雷"], ["holy", "圣"],
    ] as const) damage(field + "." + key, "受" + source + label + "伤害", m => {
      const rates = m[field];
      if (!rates || (key === "physical" && [rates.strike, rates.slash, rates.pierce].some(n => n !== rates.physical))) return;
      return rates[key];
    }, "reduce");
  }
  return benefits;
}

export const wearableBenefits = benefitsByEffect();

function effectFilter() {
  const select = element("select", "loadout-catalog__effect");
  select.setAttribute("aria-label", "防具与护符的常驻加成");
  select.append(new Option("不限常驻加成", ""));
  let options: HTMLOptGroupElement | undefined;
  for (const [key, benefit] of wearableBenefits) {
    if (!options || options.label !== benefit.group) {
      options = element("optgroup");
      options.label = benefit.group;
      select.append(options);
    }
    options.append(new Option(benefit.option, key));
  }
  return select;
}

function readable(choices: SavedDatasets | undefined) {
  const originals = choices?.filter(choice => choice.id === "eldenring");
  const book = originals?.[0];
  return originals?.length === 1 && workshopAvailable(book) && book?.capabilities?.catalog === true && !book.mod_collection
    && originalGameSource({ ...book, available: true, label: book.label ?? "" });
}

type PageFilters = { offset: number; limit: number; types: string[]; slot?: string };

function validPage(page: WearablePage, build: string, { offset, limit, types, slot }: PageFilters) {
  if (page?.build_id !== build || (page.dataset_id !== undefined && page.dataset_id !== "eldenring")
      || page.offset !== offset || page.limit !== limit || !Number.isSafeInteger(page.total) || page.total < 0
      || !Array.isArray(page.items) || page.items.length !== Math.min(limit, page.total - offset)
      || page.items.some(item => !item) || new Set(page.items.map(item => item.id)).size !== page.items.length) return false;
  if (slot && page.total && (!Array.isArray(page.facets?.armor_slots)
    || !page.facets.armor_slots.some(row => row?.value === slot && row.count === page.total))) return false;
  return page.items.every(item => {
    const source = item.type === "armor" ? "protector" : item.type === "talisman" ? "accessory" : "weapon";
    return !item.mod_item && types.includes(item.type) && Array.isArray(item.types)
      && item.types.length === 1 && item.types[0] === item.type
      && typeof item.id === "string" && item.id.startsWith("er:" + source + ":")
      && /^er:[a-z]+:\d{1,10}$/.test(item.id);
  });
}

export function validWearablePage(
  page: WearablePage, build: string,
  params: PageFilters & { effect: string; sort?: string; max_weight?: number; match_traits?: boolean },
) {
  if (!validPage(page, build, params) || page.dataset_id !== "eldenring" || page.game_version !== "1.17.1"
    || page.effect !== params.effect || page.sort !== (params.sort ?? "default")
    || (page.match_traits ?? false) !== (params.match_traits ?? false)
    || page.max_weight !== (params.max_weight ?? null)) return false;
  return page.items.every(item => {
    if (!wearableId(item.id) || excludedLoadoutArmor(item.id) || item.weight == null || !Number.isFinite(item.weight)
      || item.weight < 0 || (params.max_weight != null && item.weight > params.max_weight)
      || !item.modifiers || !validWearableModifiers(item.modifiers)) return false;
    if (params.sort && armorMeasures.has(params.sort)
      && (item.type !== "armor" || !defenseLabel(item.defense, params.sort))) return false;
    if (item.type === "armor") return parts.has(item.armor_slot ?? "") && (!params.slot || params.slot === item.armor_slot);
    return item.type === "talisman" && !params.slot && item.armor_slot === null;
  });
}

export function catalogName(item: WearablePage["items"][number], entry: EntrySummaryItem) {
  const { id, name, name_en } = item;
  if (entry.entity_id !== id || entry.entity_type !== item.type || entry.mod_item
    || entry.name_zh !== name || entry.name_en !== name_en
    || !(readableEntryText(name, id) || readableEntryText(name_en, id))) throw new Error();
  return entryLabel(id, name, name_en);
}

function matchingTraits(host: HTMLElement, modifiers: WearableModifiers, phrase: string, mode?: "pvp" | "pve") {
  const matches = (text: string | null) => text?.normalize("NFKC").toLowerCase().includes(phrase);
  const values = modifiers.traits.filter(t => matches(t.label) || matches(t.condition))
    .map(t => wearableTraitValue(t, mode));
  if (!values.length) return;
  if (values.some(value => !value.cost)) {
    values.push(...wearableValues({ modifiers }, mode).filter(value => value.cost));
  }
  const shown = new Set<string>();
  for (const { text, cost } of values) {
    if (shown.has(text)) continue;
    shown.add(text);
    host.append(element("small", cost ? "loadout-catalog__trait is-cost" : "loadout-catalog__trait", text));
  }
}

function wearableFilters(context: SlotContext | undefined, find: () => void) {
  const row = element("div", "loadout-catalog__wearables");
  row.hidden = true;
  const sort = element("select");
  sort.setAttribute("aria-label", "装备排序");
  const initial = new Option("默认排序", "default");
  const armor = element("optgroup");
  armor.label = "防具固有防护 · 从高到低";
  for (const [key, label] of armorMeasures) armor.append(new Option(label + "优先", key));
  sort.append(initial, new Option("重量从轻到重", "weight"), armor);
  sort.onchange = find;

  const cap = element("div", "loadout-catalog__cap");
  const label = element("label", "loadout-catalog__weight", "单件重量 ≤");
  const weight = element("input");
  weight.type = "number";
  weight.inputMode = "decimal";
  weight.step = "0.1";
  weight.min = "0";
  weight.max = "999";
  weight.placeholder = "不限";
  weight.autocomplete = "off";
  label.append(weight);
  let slot: Slot | undefined;
  let fromSlot: Slot | undefined;
  const fill = button("", () => {
    const amount = budget();
    if (amount == null) return;
    weight.value = String(amount);
    fromSlot = slot;
    find();
  }, "text-link");
  fill.title = "跟随卸下当前装备后的负重余量，手动改写后停止跟随";
  fill.hidden = true;
  cap.append(label, fill);
  row.append(sort, cap);

  function budget() {
    const available = slot && context?.(slot);
    const amount = available?.maxWeight;
    if (!available || (available.slot && available.slot !== slot) || amount == null || !Number.isFinite(amount)
      || amount < 0 || amount > 999 || amount !== Number(amount.toFixed(1))) {
      fill.hidden = true;
      if (fromSlot) weight.value = "";
      return;
    }
    if (fromSlot) weight.value = String(amount);
    fill.hidden = false;
    fill.textContent = "用余量 " + amount;
    return amount;
  }

  function sync(type: string, effect: string, enabled: boolean) {
    slot = armorPart(type);
    const isArmor = type === "armor" || !!slot;
    row.hidden = !enabled || !(isArmor || type === "talisman" || effect);
    armor.hidden = armor.disabled = !isArmor;
    initial.text = effect ? "加成最高优先" : "默认排序";
    if (row.hidden || !sort.value || (!isArmor && armorMeasures.has(sort.value))) sort.value = "default";
    if (row.hidden || (fromSlot && fromSlot !== slot)) {
      weight.value = "";
      fromSlot = undefined;
    }
    budget();
  }
  weight.addEventListener("input", () => { fromSlot = undefined; });
  return { row, sort, weight, sync, refreshBudget: budget };
}

export function loadoutCatalog(
  api: Partial<Pick<ApiClient, "datasetId" | "localReader">> | undefined,
  datasets: () => SavedDatasets | undefined, build: string, signal: AbortSignal,
  choose: (item: LoadoutItem, mode?: "pvp" | "pve") => void,
  context?: SlotContext,
  updateLayout = renderNow,
) {
  if (signal.aborted || api?.datasetId !== "eldenring" || !build.trim() || !readable(datasets())) return;
  const client = api.localReader?.();
  if (!client || client.datasetId !== "eldenring") return;

  const panel = element("details", "loadout-catalog");
  const controls = element("div", "loadout-catalog__filters");
  const type = element("select");
  type.setAttribute("aria-label", "装备类型或部位");
  const all = new Option("全部类型", "");
  type.append(all);
  for (const [id, name] of equipment) {
    type.append(new Option(name, id));
    if (id === "armor") for (const [slot, part] of parts) type.append(new Option("防具 · " + part, slot));
  }
  const supportsWearables = typeof client.wearableOptions === "function";
  const effect = effectFilter();
  effect.hidden = !supportsWearables;
  const wearable = wearableFilters(context, find);
  const search = element("input");
  search.type = "search";
  search.placeholder = "搜索装备名称";
  search.setAttribute("aria-label", search.placeholder);
  search.maxLength = 200;
  search.autocomplete = "off";
  search.spellcheck = false;
  controls.append(type, effect, search);
  const results = element("div", "loadout-catalog__results");
  const footer = element("div", "loadout-catalog__footer");
  const status = statusElement("span", "muted");
  const previous = button("上一页", () => load(offset - size), "text-link");
  const next = button("下一页", () => load(offset + size), "text-link");
  const jump = element("select");
  jump.setAttribute("aria-label", "跳转装备页");
  jump.onchange = () => void load(Number(jump.value));
  footer.append(previous, status, jump, next);
  panel.append(element("summary", undefined, "从原版目录选装备"), controls, wearable.row, results, footer);

  let offset = 0;
  let preview: Slot | undefined;
  let request: AbortController | undefined;
  let timer: number | undefined;
  let composing = false;
  function pause(paging = false) {
    window.clearTimeout(timer);
    request?.abort();
    results.inert = true;
    previous.disabled = next.disabled = true;
    jump.disabled = !paging;
    if (!paging) status.replaceChildren();
  }
  function clear() {
    pause();
    results.replaceChildren();
    results.inert = false;
    footer.hidden = false;
    previous.hidden = next.hidden = jump.hidden = true;
  }
  function active() {
    return panel.open && panel.isConnected && !signal.aborted && api?.datasetId === "eldenring"
      && client?.datasetId === "eldenring" && readable(datasets());
  }
  async function load(start: number) {
    if (!active() || !client) return clear();
    if (composing) return;
    if (footer.contains(document.activeElement) && document.activeElement instanceof HTMLButtonElement) {
      footer.tabIndex = -1;
      footer.focus({ preventScroll: true });
    }
    pause(start !== offset && results.childElementCount > 0);
    const ctrl = request = new AbortController();
    const query = search.value.trim();
    const filter = type.value;
    const key = effect.value;
    const benefit = wearableBenefits.get(key);
    wearable.sync(filter, key, !effect.hidden);
    const useWearables = !wearable.row.hidden;
    const phrase = useWearables ? query.normalize("NFKC").toLowerCase() : "";
    const placeholder = useWearables ? "搜索名称或效果" : "搜索装备名称";
    if (search.placeholder !== placeholder) {
      search.placeholder = placeholder;
      search.setAttribute("aria-label", placeholder);
    }
    const order = wearable.sort.value;
    const maximum = wearable.weight.value;
    const maxWeight = maximum ? wearable.weight.valueAsNumber : undefined;
    if (useWearables && !wearable.weight.validity.valid) {
      clear();
      wearable.weight.setAttribute("aria-invalid", "true");
      status.textContent = "单件重量限 0 至 999，最多一位小数";
      return;
    }
    wearable.weight.removeAttribute("aria-invalid");
    const current = () => {
      if (ctrl.signal.aborted || request !== ctrl) return false;
      if (active() && query === search.value.trim() && filter === type.value && key === effect.value
        && order === wearable.sort.value && maximum === wearable.weight.value) return true;
      clear();
      return false;
    };
    const update = (render: () => HTMLElement | null) => updateLayout(() => {
      if (current()) finishPicker(footer, render);
    });
    const slot = armorPart(filter);
    const types = slot ? ["armor"] : filter ? [filter] : key ? ["armor", "talisman"] : [...equipment.keys()];
    const params = { query, types, armor_slots: slot ? [slot] : [], offset: start, limit: size };
    if (!results.childElementCount) status.textContent = "正在查找装备…";
    try {
      if (key && (!benefit || !useWearables)) throw new Error();
      const criteria = { ...params, build_id: build, effect: key, sort: order, max_weight: maxWeight, match_traits: !!phrase };
      const page = useWearables
        ? await client.wearableOptions<WearablePage>(criteria, ctrl.signal)
        : await client.catalog<WearablePage>({ ...params, name_only: true, scope: "all" }, ctrl.signal);
      if (!current()) return;
      const valid = useWearables ? validWearablePage(page, build, { ...criteria, slot })
        : validPage(page, build, { ...params, slot });
      if (!valid) throw new Error();
      if (!page.total) return update(() => {
        clear();
        status.textContent = key && maxWeight == null && !query ? "未找到有此常驻加成的装备" : "没找到符合条件的装备";
        return null;
      });
      const candidates = page.items.filter(item => !excludedLoadoutArmor(item.id));
      const summaries = await client.entrySummaries(candidates.map(item => item.id), ctrl.signal, build);
      if (!current()) return;
      const rows: HTMLButtonElement[] = [];
      const mode = key.startsWith("damage_rates_pvp.") ? "pvp" : key.startsWith("damage_rates_pve.") ? "pve" : undefined;
      for (const item of candidates) {
        const { id, type: filterType } = item;
        const entry = summaries.get(id);
        const bonus = item.modifiers && benefit?.describe(item.modifiers);
        if (!entry || (key && !bonus)) continue;
        const label = catalogName(item, entry);
        const pick = button("", () => {
          if (!current()) return;
          panel.open = false;
          choose({ id, label, filterType, available: true }, mode);
        }, "loadout-catalog__item");
        const thumb = entryThumbnail(entry.image ?? item.image, label, "compact", "eldenring");
        if (thumb) {
          thumb.setAttribute("aria-hidden", "true");
          pick.append(thumb);
        }
        const title = element("span", undefined, label);
        const hint = readableEntryText(isEn() ? item.disambiguation_hint_en : item.disambiguation_hint);
        const part = useWearables && !slot && item.armor_slot ? parts.get(item.armor_slot) : undefined;
        const metric = !key && order === "default" ? "negation.physical" : order;
        const measure = useWearables && filterType === "armor" && defenseLabel(item.defense, metric);
        const weight = useWearables && item.weight != null && "重量 " + item.weight;
        const detail = [part ?? (!filter && equipment.get(filterType)), hint, measure, weight, bonus].filter(Boolean).join(" · ");
        if (detail) title.append(element("small", "muted", detail));
        if (phrase && item.modifiers) matchingTraits(title, item.modifiers, phrase, mode);
        pick.append(title);
        rows.push(pick);
      }
      update(() => {
        offset = start;
        results.replaceChildren(...rows);
        results.inert = false;
        jump.disabled = false;
        previous.hidden = next.hidden = page.total <= size;
        previous.disabled = !start;
        next.disabled = start + size >= page.total;
        const pages = Math.ceil(page.total / size);
        jump.hidden = pages < 2 || pages > 500;
        const range = (first: number) => "第 " + (first / size + 1) + " / " + pages + " 页";
        if (!jump.hidden) {
          if (jump.dataset.total !== String(page.total)) {
            jump.replaceChildren();
            for (let first = 0; first < page.total; first += size) jump.append(new Option(range(first), String(first)));
            jump.dataset.total = String(page.total);
          }
          jump.value = String(start);
        }
        const incomplete = rows.length < candidates.length;
        status.textContent = incomplete ? "部分装备信息不全" : !rows.length ? "本页没有可装入的装备"
          : pages > 1 && jump.hidden ? range(start) : "";
        footer.hidden = pages === 1 && rows.length > 0 && !incomplete;
        return rows[0] ?? null;
      });
    } catch {
      update(() => {
        clear();
        const retry = button("重试", () => load(start), "text-link");
        status.replaceChildren("装备目录暂时不可用　", retry);
        return retry;
      });
    }
  }
  function find() {
    offset = 0;
    all.text = effect.value ? "防具与护符" : "全部类型";
    void load(0);
  }
  function syncType() {
    effect.hidden = !supportsWearables || type.value === "weapon" || type.value === "shield";
    if (effect.hidden) effect.value = "";
  }
  type.onchange = () => {
    // The native toggle can arrive after a quick change to the newly opened filter.
    preview = context?.()?.slot;
    syncType();
    find();
  };
  effect.onchange = find;
  function schedule(event?: Event) {
    if (!active()) return clear();
    pause();
    offset = 0;
    if (!composing && !(event as InputEvent | undefined)?.isComposing) timer = window.setTimeout(find, 220);
  }
  search.oninput = wearable.weight.oninput = schedule;
  search.addEventListener("compositionstart", () => { composing = true; pause(); }, { signal });
  search.addEventListener("compositionend", event => { composing = false; schedule(event); }, { signal });
  search.onkeydown = wearable.weight.onkeydown = event => {
    if (event.key === "Enter" && !composing && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      find();
    }
  };
  panel.ontoggle = () => {
    if (!panel.open) { composing = false; return clear(); }
    const slot = context?.()?.slot;
    if (slot && slot !== preview && parts.has(slot) && type.value !== slot) {
      type.value = slot;
      offset = 0;
      syncType();
    }
    preview = slot;
    void load(offset);
  };
  signal.addEventListener("abort", () => { clear(); panel.remove(); }, { once: true });
  return Object.assign(panel, {
    refreshBudget() {
      if (!panel.open) return;
      if (!active()) return clear();
      const value = wearable.weight.value;
      wearable.refreshBudget();
      if (value !== wearable.weight.value) schedule();
    },
  });
}
