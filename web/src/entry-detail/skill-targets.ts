import { element } from "../dom";
import type { DetailSourceReference, EntryDetailResponse, SkillData, SkillRecord } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { entryHash, skillPairRecord } from "../router";

function regulation(refs: DetailSourceReference[], version: string) {
  const sources = Array.isArray(refs) ? refs.filter(ref => ref?.source_id === "local_regulation") : [];
  const source = sources[0];
  if (sources.length === 1 && source?.kind === "fact" && source.game_version === version
    && typeof source.revision === "string" && source.revision.trim()) return source.revision;
}

export function compatibleSkills(detail: EntryDetailResponse, ids: string[], defaultId?: string) {
  const sections = detail.sections.filter(section => section?.kind === "skill");
  const section = sections[0];
  const version = section?.context?.game_version;
  const data = section?.data as SkillData | undefined;
  const slot = data?.active_slot;
  if (sections.length !== 1 || section?.availability !== "available" || section.context?.context !== "shared"
    || typeof version !== "string" || !version.trim() || slot?.capacity !== 1 || slot.state !== "resolved"
    || slot.active_source !== "default" || slot.is_replaceable !== true || !Array.isArray(slot.compatible_candidates)
    || !Array.isArray(data?.records) || data.records.length !== 1) return;
  const revision = regulation(section.source_refs, version);
  const active = slot.active_skill;
  if (!revision || !active || !/^er:skill:\d+$/.test(active.entity_id) || ids.includes(active.entity_id)
    || (defaultId && active.entity_id !== defaultId)) return;
  for (const row of [active, slot.default_skill, data.records[0]]) {
    if (!row || row.entity_id !== active.entity_id || row.binding_kind !== "built_in" || row.is_default !== true
      || row.slot_role !== "default_active" || row.is_replaceable !== true || row.resolution_status !== "resolved"
      || regulation(row.source_refs, version) !== revision) return;
  }
  const matches: SkillRecord[] = [];
  for (const id of ids) {
    const candidates = slot.compatible_candidates.filter(item => item?.entity_id === id);
    const item = candidates[0];
    if (candidates.length !== 1 || !item || item.canonical_target !== id || item.classification !== "shared"
      || item.resolution_status !== "resolved" || item.binding_kind !== "ash_compatible"
      || item.slot_role !== "compatible_candidate" || item.is_default !== false || item.is_primary !== false
      || item.is_replaceable !== true || item.compatibility_category !== slot.compatibility_category
      || regulation(item.source_refs, version) !== revision) return;
    const names = [item.name_zh, item.name_en];
    if (names.some(name => name != null && typeof name !== "string") || !names.some(name => name?.trim())) return;
    matches.push(item);
  }
  return matches;
}

export function attachSkillTargets(root: HTMLElement, detail: EntryDetailResponse, query: URLSearchParams): void {
  const pair = skillPairRecord(query);
  const { entry } = detail;
  if (!pair || pair.build !== detail.build_id || detail.schema_version !== "entry-detail-v1"
    || detail.status !== "found" || detail.profile !== "local-full" || detail.mod_item
    || typeof detail.data_version !== "string" || !detail.data_version.trim()
    || !Array.isArray(detail.sections) || entry?.entity_type !== "weapon" || entry.detail_kind !== "weapon"
    || !/^er:weapon:\d+$/.test(entry.entity_id) || !["available", "partial"].includes(entry.availability)) return;
  const matches = compatibleSkills(detail, pair.ids);
  if (!matches) return;
  const groups = root.querySelectorAll<HTMLElement>('[data-section-kind="skill"] > .skill-candidates');
  const group = groups[0];
  if (groups.length !== 1 || group?.dataset.skillOwner !== entry.entity_id || group.querySelector(".skill-targets")) return;
  const cards = [...group.querySelectorAll<HTMLElement>(".skill-list--compact > .skill-card")];
  const panel = element("div", "skill-targets");
  const title = element("strong", undefined, t("可选战技", "Compatible skills"));
  panel.append(title);
  for (const item of matches) {
    const found = cards.filter(card => card.dataset.skillId === item.entity_id);
    const link = found[0]?.querySelector<HTMLAnchorElement>(".skill-card__heading a");
    if (found.length !== 1 || link?.getAttribute("href") !== entryHash(item.entity_id)
      || link.textContent !== displayEntryNames(item.name_zh, item.name_en).primary) return;
    const target = link.cloneNode(true) as HTMLAnchorElement;
    target.className = "detail-tag";
    panel.append(target);
  }
  const note = element("small", "muted", t("一次只能选一种", "Choose one at a time"));
  panel.append(note);
  group.prepend(panel);
}
