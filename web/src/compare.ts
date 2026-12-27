import type { ApiClient } from "./api/client";
import type { EntryDetailResponse } from "./api/types";
import { matchesSettings } from "./compare-basis";
import { renderComparisonControls } from "./compare-controls";
import {
  affinityName, compareGroupForType, compareGroupLabel, comparisonDatasetName, enemyPhaseLabel, enemyStats, entryType,
  GROUP_TYPES, node, typeDisplayLabel, weaponStat, type CompareDatasetChoice,
} from "./compare-fields";
import { comparisonPicker } from "./compare-picker";
import { comparisonPlanPanel } from "./compare-plan-panel";
import { currentComparisonPlan } from "./compare-plans";
import { attributeChecker } from "./compare-requirements";
import { compareSlotsHash, type CompareSlot, type Slots } from "./compare-state";
import { renderComparisonData, type ComparisonFilterState } from "./compare-table";
import { entryThumbnail } from "./components/entry-image";
import { createStatePanel } from "./components/state-panel";
import { statContext } from "./entry-detail/registry";
import { detailHash, serializeDetailState, toDetailRequestQuery, type DetailPageState } from "./entry-detail/state";
import { datasetReferenceLabel, datasetVersion } from "./dataset-selection";
import { t } from "./i18n";
import { entryLabel, readableEntryText } from "./saved-label";
import { datasetComparisonHash, datasetHref } from "./router";
import "./compare.css";

export {
  compareGroupForType, compareGroupLabel, isComparableType, matchedContext,
  type CompareGroup, type CompareDatasetChoice,
} from "./compare-fields";
export {
  compareHash, compareSlotsHash, normalizeDatasetParam, parseCompareSlots, type CompareSlot, type ComparisonEntry,
} from "./compare-state";

export interface MountComparisonOptions {
  slots: Slots;
  defaultDataset: string;
  datasets?: CompareDatasetChoice[];
  selectedDatasets?: string[];
  returnSearchHash?: string;
  onSlotsChange?: (slots: Slots, hash: string) => void;
  onSlotsRead?: (slots: Slots) => void;
}

type Side = 0 | 1;

interface SlotLoad {
  key: string;
  request?: AbortController;
  response?: EntryDetailResponse;
  failed?: boolean;
}

const SIDES = [0, 1] as const;

function button(label: string, action: () => void, extraClass = ""): HTMLButtonElement {
  const control = node("button", ("button button--quiet " + extraClass).trim(), label);
  control.type = "button";
  control.onclick = action;
  return control;
}

function detailState(slot: CompareSlot, guide: boolean): DetailPageState {
  return {
    gameVersion: "",
    context: guide ? "" : slot.context ?? "",
    upgradeLevel: guide ? null : slot.upgrade ?? null,
    affinity: guide ? "" : slot.affinity ?? "",
  };
}

function entryName(data: EntryDetailResponse): string {
  return entryLabel(data.entry.entity_id, data.entry.name_zh, data.entry.name_en);
}

function confirmedIdentity(slot: CompareSlot, detail: EntryDetailResponse): boolean {
  if (!detail?.entry || !Array.isArray(detail.sections) || (detail.status && detail.status !== "found")
      || (detail.schema_version && detail.schema_version !== "entry-detail-v1")) return false;
  if (detail.entry.entity_id === slot.id) return true;
  const group = detail.weapon_affinities;
  return Boolean(group && group.canonical_entity_id === detail.entry.entity_id
    && group.variants.some(variant => variant.entity_id === slot.id));
}

function scopeLabel(context: CompareSlot["context"]): string {
  if (!context) return "";
  return context === "shared" ? t("通用", "Shared") : context === "pvp" ? "PvP" : "PvE";
}

function weaponConfiguration(response: EntryDetailResponse, slot: CompareSlot, showVersion = false): string {
  const stat = weaponStat(response);
  if (!stat) return "";
  const detail = statContext({ ...stat, affinity: stat.affinity && affinityName(stat.affinity), context: null }, showVersion);
  const context = stat.context === "shared" ? slot.context ?? stat.context : stat.context;
  return [detail, scopeLabel(context ?? undefined)].filter(Boolean).join(" · ");
}

function displayVersion(choice?: CompareDatasetChoice, response?: EntryDetailResponse): string {
  const reference = choice ?? { id: "", label: "", available: false };
  return datasetVersion(reference) || datasetVersion({ ...reference, release: undefined,
    version: response?.data_version || reference.version });
}

function copySlots(slots: Slots): Slots {
  return [slots[0] ? { ...slots[0] } : null, slots[1] ? { ...slots[1] } : null];
}

export function mountComparison(host: HTMLElement, api: ApiClient, input: string[] | MountComparisonOptions): () => void {
  const legacy = Array.isArray(input);
  const current = legacy ? (api.datasetId ?? "eldenring") : input.defaultDataset;
  const defaults = [{ id: current, label: datasetReferenceLabel(current), available: true }];
  const selected = !legacy ? input.selectedDatasets ?? [] : [];
  const priority = (id: string) => selected.includes(id) ? selected.indexOf(id) : selected.length;
  const choices: CompareDatasetChoice[] = (legacy ? defaults : input.datasets ?? defaults)
    .filter(choice => choice.available).sort((a, b) => priority(a.id) - priority(b.id));
  const choicesById = new Map(choices.map(choice => [choice.id, choice]));
  const defaultDataset = choicesById.has(current) ? current : choices[0]?.id ?? current;
  const labelFor = (id: string): string => {
    const choice = choicesById.get(id);
    return choice ? comparisonDatasetName(choice) : datasetReferenceLabel(id);
  };
  const isGuide = (id: string) => Boolean(choicesById.get(id)?.mod_collection);
  const client = (id: string): ApiClient => {
    if ((api.datasetId ?? current) === id) return api;
    return api.forDataset(id);
  };
  const slots: Slots = legacy
    ? [
      input[0]?.trim() ? { dataset: current, id: input[0].trim() } : null,
      input[1]?.trim() ? { dataset: current, id: input[1].trim() } : null,
    ] : copySlots(input.slots);
  for (const slot of slots) {
    if (!slot || !isGuide(slot.dataset)) continue;
    delete slot.upgrade;
    delete slot.affinity;
    delete slot.phase;
    delete slot.context;
  }
  const datasets: [string, string] = [
    slots[0]?.dataset ?? defaultDataset,
    slots[1]?.dataset ?? choices.find(choice => choice.id !== (slots[0]?.dataset ?? defaultDataset)
      && selected.includes(choice.id))?.id ?? defaultDataset,
  ];
  const loads: [SlotLoad, SlotLoad] = [{ key: "" }, { key: "" }];
  const requirements = attributeChecker();
  let statFilter: ComparisonFilterState = {};
  let disposed = false;
  let restoreControl: string | undefined;
  let independent = false;
  let sharing = 0;

  const workbench = node("div", "compare-workbench");
  const nav = node("div", "compare-toolbar");
  const back = node("a", "text-link", t("← 返回检索", "← Back to search"));
  back.href = !legacy && input.returnSearchHash?.startsWith("#/search") ? input.returnSearchHash : "#/search";
  const count = node("span", "compare-count");
  function jumpTo(target: HTMLElement): void {
    target.tabIndex = -1;
    target.focus({ preventScroll: true });
    target.scrollIntoView?.({ block: "start" });
  }
  const jump = button(t("查看结果 ↓", "See results ↓"), () => {
    jumpTo(results.querySelector<HTMLElement>(".comparison-notice, .comparison-filter, .comparison-table") ?? results);
  }, "compare-jump");
  const shareStatus = node("span", "muted");
  shareStatus.setAttribute("role", "status");
  const share = button(t("复制对比链接", "Copy link"), async () => {
    const request = ++sharing;
    const path = datasetHref(current, compareSlotsHash(slots));
    try {
      await navigator.clipboard.writeText(new URL(path, window.location.origin).href);
      if (request === sharing) shareStatus.textContent = t("链接已复制", "Link copied");
    } catch {
      if (request === sharing) shareStatus.textContent = t("请从地址栏复制", "Copy from the address bar");
    }
  });
  share.dataset.action = "copy-comparison";
  const swap = button(t("左右互换", "Swap sides"), () => {
    if (statFilter.baseline !== undefined) statFilter.baseline = statFilter.baseline ? 0 : 1;
    [slots[0], slots[1]] = [slots[1], slots[0]];
    [datasets[0], datasets[1]] = [datasets[1], datasets[0]];
    [loads[0], loads[1]] = [loads[1], loads[0]];
    for (const side of SIDES) {
      if (loads[side].request) abort(side);
      cards[side].select.value = datasets[side];
      cards[side].picker.reset();
      cards[side].picker.input.value = "";
    }
    update();
  }, "compare-swap");
  const clear = button(t("清空两侧", "Clear both"), () => {
    requirements.reset();
    for (const side of SIDES) {
      slots[side] = null;
      cards[side].picker.reset();
      cards[side].picker.input.value = "";
    }
    update();
    cards[0].select.focus();
  });
  nav.append(back, count, jump, swap, clear, share, shareStatus);
  const slotBar = node("div", "compare-workbench-slots");
  const controls = node("div", "comparison-controls");
  controls.hidden = true;
  const results = node("section", "compare-results");
  results.setAttribute("aria-live", "polite");
  if (!legacy) workbench.append(nav, slotBar);
  workbench.append(controls, results);
  host.replaceChildren(workbench);

  function groupConstraint(side: Side) {
    return compareGroupForType(slots[side ? 0 : 1]?.type);
  }

  function choose(side: Side, slot: CompareSlot | null): void {
    statFilter = statFilter.baseline === undefined || statFilter.baseline === side ? {} : { baseline: statFilter.baseline };
    slots[side] = slot;
    cards[side].picker.reset();
    cards[side].picker.input.value = "";
    update();
    const target = slot && !slots[side ? 0 : 1] ? cards[side ? 0 : 1] : cards[side];
    target.select.focus({ preventScroll: true });
  }

  function makeCard(side: Side) {
    const card = node("section", "compare-slot-card");
    card.dataset.compareSide = side === 0 ? "left" : "right";
    const sideLabel = side ? t("右侧词条", "Right entry") : t("左侧词条", "Left entry");
    card.setAttribute("aria-label", sideLabel);
    const header = node("div", "compare-slot-card__header");
    const badge = node("span", "compare-slot-card__badge", sideLabel);
    const select = node("select", "compare-slot-card__dataset");
    select.setAttribute("aria-label", side ? t("右侧资料库", "Right dataset") : t("左侧资料库", "Left dataset"));
    const active = node("optgroup");
    active.label = t("已选资料库", "Selected datasets");
    const other = node("optgroup");
    other.label = t("其他资料库", "Other datasets");
    const grouped = selected.length > 1 && choices.some(choice => !selected.includes(choice.id));
    for (const choice of choices) {
      const option = new Option(labelFor(choice.id), choice.id, false, choice.id === datasets[side]);
      const version = datasetVersion(choice);
      if (version) option.title = version;
      const target = grouped ? selected.includes(choice.id) ? active : other : select;
      target.append(option);
    }
    if (active.childElementCount) select.append(active);
    if (other.childElementCount) select.append(other);
    header.append(badge, select);
    const selectedBox = node("div", "compare-slot-card__selected");
    const picker = comparisonPicker({
      side, dataset: () => datasets[side], client, typeLabel: typeDisplayLabel,
      allowedTypes: () => {
        const group = groupConstraint(side);
        return group ? [...GROUP_TYPES[group]] : Object.values(GROUP_TYPES).flat();
      },
      open: () => cards[side ? 0 : 1].picker.close(),
      select: slot => choose(side, slot),
    });
    select.onchange = () => {
      if (!choicesById.has(select.value) || select.value === datasets[side]) return;
      const oldName = loads[side].response ? entryName(loads[side].response!) : slots[side]?.label;
      const previous = slots[side];
      datasets[side] = select.value;
      picker.reset();
      // Entity IDs are local to one dataset. A previous name is only a search suggestion.
      slots[side] = null;
      if (previous) {
        if (!picker.input.value && oldName) picker.input.value = oldName;
        update();
      } else {
        render();
      }
    };
    card.append(header, selectedBox, picker.root);
    if (!legacy) slotBar.append(card);
    return { card, selectedBox, select, picker };
  }

  const cards = [makeCard(0), makeCard(1)] as const;
  const constraints = [groupConstraint(0), groupConstraint(1)];
  const plans = legacy ? null : comparisonPlanPanel({
    registry: choicesById,
    describe: () => currentComparisonPlan(slots, [loads[0].response, loads[1].response],
      choicesById, loads.some(item => item.failed)),
    read: (slot, signal) => readDetail(slot, requestFor(slot).query, signal),
    apply: (plan, details) => {
      restoreControl = undefined;
      statFilter = {};
      for (const side of SIDES) {
        abort(side);
        const slot = plan.slots[side];
        slots[side] = slot;
        datasets[side] = slot.dataset;
        cards[side].select.value = slot.dataset;
        cards[side].picker.reset();
        cards[side].picker.input.value = "";
        loads[side] = { key: requestFor(slot).key, response: details[side] };
      }
      update();
      input.onSlotsRead?.(copySlots(slots));
    },
  });
  if (plans) {
    nav.insertBefore(plans.toggle, share);
    nav.after(plans.panel);
  }

  function renderCard(side: Side): void {
    const { card, selectedBox, picker } = cards[side];
    const dataset = datasets[side];
    const choice = choicesById.get(dataset);
    const slot = slots[side];
    const { response, failed, request } = loads[side];
    const constraint = groupConstraint(side);
    if (constraint !== constraints[side]) {
      constraints[side] = constraint;
      picker.reset();
      if (document.activeElement === picker.input) picker.prefill(picker.input.value);
    }
    picker.input.placeholder = constraint
      ? t("搜索" + compareGroupLabel(constraint), "Search " + compareGroupLabel(constraint))
      : t("输入名称，或点此浏览候选", "Type a name or browse entries");
    card.dataset.source = dataset;
    card.dataset.filled = String(Boolean(slot));
    selectedBox.setAttribute("aria-busy", String(Boolean(request)));
    selectedBox.replaceChildren();
    if (!slot) {
      const scope = constraint ? compareGroupLabel(constraint) : t("选择一件词条", "Choose an entry");
      const prompt = node("span", "compare-slot-prompt", scope);
      selectedBox.append(prompt);
      if (choice?.mod_collection) selectedBox.append(node("small", "muted", t("图鉴资料", "Curated notes")));
      return;
    }
    const name = response ? entryName(response) : readableEntryText(slot.label, slot.id);
    if (response && name) {
      const thumb = entryThumbnail(response.image, name, "default", slot.dataset);
      if (thumb) selectedBox.append(thumb);
    }
    const meta = node("div", "compare-slot-card__meta");
    if (failed) {
      meta.append(node("strong", "compare-slot-problem", t("无法读取对应词条", "Entry unavailable")));
      if (name) meta.append(node("small", "muted", name));
    } else if (name) {
      const link = node("a", "compare-slot-card__title", name);
      link.href = datasetHref(dataset, detailHash(slot.id, detailState(slot, isGuide(dataset))));
      meta.append(link);
    } else {
      meta.append(node("span", "muted", t("正在读取词条…", "Loading entry…")));
    }
    const version = displayVersion(choice, response);
    const subline = [typeDisplayLabel(slot.type), choice?.mod_collection ? t("图鉴", "Curated") : "", version].filter(Boolean);
    if (subline.length) meta.append(node("span", "muted compare-slot-source", subline.join(" · ")));
    const configured = slot.upgrade != null || slot.affinity || slot.context;
    const stat = response && weaponStat(response);
    const unavailable = configured && (failed || (response && compareGroupForType(slot.type) === "weapon"
      && (!stat || !matchesSettings(slot, stat))));
    if (unavailable) {
      const options = [slot.upgrade != null ? "+" + slot.upgrade : "", slot.affinity ? affinityName(slot.affinity) : "",
        scopeLabel(slot.context)].filter(Boolean);
      meta.append(node("span", "compare-slot-problem", [...options, t("配置不可用", "Settings unavailable")].join(" · ")));
    } else if (response && !choice?.mod_collection) {
      const phase = slot.phase ?? 0;
      const enemy = enemyStats(response)[phase];
      const subtitle = stat ? weaponConfiguration(response, slot, !version)
        : enemy ? enemyPhaseLabel(enemy, phase) : "";
      if (subtitle) meta.append(node("span", "compare-slot-context", subtitle));
    }
    selectedBox.append(meta);
    const actions = node("div", "compare-slot-actions");
    if (failed) actions.append(button(t("重试", "Retry"), () => { abort(side); load(); }));
    if (unavailable) {
      const reset = button(t("重置本侧", "Reset this side"), () => resetSettings(side));
      reset.dataset.compareControl = side ? "reset-right" : "reset-left";
      actions.append(reset);
    }
    const remove = button(t("移除", "Remove"), () => choose(side, null), "compare-slot-clear");
    remove.setAttribute("aria-label", t("移除", "Remove ") + card.getAttribute("aria-label") + (name ? " · " + name : ""));
    actions.append(remove);
    selectedBox.append(actions);
  }

  function resetSettings(only?: Side): void {
    for (const slot of only == null ? slots : [slots[only]]) {
      if (slot) {
        delete slot.upgrade;
        delete slot.affinity;
        delete slot.context;
        delete slot.phase;
      }
    }
    update();
  }

  function renderEmpty(): void {
    const anchor: Side = slots[0] ? 0 : 1;
    const vacant: Side = anchor ? 0 : 1;
    const first = slots[anchor];
    const section = node("section", "compare-onboarding");
    const text = node("div");
    if (!first) {
      text.append(node("h2", undefined, t("从两件同类词条开始", "Choose two entries of the same type")),
        node("p", "muted", t(
          "分别指定资料库，再搜索名称。也可以在检索结果、详情或收藏中选择「对比」。",
          "Choose a dataset and search each side, or add entries from search, details or Saved.",
        )));
      const saved = node("a", "text-link", t("打开收藏", "Open Saved"));
      saved.href = "#/saved";
      section.append(text, saved);
    } else {
      text.append(node("h2", undefined, t("再选择一个同类词条", "Choose another entry of the same type")),
        node("p", "muted", t(
          "可以跨库查找同名词条。请核对候选的名称和类型后再加入。",
          "Look up the name in another dataset and confirm the match before adding it.",
        )));
      section.append(text);
      if (choicesById.get(first.dataset)?.capabilities?.dataset_comparison && !isGuide(first.dataset)) {
        const verified = node("a", "text-link", t("查看已核验的版本差异", "Reviewed version changes"));
        const query = serializeDetailState(detailState(first, false));
        verified.href = datasetHref(first.dataset, datasetComparisonHash(first.id, query));
        section.append(verified);
      }
      const name = first.label;
      const target = datasets[vacant] === first.dataset
        ? choices.find(choice => choice.id !== first.dataset)?.id : datasets[vacant];
      if (target && name) {
        const targetName = labelFor(target);
        const find = button(t("在" + targetName + "查找同名", "Find name in " + targetName), () => {
          datasets[vacant] = target;
          cards[vacant].select.value = target;
          renderCard(vacant);
          cards[vacant].picker.prefill(name);
        }, "compare-similar");
        section.append(find);
      }
    }
    results.append(section);
  }

  function render(): void {
    if (disposed) return;
    const [left, right] = slots;
    const total = Number(Boolean(left)) + Number(Boolean(right));
    count.textContent = t("已选 ", "Selected ") + total + " / 2";
    swap.hidden = clear.hidden = total < 2;
    jump.hidden = true;
    share.hidden = !total;
    plans?.describe();
    if (!legacy) for (const side of SIDES) renderCard(side);
    controls.hidden = true;
    controls.replaceChildren();
    results.replaceChildren();
    const loading = loads.some(state => state.request);
    results.setAttribute("aria-busy", String(loading));

    if (loads.some(state => state.failed)) {
      const message = node("p", "comparison-scope", t(
        "部分资料读取失败。可在对应一侧重试、替换或移除，另一侧的选择会保留。",
        "Some data could not be read. Retry, replace or remove the affected entry. The other side is preserved.",
      ));
      message.setAttribute("role", "status");
      if (legacy) message.append(button(t("重试", "Retry"), () => {
        for (const side of SIDES) if (loads[side].failed) abort(side);
        load();
      }));
      results.append(message);
      return;
    }
    if (!left || !right) {
      const baseline = statFilter.baseline;
      statFilter = baseline !== undefined && slots[baseline] ? { baseline } : {};
      renderEmpty();
      return;
    }
    if (legacy && left.id === right.id && left.dataset === right.dataset) {
      results.append(createStatePanel({
        kind: "empty", title: t("请选择两件不同的词条", "Select Two Different Entries"),
        message: t("可从搜索结果或词条详情加入对比。", "Add entries from search results or detail pages to compare."),
        action: { label: t("返回搜索", "Back to Search"), href: "#/search" },
      }));
      return;
    }
    const l = loads[0].response;
    const r = loads[1].response;
    if (!l || !r) {
      results.append(node("p", "muted", t("正在读取对比资料…", "Loading comparison…")));
      return;
    }

    const group = compareGroupForType(entryType(l));
    const rightGroup = compareGroupForType(entryType(r));
    if (!group || !rightGroup || group !== rightGroup) {
      results.append(createStatePanel({
        kind: "error", title: t("两项不属于同一可比类型", "Incompatible Entry Types"),
        message: t("请替换其中一侧，选择同一类型的词条。", "Replace one side with a matching entry type."),
      }));
      return;
    }
    const pair: [CompareSlot, CompareSlot] = [left, right];
    const responses: [EntryDetailResponse, EntryDetailResponse] = [l, r];
    jump.hidden = false;
    const guide = pair.some(slot => isGuide(slot.dataset)) || Boolean(l.mod_item || r.mod_item);
    if (!guide) {
      renderComparisonControls(controls, group, pair, responses, name => {
        restoreControl = name;
        update();
      }, () => resetSettings(), independent, () => {
        independent = !independent;
        restoreControl = "independent";
        render();
      });
      if (group === "weapon" && responses.some(weaponStat)) {
        const raw = button(t("原始参数", "Raw parameters"), () => {
          statFilter.raw = !statFilter.raw;
          restoreControl = "raw";
          render();
        });
        raw.dataset.compareControl = "raw";
        raw.setAttribute("aria-pressed", String(Boolean(statFilter.raw)));
        raw.title = t("查看取整前的攻击力、防御强度和补正系数", "Show attack, guard boost and scaling before rounding");
        const actions = controls.querySelector(".comparison-presets") ?? node("div", "comparison-presets");
        actions.append(raw);
        if (!actions.parentNode) controls.append(actions);
        controls.hidden = false;
      }
      if (restoreControl) {
        if (document.activeElement === document.body) {
          controls.querySelector<HTMLElement>('[data-compare-control="' + restoreControl + '"]')?.focus({ preventScroll: true });
        }
        restoreControl = undefined;
      }
    }
    const heading = (side: Side) => {
      const label = entryName(responses[side]);
      return left.dataset === right.dataset ? label : label + " · " + labelFor(pair[side].dataset);
    };
    const names: [string, string] = [heading(0), heading(1)];
    if (legacy) {
      const headings = node("div", "comparison-headings");
      for (const side of SIDES) {
        const row = node("div", "comparison-heading-row");
        const thumb = entryThumbnail(responses[side].image, names[side], "compact", pair[side].dataset);
        if (thumb) row.append(thumb);
        const link = node("a", undefined, names[side]);
        link.href = datasetHref(pair[side].dataset, detailHash(pair[side].id, detailState(pair[side], guide)));
        row.append(link);
        headings.append(row);
      }
      results.append(headings);
    }
    const checker = requirements.render(group, pair, responses, names);
    if (checker) results.append(checker);
    renderComparisonData(results, responses, pair, names, group, guide, statFilter, () => {
      resetSettings();
      cards[isGuide(pair[0].dataset) ? 1 : 0].select.focus({ preventScroll: true });
    });
    for (const header of results.querySelectorAll(".comparison-table thead")) {
      const columns = header.querySelectorAll("th");
      for (const side of SIDES) {
        const column = columns[side + 1]!;
        const choice = choicesById.get(pair[side].dataset);
        const version = displayVersion(choice, responses[side]);
        const source = node("small", "comparison-source", labelFor(pair[side].dataset));
        if (version) source.append(" · ", node("span", "comparison-version", version));
        const title = node("span", "comparison-name", entryName(responses[side]));
        const button = column.querySelector("button");
        column.replaceChildren(title, source);
        if (group === "weapon" && !guide) {
          const config = weaponConfiguration(responses[side], pair[side]);
          if (config) column.append(node("small", "comparison-configuration", config));
        }
        if (button) column.append(button);
      }
    }
    if (!legacy) results.append(button(t("返回配置 ↑", "Back to settings ↑"), () => jumpTo(nav), "compare-jump"));
  }

  function update(): void {
    plans?.changing();
    sharing++;
    shareStatus.textContent = "";
    if (!legacy) input.onSlotsChange?.(copySlots(slots), compareSlotsHash(slots));
    load();
  }

  function abort(side: Side): void {
    loads[side].request?.abort();
    loads[side] = { key: "" };
  }

  async function readDetail(slot: CompareSlot, query: URLSearchParams, signal: AbortSignal): Promise<EntryDetailResponse> {
    const source = client(slot.dataset);
    if (source.datasetId && source.datasetId !== slot.dataset) throw new Error("Unexpected comparison dataset");
    const detail = await source.entryDetail<EntryDetailResponse>(slot.id, query, signal);
    if (!confirmedIdentity(slot, detail)) throw new Error("Unexpected comparison entry");
    return detail;
  }

  async function fetchSlot(side: Side, slot: CompareSlot, key: string, query: URLSearchParams): Promise<void> {
    const request = new AbortController();
    loads[side] = { key, request };
    try {
      const detail = await readDetail(slot, query, request.signal);
      if (request.signal.aborted || disposed) return;
      slot.label = entryName(detail);
      slot.type = entryType(detail);
      if (slot.phase && !enemyStats(detail)[slot.phase]) delete slot.phase;
      loads[side] = { key, response: detail };
    } catch {
      if (request.signal.aborted || disposed) return;
      loads[side] = { key, failed: true };
    }
    if (!legacy) input.onSlotsRead?.(copySlots(slots));
    render();
  }

  function requestFor(slot: CompareSlot) {
    const guide = isGuide(slot.dataset);
    const state = detailState(slot, guide);
    if (!guide && !state.context) state.context = "pve";
    const query = toDetailRequestQuery(state);
    return { query, key: JSON.stringify([slot.dataset, slot.id, query.toString()]) };
  }

  function load(): void {
    for (const side of SIDES) {
      const slot = slots[side];
      if (!slot) { abort(side); continue; }
      const { query, key } = requestFor(slot);
      if (key === loads[side].key) continue;
      abort(side);
      void fetchSlot(side, slot, key, query);
    }
    render();
  }

  const closePickers = () => { for (const card of cards) card.picker.close(); };
  const clickAway = (event: MouseEvent) => {
    if (event.target instanceof Element && event.target.closest(".compare-picker, .compare-similar")) return;
    closePickers();
  };
  const escape = (event: KeyboardEvent) => {
    if (event.key === "Escape" && !event.isComposing) closePickers();
  };

  if (!legacy) input.onSlotsRead?.(copySlots(slots));
  load();
  if (!legacy) {
    document.addEventListener("click", clickAway);
    document.addEventListener("keydown", escape);
  }
  return () => {
    disposed = true;
    plans?.dispose();
    requirements.reset();
    for (const side of SIDES) {
      abort(side);
      cards[side].picker.reset();
    }
    document.removeEventListener("click", clickAway);
    document.removeEventListener("keydown", escape);
  };
}
