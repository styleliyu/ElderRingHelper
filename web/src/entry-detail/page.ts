import "./article-sections.css";
// Full articles offer these sections outside the reader preview.
import "./location-reference.css";
import "./quest-flow.css";
import "./quest-steps.css";
import "./encounter.css";
import "./name-lookup.css";
import { ApiClientError, type ApiClient } from "../api/client";
import { isEnchantmentMedium } from "../api/enchantment-medium";
import type { DatasetChoice, DetailSection, EntryDetailResponse, WeaponDetailData } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { datasetShortName } from "../dataset-selection";
import { button as makeButton, element, textLink } from "../dom";
import type { SavedLibrary } from "../saved";
import { mountSavedDetail } from "../saved-detail";
import { mountCraftingView } from "./crafting-view";
import { cookbookSection } from "./cookbook-recipes";
import { revealAcquisition } from "./acquisition-view";
import { citedBaseEntry, isModDiff, publicDiffCoverage, selectDiffKind } from "./diff-view";
import { entryDirectory, focusSection, scrollToEntryTop } from "./directory";
import { aliasKey, copyEntryLink, entryAliases, entryEdition, entryTypeLabel } from "./entry-controls";
import { addNameLookup, type MountNameLookup } from "./name-lookup";
import { mountEntryFeedback } from "./feedback";
import { GUIDE_EXCERPT_ANCHOR, guideLinks, hydrateGuideLinkThumbnails } from "./guide-links";
import { guideProfile } from "./guide-profile";
import { MARKET_OWNER, merchantButton } from "../components/merchant-button";
import { iconProvenance } from "./icon-provenance";
import { guideRoutes } from "./guide-routes";
import { guideLore, withoutGuideLore } from "./guide-lore";
import { replacementLinks } from "./replacements";
import { placeVariants } from "./place-variants";
import { currentSlot } from "./world-reading-view";
import { reopenHomeReadingPair } from "./world-reading";
import { takeReplacementIntent } from "../mod-replacement-intent";
import { mountSkillLinks, type LinkHistory } from "./skill-links";
import { attachSkillTargets } from "./skill-targets";
import { mountWeaponSkillList } from "./weapon-skill-list";
import { mountReadingMentions } from "./reading-mentions";
import { isMentionAnchor } from "./chapter-mentions";
import { attachTopicLinks } from "./topic-links";
import { mountProvidedItems } from "./provided-items";
import { mountEnchantableWeapons } from "./enchantable-weapons";
import { mountQuestPlaces } from "./quest-places";
import { acquisitionMapLink } from "./acquisition-map";
import { mountQuestRewards } from "./quest-rewards";
import type { AcquisitionOrigin } from "../atlas-navigation";
import { mountReader } from "./reader";
import { mountMechanicLinks } from "./mechanic-links";
import { weaponPeers } from "./weapon-peers";
import { mountWeaponEffects } from "./weapon-effects";
import { mountWeaponBossLinks } from "./weapon-boss-links";
import { weaponWorkshop } from "./weapon-workshop";
import { mountModEquipment } from "./mod-equipment";
import { mountShieldAshes } from "./shield-ashes";
import { mountQuestProgress } from "./quest-progress";
import { mountQuestCrossings } from "./quest-crossings";
import { mountQuestItinerary } from "./quest-itinerary";
import { observeQuestLines } from "./quest-lines";
import { enemyDirectoryLink, enemyLocation } from "./enemy-pin";
import { smithingPlanner } from "./smithing";
import { workshopAttributes } from "./workshop-attributes";
import { sendWorkshopStats, takeWorkshopStats, type PlayerStats } from "../player-stats";
import { startTrial, takeTrial } from "../trial-return";
import { elementalWeaponsPanel } from "../elemental-weapons";
import { workshopAffinities } from "./workshop-affinities";
import { planQuery, requestedPlan, workshopPlans, type SavedPlan, type WorkshopPlan } from "./workshop-plans";
import { currentConfig } from "./mechanic-configuration";
import type { PanelHistory } from "../entry-reading";
import { mountWeaponMatrix } from "./weapon-matrix";
import { mountRelationView } from "./relation-view";
import { weaponReference } from "./weapon-reference";
import {
  extractCompactEquipmentSummary,
  hasItemDescription,
  ITEM_DETAIL_KINDS,
  hasDetailContent,
  renderDetailSection,
  renderMechanicBody,
  renderSameNameConfigurations,
} from "./registry";
import { acquisitionRecord, bossMember, datasetComparisonHash, datasetHref, entryHash, setEntryAnchor } from "../router";
import { isComparableType } from "../compare-fields";
import { appendCatalogPeers, catalogNavigation, catalogNotice, catalogOnly, catalogTags, hasAcquisitionTags, relatedEntry, sourceOnlyReading } from "./catalog-reading";
import { entryPicture, hydrateEntryThumbnails } from "../components/entry-image";
import { iconSearchButton } from "../search/icon-dialog";
import { entryLookupButton } from "../search/icon-lookup";
import { multiSimilarIconButton, type MultiIconOptions } from "../search/multi-icon";
import {
  datasetDisplayLabel,
  displayEntryNames,
  isEn,
  localizeAffinity,
  MOD_DIFF_BADGE_LABELS_EN,
  t,
} from "../i18n";
import { revealQuestStage, restoreQuestPosition, type QuestPosition } from "./quest-navigation";
import {
  entryLoading,
  parseDetailState,
  serializeDetailState,
  toDetailRequestQuery,
  type DetailPageState,
} from "./state";
import "./entry-detail.css";
import "./weapon-peers.css";
import "./reading-mentions.css";
import "./remembrance-rewards.css";
import "./provided-items.css";
import "./enchantable-weapons.css";
import "./quest-places.css";

export interface EntryDetailPageOptions {
  api: ApiClient;
  initialDetail?: EntryDetailResponse;
  initialError?: unknown;
  onReady?: (detail: EntryDetailResponse, lookup: MountNameLookup) => void;
  rememberOrigin?: (trigger: HTMLElement) => void;
  canReveal?: () => boolean;
  shouldRestoreReading?: (response: EntryDetailResponse) => boolean;
  retryEntry?: () => boolean;
  onConfiguration?: (detail: EntryDetailResponse, query: URLSearchParams) => void;
  onWorkshopPlan?: (id: string, build: string, plan?: WorkshopPlan) => void;
  dataset?: DatasetChoice;
  selectedDatasets?: string[];
  savedLibrary?: SavedLibrary;
  allDatasets?: Promise<DatasetChoice[]>;
  guide?: DatasetChoice;
  similarAvailable?: Promise<boolean>;
  multiIcon?: MultiIconOptions;
  comparisonAvailable?: Promise<boolean>;
  linksAvailable?: Promise<boolean>;
  questRewardsAvailable?: Promise<boolean>;
  questPlacesAvailable?: Promise<boolean>;
  topicsAvailable?: Promise<boolean | "reading">;
  matrixAvailable?: Promise<boolean>;
  mapAvailable?: Promise<boolean>;
  acquisitionOrigin?: AcquisitionOrigin;
  openItem?: (hash: string, acquisitionId: string, build: string) => void;
  providedItemsAvailable?: Promise<boolean>;
  panelHistory?: (build: string, id: string) => PanelHistory;
  linkHistory?: (build: string, entity: string) => LinkHistory;
  entityId: string;
  query: URLSearchParams;
  navigate: (hash: string, options?: { replace?: boolean }) => void;
  currentUrl: () => string;
  saveEntry?: (id: string, label: string, entryType: string) => HTMLElement;
  compareEntry?: (id: string, label: string, entryType?: string) => HTMLElement;
  entryFeedbackEnabled?: boolean | Promise<boolean>;
  returnEntryHash?: string;
  returnSection?: string;
  returnIndexTitle?: string;
  returnSearchHash?: string;
  returnToSearch?: () => void;
  readQuestPosition?: () => QuestPosition | null;
  writeQuestPosition?: (position: QuestPosition) => void;
  openQuestEntry?: (hash: string) => void;
  returnToQuest?: () => void;
  updateQuestAnchor?: (anchor: string, location?: ReturnType<typeof enemyLocation>) => void;
}

const MOD_DIFF_BADGE_LABELS: Record<string, string> = {
  added: "Mod 新增",
  modified: "Mod 改动",
  unchanged: "已查项未见改动",
  partial: "部分对照",
};

interface DetailWidgetRoots {
  relations?: HTMLElement;
  crafting?: HTMLElement;
  guideSummary?: HTMLElement;
  directory: ReturnType<typeof entryDirectory>;
  sectionsContainer: HTMLElement;
  contentRoot: HTMLElement;
}

function publicChapter(options: EntryDetailPageOptions) {
  const owner = options.api.datasetId;
  const anchors = options.query.getAll("readFrom");
  const anchor = anchors[0];
  if (anchors.length !== 1 || !anchor || !/^section-(?:catalog-navigation|overview|biography|dataset-diff|starting-class|equipment|weapon|armor|spell|acquisition|skill|mechanic|guide-links|evidence)$/.test(anchor)
    || !/^[a-z][a-z0-9-]{0,47}$/.test(owner) || !/^er:[a-z_]+:[a-z0-9.:_-]{1,240}$/i.test(options.entityId)
    || (options.selectedDatasets?.length ?? 1) !== 1) return;
  const prefix = owner === "eldenring" ? "" : "/datasets/" + owner;
  return prefix + "/entries/" + encodeURIComponent(options.entityId) + (isEn() ? "?lang=en" : "") + "#" + anchor;
}

function configureEntryBack(back: HTMLAnchorElement, options: EntryDetailPageOptions) {
  if (!options.acquisitionOrigin && !options.returnEntryHash && !options.returnIndexTitle) {
    const chapter = publicChapter(options);
    if (chapter) {
      back.href = chapter;
      back.textContent = t("← 返回阅读页", "← Back to article");
      return;
    }
  }
  back.href = options.acquisitionOrigin?.hash ?? options.returnEntryHash ?? options.returnSearchHash ?? "#/search";
  if (options.acquisitionOrigin) {
    const from = options.acquisitionOrigin.hash;
    back.textContent = from.startsWith("#/map") ? options.api.datasetId === "eldenring"
      ? t("← 返回地点查询", "← Back to locations") : t("← 返回获取指引", "← Back to acquisition guide")
      : from.startsWith("#/topic/") ? t("← 返回专题", "← Back to topic") : t("← 返回物品来源", "← Back to source");
  } else if (options.returnEntryHash) {
    back.textContent = options.returnSection === "skill_links" ? t("← 返回关联装备", "← Back to equipment")
      : options.returnSection === "skill" ? t("← 返回战技", "← Back to skills")
      : options.returnSection === "mentions" ? t("← 返回正文提及", "← Back to mentions")
      : options.returnSection === "crafting-links" ? t("← 返回制作配方", "← Back to crafting")
      : options.returnSection === "cookbook" ? t("← 返回笔记配方", "← Back to cookbook")
      : t("← 返回上一词条", "← Back to previous entry");
  } else if (options.returnIndexTitle) {
    back.textContent = t("← 返回", "← Back to ") + options.returnIndexTitle;
  }
  back.addEventListener("click", (event) => {
    if (options.returnToSearch && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey && !event.defaultPrevented && event.button === 0) {
      event.preventDefault();
      options.returnToSearch();
    }
  });
}

function renderResponse(
  container: HTMLElement,
  response: EntryDetailResponse,
  datasetId: string,
  actions: Pick<EntryDetailPageOptions, "saveEntry" | "compareEntry" | "guide" | "dataset" | "currentUrl" | "selectedDatasets" | "allDatasets">,
  updateAnchor: (anchor: string) => void,
  settings?: () => ReturnType<typeof currentSlot>,
  enemyMember?: string,
  shareSetup?: () => URLSearchParams | undefined,
  enemyVariant?: string,
): DetailWidgetRoots {
  container.setAttribute("aria-busy", "false");
  const entry = response.entry;
  const catalog = catalogNavigation(response, datasetId);
  const onlyCatalog = catalogOnly(response);
  const attribution = actions.guide?.id === datasetId ? iconProvenance(response, actions.guide) : undefined;
  const profile = actions.guide && !onlyCatalog ? guideProfile(response, actions.guide.id, !!attribution) : null;
  const isCharacter = entry.entity_type === "character" || entry.detail_kind === "character";
  const content = element("div", `entry-detail-content${isCharacter ? " character-detail" : ""}`);
  content.dataset.dataset = datasetId;
  const navBar = element("div", "entry-nav-bar");
  const back = textLink("#/search", t("← 返回检索", "← Back to Search"), "text-link entry-back");
  navBar.append(back);
  const diffSection = actions.guide ? undefined : response.sections.find(section => isModDiff(section, datasetId));
  const diffData = diffSection?.data;
  const citedId = citedBaseEntry(diffSection, datasetId);
  const modDiffStatus = typeof diffData?.status === "string" ? diffData.status : null;
  if (citedId) {
    const jump = textLink(
      datasetHref("eldenring", entryHash(citedId)),
      t("查看本篇引用的原版词条 ↗", "View referenced base game entry ↗"),
      "button button--quiet dataset-jump-link",
    );
    navBar.append(jump);
  }
  const hero = element("header", "entry-heading");
  const titleBlock = element("div", "entry-heading-text");
  hero.append(titleBlock);
  const badges = element("div", "entry-badges");
  const kindLabel = entryTypeLabel(entry.detail_kind, entry.entity_type);
  const dataset = [actions.dataset, actions.guide].find(item => item?.id === datasetId);
  const originName = datasetDisplayLabel(datasetId, dataset?.label, dataset?.label_en);
  const datasetBadgeLabel = datasetId !== "eldenring"
    ? dataset?.mod_collection ? datasetShortName(dataset) : originName
    : entry.is_dlc
      ? t("黄金树幽影", "Shadow of the Erdtree")
      : entry.is_dlc === false
        ? t("游戏本体", "Base Game")
        : t("原版资料", "Base Game");
  badges.append(
    element("span", "detail-tag detail-tag--kind", kindLabel),
    element("span", "detail-tag detail-tag--dataset", datasetBadgeLabel),
  );
  const edition = entryEdition(dataset);
  if (edition) {
    const version = element("span", "entry-edition", edition);
    if (dataset?.mod_collection) version.title = t("按已收录资料整理，适用版本以条目说明为准。", "Curated collection. Check the entry for its applicable version.");
    badges.append(version);
  }
  if (datasetId !== "eldenring" && modDiffStatus && MOD_DIFF_BADGE_LABELS[modDiffStatus]) {
    const diffLabel = isEn() ? (MOD_DIFF_BADGE_LABELS_EN[modDiffStatus] ?? MOD_DIFF_BADGE_LABELS[modDiffStatus]) : MOD_DIFF_BADGE_LABELS[modDiffStatus];
    badges.append(element("span", `detail-tag detail-tag--mod-diff mod-diff-badge--${modDiffStatus}`, diffLabel));
  }
  const { primary: name, secondary: secondaryName } = displayEntryNames(entry.name_zh, entry.name_en);
  const disambigHint = isEn()
    ? (entry.disambiguation_hint_en ?? entry.disambiguation_hint ?? null)
    : (entry.disambiguation_hint ?? null);
  const alternatives = !profile && datasetId === "eldenring" ? placeVariants(response) : undefined;
  if (disambigHint && disambigHint !== alternatives?.currentLabel) {
    badges.append(element("span", "detail-tag detail-tag--location", disambigHint));
  }
  const coverage = diffSection && publicDiffCoverage(diffSection, datasetId);
  if (coverage) badges.append(element("small", "muted dataset-diff-coverage", coverage));
  const heading = element("div", "entry-title");
  heading.append(element("h1", undefined, name));
  titleBlock.append(badges, heading);
  if (secondaryName && aliasKey(secondaryName) !== aliasKey(name)) {
    const secondary = element("p", "entry-name-en", secondaryName);
    secondary.lang = "en";
    heading.append(secondary);
  }
  if (alternatives) titleBlock.append(alternatives.nav);
  if (!actions.guide && datasetId === "eldenring" && (response.mechanic_links?.length || response.starting_gear_links?.length)) {
    const links = element("div", "catalog-peers mechanic-reading");
    const rule = entry.entity_type === "mechanic";
    for (const target of [...response.mechanic_links ?? [], ...response.starting_gear_links ?? []]) {
      let label: string;
      if (target.entity_type === "class") {
        if (rule || !/^er:class:\d+$/.test(target.entity_id)) continue;
        label = target.kind === "starting_spells" ? t("初始法术所属职业", "Starting spell for") : t("初始装备所属职业", "Starting gear for");
      } else {
        if (target.rule_language !== "zh" || target.entity_id === entry.entity_id
          || (target.entity_type === "mechanic") === rule) continue;
        label = rule ? t("相关物品", "Related item") : t("用途与规则", "Rules in Chinese");
      }
      const name = displayEntryNames(target.name_zh, target.name_en).primary;
      const row = relatedEntry(target.entity_id, name);
      row.prepend(element("small", "muted", label));
      links.append(row);
    }
    if (links.childElementCount) titleBlock.append(links);
  }
  const replacements = replacementLinks(
    response, datasetId, actions.selectedDatasets ?? [datasetId], edition, settings, actions.allDatasets,
  );
  if (replacements) titleBlock.append(replacements);
  if (profile?.intro) titleBlock.append(profile.intro);
  const aliases = entryAliases(entry, Boolean(profile));
  if (aliases) titleBlock.append(aliases);
  const compactEquipment = profile ? null : response.sections
    .filter((section) => section.kind === "equipment")
    .map((section) => extractCompactEquipmentSummary(section, entry))
    .find((summary) => summary !== null) ?? null;
  if (compactEquipment?.length) {
    const strip = element("dl", "entry-scalar-strip");
    for (const item of compactEquipment) {
      const pair = element("div", "entry-scalar-strip__item");
      pair.append(element("dt", undefined, item.label), element("dd", undefined, item.value));
      strip.append(pair);
    }
    titleBlock.append(strip);
  }
  const entryActions = element("div", "entry-actions");
  if (actions.saveEntry) entryActions.append(actions.saveEntry(entry.entity_id, name, entry.detail_kind));
  const tools = element("div", "entry-tools");
  tools.hidden = true;
  const more = makeButton(t("更多", "More"), () => {
    tools.hidden = !tools.hidden;
    more.setAttribute("aria-expanded", String(!tools.hidden));
  }, "entry-more");
  more.setAttribute("aria-expanded", "false");
  entryActions.onkeydown = event => {
    if (event.key === "Escape" && !tools.hidden && !entryActions.querySelector("dialog[open]")) {
      event.stopPropagation();
      more.click();
      more.focus();
    }
  };
  const compareType = isComparableType(entry.detail_kind) ? entry.detail_kind : entry.entity_type;
  if ((!actions.guide || (dataset?.mod_collection && response.mod_item)) && actions.compareEntry && isComparableType(compareType)) {
    tools.append(actions.compareEntry(entry.entity_id, name, compareType));
  }
  tools.append(copyEntryLink(datasetId, entry.entity_id, actions.currentUrl, shareSetup));
  entryActions.append(more, tools);
  titleBlock.append(entryActions);
  const picture = entryPicture(response.image, name, datasetId);
  if (picture) {
    if (attribution) picture.append(attribution);
    hero.classList.add("entry-heading--illustrated");
    const media = response.image?.detail;
    if (media && media.width > media.height * 1.2) hero.classList.add("entry-heading--wide");
    hero.append(picture);
  }

  const sections = element("div", "detail-sections");
  if (catalog || onlyCatalog) {
    const index = element("section", "detail-section entry-catalog");
    index.dataset.sectionKind = "overview";
    const title = element("h2", undefined, catalog ? t("按特征查找", "Browse by attribute") : t("继续浏览", "Keep browsing"));
    title.id = "section-catalog-navigation";
    index.append(title);
    if (catalog) {
      const tags = catalogTags(catalog, true);
      if (onlyCatalog) tags.prepend(catalogNotice());
      index.append(tags);
      appendCatalogPeers(index, catalog, true);
    } else index.append(catalogNotice());
    if (onlyCatalog && !catalog?.peers.length) {
      const browse = textLink("#/search", t("浏览其他词条", "Browse other entries"));
      index.append(browse);
    }
    sections.append(index);
  }
  if (!profile && response.remembrance_rewards?.length) {
    const exchange = element("section", "detail-section remembrance-rewards");
    exchange.append(element("h2", undefined, t("追忆兑换记录", "Remembrance Exchange")));
    const list = element("ul");
    for (const reward of response.remembrance_rewards) {
      const item = element("li");
      const rewardNames = displayEntryNames(reward.name_zh, reward.name_en);
      const link = textLink(entryHash(reward.entity_id), rewardNames.primary || t("查看奖励", "View reward"));
      item.append(link);
      if (rewardNames.secondary) item.append(element("span", "entry-name-en", ` ${rewardNames.secondary}`));
      if (reward.note) item.append(element('p', 'muted', reward.note));
      list.append(item);
    }
    exchange.append(list); sections.append(exchange);
  }
  if (!profile && response.same_name_configurations && response.same_name_configurations.length > 1) {
    sections.append(renderSameNameConfigurations(response.same_name_configurations, entry.entity_id));
  }
  const widgets: Pick<DetailWidgetRoots, "relations" | "crafting"> = {};
  const priority: Record<string, number> = isCharacter
    ? { biography: 0, questline: 1, dialogue_archive: 2, geography: 3, dataset_diff: 4, evidence: 10 }
    : { mechanic: 0, starting_class: 0, weapon: 1, armor: 1, equipment: 1, spell: 1, enemy: 1,
      acquisition: 2, skill: 3, drops: 3, overview: 4, geography: 5, dataset_diff: 6, evidence: 10 };

  if (profile && actions.guide) {
    content.classList.add("entry-detail-content--guide");
    const routes = guideRoutes(response, datasetId, actions.selectedDatasets ?? [datasetId]);
    if (routes) profile.overview.insertBefore(routes, profile.overview.querySelector(":scope > .guide-sources"));
    const lore = guideLore(response, datasetId);
    if (lore) profile.overview.insertBefore(lore, profile.overview.querySelector(":scope > .guide-sources"));
    const sources = profile.overview.querySelectorAll<HTMLDetailsElement>("details.guide-sources");
    if (sources.length === 1) sources[0]!.id = "section-evidence";
    sections.append(profile.overview);
    const related = guideLinks(lore ? withoutGuideLore(response, datasetId) : response, actions.guide.id, () => {
      focusSection(profile.excerpt);
      updateAnchor(GUIDE_EXCERPT_ANCHOR);
    });
    if (related) {
      sections.classList.add("detail-sections--linked");
      sections.append(related);
    }
  }
  const orderedSections = actions.guide ? [] : [...response.sections].sort((a, b) => (priority[a.kind] ?? 5) - (priority[b.kind] ?? 5));
  const deferredEvidence: HTMLElement[] = [];
  for (const section of orderedSections) {
    if (datasetId === "eldenring" && section.kind === "dataset_diff") continue;
    if (section.kind === "acquisition" && section.availability === "no_data" && hasAcquisitionTags(catalog)) continue;
    if (section.kind === "equipment" && compactEquipment) continue;
    const keepUnconfirmedAcquisition =
      section.kind === "acquisition"
      && ITEM_DETAIL_KINDS.has(entry.detail_kind)
      && ["no_data", "available", "partial"].includes(section.availability);
    if (!hasDetailContent(section, entry, response.sections, datasetId) && !keepUnconfirmedAcquisition) continue;
    if (section.kind === "relationship_summary") continue;
    if (section.kind === "overview" && !hasItemDescription(section, entry, response.sections)) continue;
    const rendered = renderDetailSection(section, entry, response.sections, datasetId, enemyMember, enemyVariant);
    if (section.kind === "questline") {
      mountQuestProgress(rendered, datasetId, response, dataset);
      if (dataset) mountQuestItinerary(rendered, response, dataset);
    }
    if (section.kind === "geography" && rendered.childElementCount === 1) continue;
    if (isCharacter && section.kind === "evidence") deferredEvidence.push(rendered);
    else sections.append(rendered);
  }
  if (!actions.guide && response.links.relations && response.sections.some(section =>
    section.kind === "relationship_summary" && section.availability !== "not_applicable"
    && (entry.entity_type !== "boss" || section.availability === "available"))) {
    widgets.relations = element("div", "detail-widget-root");
    widgets.relations.dataset.widget = "relations";
    const disclosure = element("details", "detail-section detail-disclosure");
    disclosure.append(element("summary", undefined, t("人物关系", "Relationships")), widgets.relations);
    sections.append(disclosure);
  }
  if (!actions.guide && response.links.crafting) {
    widgets.crafting = element("div", "detail-widget-root");
    widgets.crafting.dataset.widget = "crafting";
    sections.insertBefore(widgets.crafting, sections.querySelector(':scope > [data-section-kind="evidence"]'));
  }

  sections.append(...deferredEvidence);
  if (!actions.guide && !compactEquipment && !entry.description?.trim()
    && !sections.querySelector(':scope > :not([data-section-kind="evidence"])')) {
    titleBlock.classList.add("entry-heading-text--sources-only");
  }
  const acquisition = sections.querySelector('[data-section-kind="acquisition"]');
  const places = sections.querySelector('[data-section-kind="geography"]');
  const related = places?.querySelector('[data-relation="location"]');
  if (acquisition && places && related) {
    acquisition.append(related);
    if (places.childElementCount === 1) places.remove();
  }
  const directory = entryDirectory(updateAnchor);
  const sectionsNav = directory.nav;
  const jumpLabels: Record<string, string> = isEn()
    ? {
      starting_class: "Class Guide", mechanic: "Mechanics", overview: "Description", equipment: "Equipment", weapon: "Weapon Stats",
      armor: "Armor Stats", spell: "Spell Stats", skill: "Skill", enemy: "Enemy Stats", drops: "Drops",
      acquisition: "Acquisition", geography: "Locations", dataset_diff: "Mod Diff", biography: "Biography",
      questline: "Questline", dialogue_archive: "Dialogue", evidence: "Sources",
    }
    : {
      starting_class: "职业属性与导引", mechanic: "机制规则", overview: "说明", equipment: "装备效果", weapon: "武器数值", armor: "防具数值", spell: "法术需求",
      skill: "战技", enemy: "敌人数值", drops: "掉落", acquisition: "获取", geography: "地点",
      dataset_diff: "差异对照", biography: "人物资料", questline: "支线", dialogue_archive: "人物对白", evidence: "来源",
    };
  if (entry.entity_type === "shield") jumpLabels.weapon = t("盾牌数值", "Shield Stats");
  const equipment = response.sections.find(s => s.kind === "weapon")?.data as WeaponDetailData | undefined;
  if (entry.entity_type === "weapon" && ((equipment?.available_upgrade_levels?.length ?? 0) > 1
    || (equipment?.available_affinities?.length ?? 0) > 1 || (response.weapon_affinities?.variants.length ?? 0) > 1)) {
    jumpLabels.weapon = t("武器工坊", "Weapon Stats");
    const title = sections.querySelector('[data-section-kind="weapon"] > h2');
    if (title) title.textContent = jumpLabels.weapon;
  }
  if (catalog || onlyCatalog) jumpLabels.overview = t("目录", "Catalog");
  if (profile) {
    jumpLabels.overview = profile?.overview.querySelector("h2")?.textContent || t("玩法要点", "Gameplay");
    jumpLabels.guide_links = sections.querySelector(".guide-links h2")?.textContent || t("相关词条", "Related entries");
  }
  // Equip every non-<details> detail section with a lightweight collapse/expand header toggle.
  for (const section of sections.children) {
    if (!(section instanceof HTMLElement)) continue;
    if (section instanceof HTMLDetailsElement) continue;
    if (!section.classList.contains("detail-section") || !section.dataset.sectionKind) continue;
    const heading = section.querySelector<HTMLElement>(":scope > h2");
    if (!heading) continue;
    const header = element("div", "detail-section__header");
    heading.replaceWith(header);
    header.append(heading);
    const controls = element("div", "detail-section__controls");
    const toggle = element("button", "section-collapse-toggle");
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", "true");
    toggle.setAttribute("aria-label", isEn() ? `Collapse ${heading.textContent ?? "section"}` : `收起${heading.textContent ?? "板块"}`);
    toggle.textContent = t("收起", "Collapse");
    toggle.addEventListener("click", () => {
      const collapsed = section.classList.toggle("detail-section--collapsed");
      toggle.setAttribute("aria-expanded", String(!collapsed));
      toggle.textContent = collapsed ? t("展开", "Expand") : t("收起", "Collapse");
      toggle.setAttribute(
        "aria-label",
        collapsed
          ? (isEn() ? `Expand ${heading.textContent ?? "section"}` : `展开${heading.textContent ?? "板块"}`)
          : (isEn() ? `Collapse ${heading.textContent ?? "section"}` : `收起${heading.textContent ?? "板块"}`),
      );
    });
    controls.append(toggle);
    header.append(controls);
  }

  for (const section of sections.children) {
    if (!(section instanceof HTMLElement)) continue;
    // Never pre-insert "制作关系" into the TOC before crafting availability is confirmed;
    // mountCraftingView dynamically appends the anchor only when recipes actually exist.
    const label = jumpLabels[section.dataset.sectionKind ?? ""]
      ?? (section.querySelector('[data-widget="relations"]') ? t("人物关系", "Relationships") : undefined);
    if (!label) continue;
    directory.add(section, section.dataset.sectionKind ?? "relations", label);
  }
  content.append(navBar, hero);
  if (sectionsNav.childElementCount > 1) {
    if (profile) navBar.append(sectionsNav);
    else content.append(sectionsNav);
  }
  content.append(sections);
  container.replaceChildren(content);
  const summary = profile?.intro ?? profile?.overview.querySelector<HTMLElement>(":scope > p.detail-description");
  return {
    ...widgets,
    guideSummary: summary && !summary.childElementCount && response.mod_item
      && summary.textContent === t(response.mod_item.summary_zh, response.mod_item.summary_en).trim() ? summary : undefined,
    directory,
    sectionsContainer: sections,
    contentRoot: content,
  };
}

function errorCopy(error: unknown): { title: string; message: string } {
  if (error instanceof ApiClientError) {
    if (error.status === 404 || error.code === "not_found") {
      return {
        title: t("没有找到这个词条", "Entry Not Found"),
        message: t("它可能已改名、不在当前资料范围内，或链接不完整。", "It may not exist in this dataset or the link is incomplete."),
      };
    }
    if (error.status === 422) {
      return { title: t("资料条件无法使用", "Invalid Parameters"), message: t("请刷新页面后重试。", "Refresh the page and try again.") };
    }
    if (error.kind === "timeout") return { title: t("加载时间过长", "Request Timed Out"), message: t("资料库没有及时响应，请稍后重试。", "The knowledge base took too long to respond.") };
    if (error.kind === "network") return { title: t("无法连接资料库", "Connection Error"), message: t("请检查网络后重试。", "Check your network connection and retry.") };
  }
  return { title: t("详情加载失败", "Failed to Load Details"), message: t("请重试。", "Please try again.") };
}

// A long column must scroll to its last line before it can stay beside the other one.
function followReadingColumns(sections: HTMLElement, signal: AbortSignal) {
  if (typeof ResizeObserver === "undefined" || sections.closest(".entry-detail-content--guide")) return;
  const first = sections.firstElementChild;
  if (first?.matches('[data-section-kind="weapon"], [data-section-kind="armor"]')) {
    const chapters: Element[] = [];
    let next = first.nextElementSibling;
    while (next?.matches('[data-section-kind="acquisition"], [data-section-kind="skill"], [data-section-kind="overview"]')) {
      chapters.push(next);
      next = next.nextElementSibling;
    }
    // One short source beside a whole stat sheet leaves most of the second column empty.
    if (chapters.length < 2) return;
    const stack = element("div", first.matches('[data-section-kind="weapon"]') ? "weapon-reading" : "armor-reading");
    stack.append(...chapters);
    first.after(stack);
  } else if (!first?.matches('[data-section-kind="acquisition"]:has(.acquisition-list--single, .acquisition-unconfirmed)')
    || !first.nextElementSibling?.matches('[data-section-kind="overview"]')) return;
  const resize = new ResizeObserver(entries => {
    for (const { target } of entries) {
      if (target instanceof HTMLElement) target.style.setProperty("--reading-height", target.offsetHeight + "px");
    }
  });
  for (const item of [...sections.children].slice(0, 2)) {
    // Each sticky section stops at its own column, before sources and later chapters.
    const column = element("div", "reading-column");
    item.replaceWith(column);
    column.append(item);
    resize.observe(item);
  }
  signal.addEventListener("abort", () => resize.disconnect(), { once: true });
}

export function mountEntryDetailPage(container: HTMLElement, options: EntryDetailPageOptions): () => void {
  const state = parseDetailState(options.query);
  const pageQuery = new URLSearchParams(options.query);
  for (const key of ["version", "context", "upgrade", "upgrade_level", "affinity"]) pageQuery.delete(key);
  if (state.context) pageQuery.set("context", state.context);
  let currentEntityId = options.entityId;
  const setConfig = (query: URLSearchParams, affinity: string, level: number | null): void => {
    if (affinity) query.set("affinity", affinity);
    else query.delete("affinity");
    if (level !== null && level >= 0) query.set("upgrade", String(level));
    else query.delete("upgrade");
  };
  const updateAnchor = (anchor: string, location?: ReturnType<typeof enemyLocation>): void => {
    setEntryAnchor(pageQuery, anchor);
    if (location) for (const [key, value] of Object.entries(location)) pageQuery.set(key, value);
    options.updateQuestAnchor?.(anchor, location);
  };
  let disposed = false;
  let requestController: AbortController | null = null;
  let statRefreshController: AbortController | null = null;
  let disposeWidgets: (() => void) | null = null;
  let requestSequence = 0;
  let renderedResponse: EntryDetailResponse | null = null;
  let activeStage: string | null = null;
  let restoringQuest = false;
  let positionTimer: ReturnType<typeof setTimeout> | null = null;
  const saveQuestPosition = (): void => {
    const disclosure = container.querySelector<HTMLDetailsElement>("details[data-section-kind=questline]");
    if (!renderedResponse || !disclosure || disposed || restoringQuest) return;
    const focus = document.activeElement instanceof HTMLElement && disclosure.contains(document.activeElement) ? document.activeElement : null;
    options.writeQuestPosition?.({
      entityId: options.entityId, buildId: renderedResponse.build_id,
      dataVersion: renderedResponse.data_version ?? null, profile: renderedResponse.profile,
      open: disclosure.open, stage: activeStage, focusId: focus?.id || null, scrollY: window.scrollY,
    });
  };
  const scrollPosition = (): void => {
    if (container.querySelector<HTMLDetailsElement>("details[data-section-kind=questline]")?.open) {
      const stages = [...container.querySelectorAll<HTMLElement>(".questline-stage")];
      const top = stages[0] ? Number.parseFloat(getComputedStyle(stages[0]).scrollMarginTop) || 0 : 0;
      const closest = stages.filter((stage) => stage.getBoundingClientRect().top <= top + 1).at(-1) ?? stages[0];
      if (closest) activeStage = closest.id;
    }
    // Smooth scrolling fires every frame. Bound history writes so browser
    // navigation throttling cannot suppress the next entity jump.
    if (positionTimer === null) positionTimer = setTimeout(() => {
      positionTimer = null;
      saveQuestPosition();
    }, 200);
  };
  const questClick = (event: MouseEvent): void => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.defaultPrevented) return;
    const target = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a") : null;
    if (!target || !container.contains(target)) return;
    if (target.dataset.questAnchor) {
      event.preventDefault();
      activeStage = target.dataset.questAnchor;
      const source = target.closest(".quest-branches")?.closest<HTMLElement>(".questline-stage");
      const origin = source && renderedResponse ? { source, entry: renderedResponse.entry } : undefined;
      if (revealQuestStage(container, activeStage, origin)) {
        // Keep a stable link without adding one history item per directory click.
        updateAnchor(activeStage);
        saveQuestPosition();
      }
    } else if (target.classList.contains("questline-link")) {
      if (target.id && target !== document.activeElement) target.focus({ preventScroll: true });
      activeStage = target.closest<HTMLElement>(".questline-stage")?.id ?? activeStage;
      saveQuestPosition();
      if (options.openQuestEntry) {
        event.preventDefault();
        if (target.closest(".questline-stage")) options.rememberOrigin?.(target);
        options.openQuestEntry(target.hash);
      }
    }
  };
  container.addEventListener("click", questClick);
  container.addEventListener("toggle", saveQuestPosition, true);
  container.addEventListener("focusin", saveQuestPosition);
  window.addEventListener("scroll", scrollPosition, { passive: true });
  const updateQuery = (updates: Record<string, string | null>): void => {
    for (const [key, value] of Object.entries(updates)) {
      if (value === null || value === "") pageQuery.delete(key);
      else pageQuery.set(key, value);
    }
    const suffix = pageQuery.size ? `?${pageQuery.toString()}` : "";
    options.navigate(entryHash(currentEntityId) + suffix);
  };

  const run = async (next: DetailPageState): Promise<void> => {
    requestController?.abort();
    disposeWidgets?.();
    disposeWidgets = null;
    const controller = new AbortController();
    requestController = controller;
    const owner = options.api.datasetId;
    const sequence = ++requestSequence;
    const active = () => !disposed && !controller.signal.aborted && sequence === requestSequence && options.api.datasetId === owner;
    container.setAttribute("aria-busy", "true");
    if (sequence > 1 || !options.initialDetail) container.replaceChildren(createStatePanel(entryLoading()));
    try {
      if (sequence === 1 && "initialError" in options) throw options.initialError;
      const initialQuery = toDetailRequestQuery(next);
      const response = (sequence === 1 ? options.initialDetail : undefined) ?? await options.api.entryDetail<EntryDetailResponse>(
        options.entityId,
        initialQuery,
        controller.signal,
      );
      if (!active()) return;
      if (response.schema_version !== "entry-detail-v1" || response.status !== "found" || !response.entry) {
        throw new Error("Unexpected entry detail response");
      }
      if (!options.guide && response.entry.detail_kind === "skill") {
        const section = response.sections.find((item) => item.kind === "skill");
        const records = Array.isArray(section?.data?.records) ? section.data.records : [];
        const first = records[0] as { canonical_target?: unknown } | undefined;
        if (typeof first?.canonical_target === "string" && first.canonical_target.startsWith("er:weapon:")) {
          const [entityId, anchor] = first.canonical_target.split("#", 2);
          options.navigate(
            `${entryHash(entityId ?? first.canonical_target)}${anchor ? `?anchor=${encodeURIComponent(anchor)}` : ""}`,
            { replace: true },
          );
          return;
        }
      }
      const canonicalId = response.entry.entity_id;
      const views = options.panelHistory?.(response.build_id, canonicalId);
      currentEntityId = canonicalId;
      const weaponSec = response.sections.find((item) => item.kind === "weapon");
      const weaponData = weaponSec?.data as WeaponDetailData | undefined;
      const activeStat = weaponData?.stats?.[0];
      const activeAffinity = activeStat?.affinity ?? state.affinity ?? "";
      const activeUpgrade = activeStat?.upgrade_level ?? state.upgradeLevel ?? 0;
      if (weaponData && (canonicalId !== options.entityId || next.affinity || next.upgradeLevel !== null)) {
        setConfig(pageQuery, activeAffinity, activeUpgrade);
      }

      const replaceEntryQuery = (query: URLSearchParams) => {
        const suffix = query.toString();
        window.history.replaceState(
          window.history.state,
          "",
          `${window.location.pathname}${window.location.search}${entryHash(canonicalId)}${suffix ? `?${suffix}` : ""}`,
        );
      };
      // Smoothly normalize URL in place when a legacy variant URL resolved onto its canonical weapon.
      if (canonicalId !== options.entityId && typeof window !== "undefined") {
        setEntryAnchor(pageQuery, pageQuery.get("anchor") ?? undefined);
        replaceEntryQuery(pageQuery);
      }

      let weaponEffects: ReturnType<typeof mountWeaponEffects>;
      let shieldAshes: ReturnType<typeof mountShieldAshes> | undefined;
      const widgetRoots = renderResponse(container, response, options.api.datasetId ?? "eldenring", options, updateAnchor,
        activeStat && (() => currentSlot(pageQuery)),
        canonicalId === options.entityId && options.api.datasetId === "eldenring" ? bossMember(pageQuery, response.build_id) : undefined,
        () => weaponEffects?.share() ?? shieldAshes?.share(), pageQuery.get("variant") ?? undefined);
      if (pageQuery.get("anchor") === "section-dataset-diff" && pageQuery.getAll("diff_kind").length === 1
        && pageQuery.getAll("anchor").length === 1 && canonicalId === options.entityId) {
        selectDiffKind(widgetRoots.contentRoot, pageQuery.get("diff_kind"));
      }
      widgetRoots.contentRoot.append(backToTop);
      const modEquipment = owner && owner !== "eldenring" ? mountModEquipment(widgetRoots.contentRoot, {
        api: options.api, detail: response, signal: controller.signal,
        book: options.allDatasets?.then(books => books.find(b => b.id === owner)) ?? options.dataset,
      }) : undefined;
      let player: ReturnType<typeof workshopAttributes> | undefined;
      const trialIdentity = (stat: typeof activeStat) => {
        const config = currentConfig(canonicalId, stat);
        if (config && options.api.datasetId === "eldenring" && options.api.localReader?.()) {
          return JSON.stringify([response.build_id, response.data_version, config, options.selectedDatasets]);
        }
      };
      const tryEquipment = (id = canonicalId, mode?: "pve" | "pvp",
        hand?: { stat: typeof activeStat; points?: PlayerStats }) => {
        if (!active()) return;
        const params = new URLSearchParams({ try: id, edition: response.build_id });
        if (mode) params.set("mode", mode);
        const hash = "#/saved?" + params;
        if (player && hand) {
          const signature = trialIdentity(hand.stat);
          if (signature) startTrial(options.api, hash, signature, player.capture());
          if (hand.points) sendWorkshopStats(options.api, hand.points, hash);
        }
        options.navigate(hash);
      };
      if (owner === "eldenring" && !options.guide && response.profile === "local-full"
          && ["armor", "talisman"].includes(response.entry.entity_type) && options.api.localReader?.()) {
        void import("./wearable").then(({ mountWearable }) => {
          if (!active()) return;
          return mountWearable(widgetRoots.contentRoot, {
            api: options.api, detail: response, signal: controller.signal, selected: options.selectedDatasets,
            book: options.allDatasets?.then(books => books.find(b => b.id === owner)) ?? options.dataset,
            tryOn: tryEquipment,
          });
        }).catch(() => undefined);
      }
      observeQuestLines(widgetRoots.sectionsContainer, controller.signal);
      followReadingColumns(widgetRoots.sectionsContainer, controller.signal);
      if (!options.guide && canonicalId === options.entityId && pageQuery.has("skill")) {
        attachSkillTargets(widgetRoots.sectionsContainer, response, pageQuery);
      }
      if (!options.guide) mountWeaponSkillList(widgetRoots.sectionsContainer, {
        api: options.api, detail: response, signal: controller.signal, linksAvailable: options.linksAvailable, history: views,
      });
      const mechanicLinks = !options.guide ? mountMechanicLinks(widgetRoots.contentRoot, {
        matrixAvailable: options.matrixAvailable,
        api: options.api, detail: response, signal: controller.signal, linksAvailable: options.linksAvailable, query: pageQuery,
      }) : undefined;
      let reference: ReturnType<typeof weaponReference> = null;
      let elementList: ReturnType<typeof elementalWeaponsPanel>;
      let reviewAffinities: ReturnType<typeof workshopAffinities> | undefined;
      const navigation = history.state?.p10Navigation;
      let planReady: ReturnType<typeof workshopPlans> | undefined;
      const syncPlan = (plan?: WorkshopPlan) => {
        planReady?.(plan);
        if (!active() || navigation !== history.state?.p10Navigation) return;
        mechanicLinks?.plan(plan);
        if (plan && (plan.ash || plan.coating || pageQuery.has("setup"))) {
          const before = pageQuery.toString();
          for (const key of ["setup", "ash", "coating"]) pageQuery.delete(key);
          if (plan.ash || plan.coating) {
            for (const [key, value] of planQuery(plan, response.build_id)) pageQuery.set(key, value);
          }
          if (before !== pageQuery.toString()) replaceEntryQuery(pageQuery);
        }
        options.onWorkshopPlan?.(canonicalId, response.build_id, plan);
      };
      weaponEffects = !options.guide ? mountWeaponEffects(widgetRoots.contentRoot, {
        api: options.api, detail: response, signal: controller.signal,
        views, query: canonicalId === options.entityId ? options.query : undefined,
        onPlan: syncPlan,
        preview: stats => reference?.update(stats),
        gains: (gains, next, investment, casting) => player?.showGains(gains, next, investment, casting),
        affinities: state => reviewAffinities?.(state),
        bossLinks: mountWeaponBossLinks(widgetRoots.contentRoot, {
          api: options.api, detail: response, signal: controller.signal, selected: options.selectedDatasets,
        }),
        requirements: (participating, spell, grip, limit) => player?.setRequirements(participating, spell, grip, limit),
        linksAvailable: options.linksAvailable, matrixAvailable: options.matrixAvailable,
      }) : undefined;
      const guideMentions = options.guide?.capabilities?.guide_mentions === true
        && options.guide.id === options.api.datasetId && options.guide.id.endsWith("-guide")
        && response.profile === "local-full" && !!response.mod_item;
      if (!options.guide || guideMentions || widgetRoots.sectionsContainer.querySelector(".entry-catalog .catalog-peers")) {
        const guideName = options.guide && options.guide.id === options.api.datasetId ? datasetShortName(options.guide) : undefined;
        mountReader(container, widgetRoots.contentRoot, options.api, response, controller.signal,
          options.rememberOrigin, guideName, options.linksAvailable, options.matrixAvailable);
      }
      const revealLate = (id: string) => {
        if (pageQuery.get("anchor") === id && !controller.signal.aborted && (options.canReveal?.() ?? true)) {
          widgetRoots.directory.reveal(id);
        }
      };
      const attachLinks = (section: HTMLElement, kind: string, label: string, after?: HTMLElement | null) => {
        const { sectionsContainer, directory, contentRoot } = widgetRoots;
        const evidence = sectionsContainer.querySelector(':scope > [data-section-kind="evidence"]');
        if (after) after.after(section);
        else sectionsContainer.insertBefore(section, evidence);
        directory.add(section, kind, label);
        if (!directory.nav.isConnected && directory.nav.childElementCount > 1) {
          if (guideMentions) contentRoot.querySelector(".entry-nav-bar")?.append(directory.nav);
          else contentRoot.insertBefore(directory.nav, sectionsContainer);
        }
        revealLate(section.id);
      };
      if (!options.guide && options.api.datasetId === "eldenring" && response.entry.subcategory === "items.cookbooks") {
        void options.linksAvailable?.then(async allowed => {
          if (!allowed || !active()) return;
          const section = await cookbookSection(options.api, response, controller.signal, views);
          if (section && active()) attachLinks(section, "cookbook", "笔记配方");
        }).catch(() => undefined);
      }
      const highlight = isMentionAnchor(pageQuery.get("anchor")) ? pageQuery.get("mention") : null;
      if (guideMentions || (!options.guide && !options.api.datasetId?.endsWith("-guide") && response.profile === "local-full")) {
        void (guideMentions ? Promise.resolve(true) : options.linksAvailable)?.then(available => {
          if (!available || controller.signal.aborted || !options.api.readingMentions) return;
          return mountReadingMentions({
            api: options.api, entityId: response.entry.entity_id, build: response.build_id,
            sections: widgetRoots.sectionsContainer, signal: controller.signal, history: views,
            highlight, anchor: pageQuery.get("anchor"), guideSummary: widgetRoots.guideSummary, canReveal: options.canReveal,
            attach: section => attachLinks(section, "mentions", t("正文提及", "Mentions")),
          });
        }).catch(() => { /* Keep the unlinked description when optional navigation is offline. */ });
      }
      if (!options.guide && ["skill", "ash_of_war"].includes(response.entry.entity_type)) {
        void options.linksAvailable?.then(available => {
          if (!available || disposed || controller.signal.aborted) return;
          mountSkillLinks({
            api: options.api, detail: response, signal: controller.signal,
            history: options.linkHistory?.(response.build_id, canonicalId),
            attach: section => attachLinks(section, "skill_links", t("关联装备", "Linked equipment")),
          });
        });
      }
      const actions = widgetRoots.contentRoot.querySelector<HTMLElement>(".entry-tools");
      if (options.api.datasetId === MARKET_OWNER) {
        const stock = widgetRoots.contentRoot.querySelector(".guide-stock");
        const purchase = response.mod_item?.facts.some(f => {
          const heading = /^商店货源( [1-9]\d*)?$/u.exec(f.label_zh);
          return heading && f.label_en === "Shop" + (heading[1] ?? "");
        });
        if (stock || purchase) {
          const button = merchantButton({
            selected: options.selectedDatasets ?? [MARKET_OWNER], signal: controller.signal,
            detailBuild: response.build_id, load: options.api.merchantStock.bind(options.api),
            ...(stock ? { shop: canonicalId } : {
              query: displayEntryNames(response.entry.name_zh, response.entry.name_en).primary,
            }),
          });
          if (stock) stock.before(button);
          else actions?.append(button);
        }
      }
      if (actions && options.savedLibrary && options.saveEntry) {
        mountSavedDetail(actions.closest<HTMLElement>(".entry-actions")!, options.savedLibrary, options.api.datasetId ?? "eldenring", canonicalId, controller.signal);
      }
      // Both the article and the library picker must read the last confirmed configuration.
      const weaponSectionEl = container.querySelector<HTMLElement>('[data-section-kind="weapon"]');
      const readers = new Set<HTMLButtonElement>();
      const currentDetail = { ...response };
      const mountLookup: MountNameLookup = (host, choices, selected, signal, replacement) => {
        const button = addNameLookup(host, response.entry, options.api, choices, selected, signal,
          () => ({ detail: currentDetail, query: new URLSearchParams(pageQuery) }), replacement);
        if (button) {
          button.disabled = weaponSectionEl?.getAttribute("aria-busy") === "true";
          readers.add(button);
          signal.addEventListener("abort", () => readers.delete(button), { once: true });
        }
        return button;
      };
      void options.allDatasets?.then(datasets => {
        if (!active()) return;
        const book = datasets.find(item => item.id === options.api.datasetId);
        const sparse = widgetRoots.contentRoot.querySelector(".entry-heading-text--sources-only");
        if (book && sparse) {
          const reading = sourceOnlyReading(response, book);
          if (reading) sparse.append(reading);
        }
        if (book && book.id === "eldenring") {
          for (const section of widgetRoots.contentRoot.querySelectorAll<HTMLElement>(".quest-reading")) {
            mountQuestProgress(section, book.id, response, book);
            mountQuestItinerary(section, response, book);
            void mountQuestCrossings(section, response, book, options.api, controller.signal).then(() => {
              if (!active() || !restored || !questPosition?.open || !questPosition.focusId
                || !(options.canReveal?.() ?? true)) return;
              const target = document.getElementById(questPosition.focusId);
              if (target && section.contains(target) && target.matches(".quest-crossings a, .questline-link[id*='-person-']")) {
                restoreQuestPosition(container, response, questPosition);
              }
            });
          }
        }
        if (book && book.id !== "eldenring" && response.entry.entity_type === "mechanic") {
          void import("./mod-rules").then(({ mountModRules }) => {
            if (active()) return mountModRules({
              api: options.api, book, detail: response, content: widgetRoots.contentRoot, signal: controller.signal,
            });
          }).catch(() => {});
        }
        const peerHost = widgetRoots.contentRoot.querySelector('[data-section-kind="weapon"], .guide-profile');
        if (peerHost && book && ["weapon", "shield"].includes(response.entry.entity_type)) {
          void Promise.resolve().then(() => {
            if (!active()) return;
            const peers = weaponPeers({
              api: options.api, book, detail: response, query: pageQuery,
              selected: options.selectedDatasets, signal: controller.signal,
            });
            if (peers) peerHost.append(peers);
          }).catch(() => { /* Keep the current weapon available if comparison setup fails. */ });
        }
        const reverse = entryLookupButton(options.api, book, currentDetail, controller.signal, widgetRoots.contentRoot);
        if (reverse) {
          reverse.disabled = weaponSectionEl?.getAttribute("aria-busy") === "true";
          readers.add(reverse);
          widgetRoots.contentRoot.querySelector(".entry-nav-bar")?.append(reverse);
        }
        const badges = widgetRoots.contentRoot.querySelector<HTMLElement>(".entry-badges");
        if (badges && !badges.querySelector(".entry-edition")) {
          const edition = entryEdition(book);
          if (edition) badges.append(element("span", "entry-edition", edition));
        }
        if (actions?.parentElement) {
          const ids = options.selectedDatasets ?? [options.api.datasetId];
          const replacement = takeReplacementIntent(options.api, response, datasets, ids);
          const trigger = mountLookup(actions.parentElement, datasets, ids, controller.signal,
            replacement && { ...replacement, once: true });
          if (trigger) actions.parentElement.querySelector(".entry-more")?.before(trigger);
          if (replacement && trigger && !trigger.disabled) trigger.click();
          else reopenHomeReadingPair(trigger, options.api, response, datasets, ids, controller.signal);
        }
      });
      const comparison = textLink(
        datasetComparisonHash(canonicalId, serializeDetailState(weaponData ? parseDetailState(pageQuery) : next)),
        t("跨库对照", "Compare Versions"),
        "button button--secondary dataset-comparison-link",
      );
      void options.comparisonAvailable?.then(available => {
        if (!available || !active()) return;
        container.querySelector(".entry-nav-bar")?.append(comparison);
      });
      if (response.image && (!options.guide || options.guide.mod_collection?.illustrated)) {
        if (options.multiIcon) {
          const button = multiSimilarIconButton(options.multiIcon, response, controller.signal);
          if (button) actions?.append(button);
        } else {
          void options.similarAvailable?.then(available => {
            if (!available || !active()) return;
            const button = iconSearchButton(options.api.iconSearch.bind(options.api), options.api.datasetId,
              () => ({ entity_id: canonicalId }), true, controller.signal, { api: options.api, source: response });
            actions?.append(button);
          });
        }
      }
      const subLinkTargets: { entityId: string; host: HTMLElement; label: string }[] = [];
      const fallbackSkills: typeof subLinkTargets = [];
      for (const link of container.querySelectorAll<HTMLAnchorElement>('.detail-sections a[href^="#/entry/"]')) {
        if (link.matches(".questline-link, .mod-fact__target") || link.closest(".questline-stage, .guide-link__evidence")) continue;
        if (link.closest(".guide-links")) continue;
        const match = link.getAttribute("href")?.match(/^#\/entry\/([^?#]+)/);
        if (!match) continue;
        const targetId = decodeURIComponent(match[1]!);
        if (targetId === response.entry.entity_id) continue;
        const targets = link.closest(".skill-candidates-disclosure") ? fallbackSkills : subLinkTargets;
        targets.push({ entityId: targetId, host: link, label: link.textContent?.trim() ?? targetId });
      }
      hydrateEntryThumbnails(subLinkTargets, options.api, controller.signal, response.build_id);
      if (fallbackSkills.length) {
        // The paged weapon list owns its current cards once access has been resolved.
        void Promise.resolve(options.linksAvailable).catch(() => false).then(() => {
          if (!active()) return;
          const visible = fallbackSkills.filter(row => row.host.isConnected && !row.host.closest(".weapon-skills"));
          hydrateEntryThumbnails(visible, options.api, controller.signal, response.build_id);
        });
      }
      if (options.guide?.mod_collection?.illustrated) {
        hydrateGuideLinkThumbnails(container, options.api, controller.signal, response.build_id);
      }

      // Helper to embed a compact toolbar right-aligned inside a detail-section's header row,
      // keeping the collapse toggle aligned at the far right when present.
      const ensureSectionControls = (sectionEl: HTMLElement): HTMLElement => {
        let header = sectionEl.querySelector<HTMLElement>(":scope > .detail-section__header");
        if (!header) {
          header = element("div", "detail-section__header");
          const heading = sectionEl.querySelector(":scope > h2");
          if (heading) {
            heading.replaceWith(header);
            header.append(heading);
          } else {
            sectionEl.prepend(header);
          }
        }
        let controls = header.querySelector<HTMLElement>(":scope > .detail-section__controls");
        if (!controls) {
          controls = element("div", "detail-section__controls");
          header.append(controls);
        }
        return controls;
      };
      const appendToolbarToSection = (sectionEl: HTMLElement, toolbar: HTMLElement): HTMLElement => {
        const controls = ensureSectionControls(sectionEl);
        const collapseBtn = controls.querySelector<HTMLElement>(":scope > .section-collapse-toggle");
        if (collapseBtn) controls.insertBefore(toolbar, collapseBtn);
        else controls.append(toolbar);
        return sectionEl.querySelector<HTMLElement>(":scope > .detail-section__header")!;
      };

      const enemySection = widgetRoots.sectionsContainer.querySelector<HTMLElement>('[data-section-kind="enemy"]');
      if (enemySection && options.api.datasetId === "eldenring" && response.sections.some(section =>
        section.kind === "enemy" && Array.isArray(section.data?.stats)
          && section.data.stats.some(row => row?.encounter))) {
        void options.linksAvailable?.then(allowed => {
          if (!active() || !allowed) return;
          const link = enemyDirectoryLink(enemySection, response.build_id, controller.signal);
          if (link) appendToolbarToSection(enemySection, link);
          enemySection.querySelector(".enemy-controls")?.addEventListener("change", event => {
            if (event.isTrusted && active()) updateAnchor("section-enemy", enemyLocation(enemySection, response.build_id));
          }, { signal: controller.signal });
        });
      }
      const acquisition = widgetRoots.sectionsContainer.querySelector<HTMLElement>('[data-section-kind="acquisition"]');
      if (!options.guide) {
        void options.topicsAvailable?.then(enabled => {
          if (!enabled || controller.signal.aborted) return;
          return attachTopicLinks(widgetRoots.sectionsContainer, options.api, response, controller.signal, enabled === "reading");
        }).catch(() => { /* The entry remains readable if its topic is unavailable. */ });
      }
      if (!options.guide && ["character", "npc", "creature", "boss"].includes(response.entry.entity_type)) {
        void options.providedItemsAvailable?.then(enabled => {
          if (!enabled || controller.signal.aborted) return;
          mountProvidedItems({
            api: options.api, detail: response, signal: controller.signal, openItem: options.openItem,
            existingDrops: widgetRoots.sectionsContainer.querySelector(':scope > [data-section-kind="drops"]'),
            attach: section => attachLinks(section, "provided_items", t("可获得的物品", "Obtainable items")),
          });
        }).catch(() => { /* A failed optional chapter must not interrupt the article. */ });
      }
      if (!options.guide) {
        void options.questRewardsAvailable?.then(enabled => {
          if (!enabled || controller.signal.aborted) return;
          mountQuestRewards({
            api: options.api, detail: response, signal: controller.signal,
            attach: section => attachLinks(section, "quest_rewards", t("支线获取线索", "Quest clues"), acquisition),
            attachMentions: section => attachLinks(section, "quest_item_mentions", t("支线提及", "Quest mentions")),
          });
        });
      }
      if (!options.guide && options.api.datasetId === "eldenring" && isEnchantmentMedium(response)) {
        void options.matrixAvailable?.then(enabled => {
          if (!enabled || controller.signal.aborted || options.api.datasetId !== "eldenring") return;
          mountEnchantableWeapons({
            api: options.api, detail: response, signal: controller.signal,
            attach: section => attachLinks(section, "enchantable_weapons", t("可附魔武器", "Enchantable weapons")),
          });
        }).catch(() => { /* Keep the item readable if the weapon index is unavailable. */ });
      }
      const isPlace = response.entry.entity_type === "location";
      if (isPlace && options.api.datasetId === "eldenring") {
        void options.questPlacesAvailable?.then(enabled => {
          if (!enabled || controller.signal.aborted || options.api.datasetId !== "eldenring") return;
          mountQuestPlaces({
            api: options.api, detail: response, signal: controller.signal,
            attach: section => attachLinks(section, "quest_places", t("相关支线步骤", "Related quest steps")),
          });
        }).catch(() => { /* The location article is useful without its quest index. */ });
        void options.mapAvailable?.then(async enabled => {
          if (!enabled || controller.signal.aborted) return;
          const { graceForPlace } = await import("../api/grace-lookup");
          const match = await graceForPlace(options.api.mapPage.bind(options.api), response.entry, response.build_id, controller.signal);
          if (!match || controller.signal.aborted || options.api.datasetId !== "eldenring") return;
          const nearby = textLink("#/map?" + new URLSearchParams({ grace_id: match.id }),
            t("赐福附近的物品", "Nearby items"), "text-link acquisition-map-link");
          widgetRoots.contentRoot.querySelector(".entry-nav-bar")?.append(nearby);
        }).catch(() => { /* Nearby items and explicit place associations use different evidence. */ });
      }
      if (isPlace || acquisition?.querySelector(".acquisition-card")) {
        void options.mapAvailable?.then(async enabled => {
          if (!enabled || controller.signal.aborted) return;
          const jump = await acquisitionMapLink(options.api, response.build_id, canonicalId, isPlace, acquisition, controller.signal);
          if (!jump || controller.signal.aborted) return;
          if (isPlace) {
            widgetRoots.contentRoot.querySelector(".entry-nav-bar")?.append(jump);
          } else if (acquisition) appendToolbarToSection(acquisition, jump);
        }).catch(() => { /* The location index is optional. */ });
      }

      const replaceUrlStatParams = (aff: string, upg: number | null, weapon: DetailSection): void => {
        if (typeof window === "undefined") return;
        for (const key of ["setup", "ash", "coating"]) pageQuery.delete(key);
        const nextParams = new URLSearchParams(pageQuery);
        setConfig(nextParams, aff, upg);
        replaceEntryQuery(nextParams);
        setConfig(pageQuery, aff, upg);
        container.querySelectorAll(".weapon-peers, .entry-replacement__compare")
          .forEach(node => node.dispatchEvent(new Event("weapon-configuration")));
        currentDetail.sections = response.sections.map(section => section === weaponSec ? weapon : section);
        options.onConfiguration?.({ ...currentDetail }, pageQuery);
        comparison.href = datasetComparisonHash(canonicalId, serializeDetailState(parseDetailState(pageQuery)));
      };

      // Unified in-place Weapon Affinity & Upgrade Level toolbar (Plan A) across all 3 datasets.
      const availableAffinities = weaponData?.available_affinities ?? [];
      const availableUpgrades = weaponData?.available_upgrade_levels ?? [];
      const supportsInPlaceAffinity = availableAffinities.length > 1;
      const supportsInPlaceUpgrade = availableUpgrades.length > 1;
      const legacyVariantOnly = !options.guide && !supportsInPlaceAffinity
        && Boolean(response.weapon_affinities && response.weapon_affinities.variants.length > 1);

      const legacyAffinitySelect = (affinities: NonNullable<EntryDetailResponse["weapon_affinities"]>) => {
        const select = element("select");
        for (const variant of affinities.variants) {
          select.append(new Option(localizeAffinity(variant.label), variant.entity_id, false, variant.entity_id === canonicalId));
        }
        select.addEventListener("change", () => {
          const target = new URLSearchParams(pageQuery);
          target.delete("affinity");
          setEntryAnchor(target);
          const suffix = target.toString();
          options.navigate(`${entryHash(select.value)}${suffix ? `?${suffix}` : ""}`);
        });
        return select;
      };

      const shield = response.entry.entity_type === "shield";
      const matrixCandidate = !options.guide && (response.entry.entity_type === "weapon" || shield)
        && activeStat?.context === "shared" && activeStat.game_version && Boolean(options.matrixAvailable);
      if (weaponSectionEl && (supportsInPlaceAffinity || supportsInPlaceUpgrade || legacyVariantOnly || matrixCandidate)) {
        const refreshStatus = element("p", "stat-refresh-status");
        refreshStatus.setAttribute("role", "status");
        if (!legacyVariantOnly) reference = weaponReference(weaponSectionEl, weaponData?.stats ?? []);
        let confirmedAffinity = activeAffinity || availableAffinities[0] || "";
        let confirmedUpgrade = availableUpgrades.includes(activeUpgrade) ? activeUpgrade : availableUpgrades[0];
        let matrix: ReturnType<typeof mountWeaponMatrix> | undefined;
        let updateSmithing: ReturnType<typeof smithingPlanner> | undefined;
        let latest = activeStat;
        const workshop = weaponWorkshop(weaponSectionEl, {
          fixed: !!matrixCandidate && owner === "eldenring" && response.profile === "local-full" && !!options.api.localReader?.(),
          views, affinities: availableAffinities, levels: availableUpgrades,
          affinity: confirmedAffinity, level: confirmedUpgrade, initialStat: activeStat,
          variant: legacyVariantOnly && response.weapon_affinities ? legacyAffinitySelect(response.weapon_affinities) : null,
          reference, refreshStatus, note: response.weapon_affinities?.note, change: () => void refreshWeaponStatsInPlace(),
        });
        const { affinitySelect, upgradeSelect } = workshop;

        const setUpdating = (busy: boolean) => {
          weaponSectionEl.setAttribute("aria-busy", String(busy));
          weaponSectionEl.classList.toggle("is-updating", busy);
          for (const button of readers) button.disabled = busy;
        };
        const refreshWeaponStatsInPlace = async (restore?: SavedPlan): Promise<void> => {
          if (!active()) return;
          statRefreshController?.abort();
          const resumeEffects = weaponEffects?.suspend() ?? shieldAshes?.suspend();
          const nextAffinity = affinitySelect?.value ?? activeAffinity;
          const nextUpgrade = upgradeSelect ? Number(upgradeSelect.value) : activeStat?.upgrade_level ?? null;
          refreshStatus.textContent = "";
          if (!restore && (!affinitySelect || nextAffinity === confirmedAffinity) && (!upgradeSelect || nextUpgrade === confirmedUpgrade)) {
            setUpdating(false);
            resumeEffects?.();
            return;
          }
          const refreshCtrl = statRefreshController = new AbortController();
          const navigation = history.state?.p10Navigation;
          const current = () => active() && !refreshCtrl.signal.aborted && navigation === history.state?.p10Navigation;
          const reqQuery = toDetailRequestQuery({
            ...state, affinity: nextAffinity, upgradeLevel: Number.isFinite(nextUpgrade) ? nextUpgrade : null,
          });
          reqQuery.set("include", "weapon");
          setUpdating(true);
          try {
            const updated = await options.api.entryDetail<EntryDetailResponse>(canonicalId, reqQuery, refreshCtrl.signal);
            if (!current()) return;
            const nextWeaponSection = updated.sections.find((item) => item.kind === "weapon");
            const stats = (nextWeaponSection?.data as WeaponDetailData | undefined)?.stats;
            if (updated.entry.entity_id !== canonicalId || updated.entry.entity_type !== response.entry.entity_type
              || updated.build_id !== response.build_id || updated.data_version !== response.data_version
              || !nextWeaponSection || !["available", "partial"].includes(nextWeaponSection.availability)
              || !Array.isArray(stats) || !stats.length
              || (matrix && (stats.length !== 1 || stats[0]?.game_version !== activeStat?.game_version
                || stats[0]?.context !== "shared" || stats[0]?.affinity !== nextAffinity || stats[0]?.upgrade_level !== nextUpgrade))
              || stats.some(stat => (nextAffinity && stat.affinity != null && stat.affinity !== nextAffinity)
                || (nextUpgrade !== null && stat.upgrade_level != null && stat.upgrade_level !== nextUpgrade))) {
              throw new Error("Weapon stats did not match the selected configuration");
            }
            const oldBody = weaponSectionEl.querySelector(":scope > .mechanic-list, :scope > p.muted:not(.stat-toolbar-note)");
            const nextBody = renderMechanicBody(nextWeaponSection, shield);
            replaceUrlStatParams(nextAffinity, nextUpgrade, nextWeaponSection);
            if (oldBody) oldBody.replaceWith(nextBody);
            else weaponSectionEl.append(nextBody);
            void weaponEffects?.update(updated, restore);
            void shieldAshes?.update(updated, restore);
            modEquipment?.update(updated);
            reference?.update(stats);
            confirmedAffinity = nextAffinity;
            if (nextUpgrade !== null) confirmedUpgrade = nextUpgrade;
            latest = stats[0]!;
            workshop.confirm(confirmedAffinity, confirmedUpgrade, latest);
            player?.update(latest, restore?.points);
            updateSmithing?.(latest);
            mechanicLinks?.update(latest);
            matrix?.update({ affinity: confirmedAffinity, level: confirmedUpgrade ?? 0 }, latest);
          } catch {
            if (current()) {
              if (affinitySelect) affinitySelect.value = confirmedAffinity;
              if (upgradeSelect) upgradeSelect.value = String(confirmedUpgrade);
              resumeEffects?.();
              refreshStatus.textContent = t(
                "未能加载这组数值，已恢复上次选择。请重试。",
                "Could not load these stats. Restored the previous selection. Please try again.",
              );
            }
          } finally {
            if (current()) setUpdating(false);
          }
        };

        modEquipment?.onSelect((affinity, level) => {
          if (!active() || (affinitySelect ? !availableAffinities.includes(affinity) : affinity !== confirmedAffinity)
              || (upgradeSelect ? !availableUpgrades.includes(level) : level !== confirmedUpgrade)) return;
          if (affinitySelect) affinitySelect.value = affinity;
          if (upgradeSelect) upgradeSelect.value = String(level);
          void refreshWeaponStatsInPlace();
        });

        if (matrixCandidate) {
          void options.matrixAvailable?.then(enabled => {
            if (!enabled || !active() || !latest?.game_version || latest.context !== "shared") return;
            if (workshop.panel) workshop.panel.hidden = false;
            const title = displayEntryNames(response.entry.name_zh, response.entry.name_en).primary;
            const draft = takeTrial(options.api, trialIdentity(latest));
            const restored = draft?.kind === "workshop" ? draft : undefined;
            if (workshop.panel && options.api.datasetId === "eldenring" && response.profile === "local-full"
              && latest.projection_version === "p10-equipment-v1" && latest.requirements && !Array.isArray(latest.requirements)) {
              player = workshopAttributes(workshop.panel, latest, (points, twoHanded) => {
                weaponEffects?.setPlayer(points, twoHanded);
                updateSmithing?.setPlayer(points, twoHanded);
                elementList?.refreshPoints();
              },
                (options.selectedDatasets?.length ?? 1) === 1 && typeof options.api.catalog === "function"
                  ? points => { if (active()) sendWorkshopStats(options.api, points); } : undefined,
                options.linksAvailable ? { api: options.api, build: response.build_id, signal: controller.signal,
                  links: options.linksAvailable } : undefined, restored);
              const config = currentConfig(canonicalId, latest);
              if (config && requestedPlan(options.query, response.build_id, config)) {
                const points = takeWorkshopStats(options.api, location.hash);
                if (points) {
                  player.update(latest, points);
                  player.editor.open = true;
                }
              }
            }
            if (workshop.panel && weaponEffects && affinitySelect && typeof options.api.affinityOptions === "function") {
              reviewAffinities = workshopAffinities(workshop.panel, options.api, response.build_id, availableAffinities,
                controller.signal, affinity => {
                  if (!active() || !availableAffinities.includes(affinity)) return;
                  affinitySelect.value = affinity;
                  void refreshWeaponStatsInPlace();
                }, affinitySelect.compatibility);
            }
            weaponEffects?.setPlayer(player?.read() ?? null, restored?.twoHanded);
            if (workshop.panel && shield && player && options.api.localReader?.()) {
              shieldAshes = mountShieldAshes(workshop.panel, {
                api: options.api, detail: response, signal: controller.signal, linksAvailable: options.linksAvailable,
                query: canonicalId === options.entityId ? options.query : undefined, onPlan: syncPlan,
              });
            }
            const planSource = weaponEffects ?? shieldAshes;
            if (workshop.panel && planSource) {
              planReady = workshopPlans(workshop.panel, canonicalId, response.build_id, planSource.read, player && {
                points: player.base,
                tryOn: options.api.localReader?.() ? (plan, points) =>
                  tryEquipment(canonicalId + "?" + planQuery(plan, response.build_id), undefined, { stat: latest, points }) : undefined,
                apply(plan) {
                  if (!active()) return;
                  if ((affinitySelect ? !availableAffinities.includes(plan.affinity) : plan.affinity !== confirmedAffinity)
                    || (upgradeSelect ? !availableUpgrades.includes(plan.level) : plan.level !== confirmedUpgrade)) {
                    refreshStatus.textContent = "当前词条没有这组配置";
                    return;
                  }
                  if (affinitySelect) affinitySelect.value = plan.affinity;
                  if (upgradeSelect) upgradeSelect.value = String(plan.level);
                  void refreshWeaponStatsInPlace(plan);
                },
              });
              if (restored) {
                workshop.panel.open = true;
                const plans = workshop.panel.querySelector<HTMLDetailsElement>(".workshop-plans");
                if (plans) plans.open = true;
              } else if (options.query.get("setup") === response.build_id && !views?.read("workshop")) workshop.panel.open = true;
              const panel = workshop.panel;
              void options.linksAvailable?.then(allowed => {
                if (!allowed || shield || !active() || !panel.isConnected) return;
                elementList = elementalWeaponsPanel({
                  api: options.api, build: response.build_id, version: latest?.game_version,
                  level: latest?.upgrade_level ?? 0, readPoints: player?.read,
                  signal: controller.signal, selected: options.selectedDatasets,
                });
                if (elementList) panel.append(elementList);
              }, () => undefined);
            }
            if (workshop.panel && options.api.datasetId === "eldenring"
                && latest.game_version === "1.17.1" && availableUpgrades.length > 1) {
              updateSmithing = smithingPlanner(workshop.panel, options.api, canonicalId, response.build_id,
                availableUpgrades, latest, controller.signal, player?.read, shield);
            }
            matrix = mountWeaponMatrix(workshop.panel ?? weaponSectionEl, {
              views, shield,
              api: options.api, id: canonicalId, build: response.build_id, version: latest.game_version, title,
              initial: { affinity: confirmedAffinity, level: confirmedUpgrade ?? 0 }, initialStat: latest, signal: controller.signal,
              compare: options.compareEntry ? () => options.compareEntry!(canonicalId, title, response.entry.entity_type) : undefined,
              select({ affinity, level }) {
                if ((!affinitySelect && affinity !== confirmedAffinity) || (!upgradeSelect && level !== confirmedUpgrade)
                  || (affinitySelect && !availableAffinities.includes(affinity)) || (upgradeSelect && !availableUpgrades.includes(level))) {
                  refreshStatus.textContent = t("正文没有可核对的这一组配置。", "This configuration is missing from the article.");
                  return;
                }
                if (affinitySelect) affinitySelect.value = affinity;
                if (upgradeSelect) upgradeSelect.value = String(level);
                void refreshWeaponStatsInPlace();
              },
            });
          });
        }

      } else if (legacyVariantOnly && response.weapon_affinities) {
        // Fallback when a weapon has affinities metadata without a rendered weapon section
        const field = element("label", "field reinforcement-selector weapon-affinity-selector");
        field.append(element("span", "field__label", t("武器质变", "Weapon Affinity")));
        const select = legacyAffinitySelect(response.weapon_affinities);
        field.append(select);
        if (response.weapon_affinities.note) field.append(element("p", "muted", response.weapon_affinities.note));
        container.querySelector(".detail-sections")?.prepend(field);
      }

      // Each Spirit Ash level owns a separate entry, including its feedback and saved actions.
      if (!options.guide && response.reinforcement && response.reinforcement.variants.length > 1) {
        const equipSectionEl = container.querySelector<HTMLElement>('[data-section-kind="equipment"]');
        const field = element("label", equipSectionEl ? "stat-toolbar__field reinforcement-selector" : "field reinforcement-selector");
        field.append(element("span", equipSectionEl ? "stat-toolbar__label" : "field__label", equipSectionEl ? t("强化", "Upgrade") : t("骨灰强化等级", "Spirit Ash Upgrade")));
        const select = element("select");
        select.setAttribute("aria-label", t("骨灰强化等级", "Spirit Ash Upgrade"));
        for (const variant of response.reinforcement.variants) {
          const option = element("option", undefined, `+${variant.upgrade_level}`);
          option.value = variant.entity_id;
          option.selected = variant.entity_id === response.entry.entity_id;
          select.append(option);
        }
        select.addEventListener("change", () => options.navigate(entryHash(select.value)));
        field.append(select);
        if (equipSectionEl) {
          const toolbar = element("div", "stat-toolbar");
          toolbar.append(field);
          appendToolbarToSection(equipSectionEl, toolbar);
        } else {
          container.querySelector(".detail-sections")?.prepend(field);
        }
      }
      renderedResponse = response;
      if (options.returnToQuest) {
        const backToQuest = makeButton(t("← 返回支线步骤", "← Back to Quest Stage"), undefined, "text-link quest-return");
        backToQuest.addEventListener("click", options.returnToQuest);
        container.querySelector(".entry-back")?.after(backToQuest);
      }
      const back = container.querySelector<HTMLAnchorElement>(".entry-back");
      if (back) configureEntryBack(back, options);
      const anchor = pageQuery.get("anchor");
      const questPosition = options.readQuestPosition?.();
      restoringQuest = true;
      // Focus and toggle events also save the closed quest while opening another chapter.
      const restoreQuest = !anchor || questPosition?.open || questPosition?.stage === anchor || anchor === "section-questline";
      const mayFocus = options.canReveal?.() ?? true;
      const restored = mayFocus && restoreQuest && restoreQuestPosition(container, response, questPosition);
      const focusAnchor = mayFocus && !restored && !options.shouldRestoreReading?.(response);
      if (restored) activeStage = questPosition?.stage ?? null;
      if (focusAnchor && guideMentions && highlight && widgetRoots.guideSummary?.closest(".entry-heading")) {
        const summary = widgetRoots.guideSummary;
        summary.tabIndex = -1;
        summary.focus({ preventScroll: true });
        summary.scrollIntoView?.({ block: "center", behavior: "instant" });
      } else if (focusAnchor && options.guide && anchor === GUIDE_EXCERPT_ANCHOR) {
        const excerpt = container.querySelector<HTMLElement>(".guide-excerpt");
        if (excerpt) focusSection(excerpt);
      } else if (focusAnchor && anchor && !widgetRoots.directory.reveal(anchor)) {
        if (revealQuestStage(container, anchor)) activeStage = anchor;
        else {
          const target = [...container.querySelectorAll<HTMLElement>("[id]")].find(node => node.id === anchor);
          if (target) {
            for (let parent = target.parentElement; parent && parent !== container; parent = parent.parentElement) {
              if (parent instanceof HTMLDetailsElement) parent.open = true;
            }
            focusSection(target);
          }
        }
      }
      if (!restored && anchor === "section-acquisition") {
        const shared = options.api.datasetId === "eldenring" ? acquisitionRecord(pageQuery) : undefined;
        const origin = options.acquisitionOrigin;
        const matches = !origin || !shared
          || (origin.build === shared.build && origin.acquisitionId === shared.id);
        const edition = shared?.build ?? origin?.build;
        const id = shared?.id ?? origin?.acquisitionId;
        const card = matches && acquisition && id && edition === response.build_id ? revealAcquisition(acquisition, id) : null;
        if (card) {
          card.classList.add("acquisition-card--target");
          if (focusAnchor) focusSection(card);
        } else if (shared || id) {
          const note = element("p", "muted acquisition-record-missing", t(
            "当前版本找不到对应的获取记录，请核对本页收录的途径。",
            "This acquisition record is unavailable in the current edition. Check the sources on this page.",
          ));
          note.setAttribute("role", "status");
          if (acquisition) acquisition.querySelector(".detail-section__header")?.after(note);
          else widgetRoots.sectionsContainer.prepend(note);
        }
      }
      restoringQuest = false;
      const guideKey = `classGuideState:${options.api.datasetId ?? "eldenring"}:${response.build_id}:${options.entityId}`;
      const guideDisclosures = [...container.querySelectorAll<HTMLDetailsElement>(".class-guide-disclosure")];
      if (guideDisclosures.length && typeof sessionStorage !== "undefined") {
        try {
          const raw = sessionStorage.getItem(guideKey);
          if (raw) {
            const saved = JSON.parse(raw) as { open?: string[] };
            const openSet = new Set(saved.open ?? []);
            for (const item of guideDisclosures) {
              if (item.dataset.guideGroup && openSet.has(item.dataset.guideGroup)) item.open = true;
            }
          }
        } catch { /* Ignore storage errors in restricted contexts. */ }
        const persistGuide = (): void => {
          try {
            const open = guideDisclosures
              .filter((item) => item.open && item.dataset.guideGroup)
              .map((item) => item.dataset.guideGroup!);
            sessionStorage.setItem(guideKey, JSON.stringify({ open }));
          } catch { /* Ignore storage errors. */ }
        };
        for (const item of guideDisclosures) item.addEventListener("toggle", persistGuide);
        for (const link of container.querySelectorAll<HTMLAnchorElement>(".class-guide-link")) {
          link.addEventListener("click", persistGuide);
        }
      }
      const widgetDisposers: (() => void)[] = [];
      const feedbackRoot = element("div");
      container.querySelector(".detail-sections")?.append(feedbackRoot);
      widgetDisposers.push(mountEntryFeedback(
        feedbackRoot,
        options.api,
        canonicalId,
        response.build_id,
        [...container.querySelectorAll<HTMLElement>('[data-section-kind="acquisition"], [data-section-kind="geography"], [data-section-kind="weapon"], [data-section-kind="armor"]')],
        options.entryFeedbackEnabled,
      ));
      if (widgetRoots.relations) {
        widgetDisposers.push(mountRelationView(widgetRoots.relations, {
          views,
          api: options.api,
          entityId: canonicalId,
          buildId: response.build_id,
          query: pageQuery,
          updateQuery,
        }));
      }
      if (widgetRoots.crafting) {
        let craftingAnchorAdded = false;
        widgetDisposers.push(mountCraftingView(widgetRoots.crafting, {
          api: options.api,
          history: views,
          entityId: canonicalId,
          localBuild: response.profile === "local-full" && !response.mod_item ? response.build_id : undefined,
          linksAvailable: options.linksAvailable,
          query: pageQuery,
          gameVersion: next.gameVersion,
          updateQuery,
          onSectionAvailable: (sectionEl) => {
            if (craftingAnchorAdded) return;
            craftingAnchorAdded = true;
            const { directory, contentRoot, sectionsContainer } = widgetRoots;
            directory.add(sectionEl, "crafting", t("制作关系", "Crafting"));
            if (!directory.nav.isConnected && directory.nav.childElementCount > 1) {
              contentRoot.insertBefore(directory.nav, sectionsContainer);
            }
            if (!restored) revealLate("section-crafting");
          },
        }));
      }
      disposeWidgets = () => {
        for (const dispose of widgetDisposers) dispose();
      };
      options.onReady?.(response, mountLookup);
    } catch (error) {
      if (!active()) return;
      container.setAttribute("aria-busy", "false");
      const copy = errorCopy(error);
      const isNotFound = error instanceof ApiClientError && (error.status === 404 || error.code === "not_found");
      const panel = createStatePanel({
        kind: "error",
        title: copy.title,
        message: copy.message,
      });
      const actions = element("div", "entry-error-actions");
      if (isNotFound || options.returnIndexTitle || options.returnEntryHash || options.acquisitionOrigin || publicChapter(options)) {
        const back = textLink("#/search", t("返回检索", "Back to Search"), "text-link");
        configureEntryBack(back, options);
        actions.append(back);
      }
      const retry = makeButton(t("重试", "Retry"), undefined, "button button--secondary");
      retry.addEventListener("click", () => {
        if (!options.retryEntry?.()) void run(next);
      });
      actions.append(retry);
      panel.querySelector("div")?.append(actions);
      container.replaceChildren(panel);
    }
  };

  const backToTop = makeButton(t("↑ 返回顶部", "↑ Top"), undefined, "back-to-top");
  backToTop.hidden = true;
  backToTop.setAttribute("aria-label", t("返回页面顶部", "Back to top"));
  backToTop.addEventListener("click", scrollToEntryTop);
  const syncBackToTop = (): void => {
    if (disposed) return;
    backToTop.hidden = (window.scrollY ?? 0) <= 480;
  };
  window.addEventListener("scroll", syncBackToTop, { passive: true });
  // Reading scrollY before the first paint forces layout of the temporary loading panel.
  if (typeof requestAnimationFrame === "undefined") syncBackToTop();
  else requestAnimationFrame(() => {
    if (!disposed) requestAnimationFrame(syncBackToTop);
  });

  void run(state);
  return () => {
    disposed = true;
    if (positionTimer !== null) clearTimeout(positionTimer);
    container.removeEventListener("click", questClick);
    container.removeEventListener("toggle", saveQuestPosition, true);
    container.removeEventListener("focusin", saveQuestPosition);
    window.removeEventListener("scroll", scrollPosition);
    window.removeEventListener("scroll", syncBackToTop);
    backToTop.remove();
    requestController?.abort();
    statRefreshController?.abort();
    disposeWidgets?.();
  };
}
