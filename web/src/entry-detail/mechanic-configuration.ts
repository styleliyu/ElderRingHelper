import type { DetailStat } from "../api/types";
import { AFFINITY_LABELS_ZH, localizeAffinity } from "../i18n";
import { detailHash } from "./state";

const weaponId = /^er:weapon:[0-9]{1,10}$/;

export interface Config {
  id: string;
  affinity: string;
  level: number;
}

export function currentConfig(id: string, stat?: DetailStat): Config | undefined {
  if (!weaponId.test(id) || stat?.game_version !== "1.17.1" || stat.context !== "shared"
    || !stat.affinity || !Object.hasOwn(AFFINITY_LABELS_ZH, stat.affinity)
    || stat.upgrade_level == null || !Number.isSafeInteger(stat.upgrade_level)
    || stat.upgrade_level < 0 || stat.upgrade_level > 25
    || !stat.source_refs?.some(ref => ref.source_id === "local_regulation" && (ref.kind == null || ref.kind === "fact")
      && ref.game_version === "1.17.1" && /^sha256:[a-f0-9]{64}$/.test(ref.revision ?? ""))) return;
  return { id, affinity: stat.affinity, level: stat.upgrade_level };
}

export function fromArticle(query?: URLSearchParams, field = "from_weapon"): Config | undefined {
  const id = query?.get(field);
  const affinity = query?.get("from_affinity");
  const level = query?.get("from_upgrade");
  if (id && weaponId.test(id) && affinity && Object.hasOwn(AFFINITY_LABELS_ZH, affinity)
    && level && /^(?:[0-9]|1[0-9]|2[0-5])$/.test(level)) return { id, affinity, level: Number(level) };
}

export function configLabel(config: Config) {
  return `${localizeAffinity(config.affinity)} +${config.level}`;
}

export function weaponHref(config: Config) {
  return detailHash(config.id, { gameVersion: "", context: "shared", affinity: config.affinity, upgradeLevel: config.level })
    + "&anchor=section-weapon";
}
