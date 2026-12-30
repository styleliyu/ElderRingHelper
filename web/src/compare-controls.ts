import type { EntryDetailResponse } from "./api/types";
import { commonWeaponContext, distinctUpgradeCaps } from "./compare-basis";
import { affinityName, canonicalAffinity, enemyPhaseLabel, enemyStats, node, scopeLabel, weaponData, weaponStat, type CompareGroup } from "./compare-fields";
import type { CompareSlot } from "./compare-state";
import { button } from "./dom";
import { t } from "./i18n";

type Side = 0 | 1;
type Option = readonly [string, string];

export function sideFields(host: HTMLElement, side: number) {
  let pair = host.querySelector(".comparison-sides");
  if (!pair) {
    pair = node("div", "comparison-sides");
    pair.append(node("div"), node("div"));
    host.prepend(pair);
  }
  return pair.children[side]!;
}

export function renderComparisonControls(
  host: HTMLElement, group: CompareGroup,
  slots: [CompareSlot, CompareSlot], responses: [EntryDetailResponse, EntryDetailResponse],
  update: (name: string) => void, reset: () => void,
  independent = false, toggleIndependent?: () => void,
): void {
  host.replaceChildren();

  function select(
    key: string, label: string, value: string, options: Option[], apply: (choice: string) => void,
    prompt = t("未收录", "Not recorded"),
  ): void {
    const selected = options.some(([id]) => id === value);
    if (!options.length || (options.length === 1 && selected)) return;
    const field = node("label", "field", label);
    const input = node("select");
    input.dataset.compareControl = key;
    if (!selected) {
      const empty = new Option(prompt, "", true, true);
      empty.disabled = true;
      input.append(empty);
    }
    for (const [id, text] of options) input.append(new Option(text, id, false, value === id));
    input.onchange = () => { apply(input.value); update(key); };
    field.append(input);
    const target = group === "enemy" ? host : key.startsWith("left-") ? sideFields(host, 0)
      : key.startsWith("right-") ? sideFields(host, 1) : host;
    target.append(field);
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
    const sides = [0, 1] as const;
    const context = commonWeaponContext(slots, responses);
    const contexts = (indices: readonly Side[]) => (["shared", "pve", "pvp"] as const).filter(id =>
      indices.every(index => {
        const data = weaponData(responses[index]);
        if (!data?.stats.length) return false;
        return data.available_contexts?.length
          ? data.available_contexts.includes(id) || data.available_contexts.includes("shared")
          : id !== "shared" || weaponStat(responses[index])?.context === "shared";
      }));
    function contextField(key: string, label: string, value: string, indices: readonly Side[]): void {
      select(key, label, value,
        contexts(indices).map(id => [id, scopeLabel(id)]),
        choice => {
          if (choice === "shared" || choice === "pve" || choice === "pvp") {
            for (const index of indices) slots[index].context = choice;
          }
        }, t("分别设置", "Separate"));
    }
    if (independent) {
      for (const side of sides) {
        const selected = slots[side].context ?? weaponStat(responses[side])?.context ?? "pve";
        contextField(side ? "right-context" : "left-context", side ? t("右侧场景", "Right context")
          : t("左侧场景", "Left context"), selected, [side]);
      }
    }
    if (!independent || !context) contextField("context", t("适用场景", "Context"), context ?? "", sides);

    const levels = [left?.available_upgrade_levels ?? [], right?.available_upgrade_levels ?? []] as const;
    const affinities = [left?.available_affinities ?? [], right?.available_affinities ?? []] as const;
    const currentLevel = (side: Side) => slots[side].upgrade ?? weaponStat(responses[side])?.upgrade_level;
    const currentAffinity = (side: Side) => {
      const affinity = slots[side].affinity ?? weaponStat(responses[side])?.affinity;
      return affinity ? canonicalAffinity(affinity) : "";
    };
    const confirmLevel = distinctUpgradeCaps(levels) && slots.some(slot => slot.upgrade == null);
    const common = levels[0].filter(value => levels[1].includes(value));
    const rightKeys = new Set(affinities[1].map(canonicalAffinity));
    const commonAffinities = affinities[0].filter(value => rightKeys.has(canonicalAffinity(value)));

    function level(index: Side, shared: boolean): void {
      const label = shared ? t("强化等级", "Upgrade") : index ? t("右侧强化", "Right upgrade") : t("左侧强化", "Left upgrade");
      const options: Option[] = levels[index].map(value => [String(value), "+" + value]);
      select(shared ? "upgrade" : index ? "right-upgrade" : "left-upgrade", label,
        String(currentLevel(index) ?? ""), options, value => {
          for (const side of shared ? sides : [index]) slots[side].upgrade = Number(value);
        });
    }

    function setAffinity(indices: readonly Side[], value: string): void {
      for (const side of indices) {
        slots[side].affinity = affinities[side].find(item => canonicalAffinity(item) === value);
      }
    }

    function affinity(index: Side, shared: boolean): void {
      const label = shared ? t("质变", "Affinity") : index ? t("右侧质变", "Right affinity") : t("左侧质变", "Left affinity");
      const options: Option[] = affinities[index].map(value => [canonicalAffinity(value), affinityName(value)]);
      select(shared ? "affinity" : index ? "right-affinity" : "left-affinity", label,
        currentAffinity(index), options, value => setAffinity(shared ? sides : [index], value));
    }

    const sameLevels = levels[0].length === levels[1].length && common.length === levels[0].length
      && currentLevel(0) === currentLevel(1);
    if (sameLevels && !independent) level(0, true);
    else for (const index of sides) level(index, false);

    const sameAffinities = affinities[0].length === affinities[1].length && commonAffinities.length === affinities[0].length
      && currentAffinity(0) === currentAffinity(1);
    if (sameAffinities && !independent) affinity(0, true);
    else for (const index of sides) affinity(index, false);

    if (confirmLevel || currentLevel(0) !== currentLevel(1)) {
      select("align-upgrade", t("共同强化", "Set both levels"), "", common.map(value => [String(value), "+" + value]),
        value => { for (const slot of slots) slot.upgrade = Number(value); }, t("选择等级", "Choose level"));
    }
    if (currentAffinity(0) !== currentAffinity(1)) {
      select("align-affinity", t("共同质变", "Set both affinities"), "",
        commonAffinities.map(value => [canonicalAffinity(value), affinityName(value)]),
        value => setAffinity(sides, value), t("选择质变", "Choose affinity"));
    }
    const actions = node("div", "comparison-presets");
    if (toggleIndependent && (independent || contexts(sides).length > 1 || (sameLevels && common.length > 1)
      || (sameAffinities && commonAffinities.length > 1))) {
      const split = button(t("独立调节", "Adjust separately"), toggleIndependent);
      split.dataset.compareControl = "independent";
      split.setAttribute("aria-pressed", String(independent));
      actions.append(split);
    }
    function preset(key: string, label: string, targets: [number, number]): void {
      const selected = !confirmLevel && sides.every(side => currentLevel(side) === targets[side]);
      const action = button(label, () => {
        if (selected) return;
        for (const side of sides) slots[side].upgrade = targets[side];
        update(key);
      });
      action.dataset.compareControl = key;
      action.setAttribute("aria-pressed", String(selected));
      actions.append(action);
    }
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
    if (slots.some(slot => slot.affinity || slot.upgrade != null || slot.context)) {
      const action = button(t("重置配置", "Reset settings"), reset);
      action.dataset.compareControl = "reset";
      actions.append(action);
    }
    if (actions.childElementCount) host.append(actions);
  }
  host.hidden = !host.childElementCount;
}
