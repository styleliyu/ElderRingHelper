import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, GuideLink } from "../api/types";
import { attributes } from "../api/weapon-matrix";
import { button, element, textLink } from "../dom";
import { entryHash } from "../router";
import { verifiedGuideLinks } from "./guide-link-data";
import { modPoints, type Needs } from "./mod-equipment-points";
import { modPanel, type ModView } from "./mod-equipment-table";

const fields = new Set([
  "能力需求", "要求", "使用条件", "重量", "单件重量", "武器类型", "部位", "防具部位", "装备部位",
  "佩戴效果", "搭配限制", "叠加规则", "搭配", "特殊效果", "效果", "装备效果", "能力加成",
  "原配战技", "战技", "战灰", "战技消耗 FP", "消耗专注值", "切换方式", "形态", "强化", "强化材料",
  "宿命补正", "宿命质变范围", "宿命效果", "宿命属性", "宿命异常", "基础攻击力", "防御减伤率", "装备对应",
]);

function facts(detail: EntryDetailResponse) {
  const result = new Map<string, string>();
  const seen = new Set<string>();
  for (const fact of detail.mod_item?.facts ?? []) {
    const key = fact?.label_zh?.trim();
    if (!key || !fields.has(key)) continue;
    if (seen.has(key)) result.delete(key);
    else if (fact.value_zh?.trim() && fact.label_en?.trim() && fact.value_en?.trim()) result.set(key, fact.value_zh.trim());
    seen.add(key);
  }
  return result;
}

function reciprocal(other: EntryDetailResponse, current: EntryDetailResponse, owner: string, chosen: GuideLink) {
  if (other?.profile !== "local-full" || other.status !== "found" || other.build_id !== current.build_id
    || other.data_version !== current.data_version || other.entry.entity_type !== current.entry.entity_type
    || other.entry.entity_id !== chosen.entity_id || !["available", "partial"].includes(other.entry.availability)
    || !other.mod_item?.sources?.length) return false;
  return verifiedGuideLinks(other, owner).some(back => back.kind === chosen.kind && back.direction !== chosen.direction
    && back.entity_id === current.entry.entity_id && back.evidence_id === chosen.evidence_id
    && back.evidence_zh === chosen.evidence_zh && back.evidence_en === chosen.evidence_en
    && back.qualifier_zh === chosen.qualifier_zh && back.qualifier_en === chosen.qualifier_en);
}

function alongside(detail: EntryDetailResponse, other: EntryDetailResponse, edge: GuideLink) {
  const left = facts(detail);
  const right = facts(other);
  const box = element("div", "mod-side-by-side");
  const head = element("div", "mod-side-by-side__head");
  head.append(element("strong", undefined, detail.entry.name_zh || detail.entry.name_en || "当前装备"),
    textLink(entryHash(edge.entity_id), edge.name_zh));
  box.append(head);
  const shown = new Set<string>();
  for (const key of right.size ? fields : []) {
    const a = left.get(key);
    const b = right.get(key);
    if ((!a && !b) || a === b && key !== "搭配限制" && key !== "叠加规则") continue;
    const row = element("div");
    row.append(element("small", "muted", key), element("span", undefined, a ?? "—"), element("span", undefined, b ?? "—"));
    box.append(row);
    if (a) shown.add(a);
    if (b) shown.add(b);
  }
  if (!shown.has(edge.evidence_zh)) box.append(element("p", "muted", edge.evidence_zh));
  if (edge.qualifier_zh && !shown.has(edge.qualifier_zh)) box.append(element("p", "muted", edge.qualifier_zh));
  return box;
}

export function guideEquipment(
  host: HTMLElement, detail: EntryDetailResponse, local: ApiClient, scope: string,
  signal: AbortSignal, alive: () => boolean, state: ModView, remember: () => void,
) {
  const owner = local.datasetId;
  const type = detail.entry.entity_type;
  if (!detail.entry.entity_id.startsWith("er:" + type + ":" + owner + "-")
    || !detail.mod_item?.sources?.length || !detail.mod_item.facts?.length) return;
  const known = facts(detail);
  if (known.has("能力需求") || known.has("要求")) {
    const needs: Needs = {};
    for (const key of attributes) {
      const n = detail.mod_stats?.["requirements." + key];
      if (n !== undefined && Number.isSafeInteger(n) && n >= 0) needs[key] = n;
    }
    const controls = modPoints(scope, [needs], () => controls?.update(needs));
    if (controls) {
      modPanel(controls.root, state, "points", remember);
      controls.update(needs);
      host.before(controls.root);
    }
  }
  const pairs = new Map<string, GuideLink>();
  for (const link of verifiedGuideLinks(detail, owner)) {
    if (link.kind !== "related" || link.entity_type !== type) continue;
    if (!pairs.has(link.entity_id) || link.direction === "outgoing") pairs.set(link.entity_id, link);
  }
  if (!pairs.size || !known.size) return;
  const panel = element("details", "workshop-extra mod-guide-equipment");
  panel.append(element("summary", undefined, type === "talisman" ? "对照关联护符" : "对照关联装备"));
  const heading = modPanel(panel, state, "open", remember);
  const select = element("select", "text-select");
  select.setAttribute("aria-label", "选择对照装备");
  for (const edge of pairs.values()) select.add(new Option(edge.name_zh, edge.entity_id));
  if (state.related && pairs.has(state.related)) select.value = state.related;
  if (pairs.size > 1) panel.append(select);
  const body = element("div");
  panel.append(body);
  let pending: AbortController | undefined;
  async function refresh() {
    pending?.abort();
    body.replaceChildren();
    const edge = pairs.get(select.value);
    if (!panel.open || !panel.isConnected || !edge || !alive()) return;
    const request = pending = new AbortController();
    const current = () => !request.signal.aborted && panel.open && panel.isConnected && alive();
    body.textContent = "正在查找装备…";
    try {
      const other = await local.entryDetail<EntryDetailResponse>(edge.entity_id, new URLSearchParams(), request.signal);
      if (!current()) return;
      if (reciprocal(other, detail, owner, edge)) body.replaceChildren(alongside(detail, other, edge));
      else body.textContent = "此版本暂无对照说明。";
    } catch {
      if (current()) body.replaceChildren("暂时无法查看关联装备。", button("重试", () => {
        (select.isConnected ? select : heading).focus({ preventScroll: true });
        void refresh();
      }, "text-link"));
    }
  }
  signal.addEventListener("abort", () => pending?.abort(), { once: true });
  panel.ontoggle = () => void refresh();
  select.onchange = () => {
    state.related = select.value;
    remember();
    void refresh();
  };
  host.after(panel);
}
