import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { matchesSettings } from "../compare-basis";
import { sectionByKind, weaponData, weaponStat } from "../compare-fields";
import { isNameOnlyCatalog } from "../dataset-selection";
import { readingIntent } from "../entry-reading";
import { displayEntryNames } from "../i18n";
import { selectionHref } from "../router";
import { internalGuideText } from "./source-links";
import { detailHash, parseDetailState, serializeDetailState, toDetailRequestQuery, validateDetailState } from "./state";
import type { ReadingResume } from "./world-reading";

interface Side {
  dataset: string;
  id: string;
  edition: string;
  build: string;
  version: string;
  query: string;
  stat: string;
}

export type ReadingPair = [Side, Side];

function edition(choice: DatasetChoice) {
  const { release, capabilities: caps } = choice;
  if (!choice.available || caps?.detail === false || caps?.catalog === false || isNameOnlyCatalog(choice)
    || (release && (release.dataset !== choice.id || release.game !== "eldenring" || !release.release?.trim()))) return;
  return JSON.stringify([release?.release, choice.version, choice.scope, !!choice.mod_collection,
    !!caps?.entry_links, !!caps?.guide_mentions]);
}

function validSide(side: Side) {
  if (!side || typeof side.dataset !== "string" || !/^[a-z][a-z0-9-]{0,47}$/.test(side.dataset)
    || typeof side.id !== "string" || !/^er:[a-z0-9_]+:[a-zA-Z0-9._:-]+$/.test(side.id) || side.id.length > 256
    || typeof side.build !== "string" || !side.build.trim() || typeof side.edition !== "string"
    || typeof side.version !== "string" || typeof side.stat !== "string" || typeof side.query !== "string") return false;
  const state = parseDetailState(new URLSearchParams(side.query));
  return !validateDetailState(state) && serializeDetailState(state).toString() === side.query;
}

export function sameEdition(side: Side, choice: DatasetChoice, detail?: EntryDetailResponse) {
  return side.dataset === choice.id && side.edition === edition(choice) && (!detail || (
    detail.schema_version === "entry-detail-v1" && detail.status === "found" && detail.profile === "local-full"
    && (!("dataset_id" in detail) || detail.dataset_id === choice.id) && detail.entry.entity_id === side.id
    && ["available", "partial"].includes(detail.entry.availability) && detail.build_id === side.build
    && (detail.data_version ?? "") === side.version
  ));
}

export function readingSide(choice: DatasetChoice, detail: EntryDetailResponse, query: URLSearchParams): Side | undefined {
  const revision = edition(choice);
  if (!revision) return;
  const state = parseDetailState(query);
  const weapon = sectionByKind(detail, "weapon");
  const stat = weaponStat(detail);
  if (stat) {
    if (!weapon || !["available", "partial"].includes(weapon.availability)
      || !matchesSettings({ dataset: choice.id, id: detail.entry.entity_id, context: state.context || undefined,
        affinity: state.affinity || undefined, upgrade: state.upgradeLevel ?? undefined }, stat)) return;
    // Freeze the actual defaults independently for each library, including a real +0.
    state.context ||= stat.context ?? "";
    state.affinity ||= stat.affinity ?? "";
    state.upgradeLevel ??= stat.upgrade_level ?? null;
  } else if (state.affinity || state.upgradeLevel !== null || weaponData(detail)?.stats.length) return;
  const side = {
    dataset: choice.id, id: detail.entry.entity_id, edition: revision, build: detail.build_id,
    version: detail.data_version ?? "", query: serializeDetailState(state).toString(),
    stat: JSON.stringify([detail.entry.entity_type, stat?.game_version, stat?.projection_version,
      stat?.context, stat?.affinity, stat?.upgrade_level]),
  };
  if (validSide(side) && sameEdition(side, choice, detail)) return side;
}

// New saves share one record. Only look up v1 bookmarks under their original entry.
const STORAGE_KEY = "elden-rag:reading-pairs:v2";
const ORIGINAL_PREFIX = "elden-rag:reading-pairs:v1:";
const originalKey = (dataset: string, id: string) => ORIGINAL_PREFIX + JSON.stringify([dataset, id]);

function validPair(pair: unknown): pair is ReadingPair {
  return Array.isArray(pair) && pair.length === 2 && pair.every(validSide) && pair[0].dataset !== pair[1].dataset;
}

function records(key: string): unknown[] | undefined {
  const raw = window.localStorage.getItem(key);
  if (raw === null) return [];
  try {
    const value: unknown = JSON.parse(raw);
    return Array.isArray(value) ? value : undefined;
  } catch { return; }
}

export function readingPairs(dataset: string, id: string): ReadingPair[] {
  const matches = (side: Side) => side.dataset === dataset && side.id === id;
  try {
    const pairs: ReadingPair[] = [];
    const add = (pair: ReadingPair) => {
      if (!pairs.some(item => samePair(item, pair))) pairs.push(pair);
    };
    for (const pair of records(STORAGE_KEY) ?? []) {
      if (!validPair(pair)) continue;
      if (matches(pair[0])) add(pair);
      else if (matches(pair[1])) add([pair[1], pair[0]]);
    }
    for (const pair of records(originalKey(dataset, id)) ?? []) {
      if (validPair(pair) && matches(pair[0])) add(pair);
    }
    return pairs;
  } catch { return []; }
}

export function selectedReadingPairs(ids: string[]): ReadingPair[] {
  const selected = new Set(ids);
  if (selected.size < 2) return [];
  const pairs: ReadingPair[] = [];
  const collect = (key: string) => {
    for (const pair of records(key) ?? []) {
      if (!validPair(pair) || !pair.every(side => selected.has(side.dataset))) continue;
      if (key !== STORAGE_KEY && key !== originalKey(pair[0].dataset, pair[0].id)) continue;
      if (!pairs.some(item => samePair(item, pair))) pairs.push(pair);
    }
  };
  try {
    collect(STORAGE_KEY);
    const prefixes = ids.map(id => ORIGINAL_PREFIX + "[" + JSON.stringify(id) + ",");
    for (let i = 0; i < window.localStorage.length; ++i) {
      const key = window.localStorage.key(i);
      if (key && prefixes.some(prefix => key.startsWith(prefix))) collect(key);
    }
  } catch { return []; }
  return pairs;
}

export function sameSide(saved: Side, actual: Side | undefined) {
  return !!actual && saved.dataset === actual.dataset && saved.id === actual.id && saved.edition === actual.edition
    && saved.build === actual.build && saved.version === actual.version && saved.query === actual.query && saved.stat === actual.stat;
}

export function samePair([a, b]: ReadingPair, [c, d]: ReadingPair) {
  return (sameSide(a, c) && sameSide(b, d)) || (sameSide(a, d) && sameSide(b, c));
}

export function saved(pair: ReadingPair) {
  return readingPairs(pair[0].dataset, pair[0].id).some(item => samePair(item, pair));
}

export function readingPairTitle(detail: EntryDetailResponse) {
  const { name_zh, name_en } = detail.entry;
  if (!name_zh?.trim() && !name_en?.trim()) return;
  const title = displayEntryNames(name_zh, name_en).primary;
  if (title && !internalGuideText(title)) return title;
}

export async function bounded<T>(request: AbortController, pending: Promise<T>) {
  const timer = window.setTimeout(() => request.abort(), 10000);
  try {
    return await new Promise<T>((resolve, reject) => {
      request.signal.addEventListener("abort", () => reject(request.signal.reason), { once: true });
      pending.then(resolve, reject);
    });
  } finally { clearTimeout(timer); }
}

export async function fetchDetail(
  api: ApiClient, dataset: string, id: string, signal: AbortSignal, build?: string, query = new URLSearchParams(),
) {
  if (api.datasetId !== dataset) throw new Error("Library changed");
  const detail = await api.entryDetail<EntryDetailResponse>(id, query, signal);
  if (api.datasetId !== dataset || detail?.schema_version !== "entry-detail-v1" || detail.status !== "found"
      || detail.entry?.entity_id !== id || !Array.isArray(detail.sections) || !detail.links || !detail.build_id?.trim()
      || ("dataset_id" in detail && detail.dataset_id !== dataset)
      || (build && detail.build_id !== build)) throw new Error("Entry changed");
  return detail;
}

type ReadingState = { detail: EntryDetailResponse; query: URLSearchParams };

export async function checkedDetails(
  api: ApiClient, pair: ReadingPair, current: DatasetChoice, other: DatasetChoice, signal: AbortSignal,
  state?: ReadingState,
) {
  if (signal.aborted || !validPair(pair) || !sameEdition(pair[0], current, state?.detail) || !sameEdition(pair[1], other)) {
    throw new Error("Pair unavailable");
  }
  const load = (client: ApiClient, side: Side) => fetchDetail(client, side.dataset, side.id, signal,
    side.build, toDetailRequestQuery(parseDetailState(new URLSearchParams(side.query))));
  const [left, right] = await Promise.all([
    state && sameSide(pair[0], readingSide(current, state.detail, state.query))
      ? state.detail : load(state ? api : api.forDataset(current.id), pair[0]),
    load(api.forDataset(other.id), pair[1]),
  ]);
  if (signal.aborted || !sameSide(pair[0], readingSide(current, left, new URLSearchParams(pair[0].query)))
    || !sameSide(pair[1], readingSide(other, right, new URLSearchParams(pair[1].query)))
    || !readingPairTitle(left) || !readingPairTitle(right)) {
    throw new Error("Saved settings changed");
  }
  return [left, right] as const;
}

export async function loadReadingPair(
  api: ApiClient, pair: ReadingPair, current: DatasetChoice, other: DatasetChoice, signal: AbortSignal,
  state?: ReadingState,
) {
  if (!saved(pair)) throw new Error("Pair unavailable");
  return checkedDetails(api, pair, current, other, signal, state);
}

export function saveReadingPair(pair: ReadingPair, remove = false): boolean {
  try {
    if (!validPair(pair)) return false;
    const keys = remove ? pair.map(side => originalKey(side.dataset, side.id)) : [];
    keys.push(STORAGE_KEY);
    for (const key of keys) {
      const previous = records(key);
      if (!previous) {
        if (!remove) return false;
        continue;
      }
      const pairs = previous.filter(item => !validPair(item) || !samePair(item, pair));
      if (remove && pairs.length === previous.length) continue;
      if (!remove) pairs.unshift(pair);
      if (pairs.length) window.localStorage.setItem(key, JSON.stringify(pairs));
      else window.localStorage.removeItem(key);
    }
    return true;
  } catch { return false; }
}

// Only a click in this tab can reopen a pair. The link itself describes one normal entry.
export type PreviewCheck = (choice: DatasetChoice, detail: EntryDetailResponse) => boolean;
const fromHome = new WeakMap<ApiClient, { pair: ReadingPair; href: string; intent: AbortController; check?: PreviewCheck }>();
const previews = new WeakMap<ReadingPair, PreviewCheck>();

export function requestHomeReadingPair(api: ApiClient, pair: ReadingPair, href: string, check?: PreviewCheck) {
  fromHome.get(api)?.intent.abort();
  if (!validPair(pair)) return;
  discardReadingReturn(api);
  const intent = readingIntent();
  const cancel = () => intent.abort();
  const timer = window.setTimeout(cancel, 30000);
  fromHome.set(api, { pair, href, intent, check });
  for (const type of ["popstate", "hashchange", "pagehide"]) {
    window.addEventListener(type, cancel, { signal: intent.signal });
  }
  intent.signal.addEventListener("abort", () => {
    clearTimeout(timer);
    fromHome.delete(api);
  }, { once: true });
}

export function takeHomeReadingPair(api: ApiClient) {
  const request = fromHome.get(api);
  if (!request) return;
  request.intent.abort();
  if (request.href !== location.href) return;
  if (request.check) previews.set(request.pair, request.check);
  else if (!saved(request.pair)) return;
  return request.pair;
}

export function takeReadingPreview(pair: ReadingPair) {
  const check = previews.get(pair);
  if (!check) return;
  previews.delete(pair);
  const read = async (api: ApiClient, current: DatasetChoice, other: DatasetChoice, signal: AbortSignal, state: ReadingState) => {
    if (api.datasetId !== current.id || !check(current, state.detail)) throw new Error("Source changed");
    const details = await checkedDetails(api, pair, current, other, signal, state);
    if (api.datasetId !== current.id || !check(current, details[0]) || !check(other, details[1])) {
      throw new Error("Reading conditions changed");
    }
    return details;
  };
  return Object.assign(read, { check });
}

// Only a registered table heading can initiate a round trip. Neither URL nor history.state carries the pair.
type Departure = (navigation: number) => void;
const departures = new WeakMap<HTMLAnchorElement, () => Departure | undefined>();
interface Trip {
  source: string;
  origin: number | undefined;
  sheet?: string;
  destination: string;
  navigation: number;
  resume: ReadingResume;
  lifetime: AbortController;
  returning?: AbortController;
  claimed?: boolean;
}
const trips = new WeakMap<ApiClient, Trip>();

export function discardReadingReturn(api: ApiClient) {
  const trip = trips.get(api);
  if (!trip) return;
  trips.delete(api);
  trip.lifetime.abort();
  trip.returning?.abort();
}

// A reduced-motion traversal can draw the article synchronously in the router's popstate listener.
export function prepareReadingReturn(api: ApiClient) {
  const trip = trips.get(api);
  if (!trip) return;
  const state = history.state;
  if (state?.p10Navigation === trip.navigation && location.href === trip.destination) {
    const pending = trip.returning;
    trip.returning = undefined;
    trip.claimed = false;
    pending?.abort();
    return;
  }
  const lookup = state?.lookupFor;
  if (trip.claimed || trip.returning || state?.p10Navigation !== trip.origin || location.href !== trip.source
    || (trip.sheet ? lookup?.id !== trip.sheet || lookup.href !== trip.source : lookup)
    || state?.previewFor) return discardReadingReturn(api);
  const request = trip.returning = readingIntent();
  const cancel = () => {
    if (trips.get(api) !== trip || trip.returning !== request) return;
    // A cancelled verification leaves no sheet to dismiss. Remove only its own history step.
    if (trip.sheet && location.href === trip.source && history.state?.lookupFor?.id === trip.sheet
      && !document.querySelector("dialog[open]")) history.back();
    discardReadingReturn(api);
  };
  const timer = window.setTimeout(cancel, 30000);
  request.signal.addEventListener("abort", () => { clearTimeout(timer); cancel(); }, { once: true });
}

export function readingReturnHref(api: ApiClient) {
  const trip = trips.get(api);
  if (!trip || trip.returning) return;
  if (trip.navigation !== history.state?.p10Navigation || trip.destination !== location.href) {
    discardReadingReturn(api);
    return;
  }
  const { pair, selected, sourceQuery } = trip.resume;
  return selectionHref(pair[0].dataset, selected, detailHash(pair[0].id, parseDetailState(new URLSearchParams(sourceQuery))));
}

export function readingDeparture(link: HTMLAnchorElement) {
  return departures.get(link)?.();
}

export function registerReadingLink(api: ApiClient, link: HTMLAnchorElement, capture: () => ReadingResume | undefined) {
  const source = location.href;
  const origin = history.state?.p10Navigation;
  const destination = link.href;
  departures.set(link, () => {
    const dialog = link.closest("dialog.same-name-lookup[open]");
    const marker = history.state?.lookupFor;
    if (!link.isConnected || link.href !== destination || !dialog
      || (marker && (marker.id !== dialog.id || marker.href !== source))
      || location.href !== source || history.state?.p10Navigation !== origin) return;
    const resume = capture();
    if (!resume || !validPair(resume.pair)) return;
    return navigation => {
      if (location.href !== destination || history.state?.p10Navigation !== navigation || navigation === origin) return;
      discardReadingReturn(api);
      const lifetime = new AbortController();
      const trip: Trip = { source, origin, sheet: marker?.id, destination, navigation, resume, lifetime };
      trips.set(api, trip);
      window.addEventListener("pagehide", () => discardReadingReturn(api), { signal: lifetime.signal });
    };
  });
}

export function takeReadingReturn(api: ApiClient) {
  const trip = trips.get(api);
  if (!trip?.returning || trip.claimed || trip.returning.signal.aborted || trip.source !== location.href
    || trip.origin !== history.state?.p10Navigation) return;
  trip.claimed = true;
  const request = trip.returning;
  return { resume: trip.resume, request, sheet: trip.sheet, finish: (restored: boolean) => {
    if (trips.get(api) !== trip || trip.returning !== request) return;
    if (restored) trip.returning = undefined;
    request.abort();
  } };
}
