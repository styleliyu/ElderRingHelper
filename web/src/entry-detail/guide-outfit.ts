import type { EntryDetailResponse } from "../api/types";
import { isEn, t } from "../i18n";
import { entryHash } from "../router";
import "./guide-outfit.css";

const slots = ["chest", "arms", "legs"] as const;

function node<K extends keyof HTMLElementTagNameMap>(tag: K, part: string, text?: string) {
  const element = document.createElement(tag);
  element.className = "guide-outfit__" + part;
  if (text) element.textContent = text;
  return element;
}

function hasName(value: unknown): value is string {
  return typeof value === "string" && !!value.trim();
}

function runes(amount: number): string {
  return amount.toLocaleString("en-US") + t(" 卢恩", " runes");
}

function checklist(key: string | null, ids: Set<string>) {
  let storage: Storage | null = null;
  const owned = new Set<string>();
  if (key) {
    try {
      storage = window.sessionStorage;
      const raw = storage.getItem(key);
      if (raw !== null) {
        let values: unknown;
        try { values = raw.length <= 2048 ? JSON.parse(raw) : null; }
        catch { values = null; }
        if (Array.isArray(values) && values.length > 0 && values.length <= ids.size
          && new Set(values).size === values.length && values.every(value => ids.has(value))) {
          for (const value of values) owned.add(value);
        } else storage.removeItem(key);
      }
    } catch { storage = null; }
  }

  function save() {
    if (!key || !storage) return;
    try {
      if (owned.size) storage.setItem(key, JSON.stringify([...owned]));
      else storage.removeItem(key);
    } catch {
      try { storage.removeItem(key); } catch { /* Storage is blocked. */ }
      storage = null;
    }
  }
  return { owned, save, available: () => !!storage };
}

export function guideOutfit(detail: EntryDetailResponse, dataset: string): HTMLElement | null {
  const outfit = detail.guide_outfit;
  const current = detail.entry.entity_id;
  if (dataset !== "onimusha-guide" || detail.entry.entity_type !== "armor" || !outfit
    || !Array.isArray(outfit.members) || outfit.members.length !== slots.length) return null;
  const ids = new Set<string>();
  let full = 0;
  for (const member of outfit.members) {
    if (!member || !hasName(member.entity_id) || !/^er:armor:onimusha-guide-[a-z0-9]+(?:-[a-z0-9]+)*$/.test(member.entity_id)
      || !hasName(member.name_zh) || !hasName(member.name_en)
      || !Number.isSafeInteger(member.unit_runes) || member.unit_runes <= 0) return null;
    ids.add(member.entity_id);
    full += member.unit_runes;
  }
  if (!ids.has(current) || ids.size !== slots.length || !Number.isSafeInteger(full)
    || !slots.every(slot => outfit.members.some(m => m.slot === slot))) return null;
  const { starting_class_zh: zh, starting_class_en: en } = outfit;
  if ((zh != null || en != null) && (!hasName(zh) || !hasName(en))) return null;

  // The same set may be opened from any of its three detail pages.
  const members = [...outfit.members].sort((a, b) => slots.indexOf(a.slot) - slots.indexOf(b.slot));
  const prices = [...ids].sort().map(id => [id, members.find(m => m.entity_id === id)!.unit_runes]);
  const key = hasName(detail.build_id) ? "elden-rag:guide-outfit:v1:" + JSON.stringify([
    dataset, detail.build_id, detail.data_version ?? null, prices,
  ]) : null;
  const state = checklist(key, ids);
  const section = document.createElement("section");
  section.className = "guide-outfit";
  section.lang = isEn() ? "en" : "zh-CN";
  const title = t("同阶三件套", "Matching armor pieces");
  section.setAttribute("aria-label", title);
  const header = node("div", "header");
  header.append(node("h3", "title", title));
  if (zh && en) header.append(node("span", "class", t(zh + "出身开局自带三件", en + " starts with all three pieces")));
  const list = node("ul", "list");
  const labels = { chest: t("身体", "Chest"), arms: t("手部", "Arms"), legs: t("腿部", "Legs") };
  const controls = members.map(member => {
    const { entity_id: id, slot, unit_runes: price } = member;
    const name = t(member.name_zh, member.name_en);
    const row = node("li", "row");
    row.dataset.outfitMember = id;
    row.dataset.slot = slot;
    const piece = node("div", "piece");
    piece.append(node("span", "slot", labels[slot]));
    if (id === current) {
      const active = node("span", "name", name);
      active.setAttribute("aria-current", "page");
      piece.append(active, node("small", "current", t("当前", "Current")));
    } else {
      const link = node("a", "name", name);
      link.href = entryHash(id);
      piece.append(link);
    }
    const toggle = node("label", "toggle");
    const input = node("input", "owned");
    input.type = "checkbox";
    input.checked = state.owned.has(id);
    input.setAttribute("aria-label", t("已有", "Owned") + " · " + name + " · " + labels[slot]);
    input.onchange = () => {
      if (input.checked) state.owned.add(id);
      else state.owned.delete(id);
      update(true);
    };
    toggle.append(input, t("已有", "Owned"));
    row.append(piece, node("span", "price", runes(price)), toggle);
    list.append(row);
    return input;
  });
  const footer = node("div", "footer");
  const costs = node("div", "costs");
  const remaining = node("strong", "remaining");
  remaining.setAttribute("role", "status");
  remaining.setAttribute("aria-atomic", "true");
  costs.append(remaining, node("span", "total", t("全套原价 ", "Full set · ") + runes(full)));
  const reset = node("button", "reset", t("清空勾选", "Clear checks"));
  reset.type = "button";
  reset.onclick = () => {
    state.owned.clear();
    for (const input of controls) input.checked = false;
    update(true);
    controls[0]?.focus({ preventScroll: true });
  };
  footer.append(costs, reset);
  const note = node("p", "note", t(
    "按各装备页列出的圆桌厅堂鬼武者商店单件原价估算。合计不代表可整套购买或享有套装折扣。",
    "Based on each item’s listed price at the Onimusha Shop in Roundtable Hold. No bundle or discount is assumed.",
  ));
  const notice = node("span", "notice");
  notice.setAttribute("aria-live", "polite");
  section.append(header, list, footer, note, notice);

  function update(save: boolean) {
    if (save) state.save();
    const missing = members.filter(m => !state.owned.has(m.entity_id));
    const count = missing.length;
    const cost = runes(missing.reduce((sum, member) => sum + member.unit_runes, 0));
    remaining.textContent = count
      ? t("还差 " + count + " 件 · 补齐 " + cost, count + " missing · " + cost + " to complete")
      : t("已集齐 · 补齐 " + cost, "Set complete · " + cost + " needed");
    reset.disabled = !state.owned.size;
    notice.textContent = !state.available() ? t("仅本页可用，刷新后不保留。", "Changes won’t survive a reload.")
      : !save && state.owned.size ? t("已恢复本标签页的勾选。", "Restored checked pieces for this tab.") : "";
  }
  update(false);
  return section;
}
