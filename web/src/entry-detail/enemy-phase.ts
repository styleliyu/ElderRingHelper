import type { DetailSection, EnemyStat } from "../api/types";
import { ENEMY_PHASE_LABELS_EN, ENEMY_PHASE_LABELS_ZH, isEn, t } from "../i18n";

export const ENEMY_PHASES: Record<string, readonly [string, string]> = {
  // Entry headings use full ordinals where comparison captions omit 第.
  ...Object.fromEntries(Object.entries(ENEMY_PHASE_LABELS_ZH).map(([phase, zh]) =>
    [phase, [zh.replace(/^[一二]阶段/, "第$&"), ENEMY_PHASE_LABELS_EN[phase]!]] as const)),
  god_devouring_serpent: ["噬神大蛇", "God-Devouring Serpent"],
  lord_of_blasphemy: ["亵渎君王拉卡德", "Rykard, Lord of Blasphemy"],
  starscourge: ["碎星拉塔恩", "Starscourge Radahn"],
  promised_consort: ["约定之王拉塔恩", "Promised Consort Radahn"],
  consort_of_miquella: ["米凯拉的王拉塔恩", "Radahn, Consort of Miquella"],
  lord_of_blood: ["鲜血君王蒙格", "Mohg, Lord of Blood"], the_omen: ["恶兆之子蒙格", "Mohg, the Omen"],
  impaler: ["穿刺者梅瑟莫", "Messmer the Impaler"], base_serpent: ["恶之蛇梅瑟莫", "Base Serpent Messmer"],
};

export function enemyPhase(stat: EnemyStat): string | undefined {
  if (!stat.phase || !Object.hasOwn(ENEMY_PHASES, stat.phase)) return;
  const names = ENEMY_PHASES[stat.phase]!;
  return isEn() ? names[1] : names[0];
}

export function checkedEnemyEncounter(stat: EnemyStat, version: string | null | undefined) {
  const proof = stat.encounter;
  if (!proof || !version || proof.game_version !== version) return;
  const local = (sourceId: string) => stat.source_refs.some(ref => ref.source_id === sourceId
    && ref.kind !== "opinion" && ref.game_version === version);
  if (/^er:npc:[0-9]+$/.test(proof.member_id) && ["creature", "boss"].includes(proof.member_type)
    && local("local_original_game") && local("local_regulation")
    && ((proof.basis === "healthbar" && Number.isSafeInteger(proof.instance_count) && Number(proof.instance_count) > 0)
      || (proof.basis === "phase_record" && proof.member_type === "boss" && stat.phase
        && stat.variant_id === "phase:" + proof.member_id))) return proof;
}

export function checkedEnemyRow(stat: EnemyStat, section: DetailSection): EnemyStat {
  if (!stat.encounter || (section.context.context === "pve"
    && checkedEnemyEncounter(stat, section.context.game_version))) return stat;
  const clean = { ...stat };
  delete clean.encounter;
  return clean;
}

export function encounterCaption(stat: EnemyStat, peers: EnemyStat[]) {
  const proof = stat.encounter;
  if (!proof) return t("仅基础值", "Base stats only");
  const scope = proof.is_dlc ? "DLC" : proof.is_dlc === false && peers.length > 1 ? t("本体", "Base game") : "";
  const shared = (row: EnemyStat) => Number(row.encounter?.instance_count) > 1;
  const basis = peers.length > 1 && proof.basis === "healthbar" && peers.some(shared)
    ? shared(stat) ? t("共用记录", "Shared") : t("单独记录", "Single") : "";
  return [scope, basis].filter(Boolean).join(" · ");
}

// Match the resistance table's ordering without exposing parameter IDs as player-facing names.
export function enemyRecordLabels(stats: EnemyStat[], name: (row: EnemyStat) => string | undefined) {
  const sharedName = new Set(stats.map(name)).size === 1;
  const title = (row: EnemyStat) => {
    const phase = enemyPhase(row);
    const actor = name(row);
    return phase && (sharedName || !actor || row.encounter?.basis === "phase_record") ? phase : actor || phase || "";
  };
  const keys = stats.map(stat => {
    const actor = title(stat);
    const peers = stats.filter(other => title(other) === actor && !!other.encounter === !!stat.encounter);
    const phase = enemyPhase(stat);
    const extra = phase && !actor.includes(phase) && peers.some(other => other.phase !== stat.phase) ? phase : "";
    const cycle = stat.cycle != null && !stat.limitations.includes("cycle_unverified") ? t("周目 ", "Cycle ") + stat.cycle : "";
    const mode = stat.limitations.includes("multiplayer_unverified") ? ""
      : stat.multiplayer === "solo" || stat.multiplayer === "single_player" ? t("单人", "Solo")
      : stat.multiplayer === "coop" || stat.multiplayer === "co_op" ? t("合作", "Co-op") : "";
    return [actor, extra, encounterCaption(stat, peers), cycle, mode].filter(Boolean).join(" · ");
  });
  const key = (row: EnemyStat) => (row.encounter?.member_id ?? "") + "/" + row.variant_id;
  return keys.map((caption, index) => {
    const same = stats.filter((_, i) => keys[i] === caption);
    if (caption && same.length === 1) return caption;
    same.sort((a, b) => key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0);
    const n = same.indexOf(stats[index]!) + 1;
    return caption.endsWith("记录") ? caption + " " + n : [caption, t("记录 ", "Record ") + n].filter(Boolean).join(" · ");
  });
}
