import type { ApiClient } from "./api/client";
import type { DetailStat, EntryDetailResponse } from "./api/types";
import { attributes, matrixFields, type Attribute } from "./api/weapon-matrix";
import { comparisonBlocker } from "./compare-basis";
import { node, weaponStat } from "./compare-fields";
import type { CompareSlot } from "./compare-state";
import { comparisonSetup } from "./compare-workshop";
import { mechanicLabel, statContext } from "./entry-detail/entry-summary";
import { fieldName } from "./entry-detail/matrix-table";
import { fixedBonus, projectCoating, type EffectLink } from "./entry-detail/weapon-coating";
import { attackAttributes, singleHandAttack, type AttackEstimate } from "./entry-detail/workshop-attack";
import type { PlayerStats } from "./player-stats";
import { floorDisplayedStat } from "./stat-display";

function total(estimate: AttackEstimate) {
  return matrixFields.attack_power.reduce((sum, key) => sum + floorDisplayedStat(estimate.attack[key]), 0);
}

function coatingPreview(stat: DetailStat, estimate: AttackEstimate, item?: EffectLink) {
  const bonus = item && fixedBonus(item);
  if (!bonus || !projectCoating({ ...stat, attack_power: estimate.attack }, item)) return;
  const duration = item.coating?.seconds;
  const time = duration && Number.isFinite(duration) && duration > 0 ? "\n" + duration + " 秒" : "";
  const attack = bonus.key === "attack_power";
  return {
    label: item.name + "\n" + fieldName(bonus.field) + (attack ? "攻击" : "累积") + " +" + bonus.amount + time,
    total: attack ? total(estimate) + bonus.amount : undefined,
  };
}

function attackTable(names: [string, string], config: string, fields: Attribute[], scores: PlayerStats,
  left: AttackEstimate, right: AttackEstimate, coatings: ReturnType<typeof coatingPreview>[]) {
  const table = node("table", "compare-attack");
  table.createCaption().textContent = "单手攻击力估算";
  const header = table.createTHead().insertRow();
  for (const name of [config, ...names]) {
    const cell = node("th", undefined, name);
    cell.scope = "col";
    header.append(cell);
  }
  const body = table.createTBody();
  function add(label: string, a: string, b: string) {
    const row = body.insertRow();
    const title = node("th", undefined, label);
    title.scope = "row";
    row.append(title, node("td", undefined, a), node("td", undefined, b));
  }
  const [a, b] = coatings;
  add(a || b ? "未附魔攻击力" : "攻击力合计", String(total(left)), String(total(right)));
  if (a || b) add("油脂效果", a?.label ?? "—", b?.label ?? "—");
  if (a?.total != null || b?.total != null) {
    add("涂抹后攻击力", String(a?.total ?? "—"), String(b?.total ?? "—"));
  }
  for (const key of fields) {
    if (scores[key] === 99) continue;
    const gain = (value: AttackEstimate) => {
      const amount = value.nextPoint[key];
      return amount === undefined ? "—" : "+" + amount;
    };
    add((mechanicLabel(key) ?? key) + " +1", gain(left), gain(right));
  }
  const note = table.createTFoot().insertRow().insertCell();
  note.colSpan = 3;
  note.textContent = "每次只加 1 点，+0 表示取整后不变。"
    + (a || b ? "仅单列固定涂抹效果，不计敌方防御。" : "未计附魔和敌方防御。");
  return table;
}

export async function readComparisonAttack(
  api: ApiClient, slots: [CompareSlot, CompareSlot], details: [EntryDetailResponse, EntryDetailResponse],
  signal: AbortSignal,
) {
  const eligible = () => !signal.aborted && api.datasetId === "eldenring"
    && details.every((detail, i) => {
      const slot = slots[i]!;
      const stat = weaponStat(detail);
      return slot.dataset === "eldenring" && slot.id === detail.entry.entity_id && !detail.mod_item
        && (!("dataset_id" in detail) || detail.dataset_id === slot.dataset)
        && detail.profile === "local-full" && detail.status === "found" && detail.schema_version === "entry-detail-v1"
        && detail.entry.entity_type === "weapon" && detail.entry.detail_kind === "weapon"
        && detail.build_id?.trim() && detail.data_version?.trim()
        && stat?.context === "shared" && stat.game_version === "1.17.1" && stat.projection_version === "p10-equipment-v1";
    }) && !comparisonBlocker("weapon", slots, details);
  if (!eligible()) return;
  const [{ readWorkshopConditions }, { comparisonCasting }] = await Promise.all([
    import("./entry-detail/weapon-effects"), import("./entry-detail/workshop-casting"),
  ]);
  if (!eligible()) return;
  const [left, right] = await Promise.all([
    readWorkshopConditions(api, details[0], signal), readWorkshopConditions(api, details[1], signal),
  ]);
  if (!eligible() || !left || !right || left.stat !== weaponStat(details[0]) || right.stat !== weaponStat(details[1])) return;

  const casting = comparisonCasting(left, right);
  if (casting) return {
    fields: casting.fields,
    render(scores: PlayerStats, names: [string, string]) {
      if (eligible()) return casting.render(scores, names);
    },
  };
  const aFields = attackAttributes(left.stat, left.row.attack_scaling);
  const bFields = attackAttributes(right.stat, right.row.attack_scaling);
  if (!aFields || !bFields) return;
  const fields = attributes.filter(key => aFields.includes(key) || bFields.includes(key));
  return {
    fields,
    render(scores: PlayerStats, names: [string, string]) {
      if (!eligible()) return;
      const a = singleHandAttack(left.stat, left.row.attack_scaling, scores);
      const b = singleHandAttack(right.stat, right.row.attack_scaling, scores);
      if (!a || !b) return;
      const coatings = ([0, 1] as const).map(i => {
        const slot = slots[i];
        const { stat, row } = i ? right : left;
        if (!row.can_enchant || !comparisonSetup(slot, details[i])?.coating) return;
        const medium = row.links.find(link => link.id === slot.setup?.coating);
        return coatingPreview(stat, i ? b : a, medium);
      });
      return attackTable(names, statContext(left.stat), fields, scores, a, b, coatings);
    },
  };
}
