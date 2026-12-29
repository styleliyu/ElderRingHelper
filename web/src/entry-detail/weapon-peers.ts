import type { ApiClient } from "../api/client";
import type { DatasetChoice, DetailStat, EntryDetailResponse } from "../api/types";
import { comparisonBlocker, distinctUpgradeCaps, matchesSettings } from "../compare-basis";
import { affinityName, node, sectionByKind, weaponData, weaponStat } from "../compare-fields";
import { compareHash, type CompareSlot } from "../compare-state";
import { entryThumbnail } from "../components/entry-image";
import { datasetShortName, isGuideDataset } from "../dataset-selection";
import { button as action } from "../dom";
import { peerReturns } from "../entry-reading";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { weaponTypeLabel, type CatalogResponse } from "../search/catalog";
import { floorDisplayedStat } from "../stat-display";
import { entryEdition } from "./entry-controls";
import { detailHash, parseDetailState, toDetailRequestQuery, type DetailPageState } from "./state";

interface PeerOptions {
  api: ApiClient;
  book: DatasetChoice;
  detail: EntryDetailResponse;
  query: URLSearchParams;
  selected?: readonly string[];
  signal: AbortSignal;
}

type Page = CatalogResponse & { build_id?: string; dataset_id?: string };
type Row = Page["items"][number];
const PAGE_SIZE = 12;

function setting({ detail, query }: PeerOptions): DetailPageState {
  const state = parseDetailState(query);
  const stat = weaponStat(detail);
  return { ...state, context: state.context || stat?.context || "",
    affinity: state.affinity || stat?.affinity || "", upgradeLevel: state.upgradeLevel ?? stat?.upgrade_level ?? null };
}

function settingLabel(state: DetailPageState) {
  return [state.affinity ? affinityName(state.affinity) : t("质变未标明", "Affinity unrecorded"),
    state.upgradeLevel != null ? "+" + state.upgradeLevel : t("等级未标明", "Level unrecorded"),
    state.context === "pvp" ? "PvP" : state.context === "pve" ? "PvE" : ""].filter(Boolean).join(" · ");
}

async function catalog(options: PeerOptions, request: Record<string, unknown>, signal: AbortSignal) {
  const { api, book, detail } = options;
  if (api.datasetId !== book?.id) throw new Error("Library changed");
  const page = await api.catalog<Page>({ types: [detail.entry.entity_type], scope: "all", ...request }, signal);
  if (signal.aborted || api.datasetId !== book.id || (page.dataset_id && page.dataset_id !== book.id)
    || page.build_id !== detail.build_id || !Array.isArray(page.items) || !Number.isSafeInteger(page.total)
    || page.total < 0 || (page.offset ?? 0) !== (request.offset ?? 0)
    || (page.offset ?? 0) + page.items.length > page.total || (page.total && !page.items.length)
    || page.items.length > Number(request.limit) || new Set(page.items.map(row => row.id)).size !== page.items.length
    || page.items.some(row => !row.id?.trim() || row.type !== detail.entry.entity_type || !(row.name || row.name_en))) {
    throw new Error("Inconsistent weapon catalog");
  }
  return page;
}

async function resolveType(options: PeerOptions, signal: AbortSignal) {
  const { entry, same_name_configurations } = options.detail;
  const hints = same_name_configurations?.filter(item => item.entity_id === entry.entity_id) ?? [];
  const known = hints.length === 1 ? hints[0]?.hint.weapon_type : null;
  if (known != null && weaponTypeLabel(known)) return known;
  const names = [...new Set([entry.name_zh, entry.name_en].flatMap(name => name?.trim() ? [name.trim()] : []))];
  if (!names.length) return;
  const request = { exact_names: names, limit: 100 };
  const page = await catalog(options, request, signal);
  const current = page.items.find(item => item.id === entry.entity_id);
  if (!current) return;
  const hint = current.equipment_hint?.weapon_type;
  if (hint != null && weaponTypeLabel(hint)) return hint;

  // Most base-game rows have no individual hint. A facet describes the whole result, not one namesake.
  const types = page.facets?.weapon_types?.filter(type => type.count > 0) ?? [];
  if (types.some(type => !weaponTypeLabel(Number(type.value)))) return;
  if (types.length === 1 && types[0]!.count === page.total) return Number(types[0]!.value);
  if (types.length > 6) return;
  const matches: number[] = [];
  for (const type of types) {
    const filtered = await catalog(options, { ...request, weapon_types: [type.value] }, signal);
    if (filtered.items.some(row => row.id === entry.entity_id)) matches.push(Number(type.value));
  }
  return matches.length === 1 ? matches[0] : undefined;
}

function quickStats(current: string, candidate: string, left: DetailStat, right: DetailStat) {
  const table = node("table", "weapon-peers__stats");
  const head = table.createTHead().insertRow();
  head.append(node("th", "", t("基础数值", "Base stats")), node("th", "", current), node("th", "", candidate));
  const rows = table.createTBody();
  const value = (stat: DetailStat, key: string) => {
    const path = key === "weight" ? key : "attack_power." + key;
    if (stat.not_applicable_fields?.includes(path) || (key !== "weight" && stat.not_applicable_fields?.includes("attack_power"))) return;
    const raw = key === "weight" ? stat.weight : stat.attack_power?.[key];
    if (raw == null || !Number.isFinite(raw)) return;
    return key === "weight" ? raw : floorDisplayedStat(raw);
  };
  for (const [key, label] of [["weight", t("重量", "Weight")], ["physical", t("物理", "Physical")],
    ["magic", t("魔力", "Magic")], ["fire", t("火", "Fire")], ["lightning", t("雷", "Lightning")],
    ["holy", t("圣", "Holy")]] as const) {
    const values = [value(left, key), value(right, key)];
    if (values.every(item => item === undefined) || (key !== "weight" && values.every(item => item === 0))) continue;
    const row = rows.insertRow();
    const field = node("th", "", label);
    field.scope = "row";
    row.append(field);
    for (const item of values) row.insertCell().textContent = item == null ? t("未收录", "Unknown") : String(item);
  }
  return rows.rows.length ? table : null;
}

async function checkSelection(options: PeerOptions, candidate: Row, state: DetailPageState, signal: AbortSignal) {
  const { api, book, detail } = options;
  const current = detail.entry;
  const dataset = book.id;
  const ids = [...(options.selected ?? [dataset])];
  const left: CompareSlot = { dataset, id: current.entity_id, affinity: state.affinity || undefined,
    upgrade: state.upgradeLevel ?? undefined, context: state.context || undefined };
  const right: CompareSlot = { ...left, id: candidate.id };
  const selected = node("div", "weapon-peers__selection");
  const compare = node("a", "button button--secondary weapon-peers__compare");
  function link(label: string, target: CompareSlot) {
    compare.href = selectionHref(dataset, ids, compareHash([left, target]));
    compare.textContent = label;
    selected.append(compare);
  }
  if (isGuideDataset(book)) {
    selected.append(node("p", "muted", t("按图鉴各自的收录条件阅读，未匹配强化档位。", "Read the guide records as written. Upgrade levels are not matched.")));
    compare.textContent = t("对照图鉴", "Compare guides");
    compare.href = selectionHref(dataset, ids, compareHash([{ dataset, id: current.entity_id }, { dataset, id: candidate.id }]));
    selected.append(compare);
    return selected;
  }

  const load = async (id: string) => {
    const query = toDetailRequestQuery(state);
    query.set("include", "weapon");
    const response = await api.entryDetail<EntryDetailResponse>(id, query, signal);
    if (signal.aborted || api.datasetId !== dataset || response.schema_version !== "entry-detail-v1"
      || response.status !== "found" || response.entry?.entity_id !== id || response.entry.entity_type !== current.entity_type
      || response.build_id !== detail.build_id || response.data_version !== detail.data_version || !Array.isArray(response.sections)) {
      throw new Error("Inconsistent weapon detail");
    }
    return response;
  };
  const loaded = weaponStat(detail);
  const [a, b] = await Promise.all([loaded && matchesSettings(left, loaded) ? detail : load(left.id), load(right.id)]);
  const x = weaponStat(a);
  const y = weaponStat(b);
  const levels = [weaponData(a)?.available_upgrade_levels ?? [], weaponData(b)?.available_upgrade_levels ?? []] as const;
  let reason: string | undefined;
  if (!x || !y || !matchesSettings(left, x) || !matchesSettings(right, y)) {
    reason = t("未找到两件装备在当前档位下的记录。", "Missing records for these settings.");
  } else if (distinctUpgradeCaps(levels)) {
    const limits = levels.map(items => "+" + Math.max(...items)).join(" / ");
    reason = t("强化上限不同（" + limits + "），请分别选档。", "Upgrade limits differ (" + limits + "). Choose levels separately.");
  } else if (!levels.every(items => items.length) || x.projection_version !== y.projection_version) {
    reason = t("强化范围或数值依据未对齐。", "Upgrade ranges or stat sources could not be verified.");
  } else reason = comparisonBlocker("weapon", [left, right], [a, b])?.message;
  if (reason || !x || !y) {
    selected.append(node("p", "muted", reason));
    link(t("分别选档", "Choose settings"), { dataset, id: right.id });
    return selected;
  }
  const currentName = displayEntryNames(current.name_zh, current.name_en).primary;
  const name = displayEntryNames(candidate.name, candidate.name_en).primary;
  const table = quickStats(currentName, name, x, y);
  if (table) selected.append(table);
  const footer = node("div", "weapon-peers__links");
  const read = node("a", "text-link", t("按此档位阅读", "Read with these settings"));
  read.href = selectionHref(dataset, ids, detailHash(candidate.id, state));
  link(t("完整对比", "Full comparison"), right);
  footer.append(read, compare);
  selected.append(footer);
  return selected;
}

export function weaponPeers(options: PeerOptions): HTMLElement | undefined {
  const { api, book, detail, signal } = options;
  if (signal.aborted || !book?.available || book.id !== api.datasetId || (book.release && book.release.dataset !== book.id)
    || book.capabilities?.catalog === false
    || book.capabilities?.detail === false || !api.catalog || !detail.build_id || !["weapon", "shield"].includes(detail.entry.entity_type)
    || (isGuideDataset(book) ? !book.mod_collection : !sectionByKind(detail, "weapon"))) return;
  const panel = node("details", "weapon-peers");
  const heading = detail.entry.entity_type === "shield" ? t("同类盾牌", "Shields of this type") : t("同类武器", "Weapons of this type");
  const title = node("summary", "", heading);
  const intro = node("p", "muted weapon-peers__intro");
  const list = node("div", "weapon-peers__list");
  const footer = node("div", "weapon-peers__footer");
  footer.setAttribute("role", "status");
  panel.append(title, intro, list, footer);
  let reading: AbortController | undefined;
  let loading: AbortController | undefined;
  let selectedButton: HTMLButtonElement | undefined;
  let type: number | undefined;
  let total: number | undefined;
  let offset = 0;
  const seen = new Set<string>();

  function refresh() {
    reading?.abort();
    selectedButton?.setAttribute("aria-expanded", "false");
    selectedButton = undefined;
    list.querySelector(".weapon-peers__selection")?.remove();
    const identity = [datasetShortName(book), entryEdition(book)];
    if (!isGuideDataset(book)) identity.push(settingLabel(setting(options)));
    intro.textContent = identity.filter(Boolean).join(" · ");
  }
  function item(row: Row) {
    const card = node("div", "weapon-peers__item");
    const name = displayEntryNames(row.name, row.name_en).primary;
    const link = node("a", "text-link weapon-peers__read");
    link.href = selectionHref(book.id, [...(options.selected ?? [book.id])], entryHash(row.id));
    const icon = entryThumbnail(row.image, name, "compact", book.id);
    if (icon) link.append(icon);
    const labels = node("span");
    labels.append(node("strong", "", name));
    const hint = isEn() ? row.disambiguation_hint_en : row.disambiguation_hint;
    if (hint) labels.append(node("small", "muted", hint));
    link.append(labels);
    const pick = action(t("选作对照", "Compare"));
    pick.setAttribute("aria-expanded", "false");
    pick.setAttribute("aria-label", pick.textContent + " · " + name);
    pick.onclick = async () => {
      if (signal.aborted || api.datasetId !== book.id) return;
      const close = selectedButton === pick;
      refresh();
      if (close) return;
      selectedButton = pick;
      pick.setAttribute("aria-expanded", "true");
      const output = node("div", "weapon-peers__selection", t("核对档位中…", "Checking settings…"));
      output.setAttribute("role", "status");
      card.append(output);
      const controller = new AbortController();
      reading = controller;
      const state = setting(options);
      const key = options.query.toString();
      try {
        const view = await checkSelection(options, row, state, controller.signal);
        if (controller.signal.aborted || signal.aborted) return;
        if (api.datasetId !== book.id || key !== options.query.toString()) { refresh(); return; }
        output.replaceWith(view);
      } catch {
        if (controller.signal.aborted) return;
        output.textContent = t("未能核对当前版本和档位。", "Could not verify the edition and settings.");
        const retry = action(t("重试", "Retry"));
        retry.onclick = () => { refresh(); pick.click(); pick.focus({ preventScroll: true }); };
        output.append(retry);
      }
    };
    card.append(link, pick);
    return card;
  }

  async function load() {
    if (signal.aborted || loading || api.datasetId !== book.id) return;
    const controller = new AbortController();
    loading = controller;
    footer.textContent = t("正在查找同类装备…", "Looking up this equipment type…");
    try {
      type ??= await resolveType(options, controller.signal);
      if (controller.signal.aborted) return;
      if (type == null) {
        footer.textContent = t("未能从当前版本确认武器类型。", "Weapon type unconfirmed for this edition.");
        return;
      }
      const page = await catalog(options, { weapon_types: [String(type)], offset, limit: PAGE_SIZE,
        sort: isEn() ? "name_en_asc" : "name_asc" }, controller.signal);
      if (controller.signal.aborted) return;
      const counts = page.facets?.weapon_types;
      if ((counts?.length && counts.find(bucket => bucket.value === String(type))?.count !== page.total)
        || (total != null && total !== page.total) || page.items.some(row => seen.has(row.id)
        || (row.equipment_hint?.weapon_type != null && row.equipment_hint.weapon_type !== type))) {
        throw new Error("Weapon type or page changed");
      }
      const peers = page.items.filter(row => row.id !== detail.entry.entity_id);
      const cards = peers.map(item);
      page.items.forEach(row => seen.add(row.id));
      total = page.total;
      offset += page.items.length;
      list.append(...cards);
      footer.replaceChildren();
      title.textContent = heading + " · " + weaponTypeLabel(type);
      if (!list.childElementCount && offset >= total) footer.textContent = t("未收录其他同类装备。", "No other items of this type are recorded.");
      if (offset < total) {
        const more = action(t("加载更多", "Load more"));
        more.onclick = () => void load();
        footer.append(more);
      }
      const resume = peerReturns.get(panel);
      if (resume?.active()) {
        const index = peers.findIndex(row => entryHash(row.id) === resume.hash);
        if (index < 0 && offset < total) queueMicrotask(load);
        else {
          peerReturns.delete(panel);
          if (resume.select) cards[index]?.querySelector<HTMLButtonElement>(":scope > button")?.click();
        }
      }
    } catch {
      if (controller.signal.aborted) return;
      const retry = action(t("重试", "Retry"));
      retry.onclick = () => void load();
      footer.replaceChildren(node("span", "muted", t("未能核对同版目录。", "Could not verify this catalog edition.")), retry);
    } finally { if (loading === controller) loading = undefined; }
  }

  panel.addEventListener("weapon-configuration", refresh);
  panel.ontoggle = () => {
    if (panel.open) {
      refresh();
      if (total === undefined) void load();
    } else {
      refresh();
      loading?.abort();
      loading = undefined;
    }
  };
  signal.addEventListener("abort", () => { loading?.abort(); reading?.abort(); }, { once: true });
  return panel;
}
