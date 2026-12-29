import type { ApiClient } from "../api/client";
import type {
  EntryDetailResponse, EntryLinks, EntrySummaryItem, SkillData, SkillLinkItem, SkillRecord, WeaponSkillSlot,
} from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { button, element, textLink } from "../dom";
import type { PanelHistory } from "../entry-reading";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import { bindSkillPreview, bindSkillPreviewAshes } from "./skill-preview";
import "./weapon-skill-list.css";

const SHORT_LIST = 3;
const PAGE_SIZE = 8;

export interface WeaponSkillView {
  expanded: boolean;
  query: string;
  page: number;
}

interface Options {
  api: ApiClient;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  linksAvailable?: Promise<boolean>;
  history?: PanelHistory;
}

interface Choice {
  result: EntryLinks;
  item: SkillLinkItem;
  ashes: { id: string; name?: string | null; link?: HTMLAnchorElement }[];
  names: string[];
  text: string;
  card?: HTMLElement;
}

const normalize = (value: string) => value.normalize("NFKC").trim().toLowerCase().replace(/: +/g, ":");
const nameOf = (item: SkillLinkItem) => displayEntryNames(item.name, item.name_en).primary;

function slotOf(detail: EntryDetailResponse) {
  const sections = detail.sections.filter(section => section.kind === "skill");
  const section = sections[0];
  const data = section?.data as SkillData | undefined;
  const slot = data?.active_slot;
  const active = slot?.active_skill;
  if (sections.length !== 1 || section?.availability !== "available" || slot?.state !== "resolved"
    || slot.capacity !== 1 || slot.active_source !== "default" || !active || !Array.isArray(slot.compatible_candidates)
    || typeof slot.is_replaceable !== "boolean" || !/^er:skill:\d+$/.test(active.entity_id)
    || !Array.isArray(data?.records) || data.records.length !== 1) return;
  for (const record of [slot.default_skill, active, data.records[0]]) {
    if (!record || record.entity_id !== active.entity_id || !record.is_default || !record.is_primary
      || record.slot_role !== "default_active"
      || record.resolution_status !== "resolved" || record.is_replaceable !== slot.is_replaceable
      || (record.binding_kind !== "built_in" && record.binding_kind !== "variant")) return;
  }
  return slot;
}

function preview(link: HTMLAnchorElement, result: EntryLinks, item: SkillLinkItem) {
  const peek = button(t("预览", "Preview"), undefined, "weapon-skills__preview");
  peek.setAttribute("aria-label", t("预览", "Preview ") + nameOf(item));
  peek.setAttribute("aria-expanded", "false");
  peek.dataset.previewId = item.id;
  bindSkillPreview(link, result, item);
  bindSkillPreview(peek, result, item);
  return peek;
}

function enhanceDefault(section: HTMLElement, slot: WeaponSkillSlot, result: EntryLinks) {
  const link = section.querySelector<HTMLAnchorElement>(".skill-slot .skill-card__heading h3 a");
  const item = result.items.find(row => row.id === slot.active_skill?.entity_id);
  // A dedicated skill can point straight back into this weapon. Keep that anchor intact.
  if (!link || !item || link.getAttribute("href") !== entryHash(item.id)
      || !item.bindings.some(row => row.weapon_id === result.entity_id && row.skill_id === item.id
        && row.slot_role === "default_active" && row.ash_id === null && row.replaceable === slot.is_replaceable
        && row.source_kind === "equipment_binding" && row.edge_id)) return;
  const title = link.closest("h3");
  if (!title || title.closest(".weapon-skills__default")) return;
  const pair = element("div", "weapon-skills__default");
  title.before(pair);
  pair.append(title, preview(link, result, item));
}

function choice(result: EntryLinks, item: SkillLinkItem, records: SkillRecord[], cards: Map<string, HTMLElement>): Choice {
  // The article id counts once. Only the binding itself supplies an Ash id.
  const bindings = item.bindings.filter(row => row.weapon_id === result.entity_id && row.skill_id === item.id
    && row.slot_role === "compatible_candidate" && row.source_kind === "equipment_binding" && row.edge_id
    && row.replaceable && row.replacement_basis === "slot" && row.ash_id && /^er:gem:\d+$/.test(row.ash_id));
  if (!bindings.length) throw new Error();
  const matches = records.filter(row => row.entity_id === item.id);
  if (matches.some(row => row.canonical_target !== item.id || row.resolution_status !== "resolved"
    || row.binding_kind !== "ash_compatible" || row.slot_role !== "compatible_candidate"
    || row.is_default !== false || row.is_primary !== false || row.is_replaceable !== true)) throw new Error();
  const record = matches.length === 1 ? matches[0] : undefined;
  const card = record && cards.get(item.id);
  const names = [item.name, item.name_en, record?.name_zh, record?.name_en]
    .flatMap(value => value?.trim() ? [normalize(value)] : []);
  const text = normalize([record?.description, record?.description_en,
    card?.querySelector(".detail-description")?.textContent].filter(Boolean).join(" "));
  const ashes = [...new Set(bindings.map(row => row.ash_id!))].map(id => ({ id }));
  return { result, item, ashes, card, names, text };
}

function labelAsh(row: Choice, ash: Choice["ashes"][number], index: number) {
  const link = ash.link;
  if (!link) return;
  if (ash.name === null) return link.remove();
  const label = t("读战灰", "Read Ash of War");
  const fallback = row.ashes.length === 1 ? label : label + " " + (index + 1);
  link.textContent = row.ashes.length > 1 && ash.name ? ash.name : fallback;
  link.setAttribute("aria-label", nameOf(row.item) + " · " + (ash.name ? label + " · " + ash.name : fallback));
  if (ash.name) link.title = ash.name;
}

function applyAshNames(row: Choice, items: ReadonlyMap<string, EntrySummaryItem>, missing: ReadonlySet<string>) {
  const confirmed = new Map<string, EntrySummaryItem>();
  const unavailable: string[] = [];
  row.ashes.forEach((ash, index) => {
    const item = items.get(ash.id);
    if (!missing.has(ash.id) && item?.entity_id === ash.id && item.entity_type === "ash_of_war" && !item.mod_item
      && [item.name_zh, item.name_en].every(name => name == null || typeof name === "string")
      && (item.name_zh?.trim() || item.name_en?.trim())) {
      confirmed.set(ash.id, item);
      ash.name = displayEntryNames(item.name_zh, item.name_en).primary;
      for (const name of [item.name_zh, item.name_en]) if (name?.trim()) row.names.push(normalize(name));
    } else {
      unavailable.push(ash.id);
      ash.name = null;
    }
    labelAsh(row, ash, index);
  });
  bindSkillPreviewAshes(row.result, confirmed, unavailable);
  return confirmed.size;
}

function skillCard(row: Choice): HTMLElement {
  const { item, result } = row;
  const name = nameOf(item);
  const card = row.card ?? element("article", "skill-card skill-card--compact");
  if (card.classList.contains("weapon-skills__card")) return card;
  card.classList.add("weapon-skills__card");
  card.dataset.skillId = item.id;
  card.hidden = false;
  let link = card.querySelector<HTMLAnchorElement>(".skill-card__heading h3 a");
  if (!link) {
    const heading = element("div", "skill-card__heading");
    const title = element("h3");
    link = textLink(entryHash(item.id), name);
    title.append(link);
    heading.append(title);
    card.prepend(heading);
  }
  const actions = element("div", "weapon-skills__actions");
  actions.append(preview(link, result, item));
  row.ashes.forEach((ash, index) => {
    if (ash.name === null) return;
    ash.link = textLink(entryHash(ash.id), "");
    labelAsh(row, ash, index);
    actions.append(ash.link);
  });
  const badge = card.querySelector(".skill-card__heading .detail-tag");
  if (badge) badge.replaceWith(actions);
  else link.closest(".skill-card__heading")?.append(actions);
  row.card = card;
  return card;
}

function matches(rows: Choice[], query: string): Choice[] {
  const needle = normalize(query);
  if (!needle) return rows;
  const exact: Choice[] = [], names: Choice[] = [], descriptions: Choice[] = [];
  for (const row of rows) {
    if (row.names.includes(needle)) exact.push(row);
    else if (row.names.some(name => name.includes(needle))) names.push(row);
    else if (row.text.includes(needle)) descriptions.push(row);
  }
  return [...exact, ...names, ...descriptions];
}

function listControls(
  group: HTMLElement, saved: WeaponSkillView | undefined, { api, detail, history, signal }: Options, live: () => boolean,
) {
  let icons: AbortController | undefined;
  signal.addEventListener("abort", () => icons?.abort(), { once: true });
  const panel = group.querySelector<HTMLDetailsElement>(".skill-candidates-disclosure")
    ?? element("details", "skill-candidates-disclosure");
  const summary = panel.querySelector("summary") ?? element("summary", "skill-candidates-summary");
  const title = element("span", "skill-candidates-summary__title", t("可替换战技", "Compatible skills"));
  const hint = element("span", "muted skill-candidates-summary__hint");
  summary.replaceChildren(title, hint);
  const body = panel.querySelector<HTMLElement>(".skill-candidates-body") ?? element("div", "skill-candidates-body");
  const list = body.querySelector<HTMLElement>(".skill-list--compact") ?? element("div", "skill-list skill-list--compact");
  const cards = new Map<string, HTMLElement>();
  for (const card of list.querySelectorAll<HTMLElement>(":scope > .skill-card[data-skill-id]")) {
    const id = card.dataset.skillId;
    const link = card.querySelector<HTMLAnchorElement>(".skill-card__heading h3 a");
    if (id && link?.getAttribute("href") === entryHash(id) && !cards.has(id)) cards.set(id, card);
  }
  // Replace the old hide/show handler. It searched every card independently of the current page.
  const filter = element("input", "skill-candidates-filter__input");
  filter.type = "search";
  function labelFilter(withAshes: boolean) {
    filter.placeholder = withAshes ? t("筛选战技名、战灰名或效果", "Skill, Ash of War or effect")
      : t("筛选战技名称或效果", "Filter by skill name or effect");
    filter.setAttribute("aria-label", filter.placeholder);
  }
  labelFilter(false);
  const draft = body.querySelector("input")?.value;
  filter.value = draft || (typeof saved?.query === "string" ? saved.query : "");
  const status = element("p", "weapon-skills__status muted");
  status.setAttribute("role", "status");
  status.tabIndex = -1;
  const pages = element("div", "weapon-skills__pages");
  const prev = button(t("上一页", "Previous"), () => turn(-1));
  const next = button(t("下一页", "Next"), () => turn(1));
  const pageLabel = element("span");
  pages.append(prev, pageLabel, next);
  let page = saved && Number.isSafeInteger(saved.page) && saved.page > 0 ? saved.page : 1;
  let rows: Choice[] = [];
  let complete = false;
  let ashState: "pending" | "ready" | "partial" | "failed" | undefined;
  panel.classList.add("weapon-skills");
  panel.open = draft ? panel.open
    : typeof saved?.expanded === "boolean" ? saved.expanded : cards.size > 0 && cards.size <= SHORT_LIST;
  list.replaceChildren();
  body.replaceChildren(filter, status, list, pages);
  panel.replaceChildren(summary, body);
  if (!panel.parentElement) group.append(panel);
  function describe() {
    if (!panel.open) icons?.abort();
    if (panel.open) {
      hint.textContent = t("限选一种，未按质变筛选", "One at a time, across all affinities");
    } else if (filter.value.trim()) {
      hint.textContent = t("保留上次筛选", "Filter retained");
    } else if (rows.length) {
      const names = rows.slice(0, SHORT_LIST).map(row => nameOf(row.item)).join(t("、", ", "));
      hint.textContent = complete && rows.length <= SHORT_LIST ? names : names + "…";
    }
  }
  function remember() {
    history?.write("weaponSkills", { expanded: panel.open, query: filter.value, page });
  }
  async function readAshNames() {
    ashState = "pending";
    const ids = [...new Set(rows.flatMap(row => row.ashes.map(ash => ash.id)))];
    try {
      const { items, missingIds } = await api.entrySummariesWithMissing(ids, signal, detail.build_id);
      if (!live()) return;
      const missing = new Set(missingIds);
      let found = 0, expected = 0;
      for (const row of rows) {
        found += applyAshNames(row, items, missing);
        expected += row.ashes.length;
      }
      ashState = found === expected ? "ready" : found ? "partial" : "failed";
    } catch {
      if (!live()) return;
      ashState = "failed";
    }
    labelFilter(ashState !== "failed");
    if (filter.value.trim()) render();
  }
  function showCards(visible: Choice[]) {
    if (!icons?.signal.aborted && visible.length === list.childElementCount
      && visible.every((row, index) => row.card === list.children[index])) return;
    icons?.abort();
    list.replaceChildren(...visible.map(skillCard));
    const thumbnails = visible.flatMap(({ item, card }) => {
      const host = card?.querySelector<HTMLAnchorElement>(".skill-card__heading h3 a");
      return host && !host.querySelector(".entry-thumbnail") ? [{ entityId: item.id, host, label: nameOf(item) }] : [];
    });
    icons = thumbnails.length ? new AbortController() : undefined;
    if (icons) hydrateEntryThumbnails(thumbnails, api, icons.signal, detail.build_id);
  }
  function render() {
    if (!complete || !panel.open || !live()) return;
    const results = matches(rows, filter.value);
    const count = results.length;
    const last = Math.max(1, Math.ceil(count / PAGE_SIZE));
    const searching = !!filter.value.trim();
    status.hidden = !searching && last === 1 && count > 0;
    if (searching && ashState === "pending" && (!count || page > last)) {
      // Keep the restored page until all searchable names are available.
      showCards([]);
      pages.hidden = true;
      status.textContent = t("正在核对战灰名称…", "Checking Ash of War names…");
      remember();
      return;
    }
    page = Math.min(page, last);
    const start = (page - 1) * PAGE_SIZE;
    showCards(results.slice(start, start + PAGE_SIZE));
    pages.hidden = last <= 1;
    prev.disabled = page <= 1;
    next.disabled = page >= last;
    pageLabel.textContent = page + " / " + last;
    status.textContent = count ? t(
      "第 " + (start + 1) + "–" + Math.min(start + PAGE_SIZE, count) + " 项" + (searching ? "，共 " + count + " 项" : ""),
      (start + 1) + "–" + Math.min(start + PAGE_SIZE, count) + " of " + count,
    ) : t("没有匹配的战技。", "No matching skills.");
    if (searching && ashState === "partial") status.append(element("span", "", t("部分战灰名称缺失。", "Some Ash names are unavailable.")));
    if (searching && ashState === "failed") status.append(element("span", "", t("仅按战技名或效果筛选。", "Searching skill names and effects only.")));
    if (!count) status.append(button(t("清除筛选", "Clear filter"), () => {
      filter.value = "";
      updateFilter();
      filter.focus({ preventScroll: true });
    }));
    remember();
  }
  function turn(step: number) {
    page += step;
    render();
    status.focus({ preventScroll: true });
    if (status.getBoundingClientRect().top < 90) status.scrollIntoView?.({ block: "start" });
  }
  function updateFilter() {
    page = 1;
    render();
  }
  filter.oninput = updateFilter;
  function waiting() {
    body.setAttribute("aria-busy", "true");
    filter.hidden = pages.hidden = true;
    status.textContent = t("正在核对可换战技…", "Checking compatible skills…");
  }
  function show(choices: Choice[], total: number) {
    rows = choices;
    complete = total === rows.length;
    body.removeAttribute("aria-busy");
    title.textContent = t("可替换战技", "Compatible skills") + " · " + total;
    describe();
    filter.hidden = !complete || (total <= SHORT_LIST && !filter.value);
    if (complete && panel.open && !ashState && typeof api.entrySummariesWithMissing === "function") {
      labelFilter(true);
      void readAshNames();
    }
    render();
  }
  function failed(retry: () => void) {
    body.removeAttribute("aria-busy");
    rows = [];
    title.textContent = t("可替换战技", "Compatible skills");
    hint.textContent = "";
    status.replaceChildren(t("战技列表不完整。", "The list could not be verified."), button(t("重试", "Retry"), retry));
  }
  return { panel, cards, remember, describe, waiting, show, failed };
}

type Read = (kind: EntryLinks["kind"], limit: number, cursor?: string) => Promise<EntryLinks>;

function mountCandidates(slot: WeaponSkillSlot, controls: ReturnType<typeof listControls>, read: Read, live: () => boolean) {
  const rows = new Map<string, Choice>();
  const cursors = new Set<string>();
  let total: number | undefined;
  let cursor: string | undefined;
  let loading = false;
  let open = controls.panel.open;
  controls.panel.ontoggle = () => {
    if (open === controls.panel.open || !live()) return;
    open = controls.panel.open;
    controls.describe();
    controls.remember();
    if (open) void load();
  };

  async function load() {
    if (loading || !live()) return;
    if (total !== undefined && total === rows.size) return controls.show([...rows.values()], total);
    loading = true;
    controls.waiting();
    try {
      // The API pages by visible skill article, without a name filter. Fetch the
      // remaining pages only on expansion and filter before slicing the visible page.
      do {
        const result = await read("ash_compatible", controls.panel.open ? 100 : SHORT_LIST, cursor);
        if (!live()) return;
        if (result.availability !== "available") {
          if (total !== undefined || result.total || result.items.length) throw new Error();
          controls.panel.replaceWith(element("p", "muted", result.availability === "empty"
            ? t("未收录可用战灰。", "No compatible Ashes are listed in this edition.")
            : t("无法确认可用战灰。", "Compatible Ashes are unavailable.")));
          return;
        }
        total ??= result.total;
        if (result.total !== total || !result.items.length) throw new Error();
        for (const item of result.items) {
          if (rows.has(item.id)) throw new Error();
          rows.set(item.id, choice(result, item, slot.compatible_candidates, controls.cards));
        }
        cursor = result.next_cursor ?? undefined;
        if (rows.size > total || Boolean(cursor) !== (rows.size < total)) throw new Error();
        if (cursor) {
          if (cursors.has(cursor)) throw new Error();
          cursors.add(cursor);
        }
      } while (cursor && controls.panel.open);
      controls.show([...rows.values()], total);
    } catch {
      if (!live()) return;
      rows.clear();
      cursors.clear();
      cursor = undefined;
      total = undefined;
      controls.failed(() => void load());
    } finally {
      loading = false;
    }
  }
  void load();
}

export function mountWeaponSkillList(root: HTMLElement, options: Options): void {
  const { api, detail, history, signal, linksAvailable } = options;
  const owner = api.datasetId;
  const { entry, build_id: build } = detail;
  const id = entry.entity_id;
  if (!linksAvailable || !owner || owner.endsWith("-guide") || signal.aborted
    || detail.profile !== "local-full" || detail.mod_item || detail.status !== "found"
    || detail.schema_version !== "entry-detail-v1" || !build?.trim()
    || ("dataset_id" in detail && detail.dataset_id !== owner)
    || !["available", "partial"].includes(entry.availability) || !["weapon", "shield"].includes(entry.entity_type)
    || (!/^er:weapon:\d+$/.test(id) && !(entry.entity_type === "shield" && /^er:shield:\d+$/.test(id)))) return;
  const sections = root.querySelectorAll<HTMLElement>('[data-section-kind="skill"]');
  const section = sections[0];
  const slot = slotOf(detail);
  if (sections.length !== 1 || !section || section.querySelector(".weapon-skills")) return;
  const group = section.querySelector<HTMLElement>(":scope > .skill-candidates");
  if (group && group.dataset.skillOwner !== id) return;
  if (!slot && !group) return;
  const live = () => !signal.aborted && api.datasetId === owner && detail.build_id === build
    && detail.entry.entity_id === id && root.contains(section);
  const read: Read = async (kind, limit, cursor) => {
    const result = await api.entryLinks(id, build, { direction: "out", kind, limit, cursor }, signal);
    if (!live() || result.dataset_id !== owner || result.build_id !== build || result.entity_id !== id
      || result.kind !== kind || result.direction !== "out" || !Number.isSafeInteger(result.total)
      || result.total < 0 || !result.items.every(item => item.entity_type === "skill" && /^er:skill:\d+$/.test(item.id))) {
      throw new Error();
    }
    return result;
  };

  const saved = history?.read("weaponSkills");
  // The reading restorer must see only the links on the restored page, not
  // an off-page copy in the original, collapsed list while access is pending.
  const list = saved && group?.querySelector<HTMLElement>(".skill-list--compact");
  const body = list?.parentElement;
  list?.remove();
  void linksAvailable.then(allowed => {
    if (!live()) return;
    if (list) body?.append(list);
    if (allowed !== true) return;
    if (!slot) {
      group?.replaceWith(element("p", "muted", t("暂时无法确认可替换的战技。", "The skill slot is unconfirmed.")));
      return;
    }
    if (section.querySelector(".skill-slot .skill-card__heading a")) {
      void read("built_in", SHORT_LIST).then(result => {
        if (live() && result.availability === "available") enhanceDefault(section, slot, result);
      }).catch(() => { /* The existing default skill remains readable without a preview. */ });
    }
    if (!slot.is_replaceable) {
      group?.remove();
      return;
    }
    const target = group ?? element("section", "skill-candidates");
    if (!group) {
      target.dataset.skillOwner = id;
      section.append(target);
    }
    mountCandidates(slot, listControls(target, saved, options, live), read, live);
  }, () => {
    if (live() && list) body?.append(list);
  });
}
