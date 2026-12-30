import { element } from "../dom";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { compareGroupForType } from "../compare-fields";
import { compareHash, type CompareSlot } from "../compare-state";
import { datasetIds, isGuideDataset, isNameOnlyCatalog } from "../dataset-selection";
import { datasetDisplayLabel, displayEntryNames, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { entryEdition, entryTypeLabel } from "./entry-controls";
import "./replacements.css";

type Replacement = NonNullable<EntryDetailResponse["replacements"]>[number];
type SourceSettings = () => Pick<CompareSlot, "context" | "affinity" | "upgrade">;
interface LinkContext {
  entry: EntryDetailResponse["entry"];
  owner: string;
  selected: string[];
  shownEdition?: string | null;
  baseEdition?: string | null;
  settings?: SourceSettings;
  multiple: boolean;
}

const BASE = "eldenring";
const MODS = new Map<string, [string, string]>([
  ["reforged-guide", ["法环重铸", "Reforged"]],
  ["graceborne-guide", ["Graceborne", "Graceborne"]],
  ["clever-guide", ["Clever 招式包", "Clever’s Moveset"]],
  ["onimusha-guide", ["鬼武者", "Onimusha"]],
]);

function belongsTo(dataset: string, id: string): boolean {
  if (typeof id !== "string") return false;
  // Base namespaces describe source tables, e.g. accessory for a guide's talisman.
  if (dataset === BASE) return /^er:[a-z][a-z0-9_]*:[0-9]+$/.test(id);
  const slug = /^er:[a-z][a-z0-9_]*:([a-z0-9]+(?:-[a-z0-9]+)*)$/.exec(id)?.[1];
  return MODS.has(dataset) && !!slug && slug.startsWith(dataset + "-") && slug.length <= dataset.length + 81;
}

function validName(value: unknown): boolean {
  return typeof value === "string" && value.length > 0 && value.trim() === value && !/[<>\u0000-\u001f\u007f]/.test(value);
}

function edition(mod: string, version: string): string | null {
  if (typeof version !== "string" || version.length > 72) return null;
  const date = /^(?:(?:alpha|\d+(?:\.\d+)*)-)?guide-(\d{4}-\d{2}-\d{2})(?:\.\d+)?$/i.exec(version)?.[1];
  if (!date || !Number.isFinite(Date.parse(date)) || new Date(date).toISOString().slice(0, 10) !== date) return null;
  // A valid date-only edition can support the link without a displayed version.
  return entryEdition({ id: mod, label: mod, version, available: true, scope: "excerpt" }) ?? "";
}

function readableLibrary(choices: readonly DatasetChoice[], id: string): DatasetChoice | undefined {
  const matches = choices.filter(choice => choice.id === id);
  const choice = matches[0];
  if (matches.length !== 1 || !choice?.available || choice.capabilities?.detail !== true
      || choice.capabilities.catalog === false || isNameOnlyCatalog(choice)) return;
  if (choice.release && (choice.release.dataset !== id || choice.release.game !== BASE)) return;
  return choice;
}

function destination(item: Replacement, version: string, context: LinkContext) {
  const { entry, owner, selected, shownEdition, baseEdition, settings, multiple } = context;
  const fromBase = owner === BASE;
  const mod = t(...MODS.get(fromBase ? item.dataset : owner)!);
  const modType = (fromBase ? item.entity_id : entry.entity_id).split(":")[1];
  const added = !selected.includes(item.dataset);
  const ids = added ? [...selected, item.dataset] : selected;
  const row = element("div", "entry-replacement-row");
  const link = element("a", "entry-replacement");
  link.href = selectionHref(item.dataset, ids, entryHash(item.entity_id));
  const phrase = element("span");
  const name = element("strong", undefined, t(item.name, item.name_en));
  if (fromBase) phrase.append(mod, t(" · 由 ", " · Replaced by "), name, t(" 替换", ""));
  else phrase.append(t("替换原版 · ", "Replaces "), name, t("", " in the base game"));
  link.append(phrase);
  const labels = [];
  if (multiple) labels.push(entryTypeLabel(modType ?? entry.entity_type));
  if (!fromBase && baseEdition) labels.push(baseEdition);
  if (version && (fromBase || version !== shownEdition)) labels.push(fromBase ? version : mod + " " + version);
  if (labels.length) link.append(" ", element("small", "entry-replacement__version", labels.join(" · ")));
  if (added) {
    const note = element("small", "entry-replacement__join");
    const target = fromBase ? mod : datasetDisplayLabel(BASE);
    note.textContent = t(`打开时加入「${target}」`, `Opening adds ${target}`);
    link.append(" ", note);
  }
  row.append(link);
  const group = compareGroupForType(entry.entity_type);
  if (group && group === compareGroupForType(modType)) {
    const compare = element("a", "entry-replacement__compare");
    const sync = () => {
      compare.href = selectionHref(owner, ids, compareHash([
        { ...settings?.(), dataset: owner, id: entry.entity_id },
        { dataset: item.dataset, id: item.entity_id },
      ]));
    };
    sync();
    if (settings) compare.addEventListener("weapon-configuration", sync);
    compare.textContent = t("并排对比", "Compare");
    const current = displayEntryNames(entry.name_zh, entry.name_en).primary;
    compare.setAttribute("aria-label", t(
      `并排对比 · ${current}与${name.textContent} · ${mod}`,
      `Compare ${current} with ${name.textContent} · ${mod}`,
    ));
    row.append(compare);
  }
  return row;
}

export function verifiedReplacements(detail: EntryDetailResponse, owner: string, ids: readonly string[]) {
  if (!Array.isArray(detail.replacements) || !detail.replacements.length || !belongsTo(owner, detail.entry?.entity_id)) return [];
  const selected = datasetIds(ids);
  if (!selected.includes(owner)) selected.unshift(owner);
  const fromBase = owner === BASE;
  const entries = new Map<string, { item: Replacement; version: string } | null>();
  for (const item of detail.replacements) {
    if (!item || !belongsTo(item.dataset, item.entity_id) || !validName(item.name) || !validName(item.name_en)) continue;
    if (fromBase) {
      if (item.direction !== "replaced_by" || item.dataset === BASE) continue;
      if (selected.length > 1 && !selected.includes(item.dataset)) continue;
    } else if (item.direction !== "replaces" || item.dataset !== BASE) continue;
    const version = edition(fromBase ? item.dataset : owner, item.version);
    if (version === null) continue;
    const key = item.dataset + "/" + item.entity_id;
    const previous = entries.get(key);
    if (previous === undefined) entries.set(key, { item, version });
    else if (previous && (previous.item.version !== item.version || previous.item.name !== item.name
      || previous.item.name_en !== item.name_en)) entries.set(key, null);
  }
  return [...entries.values()].filter(record => record !== null);
}

export function replacementLinks(
  detail: EntryDetailResponse, owner: string, ids: readonly string[], shownEdition?: string | null,
  settings?: SourceSettings, allDatasets?: Promise<readonly DatasetChoice[]>,
): HTMLElement | undefined {
  if (detail.status !== "found" || detail.entry?.availability !== "available") return;
  const selected = datasetIds(ids);
  if (!selected.includes(owner)) selected.unshift(owner);
  // With a registry, the heading can also offer verified destinations outside the search scope.
  const entries = verifiedReplacements(detail, owner, allDatasets ? [owner] : selected);
  if (!entries.length) return;
  const nav = element("nav", "entry-replacements");
  nav.setAttribute("aria-label", t("原版与 Mod 替换关系", "Base game and mod replacements"));
  const render = (records: typeof entries, baseEdition?: string | null) => {
    const multiple = records.length > 1;
    const list = multiple ? element("details", "entry-replacements__choices") : nav;
    if (multiple) {
      list.append(element("summary", undefined, t(`已核替换（${records.length}）`, `Verified replacements (${records.length})`)));
      nav.append(list);
    }
    const context = {
      entry: detail.entry, owner, selected, shownEdition, baseEdition, multiple,
      settings: owner === BASE ? settings : undefined,
    };
    for (const { item, version } of records) list.append(destination(item, version, context));
    nav.hidden = false;
  };
  if (!allDatasets) {
    render(entries);
    return nav;
  }
  nav.hidden = true;
  void allDatasets.then(choices => {
    const base = readableLibrary(choices, BASE);
    if (!base) return nav.remove();
    const current = entries.filter(({ item }) => {
      const guide = readableLibrary(choices, owner === BASE ? item.dataset : owner);
      // The heading's display date omits the revision, even for different releases on the same day.
      return guide && isGuideDataset(guide) && (guide.release?.release ?? guide.version) === item.version
        && (guide.version == null || guide.version === item.version);
    });
    if (!current.length) return nav.remove();
    current.sort((a, b) => Number(selected.includes(b.item.dataset)) - Number(selected.includes(a.item.dataset)));
    render(current, entryEdition(base));
  }).catch(() => nav.remove());
  return nav;
}
