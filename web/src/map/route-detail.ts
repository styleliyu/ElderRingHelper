import type { ApiClient } from "../api/client";
import type { RouteClue } from "../api/map-routes";
import type { DetailSection, EntryDetailResponse } from "../api/types";
import { renderPublicAcquisitionSection } from "../entry-detail/acquisition-view";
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

function renderRoute(container: HTMLElement, result: Result, member: string, id: string, method: string, dataset: string) {
  if (result === "stale") {
    container.textContent = t("地图与词条的版本不一致，请刷新地图。", "The map and entry versions differ. Refresh the map.");
    return;
  }
  const unavailable = t("词条中暂未找到唯一对应的取得记录。", "No unique acquisition record is available for this clue.");
  if (result === "unavailable") {
    container.textContent = unavailable;
    return;
  }
  const record = result.records.get(id);
  if (!record || record.method !== method) {
    container.textContent = unavailable;
    return;
  }
  const rendered = renderPublicAcquisitionSection(record.section, dataset);
  const list = rendered.querySelector(".acquisition-list");
  if (!list) {
    container.textContent = t("这条线索暂无可展示的取得说明。", "No acquisition instructions are available for this clue.");
    return;
  }
  const target = document.createElement("p");
  target.className = "map-route-detail__item";
  const link = document.createElement("a");
  link.className = "text-link";
  link.href = entryHash(member);
  link.textContent = result.name || t("查看词条", "View entry");
  target.append(t("对应物品", "Item"), link);
  if (result.hint) target.append(result.hint);
  const references = list.querySelector<HTMLDetailsElement>(".acquisition-references");
  if (references) references.open = true;
  container.replaceChildren(target, list);
}

export function mountRouteDetail(
  host: HTMLElement, row: RouteClue, buildId: string, api: ApiClient, signal: AbortSignal,
): void {
  const { acquisition_id: id, member_id: member, method } = row;
  if (signal.aborted || !buildId || row.source_kind !== "acquisition" || row.evidence_scope !== "member"
    || !member?.trim() || !id || !/^[A-Za-z0-9._:-]{1,192}$/.test(id)) return;
  const owner = api.datasetId;
  const panel = document.createElement("details");
  panel.className = "map-route-detail";
  const summary = document.createElement("summary");
  summary.textContent = row.guide_source ? t("展开词条原文", "Show entry text") : t("查看取得条件与路线", "View conditions and route");
  summary.setAttribute("aria-label", `${summary.textContent} · ${displayEntryNames(row.name, row.name_en).primary}`);
  const body = document.createElement("div");
  body.className = "map-route-detail__body";
  body.setAttribute("aria-live", "polite");
  panel.append(summary, body);
  host.append(panel);

  const current = () => !signal.aborted && api.datasetId === owner && panel.open && host.contains(panel);
  let pending = false;
  let rendered = false;
  const show = async () => {
    if (!current() || pending || rendered) return;
    pending = true;
    body.setAttribute("aria-busy", "true");
    body.textContent = t("正在读取取得说明…", "Loading acquisition details…");
    try {
      const result = await readMember(api, member, buildId, signal);
      if (!current()) return;
      renderRoute(body, result, member, id, method, owner);
      rendered = true;
    } catch {
      if (!current()) return;
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "button button--quiet";
      retry.textContent = t("重试", "Retry");
      retry.onclick = () => void show();
      body.replaceChildren(t("暂时无法读取这条记录。", "This record could not be loaded."), retry);
    } finally {
      pending = false;
      body.removeAttribute("aria-busy");
    }
  };
  panel.addEventListener("toggle", () => void show(), { signal });
  signal.addEventListener("abort", () => panel.remove(), { once: true });
}
