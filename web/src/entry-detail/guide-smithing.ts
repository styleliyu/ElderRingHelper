import { componentElement } from "../dom";
import type { EntryDetailResponse, GuideSmithing } from "../api/types";
import { isEn, t } from "../i18n";
import { entryHash } from "../router";
import "./guide-smithing.css";

type Tier = GuideSmithing["tiers"][number];
type Track = Tier["track"];
type Plan = { from: number; to: number };
type Draft = { track: Track; plans: Record<Track, Plan>; owned: Record<string, number> };
const GUIDE = "er:mechanic:reforged-guide-armament-upgrading";
const HEWG = "er:npc:reforged-guide-smithing-master-hewg";
const SOURCE = "https://err.fandom.com/wiki/Armament_Upgrading";

const node = componentElement("guide-smithing");

function material(tier: Tier): string {
  const somber = tier.track === "somber";
  if (tier.requires_elden_beast) return somber
    ? t("古龙岩失色锻造石", "Somber Ancient Dragon Smithing Stone")
    : t("古龙岩锻造石", "Ancient Dragon Smithing Stone");
  const n = tier.entity_id.split("-").at(-1);
  return somber ? t(`失色锻造石【${n}】`, `Somber Smithing Stone [${n}]`) : t(`锻造石【${n}】`, `Smithing Stone [${n}]`);
}

// A partial or mixed price sheet would make a plausible but incorrect total.
function checkedTracks(data: GuideSmithing) {
  if (data.guide_id !== GUIDE || data.source_url !== SOURCE || typeof data.revision !== "string"
    || !data.revision.trim() || !Array.isArray(data.tiers) || data.tiers.length !== 19) return null;
  const tracks = {
    regular: data.tiers.filter(tier => tier?.track === "regular"),
    somber: data.tiers.filter(tier => tier?.track === "somber"),
  };
  for (const track of ["regular", "somber"] as const) {
    const tiers = tracks[track];
    const span = track === "regular" ? 3 : 1;
    if (tiers.length !== (track === "regular" ? 9 : 10)) return null;
    let total = 0;
    for (const [index, tier] of tiers.entries()) {
      const ancient = index === tiers.length - 1;
      const slug = ancient ? "ancient-dragon-smithing-stone" : "smithing-stone-" + (index + 1);
      const id = "er:material:reforged-guide-" + (track === "somber" ? "somber-" : "") + slug;
      if (tier.entity_id !== id || tier.requires_elden_beast !== ancient || tier.first_level !== index * span + 1
        || tier.last_level !== (ancient ? tier.first_level : (index + 1) * span)
        || !Number.isSafeInteger(tier.per_level) || tier.per_level <= 0
        || !Number.isSafeInteger(tier.unit_runes) || tier.unit_runes <= 0) return null;
      total += (tier.last_level - tier.first_level + 1) * tier.per_level * tier.unit_runes;
      if (!Number.isSafeInteger(total)) return null;
    }
  }
  return tracks;
}

function selectField(parent: HTMLElement, field: string, label: string) {
  const wrapper = node("label", "field", label);
  const control = node("select", field);
  wrapper.append(control);
  parent.append(wrapper);
  return control;
}

function readDraft(raw: string, tracks: Record<Track, Tier[]>): Draft | null {
  if (raw.length > 4096) return null;
  try {
    const { track, plans, owned } = JSON.parse(raw) as Draft;
    if ((track !== "regular" && track !== "somber") || !owned || typeof owned !== "object" || Array.isArray(owned)) return null;
    for (const key of ["regular", "somber"] as const) {
      const plan = plans?.[key];
      if (!plan || !Number.isSafeInteger(plan.from) || !Number.isSafeInteger(plan.to)
        || plan.from < 0 || plan.from > plan.to || plan.to > tracks[key].at(-1)!.last_level) return null;
    }
    const materials = new Set([...tracks.regular, ...tracks.somber].map(tier => tier.entity_id));
    for (const [id, amount] of Object.entries(owned)) {
      if (!materials.has(id) || !Number.isSafeInteger(amount) || amount < 0) return null;
    }
    return { track, plans, owned };
  } catch { return null; }
}

function validQuantity(input: HTMLInputElement): boolean {
  return !input.validity.badInput && /^\d*$/.test(input.value) && Number.isSafeInteger(Number(input.value));
}

function build(holder: HTMLElement, data: GuideSmithing, tracks: Record<Track, Tier[]>, currentId: string, key: string | null) {
  const format = new Intl.NumberFormat(isEn() ? "en-US" : "zh-CN");
  const startingTier = data.tiers.find(tier => tier.entity_id === currentId);
  const initialTrack = startingTier?.track ?? "regular";
  const defaults = {
    regular: { from: 0, to: tracks.regular.at(-1)!.last_level },
    somber: { from: 0, to: tracks.somber.at(-1)!.last_level },
  };
  if (startingTier) defaults[startingTier.track] = { from: startingTier.first_level - 1, to: startingTier.last_level };
  let restored: Draft | null = null;
  let storage: Storage | null = null;
  try {
    if (key) {
      storage = window.sessionStorage;
      const raw = storage.getItem(key);
      if (raw !== null) {
        restored = readDraft(raw, tracks);
        if (!restored) storage.removeItem(key);
      }
    }
  } catch { storage = null; }
  const freshPlans = () => ({ regular: { ...defaults.regular }, somber: { ...defaults.somber } });
  let plans = restored?.plans ?? freshPlans();
  const owned = new Map<string, number>(Object.entries(restored?.owned ?? {}));
  const controls = node("div", "controls");
  const route = selectField(controls, "track", t("强化路线", "Track"));
  route.add(new Option(t("普通武器", "Regular"), "regular"));
  route.add(new Option(t("失色武器", "Somber"), "somber"));
  route.value = restored?.track ?? initialTrack;
  const current = selectField(controls, "current", t("当前等级", "Current"));
  const target = selectField(controls, "target", t("目标等级", "Target"));
  const bar = node("div", "bar");
  const totals = node("div", "totals");
  totals.setAttribute("role", "status");
  totals.setAttribute("aria-atomic", "true");
  const clear = node("button", "clear", t("清空已有", "Clear owned"));
  clear.type = "button";
  clear.title = t("清空这条路线的已有材料数量", "Clear owned amounts for this track");
  bar.append(totals, clear);

  const session = node("div", "session");
  const hint = node("span", "hint");
  hint.setAttribute("aria-live", "polite");
  const reset = node("button", "reset", t("重置预算", "Reset budget"));
  reset.type = "button";
  reset.title = t("恢复本词条的初始等级，清空两条路线的已有材料", "Reset both tracks and owned amounts for this entry");
  session.append(hint, reset);
  const showSession = (changed: boolean, message: string) => {
    session.hidden = !changed && !!storage;
    reset.hidden = !changed;
    const text = session.hidden ? "" : storage ? message : t("仅本页可用，刷新后不保留。", "Changes won’t survive a reload.");
    if (hint.textContent !== text) hint.textContent = text;
  };
  showSession(!!restored, t("已恢复本标签页的强化预算。", "Restored the upgrade budget for this tab."));
  function remember() {
    const changed = owned.size > 0 || route.value !== initialTrack || (["regular", "somber"] as const).some(track =>
      plans[track].from !== defaults[track].from || plans[track].to !== defaults[track].to);
    if (key && storage) {
      try {
        if (changed) storage.setItem(key, JSON.stringify({ track: route.value, plans, owned: Object.fromEntries(owned) }));
        else storage.removeItem(key);
      } catch {
        if (changed) {
          try { storage.removeItem(key); } catch { /* Storage is blocked. */ }
        }
        storage = null;
      }
    }
    showSession(changed, t("已暂存到本标签页", "Saved in this tab"));
  }

  const table = node("table", "table");
  table.setAttribute("aria-label", t("各阶强化材料与补购费用", "Materials and purchase costs by tier"));
  const header = table.createTHead().insertRow();
  const labels = [t("强化材料", "Material"), t("需要", "Need"), t("已有", "Owned"), t("缺少", "Buy"), t("卢恩", "Runes")];
  for (const title of labels) {
    const heading = node("th", "column", title);
    heading.scope = "col";
    header.append(heading);
  }
  const body = table.createTBody();
  const note = node("p", "note");
  const vendor = node("a", "link", t("铁匠修古", "Smithing Master Hewg"));
  vendor.href = entryHash(HEWG);
  note.append(currentId === HEWG ? vendor.textContent! : vendor,
    t("在任意同路线武器完成对应阶强化后才无限供应该阶锻造石。两种古龙岩石都需击败艾尔登之兽后才能无限购买。",
      " offers unlimited stones after any weapon on that track completes the tier. Both ancient dragon stones require defeating the Elden Beast for unlimited stock."));
  const source = node("a", "link", "ERR Wiki · " + data.revision + " ↗");
  source.href = data.source_url;
  source.target = "_blank";
  source.rel = "noopener noreferrer";
  const prices = node("p", "note", t("按修古原价估算，不含折扣或额外费用。", "Hewg’s prices only. Other vendors, discounts and fees are excluded."));
  const reference = node("details", "note");
  reference.append(node("summary", "summary", t("来源", "Source")), source);
  holder.append(controls, bar, session, table, note, prices, reference);

  function render() {
    const track = route.value === "somber" ? "somber" : "regular";
    const plan = plans[track];
    body.replaceChildren();
    const rows: {
      tier: Tier; input: HTMLInputElement; quantity: number; missing: HTMLTableCellElement; cost: HTMLTableCellElement;
    }[] = [];
    for (const tier of tracks[track]) {
      const first = Math.max(tier.first_level, plan.from + 1);
      const last = Math.min(tier.last_level, plan.to);
      if (first > last) continue;
      const quantity = (last - first + 1) * tier.per_level;
      const name = material(tier);
      const line = body.insertRow();
      const stone = node("th", "stone");
      stone.scope = "row";
      const link = node("a", "link", name);
      link.href = entryHash(tier.entity_id);
      const range = first === last ? "+" + first : `+${first}–+${last}`;
      const price = format.format(tier.unit_runes);
      stone.append(tier.entity_id === currentId ? name : link,
        node("small", "range", range + " · " + t(`每块 ${price}`, `${price} each`)));
      line.append(stone);
      const input = node("input", "owned");
      input.type = "number";
      input.inputMode = "numeric";
      input.min = "0";
      input.step = "1";
      input.placeholder = "0";
      input.value = String(owned.get(tier.entity_id) ?? "");
      input.setAttribute("aria-label", t(`已有${name}数量`, `${name} owned`));
      line.insertCell().textContent = String(quantity);
      line.insertCell().append(input);
      const missing = line.insertCell();
      const cost = line.insertCell();
      for (const cell of Array.from(line.cells).slice(1)) cell.dataset.label = labels[cell.cellIndex];
      rows.push({ tier, input, quantity, missing, cost });
    }
    table.hidden = !rows.length;
    const update = () => {
      let need = 0, buy = 0, runes = 0, invalid = false;
      for (const { tier, input, quantity, missing, cost } of rows) {
        const amount = Number(input.value);
        const valid = validQuantity(input);
        input.setAttribute("aria-invalid", String(!valid));
        const gap = Math.max(0, quantity - amount);
        missing.textContent = valid ? String(gap) : "—";
        cost.textContent = valid ? format.format(gap * tier.unit_runes) : "—";
        invalid ||= !valid;
        need += quantity;
        buy += gap;
        runes += gap * tier.unit_runes;
      }
      clear.disabled = !invalid && !tracks[track].some(tier => owned.has(tier.entity_id));
      totals.classList.toggle("is-invalid", invalid);
      if (invalid) totals.textContent = t("已有数量请填 0 或正整数。", "Enter whole numbers of zero or more.");
      else if (!need) totals.textContent = t("已达到目标等级，无需材料。", "Target reached. No stones needed.");
      else {
        const price = format.format(runes);
        totals.replaceChildren(node("strong", "price", t(`补购约 ${price} 卢恩`, `Estimated cost · ${price} runes`)),
          node("span", "quantity", t(`共需 ${need} 块 · 缺 ${buy} 块`, `Need ${need} · Buy ${buy}`)));
      }
    };
    for (const { input, tier } of rows) input.oninput = () => {
      if (validQuantity(input)) {
        if (input.value) owned.set(tier.entity_id, Number(input.value));
        else owned.delete(tier.entity_id);
        remember();
      }
      update();
    };
    clear.onclick = () => {
      for (const tier of tracks[track]) owned.delete(tier.entity_id);
      for (const { input } of rows) input.value = "";
      if (document.activeElement === clear) (rows[0]?.input ?? route).focus();
      remember();
      update();
    };
    update();
  }

  function chooseTrack() {
    const track = route.value === "somber" ? "somber" : "regular";
    const plan = plans[track];
    const max = tracks[track].at(-1)!.last_level;
    current.replaceChildren();
    for (let level = 0; level <= max; level++) current.add(new Option("+" + level, String(level)));
    current.value = String(plan.from);
    const chooseCurrent = () => {
      plan.from = Number(current.value);
      plan.to = Math.max(plan.from, plan.to);
      target.replaceChildren();
      for (let level = plan.from; level <= max; level++) target.add(new Option("+" + level, String(level)));
      target.value = String(plan.to);
      render();
    };
    current.onchange = () => { chooseCurrent(); remember(); };
    target.onchange = () => { plan.to = Number(target.value); render(); remember(); };
    chooseCurrent();
  }
  route.onchange = () => { chooseTrack(); remember(); };
  reset.onclick = () => {
    owned.clear();
    plans = freshPlans();
    route.value = initialTrack;
    chooseTrack();
    remember();
    route.focus({ preventScroll: true });
  };
  chooseTrack();
}

export function guideSmithing(detail: EntryDetailResponse, dataset: string): HTMLElement | null {
  const data = detail.guide_smithing;
  if (dataset !== "reforged-guide" || !data) return null;
  const tracks = checkedTracks(data);
  if (!tracks) return null;
  const id = detail.entry.entity_id;
  if (id !== GUIDE && id !== HEWG && !data.tiers.some(tier => tier.entity_id === id)) return null;
  if (id.split(":")[1] !== detail.entry.entity_type) return null;
  const holder = document.createElement("details");
  const key = typeof detail.build_id === "string" && detail.build_id.trim()
    ? "elden-rag:guide-smithing:v1:" + JSON.stringify([dataset, detail.build_id, detail.data_version ?? null,
      data.source_url, data.revision, id])
    : null;
  holder.className = "guide-smithing";
  holder.append(node("summary", "summary", t("武器强化预算", "Weapon upgrade budget")));
  holder.open = id === GUIDE;
  if (holder.open) build(holder, data, tracks, id, key);
  else holder.ontoggle = () => {
    if (!holder.open) return;
    holder.ontoggle = null;
    build(holder, data, tracks, id, key);
  };
  return holder;
}
