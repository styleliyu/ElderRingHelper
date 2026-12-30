import { button, element, statusElement, textLink } from "../dom";
import { ApiClientError, type ApiClient } from "../api/client";
import type { EntryDetailResponse, EntryLinks, SkillLinkKind } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import { appendCursorPages, beginPageChange, weaponTypeSelect } from "./cursor-pages";
import { bindSkillPreview, bindSkillPreviewAshes } from "./skill-preview";
import { weaponTypeLabel } from "../search/catalog";
import "./skill-links.css";

const PREVIEW_SIZE = 3;
const PAGE_SIZE = 18;

interface LinkView {
  expanded: boolean;
  weaponType?: number;
  cursors: string[];
}

export interface LinkHistory {
  read: (kind: SkillLinkKind) => LinkView | undefined;
  write: (kind: SkillLinkKind, view: LinkView) => void;
}

interface Options {
  api: ApiClient;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  history?: LinkHistory;
  updateLayout?: (render: () => void) => void;
  attach: (section: HTMLElement) => void;
}

function initialView(saved?: LinkView): LinkView {
  if (!saved || (saved.weaponType !== undefined && (!Number.isSafeInteger(saved.weaponType) || !weaponTypeLabel(saved.weaponType)))) {
    return { expanded: false, cursors: [] };
  }
  const expanded = saved.expanded === true;
  const cursors = expanded && Array.isArray(saved.cursors)
    && saved.cursors.every(value => typeof value === "string" && value.length && value.length <= 2048) ? [...saved.cursors] : [];
  return { expanded, cursors, ...(saved.weaponType !== undefined && { weaponType: saved.weaponType }) };
}

function equipmentCount(total: number) {
  return t(`共 ${total} 件`, `${total} ${total === 1 ? "item" : "items"}`);
}

function weaponFilter(result: EntryLinks, selected: number | undefined, label: string, change: (id?: number) => void) {
  const types = result.availability === "available" || result.availability === "empty"
    ? result.weapon_types.filter(type => weaponTypeLabel(type)) : [];
  if (selected === undefined && (types.length < 2 || result.total <= PREVIEW_SIZE)) return;
  if (selected !== undefined && !types.includes(selected) && weaponTypeLabel(selected)) types.push(selected);
  const filter = weaponTypeSelect(types, label + t(" · 武器类型", " · Weapon type"));
  filter.value = selected === undefined ? "" : String(selected);
  filter.onchange = () => change(filter.value ? Number(filter.value) : undefined);
  return filter;
}

function linkedEntries(result: EntryLinks, ash: boolean) {
  if (result.kind !== "ash_compatible" || result.availability !== "available") return [];
  if (!ash && result.ash_ids !== undefined) return result.ash_ids;
  const ids = new Set<string>();
  for (const item of result.items) {
    for (const binding of item.bindings) {
      if (ash) {
        if (binding.ash_id === result.entity_id && /^er:skill:\d+$/.test(binding.skill_id)) ids.add(binding.skill_id);
      } else if (binding.ash_id && /^er:gem:\d+$/.test(binding.ash_id)) ids.add(binding.ash_id);
    }
  }
  return [...ids];
}

function showRelated(
  host: HTMLElement, ids: string[], ash: boolean, api: ApiClient, result: EntryLinks, signal: AbortSignal, pageOnly: boolean,
) {
  if (!ids.length) return;
  const links = element("div", "skill-links__related");
  const label = ash ? t("查看战技", "View skill") : t("查看战灰", "View Ash of War");
  const single = ids.length === 1 ? textLink(entryHash(ids[0]!), label) : undefined;
  const current = () => !signal.aborted && api.datasetId === result.dataset_id && links.isConnected;
  if (single) links.append(single);
  else links.setAttribute("role", "status");
  host.append(links);
  async function captions() {
    if (!single) links.textContent = t("正在核对名称…", "Checking names…");
    try {
      const { items, missingIds } = await api.entrySummariesWithMissing(ids, signal, result.build_id);
      if (!current()) return;
      if (!ash) bindSkillPreviewAshes(result, items, missingIds);
      const choices: HTMLAnchorElement[] = [];
      for (const id of ids) {
        const entry = items.get(id);
        if (!entry || entry.entity_id !== id || entry.entity_type !== (ash ? "skill" : "ash_of_war")
          || (!entry.name_zh?.trim() && !entry.name_en?.trim())) continue;
        const name = displayEntryNames(entry.name_zh, entry.name_en).primary;
        if (single) {
          const prefix = ash ? t("战技", "Skill") : pageOnly ? t("本页适配", "On this page") : t("适配", "Compatible");
          single.textContent = [prefix, name].join(" · ");
          return;
        }
        const href = entryHash(id) + (ash ? "" : "?anchor=section-skill-links");
        choices.push(textLink(href, name, "text-link skill-links__choice"));
      }
      if (single) {
        single.remove();
        return;
      }
      if (new Set(choices.map(link => link.textContent)).size < choices.length) {
        choices.forEach((link, index) => link.prepend(`${index + 1} · `));
      }
      links.replaceChildren(...choices);
      if (!choices.length) links.textContent = t("暂无可核对的词条。", "No confirmed entries.");
    } catch {
      if (!single && current()) links.replaceChildren(button(t("重试", "Retry"), () => void captions()));
    }
  }
  void captions();
}

export function mountSkillLinks({ api, detail, signal, history, attach, updateLayout }: Options): void {
  const { entity_id: center, entity_type: type } = detail.entry;
  const ash = type === "ash_of_war";
  if (!ash && type !== "skill") return;
  const dataset = api.datasetId;
  const build = detail.build_id;
  const live = () => !signal.aborted && api.datasetId === dataset && detail.build_id === build && detail.entry.entity_id === center;
  const area = element("section", "detail-section skill-links");
  area.dataset.sectionKind = "skill_links";
  const heading = element("h2", undefined, t("关联装备", "Linked equipment"));
  area.append(heading);
  let attached = false;

  function group(kind: SkillLinkKind) {
    const list = element("section", "skill-links__group");
    list.dataset.kind = kind;
    list.hidden = true;
    area.append(list);
    const label = kind === "built_in" ? t("自带此战技", "Default skill")
      : t("可安装此战灰", "Compatible with this Ash of War");
    let pending: AbortController | undefined;
    let displayed: LinkView | undefined;
    let failure: HTMLElement | undefined;
    signal.addEventListener("abort", () => pending?.abort(), { once: true });
    const reveal = () => {
      area.hidden = false;
      list.hidden = false;
      if (!attached) {
        attached = true;
        attach(area);
      }
    };
    function render(result: EntryLinks, view: LinkView, request: AbortSignal, action?: "page" | "filter") {
      list.replaceChildren();
      displayed = view;
      const related = linkedEntries(result, ash);
      const skillAshes = !ash && kind === "ash_compatible" && result.availability === "available";
      const needsAsh = skillAshes && related.length !== 1;
      // Older responses cannot attribute equipment on other pages to the Ash shown here.
      const pageOnly = skillAshes && result.ash_ids === undefined && result.total > result.items.length;
      if ((result.availability !== "available" || (needsAsh && !related.length)) && view.weaponType === undefined) {
        list.hidden = true;
        if (attached && !area.querySelector(".skill-links__group:not([hidden])")) area.hidden = true;
        return;
      }
      const head = element("div", "skill-links__head");
      const groupLabel = needsAsh && related.length
        ? pageOnly ? t("本页战灰 · 选择后查看装备", "Choose an Ash of War on this page")
          : t("选择战灰查看可安装的装备", "Choose an Ash of War to see compatible equipment")
        : label;
      const title = element("h3", undefined, groupLabel);
      head.append(title);
      const known = !needsAsh && (result.availability === "available" || result.availability === "empty");
      const total = known && !pageOnly && view.weaponType !== undefined ? equipmentCount(result.total) : "";
      if (known || pageOnly) {
        const summary = element("div", "skill-links__total");
        if (total) {
          const count = statusElement("strong", undefined, total);
          summary.append(count);
        }
        if (!view.expanded && result.next_cursor) {
          const more = button(t("查看全部", "See all"), () => void load({ ...view, expanded: true }, "page"));
          more.setAttribute("aria-label", [more.textContent, groupLabel, weaponTypeLabel(view.weaponType), total].filter(Boolean).join(" · "));
          summary.classList.add("skill-links__pages");
          summary.append(more);
        }
        if (summary.childElementCount) head.append(summary);
      }
      const filter = needsAsh && !pageOnly && view.weaponType === undefined ? undefined
        : weaponFilter(result, view.weaponType, groupLabel, weaponType =>
          void load({ expanded: view.expanded, cursors: [], weaponType }, "filter"));
      if (filter) {
        if (total) filter.setAttribute("aria-description", total);
        head.append(filter);
      }
      list.append(head);
      showRelated(list, related, ash, api, result, request, pageOnly);
      const finish = () => {
        if ((known || pageOnly) && view.expanded && result.total > PREVIEW_SIZE) {
          const nav = element("div", "skill-links__pages");
          if (view.cursors.length || result.next_cursor) {
            appendCursorPages(nav, view.cursors, result, PAGE_SIZE,
              cursors => void load({ ...view, cursors }, "page"));
          }
          nav.append(button(t("收起", "Show less"),
            () => void load({ ...view, expanded: false, cursors: [] }, "page")));
          list.append(nav);
        }
        reveal();
        if (!action) return;
        if (action === "filter" && filter) filter.focus({ preventScroll: true });
        else {
          title.tabIndex = -1;
          title.focus({ preventScroll: true });
          const bounds = head.getBoundingClientRect();
          const inset = parseFloat(getComputedStyle(list).scrollMarginTop) || 100;
          if (bounds.top < inset || bounds.bottom > window.innerHeight) {
            list.scrollIntoView?.({ block: "start", behavior: "instant" });
          }
        }
      };
      if (!known || result.availability === "empty") {
        if (!needsAsh || !related.length) {
          const message = element("p", "muted", known ? t("没有符合此类型的装备。", "No equipment matches this type.")
            : t("暂时无法核对这组装备。", "Equipment information unavailable."));
          message.setAttribute("role", "status");
          list.append(message);
        }
        finish();
        return;
      }
      const grid = element("ul", "skill-links__list");
      const thumbnails = result.items.map(item => {
        const row = element("li");
        const { primary: name, secondary } = displayEntryNames(item.name, item.name_en);
        const link = element("a");
        link.href = entryHash(item.id);
        link.className = "skill-links__entry";
        const title = element("span", undefined, name);
        const category = weaponTypeLabel(item.weapon_type);
        if (category) {
          const hint = element("small", undefined, category === name && secondary ? secondary : category);
          title.append(hint);
        }
        link.append(title);
        const preview = button(t("预览", "Preview"));
        preview.dataset.previewId = item.id;
        preview.setAttribute("aria-label", t(`预览${name}`, `Preview ${name}`));
        preview.setAttribute("aria-description", label);
        link.setAttribute("aria-description", label);
        bindSkillPreview(link, result, item);
        bindSkillPreview(preview, result, item);
        row.append(link, preview);
        grid.append(row);
        return { entityId: item.id, host: link, label: name };
      });
      list.append(grid);
      finish();
      hydrateEntryThumbnails(thumbnails, api, request, build);
    }
    async function load(view: LinkView, action?: "page" | "filter") {
      if (!live()) return;
      pending?.abort();
      const request = pending = new AbortController();
      const finish = beginPageChange(list, () => !request.signal.aborted && live(), updateLayout);
      try {
        const result = await api.entryLinks(center, build, {
          kind, direction: "in", limit: view.expanded ? PAGE_SIZE : PREVIEW_SIZE,
          cursor: view.cursors.at(-1), weaponType: view.weaponType,
        }, request.signal);
        finish(focus => {
          render(result, view, request.signal, focus ? action : undefined);
          try { history?.write(kind, view); } catch { /* Keep the list usable when history is unavailable. */ }
        });
      } catch (error) {
        if (request.signal.aborted || !live()) return;
        if (view.cursors.length && error instanceof ApiClientError && error.status === 409) {
          return void load({ ...view, cursors: [] }, action);
        }
        finish(focus => {
          const filter = list.querySelector("select");
          if (filter) filter.value = String(displayed?.weaponType ?? "");
          failure?.remove();
          failure = statusElement("div", "skill-links__head", (displayed ? "" : label + " · ") + t("加载失败", "Failed to load"));
          const retry = button(t("重试", "Retry"), () => void load(view, action ?? "page"));
          failure.append(retry);
          const head = list.querySelector(".skill-links__head");
          if (head && (action === "filter" || !displayed?.expanded)) head.after(failure);
          else list.append(failure);
          reveal();
          if (action && focus) retry.focus();
        });
      }
    }
    void load(initialView(history?.read(kind)));
  }
  if (!ash) group("built_in");
  group("ash_compatible");
}
