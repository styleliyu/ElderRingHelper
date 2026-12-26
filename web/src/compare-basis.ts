import type { DetailStat, EntryDetailResponse, ModItem, ModItemFact } from "./api/types";
import {
  canonicalAffinity, enemyStats, entryType, firstStat, matchedContext, sectionByKind, type CompareGroup,
} from "./compare-fields";
import { isGuideDetail } from "./compare-requirements";
import type { CompareSlot } from "./compare-state";
import { t } from "./i18n";

function sourceVersion(item?: ModItem & { source_version?: ModItemFact }): string {
  const source = item?.source_version ?? item?.facts.find(f => ["版本", "适用版本", "资料版本"].includes(f.label_zh));
  return source ? [source.value_zh.trim(), source.value_en.trim()].join("\n") : "";
}

function basicSettings(slot: CompareSlot, stat?: DetailStat): boolean {
  return (stat?.upgrade_level == null || stat.upgrade_level === 0) && (slot.upgrade === undefined || slot.upgrade === 0)
    && canonicalAffinity(stat?.affinity) === "standard" && canonicalAffinity(slot.affinity) === "standard"
    && (!stat?.context || stat.context === "shared" || stat.context === "pve") && slot.context !== "pvp";
}

function matchesSettings(slot: CompareSlot, stat: DetailStat): boolean {
  if (stat.context && stat.context !== "shared" && stat.context !== (slot.context ?? "pve")) return false;
  if (slot.upgrade !== undefined && slot.upgrade !== stat.upgrade_level) return false;
  return !slot.affinity || Boolean(stat.affinity && canonicalAffinity(stat.affinity) === canonicalAffinity(slot.affinity));
}

interface ComparisonIssue {
  message: string;
  reset?: boolean;
}

export function comparisonBlocker(
  group: CompareGroup, slots: [CompareSlot, CompareSlot], details: [EntryDetailResponse, EntryDetailResponse],
): ComparisonIssue | undefined {
  const [left, right] = details;
  const [a, b] = slots;
  if (entryType(left) !== entryType(right)) {
    return { message: t("具体类型不同，仅并排展示。", "These entry types differ. Values are shown side by side only.") };
  }
  const kind = group === "talisman" ? "equipment" : group;
  const leftGuide = isGuideDetail(left, a);
  const rightGuide = isGuideDetail(right, b);
  const l = leftGuide ? undefined : firstStat(left, kind);
  const r = rightGuide ? undefined : firstStat(right, kind);
  if (a.dataset === b.dataset && (
    left.build_id !== right.build_id || (left.data_version ?? null) !== (right.data_version ?? null)
    || (l && r && (l.game_version ?? null) !== (r.game_version ?? null))
    || sourceVersion(left.mod_item) !== sourceVersion(right.mod_item)
  )) {
    return { message: t("同库版本未对齐，已隐藏差值。请核对两侧的资料版本。",
      "These entries use different versions of the same dataset. Check the sources before comparing.") };
  }

  const incompatible = { message: t("两侧的档位或适用条件不同，已隐藏差值。",
    "Settings or conditions differ. Differences are hidden.") };
  if (group === "enemy") {
    const ls = enemyStats(left)[a.phase ?? 0];
    const rs = enemyStats(right)[b.phase ?? 0];
    if (ls && rs && (ls.value_scope !== rs.value_scope || ls.cycle !== rs.cycle || ls.multiplayer !== rs.multiplayer)) {
      return incompatible;
    }
    return;
  }

  if (leftGuide !== rightGuide) {
    const native = leftGuide ? b : a;
    if (!basicSettings(native, leftGuide ? r : l)) {
      return {
        message: t("图鉴只记录基础数值，需按普通、未强化的 PvE 档位对照。",
          "Guide entries list base values. Compare with unupgraded, standard PvE settings."),
        reset: !basicSettings(native),
      };
    }
  }
  for (const side of [0, 1] as const) {
    const stat = side ? r : l;
    if (!stat) continue;
    const availability = sectionByKind(details[side], kind)?.availability;
    if (availability && !["available", "partial"].includes(availability)) return incompatible;
    if (!matchesSettings(slots[side], stat)) return incompatible;
  }
  if ((a.context ?? "pve") !== (b.context ?? "pve")) return incompatible;
  if (l && r && ((l.upgrade_level ?? null) !== (r.upgrade_level ?? null)
      || !matchedContext(l, r, a.context ?? "pve"))) return incompatible;
}

export function profileAmount(
  response: EntryDetailResponse, slot: CompareSlot, group: CompareGroup, key: "weight" | "fp_cost",
): number | undefined {
  const guide = isGuideDetail(response, slot);
  const kind = group === "talisman" ? "equipment" : group;
  const stat = guide ? undefined : firstStat(response, kind);
  const value = guide ? response.mod_item && response.mod_stats?.[key] : stat?.[key];
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || (guide && value === 0)
      || (key === "fp_cost" && !Number.isSafeInteger(value))) return;
  if (guide) {
    // A qualifier such as an additional FP cost remains in the original facts.
    const labels = key === "fp_cost" ? ["消耗 FP", "消耗专注值"] : ["重量", "单件重量"];
    const facts = response.mod_item!.facts.filter(f => labels.includes(f.label_zh.trim()));
    if (facts.some(f => [f.value_zh, f.value_en].some(raw => !/^\d+(?:\.\d+)?$/.test(raw.trim())
      || Number(raw) !== value))) return;
  } else {
    const section = sectionByKind(response, kind);
    if (section?.availability && !["available", "partial"].includes(section.availability)) return;
    const rows = section?.data?.stats;
    if (!Array.isArray(rows) || !rows.every((row: DetailStat) => row?.[key] === value
      && !row.not_applicable_fields?.includes(key))) return;
  }
  return value;
}
