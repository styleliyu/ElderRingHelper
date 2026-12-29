import type { ApiClient } from "../api/client";
import type { DatasetChoice, DetailSourceReference, DetailStat, EntryDetailResponse } from "../api/types";
import type { WearableItem } from "../api/wearable-effects";
import { button, element, textLink } from "../dom";
import { displayEntryNames, isEn, t } from "../i18n";
import { excludedLoadoutArmor } from "../loadout-catalog";
import { wearableExcerpt, wearableValues } from "../loadout-effects";
import { validWearable } from "../loadout-gear";
import { entryHash, selectionHref } from "../router";
import { focusSection } from "./directory";
import { sharedEquipmentContext } from "./mechanic-configuration";
import { wearableAlternatives, type TryWearable } from "./wearable-alternatives";
import "./wearable.css";

interface Options {
  api: ApiClient;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  book?: DatasetChoice | Promise<DatasetChoice | undefined>;
  selected?: readonly string[];
  tryOn: TryWearable;
}

const owner = "eldenring";
const version = "1.17.1";
// Talisman weight still comes from the shared game-build stats. Its effects use the release records.
const weightBuild = "exe 2.7.1.0; Steam build 25080141";

function permitted(book?: DatasetChoice) {
  const caps = book?.capabilities;
  return book?.id === owner && book.available === true && !book.mod_collection && book.scope !== "overlay"
    && book.release?.dataset === owner && book.release.game === owner && book.release.release === version
    && (!book.version || book.version === version) && caps?.entry_links === true && caps.weapon_matrix === true
    && caps.detail === true && !caps.catalog_names_only;
}

function equipment(detail: EntryDetailResponse) {
  const { entry } = detail;
  const type = entry.entity_type;
  const armor = type === "armor";
  if (detail.profile !== "local-full" || detail.mod_item || detail.schema_version !== "entry-detail-v1"
    || detail.status !== "found" || !detail.build_id?.trim() || !detail.data_version?.trim()
    || ("dataset_id" in detail && detail.dataset_id !== owner)
    || (!armor && type !== "talisman") || entry.detail_kind !== type
    || !["available", "partial"].includes(entry.availability) || excludedLoadoutArmor(entry.entity_id)
    || !(armor ? /^er:protector:\d{1,10}$/ : /^er:accessory:\d{1,10}$/).test(entry.entity_id)) return;
  const kind = armor ? "armor" : "equipment";
  const [section, duplicate] = detail.sections.filter(s => s.kind === kind);
  const data = section?.data;
  if (!section || duplicate || !["available", "partial"].includes(section.availability)
    || data?.equipment_type !== type || !Array.isArray(data.stats) || data.stats.length !== 1) return;
  const stat = data.stats[0] as DetailStat | undefined;
  const legacy = !armor && stat?.game_version === weightBuild;
  const release = legacy ? weightBuild : version;
  if (stat?.game_version !== release || section.context?.game_version !== release
    || stat.context !== "shared" || !sharedEquipmentContext(section.context.context, data.available_contexts)
    || section.context.affinity != null || section.context.upgrade_level != null
    || stat.affinity != null || stat.upgrade_level != null
    || (armor && stat.projection_version !== "p10-equipment-v1")) return;
  const source = (ref: DetailSourceReference) => ref?.source_id === "local_regulation"
    && (ref.kind == null || ref.kind === "fact") && ref.game_version === release
    && /^sha256:[a-f0-9]{64}$/.test(ref.revision ?? "");
  const revisions = new Set(stat.source_refs?.filter(source).map(r => r.revision));
  const confirmed = section.source_refs?.filter(r => source(r) && revisions.has(r.revision));
  if (!confirmed?.length) return;
  const raw = data.armor_slot;
  const slot = raw === "head" || raw === "body" || raw === "arms" || raw === "legs" ? raw : undefined;
  if (raw != null && (!armor || !slot)) return;
  return { kind, legacy, confirmed, stat, slot } as const;
}

export { permitted as wearablePermitted, equipment as wearableEquipment };

function conflictLinks(item: WearableItem, selected: readonly string[]) {
  const targets = item.conflicts;
  if (!targets.length) return;
  const list = element("div", "wearable-conflicts");
  const label = t("不可同戴", "Incompatible with");
  for (const target of targets) {
    const name = displayEntryNames(target.name, target.name_en).primary;
    list.append(textLink(selectionHref(owner, [...selected], entryHash(target.entity_id)), name));
  }
  if (targets.length > 3) {
    const group = element("details", "wearable-conflict-group");
    group.append(element("summary", undefined, label + " · " + targets.length), list);
    return group;
  }
  list.prepend(element("span", "muted", label));
  return list;
}

function facts(root: HTMLElement, item: WearableItem, selected: readonly string[]) {
  const block = element("div", "wearable-facts");
  const effects = element("div", "wearable-effects");
  for (const { text, cost } of wearableValues(item)) {
    effects.append(element("span", cost ? "is-cost" : undefined, text));
  }
  const scope = item.modifiers.scope;
  if (!isEn() && (scope === "conditional" || scope === "partial")) {
    const excerpt = wearableExcerpt(item);
    const original = root.querySelector<HTMLElement>('[data-section-kind="overview"]:not(.entry-catalog) .detail-description');
    if (excerpt && original?.textContent?.replace(/[\r\n]/g, "").includes(excerpt)) {
      const jump = button(scope === "conditional" ? "查看触发条件" : "查看其他效果", () => {
        const section = original.closest<HTMLElement>(".detail-section") ?? original;
        const chapter = [...root.querySelectorAll<HTMLButtonElement>(".detail-directory button[aria-controls]")]
          .find(link => link.getAttribute("aria-controls") === section.id);
        if (chapter) chapter.click();
        else focusSection(section);
      }, "text-link");
      jump.title = excerpt;
      effects.append(jump);
    }
  }
  if (effects.childElementCount) block.append(effects);
  const conflicts = conflictLinks(item, selected);
  if (conflicts) block.append(conflicts);
  return block;
}

export async function mountWearable(root: HTMLElement, { api, detail, signal, book, selected, tryOn }: Options) {
  if (signal.aborted || api.datasetId !== owner || (selected?.length && !selected.includes(owner))) return;
  const gear = equipment(detail);
  if (!gear) return;
  const registry = await book;
  const active = () => !signal.aborted && root.isConnected && api.datasetId === owner && permitted(registry);
  if (!active() || root.querySelector(".wearable-try")) return;
  const local = api.localReader?.();
  if (!local || local.datasetId !== owner) return;
  const armor = gear.kind === "armor";
  const id = detail.entry.entity_id;
  const control = button(armor ? t("试穿", "Try on") : t("试配", "Try on"), () => {
    if (active()) tryOn(id);
  }, "text-link wearable-try");
  const strip = !armor && root.querySelector<HTMLElement>(".entry-heading-text > .entry-scalar-strip");
  let insert: (node: HTMLElement) => void;
  if (strip) {
    const row = element("div", "wearable-strip");
    strip.replaceWith(row);
    row.append(strip, control);
    insert = block => row.after(block);
  } else {
    const section = root.querySelector<HTMLElement>('[data-section-kind="' + gear.kind + '"]');
    const controls = section?.querySelector(":scope > .detail-section__header .detail-section__controls");
    const grid = section?.querySelector(":scope > .mechanic-list > .mechanic-card > .detail-stat-grid");
    if (!controls || !grid) return;
    controls.prepend(control);
    insert = block => grid.after(block);
  }
  const results = await local.wearableEffects([id], detail.build_id, signal).catch(() => undefined);
  const item = results?.get(id);
  if (!active() || !item || item.entity_id !== id || item.entity_type !== detail.entry.entity_type
    || !validWearable(item, gear.stat, gear.slot)
    || (!gear.legacy && !gear.confirmed.some(ref => ref.revision === item.source_revision))) return;
  const scope = selected ?? [owner];
  const block = facts(root, item, scope);
  const catalog = () => active() && registry?.capabilities?.catalog === true;
  if (catalog() && typeof local.wearableOptions === "function") {
    const alternatives = wearableAlternatives({
      api: local, build: detail.build_id, item, stat: gear.stat, selected: scope, signal, active: catalog, tryOn,
    });
    if (alternatives) block.append(alternatives);
  }
  if (block.childElementCount) insert(block);
}
