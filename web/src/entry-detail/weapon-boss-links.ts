import type { ApiClient } from "../api/client";
import type { DetailStat, EntryDetailResponse } from "../api/types";
import { matrixFields } from "../api/weapon-matrix";
import { element, textLink } from "../dom";
import { MECHANIC_LABELS_ZH } from "../i18n";
import { datasetHref, entryHash, selectionHref } from "../router";
import { configLabel, currentConfig, fromArticle } from "./mechanic-configuration";
import type { WorkshopSelection } from "./workshop-affinities";
import { planQuery, requestedPlan, type WorkshopPlan } from "./workshop-plans";
import "./weapon-boss-links.css";

interface Options {
  api: Pick<ApiClient, "datasetId">;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  selected?: readonly string[];
}

type ConfirmedWeapon = Pick<WorkshopSelection, "config" | "stat" | "revision">;
type UpdateLinks = (state?: ConfirmedWeapon, plan?: WorkshopPlan) => void;
const weaponId = /^er:weapon:[1-9]\d{0,9}$/;
const buildId = /^[A-Za-z0-9._-]{1,96}$/;

function fieldsFor(stat: DetailStat) {
  const fields = new Map<string, string>();
  const omitted = stat.not_applicable_fields ?? [];
  if (!Array.isArray(omitted)) return fields;
  function add(group: "attack_power" | "status_buildup", keys: readonly string[], suffix: string) {
    const values = stat[group];
    if (!values || Array.isArray(values) || omitted.includes(group)) return;
    for (const key of keys) {
      const value = values[key];
      if (typeof value === "number" && Number.isFinite(value) && value > 0 && !omitted.includes(group + "." + key)) {
        fields.set(key, MECHANIC_LABELS_ZH[key] + suffix);
      }
    }
  }
  add("attack_power", ["magic", "fire", "lightning", "holy"], "减免");
  add("status_buildup", matrixFields.status_buildup, "初始阈值");
  return fields;
}

function originQuery(plan: WorkshopPlan, build: string) {
  const params = new URLSearchParams({ from_weapon: plan.id });
  for (const [key, value] of planQuery(plan, build)) params.set("from_" + key, value);
  return params;
}

export function weaponBossReturn(query: URLSearchParams, build: string) {
  if (!build || !buildId.test(build) || query.getAll("from_weapon").length !== 1) return;
  const config = fromArticle(query);
  if (!config || !weaponId.test(config.id)) return;
  const saved = new URLSearchParams();
  for (const key of ["setup", "affinity", "upgrade", "ash", "coating"]) {
    const values = query.getAll("from_" + key);
    if (values.length > 1) return;
    if (values.length) saved.set(key, values[0]!);
  }
  const plan = requestedPlan(saved, build, config);
  if (!plan) return;
  const target = planQuery(plan, build);
  target.set("context", "shared");
  target.set("anchor", "section-weapon");
  const href = datasetHref("eldenring", entryHash(config.id) + "?" + target);
  const link = textLink(href, "返回武器工坊 · " + configLabel(config), "text-link weapon-boss-return");
  return {
    link,
    save(params: URLSearchParams) {
      for (const [key, value] of originQuery(plan, build)) params.set(key, value);
    },
  };
}

function confirmedPlan(id: string, build: string, state: ConfirmedWeapon, plan?: WorkshopPlan) {
  const { stat, config, revision } = state;
  const current = currentConfig(id, stat);
  if (!current || stat.projection_version !== "p10-equipment-v1" || config.id !== id
    || config.affinity !== current.affinity || config.level !== current.level
    || !/^sha256:[a-f0-9]{64}$/.test(revision) || !stat.source_refs?.some(ref =>
      ref.source_id === "local_regulation" && (ref.kind == null || ref.kind === "fact")
      && ref.game_version === stat.game_version && ref.revision === revision)) return;
  if (!plan) return { ...current, ash: "", coating: "" };
  if (plan.id !== current.id) return;
  return requestedPlan(planQuery(plan, build), build, current);
}

export function mountWeaponBossLinks(root: HTMLElement, { api, detail, signal, selected }: Options): UpdateLinks {
  const { entry, build_id: build } = detail;
  const host = root.querySelector<HTMLElement>('[data-section-kind="weapon"]');
  if (!host || signal.aborted || api.datasetId !== "eldenring" || detail.profile !== "local-full" || detail.mod_item
    || !build || !buildId.test(build) || !detail.data_version || !weaponId.test(entry.entity_id)
    || entry.entity_type !== "weapon" || entry.detail_kind !== "weapon") return () => {};

  const area = element("div", "weapon-boss-links");
  const select = element("select");
  select.setAttribute("aria-label", "按武器基础值选择首领抗性");
  const link = element("a", "text-link");
  const note = element("small", undefined, "依据武器基础值，不含属性补正、附魔与法术效果。");
  area.append(select, link, note);
  const clear = () => {
    area.remove();
    link.removeAttribute("href");
    select.onchange = null;
  };
  signal.addEventListener("abort", clear, { once: true });
  link.onclick = event => {
    if (signal.aborted || api.datasetId !== "eldenring" || host.getAttribute("aria-busy") === "true") event.preventDefault();
  };

  // The workshop confirms the member and revision before emitting this state.
  // Its preview may contain scaling or a coating, so only read the original stat.
  return (state, plan) => {
    if (!state || signal.aborted || api.datasetId !== "eldenring") return clear();
    const verified = confirmedPlan(entry.entity_id, build, state, plan);
    const body = host.querySelector(":scope > .mechanic-list");
    if (!verified || !body) return clear();
    const fields = fieldsFor(state.stat);
    if (!fields.size) return clear();
    const previous = select.value;
    select.replaceChildren(...Array.from(fields, ([key, label]) => new Option(label, key)));
    if (fields.has(previous)) select.value = previous;
    select.hidden = fields.size === 1;
    const update = () => {
      const label = fields.get(select.value);
      if (!label) return clear();
      const query = originQuery(verified, build);
      query.set("field", select.value);
      link.href = selectionHref("eldenring", [...(selected ?? ["eldenring"])], "#/boss-resistances?" + query);
      link.textContent = select.hidden ? "查首领" + label : "查首领抗性表";
      link.setAttribute("aria-label", [link.textContent, !select.hidden && label, configLabel(verified)].filter(Boolean).join(" · "));
    };
    select.onchange = update;
    update();
    if (area.parentElement !== host) body.after(area);
  };
}
