import type { ModItemFact } from "./api/types";
import { button, element as el, textLink, statusElement } from "./dom";
import type { MechanicTopic } from "./mod-mechanic-topics";
import { onSearchInput } from "./search/interaction";
import "./mod-mechanics-directory.css";

export type MechanicNote = { summary: string; condition: string; source: string; guideVersion?: string; terms?: string[] };
export type MechanicTitle = {
  id: string;
  name: string;
  title: string;
  href: string;
  readable: boolean;
  topic?: MechanicTopic;
  terms?: string[];
  subcategory?: string | null;
  source?: ModItemFact;
  edition?: string;
};
export type MechanicIndex = {
  build: string;
  total: number;
  loaded: number;
  rows: MechanicTitle[];
  limited: boolean;
};
type Options = {
  index: MechanicIndex;
  current: () => boolean;
  nextPage: () => Promise<boolean>;
  read: (row: MechanicTitle) => Promise<MechanicNote | undefined>;
  toggle: (open: boolean) => void;
  signal: AbortSignal;
  restore?: MechanicTitle;
  restorePosition?: () => void;
  subject?: HTMLSelectElement;
};

// Unsubmitted terms and scanned passages stay in this tab, scoped to the same directory build.
const views = new Map<string, {
  build: string; subject?: string; open: boolean; query: string; topic: string; top: number; notes: Map<string, MechanicNote>; scanned: boolean;
}>();

export function normalizedMechanicName(name: string) {
  return name.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
}

export function matchesMechanicName(row: MechanicTitle, query: string) {
  return !query || normalizedMechanicName(row.title).includes(query) || normalizedMechanicName(row.name).includes(query);
}

// Continue only from an accepted offset. A short or interrupted batch is never the whole directory.
export async function extendMechanicIndex(
  index: MechanicIndex, current: () => boolean, nextPage: () => Promise<boolean>, pages = 5,
) {
  for (let page = 0; page < pages && current() && index.loaded < index.total; page++) {
    const offset = index.loaded;
    if (!await nextPage() || index.loaded <= offset) return false;
  }
  return true;
}

function labels(row: MechanicTitle) {
  return row.topic?.labels ?? [row.topic?.label ?? "其他"];
}

// Keep non-title terms in the same passage. Two different tiers cannot jointly satisfy one query.
function matchedLine(row: MechanicTitle, note: MechanicNote | undefined, words: string[]) {
  const missing = words.filter(word => !matchesMechanicName(row, word));
  if (!missing.length) return "";
  if (!row.readable) return;
  const lines = [...(row.terms ?? [])];
  if (note) lines.push(note.summary, note.condition, ...(note.terms ?? []));
  return lines.find(line => {
    const text = normalizedMechanicName(line);
    return missing.every(word => text.includes(word));
  });
}

function excerpt(text: string, words: string[]) {
  const snippet = el("span", "mechanics-directory__hit");
  const lower = text.toLowerCase();
  const word = words.find(value => lower.includes(value));
  if (!word) {
    snippet.textContent = text.length <= 100 ? text : text.slice(0, 100) + "…";
    return snippet;
  }
  const at = lower.indexOf(word);
  const end = at + word.length;
  const start = Math.max(0, at - 32);
  const stop = Math.min(text.length, end + 60);
  snippet.append((start ? "…" : "") + text.slice(start, at), el("mark", undefined, text.slice(at, end)),
    text.slice(end, stop) + (stop < text.length ? "…" : ""));
  return snippet;
}

function titleRow(
  row: MechanicTitle, options: Options, panel: HTMLDetailsElement,
  line: string, words: string[], cached: MechanicNote | undefined, remember: (note: MechanicNote) => void,
) {
  const li = el("li");
  if (!row.readable) {
    li.append(textLink(row.href, row.title));
    return li;
  }
  const disclosure = el("details");
  const summary = el("summary", undefined, row.title);
  if (line) summary.append(excerpt(line, words));
  const body = el("div", "mechanics-directory__note");
  const loading = "正在读取说明…";
  const message = statusElement("p", undefined, row === options.restore ? loading : undefined);
  const link = textLink(row.href, "打开词条");
  link.setAttribute("aria-label", "打开词条 · " + row.title);
  body.append(message, link);
  disclosure.append(summary, body);
  li.append(disclosure);
  function show(note: MechanicNote) {
    disclosure.ontoggle = null;
    message.replaceChildren();
    for (const value of new Set([line, note.summary, note.condition].filter(Boolean))) {
      message.append(el("span", undefined, value));
    }
    message.append(el("small", "muted", note.source));
    link.textContent = "读原文";
    link.setAttribute("aria-label", "读原文 · " + row.title);
  }
  async function load() {
    const active = () => options.current() && panel.open && disclosure.open && panel.contains(li);
    if (!active()) return;
    if (cached) return show(cached);
    message.textContent = loading;
    const note = await options.read(row);
    if (!active()) return;
    if (note) {
      show(note);
      remember(note);
    } else {
      message.replaceChildren("暂未读到说明。", button("重试", () => {
        summary.focus({ preventScroll: true });
        void load();
      }, "button button--quiet"));
    }
    if (row === options.restore && document.activeElement === link) options.restorePosition?.();
  }
  // The home page measures the returning link before the first toggle event.
  if (cached && row === options.restore) show(cached);
  else disclosure.ontoggle = load;
  return li;
}

export function mechanicsLookup(options: Options) {
  const { current, index, nextPage, signal } = options;
  const panel = el("details", "mechanics-directory");
  const heading = el("summary", undefined, "查找本库机制");
  const fields = el("div", "mechanics-directory__fields");
  const input = el("input");
  input.type = "search";
  input.autocomplete = "off";
  input.maxLength = 200;
  input.enterKeyHint = "search";
  const topic = el("select");
  topic.setAttribute("aria-label", "按玩法筛选本库机制");
  fields.append(input);
  const status = el("div", "mechanics-directory__status");
  const count = statusElement("p", "muted");
  const search = el("button", "button button--quiet", "查说明");
  search.type = "button";
  search.title = "在本库机制的别名、说明与规则中查找";
  status.append(count, search);
  const list = el("ul", "mechanics-directory__list");
  const more = el("button", "button button--quiet", "继续读取目录");
  more.type = "button";
  panel.append(heading, fields, status, list, more);

  const active = () => current() && panel.open;
  const visit = location.hash.startsWith("#/home") ? (history.state?.p10Navigation ?? 0) + location.search : "";
  const saved = views.get(visit);
  const view = saved?.build === index.build ? saved : undefined;
  const subject = [...options.subject?.options ?? []].find(option => option.value === view?.subject);
  if (subject) subject.selected = true;
  const notes = new Map(view?.notes);
  const missing = new Set<string>();
  const displayed = new Map<string, HTMLLIElement>();
  let loading = false;
  let scanning = false;
  let scanned = view?.scanned ?? false;
  let generation = 0;
  let interrupted = false;
  let restore = options.restore;
  let query = view?.query ?? restore?.title ?? "";
  const scope = () => index.rows.filter(row => !topic.value || labels(row).includes(topic.value));

  function filter() {
    if (!active()) return;
    const words = [...new Set(query.trim().split(/\s+/u).map(normalizedMechanicName).filter(Boolean))];
    const rows = scope();
    const readable = rows.filter(row => row.readable);
    const readCount = readable.filter(row => notes.has(row.id)).length;
    const unavailable = readable.filter(row => missing.has(row.id)).length;
    const titles: { row: MechanicTitle; line: string }[] = [];
    const excerpts: typeof titles = [];
    for (const row of rows) {
      const line = matchedLine(row, notes.get(row.id), words);
      if (line !== undefined) (line ? excerpts : titles).push({ row, line });
    }
    const matches = [...titles, ...excerpts];
    // A new hit may precede an open row. Insert it without replacing that row or its focus.
    let cursor = list.firstElementChild;
    for (const { row, line } of matches) {
      let li = displayed.get(row.id);
      if (!li) {
        li = titleRow(row, options, panel, line, words, notes.get(row.id), note => {
          notes.set(row.id, note);
          missing.delete(row.id);
          filter();
        });
        displayed.set(row.id, li);
        list.insertBefore(li, cursor);
      }
      cursor = li.nextElementSibling;
      if (row === restore) {
        const disclosure = li.querySelector("details");
        if (disclosure) disclosure.open = true;
        restore = undefined;
      }
    }
    list.hidden = !matches.length;
    const info = words.length || topic.value ? ["匹配 " + matches.length + " 项"] : [];
    if (words.length && readable.length) {
      if (scanned) info.push("已查说明 " + readCount + "/" + readable.length);
      if (unavailable) info.push(unavailable + " 项未读到");
      if (readable.length < rows.length) info.push("部分仅查名称");
    }
    if (index.loaded < index.total) info.push("目录 " + index.loaded + "/" + index.total);
    if (interrupted) info.push("其余目录暂未载入");
    if (index.limited) info.push("仅列已核对的条目");
    count.textContent = info.join(" · ");
    status.hidden = !info.length;
    search.hidden = !words.length || !readable.length || (!scanning && readCount === readable.length);
    search.textContent = scanning ? "停止" : readCount + unavailable === readable.length ? "重试未读项"
      : scanned ? "继续查说明" : "查说明";
    list.setAttribute("aria-busy", String(loading || scanning));
  }

  function update() {
    if (!active()) return;
    const previous = topic.options.length ? topic.value : view?.topic;
    const groups = new Set(index.rows.flatMap(labels));
    if (groups.size >= 2) {
      topic.replaceChildren(new Option("全部玩法", ""));
      for (const label of groups) {
        topic.append(new Option(label, label, false, previous === label));
      }
      if (!fields.contains(topic)) fields.append(topic);
    }
    input.placeholder = index.rows.some(row => row.readable) ? "机制名或关键词" : "输入机制名称";
    input.title = "多个关键词用空格隔开";
    input.setAttribute("aria-label", input.placeholder);
    more.hidden = index.loaded >= index.total;
    more.disabled = loading;
    more.textContent = loading ? "正在读取目录…" : "继续读取目录";
    filter();
  }

  async function extend() {
    if (!active() || loading || index.loaded >= index.total) return;
    loading = true;
    interrupted = false;
    update();
    interrupted = !await extendMechanicIndex(index, active, nextPage);
    loading = false;
    update();
  }

  async function scan() {
    if (!active() || search.hidden) return;
    const run = ++generation;
    if (scanning) {
      scanning = false;
      filter();
      return;
    }
    const pending = scope().filter(row => row.readable && !notes.has(row.id));
    const unread = pending.filter(row => !missing.has(row.id));
    const batch = (unread.length ? unread : pending).slice(0, 24);
    scanning = scanned = true;
    filter();
    for (let start = 0; start < batch.length; start += 3) {
      const group = batch.slice(start, start + 3);
      const results = await Promise.all(group.map(row => options.read(row)));
      if (!active() || generation !== run) return;
      group.forEach((row, i) => {
        const note = results[i];
        if (!note) missing.add(row.id);
        else {
          notes.set(row.id, note);
          missing.delete(row.id);
        }
      });
      filter();
    }
    scanning = false;
    const focused = document.activeElement === search;
    filter();
    if (focused && search.hidden) {
      (list.querySelector<HTMLElement>("summary, a") ?? input).focus({ preventScroll: true });
    }
  }

  function reset() {
    generation++;
    scanning = scanned = false;
    displayed.clear();
    list.replaceChildren();
    list.scrollTop = 0;
    filter();
  }

  onSearchInput(input, () => {
    query = input.value;
    reset();
  }, signal);
  input.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing || scanning) return;
    event.preventDefault();
    void scan();
  }, { signal });
  topic.addEventListener("change", reset, { signal });
  search.addEventListener("click", scan, { signal });
  more.addEventListener("click", extend, { signal });
  if (visit) signal.addEventListener("abort", () => {
    views.set(visit, {
      build: index.build, subject: options.subject?.value, open: panel.open, query,
      topic: topic.value, top: list.scrollTop, notes, scanned,
    });
    if (views.size > 6) views.delete(views.keys().next().value!);
  }, { once: true });
  panel.addEventListener("toggle", event => {
    if (!current() || event.target !== panel) return;
    options.toggle(panel.open);
    if (panel.open) {
      update();
      void extend();
    } else {
      reset();
    }
  }, { signal });
  input.value = query;
  if (restore || view?.open) {
    panel.open = true;
    update();
    if (view) requestAnimationFrame(() => { if (active()) list.scrollTop = view.top; });
  }
  return panel;
}
