import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse, SkillData, WeaponDetailData } from "../api/types";
import { datasetRelease, isGuideDataset, isNameOnlyCatalog } from "../dataset-selection";
import { button, element, textLink } from "../dom";
import type { PanelHistory } from "../entry-reading";
import { isEn, localizeAffinity } from "../i18n";
import { entryHash } from "../router";
import { guideEquipment } from "./mod-equipment-guide";
import { modPanel, modTable, validRows, type Choose, type ModEquipmentData, type ModView } from "./mod-equipment-table";
import "./mod-equipment.css";

interface Options {
  api: ApiClient;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  book?: DatasetChoice | Promise<DatasetChoice | undefined>;
  views?: PanelHistory;
}

function weapon(detail: EntryDetailResponse, initial: EntryDetailResponse, release: string) {
  const id = initial.entry.entity_id;
  const kind = initial.entry.entity_type;
  const matches = detail.sections.filter(section => section.kind === "weapon");
  const section = matches[0];
  const data = section?.data as WeaponDetailData | undefined;
  const stat = data?.stats?.[0];
  if (detail.status !== "found" || detail.profile !== "local-full" || detail.build_id !== initial.build_id
    || detail.data_version !== initial.data_version || detail.entry.entity_id !== id || !/^er:weapon:\d+$/.test(id)
    || !["weapon", "shield"].includes(kind) || detail.entry.entity_type !== kind || detail.entry.detail_kind !== kind
    || matches.length !== 1 || !section || !["available", "partial"].includes(section.availability)
    || data?.equipment_type !== kind || data.detail_kind !== kind || data.stats?.length !== 1
    || stat?.projection_version !== "p10-equipment-v1" || stat.context !== "shared" || stat.game_version !== release
    || section.context?.game_version !== release || section.context.upgrade_level !== stat.upgrade_level
    || (section.context.affinity ?? null) !== (stat.affinity ?? null) || !Number.isSafeInteger(stat.upgrade_level)) return;
  const levels = data.available_upgrade_levels ?? [];
  const affinities = data.available_affinities ?? [];
  if (!levels.includes(stat.upgrade_level!) || !levels.every(n => Number.isSafeInteger(n) && n >= 0)
    || (affinities.length ? !stat.affinity || !affinities.includes(stat.affinity) : !!stat.affinity)
    || !affinities.every(key => typeof key === "string" && key.trim())
    || new Set(levels).size !== levels.length || new Set(affinities).size !== affinities.length) return;
  return { stat, levels, affinities };
}

function gameEquipment(
  host: HTMLElement, options: Options, owner: string, release: string, scope: string,
  alive: () => boolean, choose: Choose, state: ModView, remember: () => void,
) {
  const { api, detail, signal } = options;
  const initial = weapon(detail, detail, release);
  const section = host.querySelector<HTMLElement>('[data-section-kind="weapon"]');
  const area = section?.querySelector<HTMLDetailsElement>(".weapon-workshop");
  if (!initial || !area || !section || !api.modEquipment) return;
  const { levels, affinities } = initial;
  const compare = element("details", "workshop-extra mod-equipment");
  const body = element("div");
  compare.append(element("summary", undefined, affinities.length > 1 ? "质变与强化对照" : "强化对照"), body);
  const heading = modPanel(compare, state, "open", remember);
  area.append(compare);
  const original = (detail.sections.find(s => s.kind === "skill")?.data as SkillData | undefined)
    ?.active_slot?.default_skill?.entity_id;
  const card = host.querySelector<HTMLElement>('[data-section-kind="skill"] .skill-slot');
  const origin = element("div", "mod-skill-origin");
  origin.hidden = true;
  card?.before(origin);
  const name = area.querySelector<HTMLElement>(".workshop-ash");
  let active = initial.stat;
  let paint: ReturnType<typeof modTable> | undefined;
  let loading = false;
  const variant = () => !!active.affinity && active.affinity !== "standard";
  const current = () => alive() && area.isConnected && compare.isConnected && !compare.hidden;

  function show() {
    const result = paint?.(active);
    if (name) name.textContent = "";
    origin.replaceChildren();
    origin.hidden = true;
    if (paint && !result) {
      body.textContent = "此强化等级或质变暂无对照。";
      paint = undefined;
    }
    const skill = result?.slot?.default;
    if (!variant() || (skill && skill.entity_id === original)) return;
    if (skill && name) name.textContent = skill.name;
    if (!card) return;
    origin.hidden = false;
    if (skill) origin.append(localizeAffinity(active.affinity!) + " · ", textLink(entryHash(skill.entity_id), skill.name));
    origin.append(element("small", "muted", "下方为普通质变的战技"));
  }

  async function load() {
    if (!current() || paint || loading) return;
    loading = true;
    body.textContent = "正在查找装备…";
    try {
      const data = await api.modEquipment<ModEquipmentData>(detail.entry.entity_id, signal);
      if (!current()) return;
      if (data.dataset_id !== owner || data.entity_id !== detail.entry.entity_id || data.build_id !== detail.build_id
        || data.equipment_type !== detail.entry.entity_type || data.game_version !== release || data.context !== "shared"
        || !validRows(data, levels, affinities)) {
        body.textContent = "此版本暂无装备对照。";
        return;
      }
      paint = modTable(body, data, scope, (affinity, level) => {
        if (current() && compare.open && area?.open) choose(affinity, level);
      }, state, remember);
      show();
    } catch {
      if (current()) body.replaceChildren("暂时无法查看装备。", button("重试", () => {
        heading.focus({ preventScroll: true });
        void load();
      }, "text-link"));
    } finally {
      loading = false;
    }
  }
  compare.addEventListener("toggle", () => { if (compare.open) void load(); }, { signal });
  show();
  if (variant() || compare.open) void load();
  return (updated: EntryDetailResponse) => {
    const next = weapon(updated, detail, release);
    if (!alive() || !next) {
      compare.hidden = true;
      origin.hidden = true;
      if (name) name.textContent = "";
      return;
    }
    compare.hidden = false;
    active = next.stat;
    show();
    if (variant() || compare.open) void load();
  };
}

export function mountModEquipment(host: HTMLElement, options: Options) {
  const { api, detail, book, signal } = options;
  const owner = api.datasetId;
  if (!book || !owner || owner === "eldenring" || isEn() || signal.aborted || !detail.build_id
    || detail.status !== "found" || detail.profile !== "local-full"
    || !["available", "partial"].includes(detail.entry.availability)
    || !["weapon", "shield", "armor", "talisman"].includes(detail.entry.entity_type)) return;
  const local = api.localReader?.();
  if (!local || local.datasetId !== owner) return;
  let select: Choose | undefined;
  let update: ReturnType<typeof gameEquipment>;
  let latest = detail;
  void Promise.resolve(book).then(choice => {
    if (!choice) return;
    const release = datasetRelease(choice);
    const game = owner === "convergence" || owner === "the-hollow-throne";
    const alive = () => !signal.aborted && host.isConnected && api.datasetId === owner
      && choice.id === owner && choice.available && choice.release?.dataset === owner
      && choice.release.game === "eldenring" && !!release && choice.release.release === release
      && choice.capabilities?.catalog === true && choice.capabilities.detail === true && !isNameOnlyCatalog(choice)
      && (!game || choice.capabilities.entry_links === true);
    if (!alive()) return;
    const scope = JSON.stringify([owner, release, detail.build_id]);
    const state = { ...options.views?.read("modEquipment") };
    const remember = () => options.views?.write("modEquipment", state);
    if (game) {
      update = gameEquipment(host, options, owner, release, scope, alive,
        (affinity, level) => select?.(affinity, level), state, remember);
      if (latest !== detail) update?.(latest);
    } else if (isGuideDataset(choice)) {
      const facts = host.querySelector<HTMLElement>(".guide-profile .mod-fact-book");
      if (facts) guideEquipment(facts, detail, local, scope, signal, alive, state, remember);
    }
  }).catch(() => { /* Keep the original article and toolbar available. */ });
  return {
    onSelect(callback: Choose) { select = callback; },
    update(next: EntryDetailResponse) { latest = next; update?.(next); },
  };
}
