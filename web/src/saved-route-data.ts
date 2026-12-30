import type { DetailSourceReference, EntryDetailResponse, ModItem } from "./api/types";
import { datasetIds } from "./dataset-selection";
import {
  acquisitionPlaceParts, collectRoutes, extractReadableConditions, formatRegionAndLocation, methodLabel, regionName, trackerClue,
} from "./entry-detail/acquisition-view";
import { questStageAnchor } from "./entry-detail/quest-text";
import { records } from "./entry-detail/section-data";
import { appendGuideSources } from "./entry-detail/source-links";
import { t } from "./i18n";
import { entryHash, selectionHref } from "./router";
import { field, heading } from "./saved-checklist";
import type { SavedDatasets } from "./saved-context";
import type { RouteApi, RouteTarget } from "./saved-routes";

type Source = Pick<DetailSourceReference, "url" | "revision"> & { locator?: string };
type Evidence = { routes: string[]; sources: string[] };
const routeLabels = new Set(["获取", "获取方式", "获取途径", "获取位置", "获取地点", "获取路线", "宝箱路线", "商人位置"]);

function validId(id: unknown): id is string {
  return typeof id === "string" && id.length <= 256 && /^[a-z][\w-]*(?::[\w@+.-]+)+$/i.test(id)
    && !id.includes("..") && !!field(id);
}

function entryLink(owner: string, owners: string[], id: string, label: string, anchor = ""): string {
  const hash = entryHash(id) + (anchor ? "?anchor=" + encodeURIComponent(anchor) : "");
  const href = selectionHref(owner, owners, hash);
  // The exported link is portable between local service ports. Discard the browser's private path and origin.
  const query = new URLSearchParams(href.slice(window.location.pathname.length, -hash.length));
  query.set("dataset", owner);
  return `[${label}](/ui/?${query}${hash})`;
}

function credits(sources: Source[]): string[] {
  // Reuse the detail page's public reference rules. No external URLs, query strings or internal source IDs.
  const host = document.createElement("div");
  appendGuideSources(host, sources);
  const labels = [...host.querySelectorAll("a")].map(link => field(
    (link.textContent ?? "").replace(/^www\./, "").replace(/ ↗$/, ""),
  ));
  return [...new Set(labels.filter(Boolean))];
}

function guide(item: ModItem): Evidence {
  const routes = new Set<string>();
  const pairs = [[item.summary_zh, item.summary_en], ...item.facts.map(fact => [fact.value_zh, fact.value_en])];
  for (const [index, record] of (item.acquisition_evidence ?? []).entries()) {
    if (record.method !== item.acquisition_types?.[index] || !record.evidence_zh || !record.evidence_en) continue;
    if (!pairs.some(([zh, en]) => zh?.includes(record.evidence_zh) && en?.includes(record.evidence_en))) continue;
    const evidence = field(t(record.evidence_zh, record.evidence_en));
    if (evidence) routes.add(methodLabel(record.method) + " · " + evidence);
  }
  if (!routes.size) {
    for (const fact of item.facts) {
      if (!routeLabels.has(fact.label_zh)) continue;
      const value = field(t(fact.value_zh, fact.value_en));
      if (value) routes.add(value);
    }
  }
  return { routes: [...routes], sources: credits(item.sources) };
}

function text(value: unknown): string {
  return typeof value === "string" && !/^(?:unknown|unmapped|未核验|er:.*)$/i.test(value.trim()) ? field(value) : "";
}

function evidence(detail: EntryDetailResponse, owner: string, owners: string[]): Evidence {
  if (detail.mod_item) return guide(detail.mod_item);
  const routes = new Set<string>();
  const sources: Source[] = [];
  for (const section of detail.sections) {
    if (section.kind !== "acquisition" || !["available", "partial"].includes(section.availability)) continue;
    sources.push(...section.source_refs);
    for (const { item: record, refs, pendingMenu } of collectRoutes(records(section.data?.records), owner)) {
      if (pendingMenu) continue;
      const clue = trackerClue(record);
      const location = clue ? text(clue)
        : formatRegionAndLocation(text(regionName(record)), text(acquisitionPlaceParts(record).place));
      const stage = record.earliest_stage;
      const step = validId(stage) && /^er:quest:[^:]+:stage:s(\d+)$/.exec(stage)?.[1];
      const label = step ? t(`查看支线第 ${step} 步`, `View quest step ${step}`) : t("关联词条", "Related entry");
      const actor = validId(record.source_entity_id)
        ? entryLink(owner, owners, record.source_entity_id, label, step ? questStageAnchor(stage) : "") : "";
      const method = clue ? t("支线获取线索", "Quest clues") : methodLabel(String(record.acquisition_type), record);
      const conditions = [record.prerequisites, record.requirements].flatMap(extractReadableConditions);
      routes.add([method, location, text(stage), actor, ...conditions.map(item => text(item.text))].filter(Boolean).join(" · "));
      sources.push(...refs);
    }
  }
  return { routes: [...routes], sources: credits(sources) };
}

async function read(
  target: RouteTarget, owners: string[], choices: NonNullable<SavedDatasets>, api: RouteApi, signal: AbortSignal,
): Promise<Evidence | undefined> {
  const { owner, id } = target;
  const choice = choices.find(item => item.id === owner);
  if (!target.available || !choice || choice.available === false || choice.capabilities?.detail === false
    || datasetIds([owner])[0] !== owner || !validId(id) || (choice.release && choice.release.dataset !== owner)) return;
  const client = api.forDataset ? api.forDataset(owner) : api;
  if (!client?.entryDetail || client.datasetId !== owner) return;
  const detail = await client.entryDetail<EntryDetailResponse>(id, new URLSearchParams(), signal);
  if (signal.aborted || client.datasetId !== owner || detail.schema_version !== "entry-detail-v1"
      || detail.status !== "found" || detail.entry?.entity_id !== id || detail.profile !== "local-full"
      || ("dataset_id" in detail && detail.dataset_id !== owner)) return;
  return evidence(detail, owner, owners);
}

export async function routeDocument(
  targets: readonly RouteTarget[], choices: NonNullable<SavedDatasets>, api: RouteApi, signal: AbortSignal,
  report: (count: number) => void,
) {
  const owners = datasetIds(targets.map(item => item.owner));
  const results: (Evidence | undefined)[] = [];
  let cursor = 0, finished = 0;
  async function next() {
    while (!signal.aborted && cursor < targets.length) {
      const index = cursor++;
      try { results[index] = await read(targets[index]!, owners, choices, api, signal); }
      catch { results[index] = undefined; }
      if (!signal.aborted) report(++finished);
    }
  }
  await Promise.all([next(), next()]);
  signal.throwIfAborted();

  const groups = new Map<string, string[]>();
  let verified = 0, unavailable = 0;
  for (const [index, target] of targets.entries()) {
    const { owner, id, title, completed } = target;
    const data = results[index];
    let lines = groups.get(owner);
    if (!lines) {
      lines = [heading(owner, choices), ""];
      groups.set(owner, lines);
    }
    const name = field(title) || t("未命名词条", "Unnamed entry");
    const identity = validId(id) ? "`" + id + "`" : "";
    const link = data ? entryLink(owner, owners, id, t("查看词条", "Open original entry")) : "";
    lines.push((completed ? "- [x] " : "- [ ] ") + [name, identity, link].filter(Boolean).join(" · "));
    if (!data) {
      unavailable++;
      lines.push("  - " + t("词条暂不可用，无法确认路线。", "Original entry unavailable. Route not verified."));
      continue;
    }
    if (data.routes.length) {
      verified++;
      for (const line of data.routes) lines.push("  - " + line);
    } else lines.push("  - " + t("暂未确认获取方式。", "Acquisition not confirmed."));
    const source = data.sources.join(" / ") || t("本地词条，暂无公开出处", "Local entry, no public citation listed");
    lines.push("  - " + t("来源 · ", "Source · ") + source);
  }
  const title = "# " + t("收藏获取路线", "Saved acquisition routes");
  const help = t("请在本机资料站中打开词条链接。", "Open links beginning with /ui/ on your local catalog site.");
  const text = [title, help, ...[...groups.values()].map(lines => lines.join("\n"))].join("\n\n") + "\n";
  return { text, verified, unavailable };
}
