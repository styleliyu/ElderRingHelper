import { ApiClientError, type ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import { datasetRelease, datasetShortName, datasetVersion, isNameOnlyCatalog } from "./dataset-selection";
import { element as el } from "./dom";
import { fetchDetail, readingPairTitle, readingSide, sameEdition, sameSide } from "./entry-detail/reading-pairs";
import { internalGuideText } from "./entry-detail/source-links";
import { displayEntryNames } from "./i18n";
import {
  guideFact, hasModMechanics, mechanicNoteQuery, modMechanicNote, modMechanicRows, ownsModMechanic, type MechanicPage,
} from "./mod-mechanics";
import {
  extendMechanicIndex, matchesMechanicName, normalizedMechanicName, type MechanicIndex, type MechanicTitle,
} from "./mod-mechanics-directory";
import { modReadingPicker, type ModReadingOption } from "./mod-reading-picker";
import { entryHash, selectionHref } from "./router";
import { playerName, playerText } from "./search/player-display";
import "./mod-mechanic-pair.css";

export function eligibleMechanicBook(book: DatasetChoice) {
  return book.available && hasModMechanics(book.id) && !isNameOnlyCatalog(book)
    && book.capabilities?.catalog !== false && book.capabilities?.detail !== false
    && (!book.release || (book.release.dataset === book.id && book.release.game === "eldenring"
      && !!book.release.release?.trim()))
    && !!datasetRelease(book) && book.catalog_summary?.type_counts?.mechanic !== 0;
}

export type MechanicLibrary = {
  book: DatasetChoice;
  api: ApiClient;
  index: MechanicIndex;
  current: () => boolean;
  more: () => Promise<boolean>;
};

export async function mechanicLibrary(
  root: ApiClient, book: DatasetChoice, ids: string[], active: () => boolean, signal: AbortSignal,
): Promise<MechanicLibrary | undefined> {
  const owner = book.id;
  const api = root.forDataset(owner);
  const release = datasetRelease(book);
  const { version, scope } = book;
  const links = book.capabilities?.entry_links;
  const mentions = book.capabilities?.guide_mentions;
  const index: MechanicIndex = { build: "", rows: [], loaded: 0, total: 0, limited: false };
  const seen = new Set<string>();
  let changed = false;
  const current = () => !changed && !signal.aborted && active() && api.datasetId === owner && book.id === owner
    && ids.includes(owner) && eligibleMechanicBook(book) && datasetRelease(book) === release
    && version === book.version && scope === book.scope && links === book.capabilities?.entry_links
    && mentions === book.capabilities?.guide_mentions;
  async function nextPage() {
    if (!current()) return false;
    const offset = index.loaded;
    try {
      const page = await api.catalog<MechanicPage>({ types: ["mechanic"], scope: "all", offset, limit: 100 }, signal);
      if (!current()) return false;
      if (!page.build_id?.trim() || (page.dataset_id !== undefined && page.dataset_id !== owner)
        || (index.build && (page.build_id !== index.build || page.total !== index.total))) {
        changed = true;
        return false;
      }
      if (page.offset !== offset || !Array.isArray(page.items) || page.items.length > 100
        || !Number.isSafeInteger(page.total) || page.total < offset + page.items.length
        || (!page.items.length && offset < page.total)) return false;
      const titles = modMechanicRows(page, owner);
      const unique = new Set(titles.map(row => row.id));
      if (unique.size !== titles.length || titles.some(row => seen.has(row.id))) return false;
      const items = await api.entrySummaries([...unique], signal, page.build_id);
      if (!current()) return false;
      const rows: MechanicTitle[] = [];
      for (const row of titles) {
        const item = items.get(row.id);
        const name = playerName(row.name);
        if (!item || item.entity_id !== row.id || item.entity_type !== "mechanic" || playerName(item.name_zh) !== name
          || (owner.endsWith("-guide") && (!item.mod_item || item.subcategory !== "mod_guide"))) continue;
        const title = playerName(displayEntryNames(name, playerName(row.name_en)).primary);
        if (!title || internalGuideText(title)) continue;
        rows.push({
          id: row.id, name, title, readable: true, href: selectionHref(owner, ids, entryHash(row.id)),
          subcategory: item.subcategory, source: item.mod_item?.source_version,
        });
      }
      for (const id of unique) seen.add(id);
      index.build = page.build_id;
      index.total = page.total;
      index.loaded += page.items.length;
      index.limited ||= rows.length !== page.items.length || (page.type_unfiltered_total ?? 0) > page.total
        || (book.catalog_summary?.type_counts?.mechanic ?? 0) > page.total;
      index.rows.push(...rows);
      return true;
    } catch (error) {
      if (error instanceof ApiClientError && error.kind === "invalid-response") changed = true;
      return false;
    }
  }
  if (!await nextPage()) return;
  await extendMechanicIndex(index, current, nextPage, 1);
  // A filtered page may contain no Mod-owned rows even though later pages do.
  while (current() && !index.rows.length && index.loaded < index.total) {
    if (!await extendMechanicIndex(index, current, nextPage, 1)) break;
  }
  if (!current() || !index.rows.length) return;
  let pending: Promise<boolean> | undefined;
  function more() {
    pending ??= extendMechanicIndex(index, current, nextPage).finally(() => { pending = undefined; });
    return pending;
  }
  return { api, book, current, index, more };
}

type Choice = ModReadingOption & { row: MechanicTitle; edition?: string; evidence: string };

function visibleText(value: unknown) {
  const text = typeof value === "string" ? playerText(value) : "";
  return internalGuideText(text) ? "" : text;
}

// A manual pick can have just one visible field. The preset cards require both.
function gameEvidence(book: DatasetChoice, detail: EntryDetailResponse) {
  const section = detail.sections.find(item => item.kind === "mechanic");
  const data = section?.data;
  const release = datasetRelease(book);
  if (!section || section.availability !== "available" || section.context.context !== "shared"
    || !section.source_refs?.length || !data || data.dataset_id !== book.id || data.mode !== "standard"
    || (data.evidence_level !== "game_text" && data.evidence_level !== "game_param" && data.evidence_level !== "author_manual")
    || ![release, release.replace(/\/regulation-\d+$/, "")].includes(section.context.game_version ?? "")) return;
  const scope = Array.isArray(data.applies_to) ? data.applies_to.map(visibleText) : [];
  return {
    summary: visibleText(data.summary),
    condition: scope.length && scope.every(Boolean) ? "适用 · " + scope.join("、") : "",
  };
}

function verifiedChoice(book: DatasetChoice, row: MechanicTitle, detail: EntryDetailResponse): Choice | undefined {
  if (!eligibleMechanicBook(book) || !ownsModMechanic(book.id, row.id) || detail.entry.entity_id !== row.id
    || detail.entry.entity_type !== "mechanic" || detail.entry.availability !== "available"
    || detail.entry.subcategory !== row.subcategory || playerName(detail.entry.name_zh) !== row.name) return;
  const name = playerName(readingPairTitle(detail));
  const side = readingSide(book, detail, new URLSearchParams());
  if (!name || !side || side.query) return;
  const guide = book.id.endsWith("-guide");
  const note = modMechanicNote(detail, book, row.source) ?? (guide ? undefined : gameEvidence(book, detail));
  let condition = note?.condition;
  let edition: string | undefined;
  if (guide) {
    const facts = detail.mod_item?.facts;
    if (!Array.isArray(facts) || !detail.sections.some(s => s.kind === "overview" && s.availability === "available")) return;
    edition = facts.find(fact => fact.label_zh === "适用版本")?.value_zh.trim();
    if (row.source?.label_zh === "适用版本" && edition !== row.source.value_zh.trim()) return;
    condition ||= facts.filter(fact => /条件|要求|限制|适用范围|适用对象|时机|触发|操作|输入|负重/.test(fact.label_zh))
      .map(guideFact).find(Boolean);
  }
  const words = (value: string) => normalizedMechanicName(value).replace(/[\p{P}\p{S}]/gu, "");
  const titles = new Set([words(name), words(row.name), words(playerName(detail.entry.name_en))]);
  const hasContent = (text: string) => !!words(text) && !titles.has(words(text));
  const evidence = condition && hasContent(condition.split(" · ").slice(1).join(" ")) ? condition
    : note?.summary && hasContent(note.summary) ? note.summary : undefined;
  if (evidence) return { book, side, name, row, edition, evidence };
}

// The original home view is gone when the reading dialog calls this check.
function confirmPair(choices: Choice[]) {
  return (book: DatasetChoice, detail: EntryDetailResponse) => {
    const original = choices.find(item => item.side.dataset === book.id);
    if (!original || !sameEdition(original.side, book, detail)) return false;
    const actual = verifiedChoice(book, original.row, detail);
    return !!actual && actual.edition === original.edition && sameSide(original.side, actual.side);
  };
}

function libraryName(book: DatasetChoice) {
  return [datasetShortName(book), datasetVersion(book)].filter(Boolean).join(" · ");
}

function sideControls(label: string, initial: MechanicLibrary, libraries: MechanicLibrary[]) {
  const field = el("fieldset");
  const legend = el("legend", undefined, label);
  field.append(legend);
  const owner = el("select");
  owner.setAttribute("aria-label", label + "资料库");
  if (libraries.length > 2) {
    for (const library of libraries) {
      owner.append(new Option(libraryName(library.book), library.book.id, false, library === initial));
    }
    field.append(owner);
  } else {
    legend.textContent = label + " · " + libraryName(initial.book);
  }
  const input = el("input");
  input.type = "search";
  input.autocomplete = "off";
  input.maxLength = 200;
  input.placeholder = "搜机制名";
  input.setAttribute("aria-label", label + "机制名称");
  const entry = el("select");
  entry.setAttribute("aria-label", label + "机制");
  const fields = el("div", "mod-mechanic-pair__fields");
  fields.append(input, entry);
  const scope = el("small", "muted");
  const more = el("button", "button button--quiet", "继续读取目录");
  more.type = "button";
  const evidence = el("p");
  evidence.setAttribute("role", "status");
  field.append(fields, scope, more, evidence);
  return {
    field, owner, input, entry, more, scope, evidence, library: initial,
    selected: undefined as Choice | undefined, request: undefined as AbortController | undefined,
  };
}

type Controls = ReturnType<typeof sideControls>;

function listTitles(side: Controls) {
  const { library, entry, input, scope, more } = side;
  const { index } = library;
  const previous = entry.value;
  const query = normalizedMechanicName(input.value);
  const matches = library.current() ? index.rows.filter(row => matchesMechanicName(row, query)) : [];
  entry.replaceChildren(new Option(matches.length ? "选择机制（" + matches.length + "）" : "未找到匹配的机制", ""));
  for (const row of matches) entry.append(new Option(row.title, row.id, false, row.id === previous));
  entry.disabled = !matches.length;
  const partial = index.loaded < index.total;
  more.hidden = !partial || !library.current();
  scope.textContent = !library.current() ? "资料库已变化，请重新进入。"
    : partial ? "目录已读取 " + index.loaded + " / " + index.total + " 条，仅查找已载入部分。"
    : index.limited ? "仅列能核对的本库机制。" : "";
}

export function mechanicPair(
  api: ApiClient, ids: string[], available: MechanicLibrary[], current: () => boolean, signal: AbortSignal,
  toggle: (open: boolean) => void,
) {
  const libraries = available.filter(library => library.current() && library.index.rows.length);
  const [first, second] = libraries;
  if (!first || !second) return;
  const panel = el("details", "mod-mechanic-pair");
  panel.append(el("summary", undefined, "自选机制"));
  const sides = el("div", "mod-mechanic-pair__sides");
  const action = el("div", "mod-mechanic-pair__action");
  const left = sideControls("左侧", first, libraries);
  const right = sideControls("右侧", second, libraries);
  sides.append(left.field, right.field);
  panel.append(sides, action);
  const active = () => current() && panel.open;
  const bound = (side: Controls) => side.library.current()
    && (libraries.length === 2 || side.owner.value === side.library.book.id);
  const valid = (side: Controls, choice: Choice) => side.selected === choice && bound(side)
    && side.library.book === choice.book && side.entry.value === choice.side.id
    && choice.side.build === side.library.index.build && sameEdition(choice.side, choice.book);

  function reset(side: Controls) {
    side.request?.abort();
    side.request = undefined;
    side.selected = undefined;
    side.entry.value = "";
    side.evidence.textContent = "";
    action.replaceChildren();
  }

  function offer() {
    action.replaceChildren();
    const a = left.selected, b = right.selected;
    if (!a || !b || a.book.id === b.book.id) return;
    const ready = () => active() && valid(left, a) && valid(right, b);
    if (!ready()) return;
    const picker = modReadingPicker(api, ids, [a, b], ready, confirmPair([a, b]));
    if (!picker) return;
    const note = picker.querySelector("small");
    if (note) note.textContent = "手选机制，未确认对应关系。";
    action.append(picker);
  }

  async function choose(side: Controls) {
    const { library, entry } = side;
    const id = entry.value;
    reset(side);
    if (!active() || !bound(side)) return;
    const row = library.index.rows.find(item => item.id === id);
    if (!row) return;
    entry.value = id;
    const request = new AbortController();
    side.request = request;
    side.evidence.textContent = "正在核对该版本的说明…";
    try {
      const detail = await fetchDetail(library.api, library.book.id, id, request.signal, library.index.build,
        mechanicNoteQuery(library.book.id));
      if (!active() || side.request !== request || !bound(side) || side.entry.value !== id) return;
      const choice = verifiedChoice(library.book, row, detail);
      if (choice) {
        side.selected = choice;
        side.evidence.textContent = choice.evidence;
        offer();
      }
    } catch {
      // A missing or changed entry cannot be offered for reading.
    } finally {
      if (side.request === request && active()) {
        side.request = undefined;
        if (!side.selected) {
          side.entry.value = "";
          side.evidence.textContent = "未能核对同版条件或正文，请重新选择。";
        }
      }
    }
  }

  async function extend(side: Controls) {
    const library = side.library;
    if (!active() || !library.current() || library.index.loaded >= library.index.total) return;
    side.more.disabled = true;
    const completed = await library.more();
    if (!active() || library !== side.library) return;
    side.more.disabled = false;
    if (!library.current()) reset(side);
    listTitles(side);
    if (!completed && library.current()) side.scope.textContent += "其余条目暂未载入。";
  }

  function switchBook(side: Controls, other: Controls) {
    reset(side);
    const library = libraries.length === 2 ? side.library : libraries.find(item => item.book.id === side.owner.value);
    if (!active() || !library || library === other.library) {
      side.entry.replaceChildren();
      side.entry.disabled = true;
      return;
    }
    side.library = library;
    side.input.value = "";
    side.more.disabled = false;
    for (const option of other.owner.options) option.disabled = option.value === library.book.id;
    listTitles(side);
    void extend(side);
  }

  for (const side of [left, right]) {
    side.owner.onchange = () => switchBook(side, side === left ? right : left);
    side.input.oninput = () => { reset(side); listTitles(side); };
    side.entry.onchange = () => choose(side);
    side.more.onclick = () => extend(side);
  }
  const clear = () => { reset(left); reset(right); };
  signal.addEventListener("abort", clear, { once: true });
  panel.addEventListener("toggle", () => {
    if (!current()) return;
    toggle(panel.open);
    if (panel.open) {
      switchBook(left, right);
      switchBook(right, left);
    } else clear();
  }, { signal });
  return panel;
}
