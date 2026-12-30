import { element as node, button as makeButton, statusElement } from "../dom";
import { matrixFields } from "../api/weapon-matrix";
import { entryHash } from "../router";
import { GUIDE_TOPICS } from "../guide-topics";
import type { EntryImage, EquipmentHint, ModItemPreview, ScopeCapability } from "../api/types";
import { entryThumbnail } from "../components/entry-image";
import { entrySigil } from "../components/sigil";
import { onSearchInput } from "./interaction";
import { catalogFacets } from "./categories";
import { appendModPreview, catalogTextKey } from "./catalog-view";
import { cardFactText, playerName, playerText, showCardFact } from "./player-display";
import { createStatePanel } from "../components/state-panel";
import {
  ACQUISITION_LABELS_EN,
  ACQUISITION_LABELS_ZH,
  displayEntryNames,
  SEARCH_TYPE_LABELS_ZH,
  FACET_LABELS_EN,
  FACTION_LABELS_EN,
  isEn,
  ITEM_CATEGORY_LABELS_EN,
  MOD_DIFF_BADGE_LABELS_EN,
  MECHANIC_LABELS_EN,
  MECHANIC_LABELS_ZH,
  t,
  WEAPON_TYPE_LABELS_EN,
  WEAPON_TYPE_LABELS_ZH as WEAPONS,
} from "../i18n";
import { CATALOG_FILTER_KEYS, type SearchState } from "./state";

interface Option { value: string; count: number; label?:string }
export interface CatalogResponse {
  total: number; offset: number; limit: number;
  showCounts?: boolean;
  dynamicCounts?: boolean;
  illustrated?: number;
  category_counts?: Record<string, number>;
  type_counts?: Record<string, number>;
  type_unfiltered_total?: number | null;
  mod_diff_applicable?: boolean;
  requested_scope?: "all" | "base" | "dlc" | null;
  effective_scope?: "all" | "base" | "dlc" | null;
  scope_adjusted?: boolean;
  scope_adjusted_reason?: string | null;
  scope_capability?: ScopeCapability | null;
  items: {
    id: string; name: string; name_en?: string | null; type: string; types?: string[]; dlc: number | null;
    matched_name?: string;
    image?: EntryImage | null; equipment_hint?: EquipmentHint | null; mod_item?: ModItemPreview | null;
    disambiguation_hint?: string | null; disambiguation_hint_en?: string | null; mod_diff?: string | null;
  }[];
  facets: Record<string, Option[]>;
  numeric_fields?: Record<string, string[]>;
  category_labels?: Record<string, string>;
}
export function weaponTypeLabel(value: number | null | undefined): string | undefined {
  if (value == null) return undefined;
  return isEn() ? (WEAPON_TYPE_LABELS_EN[String(value)] ?? WEAPONS[String(value)]) : WEAPONS[String(value)];
}

const SHORT_ATTACK_NAMES: Record<string, string> = { ...MECHANIC_LABELS_EN, physical: "Phys", lightning: "Ltn" };

export function equipmentHintLabel(hint: EquipmentHint | null | undefined): string {
  if (!hint) return "";
  const attackLabels = isEn() ? SHORT_ATTACK_NAMES : MECHANIC_LABELS_ZH;
  const attacks = matrixFields.attack_power.filter(key => (hint.attack_power?.[key] ?? 0) > 0)
    .map(key => `${attackLabels[key]} ${hint.attack_power?.[key]}`);
  const statuses = Object.entries(hint.status_buildup ?? {}).filter(([key, value]) => Object.hasOwn(LABELS, key) && value > 0)
    .map(([key, value]) => `${isEn() ? (FACET_LABELS_EN[key] ?? LABELS[key]) : LABELS[key]} ${value}`);
  return [weaponTypeLabel(hint.weapon_type), typeof hint.weight === "number" && hint.weight >= 0 ? `${t("重量", "Weight")} ${hint.weight}` : "",
    attacks.length ? `${t("基础攻击", "Base Attack")} ${attacks.join(" / ")}` : "",
    statuses.length ? `${t("异常累积", "Status")} ${statuses.join(" / ")}` : ""].filter(Boolean).join(" · ");
}
export const dropCategory = () => t("敌人或 NPC 掉落", "Enemy or NPC drop");

export const LABELS: Record<string,string> = {
  craftable: "有制作配方", ingredient: "可作材料", needs_book: "需解锁笔记", recipe_book: "制作笔记",
  fixed_art: "固定战技装备", default_art: "自带战技装备", custom_art: "有已知兼容战灰", bound_art: "有已知对应装备的战技或战灰",
  ...Object.fromEntries(GUIDE_TOPICS.map(([id, zh]) => [id, zh])),
  head: "头部", body: "身体", arms: "手部", legs: "腿部",
  ...SEARCH_TYPE_LABELS_ZH,
  bleed:"出血", frost:"冻伤", poison:"中毒", scarlet_rot:"猩红腐败",
  sleep:"睡眠", madness:"发狂", death_blight:"死亡",
  ...ACQUISITION_LABELS_ZH,
  Liurnia:"湖之利耶尼亚",Caelid:"盖利德",Limgrave:"宁姆格福",Altus:"亚坛高原",Weeping:"啜泣半岛",
  "Scadu Altus":"幽影亚坛","Roundtable Hold":"圆桌厅堂","Mt. Gelmir":"格密尔火山",Leyndell:"王城罗德尔",
  Gravesite:"墓地平原",Stormveil:"史东薇尔城",Dragonbarrow:"龙墓",Mountaintops:"巨人山顶",
  "Consecrated Snowfield":"化圣雪原","Crumbling Farum Azula":"逐渐崩毁的法姆·亚兹拉",
  Abyssal:"谷底森林","Ainsel River":"安瑟尔河","Ancient Ruins":"劳弗古遗迹","Ashen Capital":"灰城罗德尔",
  Belurat:"“塔之镇”贝瑞特","Capital Outskirts":"王城外围",Cerulean:"青蓝海岸","Charo's Hidden Grave":"卡罗隐藏墓地",
  "Deeproot Depths":"深根底层","Enir Ilim":"艾尼尔·伊利姆",Ensis:"恩希斯城","Farum Azula":"逐渐崩毁的法姆·亚兹拉",
  "Flame Peak":"火焰之巅","Forbidden Lands":"禁域","Greyoll's Dragonbarrow":"桂奥尔龙墓",Haligtree:"米凯拉的圣树",
  "Jagged Peak":"尖刺山",Mohgwyn:"蒙格温王朝","Mountaintops of the Giants":"巨人山顶","Rauh Base":"劳弗下方",
  "Raya Lucaria Academy":"魔法学院雷亚卢卡利亚","Shadow Keep":"幽影城","Siofra River":"希芙拉河",
  "Specimen Storehouse":"物种保藏库",Stormhill:"风暴山丘",
};
const REGION_LABELS_EN: Record<string, string> = {
  Abyssal: "Abyssal Woods", Altus: "Altus Plateau", "Ancient Ruins": "Ancient Ruins of Rauh",
  "Ashen Capital": "Leyndell, Ashen Capital", Belurat: "Belurat, Tower Settlement", Cerulean: "Cerulean Coast",
  "Enir Ilim": "Enir-Ilim", Ensis: "Castle Ensis", "Farum Azula": "Crumbling Farum Azula",
  Gravesite: "Gravesite Plain", Haligtree: "Miquella's Haligtree", Leyndell: "Leyndell, Royal Capital",
  Liurnia: "Liurnia of the Lakes", Mohgwyn: "Mohgwyn Palace", "Raya Lucaria Academy": "Academy of Raya Lucaria",
  Stormveil: "Stormveil Castle", Weeping: "Weeping Peninsula", "弃置恶兆的地底": "Subterranean Shunning-Grounds",
};
export function filterLabel(key: string, option: Option): string {
  const { value } = option;
  // This facet also includes guide mentions and unresolved event items.
  if (key === "acquisition_types" && value === "quest_reward") return t("支线获取线索", "Quest clues");
  if (key === "acquisition_types" && value === "enemy_drop") return dropCategory();
  const label = playerName(option.label);
  const zh = playerName((key === "weapon_types" ? WEAPONS : LABELS)[value]);
  const en = key === "weapon_types" ? WEAPON_TYPE_LABELS_EN[value]
    : key === "subcategories" ? ITEM_CATEGORY_LABELS_EN[value]
    : key === "factions" ? FACTION_LABELS_EN[value]
    : key === "regions" || key === "place_regions" ? (REGION_LABELS_EN[value] ?? value)
    : key === "acquisition_types" ? ACQUISITION_LABELS_EN[value] : FACET_LABELS_EN[value];
  if (isEn()) return playerName(en) || label || zh || playerName(value);
  return label || zh || playerName(value);
}

export function toCatalogRequest(state: SearchState): Record<string, unknown> {
  const name = state.nameOnly && !state.visual ? state.query.trim() : "";
  return { query: name, ...(name ? { name_only: true } : {}), scope: state.contentScope, types: state.entityTypes,
    ...state.catalogFilters, ...(state.sort && (name || !state.query.trim()) ? { sort: state.sort } : {}),
    offset: state.offset ?? 0, limit: 30 };
}

export function syncCatalogFilterVisibility(host: HTMLElement, types: string[], clearInapplicable = false): void {
  for (const group of host.querySelectorAll<HTMLElement>("[data-facet-types]")) {
    const relevant = group.dataset.facetTypes!.split(",").some(type => types.includes(type));
    const inputs = [...group.querySelectorAll<HTMLInputElement>("input")];
    if (!relevant && clearInapplicable) for (const input of inputs) input.checked = false;
    // Preserve old shared links until the player explicitly changes categories.
    group.hidden = !relevant && !inputs.some(input => input.checked);
    for (const input of inputs) input.disabled = group.hidden;
    if (group instanceof HTMLDetailsElement && relevant) group.open = true;
  }
}

// Replacing the composing input turns the provisional spelling into committed text.
const composing = new WeakMap<HTMLInputElement, (() => void) | null>();
export function deferFacetUpdate(form: HTMLFormElement, refresh: () => void) {
  const field = document.activeElement;
  if (!(field instanceof HTMLInputElement) || !composing.has(field) || !form.contains(field)) return false;
  composing.set(field, refresh);
  return true;
}

export function renderCatalogFilters(host: HTMLElement, data: CatalogResponse, state: SearchState): void {
  const previous = new Map([...host.querySelectorAll<HTMLDetailsElement>("details[data-facet-key]:not([hidden])")]
    .map(group => [group.dataset.facetKey, { group, scrollTop: group.querySelector(".catalog-options")?.scrollTop ?? 0 }]));
  const focus = host.querySelector<HTMLElement>(":focus");
  const panel = host.closest<HTMLElement>(".search-filters");
  const scrollTop = panel && host.childElementCount ? panel.scrollTop : 0;
  host.replaceChildren();
  for (const [key, title] of catalogFacets()) {
    const selected = state.catalogFilters?.[key] ?? [];
    const available = [...(data.facets[key] ?? [])];
    // Selected conditions remain removable even if a later build lacks the facet.
    for (const value of selected) if (!available.some(option => option.value === value)) available.push({ value, count: 0 });
    if (!available.length) continue;
    if (key === "weapon_types") available.sort((a, b) => Number(a.value) - Number(b.value));
    const group = node("details");
    group.dataset.facetKey = key;
    const last = previous.get(key)?.group;
    const lastQuery = last?.querySelector<HTMLInputElement>(".facet-search-input")?.value;
    if (key === "weapon_types" || key === "effects") group.dataset.facetTypes = "weapon,shield,ammo";
    if (key === "factions") group.dataset.facetTypes = "character,creature,boss,other_npc";
    if (key === "armor_slots") group.dataset.facetTypes = "armor";
    if (key === "place_regions") group.dataset.facetTypes = "location";
    group.open = selected.length > 0;
    group.append(node("summary", undefined, title));
    const choices = node("div", "catalog-options");
    const rows: { labelEl: HTMLLabelElement; inputEl: HTMLInputElement; searchText: string }[] = [];
    for (const option of available) {
      const label = node("label");
      const check = node("input");
      check.type = "checkbox";
      check.name = key;
      check.value = option.value;
      check.checked = selected.includes(option.value);
      check.dataset.label = filterLabel(key, option)
        || t(`${title} · 未标明名称 ${rows.length + 1}`, `${title} · Unnamed option ${rows.length + 1}`);
      const knownCount = data.showCounts && (!data.dynamicCounts || data.facets[key]?.some(row => row.value === option.value));
      label.append(check, node("span", undefined, knownCount ? `${check.dataset.label} (${option.count})` : check.dataset.label));
      choices.append(label);
      rows.push({
        labelEl: label,
        inputEl: check,
        searchText: `${check.dataset.label ?? ""} ${option.value}`.toLowerCase(),
      });
    }
    const FACET_FILTER_THRESHOLD = 10;
    const FACET_COLLAPSE_LIMIT = 12;
    if (rows.length > FACET_FILTER_THRESHOLD || lastQuery) {
      const filterInput = node("input");
      filterInput.type = "search";
      filterInput.value = lastQuery ?? "";
      filterInput.className = "facet-search-input";
      filterInput.placeholder = isEn() ? `Filter ${title}…` : `筛选${title}…`;
      filterInput.setAttribute("aria-label", isEn() ? `Filter ${title}` : `筛选${title}`);
      let expandedAll = last?.dataset.expanded === "true"
        || (selected.length > 0 && rows.slice(FACET_COLLAPSE_LIMIT).some((r) => r.inputEl.checked));
      const toggleBtn = rows.length > FACET_COLLAPSE_LIMIT ? node("button") : null;
      if (toggleBtn) {
        toggleBtn.type = "button";
        toggleBtn.className = "facet-expand-toggle";
      }
      const empty = statusElement("small", "muted", t("没有匹配的选项", "No matching options"));
      let match: HTMLInputElement | undefined;
      const syncVisibility = (): void => {
        const needle = filterInput.value.trim().toLowerCase();
        match = undefined;
        let visibleIdx = 0;
        let hiddenByCollapse = 0;
        for (const r of rows) {
          if (!needle || r.searchText.includes(needle)) match ??= r.inputEl;
          else if (!r.inputEl.checked) {
            r.labelEl.hidden = true;
            continue;
          }
          if (!needle && !expandedAll && visibleIdx >= FACET_COLLAPSE_LIMIT && !r.inputEl.checked) {
            r.labelEl.hidden = true;
            hiddenByCollapse += 1;
          } else {
            r.labelEl.hidden = false;
          }
          visibleIdx += 1;
        }
        empty.hidden = !needle || !!match;
        if (toggleBtn) {
          group.dataset.expanded = String(expandedAll);
          toggleBtn.setAttribute("aria-expanded", String(expandedAll));
          if (needle) {
            toggleBtn.hidden = true;
          } else if (expandedAll) {
            toggleBtn.hidden = false;
            toggleBtn.textContent = t("收起部分选项", "Show fewer");
          } else if (hiddenByCollapse > 0) {
            toggleBtn.hidden = false;
            toggleBtn.textContent = t("展开全部", "Show all");
          } else {
            toggleBtn.hidden = true;
          }
        }
      };
      onSearchInput(filterInput, syncVisibility);
      filterInput.addEventListener("compositionstart", () => composing.set(filterInput, null));
      filterInput.addEventListener("compositionend", () => {
        const refresh = composing.get(filterInput);
        composing.delete(filterInput);
        if (filterInput.isConnected) refresh?.();
      });
      choices.addEventListener("change", syncVisibility);
      filterInput.addEventListener("keydown", event => {
        if (event.isComposing) return;
        if (event.key === "Enter") {
          event.preventDefault();
          match?.focus();
        } else if (event.key === "Escape" && filterInput.value) {
          event.preventDefault();
          filterInput.value = "";
          syncVisibility();
        }
      });
      if (toggleBtn) {
        toggleBtn.addEventListener("click", () => {
          expandedAll = !expandedAll;
          syncVisibility();
        });
      }
      group.append(filterInput, empty, choices);
      if (toggleBtn) group.append(toggleBtn);
      syncVisibility();
    } else {
      group.append(choices);
    }
    if (key === "effects") {
      const label = node("label", undefined, t("同时具备所有已选效果", "Match all selected effects"));
      const check = node("input");
      check.type = "checkbox";
      check.name = "effect_match";
      check.checked = state.catalogFilters?.effect_match === "all";
      const update = () => {
        label.hidden = choices.querySelectorAll("input:checked").length < 2;
        if (label.hidden) check.checked = false;
      };
      choices.addEventListener("change", update);
      update();
      label.prepend(check);
      group.append(label);
    }
    host.append(group);
  }
  const subcategories = (data.facets.subcategories ?? []).filter(option => option.value.startsWith("items."));
  for (const value of state.catalogFilters?.subcategories ?? []) {
    if (!subcategories.some(option => option.value === value)) subcategories.push({ value, count: 0 });
  }
  if (subcategories.length && state.entityTypes.some(type => ["item", "material", "consumable"].includes(type))) {
    const group = node("section", "item-category-tree");
    group.append(node("h3", undefined, t("物品类别", "Item Category")));
    const selected = state.catalogFilters?.subcategories ?? [];
    const labels = data.category_labels ?? {};
    let unnamed = 0;
    const renderLevel = (parent: string, target: HTMLElement): void => {
      const prefixes = [...new Set(subcategories.filter(option => option.value.startsWith(parent + "."))
        .map(option => option.value.split(".").slice(0, parent.split(".").length + 1).join(".")))];
      for (const path of prefixes) {
        const row = node("div"); const label = node("label"); const input = node("input");
        input.type = "checkbox"; input.name = "subcategories"; input.value = path;
        input.checked = selected.some(value => value === path || value.startsWith(path + "."));
        // A selected descendant already restricts this branch; do not also submit its ancestor.
        if (selected.some(value => value.startsWith(path + "."))) input.name = "subcategory_parent";
        const caption = (isEn() && playerName(ITEM_CATEGORY_LABELS_EN[path])) || playerName(labels[path])
          || playerName(subcategories.find(option => option.value === path)?.label);
        if (!caption) unnamed++;
        input.dataset.label = caption || t(`未标明名称的类别 ${unnamed}`, `Unnamed category ${unnamed}`);
        label.append(input, node("span", undefined, input.dataset.label)); row.append(label);
        const children = node("div", "item-category-children"); children.hidden = !input.checked;
        input.addEventListener("change", () => {
          input.name = "subcategories";
          if (!input.checked) for (const child of children.querySelectorAll<HTMLInputElement>("input")) child.checked = false;
          children.hidden = !input.checked;
          for (const ancestor of host.querySelectorAll<HTMLInputElement>("input[name=subcategories]")) {
            if (ancestor !== input && path.startsWith(ancestor.value + ".")) ancestor.name = "subcategory_parent";
          }
          if (!input.checked) {
            for (const ancestor of [...host.querySelectorAll<HTMLInputElement>("input[name=subcategory_parent]")].reverse()) {
              const nested = ancestor.closest("div")?.querySelector(".item-category-children");
              if (!nested?.querySelector("input[name=subcategories]:checked")) ancestor.name = "subcategories";
            }
          }
        });
        // Only the next level exists until this branch is opened.
        const hasChildren = subcategories.some(option => option.value.startsWith(path + "."));
        if (hasChildren) {
          if (input.checked) renderLevel(path, children);
          input.addEventListener("change", () => { if (input.checked && !children.childElementCount) renderLevel(path, children); });
          row.append(children);
        }
        target.append(row);
      }
    };
    renderLevel("items", group); host.append(group);
  }
  syncCatalogFilterVisibility(host, state.entityTypes);
  if (focus instanceof HTMLInputElement && !focus.closest("details")) {
    const replacement = [...host.querySelectorAll<HTMLInputElement>("input")].find(
      input => input.name === focus.name && input.value === focus.value);
    replacement?.focus({ preventScroll: true });
  }
  for (const group of host.querySelectorAll<HTMLDetailsElement>("details[data-facet-key]:not([hidden])")) {
    const snapshot = previous.get(group.dataset.facetKey);
    if (!snapshot) continue;
    const last = snapshot.group;
    group.open = last.open;
    const list = group.querySelector<HTMLElement>(".catalog-options");
    if (list && snapshot.scrollTop) list.scrollTop = snapshot.scrollTop;
    if (focus && last.contains(focus)) {
      const field = focus instanceof HTMLInputElement && focus.type === "checkbox"
        ? [...group.querySelectorAll<HTMLInputElement>("input[type=checkbox]")].find(input => input.name === focus.name && input.value === focus.value)
        : group.querySelector<HTMLElement>(focus.matches("input") ? ".facet-search-input" : focus.tagName);
      (field && !field.closest("[hidden]") ? field : group.querySelector("summary"))?.focus({ preventScroll: true });
      if (focus instanceof HTMLInputElement && focus.type === "search" && field instanceof HTMLInputElement) {
        field.setSelectionRange(focus.selectionStart, focus.selectionEnd, focus.selectionDirection ?? undefined);
      }
    }
  }
  if (panel && scrollTop) panel.scrollTop = scrollTop;
}

export function catalogFiltersFromForm(form: HTMLFormElement): SearchState["catalogFilters"] {
  const data = new FormData(form);
  const selected: NonNullable<SearchState["catalogFilters"]> = {};
  for (const key of CATALOG_FILTER_KEYS) {
    const values = data.getAll(key).map(String);
    if (values.length) selected[key] = values;
  }
  if (data.get("effect_match") === "on") selected.effect_match = "all";
  if (data.get("illustrated") === "on") selected.illustrated = true;
  const modDiffValue = String(data.get("mod_diff") ?? "");
  if (["changed", "added", "modified", "unchanged", "partial"].includes(modDiffValue)) {
    selected.mod_diff = modDiffValue as NonNullable<SearchState["catalogFilters"]>["mod_diff"];
  } else if (data.get("mod_diff_changed") === "on") {
    selected.mod_diff = "changed";
  }
  return Object.keys(selected).length ? selected : undefined;
}

export type ResultActions = (id: string, name: string, type: string) => HTMLElement;

export const MOD_DIFF_LABELS: Record<string, string> = {
  added: "Mod 新增",
  modified: "Mod 改动",
  unchanged: "已查项未见改动",
  partial: "部分对照",
};

export function renderCatalogItem(
  item: CatalogResponse["items"][number],
  context?: HTMLElement,
  actions?: ResultActions,
  datasetId?: string,
): HTMLLIElement {
  const li = node("li");
  const { primary, secondary } = displayEntryNames(playerName(item.name), playerName(item.name_en));
  const namesShown = [primary];
  if (secondary && catalogTextKey(secondary) !== catalogTextKey(primary)) namesShown.push(secondary);
  const link = node("a", "result-link", primary);
  link.id = `search-result-${item.id}`;
  link.href = entryHash(item.id);
  const thumbnail = entryThumbnail(item.image, primary, "default", datasetId);
  if (thumbnail) {
    li.append(thumbnail);
    thumbnail.querySelector("img")?.addEventListener("error", () => li.classList.add("catalog-result--text"), { once: true });
  } else li.classList.add("catalog-result--text");
  const text = node("div", "catalog-result-text");
  const topRow = node("div", "catalog-result-top");
  const names = node("div", "catalog-result-name");
  names.append(link);
  if (secondary && namesShown.length > 1) {
    const sub = node("small", "result-name-en", secondary); sub.lang = isEn() ? "zh-CN" : "en";
    names.append(sub);
  }
  const badgeWrap = node("div", "catalog-result-badges");
  if (datasetId !== "eldenring" && item.mod_diff && MOD_DIFF_LABELS[item.mod_diff]) {
    const diffText = isEn() ? (MOD_DIFF_BADGE_LABELS_EN[item.mod_diff] ?? MOD_DIFF_LABELS[item.mod_diff]) : MOD_DIFF_LABELS[item.mod_diff];
    const diffBadge = node("span", `mod-diff-badge mod-diff-badge--${item.mod_diff}`, diffText);
    badgeWrap.append(diffBadge);
  }
  const typeName = (type: string) => playerName((isEn() && FACET_LABELS_EN[type]) || LABELS[type]);
  const typeLabels = (item.types?.length ? item.types : [item.type]).map(typeName).filter(Boolean);
  if (!typeLabels.length) typeLabels.push(typeName(item.type) || t("词条", "Entry"));
  const typeBadge = node("span", "catalog-result-type", [...new Set(typeLabels)].join(isEn() ? " / " : "／"));
  typeBadge.prepend(entrySigil(item.type));
  badgeWrap.append(typeBadge);
  const seen = new Set(namesShown.map(catalogTextKey));
  const matchedName = playerName(item.matched_name);
  if (matchedName && !seen.has(catalogTextKey(matchedName))) {
    const match = node("small", "catalog-matched-name", t("匹配名称", "Matched name") + " · " + matchedName);
    names.append(match);
    seen.add(catalogTextKey(matchedName));
  }
  const source = item.mod_item?.source_version ?? item.mod_item?.facts?.find(fact => fact.label_zh === "版本");
  if (source && datasetId?.endsWith("-guide") && showCardFact(source)) {
    const label = playerName(t(source.label_zh, source.label_en));
    const value = cardFactText(source);
    const match = item.mod_item?.matched_fact;
    const matched = match && showCardFact(match) && cardFactText(match);
    if (value && label && (!matched || catalogTextKey(value) !== catalogTextKey(matched))) {
      const note = node("span", "catalog-source-version", value);
      note.title = label + " · " + value;
      note.setAttribute("aria-label", note.title);
      badgeWrap.append(note);
      seen.add(catalogTextKey(value));
    }
  }
  topRow.append(names, badgeWrap);
  text.append(topRow);
  const disambig = (isEn() && playerText(item.disambiguation_hint_en)) || playerText(item.disambiguation_hint);
  const hint = [disambig, equipmentHintLabel(item.equipment_hint)].filter(text => {
    const key = catalogTextKey(text);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  }).join(" · ");
  if (hint) {
    const hintNode = node("span", "catalog-result-hint", hint);
    text.append(hintNode);
  }
  if (item.mod_item) appendModPreview(text, item.mod_item, [...seen]);
  li.append(text);
  if (actions) {
    const controls = actions(item.id, primary, item.type);
    controls.classList.add("catalog-controls");
    li.append(controls);
  }
  if (context) {
    li.classList.add("catalog-result--context");
    context.classList.add("catalog-result-context");
    li.append(context);
  }
  return li;
}

export interface CatalogEmptyOptions {
  category?: string;
  hasActiveFilters?: boolean;
  onClearFilters?: () => void;
}

export function renderCatalogResults(
  host: HTMLElement,
  data: CatalogResponse,
  page: (offset: number) => void,
  actions?: ResultActions,
  datasetId?: string,
  emptyOptions?: CatalogEmptyOptions,
): void {
  host.replaceChildren();
  if (data.total > 0 && data.offset >= data.total) {
    const panel = createStatePanel({
      kind: "empty",
      title: t("此页已超出收录范围", "This page is out of range"),
      message: t("返回后保留筛选条件。", "Return to the first page with your filters intact."),
    });
    panel.append(makeButton(t("返回第一页", "First page"), () => page(0), "button button--secondary"));
    host.append(panel);
    return;
  }
  if (data.items.length) {
    const header = node("div", "results-header");
    header.append(node("h2", undefined, t("词条", "Entries")));
    const list = node("ul", "catalog-results");
    for (const item of data.items) list.append(renderCatalogItem(item, undefined, actions, datasetId));
    host.append(header, list);
  } else {
    const isContentGap =
      data.type_unfiltered_total === 0
      || (data.type_unfiltered_total == null && !emptyOptions?.hasActiveFilters && emptyOptions?.category === "mechanics");
    const filtered = !isContentGap && emptyOptions?.hasActiveFilters;
    const title = !isContentGap ? t("没有符合条件的词条", "No Matching Entries")
      : emptyOptions?.category === "mechanics"
        ? t("本资料库暂未收录机制", "No Mechanics Documented Yet")
        : t("本资料库暂未收录该分类词条", "No Entries in This Category");
    const panel = createStatePanel({
      kind: "empty", title, message: filtered ? t("试试减少筛选条件。", "Try fewer filters.") : "",
    });
    const reset = emptyOptions?.onClearFilters;
    if (reset && (isContentGap || filtered)) {
      const label = isContentGap ? t("浏览全部词条", "Browse all entries") : t("清除筛选", "Clear filters");
      const action = makeButton(label, () => reset(), "button button--secondary");
      action.dataset.action = isContentGap ? "browse-all-entries" : "clear-empty-filters";
      panel.append(action);
    }
    host.append(panel);
  }
  if (data.total <= data.limit && !data.offset) return;
  const pagination = node("nav", "catalog-pagination");
  pagination.setAttribute("aria-label", t("词条分页", "Pagination"));
  for (const [label, offset, disabled] of [[t("上一页", "Previous"), Math.max(0, data.offset - data.limit), data.offset === 0],
    [t("下一页", "Next"), data.offset + data.limit, data.offset + data.limit >= data.total]] as const) {
    const button = makeButton(label, () => page(offset));
    button.disabled = disabled;
    pagination.append(button);
  }
  const pageCount = Math.max(1, Math.ceil(data.total / data.limit));
  const currentPage = Math.floor(data.offset / data.limit) + 1;
  const status = node("span", "catalog-page-status", isEn() ? `Page ${currentPage} of ${pageCount}` : `第 ${currentPage} 页，共 ${pageCount} 页`);
  const jump = node("label", "catalog-page-jump", t("跳至", "Go to"));
  const pageNumber = node("input"); pageNumber.type = "number"; pageNumber.inputMode = "numeric";
  pageNumber.min = "1"; pageNumber.max = String(pageCount); pageNumber.step = "1";
  pageNumber.value = String(currentPage); pageNumber.required = true;
  pageNumber.setAttribute("aria-label", t("跳转页码", "Page number"));
  const go = makeButton(t("跳转", "Go"));
  const goToPage = (): void => {
    if (!pageNumber.reportValidity()) return;
    const offset = (pageNumber.valueAsNumber - 1) * data.limit;
    if (offset !== data.offset) page(offset);
  };
  go.onclick = goToPage;
  pageNumber.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    pageNumber.scrollIntoView?.({ block: "nearest", behavior: "instant" });
    goToPage();
  });
  pageNumber.disabled = go.disabled = data.total === 0;
  jump.append(pageNumber, ...(isEn() ? [] : [node("span", undefined, "页")]));
  const target = node("div", "catalog-page-target");
  target.append(jump, go);
  pagination.append(status, target);
  host.append(pagination);
}
