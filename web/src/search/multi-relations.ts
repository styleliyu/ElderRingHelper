import type { ApiClient } from "../api/client";
import { element } from "../dom";
import { parseDetailState, serializeDetailState, validateDetailState } from "../entry-detail/state";
import {
  originalDataset, replacementDataset, replacementKinds, replacementVersions, requestReplacementIntent,
  validReplacementPage, type ReplacementPage, type ReplacementRow, type ReplacementSide,
} from "../mod-replacement-intent";
import type { MultiSearchOptions } from "./multi";
import type { ReadingArticle, ReadingPage } from "./multi-reading";
import type { GroupElements } from "./multi-results";
import { playerName } from "./player-display";
import "./multi-relations.css";

export async function resultBuild(client: ApiClient, owner: string, page: ReadingPage, signal: AbortSignal) {
  if (signal.aborted || client.datasetId !== owner) throw new Error("Library changed");
  if (!page.search) return page.build;
  // Text search uses the index build. Catalog and visual results already carry the detail build.
  const info = await client.diagnostics(signal);
  if (signal.aborted || client.datasetId !== owner || info.status !== "ready" || info.build_id !== page.build
    || ("dataset_id" in info && info.dataset_id !== owner) || (info.profile && info.profile !== "local-full")
    || !info.capabilities.detail || info.detail?.status !== "ready" || typeof info.detail.build_id !== "string"
    || !info.detail.build_id.trim()) throw new Error("Search edition changed");
  return info.detail.build_id;
}

function eligible({ owner, type, id }: ReadingArticle) {
  if (!Object.hasOwn(replacementKinds, type) || id.length > 256) return false;
  if (owner === originalDataset) return /^er:[a-z][a-z0-9_]*:\d+$/.test(id);
  return owner === replacementDataset && /^er:[a-z][a-z0-9_]*:onimusha-guide-[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id);
}

function matches(article: ReadingArticle, side: ReplacementSide) {
  return article.id === side.entity_id && article.type === side.entity_type
    && [side.name_zh, side.name_en].some(name => playerName(name) === article.name);
}

async function lookup(options: MultiSearchOptions, base: ReadingPage, mod: ReadingPage,
    articles: ReadingArticle[], signal: AbortSignal) {
  const local = options.api.localReader()?.forDataset(originalDataset);
  if (!local) return;
  const [baseBuild, modBuild] = await Promise.all([
    resultBuild(local, originalDataset, base, signal),
    resultBuild(local.forDataset(replacementDataset), replacementDataset, mod, signal),
  ]);
  const pairs = new Map<string, ReplacementRow>();
  const limit = 100;
  // Expanded shared-icon cards can contain more main entries than the search page size.
  for (let i = 0; i < articles.length; i += 50) {
    const batch = articles.slice(i, i + 50);
    const params = new URLSearchParams({ dataset: replacementDataset, limit: String(limit) });
    for (const article of batch) params.append("entity_id", article.id);
    const seen = new Set<string>();
    let total: number | undefined;
    for (let offset = 0; ; offset += limit) {
      if (signal.aborted || !replacementVersions(options.choices)) return;
      params.set("offset", String(offset));
      const page = await local.modReplacements<ReplacementPage>(params, signal);
      if (signal.aborted || !validReplacementPage(page, options.choices, { baseBuild, modBuild, limit, offset })
        || (total !== undefined && total !== page.total)) return;
      total = page.total;
      for (const pair of page.items) {
        const key = pair.original.entity_id + "/" + pair.mod.entity_id;
        if (seen.has(key) || !batch.some(article => article.id === (article.owner === originalDataset
          ? pair.original : pair.mod).entity_id)) return;
        seen.add(key);
        pairs.set(key, pair);
      }
      if (offset + limit >= total) break;
    }
  }
  return { baseBuild, modBuild, pairs };
}

// An expanded icon can be narrowed while its verified replacements are still loading.
// Keep only this pair of result pages' requests and project them onto the rows still shown.
async function visualLookup(cache: Map<string, ReturnType<typeof lookup>>, options: MultiSearchOptions,
    base: ReadingPage, mod: ReadingPage, rows: ReadingArticle[], signal: AbortSignal) {
  const key = (row: ReadingArticle) => row.owner + "/" + row.id;
  const missing = rows.filter(row => !cache.has(key(row)));
  if (missing.length) {
    const batch = lookup(options, base, mod, missing, signal);
    for (const row of missing) cache.set(key(row), batch);
  }
  const results = await Promise.all(new Set(rows.map(row => cache.get(key(row)))));
  const pairs = new Map<string, ReplacementRow>();
  for (const result of results) {
    if (!result || signal.aborted || result.baseBuild !== base.build || result.modBuild !== mod.build) return;
    for (const [id, pair] of result.pairs) {
      if (rows.some(row => matches(row, row.owner === originalDataset ? pair.original : pair.mod))) pairs.set(id, pair);
    }
  }
  return { baseBuild: base.build, modBuild: mod.build, pairs };
}

export function attachMultiRelations(options: MultiSearchOptions, groups: GroupElements[],
    currentPage: () => boolean, remember: (focus: string) => void) {
  const base = groups.find(group => group.choice.id === originalDataset);
  const mod = groups.find(group => group.choice.id === replacementDataset);
  const versions = replacementVersions(options.choices);
  const current = () => {
    const active = replacementVersions(options.choices);
    return currentPage() && versions && active && active.base === versions.base && active.mod === versions.mod
      && base?.section.dataset.status === "ready" && mod?.section.dataset.status === "ready"
      && !!options.api.localReader?.();
  };
  let source: ReadingPage | undefined, guide: ReadingPage | undefined;
  let rows: ReadingArticle[] = [];
  let pending: AbortController | undefined;
  const visual = new Map<string, ReturnType<typeof lookup>>();
  const links: HTMLAnchorElement[] = [];
  let onlyPair = false;

  function clearLinks() {
    onlyPair = false;
    for (const link of links.splice(0)) link.remove();
  }

  function reset() {
    pending?.abort();
    pending = undefined;
    source = guide = undefined;
    rows = [];
    visual.clear();
    clearLinks();
  }

  function update(visible: ReadingArticle[]) {
    const next = visible.filter(eligible);
    if (!versions || !base?.readingPage || !mod?.readingPage || !current()) {
      reset();
      return false;
    }
    const samePage = source === base.readingPage && guide === mod.readingPage;
    if (samePage && next.length === rows.length && next.every((row, i) => row === rows[i])) {
      return onlyPair && visible.length === 2;
    }
    const icons = !base.readingPage.search && !mod.readingPage.search
      && (next.length ? next.every(row => row.link.classList.contains("visual-entry")) : visual.size > 0);
    if (icons && samePage) clearLinks();
    else reset();
    source = base.readingPage;
    guide = mod.readingPage;
    rows = next;
    if (!rows.length) return false;
    const request = pending ??= new AbortController();
    const active = () => pending === request && rows === next && current() && source === base.readingPage && guide === mod.readingPage
      && rows.every(article => article.link.isConnected && !article.link.closest("[hidden], [inert], details:not([open])"));
    const reading = icons ? visualLookup(visual, options, source, guide, rows, request.signal)
      : lookup(options, source, guide, rows, request.signal);
    void reading.then(result => {
      if (!result || !active()) return;
      for (const { original, mod: replacement } of result.pairs.values()) {
        const hits = rows.filter(row => matches(row, row.owner === originalDataset ? original : replacement));
        const article = hits[0];
        if (!article) continue;
        const fromBase = article.owner === originalDataset;
        const target = fromBase ? replacement : original;
        const name = playerName(target.name_zh);
        const state = parseDetailState(new URLSearchParams(article.query));
        if (!name || validateDetailState(state)) continue;
        const query = serializeDetailState(state);
        const label = fromBase ? `鬼武者替换为「${name}」` : `替换原版「${name}」`;
        const link = element("a", "multi-relation");
        link.append(element("span", "", label), element("strong", "", "并读"));
        link.setAttribute("aria-label", `${article.name} · ${label}，并读`);
        link.href = options.entryHref(article.owner, article.id) + (query.size ? "?" + query : "");
        link.onclick = event => {
          if (!active()) return event.preventDefault();
          if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          remember(article.link.id);
          requestReplacementIntent(options.api, link.href,
            { dataset: article.owner, id: article.id, build: fromBase ? result.baseBuild : result.modBuild },
            { dataset: fromBase ? replacementDataset : originalDataset, id: target.entity_id }, versions.mod);
        };
        const text = article.link.closest(".catalog-result-text");
        if (text) text.append(link);
        else article.link.after(link);
        links.push(link);
        if (hits.length === 2 && result.pairs.size === 1) onlyPair = true;
      }
    }).catch(() => { /* Unavailable replacement data leaves each search result intact. */ });
    return false;
  }

  return { reset, update };
}
