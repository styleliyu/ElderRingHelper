import type { ApiClient } from "../api/client";
import { attributes, type Attribute } from "../api/weapon-matrix";
import { wearableId } from "../api/wearable-effects";
import { element } from "../dom";
import type { PlayerStats } from "../player-stats";
import { fieldName } from "./matrix-table";

const storageKey = "elden-rag:loadout:v1:eldenring";

function equipped(build: string) {
  try {
    const raw = localStorage.getItem(storageKey);
    const current = raw && raw.length < 8192 ? JSON.parse(raw) : null;
    if (current?.build !== build || !current.gear) return;
    const slots = new Map<string, string>();
    for (const slot of ["head", "body", "arms", "legs", "charm1", "charm2", "charm3", "charm4"]) {
      const id = current.gear[slot];
      if (id === undefined) continue;
      if (!wearableId(id) || slots.has(id)) return;
      slots.set(id, slot);
    }
    return slots.size ? slots : undefined;
  } catch { return; }
}

export interface EquippedSource {
  api: ApiClient;
  build: string;
  signal: AbortSignal;
  links: Promise<boolean>;
}

// The saved slots are identifiers only. Re-read the current build before applying bonuses to a draft.
export function workshopEquipment(source: EquippedSource, changed: () => void, restore = false) {
  const { api, build, signal, links } = source;
  const local = api.localReader?.();
  if (!local || api.datasetId !== "eldenring") return;
  const label = element("label", "workshop-grip workshop-equipped");
  const check = element("input");
  check.type = "checkbox";
  const list = element("small", "muted");
  label.append(check, "计入当前配装", list);
  label.hidden = true;
  let points: PlayerStats = {};
  let revision = 0;
  async function refresh() {
    const request = ++revision;
    label.hidden = true;
    if (check.checked) {
      check.checked = false;
      changed();
    }
    const slots = equipped(build);
    const active = () => !signal.aborted && api.datasetId === "eldenring" && request === revision;
    if (!slots || !active() || !await links || !active()) return;
    const gear = await local!.wearableEffects([...slots.keys()], build, signal);
    if (!active() || gear.size !== slots.size) return;
    const groups = new Set<number>();
    const bonus: PlayerStats = {};
    for (const [id, slot] of slots) {
      const item = gear.get(id);
      if (!item || (item.modifiers.scope === "unverified" && !item.modifiers.stats_confirmed) || (slot.startsWith("charm")
        ? item.entity_type !== "talisman" : item.entity_type !== "armor" || item.armor_slot !== slot)) return;
      if (item.conflict_group) {
        if (groups.has(item.conflict_group)) return;
        groups.add(item.conflict_group);
      }
      if (!["passive", "partial"].includes(item.modifiers.scope)) continue;
      for (const key of attributes) {
        const value = item.modifiers.attributes[key];
        if (value) bonus[key] = (bonus[key] ?? 0) + value;
      }
    }
    points = bonus;
    list.textContent = attributes.filter(key => bonus[key])
      .map(key => fieldName(key) + (bonus[key]! > 0 ? " +" : " ") + bonus[key]).join(" · ");
    label.hidden = !list.textContent;
    if (!label.hidden && restore && request === 1) {
      check.checked = true;
      changed();
    }
  }
  const read = () => { void refresh().catch(() => undefined); };
  check.onchange = changed;
  window.addEventListener("storage", event => {
    if (event.key === null || event.key === storageKey) read();
  }, { signal });
  read();
  return { label, included: () => check.checked && !label.hidden,
    bonus: (key: Attribute) => check.checked && !label.hidden ? points[key] ?? 0 : 0 };
}
