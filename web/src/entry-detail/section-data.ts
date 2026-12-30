import type { DetailSection, EvidenceItem } from "../api/types";
import { isEn } from "../i18n";

export function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

export function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.map(record).filter((item): item is Record<string, unknown> => item !== null) : [];
}

export function text(value: unknown): string | null {
  if (typeof value === "string" && value.trim()) return value.trim();
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return null;
}

export function containsHan(value: string | null): boolean {
  return value !== null && /[\u3400-\u9fff]/u.test(value);
}

export function resolveModDatasetFromSection(section: DetailSection, datasetId?: string): string | null {
  if (datasetId && datasetId !== "eldenring") return datasetId;
  for (const source of section.source_refs ?? []) {
    const id = String(source.source_id ?? "");
    if (id.startsWith("convergence:")) return "convergence";
    if (id.startsWith("tht:") || id.startsWith("the-hollow-throne:")) return "the-hollow-throne";
  }
  return null;
}

export function displayGameVersion(value: string | null | undefined): string | null {
  const convergence = /^convergence-(\d{1,3}(?:\.\d+)+)(?:\/regulation-[0-9]+)?$/.exec(value ?? "");
  if (convergence) return isEn() ? `Convergence ${convergence[1]}` : `法魂 ${convergence[1]}`;
  const tht = /^tht-(\d{1,3}(?:\.\d+)+)(?:-[0-9.]+)?(?:\/regulation-[0-9]+)?$/.exec(value ?? "");
  if (tht) return isEn() ? `The Hollow Throne ${tht[1]}` : `重回巅峰 ${tht[1]}`;
  return /^\d{1,3}(?:\.\d+)+$/.test(value ?? "") ? value! : null;
}

export function evidenceOwner(item: EvidenceItem): string | null {
  // Absence in an old response may use explicit roles; a new explicit null
  // means the server could not establish ownership.
  if (item.owner_entity_id !== undefined) return item.owner_entity_id;
  return item.related_entities?.find((entity) => ["当前词条", "证据所属词条"].includes(entity.role))?.entity_id ?? null;
}
