import type { ApiClient } from "./api/client";
import type { DetailStat, EntryDetailResponse, WeaponDetailData } from "./api/types";
import { createStatePanel } from "./components/state-panel";
import { AFFINITY_LABELS, MECHANIC_LABELS, statContext } from "./entry-detail/registry";
import { AFFINITY_LABELS_EN, displayEntryNames, isEn, MECHANIC_LABELS_EN, t } from "./i18n";
import { entryHash } from "./router";

export type ComparisonEntry = { id: string; label: string };

export function compareHash(entries: ComparisonEntry[]): string {
  const params = new URLSearchParams(entries.map(entry => ["id", entry.id]));
  return `#/compare?${params}`;
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, value?: string): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  if (value !== undefined) el.textContent = value;
  return el;
}

function weaponData(response: EntryDetailResponse): WeaponDetailData | null {
  if (response.entry?.detail_kind !== "weapon") return null;
  const value = response.sections.find(section => section.kind === "weapon")?.data as WeaponDetailData | undefined;
  return value && Array.isArray(value.stats) ? value : null;
}

export function matchedContext(left: DetailStat, right: DetailStat, context: string): boolean {
  const within = (stat: DetailStat): boolean => stat.context === "shared" || stat.context === context;
  return Boolean(left.game_version && left.game_version === right.game_version && left.projection_version
    && left.projection_version === right.projection_version && left.upgrade_level != null
    && left.upgrade_level === right.upgrade_level && left.affinity && left.affinity === right.affinity
    && within(left) && within(right));
}

function statValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function renderValues(host: HTMLElement, stats: [DetailStat, DetailStat], names: [string, string], aligned: boolean): void {
  const table = node("table"); table.className = "comparison-table";
  const caption = node("caption", t("武器基础数值", "Base Weapon Stats")); table.append(caption);
  const header = node("tr");
  for (const label of [t("指标", "Stat"), ...names, ...(aligned ? [t("右 − 左", "Right − Left")] : [])]) {
    const cell = node("th", label); cell.scope = "col"; header.append(cell);
  }
  table.createTHead().append(header);
  const body = table.createTBody();
  const add = (label: string, left: unknown, right: unknown, floor = false): void => {
    const numeric = (value: unknown): number | null => {
      const amount = statValue(value);
      return floor && amount !== null ? Math.floor(amount) : amount;
    };
    const a = numeric(left), b = numeric(right);
    const format = (value: number | null): string => value === null ? t("暂无数据", "N/A") : String(Number(value.toFixed(3)));
    const row = body.insertRow(); const name = node("th", label); name.scope = "row"; row.append(name);
    for (const value of [a, b]) {
      const cell = node("td", format(value));
      if (value === null) cell.className = "cell-missing";
      else if (value === 0) cell.className = "cell-zero";
      row.append(cell);
    }
    if (aligned) {
      const diff = a === null || b === null ? null : b - a;
      const cell = node("td", format(diff));
      if (diff === null) cell.className = "cell-missing";
      else if (diff > 0) cell.className = "diff-positive";
      else if (diff < 0) cell.className = "diff-negative";
      else cell.className = "diff-neutral";
      row.append(cell);
    }
  };
  add(t("重量", "Weight"), stats[0].weight, stats[1].weight);
  const groups = [
    ["requirements", t("需求", " Req")],
    ["attack_power", t("基础攻击", " Attack")],
    ["status_buildup", t("异常累积", " Buildup")],
  ] as const;
  for (const [field, label] of groups) {
    const [left, right] = stats.map(stat => stat[field] as Record<string, unknown> | null | undefined);
    const keys = new Set([...Object.keys(left ?? {}), ...Object.keys(right ?? {})]);
    for (const key of keys) {
      if (!MECHANIC_LABELS[key]) continue;
      const a = stats[0].not_applicable_fields?.includes(`${field}.${key}`) ? undefined : left?.[key];
      const b = stats[1].not_applicable_fields?.includes(`${field}.${key}`) ? undefined : right?.[key];
      const mechLabel = isEn() ? (MECHANIC_LABELS_EN[key] ?? MECHANIC_LABELS[key]) : MECHANIC_LABELS[key];
      if (statValue(a) !== null || statValue(b) !== null) add(`${mechLabel}${label}`, a, b, field === "attack_power");
    }
  }
  host.append(table);
}

export function mountComparison(host: HTMLElement, api: ApiClient, ids: string[]): () => void {
  const [leftId = "", rightId = ""] = ids;
  if (ids.length !== 2 || !leftId?.trim() || !rightId?.trim() || leftId === rightId) {
    host.append(createStatePanel({
      kind: "empty",
      title: t("请选择两件不同的武器", "Select Two Different Weapons"),
      message: t("可从搜索结果或武器详情加入对比。", "Add weapons from search results or detail pages to compare."),
      action: { label: t("返回搜索", "Back to Search"), href: "#/search" },
    }));
    return () => {};
  }
  let controller: AbortController;
  const controls = node("div"); controls.className = "comparison-controls";
  const results = node("section"); results.setAttribute("aria-live", "polite");
  host.append(controls, results);
  const select = (label: string): HTMLSelectElement => {
    const field = node("label", label); field.className = "field";
    const input = node("select"); field.append(input); controls.append(field); return input;
  };
  const context = select(t("适用场景", "Context"));
  for (const [id, text] of [["pve", "PvE"], ["pvp", "PvP"]] as const) {
    const option = node("option", text); option.value = id; context.append(option);
  }
  const level = select(t("强化等级", "Upgrade"));
  const affinity = select(t("质变", "Affinity"));
  const populate = (input: HTMLSelectElement, choices: [string, string][], fallback: string): void => {
    const value = input.value;
    input.replaceChildren();
    const entries: [string, string][] = [["", fallback], ...choices];
    for (const [key, label] of entries) {
      const option = node("option", label); option.value = key; input.append(option);
    }
    if (choices.some(([key]) => key === value)) input.value = value;
  };
  populate(level, [], t("基础等级", "Base Level"));
  populate(affinity, [], t("原始质变", "Default"));
  let base: [WeaponDetailData | null, WeaponDetailData | null] | undefined;
  async function load(): Promise<void> {
    controller?.abort();
    const request = new AbortController(); controller = request;
    results.setAttribute("aria-busy", "true");
    results.replaceChildren(node("p", t("正在读取两件武器的数值…", "Loading weapon stats…")));
    try {
      const q = new URLSearchParams({ context: context.value });
      if (level.value) q.set("upgrade_level", level.value);
      if (affinity.value) q.set("affinity", affinity.value);
      const [left, right] = await Promise.all([
        api.entryDetail<EntryDetailResponse>(leftId, q, request.signal),
        api.entryDetail<EntryDetailResponse>(rightId, q, request.signal),
      ]);
      if (request.signal.aborted) return;
      const leftData = weaponData(left), rightData = weaponData(right);
      base ??= [leftData, rightData];
      const levels = base[0]?.available_upgrade_levels?.filter(value => base?.[1]?.available_upgrade_levels?.includes(value)) ?? [];
      const affinities = base[0]?.available_affinities?.filter(value => base?.[1]?.available_affinities?.includes(value)) ?? [];
      populate(level, levels.map(value => [String(value), `+${value}`]), t("基础等级", "Base Level"));
      populate(
        affinity,
        affinities.map(value => [value, isEn() ? (AFFINITY_LABELS_EN[value] ?? AFFINITY_LABELS[value] ?? value) : (AFFINITY_LABELS[value] ?? value)]),
        t("原始质变", "Default"),
      );
      const displayName = ({ entry }: EntryDetailResponse): string => displayEntryNames(entry.name_zh, entry.name_en).primary || entry.entity_id;
      const names: [string, string] = [displayName(left), displayName(right)];
      results.replaceChildren();
      const cards = node("div"); cards.className = "comparison-headings";
      const addWeapon = (response: EntryDetailResponse, name: string, row?: DetailStat): void => {
        const card = node("div");
        const link = node("a", name); link.href = entryHash(response.entry.entity_id);
        const contextLabel = row ? statContext(row, a?.game_version !== b?.game_version) : t("暂无此配置的数值", "No stats for this configuration");
        card.append(link);
        if (contextLabel) card.append(node("p", contextLabel));
        cards.append(card);
      };
      const a = leftData?.stats.length === 1 ? leftData.stats[0] : undefined;
      const b = rightData?.stats.length === 1 ? rightData.stats[0] : undefined;
      addWeapon(left, names[0], a);
      addWeapon(right, names[1], b);
      results.append(cards);
      const leftMax = base[0]?.available_upgrade_levels?.at(-1), rightMax = base[1]?.available_upgrade_levels?.at(-1);
      const aligned = Boolean(a && b && left.build_id === right.build_id && leftMax === rightMax && matchedContext(a, b, context.value));
      if (!aligned) {
        const notice = node("p", t("当前数值的适用条件未对齐，仅展示各自数据。", "Selected stat conditions are not aligned; showing each weapon separately."));
        notice.className = "search-notice comparison-notice";
        results.append(notice);
      }
      renderValues(results, [a ?? {}, b ?? {}], names, aligned);
    } catch {
      if (request.signal.aborted) return;
      const retry = node("button", t("重试", "Retry")); retry.type = "button"; retry.className = "button button--quiet";
      retry.onclick = () => { void load(); };
      results.replaceChildren(node("p", t("暂时无法读取这两件武器，可能有词条已失效。", "Could not load both weapons; an entry may no longer be available.")), retry);
    } finally {
      if (!request.signal.aborted) results.setAttribute("aria-busy", "false");
    }
  }
  controls.addEventListener("change", () => { void load(); });
  void load();
  return () => controller.abort();
}
