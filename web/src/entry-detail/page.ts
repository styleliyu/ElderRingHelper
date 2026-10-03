import { ApiClientError, type ApiClient } from "../api/client";
import type { DetailSection, EntryDetailResponse, EntryIdentity, WeaponDetailData } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { mountCraftingView } from "./crafting-view";
import { mountEntryFeedback } from "./feedback";
import { mountQuestPlayer } from "../quest-player/view";
import { semanticFingerprint } from "../quest-player/state";
import { mountRelationView } from "./relation-view";
import { renderDetailSection, sourceSummary } from "./registry";
import { entryHash } from "../router";
import { revealQuestStage, restoreQuestPosition, type QuestPosition } from "./quest-navigation";
import {
  parseDetailState,
  serializeDetailState,
  toDetailRequestQuery,
  validateDetailState,
  type DetailPageState,
} from "./state";

interface EntryDetailPageOptions {
  api: ApiClient;
  entityId: string;
  query: URLSearchParams;
  navigate: (hash: string) => void;
  currentUrl: () => string;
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
  weapon: "武器", ammo: "弹药", shield: "盾牌", armor: "防具", talisman: "护符",
  sorcery: "魔法", incantation: "祷告", spell: "法术", character: "人物", creature: "生物",
  boss: "首领", material: "材料", consumable: "消耗品", item: "物品", location: "地点",
  ash_of_war: "战灰", spirit_ash: "骨灰",
  skill: "战技",
};

const AFFINITY_LABELS: Record<string, string> = {
  standard: "普通", heavy: "厚重", keen: "锋利", quality: "优质", fire: "火焰",
  flame_art: "焰术", lightning: "雷电", sacred: "神圣", magic: "魔力", cold: "寒冷",
  poison: "毒", blood: "血", occult: "神秘",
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

function stateFromForm(form: HTMLFormElement): DetailPageState {
  const data = new FormData(form);
  const upgrade = String(data.get("upgrade") ?? "").trim();
  return {
    gameVersion: String(data.get("version") ?? "").trim(),
    context: String(data.get("context") ?? "") as DetailPageState["context"],
    upgradeLevel: upgrade && /^\d+$/.test(upgrade) ? Number(upgrade) : null,
    affinity: String(data.get("affinity") ?? "").trim(),
  };
}

function setFormState(form: HTMLFormElement, state: DetailPageState): void {
  const set = (name: string, value: string) => {
    const input = form.elements.namedItem(name);
    if (input instanceof HTMLInputElement || input instanceof HTMLSelectElement) input.value = value;
  };
  set("version", state.gameVersion);
  set("context", state.context);
  set("upgrade", state.upgradeLevel === null ? "" : String(state.upgradeLevel));
  set("affinity", state.affinity);
}

function createControls(state: DetailPageState): HTMLFormElement {
  const form = element("form", "detail-controls");
  form.setAttribute("aria-label", "资料条件");
  const intro = element("div", "detail-controls__heading");
  intro.append(element("h2", undefined, "资料条件"), element("p", "muted", "按版本或玩法查看服务端提供的对应记录。"));

  const fields = element("div", "detail-control-grid");
  const versionLabel = element("label", "field");
  versionLabel.append(element("span", "field__label", "游戏版本"));
  const version = element("input");
  version.name = "version";
  version.placeholder = "使用当前资料版本";
  version.maxLength = 40;
  versionLabel.append(version);

  const contextLabel = element("label", "field");
  contextLabel.append(element("span", "field__label", "玩法环境"));
  const context = element("select");
  context.name = "context";
  for (const [value, label] of [["", "全部"], ["pve", "PVE"], ["pvp", "PVP"]] as const) {
    const option = element("option", undefined, label);
    option.value = value;
    context.append(option);
  }
  contextLabel.append(context);

  const upgradeLabel = element("label", "field");
  upgradeLabel.dataset.mechanicControl = "upgrade";
  upgradeLabel.append(element("span", "field__label", "强化等级"));
  const upgrade = element("input");
  upgrade.type = "number";
  upgrade.name = "upgrade";
  upgrade.min = "0";
  upgrade.max = "25";
  upgrade.placeholder = "例如 10";
  upgradeLabel.append(upgrade);

  const affinityLabel = element("label", "field");
  affinityLabel.dataset.mechanicControl = "affinity";
  affinityLabel.append(element("span", "field__label", "质变"));
  const affinity = element("select");
  affinity.name = "affinity";
  const affinityPlaceholder = element("option", undefined, "全部质变");
  affinityPlaceholder.value = "";
  affinity.append(affinityPlaceholder);
  affinityLabel.append(affinity);

  fields.append(versionLabel, contextLabel, upgradeLabel, affinityLabel);
  const actions = element("div", "detail-control-actions");
  const apply = element("button", "button button--primary", "更新资料");
  apply.type = "submit";
  const reset = element("button", "button button--quiet", "清除条件");
  reset.type = "reset";
  const validation = element("p", "form-error");
  validation.dataset.detailValidation = "";
  validation.hidden = true;
  actions.append(apply, reset);
  form.append(intro, fields, actions, validation);
  setFormState(form, state);
  return form;
}

function configureControls(form: HTMLFormElement, response: EntryDetailResponse): void {
  const kinds = new Set(response.sections.map((section) => section.kind));
  const hasWeapon = kinds.has("weapon");
  const weaponData = response.sections.find((section) => section.kind === "weapon")?.data as WeaponDetailData | null | undefined;
  const levels = weaponData?.available_upgrade_levels;
  const hasUpgradable = hasWeapon && (levels === undefined || levels.length > 0) || kinds.has("equipment");
  form.querySelector<HTMLElement>("[data-mechanic-control=upgrade]")!.hidden = !hasUpgradable;
  const upgrade = form.elements.namedItem("upgrade");
  if (upgrade instanceof HTMLInputElement) {
    upgrade.max = String(levels?.length ? Math.max(...levels) : 25);
    upgrade.placeholder = levels?.length ? "+0" : "";
  }
  const weapon = response.sections.find((section) => section.kind === "weapon");
  const data = weapon?.data as WeaponDetailData | null | undefined;
  const affinities = data?.available_affinities ?? [];
  const supportsAffinity = hasWeapon && data?.supports_affinity === true && affinities.length > 0;
  const affinityLabel = form.querySelector<HTMLElement>("[data-mechanic-control=affinity]")!;
  affinityLabel.hidden = !supportsAffinity;
  const select = affinityLabel.querySelector<HTMLSelectElement>("select");
  if (select) {
    const selected = select.value;
    select.replaceChildren();
    const all = element("option", undefined, data?.stats.some((stat) => stat.projection_version === "p10-equipment-v1") ? "默认普通" : "全部质变");
    all.value = "";
    select.append(all);
    for (const value of affinities) {
      const option = element("option", undefined, AFFINITY_LABELS[value] ?? value);
      option.value = value;
      select.append(option);
    }
    select.value = affinities.includes(selected) ? selected : "";
  }
}

function collectSources(sections: DetailSection[]): string[] {
  const sources = sections.flatMap((section) => [
    ...section.source_refs,
    ...(Array.isArray(section.data?.items)
      ? section.data.items.flatMap((item) => {
        const row = item !== null && typeof item === "object" ? item as Record<string, unknown> : {};
        return Array.isArray(row.source_refs) ? row.source_refs : [];
      })
      : []),
  ]);
  return sourceSummary(sources.filter((source): source is DetailSection["source_refs"][number] =>
    source !== null && typeof source === "object" && typeof (source as { source_id?: unknown }).source_id === "string"));
}

function renderResponse(
  container: HTMLElement,
  controls: HTMLFormElement,
  response: EntryDetailResponse,
  player: boolean | null = false,
  fingerprints: Map<DetailSection, string> = new Map(),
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

  configureControls(controls, response);
  const entry = response.entry;
  const content = element("div", "entry-detail-content");
  const back = element("a", "text-link entry-back", "← 返回检索");
  back.href = "#/search";
  const hero = element("header", "entry-heading");
  const badges = element("div", "entry-badges");
  badges.append(
    element("span", "detail-tag", TYPE_LABELS[entry.detail_kind] ?? TYPE_LABELS[entry.entity_type] ?? "词条"),
    element("span", "detail-tag", entry.is_dlc ? "黄金树幽影" : "艾尔登法环"),
  );
  const name = entry.name_zh ?? entry.name_en ?? "未命名词条";
  hero.append(badges, element("h1", undefined, name));
  if (entry.name_en && entry.name_en !== entry.name_zh) hero.append(element("p", "entry-name-en", entry.name_en));
  const aliases = displayAliases(entry);
  if (aliases.length) hero.append(element("p", "entry-aliases", `也称：${aliases.join("、")}`));
  if (entry.availability === "restricted_by_profile") {
    hero.append(element("p", "entry-restricted", "当前资料范围只提供此词条的基础信息。"));
  }

  const sections = element("div", "detail-sections");
  const widgets: DetailWidgetRoots = {};
  for (const section of response.sections) {
    if (player !== false && section.kind === "evidence") continue;
    if (player !== false && section.kind === "questline") {
      const root = element("div"); sections.append(root);
      if (player === true && fingerprints.has(section)) {
        (widgets.players ??= []).push({ root, section, fingerprint: fingerprints.get(section)! });
      } else root.append(element("p", "muted", "支线提示保护暂不可用。请重试，确认设置后再阅读。"));
    } else sections.append(renderDetailSection(section, entry));
  }
  const hasRelations = response.sections.some((section) => section.kind === "relationship_summary");
  if (response.links.relations && hasRelations) {
    widgets.relations = element("div", "detail-widget-root");
    widgets.relations.dataset.widget = "relations";
    sections.append(widgets.relations);
  }
  if (response.links.crafting) {
    widgets.crafting = element("div", "detail-widget-root");
    widgets.crafting.dataset.widget = "crafting";
    sections.append(widgets.crafting);
  }

  const sourceLabels = collectSources(response.sections.filter(section => player === false || !["questline", "evidence"].includes(section.kind)));
  if (sourceLabels.length) {
    const provenance = element("aside", "source-summary");
    provenance.append(element("h2", undefined, "资料来源"));
    const tags = element("div", "detail-tag-list");
    for (const label of sourceLabels) tags.append(element("span", "detail-tag", label));
    provenance.append(tags, element("p", "muted", "来源信息已按当前可用范围整理。"));
    sections.append(provenance);
  }
  content.append(back, hero, controls, sections);
  container.replaceChildren(content);
  return widgets;
}

function errorCopy(error: unknown): { title: string; message: string } {
  if (error instanceof ApiClientError) {
    if (error.status === 404 || error.code === "not_found") {
      return { title: "没有找到这个词条", message: "它可能已改名、不在当前资料范围内，或链接不完整。" };
    }
    if (error.status === 422) {
      return { title: "资料条件无法使用", message: "请清除版本、强化或质变条件后重试。" };
    }
    if (error.kind === "timeout") return { title: "加载时间过长", message: "资料库没有及时响应，请稍后重试。" };
    if (error.kind === "network") return { title: "无法连接资料库", message: "请确认本地服务正在运行，然后重试。" };
  }
  return { title: "详情加载失败", message: "页面已保留当前链接，可以直接重试。" };
}

export function mountEntryDetailPage(container: HTMLElement, options: EntryDetailPageOptions): () => void {
  let state = parseDetailState(options.query);
  const pageQuery = new URLSearchParams(options.query);
  let disposed = false;
  let requestController: AbortController | null = null;
  let disposeWidgets: (() => void) | null = null;
  let requestSequence = 0;
  const controls = createControls(state);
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
  const actions = controls.querySelector(".detail-control-actions");
  if (actions) {
    const copy = element("button", "button button--quiet", "复制当前链接");
    copy.type = "button";
    const copyStatus = element("span", "copy-status");
    copyStatus.setAttribute("aria-live", "polite");
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(options.currentUrl());
        copyStatus.textContent = "链接已复制";
      } catch {
        copyStatus.textContent = "无法自动复制，请从地址栏复制";
      }
    });
    actions.append(copy, copyStatus);
  }

  const updateQuery = (updates: Record<string, string | null>): void => {
    for (const [key, value] of Object.entries(updates)) {
      if (value === null || value === "") pageQuery.delete(key);
      else pageQuery.set(key, value);
    }
    const suffix = pageQuery.size ? `?${pageQuery.toString()}` : "";
    options.navigate(`#/entry/${encodeURIComponent(options.entityId)}${suffix}`);
  };

  const navigate = (next: DetailPageState): void => {
    for (const key of ["version", "context", "upgrade", "affinity"]) pageQuery.delete(key);
    for (const [key, value] of serializeDetailState(next)) pageQuery.set(key, value);
    updateQuery({});
  };

  const run = async (next: DetailPageState): Promise<void> => {
    const invalid = validateDetailState(next);
    const validation = controls.querySelector<HTMLElement>("[data-detail-validation]");
    if (invalid) {
      if (validation) {
        validation.textContent = invalid;
        validation.hidden = false;
      }
      return;
    }
    if (validation) validation.hidden = true;
    requestController?.abort();
    disposeWidgets?.();
    disposeWidgets = null;
    const controller = new AbortController();
    requestController = controller;
    const sequence = ++requestSequence;
    container.setAttribute("aria-busy", "true");
    container.replaceChildren(createStatePanel({ kind: "loading", title: "正在整理词条", message: "正在读取适合当前条件的资料。" }));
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
      state = next;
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
      const widgetRoots = renderResponse(container, controls, response, player, fingerprints);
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
      for (const item of widgetRoots.players ?? []) widgetDisposers.push(mountQuestPlayer(item.root, item.section, response, item.fingerprint));
      const feedbackRoot = element("div");
      container.querySelector(".detail-sections")?.append(feedbackRoot);
      widgetDisposers.push(mountEntryFeedback(feedbackRoot, options.api, options.entityId, response.build_id));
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

  controls.addEventListener("submit", (event) => {
    event.preventDefault();
    const next = stateFromForm(controls);
    const invalid = validateDetailState(next);
    if (invalid) {
      const validation = controls.querySelector<HTMLElement>("[data-detail-validation]");
      if (validation) {
        validation.textContent = invalid;
        validation.hidden = false;
      }
      return;
    }
    navigate(next);
    void run(next);
  });
  controls.addEventListener("reset", (event) => {
    event.preventDefault();
    const empty = parseDetailState(new URLSearchParams());
    setFormState(controls, empty);
    navigate(empty);
    void run(empty);
  });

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
