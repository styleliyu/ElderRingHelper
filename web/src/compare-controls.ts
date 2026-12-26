import type { EntryDetailResponse } from "./api/types";
import { affinityName, canonicalAffinity, enemyPhaseLabel, enemyStats, node, weaponData, type CompareGroup } from "./compare-fields";
import type { CompareSlot } from "./compare-state";
import { t } from "./i18n";

type Side = 0 | 1;
type Option = readonly [string, string];

export function renderComparisonControls(
  host: HTMLElement, group: CompareGroup,
  slots: [CompareSlot, CompareSlot], responses: [EntryDetailResponse, EntryDetailResponse],
  update: (name: string) => void, reset: () => void,
): void {
  host.replaceChildren();

  function select(
    key: string, label: string, value: string, options: Option[], apply: (choice: string) => void,
  ): void {
    if (options.length < 2) return;
    const field = node("label", "field", label);
    const input = node("select");
    input.dataset.compareControl = key;
    for (const [id, text] of options) input.append(new Option(text, id, false, value === id));
    input.onchange = () => { apply(input.value); update(key); };
    field.append(input);
    host.append(field);
  }

  if (group === "enemy") {
    for (const index of [0, 1] as const) {
      const stats = enemyStats(responses[index]);
      select(index ? "right-phase" : "left-phase",
        index ? t("右侧阶段／形态", "Right phase / variant") : t("左侧阶段／形态", "Left phase / variant"),
        String(slots[index].phase ?? 0), stats.map((stat, i) => [String(i), enemyPhaseLabel(stat, i)]),
        choice => { slots[index].phase = Number(choice); });
    }
  }

  if (group === "weapon") {
    const left = weaponData(responses[0]);
    const right = weaponData(responses[1]);
    const context = slots[0].context ?? slots[1].context ?? "pve";
    const contexts = left?.stats.length && right?.stats.length ? (["pve", "pvp"] as const).filter(id =>
      [left, right].every(data => !data?.available_contexts?.length
        || data.available_contexts.includes(id) || data.available_contexts.includes("shared"))) : [];
    select("context", t("适用场景", "Context"), context,
      contexts.map(id => [id, id === "pve" ? "PvE" : "PvP"]),
      value => { for (const slot of slots) slot.context = value === "pvp" ? "pvp" : "pve"; });

    const levels = [left?.available_upgrade_levels ?? [], right?.available_upgrade_levels ?? []] as const;
    const affinities = [left?.available_affinities ?? [], right?.available_affinities ?? []] as const;
    const sides = [0, 1] as const;

    function level(index: Side, shared: boolean): void {
      const label = shared ? t("强化等级", "Upgrade") : index ? t("右侧强化", "Right upgrade") : t("左侧强化", "Left upgrade");
      const options: Option[] = levels[index].map(value => [String(value), "+" + value]);
      select(shared ? "upgrade" : index ? "right-upgrade" : "left-upgrade", label,
        String(slots[index].upgrade ?? 0), options, value => {
          for (const side of shared ? sides : [index]) slots[side].upgrade = Number(value);
        });
    }

    function affinity(index: Side, shared: boolean): void {
      if (affinities[index].length < 2) return;
      const label = shared ? t("质变", "Affinity") : index ? t("右侧质变", "Right affinity") : t("左侧质变", "Left affinity");
      const options: Option[] = affinities[index].map(value => [canonicalAffinity(value), affinityName(value)]);
      const selected = slots[index].affinity ?? weaponData(responses[index])?.stats[0]?.affinity;
      select(shared ? "affinity" : index ? "right-affinity" : "left-affinity", label,
        canonicalAffinity(selected), options, value => {
          for (const side of shared ? sides : [index]) {
            slots[side].affinity = affinities[side].find(item => canonicalAffinity(item) === value);
          }
        });
    }

    const sameLevels = levels[0].length === levels[1].length && levels[0].every(value => levels[1].includes(value))
      && (slots[0].upgrade ?? 0) === (slots[1].upgrade ?? 0);
    if (sameLevels) level(0, true);
    else for (const index of sides) level(index, false);

    const rightKeys = new Set(affinities[1].map(canonicalAffinity));
    const sameAffinities = affinities[0].length === affinities[1].length
      && affinities[0].every(value => rightKeys.has(canonicalAffinity(value)))
      && canonicalAffinity(slots[0].affinity ?? left?.stats[0]?.affinity) === canonicalAffinity(slots[1].affinity ?? right?.stats[0]?.affinity);
    if (sameAffinities) affinity(0, true);
    else for (const index of sides) affinity(index, false);

    const actions = node("div", "comparison-presets");
    function preset(key: string, label: string, targets: [number, number]): void {
      const button = node("button", "button button--quiet", label);
      button.type = "button";
      button.dataset.compareControl = key;
      button.setAttribute("aria-pressed", String(sides.every(side =>
        (slots[side].upgrade ?? weaponData(responses[side])?.stats[0]?.upgrade_level) === targets[side])));
      button.onclick = () => {
        if (button.getAttribute("aria-pressed") === "true") return;
        for (const side of sides) slots[side].upgrade = targets[side];
        update(key);
      };
      actions.append(button);
    }
    const common = levels[0].filter(value => levels[1].includes(value));
    const highestCommon = Math.max(...common);
    const maxLeft = Math.max(...levels[0]);
    const maxRight = Math.max(...levels[1]);
    if (Number.isFinite(maxLeft) && Number.isFinite(maxRight) && Math.max(maxLeft, maxRight) > 0) {
      if (common.includes(0)) preset("base", t("两侧 +0", "Both +0"), [0, 0]);
      if (highestCommon > 0 && maxLeft !== maxRight) {
        preset("common", t("共同最高 +", "Highest shared +") + highestCommon, [highestCommon, highestCommon]);
      }
      const suffix = maxLeft === maxRight ? "+" + maxLeft : "+" + maxLeft + " / +" + maxRight;
      preset("highest", t("各自最高 ", "Highest listed ") + suffix, [maxLeft, maxRight]);
    }
    if (slots.some(slot => slot.affinity || slot.upgrade != null || slot.context === "pvp")) {
      const button = node("button", "button button--quiet", t("重置配置", "Reset settings"));
      button.type = "button";
      button.dataset.compareControl = "reset";
      button.onclick = reset;
      actions.append(button);
    }
    if (actions.childElementCount) host.append(actions);
  }
  host.hidden = !host.childElementCount;
}
