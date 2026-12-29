import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, SkillData } from "../api/types";
import { button, element } from "../dom";
import { displayEntryNames } from "../i18n";
import { handRequirements } from "../saved-loadout-requirements";
import { compatibleSkills } from "./skill-targets";
import { planQuery, requestedPlan, type WorkshopPlan } from "./workshop-plans";
import { workshopPicker } from "./workshop-picker";
import "./shield-ashes.css";

interface Options {
  api: ApiClient;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  linksAvailable?: Promise<boolean>;
  query?: URLSearchParams;
  onPlan?: (plan?: WorkshopPlan) => void;
}

function selection(detail: EntryDetailResponse, owner: EntryDetailResponse) {
  if (detail?.schema_version !== "entry-detail-v1" || detail.profile !== "local-full"
      || detail.status !== "found" || !detail.build_id || detail.build_id !== owner.build_id
      || detail.data_version !== owner.data_version || detail.mod_item || !Array.isArray(detail.sections)
      || ("dataset_id" in detail && detail.dataset_id !== "eldenring")
      || detail.entry?.entity_type !== "shield" || detail.entry.entity_id !== owner.entry.entity_id
      || !["available", "partial"].includes(detail.entry.availability)) return;
  const [section, duplicate] = detail.sections.filter(s => s.kind === "weapon");
  if (!section || duplicate || !["available", "partial"].includes(section.availability)) return;
  return handRequirements(detail, section);
}

function activeSlot(detail: EntryDetailResponse) {
  const section = detail.sections.find(s => s.kind === "skill");
  return (section?.data as SkillData | undefined)?.active_slot;
}

interface AshList {
  dataset_id: string;
  entity_id: string;
  build_id: string;
  affinity: string;
  upgrade_level: number;
  game_version: string;
  context: string;
  source_revision: string | null;
  skill_id: string | null;
  ashes: { id: string; skill_id: string }[] | null;
}

async function choices(api: ApiClient, owner: EntryDetailResponse, detail: EntryDetailResponse, signal: AbortSignal) {
  const hand = selection(detail, owner);
  const live = () => !signal.aborted && api.datasetId === "eldenring";
  if (!hand?.stat || !live() || !api.shieldAshes || !api.localReader?.()) return;
  const { id, affinity, level } = hand.config;
  const row = await api.shieldAshes(id, affinity, level, signal) as AshList | null;
  if (!live() || row?.dataset_id !== "eldenring" || row.entity_id !== id || row.build_id !== owner.build_id
      || row.affinity !== affinity || row.upgrade_level !== level || row.game_version !== "1.17.1"
      || row.context !== "shared" || typeof row.skill_id !== "string" || !/^er:skill:[1-9]\d{0,9}$/.test(row.skill_id)
      || typeof row.source_revision !== "string" || !/^sha256:[0-9a-f]{64}$/.test(row.source_revision)
      || !hand.stat.source_refs?.some(ref => ref.source_id === "local_regulation" && ref.game_version === row.game_version
        && ref.revision === row.source_revision && (ref.kind == null || ref.kind === "fact"))
      || !Array.isArray(row.ashes) || row.ashes.length > 116
      || row.ashes.some(ash => !ash || typeof ash.id !== "string" || !/^er:gem:[1-9]\d{0,9}$/.test(ash.id)
        || typeof ash.skill_id !== "string" || !/^er:skill:[1-9]\d{0,9}$/.test(ash.skill_id))
      || new Set(row.ashes.map(ash => ash.id)).size !== row.ashes.length
      || new Set(row.ashes.map(ash => ash.skill_id)).size !== row.ashes.length) return;
  // In-place upgrades only reload the shield section. The server verifies the
  // default slot across affinities before we reuse the original skill records.
  const defaults = activeSlot(owner)?.active_skill;
  const defaultId = row.skill_id;
  if (!defaults || !compatibleSkills(owner, [], defaultId)) return;
  const name = displayEntryNames(defaults.name_zh, defaults.name_en).primary;
  if (!name) return;
  const list = row.ashes.flatMap(ash => {
    const skill = compatibleSkills(owner, [ash.skill_id], defaultId)?.[0];
    if (!skill) return [];
    return [{ id: ash.id, title: displayEntryNames(skill.name_zh, skill.name_en).primary,
      note: skill.description?.replace(/^战技[：:].*\n/, "").trim() }];
  });
  return { name, list };
}

export { choices as shieldAshChoices };

export async function confirmShieldAsh(
  api: ApiClient, detail: EntryDetailResponse, plan: WorkshopPlan, signal: AbortSignal,
  onTitle?: (title: string) => void,
) {
  const hand = selection(detail, detail);
  if (!hand || hand.config.id !== plan.id || hand.config.level !== plan.level
      || hand.config.affinity !== plan.affinity || plan.coating || !plan.ash) return false;
  const result = await choices(api, detail, detail, signal);
  const selected = result?.list.find(ash => ash.id === plan.ash);
  if (!selected || signal.aborted || api.datasetId !== "eldenring") return false;
  onTitle?.(selected.title);
  return true;
}

export function mountShieldAshes(panel: HTMLElement, options: Options) {
  const { detail, signal, api, query } = options;
  const toolbar = panel.querySelector(".stat-toolbar") ?? panel;
  const summary = panel.querySelector(".workshop-ash");
  const area = element("div", "shield-ashes weapon-effects stat-toolbar__field");
  const initial = selection(detail, detail);
  const requested = initial && requestedPlan(query, detail.build_id, initial.config);
  let ash = requested?.ash ?? "";
  let invalid = !!requested?.coating || (!requested && !!(query?.has("setup") || query?.has("ash") || query?.has("coating")));
  let latest = detail;
  let ready: WorkshopPlan | undefined;
  let pending: AbortController | undefined;
  const live = () => !signal.aborted && api.datasetId === "eldenring" && panel.isConnected;
  const read = () => ready && live() ? { ...ready } : undefined;
  const pause = () => {
    pending?.abort();
    const task = pending = new AbortController();
    ready = undefined;
    area.inert = true;
    area.setAttribute("aria-busy", "true");
    if (live()) options.onPlan?.();
    return task;
  };
  const reset = () => {
    area.inert = false;
    area.removeAttribute("aria-busy");
    area.replaceChildren();
    if (summary) summary.textContent = "";
  };
  async function update(next: EntryDetailResponse, restore?: WorkshopPlan): Promise<void> {
    if (!live()) return;
    const task = pause();
    latest = next;
    const hand = selection(next, detail);
    if (!hand) {
      reset();
      area.remove();
      return;
    }
    const { config } = hand;
    if (restore) {
      invalid = restore.id !== config.id || restore.level !== config.level
        || restore.affinity !== config.affinity || !!restore.coating;
      ash = restore.ash;
    }
    const active = () => live() && !task.signal.aborted;
    const apply = (choice?: { id: string; title: string }) => {
      if (!active()) return;
      ash = choice?.id ?? "";
      ready = { ...config, ash, coating: "" };
      if (summary) summary.textContent = choice?.title ?? "";
      options.onPlan?.(read());
    };
    const allowed = await options.linksAvailable?.catch(() => false);
    if (!active()) return;
    const replaceable = activeSlot(detail)?.is_replaceable === true;
    const result = allowed && replaceable && !invalid
      ? await choices(api, detail, next, task.signal).catch(() => undefined) : undefined;
    if (!active()) return;
    const expanded = area.querySelector(".ash-picker[open]");
    reset();
    if (invalid || (ash && !result?.list.some(item => item.id === ash))) {
      const notice = element("div", "shield-ashes__notice", result && !invalid
        ? "当前配置无法使用此战灰。" : "无法确认原来的盾牌配置。");
      notice.role = "status";
      notice.append(button("使用自带战技", () => {
        if (!active()) return;
        invalid = false;
        ash = "";
        void update(next);
      }, "text-link"));
      if (!result && !invalid && allowed && replaceable) {
        notice.append(button("重试", () => { if (active()) void update(next); }, "text-link"));
      }
      area.append(notice);
    } else if (result?.list.length) {
      workshopPicker(area, "ash", "战灰", "自带 · " + result.name, result.list, ash, apply);
      if (expanded) area.querySelector("details")!.open = true;
    } else {
      apply();
      if (allowed && replaceable && !result) {
        area.append(button("重试", () => { if (active()) void update(next); }, "text-link"));
      }
    }
    if (!area.childElementCount) area.remove();
    else if (active() && !area.isConnected) toolbar.append(area);
  }
  function suspend() {
    const task = pause();
    return () => { if (!task.signal.aborted) void update(latest); };
  }
  signal.addEventListener("abort", () => {
    pending?.abort();
    reset();
    area.remove();
  }, { once: true });
  void update(detail);
  return { read, update, suspend, share() {
    const plan = read();
    return plan?.ash ? planQuery(plan, detail.build_id) : undefined;
  } };
}
