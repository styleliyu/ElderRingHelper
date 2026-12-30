import type { DatasetChoice, EntryDetailResponse, EntryImage, ImageResource } from "../api/types";
import { displayEntryNames } from "../i18n";
import { resolveRoute } from "../router";
import type { MultiIconOptions } from "./multi-icon";
import type { LookupApi } from "./icon-lookup";

const SHARED = new Set(["eldenring", "convergence", "the-hollow-throne"]);
const RESOURCE = /^\/(?:datasets\/([a-z][a-z0-9-]{0,47})\/)?media\/entry-images\/(ei-[0-9a-f]{16})\/(detail|thumb)\/[0-9]{5}\.webp$/;

export function ownedIconPath(owner: string, url: string, kind: "thumb" | "detail"): boolean {
  const path = RESOURCE.exec(url);
  return !!path && path[3] === kind && (path[1] ? path[1] === owner : SHARED.has(owner));
}

function validPair(owner: string, pair: Pick<EntryImage, "detail" | "thumbnail">, version?: string): boolean {
  const detail = pair?.detail, thumb = pair?.thumbnail;
  if (typeof detail?.url !== "string" || typeof thumb?.url !== "string") return false;
  return ownedIconPath(owner, detail.url, "detail")
    && (!version || RESOURCE.exec(detail.url)?.[2] === version)
    && thumb.url === detail.url.replace("/detail/", "/thumb/")
    && [thumb.width, thumb.height, detail.width, detail.height].every(n => Number.isInteger(n) && n > 0 && n <= 4096)
    && Math.min(detail.width, detail.height) >= 16;
}

export function ownsEntry(owner: string, id: string, type: string): boolean {
  if (typeof id !== "string" || id.length > 256 || !/^er:[a-z][a-z0-9_]*:[a-zA-Z0-9:_-]+$/.test(id)
    || typeof type !== "string" || !/^[a-z][a-z0-9_]*$/.test(type)) return false;
  if (!owner.endsWith("-guide")) return !/^er:[^:]+:[a-z0-9-]+-guide-/.test(id);
  const prefix = "er:" + type + ":" + owner + "-";
  return id.startsWith(prefix) && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id.slice(prefix.length));
}

export type IconMethod = "reference" | "entity" | "rgb";

export function iconMethod(choice: DatasetChoice, source?: { owner: string; primary: boolean }): IconMethod | undefined {
  if (!choice.available) return;
  const capabilities = choice.capabilities;
  if (source) {
    const supported = capabilities?.indexed_icon_sources;
    if (Array.isArray(supported) && supported.includes(source.owner)) return "reference";
    if (source.primary && source.owner === choice.id && capabilities?.similar_icons === true) return "entity";
    // Explicitly incompatible indexes must not silently receive image data.
    if (supported !== undefined) return;
  }
  if (capabilities?.icon_search === true) return "rgb";
}

export function entryIconSource({ api, choices }: MultiIconOptions, response: EntryDetailResponse) {
  const owner = api.datasetId;
  const ids = new Set(choices.map(choice => choice.id));
  if (ids.size < 2 || ids.size > 12 || ids.size !== choices.length
    || choices.some(choice => !/^[a-z][a-z0-9-]{0,47}$/.test(choice.id))
    || !choices.some(choice => choice.id === owner && choice.available)
    || !choices.some(choice => iconMethod(choice, { owner, primary: true }))) return null;
  return verifiedSource(owner, response);
}

export function verifiedSource(owner: string, response: EntryDetailResponse) {
  const { image, entry, build_id: build } = response;
  if (response.schema_version !== "entry-detail-v1" || response.status !== "found"
    || typeof build !== "string" || !build.trim() || !entry || !ownsEntry(owner, entry.entity_id, entry.entity_type)
    || !image || !validPair(owner, image)) return null;
  return {
    owner, id: entry.entity_id, type: entry.entity_type, build, image,
    name: displayEntryNames(entry.name_zh ?? "", entry.name_en).primary,
  };
}

type EntrySource = NonNullable<ReturnType<typeof entryIconSource>>;

function match(source: EntrySource, image: EntryImage | null | undefined, path: string): ImageResource | undefined {
  if (!image || !validPair(source.owner, image) || image.detail.url !== source.image.detail.url) return;
  const version = RESOURCE.exec(image.detail.url)?.[2];
  const variants = Array.isArray(image.alternatives) ? image.alternatives : [];
  return [image, ...variants].find(pair => pair?.detail?.url === path && validPair(source.owner, pair, version))?.detail;
}

export function displayedIcon(trigger: HTMLButtonElement, options: { api: LookupApi }, source: EntrySource) {
  const displayed = () => (trigger.closest(".entry-picture")
    ?? trigger.closest(".entry-heading")?.querySelector(":scope > .entry-picture"))
    ?.querySelector<HTMLImageElement>(".entry-picture__zoom > img");
  const img = displayed();
  const path = img?.getAttribute("src") ?? "";
  const media = match(source, source.image, path);
  if (!img || !media) throw new Error();
  const primary = path === source.image.detail.url;
  const { owner, id, type, build, name } = source;
  const current = (): boolean => {
    const { route } = resolveRoute(location.hash);
    return options.api.datasetId === owner && (route.kind !== "entry" || route.entityId === id)
      && trigger.isConnected && img.isConnected && !img.hidden && !img.srcset
      && displayed() === img
      && img.getAttribute("src") === path && img.src === location.origin + path
      && (!img.currentSrc || img.currentSrc === img.src);
  };
  if (!current()) throw new Error();

  const verify = async (signal: AbortSignal): Promise<HTMLImageElement> => {
    if (!current() || signal.aborted || !options.api.entrySummaries) throw new Error();
    // The summary client rejects responses for another dataset, entity or detail build.
    const summary = (await options.api.entrySummaries([id], signal, build)).get(id);
    const confirmed = match(source, summary?.image, path);
    if (signal.aborted || !current() || summary?.entity_id !== id || summary.entity_type !== type
      || !confirmed || confirmed.width !== media.width || confirmed.height !== media.height) throw new Error();
    if (!img.complete && img.decode) await img.decode();
    if (signal.aborted || !current() || img.naturalWidth !== confirmed.width ||
      img.naturalHeight !== confirmed.height) throw new Error();
    return img;
  };
  const reference = { dataset_id: owner, build_id: build, entity_id: id, detail_url: path } as const;
  return { owner, id, type, primary, name, current, verify, reference };
}

export type DisplayedIcon = ReturnType<typeof displayedIcon>;
