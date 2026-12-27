import type { ApiClient } from "../api/client";
import { providedMethods, type ProvidedAcquisition, type ProvidedItems, type ProvidedMethod } from "../api/provided-items";
import type { EntryDetailResponse } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { displayEntryNames, t } from "../i18n";
import { acquisitionHash, resolveRoute } from "../router";
import { acquisitionLocationLabel } from "./acquisition-view";

const PAGE_SIZE = 20;

interface Options {
  api: Pick<ApiClient, "datasetId" | "entrySummaries" | "providedItems">;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  attach: (section: HTMLElement) => void;
  existingDrops?: HTMLElement | null;
  openItem?: (hash: string, acquisitionId: string, build: string) => void;
}

interface View {
  method?: ProvidedMethod;
  cursors: string[];
  selected?: string;
}

type Action = "initial" | "filter" | "page";

function node<K extends keyof HTMLElementTagNameMap>(tag: K, label = "", css = ""): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  if (label) el.textContent = label;
  if (css) el.className = css;
  return el;
}

function button(label: string, click: () => void) {
  const el = node("button", label, "button button--quiet");
  el.type = "button";
  el.onclick = click;
  return el;
}

function methodLabel(method: ProvidedMethod) {
  if (method === "merchant") return t("出售记录", "Shop listings");
  if (method === "enemy_drop") return t("可能掉落", "Possible drops");
  return t("首领奖励", "Boss rewards");
}

function recordText(record: ProvidedAcquisition) {
  const location = acquisitionLocationLabel({ ...record, region: null, region_zh: null });
  const qualifier = record.has_conditions === true ? t("有获取条件", "Requirements apply")
    : record.has_conditions === null ? t("条件待核实", "Conditions unconfirmed") : "";
  return [methodLabel(record.method), location, qualifier].filter(Boolean).join(" · ");
}

function readView(key: string): View {
  const saved = window.history.state?.providedItems;
  if (saved?.key !== key || !Array.isArray(saved.cursors)
    || !saved.cursors.every((v: unknown) => typeof v === "string" && /^[A-Za-z0-9_-]{1,2048}={0,2}$/.test(v))
    || (saved.method !== undefined && !providedMethods.includes(saved.method))) return { cursors: [] };
  return { method: saved.method, cursors: saved.cursors, selected: saved.selected };
}

export function mountProvidedItems({ api, detail, signal, attach, existingDrops, openItem }: Options): void {
  const { entity_id: id, entity_type: type } = detail.entry;
  const dataset = api.datasetId;
  const build = detail.build_id;
  if (signal.aborted || dataset !== "eldenring" || detail.profile !== "local-full" || !build
    || !["character", "npc", "creature", "boss"].includes(type)) return;

  const current = () => !signal.aborted && api.datasetId === dataset && detail.build_id === build
    && detail.entry.entity_id === id;
  const key = JSON.stringify([dataset, build, id]);
  const onEntry = () => {
    const route = resolveRoute(window.location.hash).route;
    return route.kind === "entry" && route.entityId === id
      && (new URLSearchParams(window.location.search).get("dataset") ?? "eldenring") === dataset;
  };
  function remember(view: View) {
    if (!current() || !onEntry()) return;
    const h = window.history;
    try {
      h.replaceState({ ...h.state, providedItems: { key, ...view } }, "", window.location.href);
    } catch {
      // Navigation must still work when browser history writes are unavailable.
    }
  }

  const area = node("section", "", "detail-section provided-items");
  area.dataset.sectionKind = "provided_items";
  const heading = node("h2", t("物品获取记录", "Item sources"));
  const body = node("div", "", "provided-items__body");
  const status = node("div", "", "provided-items__status");
  status.setAttribute("role", "status");
  area.append(heading, body, status);
  const drops = existingDrops?.querySelector<HTMLElement>(".drop-relation-list");
  const original = [...(drops?.children ?? [])].map(row => {
    const route = resolveRoute(row.querySelector("a")?.hash ?? "").route;
    return { row, id: route.kind === "entry" ? route.entityId : undefined };
  });
  let attached = false;
  let pending: AbortController | undefined;
  signal.addEventListener("abort", () => pending?.abort(), { once: true });

  function show(result?: ProvidedItems) {
    area.hidden = false;
    if (attached) return;
    attached = true;
    if (drops && !result?.methods.merchant) {
      area.className = "provided-items provided-items--embedded";
      heading.remove();
      drops.before(area);
    } else {
      attach(area);
    }
  }

  function coverDrops(result?: ProvidedItems) {
    if (!drops) return;
    const covered = new Set<string>();
    for (const item of result?.items ?? []) {
      for (const record of item.acquisitions) {
        if (record.method === "merchant") continue;
        covered.add(item.entity_id);
        covered.add(record.member_id);
      }
    }
    const others = original.filter(item => !item.id || !covered.has(item.id)).map(item => item.row);
    drops.replaceChildren(...others);
    drops.hidden = others.length === 0;
  }

  function recordLink(record: ProvidedAcquisition, view: View) {
    const link = node("a", "", "provided-items__link");
    const hash = acquisitionHash(record.member_id, record.acquisition_id, build);
    link.href = hash;
    link.dataset.acquisitionId = record.acquisition_id;
    link.dataset.build = build;
    link.onclick = event => {
      if (event.defaultPrevented || event.button || event.metaKey || event.shiftKey || event.ctrlKey || event.altKey) return;
      if (!current()) { event.preventDefault(); return; }
      remember({ ...view, selected: record.acquisition_id });
      if (openItem) {
        event.preventDefault();
        // The page reader restores by href, shared by many records. This panel restores by acquisition ID.
        link.closest("details")?.querySelector("summary")?.focus({ preventScroll: true });
        openItem(hash, record.acquisition_id, build);
      }
    };
    return link;
  }

  function render(result: ProvidedItems, view: View, reason: Action) {
    const head = node("div", "", "provided-items__head");
    const count = node("strong", t(
      `${result.total} 件物品 · ${result.record_total} 条记录`,
      `${result.total} ${result.total === 1 ? "item" : "items"} · ${result.record_total} ${result.record_total === 1 ? "record" : "records"}`,
    ));
    count.tabIndex = -1;
    head.append(count);
    const kinds = providedMethods.filter(method => result.methods[method]);
    if (kinds.length > 1 || view.method) {
      const select = node("select");
      select.setAttribute("aria-label", t("获取方式", "Acquisition method"));
      select.append(new Option(t("全部方式", "All methods"), ""));
      for (const method of kinds) select.append(new Option(`${methodLabel(method)} (${result.methods[method]})`, method));
      select.value = view.method ?? "";
      select.onchange = () => {
        const method = kinds.find(m => m === select.value);
        select.value = view.method ?? "";
        void load({ method, cursors: [] }, "filter");
      };
      head.append(select);
    } else if (kinds[0]) {
      heading.textContent = methodLabel(kinds[0]);
    }

    const list = node("ul", "", "provided-items__list");
    const thumbnails = result.items.map(item => {
      const row = node("li");
      const { primary, secondary } = displayEntryNames(item.name, item.name_en);
      const title = node("span", primary, "provided-items__title");
      if (secondary) title.append(node("small", secondary));
      if (item.acquisitions.length === 1) {
        const record = item.acquisitions[0]!;
        const link = recordLink(record, view);
        link.append(title, node("small", recordText(record)));
        row.append(link);
      } else {
        const details = node("details");
        const summary = node("summary");
        const n = item.acquisitions.length;
        summary.append(title, node("small", t(`${n} 条记录`, `${n} records`)));
        const routes = node("ul", "", "provided-items__records");
        const labels = new Map<string, HTMLElement>();
        item.acquisitions.forEach((record, i) => {
          const label = recordText(record);
          const groupKey = JSON.stringify([record.source_member_id, record.member_id, record.method,
            record.has_conditions, record.location, record.location_zh]);
          let li = labels.get(groupKey);
          if (!li) {
            li = node("li");
            li.append(node("p", label));
            labels.set(groupKey, li);
            routes.append(li);
          }
          const link = recordLink(record, view);
          link.textContent = t(`记录 ${i + 1}`, `Record ${i + 1}`);
          link.setAttribute("aria-label", `${primary} · ${label} · ${link.textContent}`);
          if (record.acquisition_id === view.selected) details.open = true;
          li.append(link);
        });
        details.append(summary, routes);
        row.append(details);
      }
      list.append(row);
      return { entityId: item.entity_id, host: title, label: primary };
    });

    body.replaceChildren(head);
    if (!drops && (result.methods.enemy_drop || result.methods.boss_reward)) {
      body.append(node("p", t(
        "记录按敌人汇总，具体遭遇、阶段与掉率尚未核实。",
        "These records are grouped by enemy. Encounter, phase and drop rate are unverified.",
      ), "muted"));
    }
    body.append(list);
    if (view.cursors.length || result.next_cursor) {
      const nav = node("div", "", "provided-items__pages");
      const prev = button(t("上一页", "Previous"), () => void load({
        method: view.method, cursors: view.cursors.slice(0, -1),
      }, "page"));
      const next = button(t("下一页", "Next"), () => void load({
        method: view.method, cursors: [...view.cursors, result.next_cursor!],
      }, "page"));
      prev.disabled = !view.cursors.length;
      next.disabled = !result.next_cursor;
      const pages = node("span", `${view.cursors.length + 1} / ${Math.ceil(result.total / PAGE_SIZE)}`);
      pages.setAttribute("role", "status");
      nav.append(prev, pages, next);
      body.append(nav);
    }
    coverDrops(result);
    show(result);
    hydrateEntryThumbnails(thumbnails, api, pending?.signal, build);
    if (reason === "filter") head.querySelector("select")?.focus({ preventScroll: true });
    if (reason === "page") {
      count.focus({ preventScroll: true });
      if (head.getBoundingClientRect().top < 80) head.scrollIntoView?.({ behavior: "instant", block: "start" });
    }
    if (reason === "initial" && view.selected
      && (document.activeElement === document.body || document.activeElement === existingDrops || document.activeElement === area)) {
      [...list.querySelectorAll<HTMLAnchorElement>("a")].find(link =>
        link.dataset.acquisitionId === view.selected)?.focus({ preventScroll: true });
    }
    if (reason !== "initial") remember(view);
  }

  async function load(view: View, reason: Action) {
    if (!current()) return;
    pending?.abort();
    const request = pending = new AbortController();
    const active = () => current() && !request.signal.aborted;
    area.setAttribute("aria-busy", "true");
    status.replaceChildren();
    try {
      const result = await api.providedItems(id, build, {
        method: view.method, limit: PAGE_SIZE, cursor: view.cursors.at(-1),
      }, request.signal);
      if (!active() || result.dataset_id !== dataset || result.build_id !== build || result.entity_id !== id) return;
      if (result.availability !== "available" || !result.items.length) {
        if (result.availability === "empty" && (view.method || view.cursors.length)) {
          void load({ cursors: [] }, "initial");
          return;
        }
        if (attached) {
          coverDrops();
          body.replaceChildren();
          area.hidden = true;
        }
        return;
      }
      render(result, view, reason);
    } catch (error) {
      if (!active()) return;
      if (view.cursors.length && (error as { status?: number })?.status === 409) {
        void load({ method: view.method, cursors: [] }, "page");
        return;
      }
      status.append(node("span", t("暂时无法读取物品记录。", "Could not load item records.")),
        button(t("重试", "Retry"), () => void load(view, reason)));
      show();
    } finally {
      if (active()) area.removeAttribute("aria-busy");
    }
  }
  void load(onEntry() ? readView(key) : { cursors: [] }, "initial");
}
