import { ApiClientError, type ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse, WeaponDetailData } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { datasetShortName } from "../dataset-selection";
import type { SavedLibrary } from "../saved";
import { mountSavedDetail } from "../saved-detail";
import { mountCraftingView } from "./crafting-view";
import { publicDiffCoverage } from "./diff-view";
import { entryDirectory, focusSection } from "./directory";
import { aliasKey, copyEntryLink, entryAliases, entryEdition, entryTypeLabel } from "./entry-controls";
import { addNameLookup } from "./name-lookup";
import { mountEntryFeedback } from "./feedback";
import { GUIDE_EXCERPT_ANCHOR, guideLinks, hydrateGuideLinkThumbnails } from "./guide-links";
import { guideProfile } from "./guide-profile";
import { MARKET_OWNER, merchantButton } from "../components/merchant-button";
import { iconProvenance } from "./icon-provenance";
import { guideRoutes } from "./guide-routes";
import { guideLore, withoutGuideLore } from "./guide-lore";
import { replacementLinks } from "./replacements";
import { mountRelationView } from "./relation-view";
import { weaponReference } from "./weapon-reference";
import {
  extractCompactEquipmentSummary,
  hasItemDescription,
  hasDetailContent,
  renderDetailSection,
  renderMechanicBody,
  renderSameNameConfigurations,
} from "./registry";
import { datasetComparisonHash, datasetHref, entryHash } from "../router";
import { isComparableType } from "../compare-fields";
import { entryPicture, hydrateEntryThumbnails } from "../components/entry-image";
import { iconSearchButton } from "../search/icon-dialog";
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
  parseDetailState,
  serializeDetailState,
  type DetailPageState,
} from "./state";
import "./entry-detail.css";

export interface EntryDetailPageOptions {
  api: ApiClient;
  dataset?: DatasetChoice;
  selectedDatasets?: string[];
  savedLibrary?: SavedLibrary;
  allDatasets?: Promise<DatasetChoice[]>;
  guide?: DatasetChoice;
  similarAvailable?: Promise<boolean>;
  multiIcon?: MultiIconOptions;
  comparisonAvailable?: Promise<boolean>;
  entityId: string;
  query: URLSearchParams;
  navigate: (hash: string, options?: { replace?: boolean }) => void;
  currentUrl: () => string;
  saveEntry?: (id: string, label: string, entryType: string) => HTMLElement;
  compareEntry?: (id: string, label: string, entryType?: string) => HTMLElement;
  entryFeedbackEnabled?: boolean | Promise<boolean>;
  returnSearchHash?: string;
  returnToSearch?: () => void;
  readQuestPosition?: () => QuestPosition | null;
  writeQuestPosition?: (position: QuestPosition) => void;
  openQuestEntry?: (hash: string) => void;
  returnToQuest?: () => void;
  updateQuestAnchor?: (anchor: string) => void;
}

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const ITEM_ACQUISITION_KINDS = new Set([
  "weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "spell",
  "material", "consumable", "item", "ash_of_war", "spirit_ash",
]);

const MOD_DIFF_BADGE_LABELS: Record<string, string> = {
  added: "Mod 新增",
  modified: "Mod 改动",
  unchanged: "沿用原版",
  partial: "部分对照",
};

interface DetailWidgetRoots {
  relations?: HTMLElement;
  crafting?: HTMLElement;
  directory: ReturnType<typeof entryDirectory>;
  sectionsContainer: HTMLElement;
  contentRoot: HTMLElement;
}

function renderResponse(
  container: HTMLElement,
  response: EntryDetailResponse,
  datasetId: string,
  actions: Pick<EntryDetailPageOptions, "saveEntry" | "compareEntry" | "guide" | "dataset" | "currentUrl" | "selectedDatasets">,
  updateAnchor: (anchor: string) => void,
): DetailWidgetRoots {
  container.setAttribute("aria-busy", "false");
  const entry = response.entry;
  const attribution = actions.guide?.id === datasetId ? iconProvenance(response, actions.guide) : undefined;
  const profile = actions.guide ? guideProfile(response, actions.guide.id, !!attribution) : null;
  const isCharacter = entry.entity_type === "character" || entry.detail_kind === "character";
  const content = element("div", `entry-detail-content${isCharacter ? " character-detail" : ""}`);
  content.dataset.dataset = datasetId;
  const navBar = element("div", "entry-nav-bar");
  const back = element("a", "text-link entry-back", t("← 返回检索", "← Back to Search"));
  back.href = "#/search";
  navBar.append(back);
  const diffSection = datasetId === "eldenring" || actions.guide
    ? undefined
    : response.sections.find((s) => s.kind === "dataset_diff");
  const diffData = diffSection?.data as Record<string, unknown> | undefined;
  const pairedEntityId = typeof diffData?.paired_entity_id === "string" && diffData.paired_entity_id ? diffData.paired_entity_id : null;
  const pairedDatasetId = typeof diffData?.paired_dataset_id === "string" && diffData.paired_dataset_id ? diffData.paired_dataset_id : null;
  const modDiffStatus = typeof diffData?.status === "string" ? diffData.status : null;
  if (pairedEntityId && pairedDatasetId) {
    const jumpLabel = pairedDatasetId === "eldenring"
      ? t("查看原版对应词条 ↗", "View Base Game Entry ↗")
      : pairedDatasetId === "convergence"
        ? t("查看法魂版本 ↗", "View Convergence Mod ↗")
        : isEn()
          ? `View ${datasetDisplayLabel(pairedDatasetId)} ↗`
          : `查看${datasetDisplayLabel(pairedDatasetId)} ↗`;
    const jump = element(
      "a",
      "button button--quiet dataset-jump-link",
      jumpLabel,
    );
    jump.href = datasetHref(pairedDatasetId, entryHash(pairedEntityId));
    navBar.append(jump);
  }
  const hero = element("header", "entry-heading");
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
  if (disambigHint) {
    badges.append(element("span", "detail-tag detail-tag--location", disambigHint));
  }
  const coverage = diffSection && publicDiffCoverage(diffSection, datasetId);
  if (coverage) badges.append(element("small", "muted dataset-diff-coverage", coverage));
  const heading = element("div", "entry-title");
  heading.append(element("h1", undefined, name));
  hero.append(badges, heading);
  if (secondaryName && aliasKey(secondaryName) !== aliasKey(name)) {
    const secondary = element("p", "entry-name-en", secondaryName);
    secondary.lang = "en";
    heading.append(secondary);
  }
  const replacements = replacementLinks(response, datasetId, actions.selectedDatasets ?? [datasetId], edition);
  if (replacements) hero.append(replacements);
  if (profile?.intro) hero.append(profile.intro);
  const aliases = entryAliases(entry, Boolean(profile));
  if (aliases) hero.append(aliases);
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
    hero.append(strip);
  }
  const entryActions = element("div", "entry-actions");
  if (actions.saveEntry) entryActions.append(actions.saveEntry(entry.entity_id, name, entry.detail_kind));
  const compareType = isComparableType(entry.detail_kind) ? entry.detail_kind : entry.entity_type;
  if ((!profile || (dataset?.mod_collection && response.mod_item)) && actions.compareEntry && isComparableType(compareType)) {
    entryActions.append(actions.compareEntry(entry.entity_id, name, compareType));
  }
  entryActions.append(copyEntryLink(datasetId, entry.entity_id, actions.currentUrl));
  hero.append(entryActions);

  const picture = entryPicture(response.image, name, datasetId);
  if (picture) {
    if (attribution) picture.append(attribution);
    const text = element("div", "entry-heading-text");
    text.append(...Array.from(hero.childNodes));
    hero.classList.add("entry-heading--illustrated");
    const media = response.image?.detail;
    if (media && media.width > media.height * 1.2) hero.classList.add("entry-heading--wide");
    hero.append(text, picture);
  }

  const sections = element("div", "detail-sections");
  if (!profile && response.remembrance_rewards?.length) {
    const exchange = element("section", "detail-section remembrance-rewards");
    exchange.append(element("h2", undefined, t("追忆兑换记录", "Remembrance Exchange")));
    const list = element("ul");
    for (const reward of response.remembrance_rewards) {
      const item = element("li");
      const rewardNames = displayEntryNames(reward.name_zh, reward.name_en);
      const link = element("a", "text-link", rewardNames.primary || t("查看奖励", "View reward"));
      link.href = entryHash(reward.entity_id); item.append(link);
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
    if (section.kind === "equipment" && compactEquipment) continue;
    const keepUnconfirmedAcquisition =
      section.kind === "acquisition"
      && ITEM_ACQUISITION_KINDS.has(entry.detail_kind)
      && ["no_data", "available", "partial"].includes(section.availability);
    if (!hasDetailContent(section, entry, response.sections, datasetId) && !keepUnconfirmedAcquisition) continue;
    if (section.kind === "relationship_summary") continue;
    if (section.kind === "overview" && !hasItemDescription(section, entry, response.sections)) continue;
    const rendered = renderDetailSection(section, entry, response.sections, datasetId);
    if (section.kind === "geography" && rendered.childElementCount === 1) continue;
    if (isCharacter && section.kind === "evidence") deferredEvidence.push(rendered);
    else sections.append(rendered);
  }
  if (!actions.guide && response.links.relations && response.sections.some((section) => section.kind === "relationship_summary")) {
    widgets.relations = element("div", "detail-widget-root");
    widgets.relations.dataset.widget = "relations";
    const disclosure = element("details", "detail-section detail-disclosure");
    disclosure.append(element("summary", undefined, t("人物关系", "Relationships")), widgets.relations);
    sections.append(disclosure);
  }
  if (!actions.guide && response.links.crafting) {
    widgets.crafting = element("div", "detail-widget-root");
    widgets.crafting.dataset.widget = "crafting";
    sections.append(widgets.crafting);
  }

  sections.append(...deferredEvidence);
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
  if (actions.guide) {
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
  return {
    ...widgets,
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

export function mountEntryDetailPage(container: HTMLElement, options: EntryDetailPageOptions): () => void {
  const normalizedQuery = new URLSearchParams(options.query);
  if (!normalizedQuery.has("upgrade") && normalizedQuery.has("upgrade_level")) {
    normalizedQuery.set("upgrade", normalizedQuery.get("upgrade_level") ?? "");
  }
  const state = parseDetailState(normalizedQuery);
  const pageQuery = new URLSearchParams(options.query);
  for (const key of ["version", "context", "upgrade", "upgrade_level", "affinity"]) pageQuery.delete(key);
  let currentEntityId = options.entityId;
  const setConfig = (query: URLSearchParams, affinity: string, level: number | null): void => {
    if (affinity && affinity !== "standard") query.set("affinity", affinity);
    else query.delete("affinity");
    if (level !== null && level > 0) query.set("upgrade", String(level));
    else query.delete("upgrade");
  };
  const updateAnchor = (anchor: string): void => {
    pageQuery.set("anchor", anchor);
    options.updateQuestAnchor?.(anchor);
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
      if (revealQuestStage(container, activeStage)) {
        // Keep a stable link without adding one history item per directory click.
        updateAnchor(activeStage);
        saveQuestPosition();
      }
    } else if (target.classList.contains("questline-link")) {
      activeStage = target.closest<HTMLElement>(".questline-stage")?.id ?? activeStage;
      saveQuestPosition();
      if (options.openQuestEntry) {
        event.preventDefault();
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
    const sequence = ++requestSequence;
    container.setAttribute("aria-busy", "true");
    container.replaceChildren(createStatePanel({
      kind: "loading",
      title: t("正在整理词条", "Loading Entry"),
      message: t("正在读取资料。", "Fetching entry data…"),
    }));
    try {
      const initialQuery = new URLSearchParams();
      if (next.upgradeLevel !== null) initialQuery.set("upgrade_level", String(next.upgradeLevel));
      if (next.affinity) initialQuery.set("affinity", next.affinity);
      const response = await options.api.entryDetail<EntryDetailResponse>(
        options.entityId,
        initialQuery,
        controller.signal,
      );
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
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
      currentEntityId = canonicalId;
      const weaponSec = response.sections.find((item) => item.kind === "weapon");
      const weaponData = weaponSec?.data as WeaponDetailData | undefined;
      const activeStat = weaponData?.stats?.[0];
      const activeAffinity = activeStat?.affinity ?? state.affinity ?? "";
      const activeUpgrade = activeStat?.upgrade_level ?? state.upgradeLevel ?? 0;
      if (weaponData && (canonicalId !== options.entityId || next.affinity || next.upgradeLevel !== null)) {
        setConfig(pageQuery, activeAffinity, activeUpgrade);
      }

      // Smoothly normalize URL in place when a legacy variant URL resolved onto its canonical weapon.
      if (canonicalId !== options.entityId && typeof window !== "undefined") {
        const suffix = pageQuery.toString();
        window.history.replaceState(
          window.history.state,
          "",
          `${window.location.pathname}${window.location.search}${entryHash(canonicalId)}${suffix ? `?${suffix}` : ""}`,
        );
      }

      const widgetRoots = renderResponse(container, response, options.api.datasetId ?? "eldenring", options, updateAnchor);
      const actions = widgetRoots.contentRoot.querySelector<HTMLElement>(".entry-actions");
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
        mountSavedDetail(actions, options.savedLibrary, options.api.datasetId ?? "eldenring", canonicalId, controller.signal);
      }
      void options.allDatasets?.then(datasets => {
        if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
        const badges = widgetRoots.contentRoot.querySelector<HTMLElement>(".entry-badges");
        if (badges && !badges.querySelector(".entry-edition")) {
          const edition = entryEdition(datasets.find(item => item.id === options.api.datasetId));
          if (edition) badges.append(element("span", "entry-edition", edition));
        }
        if (actions) addNameLookup(actions, response.entry, options.api, datasets,
          options.selectedDatasets ?? [options.api.datasetId], controller.signal);
      });
      const comparison = element("a", "button button--secondary dataset-comparison-link", t("跨库对照", "Compare Versions"));
      comparison.href = datasetComparisonHash(canonicalId, serializeDetailState(weaponData ? parseDetailState(pageQuery) : next));
      void options.comparisonAvailable?.then(available => {
        if (!available || disposed || controller.signal.aborted || sequence !== requestSequence) return;
        container.querySelector(".entry-nav-bar")?.append(comparison);
      });
      if (response.image && (!options.guide || options.guide.mod_collection?.illustrated)) {
        if (options.multiIcon) {
          const button = multiSimilarIconButton(options.multiIcon, response, controller.signal);
          if (button) container.querySelector(".entry-picture")?.append(button);
        } else {
          void options.similarAvailable?.then(available => {
            if (!available || disposed || controller.signal.aborted || sequence !== requestSequence) return;
            const button = iconSearchButton(options.api.iconSearch.bind(options.api), options.api.datasetId,
              () => ({ entity_id: canonicalId }), true, controller.signal);
            container.querySelector(".entry-picture")?.append(button);
          });
        }
      }
      const subLinkTargets: { entityId: string; host: HTMLElement; label: string }[] = [];
      for (const link of container.querySelectorAll<HTMLAnchorElement>('.detail-sections a[href^="#/entry/"]')) {
        if (link.matches(".questline-link, .mod-fact__target") || link.closest(".questline-stage, .guide-link__evidence")) continue;
        if (link.closest(".guide-links")) continue;
        const match = link.getAttribute("href")?.match(/^#\/entry\/([^?#]+)/);
        if (!match) continue;
        const targetId = decodeURIComponent(match[1]!);
        if (targetId === response.entry.entity_id) continue;
        subLinkTargets.push({ entityId: targetId, host: link, label: link.textContent?.trim() ?? targetId });
      }
      hydrateEntryThumbnails(subLinkTargets, options.api, controller.signal, response.build_id);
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

      const replaceUrlStatParams = (aff: string, upg: number | null, targetEntityId = canonicalId): void => {
        if (typeof window === "undefined") return;
        const nextParams = new URLSearchParams(pageQuery);
        setConfig(nextParams, aff, upg);
        const suffix = nextParams.toString();
        window.history.replaceState(
          window.history.state,
          "",
          `${window.location.pathname}${window.location.search}${entryHash(targetEntityId)}${suffix ? `?${suffix}` : ""}`,
        );
        setConfig(pageQuery, aff, upg);
        comparison.href = datasetComparisonHash(targetEntityId, serializeDetailState(parseDetailState(pageQuery)));
      };

      // Unified in-place Weapon Affinity & Upgrade Level toolbar (Plan A) across all 3 datasets.
      const weaponSectionEl = container.querySelector<HTMLElement>('[data-section-kind="weapon"]');
      const availableAffinities = weaponData?.available_affinities ?? [];
      const availableUpgrades = weaponData?.available_upgrade_levels ?? [];
      const supportsInPlaceAffinity = availableAffinities.length > 1;
      const supportsInPlaceUpgrade = availableUpgrades.length > 1;
      const legacyVariantOnly = !options.guide && !supportsInPlaceAffinity
        && Boolean(response.weapon_affinities && response.weapon_affinities.variants.length > 1);

      if (weaponSectionEl && (supportsInPlaceAffinity || supportsInPlaceUpgrade || legacyVariantOnly)) {
        const toolbar = element("div", "stat-toolbar");
        const refreshStatus = element("p", "stat-refresh-status");
        refreshStatus.setAttribute("role", "status");
        const reference = !legacyVariantOnly ? weaponReference(weaponSectionEl, weaponData?.stats ?? []) : null;
        let affinitySelect: HTMLSelectElement | null = null;
        let upgradeSelect: HTMLSelectElement | null = null;
        let confirmedAffinity = activeAffinity || availableAffinities[0] || "";
        let confirmedUpgrade = availableUpgrades.includes(activeUpgrade) ? activeUpgrade : availableUpgrades[0];

        const refreshWeaponStatsInPlace = async (): Promise<void> => {
          statRefreshController?.abort();
          const refreshCtrl = new AbortController();
          statRefreshController = refreshCtrl;
          const nextAffinity = affinitySelect?.value ?? activeAffinity;
          const nextUpgrade = upgradeSelect ? Number(upgradeSelect.value) : activeStat?.upgrade_level ?? null;
          const reqQuery = new URLSearchParams({ include: "weapon" });
          if (nextAffinity) reqQuery.set("affinity", nextAffinity);
          if (nextUpgrade !== null && Number.isFinite(nextUpgrade)) reqQuery.set("upgrade_level", String(nextUpgrade));
          refreshStatus.textContent = "";
          weaponSectionEl.setAttribute("aria-busy", "true");
          weaponSectionEl.classList.add("is-updating");
          try {
            const updated = await options.api.entryDetail<EntryDetailResponse>(canonicalId, reqQuery, refreshCtrl.signal);
            if (disposed || refreshCtrl.signal.aborted) return;
            const nextWeaponSection = updated.sections.find((item) => item.kind === "weapon");
            const stats = (nextWeaponSection?.data as WeaponDetailData | undefined)?.stats;
            if (updated.entry.entity_id !== canonicalId || updated.build_id !== response.build_id
              || !nextWeaponSection || !["available", "partial"].includes(nextWeaponSection.availability)
              || !Array.isArray(stats) || !stats.length
              || stats.some(stat => (nextAffinity && stat.affinity != null && stat.affinity !== nextAffinity)
                || (nextUpgrade !== null && stat.upgrade_level != null && stat.upgrade_level !== nextUpgrade))) {
              throw new Error("Weapon stats did not match the selected configuration");
            }
            const oldBody = weaponSectionEl.querySelector(":scope > .mechanic-list, :scope > p.muted:not(.stat-toolbar-note)");
            const nextBody = renderMechanicBody(nextWeaponSection);
            replaceUrlStatParams(nextAffinity, nextUpgrade);
            if (oldBody) oldBody.replaceWith(nextBody);
            else weaponSectionEl.append(nextBody);
            reference?.update(stats);
            confirmedAffinity = nextAffinity;
            if (nextUpgrade !== null) confirmedUpgrade = nextUpgrade;
          } catch {
            if (!disposed && !refreshCtrl.signal.aborted) {
              if (affinitySelect) affinitySelect.value = confirmedAffinity;
              if (upgradeSelect) upgradeSelect.value = String(confirmedUpgrade);
              refreshStatus.textContent = t(
                "未能加载这组数值，已恢复上次选择。请重试。",
                "Could not load these stats. Restored the previous selection. Please try again.",
              );
            }
          } finally {
            if (!refreshCtrl.signal.aborted) {
              weaponSectionEl.setAttribute("aria-busy", "false");
              weaponSectionEl.classList.remove("is-updating");
            }
          }
        };

        if (supportsInPlaceAffinity) {
          const field = element("label", "stat-toolbar__field weapon-affinity-selector");
          field.append(element("span", "stat-toolbar__label", t("质变", "Affinity")));
          affinitySelect = element("select");
          affinitySelect.setAttribute("aria-label", t("武器质变", "Weapon Affinity"));
          for (const affKey of availableAffinities) {
            const option = element("option", undefined, localizeAffinity(affKey));
            option.value = affKey;
            option.selected = affKey === (activeAffinity || availableAffinities[0]);
            affinitySelect.append(option);
          }
          affinitySelect.addEventListener("change", () => { void refreshWeaponStatsInPlace(); });
          field.append(affinitySelect);
          toolbar.append(field);
        } else if (legacyVariantOnly && response.weapon_affinities) {
          const field = element("label", "stat-toolbar__field weapon-affinity-selector");
          field.append(element("span", "stat-toolbar__label", t("质变", "Affinity")));
          const select = element("select");
          select.setAttribute("aria-label", t("武器质变", "Weapon Affinity"));
          for (const variant of response.weapon_affinities.variants) {
            const option = element("option", undefined, localizeAffinity(variant.label));
            option.value = variant.entity_id;
            option.selected = variant.entity_id === response.entry.entity_id;
            select.append(option);
          }
          select.addEventListener("change", () => {
            const target = new URLSearchParams(pageQuery);
            target.delete("affinity");
            target.delete("anchor");
            const suffix = target.toString();
            options.navigate(`${entryHash(select.value)}${suffix ? `?${suffix}` : ""}`);
          });
          field.append(select);
          toolbar.append(field);
        }

        if (supportsInPlaceUpgrade) {
          const field = element("label", "stat-toolbar__field weapon-upgrade-selector");
          field.append(element("span", "stat-toolbar__label", t("强化", "Upgrade")));
          upgradeSelect = element("select");
          upgradeSelect.setAttribute("aria-label", t("强化等级", "Upgrade Level"));
          for (const lvl of availableUpgrades) {
            const option = element("option", undefined, `+${lvl}`);
            option.value = String(lvl);
            option.selected = lvl === activeUpgrade;
            upgradeSelect.append(option);
          }
          upgradeSelect.addEventListener("change", () => { void refreshWeaponStatsInPlace(); });
          field.append(upgradeSelect);
          toolbar.append(field);
        }

        if (toolbar.childElementCount) {
          if (reference) toolbar.append(reference.toggle);
          const header = appendToolbarToSection(weaponSectionEl, toolbar);
          header.after(refreshStatus);
          if (reference) header.after(reference.note);
          if (response.weapon_affinities?.note) {
            header.after(element("p", "muted stat-toolbar-note", response.weapon_affinities.note));
          }
        } else if (response.weapon_affinities?.note) {
          ensureSectionControls(weaponSectionEl).parentElement?.after(
            element("p", "muted stat-toolbar-note", response.weapon_affinities.note),
          );
        }
      } else if (legacyVariantOnly && response.weapon_affinities) {
        // Fallback when a weapon has affinities metadata without a rendered weapon section
        const field = element("label", "field reinforcement-selector weapon-affinity-selector");
        field.append(element("span", "field__label", t("武器质变", "Weapon Affinity")));
        const select = element("select");
        for (const variant of response.weapon_affinities.variants) {
          const option = element("option", undefined, localizeAffinity(variant.label));
          option.value = variant.entity_id;
          option.selected = variant.entity_id === response.entry.entity_id;
          select.append(option);
        }
        select.addEventListener("change", () => {
          const target = new URLSearchParams(pageQuery);
          target.delete("affinity");
          target.delete("anchor");
          const suffix = target.toString();
          options.navigate(`${entryHash(select.value)}${suffix ? `?${suffix}` : ""}`);
        });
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
        const backToQuest = element("button", "text-link quest-return", t("← 返回支线步骤", "← Back to Quest Stage"));
        backToQuest.type = "button";
        backToQuest.addEventListener("click", options.returnToQuest);
        container.querySelector(".entry-back")?.after(backToQuest);
      }
      const back = container.querySelector<HTMLAnchorElement>(".entry-back");
      if (back) {
        back.href = options.returnSearchHash ?? "#/search";
        back.addEventListener("click", (event) => {
          if (options.returnToSearch && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey && !event.defaultPrevented && event.button === 0) {
            event.preventDefault();
            options.returnToSearch();
          }
        });
      }
      const anchor = pageQuery.get("anchor");
      const questPosition = options.readQuestPosition?.();
      restoringQuest = true;
      const restored = restoreQuestPosition(container, response, questPosition);
      if (restored) activeStage = questPosition?.stage ?? null;
      if (!restored && options.guide && anchor === GUIDE_EXCERPT_ANCHOR) {
        const excerpt = container.querySelector<HTMLElement>(".guide-excerpt");
        if (excerpt) focusSection(excerpt);
      } else if (!restored && anchor && !widgetRoots.directory.reveal(anchor)) {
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
      restoringQuest = false;
      const guideKey = `classGuideState:${options.api.datasetId ?? "eldenring"}:${options.entityId}`;
      const guideDisclosures = [...container.querySelectorAll<HTMLDetailsElement>(".class-guide-disclosure")];
      if (guideDisclosures.length && typeof sessionStorage !== "undefined") {
        try {
          const raw = sessionStorage.getItem(guideKey);
          if (raw) {
            const saved = JSON.parse(raw) as { open?: string[]; scrollY?: number };
            const openSet = new Set(saved.open ?? []);
            for (const item of guideDisclosures) {
              if (item.dataset.guideGroup && openSet.has(item.dataset.guideGroup)) item.open = true;
            }
            if (typeof saved.scrollY === "number" && saved.scrollY > 0) {
              window.scrollTo?.(0, saved.scrollY);
            }
          }
        } catch { /* Ignore storage errors in restricted contexts. */ }
        const persistGuide = (): void => {
          try {
            const open = guideDisclosures
              .filter((item) => item.open && item.dataset.guideGroup)
              .map((item) => item.dataset.guideGroup!);
            sessionStorage.setItem(guideKey, JSON.stringify({ open, scrollY: window.scrollY }));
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
          api: options.api,
          entityId: canonicalId,
          query: pageQuery,
          updateQuery,
        }));
      }
      if (widgetRoots.crafting) {
        let craftingAnchorAdded = false;
        widgetDisposers.push(mountCraftingView(widgetRoots.crafting, {
          api: options.api,
          entityId: canonicalId,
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
            if (!restored && pageQuery.get("anchor") === "section-crafting") directory.reveal("section-crafting");
          },
        }));
      }
      disposeWidgets = () => {
        for (const dispose of widgetDisposers) dispose();
      };
    } catch (error) {
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      container.setAttribute("aria-busy", "false");
      const copy = errorCopy(error);
      const isNotFound = error instanceof ApiClientError && (error.status === 404 || error.code === "not_found");
      const panel = createStatePanel({
        kind: "error",
        title: copy.title,
        message: copy.message,
        ...(isNotFound ? { action: { label: t("返回检索", "Back to Search"), href: options.returnSearchHash ?? "#/search" } } : {}),
      });
      const retry = element("button", "button button--secondary", t("重试", "Retry"));
      retry.type = "button";
      retry.addEventListener("click", () => void run(next));
      panel.querySelector("div")?.append(retry);
      container.replaceChildren(panel);
    }
  };

  const backToTop = element("button", "back-to-top", t("↑ 返回顶部", "↑ Top"));
  backToTop.type = "button";
  backToTop.hidden = true;
  backToTop.setAttribute("aria-label", t("返回页面顶部", "Back to top"));
  backToTop.addEventListener("click", () => {
    window.scrollTo?.({
      top: 0,
      behavior: document.documentElement.dataset.reducedMotion === "true" ? "auto" : "smooth",
    });
  });
  const syncBackToTop = (): void => {
    if (disposed) return;
    backToTop.hidden = (window.scrollY ?? 0) <= 480;
  };
  document.body?.append(backToTop);
  window.addEventListener("scroll", syncBackToTop, { passive: true });
  syncBackToTop();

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
