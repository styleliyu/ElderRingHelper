import { element, button, textLink } from "../dom";
import { permanentError, type ApiClient } from "../api/client";
import type { RouteClue } from "../api/map-routes";
import type { DetailSection, EntryDetailResponse } from "../api/types";
import { applyMapLocation, renderPublicAcquisitionSection } from "../entry-detail/acquisition-view";
import { internalGuideText } from "../entry-detail/source-links";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash } from "../router";
import "./route-detail.css";

interface Acquisition {
  method: string;
  section: DetailSection;
}
interface MemberRoutes {
  name: string;
  hint: string | null;
  records: Map<string, Acquisition | null>;
}
type Result = MemberRoutes | "stale" | "unavailable";
interface PageCache {
  api: ApiClient;
  dataset: string;
  build: string;
  members: Map<string, Promise<Result>>;
}

// A page request owns its cache. Never retain a full detail response, especially inline geography images.
const pages = new WeakMap<AbortSignal, PageCache>();
const visible = (availability: string) => availability === "available" || availability === "partial";

function project(detail: EntryDetailResponse, member: string, build: string, dataset: string): Result {
  if (!detail || detail.status !== "found") return "unavailable";
  if (detail.build_id !== build || ("dataset_id" in detail && detail.dataset_id !== dataset)) return "stale";
  const entry = detail.entry;
  if (entry?.entity_id !== member || !visible(entry.availability) || !Array.isArray(detail.sections)) return "unavailable";
  const records = new Map<string, Acquisition | null>();
  for (const section of detail.sections) {
    if (section?.kind !== "acquisition" || !visible(section.availability)) continue;
    const items = section.data?.records;
    if (!Array.isArray(items)) continue;
    for (const item of items) {
      const id = item?.acquisition_id;
      if (typeof id !== "string") continue;
      // Duplicate identities cannot establish which conditions belong to this clue.
      const conflict = records.has(id) || (item.member_id != null && item.member_id !== member);
      // Section-level references and sibling records can belong to other routes.
      records.set(id, conflict ? null : {
        method: item.acquisition_type,
        section: {
          kind: "acquisition", availability: section.availability, context: section.context,
          source_refs: [], data: { records: [item] },
        },
      });
    }
  }
  const hint = (isEn() ? entry.disambiguation_hint_en : entry.disambiguation_hint)?.trim();
  return {
    name: displayEntryNames(entry.name_zh, entry.name_en).primary,
    hint: hint && !internalGuideText(hint) ? hint : null,
    records,
  };
}

function readMember(api: ApiClient, member: string, build: string, signal: AbortSignal): Promise<Result> {
  const dataset = api.datasetId;
  let page = pages.get(signal);
  if (!page || page.api !== api || page.dataset !== dataset || page.build !== build) {
    page = { api, dataset, build, members: new Map() };
    pages.set(signal, page);
  }
  const cached = page.members.get(member);
  if (cached) return cached;
  const { members } = page;
  const request = api.entryDetail<EntryDetailResponse>(member, new URLSearchParams(), signal)
    .then(detail => project(detail, member, build, dataset));
  members.set(member, request);
  void request.catch(() => members.delete(member));
  return request;
}

function renderRoute(container: HTMLElement, result: Result, member: string, id: string, row: RouteClue, dataset: string, restored?: string[]) {
  if (result === "stale") {
    container.textContent = t("地图与词条的版本不一致，请刷新地图。", "The map and entry versions differ. Refresh the map.");
    return;
  }
  const unavailable = t("暂时无法确认这条线索对应的获取方式。", "No unique acquisition record is available for this clue.");
  if (result === "unavailable") {
    container.textContent = unavailable;
    return;
  }
  const record = result.records.get(id);
  if (!record || record.method !== row.method) {
    container.textContent = unavailable;
    return;
  }
  const rendered = renderPublicAcquisitionSection(record.section, dataset);
  const list = rendered.querySelector(".acquisition-list");
  if (!list) {
    container.textContent = t("这条线索暂无可展示的取得说明。", "No acquisition instructions are available for this clue.");
    return;
  }
  const target = element("p", "map-route-detail__item");
  const same = member === row.entity_id && !result.hint && result.name === displayEntryNames(row.name, row.name_en).primary;
  if (!same) target.append(t("对应物品", "Item"));
  target.append(textLink(entryHash(member), !same && result.name || t("查看词条", "View entry")));
  if (result.hint) target.append(result.hint);
  const card = list.querySelector<HTMLElement>(".acquisition-card");
  if (card && dataset === "eldenring") applyMapLocation(card, row);
  const clue = container.closest(".map-clue");
  const heading = card?.querySelector(":scope > strong");
  if (heading && heading.textContent === clue?.firstElementChild?.textContent) heading.remove();
  const details = list.querySelector<HTMLDetailsElement>(".acquisition-details");
  if (row.guide_source) {
    const hint = clue?.querySelector(".map-guide-hint")?.textContent;
    const credit = details?.querySelector(":scope > p.muted");
    const citation = credit?.textContent;
    const action = citation && hint?.startsWith(citation) ? hint.slice(citation.length).trim() : hint;
    const copy = card?.querySelector(":scope > p.acquisition-conditions");
    if (copy && !copy.childElementCount && copy.textContent === action) copy.remove();
    if (credit && details?.childElementCount === 2) details.replaceWith(credit);
  }
  if (details?.parentElement) {
    const expanded = !details.querySelector(".acquisition-sites");
    details.dataset.routeId = "details/" + row.route_id;
    details.toggleAttribute("data-default-open", expanded);
    details.open = expanded !== !!restored?.includes(details.dataset.routeId);
  }
  container.replaceChildren(target, list);
}

export function mountRouteDetail(
  host: HTMLElement, row: RouteClue, buildId: string, api: ApiClient, signal: AbortSignal, restored?: string[],
): void {
  const { acquisition_id: id, member_id: member } = row;
  if (signal.aborted || !buildId || row.source_kind !== "acquisition" || row.evidence_scope !== "member"
    || !member?.trim() || !id || !/^[A-Za-z0-9._:-]{1,192}$/.test(id)) return;
  const owner = api.datasetId;
  const panel = element("details", "map-route-detail");
  const label = row.guide_source ? t("词条原文", "Entry text") : t("查看取得条件与路线", "View conditions and route");
  const summary = element("summary", undefined, row.guide_source ? label : t("条件与路线", "Conditions & route"));
  summary.ariaLabel = `${label} · ${displayEntryNames(row.name, row.name_en).primary}`;
  const body = element("div", "map-route-detail__body");
  body.ariaLive = "polite";
  panel.append(summary, body);
  host.append(panel);

  const current = () => !signal.aborted && api.datasetId === owner && panel.open && host.contains(panel);
  let pending = false;
  let rendered = false;
  const show = async () => {
    if (!current() || pending || rendered) return;
    pending = true;
    const retrying = body.contains(document.activeElement);
    if (retrying) summary.focus({ preventScroll: true });
    body.ariaBusy = "true";
    body.textContent = t("正在读取取得说明…", "Loading acquisition details…");
    try {
      const result = await readMember(api, member, buildId, signal);
      if (!current()) return;
      renderRoute(body, result, member, id, row, owner, restored);
      rendered = true;
    } catch (error) {
      if (!current()) return;
      const message = permanentError(error);
      if (message) {
        body.textContent = message;
        rendered = true;
        return;
      }
      const retry = button(t("重试", "Retry"), show);
      body.replaceChildren(t("暂时无法读取这条记录。", "This record could not be loaded."), retry);
      if (retrying && document.activeElement === summary) retry.focus({ preventScroll: true });
    } finally {
      pending = false;
      body.removeAttribute("aria-busy");
    }
  };
  panel.addEventListener("toggle", () => void show(), { signal });
  signal.addEventListener("abort", () => panel.remove(), { once: true });
}
