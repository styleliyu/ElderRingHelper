import { button, statusElement } from "../dom";
import type { ApiClient } from "../api/client";
import type { EnchantableWeapon, EnchantableWeapons, EnchantableWeaponsQuery } from "../api/enchantable-weapons";
import { isEnchantmentMedium } from "../api/enchantment-medium";
import type { EntryDetailResponse } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { AFFINITY_LABELS_ZH, displayEntryNames, localizeAffinity, t } from "../i18n";
import { resolveRoute } from "../router";
import { appendCursorPages, beginPageChange, weaponTypeSelect } from "./cursor-pages";
import { weaponTypeLabel } from "../search/catalog";
import { element } from "./matrix-table";
import { configLabel, weaponHref } from "./mechanic-configuration";

const PAGE_SIZE = 15;
const PREVIEW = 3;

interface Options {
  api: Pick<ApiClient, "datasetId" | "entrySummaries" | "enchantableWeapons">;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  updateLayout?: (render: () => void) => void;
  attach(section: HTMLElement): void;
}

interface View extends Pick<EnchantableWeaponsQuery, "affinity" | "weaponType"> {
  expanded: boolean;
  cursors: string[];
}

type Action = "initial" | "page" | "affinity" | "weaponType";

function restore(key: string): View {
  const saved = window.history.state?.enchantableWeapons;
  if (saved?.key !== key || typeof saved.expanded !== "boolean" || !Array.isArray(saved.cursors)
    || (!saved.expanded && saved.cursors.length)
    || !saved.cursors.every((v: unknown) => typeof v === "string" && /^[\w-]{1,2048}$/.test(v))
    || (saved.affinity !== undefined && (typeof saved.affinity !== "string" || !Object.hasOwn(AFFINITY_LABELS_ZH, saved.affinity)))
    || (saved.weaponType !== undefined && (!Number.isSafeInteger(saved.weaponType) || saved.weaponType < 0 || saved.weaponType > 255))) {
    return { expanded: false, cursors: [] };
  }
  const { expanded, affinity, weaponType, cursors } = saved;
  return { expanded, affinity, weaponType, cursors };
}

function weapon(item: EnchantableWeapon, list: HTMLElement) {
  const row = element("li");
  const { primary } = displayEntryNames(item.name, item.name_en);
  const title = element("span", primary);
  const category = weaponTypeLabel(item.weapon_type);
  const more = element("div", undefined, "enchantable-weapons__more");
  const main = element("a", undefined, "skill-links__entry");
  const first = item.affinities.includes("standard") ? "standard" : item.affinities[0];
  for (const affinity of item.affinities) {
    const config = { id: item.member_id, affinity, level: 0 };
    const label = configLabel(config);
    const link = affinity === first ? main : element("a", label, "text-link");
    link.href = weaponHref(config);
    link.dataset.affinity = affinity;
    if (link === main) {
      title.append(element("small", [category, label].filter(Boolean).join(" · ")));
      main.append(title);
    } else {
      link.setAttribute("aria-label", primary + " · " + label);
      more.append(link);
    }
  }
  row.append(main);
  if (more.childElementCount) row.append(more);
  list.append(row);
  return { entityId: item.entity_id, host: main, label: primary };
}

export function mountEnchantableWeapons({ api, detail, signal, attach, updateLayout }: Options): void {
  const { entity_id: id, entity_type: type } = detail.entry;
  const build = detail.build_id;
  const dataset = api.datasetId;
  if (signal.aborted || dataset !== "eldenring" || !api.enchantableWeapons || !isEnchantmentMedium(detail)) return;
  const key = JSON.stringify([dataset, build, id]);
  const live = () => !signal.aborted && api.datasetId === dataset && detail.build_id === build && detail.entry.entity_id === id;
  const hand = type === "consumable" ? "unspecified" : "right";
  const area = element("section", undefined, "detail-section enchantable-weapons");
  area.dataset.sectionKind = "enchantable_weapons";
  const heading = element("h2", t("可附魔武器", "Enchantable weapons"));
  heading.tabIndex = -1;
  const note = element("p", hand === "right"
    ? t("武器需持于右手，并满足施法条件。", "Hold the weapon in your right hand and meet the casting requirements.")
    : t("油脂说明未指定用哪只手持武器。", "The grease description does not specify a hand."), "muted");
  const body = element("div");
  const status = statusElement("div");
  area.append(heading, note, body, status);
  let attached = false;
  let pending: AbortController | undefined;
  let resetFilters: (() => void) | undefined;
  signal.addEventListener("abort", () => pending?.abort(), { once: true });

  function remember(view: View) {
    const route = resolveRoute(window.location.hash).route;
    if (!live() || route.kind !== "entry" || route.entityId !== id
      || (new URLSearchParams(window.location.search).get("dataset") ?? "eldenring") !== dataset) return;
    const h = window.history;
    try {
      h.replaceState({ ...h.state, enchantableWeapons: { key, ...view } }, "", window.location.href);
    } catch { /* Keep native links usable if the browser refuses a history write. */ }
  }

  function render(result: EnchantableWeapons, view: View, action: Action) {
    const head = element("div", undefined, "skill-links__head");
    const affinity = element("select", undefined, "text-select");
    affinity.setAttribute("aria-label", t("质变", "Affinity"));
    affinity.append(new Option(t("全部质变", "All affinities"), ""));
    for (const name of result.affinities) affinity.append(new Option(localizeAffinity(name), name));
    const category = weaponTypeSelect(result.weapon_types);
    resetFilters = () => {
      affinity.value = view.affinity ?? "";
      category.value = String(view.weaponType ?? "");
    };
    resetFilters();
    head.append(affinity, category);
    function filter(field: "affinity" | "weaponType") {
      void load({ expanded: view.expanded, cursors: [], affinity: affinity.value || undefined,
        weaponType: category.value ? Number(category.value) : undefined }, field);
    }
    affinity.onchange = () => filter("affinity");
    category.onchange = () => filter("weaponType");
    const list = element("ul", undefined, "skill-links__list");
    const thumbnails = result.items.map(item => weapon(item, list));
    const pages = element("div", undefined, "skill-links__pages");
    if (view.expanded && (view.cursors.length || result.next_cursor)) {
      appendCursorPages(pages, view.cursors, result, PAGE_SIZE,
        cursors => void load({ ...view, cursors }, "page"));
    }
    if (result.total > PREVIEW) {
      const label = view.expanded ? t("收起", "Show less") : t("查看全部", "See all");
      const toggle = button(label, () => void load({ ...view, expanded: !view.expanded, cursors: [] }, "page"));
      toggle.setAttribute("aria-expanded", String(view.expanded));
      pages.append(toggle);
    }
    body.replaceChildren(head);
    if (result.total) body.append(list);
    else pages.append(element("span", t("没有符合条件的武器。", "No weapons match these filters.")),
      button(t("清除筛选", "Clear filters"), () => void load({ expanded: false, cursors: [] }, "page")));
    if (pages.childElementCount) body.append(pages);
    body.append(element("p", t("原版 1.17.1 · 按说明与 +0 参数筛选。附魔效果未经实测，质变还受战灰限制。",
      "Base game 1.17.1 · Based on descriptions and +0 stats. Effects untested. Check the Ash of War for affinity limits."), "muted"));
    area.hidden = false;
    if (!attached) {
      attached = true;
      attach(area);
    }
    hydrateEntryThumbnails(thumbnails, api, pending?.signal, build);
    if (action !== "initial") {
      const target = action === "page" ? heading : action === "affinity" ? affinity : category;
      target.focus({ preventScroll: true });
      if (action === "page" && heading.getBoundingClientRect().top < (parseFloat(getComputedStyle(area).scrollMarginTop) || 90)) {
        area.scrollIntoView?.({ block: "start", behavior: "instant" });
      }
    }
    remember(view);
  }

  function hide() {
    area.hidden = true;
    body.replaceChildren();
  }

  async function load(view: View, action: Action, retryCold = action === "initial") {
    if (!live()) return;
    pending?.abort();
    const request = pending = new AbortController();
    const active = () => live() && !request.signal.aborted;
    const finish = beginPageChange(area, active, updateLayout);
    status.replaceChildren();
    const cursor = view.cursors.at(-1);
    const { affinity, weaponType } = view;
    try {
      const result = await api.enchantableWeapons(id, build, {
        affinity, weaponType, cursor, limit: view.expanded ? PAGE_SIZE : PREVIEW,
      }, request.signal);
      if (!active()) return;
      if (result.dataset_id !== dataset || result.build_id !== build || result.entity_id !== id
        || result.game_version !== "1.17.1" || result.context !== "shared" || result.upgrade_level !== 0
        || result.hand !== hand || !result.source_revision
        || !["available", "empty"].includes(result.availability)) return finish(hide);
      if (result.availability === "empty") {
        if (cursor) return void load({ ...view, cursors: [] }, action);
        if (!affinity && weaponType === undefined) return finish(hide);
      }
      finish(focus => render(result, view, focus ? action : "initial"));
    } catch (error) {
      if (!active()) return;
      const failure = error as { status?: number; kind?: string };
      // The first local request can time out while the shared index finishes.
      if (retryCold && failure?.kind === "timeout") return void load(view, action, false);
      if (cursor && (failure?.status === 409 || failure?.status === 422)) {
        return void load({ ...view, cursors: [] }, action, retryCold);
      }
      if (!attached || failure?.kind === "invalid-response" || (failure?.status && failure.status < 500)) return finish(hide);
      finish(focus => {
        resetFilters?.();
        const retry = button(t("重试", "Retry"), () => void load(view, action));
        status.append(t("读取失败，仍显示上次结果。", "Load failed. Showing previous results."), retry);
        if (action === "page") body.after(status);
        else body.before(status);
        if (focus) retry.focus();
      });
    }
  }
  void load(restore(key), "initial");
}
