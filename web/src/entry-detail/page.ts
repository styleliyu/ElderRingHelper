import { ApiClientError, type ApiClient } from "../api/client";
import type { DetailSection, EntryDetailResponse, EntryIdentity } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { mountCraftingView } from "./crafting-view";
import { mountEntryFeedback } from "./feedback";
import { mountQuestPlayer } from "../quest-player/view";
import { semanticFingerprint } from "../quest-player/state";
import { mountRelationView } from "./relation-view";
import { hasItemDescription, hasDetailContent, renderDetailSection, renderSameNameConfigurations } from "./registry";
import { entryHash } from "../router";
import { entryPicture } from "../components/entry-image";
import { revealQuestStage, restoreQuestPosition, type QuestPosition } from "./quest-navigation";
import {
  parseDetailState,
  toDetailRequestQuery,
  type DetailPageState,
} from "./state";

interface EntryDetailPageOptions {
  api: ApiClient;
  entityId: string;
  query: URLSearchParams;
  navigate: (hash: string) => void;
  currentUrl: () => string;
  saveEntry?: (id: string, label: string, entryType: string) => HTMLElement;
  compareEntry?: (id: string, label: string) => HTMLElement;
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

const TYPE_LABELS: Record<string, string> = {
  npc: "人物 / 生物（待分类）",
  weapon: "武器", ammo: "弹药", shield: "盾牌", armor: "防具", talisman: "护符",
  sorcery: "魔法", incantation: "祷告", spell: "法术", character: "人物", creature: "生物",
  boss: "首领", material: "材料", consumable: "消耗品", item: "物品", location: "地点",
  ash_of_war: "战灰", spirit_ash: "骨灰",
  skill: "战技",
};

interface DetailWidgetRoots {
  players?: { root: HTMLElement; section: DetailSection; fingerprint: string }[];
  relations?: HTMLElement;
  crafting?: HTMLElement;
}

function aliasKey(value: string | null | undefined): string {
  return (value ?? "")
    .normalize("NFKC")
    .toLocaleLowerCase()
    .replace(/[\p{P}\p{Z}]/gu, "");
}

function displayAliases(entry: EntryIdentity): string[] {
  const seen = new Set([aliasKey(entry.name_zh), aliasKey(entry.name_en)].filter(Boolean));
  return entry.aliases.filter((alias) => {
    const key = aliasKey(alias);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function renderResponse(
  container: HTMLElement,
  response: EntryDetailResponse,
  player: boolean | null = false,
  fingerprints: Map<DetailSection, string> = new Map(),
  datasetId = "eldenring",
  actions: Pick<EntryDetailPageOptions, "saveEntry" | "compareEntry"> = {},
): DetailWidgetRoots {
  container.setAttribute("aria-busy", "false");
  if (response.schema_version !== "entry-detail-v1" || response.status !== "found" || !response.entry) {
    container.replaceChildren(createStatePanel({
      kind: "error",
      title: "暂时无法显示这条资料",
      message: "详情格式与当前页面不兼容。请更新页面版本，或稍后再试。",
    }));
    return {};
  }

  const entry = response.entry;
  const isCharacter = entry.entity_type === "character" || entry.detail_kind === "character";
  const content = element("div", `entry-detail-content${isCharacter ? " character-detail" : ""}`);
  const back = element("a", "text-link entry-back", "← 返回检索");
  back.href = "#/search";
  const hero = element("header", "entry-heading");
  const badges = element("div", "entry-badges");
  badges.append(
    element("span", "detail-tag", TYPE_LABELS[entry.detail_kind] ?? TYPE_LABELS[entry.entity_type] ?? "词条"),
    element("span", "detail-tag", datasetId === "convergence" ? "法魂 Mod" : entry.is_dlc === null ? "本体 / DLC 待确认" : entry.is_dlc ? "黄金树幽影" : "游戏原版"),
  );
  const name = entry.name_zh ?? entry.name_en ?? "未命名词条";
  hero.append(badges, element("h1", undefined, name));
  if (entry.name_en && entry.name_en !== entry.name_zh) hero.append(element("p", "entry-name-en", entry.name_en));
  const aliases = displayAliases(entry);
  if (aliases.length) hero.append(element("p", "entry-aliases", `也称：${aliases.join("、")}`));
  if (entry.availability === "restricted_by_profile") {
    hero.append(element("p", "entry-restricted", "当前资料范围只提供此词条的基础信息。"));
  }
  const entryActions = element("div", "entry-actions");
  if (actions.saveEntry) entryActions.append(actions.saveEntry(entry.entity_id, name, entry.detail_kind));
  if (actions.compareEntry && entry.detail_kind === "weapon") entryActions.append(actions.compareEntry(entry.entity_id, name));
  if (entryActions.childElementCount) hero.append(entryActions);

  const picture = entryPicture(response.image, name);
  if (picture) {
    const text = element("div", "entry-heading-text");
    text.append(...Array.from(hero.childNodes));
    hero.classList.add("entry-heading--illustrated");
    hero.append(text, picture);
  }

  const sections = element("div", "detail-sections");
  if (response.remembrance_rewards?.length) {
    const exchange = element("section", "detail-section remembrance-rewards");
    exchange.append(element("h2", undefined, "追忆兑换记录"));
    const list = element("ul");
    for (const reward of response.remembrance_rewards) {
      const item = element("li"); const link = element("a", "text-link", reward.name_zh ?? reward.name_en ?? reward.entity_id);
      link.href = entryHash(reward.entity_id); item.append(link);
      if (reward.name_en && reward.name_zh) item.append(element("span", "entry-name-en", ` ${reward.name_en}`));
      if (reward.note) item.append(element('p', 'muted', reward.note));
      list.append(item);
    }
    exchange.append(list); sections.append(exchange);
  }
  if (response.same_name_configurations && response.same_name_configurations.length > 1) {
    sections.append(renderSameNameConfigurations(response.same_name_configurations, entry.entity_id));
  }
  const widgets: DetailWidgetRoots = {};
  const priority: Record<string, number> = isCharacter
    ? { biography: 0, questline: 1, dialogue_archive: 2, geography: 3, evidence: 10 }
    : { overview: 0, weapon: 1, armor: 1, equipment: 1, spell: 1, acquisition: 2, geography: 3, evidence: 10 };
  const orderedSections = [...response.sections].sort((a, b) => (priority[a.kind] ?? 5) - (priority[b.kind] ?? 5));
  const deferredEvidence: HTMLElement[] = [];
  for (const section of orderedSections) {
    if (!hasDetailContent(section, entry)) continue;
    if (section.kind === "relationship_summary") continue;
    if (section.kind === "overview" && !hasItemDescription(section, entry)) continue;
    if (player !== false && section.kind === "evidence") continue;
    if (player !== false && section.kind === "questline") {
      const root = element("div"); sections.append(root);
      root.dataset.sectionKind = "questline";
      if (player === true && fingerprints.has(section)) {
        (widgets.players ??= []).push({ root, section, fingerprint: fingerprints.get(section)! });
      } else root.append(element("p", "muted", "支线提示保护暂不可用。请重试，确认设置后再阅读。"));
    } else if (isCharacter && section.kind === "evidence") deferredEvidence.push(renderDetailSection(section, entry));
    else sections.append(renderDetailSection(section, entry));
  }
  const hasRelations = response.sections.some((section) => section.kind === "relationship_summary");
  if (response.links.relations && hasRelations) {
    widgets.relations = element("div", "detail-widget-root");
    widgets.relations.dataset.widget = "relations";
    const disclosure = element("details", "detail-disclosure");
    disclosure.append(element("summary", undefined, "人物关系"), widgets.relations);
    sections.append(disclosure);
  }
  if (response.links.crafting) {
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
  const sectionsNav = element("nav", "detail-directory");
  sectionsNav.setAttribute("aria-label", "词条章节");
  const jumpLabels: Record<string, string> = {
    overview: "说明", equipment: "装备效果", weapon: "武器数值", armor: "防具数值", spell: "法术需求", acquisition: "获取", geography: "地点",
    biography: "人物资料", questline: "支线", evidence: "来源",
  };
  for (const section of sections.children) {
    if (!(section instanceof HTMLElement)) continue;
    const label = jumpLabels[section.dataset.sectionKind ?? ""];
    if (!label) continue;
    const jump = element("button", "button button--quiet", label);
    jump.type = "button";
    jump.onclick = () => {
      const target = section.dataset.sectionKind === "questline"
        ? section.querySelector<HTMLDetailsElement>("details.quest-player") ?? section : section;
      if (target instanceof HTMLDetailsElement) target.open = true;
      target.tabIndex = -1;
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "start" });
    };
    sectionsNav.append(jump);
  }
  content.append(back, hero);
  if (sectionsNav.childElementCount > 1) content.append(sectionsNav);
  content.append(sections);
  container.replaceChildren(content);
  return widgets;
}

function errorCopy(error: unknown): { title: string; message: string } {
  if (error instanceof ApiClientError) {
    if (error.status === 404 || error.code === "not_found") {
      return { title: "没有找到这个词条", message: "它可能已改名、不在当前资料范围内，或链接不完整。" };
    }
    if (error.status === 422) {
      return { title: "资料条件无法使用", message: "请刷新页面后重试。" };
    }
    if (error.kind === "timeout") return { title: "加载时间过长", message: "资料库没有及时响应，请稍后重试。" };
    if (error.kind === "network") return { title: "无法连接资料库", message: "请检查网络后重试。" };
  }
  return { title: "详情加载失败", message: "页面已保留当前链接，可以直接重试。" };
}

export function mountEntryDetailPage(container: HTMLElement, options: EntryDetailPageOptions): () => void {
  const state = parseDetailState(new URLSearchParams());
  const pageQuery = new URLSearchParams(options.query);
  for (const key of ["version", "context", "upgrade", "affinity"]) pageQuery.delete(key);
  let disposed = false;
  let requestController: AbortController | null = null;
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
      const closest = stages.filter((stage) => stage.getBoundingClientRect().top <= 120).at(-1) ?? stages[0];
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
        pageQuery.set("anchor", activeStage);
        options.updateQuestAnchor?.(activeStage);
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
    options.navigate(`#/entry/${encodeURIComponent(options.entityId)}${suffix}`);
  };

  const run = async (next: DetailPageState): Promise<void> => {
    requestController?.abort();
    disposeWidgets?.();
    disposeWidgets = null;
    const controller = new AbortController();
    requestController = controller;
    const sequence = ++requestSequence;
    container.setAttribute("aria-busy", "true");
    container.replaceChildren(createStatePanel({ kind: "loading", title: "正在整理词条", message: "正在读取资料。" }));
    try {
      const response = await options.api.entryDetail<EntryDetailResponse>(
        options.entityId,
        toDetailRequestQuery(next),
        controller.signal,
      );
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      if (response.entry.detail_kind === "skill") {
        const section = response.sections.find((item) => item.kind === "skill");
        const records = Array.isArray(section?.data?.records) ? section.data.records : [];
        const first = records[0] as { canonical_target?: unknown } | undefined;
        if (typeof first?.canonical_target === "string" && first.canonical_target.startsWith("er:weapon:")) {
          const [entityId, anchor] = first.canonical_target.split("#", 2);
          options.navigate(`${entryHash(entityId ?? first.canonical_target)}${anchor ? `?anchor=${encodeURIComponent(anchor)}` : ""}`);
          return;
        }
      }
      let player: boolean | null = false;
      const fingerprints = new Map<DetailSection, string>();
      if (response.sections.some(section => section.kind === "questline" && section.data)) {
        try {
          const diagnostic = typeof options.api.diagnostics === "function" ? await options.api.diagnostics(controller.signal) : null;
          player = diagnostic?.capabilities.quest_player_enabled === true;
          if (player) {
            for (const section of response.sections.filter(section => section.kind === "questline" && section.data)) {
              fingerprints.set(section, await semanticFingerprint(section.data as unknown as import("../api/types").QuestlineData));
            }
          }
        } catch { player = null; }
      }
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      const widgetRoots = renderResponse(container, response, player, fingerprints, options.api.datasetId, options);
      if (response.weapon_affinities) {
        const field = element("label", "field reinforcement-selector weapon-affinity-selector");
        field.append(element("span", "field__label", "武器质变"));
        const select = element("select");
        for (const variant of response.weapon_affinities.variants) {
          const option = element("option", undefined, variant.label);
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
      if (response.reinforcement) {
        const field = element("label", "field reinforcement-selector");
        field.append(element("span", "field__label", "骨灰强化等级"));
        const select = element("select");
        for (const variant of response.reinforcement.variants) {
          const option = element("option", undefined, `+${variant.upgrade_level}`);
          option.value = variant.entity_id;
          option.selected = variant.entity_id === response.entry.entity_id;
          select.append(option);
        }
        select.addEventListener("change", () => options.navigate(entryHash(select.value)));
        field.append(select);
        container.querySelector(".detail-sections")?.prepend(field);
      }
      renderedResponse = response;
      if (options.returnToQuest) {
        const backToQuest = element("button", "text-link quest-return", "← 返回支线步骤");
        backToQuest.type = "button";
        backToQuest.addEventListener("click", options.returnToQuest);
        container.querySelector(".entry-back")?.after(backToQuest);
      }
      const back = container.querySelector<HTMLAnchorElement>(".entry-back");
      if (back) {
        back.href = options.returnSearchHash ?? "#/search";
        back.addEventListener("click", (event) => {
          if (options.returnToSearch && !event.ctrlKey && !event.metaKey && !event.shiftKey && event.button === 0) {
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
      if (!restored && anchor) {
        activeStage = anchor;
        if (!revealQuestStage(container, anchor)) document.getElementById(anchor)?.scrollIntoView({ block: "start" });
      }
      restoringQuest = false;
      const widgetDisposers: (() => void)[] = [];
      for (const item of widgetRoots.players ?? []) widgetDisposers.push(mountQuestPlayer(item.root, item.section, response, item.fingerprint, options.api.datasetId));
      const feedbackRoot = element("div");
      container.querySelector(".detail-sections")?.append(feedbackRoot);
      widgetDisposers.push(mountEntryFeedback(feedbackRoot, options.api, options.entityId, response.build_id,
        [...container.querySelectorAll<HTMLElement>('[data-section-kind="acquisition"], [data-section-kind="geography"], [data-section-kind="weapon"], [data-section-kind="armor"]')]));
      if (widgetRoots.relations) {
        widgetDisposers.push(mountRelationView(widgetRoots.relations, {
          api: options.api,
          entityId: options.entityId,
          query: pageQuery,
          updateQuery,
        }));
      }
      if (widgetRoots.crafting) {
        widgetDisposers.push(mountCraftingView(widgetRoots.crafting, {
          api: options.api,
          entityId: options.entityId,
          query: pageQuery,
          gameVersion: next.gameVersion,
          updateQuery,
        }));
      }
      disposeWidgets = () => {
        for (const dispose of widgetDisposers) dispose();
      };
    } catch (error) {
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      container.setAttribute("aria-busy", "false");
      const copy = errorCopy(error);
      const panel = createStatePanel({ kind: "error", title: copy.title, message: copy.message });
      const retry = element("button", "button button--secondary", "重试");
      retry.type = "button";
      retry.addEventListener("click", () => void run(next));
      panel.querySelector("div")?.append(retry);
      container.replaceChildren(panel);
    }
  };

  void run(state);
  return () => {
    disposed = true;
    if (positionTimer !== null) clearTimeout(positionTimer);
    container.removeEventListener("click", questClick);
    container.removeEventListener("toggle", saveQuestPosition, true);
    container.removeEventListener("focusin", saveQuestPosition);
    window.removeEventListener("scroll", scrollPosition);
    requestController?.abort();
    disposeWidgets?.();
  };
}
