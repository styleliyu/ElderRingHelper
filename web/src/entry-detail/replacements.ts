import type { EntryDetailResponse } from "../api/types";
import { compareGroupForType } from "../compare-fields";
import { compareHash } from "../compare-state";
import { datasetIds } from "../dataset-selection";
import { datasetDisplayLabel, displayEntryNames, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { entryEdition } from "./entry-controls";
import "./replacements.css";

type Replacement = NonNullable<EntryDetailResponse["replacements"]>[number];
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
  if (typeof version !== "string") return null;
  const date = /^(?:(?:alpha|\d+(?:\.\d+)*)-)?guide-(\d{4}-\d{2}-\d{2})(?:\.\d+)?$/i.exec(version)?.[1];
  if (!date || !Number.isFinite(Date.parse(date)) || new Date(date).toISOString().slice(0, 10) !== date) return null;
  return entryEdition({ id: mod, label: mod, version, available: true, scope: "excerpt" });
}

function destination(
  entry: EntryDetailResponse["entry"], item: Replacement, owner: string, selected: string[], version: string,
  shownEdition?: string | null,
) {
  const fromBase = owner === BASE;
  const mod = t(...MODS.get(fromBase ? item.dataset : owner)!);
  const added = !selected.includes(item.dataset);
  const ids = added ? [...selected, item.dataset] : selected;
  const row = document.createElement("div");
  row.className = "entry-replacement-row";
  const link = document.createElement("a");
  link.className = "entry-replacement";
  link.href = selectionHref(item.dataset, ids, entryHash(item.entity_id));
  const phrase = document.createElement("span");
  const name = document.createElement("strong");
  name.textContent = t(item.name, item.name_en);
  if (fromBase) phrase.append(mod, t(" · 由 ", " · Replaced by "), name, t(" 替换", ""));
  else phrase.append(t("替换原版 · ", "Replaces "), name, t("", " in the base game"));
  const stamp = document.createElement("small");
  stamp.className = "entry-replacement__version";
  stamp.textContent = fromBase ? version : mod + " " + version;
  link.append(phrase);
  if (fromBase || version !== shownEdition) link.append(" ", stamp);
  if (added) {
    const note = document.createElement("small");
    note.className = "entry-replacement__join";
    const target = fromBase ? mod : datasetDisplayLabel(BASE);
    note.textContent = t(`打开时加入「${target}」`, `Opening adds ${target}`);
    link.append(" ", note);
  }
  row.append(link);
  const group = compareGroupForType(entry.entity_type);
  const modType = (fromBase ? item.entity_id : entry.entity_id).split(":")[1];
  if (group && group === compareGroupForType(modType)) {
    const compare = document.createElement("a");
    compare.className = "entry-replacement__compare";
    compare.href = selectionHref(owner, ids, compareHash([
      { dataset: owner, id: entry.entity_id },
      { dataset: item.dataset, id: item.entity_id },
    ]));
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
    if (!version) continue;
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
): HTMLElement | undefined {
  const selected = datasetIds(ids);
  if (!selected.includes(owner)) selected.unshift(owner);
  const entries = verifiedReplacements(detail, owner, selected);
  if (!entries.length) return;
  const nav = document.createElement("nav");
  nav.className = "entry-replacements";
  nav.setAttribute("aria-label", t("原版与 Mod 替换关系", "Base game and mod replacements"));
  for (const record of entries) {
    nav.append(destination(detail.entry, record.item, owner, selected, record.version, shownEdition));
  }
  return nav.childElementCount ? nav : undefined;
}
