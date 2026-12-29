import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, WeaponDetailData } from "../api/types";
import { matchesMatrix, type WeaponMatrix } from "../api/weapon-matrix";
import { element, textLink } from "../dom";
import { localizeAffinity, t } from "../i18n";
import { entryHash } from "../router";
import { currentConfig } from "./mechanic-configuration";
import type { SkillPreviewContext } from "./skill-preview";
import { compatibleSkills } from "./skill-targets";
import { planQuery } from "./workshop-plans";
import "./skill-affinities.css";

interface Option {
  fact_id: string;
  affinity: string;
  source_revision: string;
  ashes: { id: string; skill_id: string }[] | null;
}

function selectedWeapon(detail: EntryDetailResponse) {
  const [section, duplicate] = detail.sections.filter(item => item.kind === "weapon");
  const data = section?.data as WeaponDetailData | undefined;
  const stat = data?.stats?.[0];
  const ctx = section?.context;
  if (duplicate || !section || !["available", "partial"].includes(section.availability)
    || data?.equipment_type !== "weapon" || data.detail_kind !== "weapon" || data.stats?.length !== 1
    || stat?.projection_version !== "p10-equipment-v1" || !Array.isArray(stat.source_refs)
    || !Array.isArray(data.available_affinities) || ctx?.context !== "shared" || ctx.game_version !== stat.game_version
    || ctx.affinity !== stat.affinity || ctx.upgrade_level !== stat.upgrade_level) return;
  const config = currentConfig(detail.entry.entity_id, stat);
  if (config && data.available_affinities.includes(config.affinity)) {
    return { config, available: data.available_affinities, refs: stat.source_refs };
  }
}

function verifiedAffinities(
  raw: unknown, context: SkillPreviewContext, detail: EntryDetailResponse,
  { config, available, refs }: NonNullable<ReturnType<typeof selectedWeapon>>,
) {
  const { matrix, options } = (raw ?? {}) as { matrix: WeaponMatrix; options: Option[] };
  if (!matchesMatrix(matrix, context.dataset, config.id, context.build, "1.17.1") || matrix.equipment_type !== "weapon"
    || matrix.upgrade_levels.length !== 1 || matrix.upgrade_levels[0] !== config.level
    || !Array.isArray(options) || options.length !== matrix.rows.length
    || new Set(options.map(option => option?.fact_id)).size !== options.length) return [];
  const revision = options[0]?.source_revision;
  if (!revision || !/^sha256:[a-f0-9]{64}$/.test(revision) || options.some(item => item?.source_revision !== revision)
    || !refs.some(ref => ref.source_id === "local_regulation" && (ref.kind == null || ref.kind === "fact")
      && ref.game_version === matrix.game_version && ref.revision === revision)) return [];
  const { ash_id, skill_id } = context.binding;
  return matrix.rows.flatMap(row => {
    const option = options.find(item => item?.fact_id === row.fact_id);
    if (row.applicability !== "recorded" || row.member_id !== config.id || !available.includes(row.affinity)
      || !option || option.affinity !== row.affinity) return [];
    const ashes = option.ashes;
    if (!Array.isArray(ashes) || ashes.length > 116 || !ashes.some(ash => ash?.id === ash_id && ash.skill_id === skill_id)
      || !ashes.every(ash => typeof ash?.id === "string" && /^er:gem:[1-9]\d{0,9}$/.test(ash.id)
        && typeof ash.skill_id === "string" && /^er:skill:[1-9]\d{0,9}$/.test(ash.skill_id))
      || new Set(ashes.map(ash => ash.id)).size !== ashes.length) return [];
    // The destination picker accepts the entire set of skills for this affinity or none of it.
    const skills = ashes.map(ash => ash.skill_id);
    return new Set(skills).size === skills.length && compatibleSkills(detail, skills) ? [row.affinity] : [];
  });
}

export function mountSkillAffinities(
  host: HTMLElement, context: SkillPreviewContext, equipment: EntryDetailResponse, api: ApiClient, signal: AbortSignal,
): void {
  const { binding, build, sourceId, targetId } = context;
  const ash = binding.ash_id;
  const live = () => !signal.aborted && api.datasetId === "eldenring" && equipment.build_id === build
    && equipment.entry.entity_id === targetId;
  if (!live() || !api.affinityOptions || context.dataset !== "eldenring" || context.targetType !== "weapon"
    || equipment.profile !== "local-full" || equipment.mod_item || equipment.entry.entity_type !== "weapon"
    || ("dataset_id" in equipment && equipment.dataset_id !== context.dataset) || targetId !== binding.weapon_id
    || binding.slot_role !== "compatible_candidate" || !binding.replaceable || binding.replacement_basis !== "slot"
    || !ash || (sourceId !== ash && sourceId !== binding.skill_id) || context.ashes.get(ash) === null
    || host.querySelector(".skill-affinities") || !compatibleSkills(equipment, [binding.skill_id])) return;
  const selected = selectedWeapon(equipment);
  if (!selected) return;
  const { config } = selected;
  const group = element("div", "skill-affinities");
  const label = element("small", "muted", t("正在核对质变…", "Checking affinities…"));
  label.setAttribute("role", "status");
  group.append(label);
  host.append(group);
  signal.addEventListener("abort", () => group.remove(), { once: true });
  void api.affinityOptions(targetId, config.level, signal).then(raw => {
    if (!live() || !host.contains(group)) return group.remove();
    const matches = verifiedAffinities(raw, context, equipment, selected);
    if (!matches.length) return group.remove();
    label.textContent = t("已核实的质变 · +" + config.level, "Confirmed affinities at +" + config.level);
    for (const affinity of matches) {
      const query = planQuery({ ...config, affinity, ash, coating: "" }, build);
      query.set("context", "shared");
      query.set("anchor", "section-weapon");
      group.append(textLink(entryHash(targetId) + "?" + query, localizeAffinity(affinity)));
    }
  }).catch(() => group.remove());
}
