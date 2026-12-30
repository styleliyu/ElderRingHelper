import type { DatasetChoice, DetailSection, DetailSourceReference, DetailStat, EntryDetailResponse } from "./api/types";

export const GAME_BUILD = "exe 2.7.1.0; Steam build 25080141";

export const armorParts: ReadonlyMap<string, string> = new Map([
  ["head", "头部"], ["body", "身体"], ["arms", "手部"], ["legs", "腿部"],
]);

export const resistanceGroups = [
  ["免疫力", "Immunity", ["poison", "scarlet_rot"]],
  ["健壮度", "Robustness", ["bleed", "frost"]],
  ["理智度", "Focus", ["sleep", "madness"]],
  ["抗死度", "Vitality", ["death_blight"]],
] as const;
export const resistanceKeys = resistanceGroups.flatMap<string>(([, , keys]) => keys);

export function workshopAvailable(book?: Partial<DatasetChoice>) {
  return book?.id === "eldenring" && book.available === true && book.capabilities?.weapon_matrix === true
    && book.capabilities.entry_links === true && (book.release?.release ?? book.version) === "1.17.1";
}

export function equipmentAvailable(book?: DatasetChoice) {
  return workshopAvailable(book) && book?.capabilities?.detail === true && !book.capabilities.catalog_names_only
    && !book.mod_collection && book.scope !== "overlay" && (!book.version || book.version === "1.17.1")
    && (!book.release || (book.release.dataset === book.id && book.release.game === book.id));
}

export function equipmentSection(detail: EntryDetailResponse, kind: string) {
  if (detail?.schema_version !== "entry-detail-v1" || detail.profile !== "local-full" || detail.status !== "found"
    || typeof detail.build_id !== "string" || !detail.build_id.trim()
    || !["available", "partial"].includes(detail.entry?.availability)
    || ("dataset_id" in detail && detail.dataset_id !== "eldenring") || !Array.isArray(detail.sections)) return;
  const [section, other] = detail.sections.filter(row => row?.kind === kind);
  if (section && !other && ["available", "partial"].includes(section.availability)) return section;
}

export function regulationSource(ref: DetailSourceReference, version = "1.17.1") {
  return ref?.source_id === "local_regulation" && (ref.kind == null || ref.kind === "fact")
    && ref.game_version === version && typeof ref.revision === "string" && /^sha256:[0-9a-f]{64}$/.test(ref.revision);
}

export function matchingSources(section: DetailSection, stat: DetailStat, version = "1.17.1") {
  if (!Array.isArray(stat.source_refs) || !Array.isArray(section.source_refs)) return [];
  const valid = (ref: DetailSourceReference) => regulationSource(ref, version);
  const revisions = new Set(stat.source_refs.filter(valid).map(ref => ref.revision));
  return section.source_refs.filter(ref => valid(ref) && revisions.has(ref.revision));
}
