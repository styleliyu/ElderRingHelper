import { ApiClientError, type ApiClient } from "../api/client";
import type { EntryDetailResponse, EntryLinks, SkillLinkKind } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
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
  attach: (section: HTMLElement) => void;
}

function button(label: string, action?: () => void): HTMLButtonElement {
  const item = document.createElement("button");
  item.type = "button";
  item.className = "button button--quiet";
  item.textContent = label;
  if (action) item.onclick = action;
  return item;
}

const initialView = (): LinkView => ({ expanded: false, cursors: [] });

export function mountSkillLinks({ api, detail, signal, history, attach }: Options): void {
  const { entity_id: center, entity_type: type } = detail.entry;
  const ash = type === "ash_of_war";
  if (!ash && type !== "skill") return;
  const area = document.createElement("section");
  area.className = "detail-section skill-links";
  area.dataset.sectionKind = "skill_links";
  const heading = document.createElement("h2");
  heading.textContent = t("关联装备", "Linked equipment");
  area.append(heading);
  let attached = false;

  function group(kind: SkillLinkKind) {
    const list = document.createElement("section");
    list.className = "skill-links__group";
    list.dataset.kind = kind;
    list.hidden = true;
    area.append(list);
    const label = kind === "built_in" ? t("自带此战技", "Default skill")
      : t("可安装此战灰", "Compatible with this Ash of War");
    let pending: AbortController | undefined;
    signal.addEventListener("abort", () => pending?.abort(), { once: true });
    const reveal = () => {
      area.hidden = false;
      list.hidden = false;
      if (!attached) {
        attached = true;
        attach(area);
      }
    };
    function render(result: EntryLinks, view: LinkView, restoreFocus: boolean) {
      list.replaceChildren();
      if (result.availability !== "available" && view.weaponType === undefined) {
        list.hidden = true;
        if (attached && !area.querySelector(".skill-links__group:not([hidden])")) area.hidden = true;
        return;
      }
      const head = document.createElement("div");
      head.className = "skill-links__head";
      const title = document.createElement("h3");
      title.textContent = label;
      const count = document.createElement("span");
      count.className = "skill-links__count";
      count.textContent = String(result.total);
      title.append(" ", count);
      head.append(title);
      const related = new Set(result.items.flatMap(item => item.bindings
        .map(link => ash ? link.skill_id : link.ash_id).filter(id => Boolean(id))));
      if (related.size === 1) {
        const link = document.createElement("a");
        link.className = "text-link";
        link.href = entryHash([...related][0]!);
        link.textContent = ash ? t("查看战技", "View skill") : t("查看战灰", "View Ash of War");
        head.append(link);
      }
      const types = result.weapon_types.filter(type => weaponTypeLabel(type));
      if (types.length > 1 || view.weaponType !== undefined) {
        const type = document.createElement("select");
        type.setAttribute("aria-label", label + t(" · 武器类型", " · Weapon type"));
        type.append(new Option(t("全部武器类型", "All weapon types"), ""));
        for (const id of types) type.append(new Option(weaponTypeLabel(id), String(id)));
        type.value = view.weaponType === undefined ? "" : String(view.weaponType);
        type.onchange = () => void load({
          expanded: view.expanded, cursors: [], weaponType: type.value ? Number(type.value) : undefined,
        }, "filter");
        head.append(type);
      }
      const grid = document.createElement("ul");
      grid.className = "skill-links__list";
      const thumbnails = result.items.map(item => {
        const row = document.createElement("li");
        const { primary: name, secondary } = displayEntryNames(item.name, item.name_en);
        const link = document.createElement("a");
        link.href = entryHash(item.id);
        link.className = "skill-links__entry";
        const title = document.createElement("span");
        title.textContent = name;
        const category = weaponTypeLabel(item.weapon_type);
        if (category) {
          const hint = document.createElement("small");
          hint.textContent = category === name && secondary ? secondary : category;
          title.append(hint);
        }
        link.append(title);
        const preview = button(t("预览", "Preview"));
        preview.dataset.previewId = item.id;
        preview.setAttribute("aria-label", t(`预览${name}`, `Preview ${name}`));
        row.append(link, preview);
        grid.append(row);
        return { entityId: item.id, host: link, label: name };
      });
      list.append(head, grid);
      const nav = document.createElement("div");
      nav.className = "skill-links__pages";
      if (!view.expanded && result.next_cursor) {
        nav.append(button(t(`查看全部 ${result.total} 项`, `See all ${result.total}`),
          () => void load({ ...view, expanded: true }, "page")));
      }
      if (view.expanded) {
        const page = view.cursors.length + 1;
        const prev = button(t("上一页", "Previous"), () => void load({ ...view, cursors: view.cursors.slice(0, -1) }, "page"));
        prev.disabled = !view.cursors.length;
        const next = button(t("下一页", "Next"), () => void load({ ...view, cursors: [...view.cursors, result.next_cursor!] }, "page"));
        next.disabled = !result.next_cursor;
        if (!prev.disabled || !next.disabled) {
          const pages = document.createElement("span");
          pages.textContent = `${page} / ${Math.ceil(result.total / PAGE_SIZE)}`;
          pages.setAttribute("role", "status");
          nav.append(prev, pages, next);
        }
        nav.append(button(t("收起", "Show less"),
          () => void load({ ...view, expanded: false, cursors: [] }, "page")));
      }
      if (nav.childElementCount) list.append(nav);
      if (!result.total) list.append(t("没有符合此类型的装备。", "No equipment matches this type."));
      reveal();
      hydrateEntryThumbnails(thumbnails, api, pending?.signal, detail.build_id);
      if (restoreFocus) {
        title.tabIndex = -1;
        title.focus({ preventScroll: true });
        if (head.getBoundingClientRect().top < 100) list.scrollIntoView?.({ block: "start", behavior: "instant" });
      }
    }
    async function load(view: LinkView, action?: "page" | "filter") {
      if (signal.aborted) return;
      pending?.abort();
      const request = pending = new AbortController();
      list.setAttribute("aria-busy", "true");
      try {
        const result = await api.entryLinks(center, detail.build_id, {
          kind, direction: "in", limit: view.expanded ? PAGE_SIZE : PREVIEW_SIZE,
          cursor: view.cursors.at(-1), weaponType: view.weaponType,
        }, request.signal);
        if (request.signal.aborted) return;
        render(result, view, action === "page");
        if (action === "filter") list.querySelector("select")?.focus({ preventScroll: true });
        history?.write(kind, view);
      } catch (error) {
        if (request.signal.aborted) return;
        if (view.cursors.length && error instanceof ApiClientError && error.status === 409) {
          return void load({ ...view, cursors: [] }, "page");
        }
        list.replaceChildren();
        const msg = document.createElement("span");
        msg.setAttribute("role", "status");
        msg.textContent = label + t(" · 加载失败", " · Failed to load");
        list.append(msg, button(t("重试", "Retry"), () => void load(view, "page")));
        reveal();
      } finally {
        if (!request.signal.aborted) list.removeAttribute("aria-busy");
      }
    }
    void load(history?.read(kind) ?? initialView());
  }
  if (!ash) group("built_in");
  group("ash_compatible");
}
