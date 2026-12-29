import type { DetailSection, DetailStat, EntryIdentity, EvidenceItem } from "../api/types";
import { element } from "../dom";
import { isEn, localizeAffinity, MECHANIC_LABELS_EN, MECHANIC_LABELS_ZH as MECHANIC_LABELS } from "../i18n";
import { displayGameVersion, evidenceOwner, text } from "./section-data";

export { MECHANIC_LABELS };

export const DAMAGE_TYPES = ["physical", "strike", "slash", "pierce", "magic", "fire", "lightning", "holy"] as const;

export function mechanicLabel(key: string): string | undefined {
  const normalized = key.toLowerCase();
  if (isEn()) return MECHANIC_LABELS_EN[normalized] ?? MECHANIC_LABELS[normalized];
  return MECHANIC_LABELS[normalized];
}

export function statContext(stat: DetailStat, showVersion = false): string {
  const parts: string[] = [];
  const version = showVersion ? displayGameVersion(stat.game_version) : null;
  if (version) parts.push(isEn() ? `Version ${version}` : `版本 ${version}`);
  if (stat.upgrade_level !== null && stat.upgrade_level !== undefined) parts.push(`+${stat.upgrade_level}`);
  if (stat.affinity) parts.push(localizeAffinity(stat.affinity));
  if (stat.context === "pve") parts.push("PVE");
  if (stat.context === "pvp") parts.push("PVP");
  return parts.join(" · ");
}

export function evidenceItemsFromSections(allSections?: DetailSection[]): EvidenceItem[] {
  const section = allSections?.find((candidate) => candidate.kind === "evidence");
  return Array.isArray(section?.data?.items) ? (section.data.items as EvidenceItem[]) : [];
}

export function stripLeadingTitle(body: string, titleCandidates: (string | null | undefined)[]): string {
  const trimmed = body.trim();
  const splitIndex = trimmed.indexOf("\n\n");
  if (splitIndex <= 0) return trimmed;
  const heading = trimmed.slice(0, splitIndex).trim();
  const rest = trimmed.slice(splitIndex + 2).trim();
  if (!rest) return trimmed;
  const normalizedHeading = heading.toLowerCase();
  for (const candidate of titleCandidates) {
    const clean = candidate?.trim().toLowerCase();
    if (!clean) continue;
    if (normalizedHeading === clean || normalizedHeading === `${clean} ashes`) return rest;
  }
  return trimmed;
}

export function englishDescriptionFromSections(
  allSections: DetailSection[] | undefined,
  entry: EntryIdentity,
  requireOwner = false,
): string | null {
  const candidates = evidenceItemsFromSections(allSections).filter((item) => {
    if (item.language !== "en" || !text(item.text)) return false;
    const owner = evidenceOwner(item);
    return owner === entry.entity_id || (!requireOwner && !owner);
  });
  if (!candidates.length) return null;
  const score = (item: EvidenceItem): number => {
    const official = item.source_summary?.startsWith("游戏内英文文本") ? 0 : 10;
    const kindScore = item.evidence_kind === "物品说明" || item.evidence_kind === "人物说明"
      ? 0
      : item.evidence_kind === "游戏内文本"
        ? 1
        : 2;
    return official + kindScore;
  };
  const best = [...candidates].sort((left, right) => score(left) - score(right))[0];
  if (!best?.text) return null;
  return stripLeadingTitle(best.text, [entry.name_en]);
}

export function guideExcerpt(entry: EntryIdentity, sections: DetailSection[]): HTMLParagraphElement | null {
  const english = isEn() ? englishDescriptionFromSections(sections, entry, true) : null;
  const text = english ?? entry.description?.trim();
  if (!text) return null;
  const body = element("p", "detail-description", text);
  body.lang = english ? "en" : "zh-CN";
  return body;
}
