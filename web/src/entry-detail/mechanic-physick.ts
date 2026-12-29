import type { EntryDetailResponse } from "../api/types";
import { displayEntryNames } from "../i18n";
import { entryHash } from "../router";
import type { CatalogResponse } from "../search/catalog";
import { element } from "./matrix-table";
import { sameEdition, type MechanicOptions } from "./mechanic-connections";
import { confirmsDescription } from "./mechanic-load";

type Page = CatalogResponse & { build_id?: string; dataset_id?: string };
type Tear = Page["items"][number];
const rule = "er:mechanic:vanilla-wondrous-physick";
const owner = "eldenring";
const mixing = "加入“灵药圣杯瓶”调配后，";

function matchesTear(detail: EntryDetailResponse, item: Tear, source: EntryDetailResponse) {
  const entry = detail.entry;
  return sameEdition(detail, source, item.id) && entry.availability === "available"
    && entry.entity_type === "item" && entry.detail_kind === "item" && entry.subcategory === "items.tears"
    && entry.name_zh === item.name && entry.name_en === item.name_en && confirmsDescription(detail, mixing);
}

function effect(detail: EntryDetailResponse) {
  // Keep the whole effect paragraph, including any restrictions following the benefit.
  const paragraphs = detail.entry.description?.split(/\r?\n\s*\r?\n/);
  const parts = paragraphs?.find(text => text.includes(mixing))?.split(mixing);
  return parts?.length === 2 ? parts[1]?.replace(/\s*\r?\n\s*/g, "").trim() : undefined;
}

function optionName(item: Tear, items: Tear[]) {
  const title = displayEntryNames(item.name, item.name_en).primary;
  const same = items.filter(row => displayEntryNames(row.name, row.name_en).primary === title);
  if (same.length === 1) return title;
  return title + " · " + (item.disambiguation_hint || "同名 " + (same.indexOf(item) + 1));
}

export async function physickPanel(options: MechanicOptions, origin?: EntryDetailResponse) {
  const { detail, signal, api } = options;
  const local = api.localReader?.();
  const active = () => !signal.aborted && api.datasetId === owner && local?.datasetId === owner;
  if (!local || !active() || !sameEdition(detail, detail, rule) || !(await options.linksAvailable) || !active()) return;
  const registry = await local.datasets(signal);
  const [book, duplicate] = registry.datasets.filter(item => item.id === owner);
  const caps = book?.capabilities;
  if (!active() || duplicate || !book?.available || book.mod_collection || book.scope === "overlay"
    || book.release?.dataset !== owner || book.release.game !== owner || book.release.release !== "1.17.1"
    || (book.version && book.version !== "1.17.1") || !caps?.detail || !caps.catalog || !caps.entry_links
    || caps.catalog_names_only) return;

  const page = await local.catalog<Page>({
    types: ["item"], subcategories: ["items.tears"], scope: "all", sort: "name_asc", offset: 0, limit: 100,
  }, signal);
  const { items } = page;
  if (!active() || (page.dataset_id != null && page.dataset_id !== owner) || page.build_id !== detail.build_id
    || page.offset !== 0 || page.scope_adjusted || (page.effective_scope && page.effective_scope !== "all")
    || !Array.isArray(items) || items.length !== page.total || items.length < 2 || items.length > 100
    || new Set(items.map(item => item.id)).size !== items.length || items.some(item => item.type !== "item"
      || item.mod_item || !/^er:goods:[1-9]\d{0,9}$/.test(item.id) || !item.name?.trim())) return;

  const panel = element("fieldset", undefined, "mechanic-links__mix");
  panel.append(element("legend", "选两块露滴看效果"));
  const choices = items.map(item => ({ item, title: optionName(item, items) }));
  const halves = ["第一块露滴", "第二块露滴"].map(label => {
    const holder = element("div");
    const picker = element("select");
    picker.setAttribute("aria-label", label);
    picker.append(new Option("选择" + label, ""));
    for (const { item, title } of choices) picker.append(new Option(title, item.id));
    const output = element("div");
    output.setAttribute("aria-live", "polite");
    holder.append(picker, output);
    panel.append(holder);
    return { picker, output, request: undefined as AbortController | undefined };
  });
  const notice = element("small", "只列各自的效果，叠加情况以游戏为准。", "muted");
  notice.hidden = true;
  panel.append(notice);
  signal.addEventListener("abort", () => halves.forEach(side => side.request?.abort()), { once: true });

  async function select(side: typeof halves[number]) {
    side.request?.abort();
    const { picker, output } = side;
    output.replaceChildren();
    for (const other of halves) {
      if (side === other) continue;
      for (const option of other.picker.options) option.disabled = !!option.value && option.value === picker.value;
    }
    notice.hidden = !halves.every(half => half.picker.value);
    const item = items.find(row => row.id === picker.value);
    if (!item || !active() || halves.some(other => other !== side && other.picker.value === item.id)) return;
    const request = side.request = new AbortController();
    const current = () => active() && !request.signal.aborted && picker.value === item.id;
    const from = origin?.entry.entity_id === item.id ? origin : undefined;
    try {
      const selected = from ?? await local!.entryDetail<EntryDetailResponse>(
        item.id, new URLSearchParams({ include: "overview", context: "shared" }), request.signal,
      );
      if (!current()) return;
      if (matchesTear(selected, item, detail)) {
        const body = effect(selected);
        const link = element("a", "查看词条", "text-link");
        link.href = entryHash(item.id) + "?anchor=section-overview";
        if (body) output.append(element("p", body));
        output.append(link);
        return;
      }
    } catch { /* Leave the other selection intact. */ }
    if (current()) output.textContent = "暂时无法读取这块露滴的效果。";
  }
  for (const half of halves) half.picker.onchange = () => { void select(half); };
  const first = halves[0]!;
  if (origin && items.some(row => row.id === origin.entry.entity_id && matchesTear(origin, row, detail))) {
    first.picker.value = origin.entry.entity_id;
    await select(first);
  }
  if (active()) return panel;
}
