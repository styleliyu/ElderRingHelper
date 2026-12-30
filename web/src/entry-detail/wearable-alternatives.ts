import type { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import type { WearableItem } from "../api/wearable-effects";
import { entryThumbnail } from "../components/entry-image";
import { button, element, renderNow, statusElement, textLink } from "../dom";
import type { PanelHistory } from "../entry-reading";
import {
  armorMeasures, catalogName, defenseLabel, validWearablePage, wearableBenefits, type WearablePage,
} from "../loadout-catalog";
import { intrinsic } from "../loadout-defense";
import { wearableValues } from "../loadout-effects";
import { resistanceGroups } from "../loadout-source";
import { entryHash, selectionHref } from "../router";
import { readableEntryText } from "../saved-label";
import { finishPicker } from "./workshop-picker";

export type TryWearable = (id: string, mode?: "pve" | "pvp") => void;

interface Options {
  api: ApiClient;
  build: string;
  item: WearableItem;
  stat: DetailStat;
  selected: readonly string[];
  views?: PanelHistory;
  signal: AbortSignal;
  active: () => boolean;
  tryOn: TryWearable;
  updateLayout?: (run: () => void) => void;
}

const limit = 5;

function optionsFor(item: WearableItem) {
  const list = element("select");
  list.setAttribute("aria-label", "想比较的属性");
  const effects = element("optgroup");
  effects.label = "本件的常驻加成";
  for (const [key, benefit] of wearableBenefits) {
    const value = benefit.describe(item.modifiers);
    if (value) effects.append(new Option(benefit.option, key));
  }
  if (effects.childElementCount) list.append(effects);
  if (item.entity_type === "armor") {
    const fields = element("optgroup");
    fields.label = "单件防护从高到低";
    for (const [key, label] of armorMeasures) fields.append(new Option(label, key));
    list.append(fields, new Option("重量从低到高", "weight"));
  }
  return list;
}

function delta(value: number, current?: number, unit = "") {
  const change = current == null ? 0 : Number((value - current).toFixed(2));
  return change ? "（" + (change > 0 ? "+" : "−") + Math.abs(change) + unit + "）" : "";
}

function protection(row: WearablePage["items"][number], stat: DetailStat, sort: string) {
  const armor = row.defense;
  const text = defenseLabel(armor, sort);
  if (!armor || !text) return;
  if (sort === "poise") return text + delta(armor.poise, intrinsic(stat, "poise"));
  const [group, key] = sort.split(".");
  if (!key) return;
  if (group === "negation") {
    const current = intrinsic(stat, key);
    const candidate = armor.negation[key];
    return current == null || candidate == null ? text
      : text + delta(Number(candidate.toFixed(1)), Number(current.toFixed(1)), "个百分点");
  }
  const values = resistanceGroups.find(([, name]) => name.toLowerCase() === key)?.[2].map(field => intrinsic(stat, field));
  const score = armor.resistance[key];
  if (score == null || !values?.length || values.some(n => n == null || n !== values[0])) return text;
  return text + delta(score, values[0]);
}

export function wearableAlternatives({ api, build, item, stat, selected, signal, active, tryOn, views, updateLayout = renderNow }: Options) {
  const metric = optionsFor(item);
  if (!metric.options.length) return;
  const view = views?.read("wearable");
  const saved = [...metric.options].some(option => option.value === view?.metric) ? view : undefined;
  if (saved) metric.value = saved.metric;
  const armor = item.entity_type === "armor";
  const slot = item.armor_slot ?? undefined;
  const panel = element("details", "wearable-alternatives");
  const summary = element("summary", undefined, armor ? "比较同部位防具" : "比较同类加成的护符");
  const controls = element("div", "wearable-criteria");
  if (metric.options.length > 1) controls.append(metric);
  const weight = stat.weight != null && Number.isFinite(stat.weight) && stat.weight >= 0 && stat.weight <= 999
    && !stat.not_applicable_fields?.includes("weight") ? stat.weight : undefined;
  const cap = element("input");
  cap.type = "checkbox";
  if (weight != null) {
    cap.checked = saved ? saved.cap === true : armor && !wearableBenefits.has(metric.value);
    const label = element("label");
    label.append(cap, "重量 ≤ " + weight);
    controls.append(label);
  }
  const rows = element("ul");
  const footer = element("div", "wearable-paging");
  const status = statusElement("span", "muted");
  let offset = saved && Number.isSafeInteger(saved.offset) && saved.offset > 0 && !(saved.offset % limit) ? saved.offset : 0;
  let pending: AbortController | undefined;
  const previous = button("上一页", () => void load(offset - limit), "text-link");
  const next = button("下一页", () => void load(offset + limit), "text-link");
  footer.append(previous, status, next);
  panel.append(summary, controls, rows, footer);

  function remember() {
    views?.write("wearable", { open: panel.open, metric: metric.value, cap: cap.checked, offset });
  }
  function reset() {
    pending?.abort();
    rows.replaceChildren();
    status.replaceChildren();
    previous.hidden = next.hidden = true;
  }
  async function load(start: number) {
    const enabled = () => panel.open && panel.isConnected && active() && !signal.aborted && api.datasetId === "eldenring";
    if (start < 0 || !enabled()) return;
    pending?.abort();
    if (footer.contains(document.activeElement)) {
      footer.tabIndex = -1;
      footer.focus({ preventScroll: true });
    }
    const ctrl = pending = new AbortController();
    const key = metric.value;
    const benefit = wearableBenefits.get(key);
    const effect = benefit ? key : "";
    const sort = effect ? "default" : key;
    const max_weight = cap.checked ? weight : undefined;
    const current = () => {
      if (ctrl.signal.aborted) return false;
      if (enabled() && metric.value === key && max_weight === (cap.checked ? weight : undefined)) return true;
      reset();
      return false;
    };
    const update = (render: () => HTMLElement | null) => updateLayout(() => {
      if (current()) finishPicker(footer, render);
    });
    const request = { offset: start, limit, types: [item.entity_type], effect, sort, max_weight };
    previous.disabled = next.disabled = true;
    rows.inert = true;
    status.textContent = "正在查找…";
    try {
      const page = await api.wearableOptions<WearablePage>({
        ...request, build_id: build, armor_slots: slot ? [slot] : [],
      }, ctrl.signal);
      if (!current()) return;
      if (!validWearablePage(page, build, { ...request, slot })) throw new Error();
      const matches = page.items.filter(row => row.id !== item.entity_id);
      const summaries = matches.length
        ? await api.entrySummaries(matches.map(row => row.id), ctrl.signal, build) : undefined;
      if (!current()) return;
      const mode = effect.startsWith("damage_rates_pvp.") ? "pvp" : effect.startsWith("damage_rates_pve.") ? "pve" : undefined;
      const list = document.createDocumentFragment();
      for (const row of matches) {
        const entry = summaries?.get(row.id);
        if (!entry || row.weight == null || !row.modifiers) throw new Error();
        const name = catalogName(row, entry);
        const value = benefit ? benefit.describe(row.modifiers) : protection(row, stat, sort === "weight" ? "poise" : sort);
        if (sort !== "weight" && !value) continue;
        const li = element("li");
        const link = textLink(selectionHref("eldenring", [...selected], entryHash(row.id)), name);
        link.addEventListener("click", event => {
          if (!current()) event.preventDefault();
        });
        const thumb = entryThumbnail(entry.image, name, "compact", "eldenring");
        if (thumb) {
          thumb.setAttribute("aria-hidden", "true");
          link.prepend(thumb);
        }
        const action = armor ? "试穿" : "试配";
        const pick = button(action, () => { if (current()) tryOn(row.id, mode); }, "text-link");
        pick.dataset.trialReturn = "alternative-" + row.id;
        pick.setAttribute("aria-label", action + name);
        const hint = readableEntryText(row.disambiguation_hint);
        const mass = "重量 " + row.weight + delta(row.weight, weight);
        const facts = element("small", "muted", [hint, value, mass].filter(Boolean).join(" · "));
        for (const cost of wearableValues({ modifiers: row.modifiers }, mode).filter(v => v.cost)) {
          facts.append(element("span", "is-cost", cost.text));
        }
        li.append(link, facts, pick);
        list.append(li);
      }
      update(() => {
        rows.replaceChildren(list);
        rows.inert = false;
        offset = start;
        remember();
        previous.hidden = next.hidden = page.total <= limit;
        previous.disabled = offset === 0;
        next.disabled = offset + limit >= page.total;
        status.textContent = rows.childElementCount
          ? (page.total > limit ? (offset / limit + 1) + " / " + Math.ceil(page.total / limit) : "")
          : (page.total > limit ? "本页没有其他符合条件的装备" : "没找到其他符合条件的装备");
        return rows.querySelector("a") ?? summary;
      });
    } catch {
      update(() => {
        reset();
        const retry = button("重试", () => void load(start), "text-link");
        status.append("暂时无法读取装备。", retry);
        return retry;
      });
    }
  }
  signal.addEventListener("abort", reset, { once: true });
  const refresh = () => {
    reset();
    remember();
    if (panel.open) void load(offset);
  };
  panel.ontoggle = refresh;
  metric.onchange = cap.onchange = () => {
    offset = 0;
    refresh();
  };
  panel.open = saved?.open === true;
  return panel;
}
