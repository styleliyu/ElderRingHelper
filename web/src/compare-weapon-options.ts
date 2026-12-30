import type { ApiClient } from "./api/client";
import type { EntryDetailResponse } from "./api/types";
import type { CompareDatasetChoice } from "./compare-fields";
import { compareSlotsHash, type CompareSlot } from "./compare-state";
import { comparisonWeaponOptions, handConfig } from "./compare-workshop";
import { button, element } from "./dom";
import { coatingPicker } from "./entry-detail/weapon-coating";
import { finishPicker, restorePicker, workshopPicker } from "./entry-detail/workshop-picker";
import { entryLabel } from "./saved-label";
import "./compare-weapon-options.css";

const sides = [0, 1] as const;
type Pair<T> = [T, T];
type Side = typeof sides[number];
type Field = "ash" | "coating";

export function weaponOptionPanel(updateLayout: (run: () => void) => void) {
  const panel = element("details", "compare-weapon-options");
  const summary = element("summary", undefined, "武器工坊 · 战灰与附魔");
  const grid = element("div", "compare-weapon-options__grid");
  panel.hidden = true;
  panel.append(summary, grid);
  let request: AbortController | undefined;
  let pairKey = "";

  function clear() {
    request?.abort();
    request = undefined;
    grid.replaceChildren();
  }

  function suspend(refreshing = false) {
    panel.ontoggle = null;
    panel.inert = refreshing;
    if (refreshing) request?.abort();
    else {
      panel.hidden = true;
      clear();
    }
  }

  function show(slots: Pair<CompareSlot>, details: Pair<EntryDetailResponse>, book: CompareDatasetChoice | undefined,
    api: ApiClient, update: (key: string) => void, focus?: string, reopen = false) {
    const ready = () => api.datasetId === "eldenring" && !!api.weaponEffects
      && details[0].build_id === details[1].build_id && details[0].data_version === details[1].data_version
      && sides.every(i => slots[i].type === "weapon" && (!slots[i].context || slots[i].context === "shared")
        && !!handConfig(slots[i], details[i], book));
    if (!ready()) return;
    const identity = JSON.stringify([details[0].build_id, slots.map(slot => slot.id).sort()]);
    const key = compareSlotsHash(slots);
    panel.hidden = false;
    panel.open = reopen || (pairKey === identity && panel.open);
    pairKey = identity;

    async function render(side: Side, host: HTMLElement, signal: AbortSignal) {
      const slot = slots[side], detail = details[side];
      const hand = handConfig(slot, detail, book);
      if (!hand) return;
      const active = () => !signal.aborted && panel.open && host.isConnected && !panel.hidden
        && ready() && compareSlotsHash(slots) === key;
      host.setAttribute("aria-busy", "true");
      host.replaceChildren(element("span", "muted", "读取中…"));
      const options = await comparisonWeaponOptions(slot, detail, book, api, signal).catch(() => undefined);
      if (!active()) return;
      let requested: HTMLElement | null = null;
      const replace = (...nodes: HTMLElement[]) => updateLayout(() => {
        if (!active()) return;
        finishPicker(host, () => {
          host.removeAttribute("aria-busy");
          host.replaceChildren(...nodes);
          return host.querySelector<HTMLElement>("summary, button") ?? summary;
        });
        if (requested) restorePicker(requested);
      });
      const ash = slot.setup?.ash ?? "", coating = slot.setup?.coating ?? "";
      if (!options || (ash && !options.ashes?.choices.some(item => item.id === ash))
        || (coating && !options.coatings.some(item => item.id === coating))) {
        const retry = button("重试", () => {
          if (!active()) return;
          host.tabIndex = -1;
          host.focus({ preventScroll: true });
          void render(side, host, signal);
        });
        replace(element("span", "muted", "无法确认可用的战灰或附魔"), retry);
        return;
      }
      const control = (field: Field) => (side ? "right" : "left") + "-weapon-" + field;
      function change(field: Field, value: string) {
        if (!fields.isConnected || !hand || !active() || value === (field === "ash" ? ash : coating)) return;
        slot.upgrade = hand.level;
        slot.affinity = hand.affinity;
        slot.context = "shared";
        const setup = { build: detail.build_id, ash, coating, [field]: value };
        if (setup.ash || setup.coating) slot.setup = setup;
        else delete slot.setup;
        update(control(field));
      }
      const fields = element("div", "weapon-effects");
      const unavailable = (label: string, reason: string) =>
        fields.append(element("span", "stat-toolbar__label", label), element("span", "muted", reason));
      if (options.ashes?.choices.length) {
        workshopPicker(fields, "ash", "战灰", "自带 · " + options.ashes.name, options.ashes.choices,
          ash, item => change("ash", item?.id ?? ""));
      } else if (options.fixed) unavailable("战技", options.fixed + " · 不可更换");
      else unavailable("战灰", "暂无适配资料");
      if (options.coatings.length) {
        coatingPicker(fields, options.coatings, coating, item => change("coating", item?.id ?? ""));
      } else unavailable("附魔", options.canEnchant ? "暂无适配资料" : "不可附魔");
      fields.querySelectorAll(".ash-note, .coating-note").forEach(note => note.remove());
      for (const field of ["ash", "coating"] as const) {
        const trigger = fields.querySelector<HTMLElement>("." + field + "-picker > summary");
        if (!trigger) continue;
        trigger.dataset.compareControl = control(field);
        trigger.setAttribute("aria-label", (side ? "右侧" : "左侧") + (field === "ash" ? "战灰" : "附魔")
          + " · " + trigger.textContent);
        if (control(field) === focus) requested = trigger;
      }
      replace(fields);
    }

    function toggle() {
      if (!panel.open) return clear();
      if (request || panel.hidden || !ready()) return;
      request = new AbortController();
      for (const side of sides) {
        const { entity_id, name_zh, name_en } = details[side].entry;
        const name = entryLabel(entity_id, name_zh, name_en);
        const column = element("section");
        const host = element("div", "compare-weapon-options__fields");
        column.append(element("h3", undefined, (side ? "右侧 · " : "左侧 · ") + name), host);
        grid.append(column);
        void render(side, host, request.signal);
      }
    }
    panel.ontoggle = toggle;
    toggle();
  }
  return { panel, show, suspend };
}
