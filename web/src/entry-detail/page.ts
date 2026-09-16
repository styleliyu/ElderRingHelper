import { ApiClientError, type ApiClient } from "../api/client";
import type { DetailSection, EntryDetailResponse } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { mountCraftingView } from "./crafting-view";
import { mountRelationView } from "./relation-view";
import { renderDetailSection, sourceSummary } from "./registry";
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
};

const CRAFTING_KINDS = new Set([
  "weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "spell",
  "material", "consumable", "item", "ash_of_war", "spirit_ash",
]);

interface DetailWidgetRoots {
  relations?: HTMLElement;
  crafting?: HTMLElement;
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
  for (const [value, label] of [["", "全部"], ["shared", "通用"], ["pve", "PVE"], ["pvp", "PVP"]] as const) {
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
  for (const [value, label] of [
    ["", "全部质变"], ["standard", "普通"], ["heavy", "厚重"], ["keen", "锋利"], ["quality", "优质"],
    ["fire", "火焰"], ["flame_art", "焰术"], ["lightning", "雷电"], ["sacred", "神圣"], ["magic", "魔力"],
    ["cold", "寒冷"], ["poison", "毒"], ["blood", "血"], ["occult", "神秘"],
  ] as const) {
    const option = element("option", undefined, label);
    option.value = value;
    affinity.append(option);
  }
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
  const hasUpgradable = hasWeapon || kinds.has("armor") || kinds.has("equipment");
  form.querySelector<HTMLElement>("[data-mechanic-control=upgrade]")!.hidden = !hasUpgradable;
  form.querySelector<HTMLElement>("[data-mechanic-control=affinity]")!.hidden = !hasWeapon;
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
  if (entry.aliases.length) hero.append(element("p", "entry-aliases", `也称：${entry.aliases.join("、")}`));
  if (entry.availability === "restricted_by_profile") {
    hero.append(element("p", "entry-restricted", "当前资料范围只提供此词条的基础信息。"));
  }

  const sections = element("div", "detail-sections");
  for (const section of response.sections) sections.append(renderDetailSection(section, entry));
  const widgets: DetailWidgetRoots = {};
  const hasRelations = response.sections.some((section) => section.kind === "relationship_summary");
  if (response.links.relations && hasRelations) {
    widgets.relations = element("div", "detail-widget-root");
    widgets.relations.dataset.widget = "relations";
    sections.append(widgets.relations);
  }
  if (response.links.crafting && CRAFTING_KINDS.has(entry.detail_kind)) {
    widgets.crafting = element("div", "detail-widget-root");
    widgets.crafting.dataset.widget = "crafting";
    sections.append(widgets.crafting);
  }

  const sourceLabels = collectSources(response.sections);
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
      state = next;
      const widgetRoots = renderResponse(container, controls, response);
      const widgetDisposers: (() => void)[] = [];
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
    requestController?.abort();
    disposeWidgets?.();
  };
}
