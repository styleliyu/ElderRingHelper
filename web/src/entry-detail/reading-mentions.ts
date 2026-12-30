import { foldRepeatedLines } from "./description-lines";
import { element, textLink } from "../dom";
import type { ApiClient } from "../api/client";
import type { ReadingMention, ReadingMentions } from "../api/reading-mentions";
import { hydrateEntryThumbnails } from "../components/entry-image";
import type { PanelHistory } from "../entry-reading";
import { getLocale, isEn, t, type Locale } from "../i18n";
import { entryHash } from "../router";
import { chapterPassages } from "./chapter-mentions";
import { mentionPreview, mountMentionList, PAGE_SIZE } from "./mention-list";
import { guideMentionBody } from "./mention-preview";
import { rememberMention, type MentionOrigin } from "./mounted-mentions";

export interface MentionView {
  expanded: boolean;
  cursors: string[];
  lang?: Locale;
  query?: string;
  sourceType?: string;
  field?: string;
  page?: number;
}

interface Options {
  api: ApiClient;
  entityId: string;
  build: string;
  sections: HTMLElement;
  guideSummary?: HTMLElement;
  signal: AbortSignal;
  history?: PanelHistory;
  highlight: string | null;
  anchor?: string | null;
  canReveal?(): boolean;
  attach(section: HTMLElement): void;
}

function revealMention(body: HTMLElement, options: Options) {
  if (!options.highlight || !body.isConnected || options.canReveal?.() === false
    || body.closest("[hidden], .detail-section--collapsed")) return;
  const target = body.querySelector<HTMLElement>('.reading-mention[aria-current="location"]')
    ?? (body.nextElementSibling?.matches(".reading-mention-note") ? body.nextElementSibling : null);
  if (!target) return;
  const excerpts = body.closest<HTMLDetailsElement>("details.biography-excerpts");
  if (excerpts) excerpts.open = true;
  if (body.closest("details:not([open])")) return;
  const focus = target instanceof HTMLParagraphElement ? target : body;
  focus.tabIndex = -1;
  focus.focus({ preventScroll: true });
  target.scrollIntoView?.({ block: "center", behavior: "instant" });
}

// Offsets belong to one translation of one text node. Never search for a replacement span.
export function linkDescription(
  body: HTMLElement, outgoing: ReadingMention[], highlight: string | null, origin?: MentionOrigin,
): void {
  if (!outgoing.length || body.querySelector(":scope > :not(.description-repeat)")) return;
  const original = body.textContent ?? "";
  const text = original.trim();
  const leading = original.length - original.trimStart().length;
  const matching = outgoing.filter(({ start, text: literal }) => Number.isSafeInteger(start) && start >= 0
    && literal.length && text.slice(start, start + literal.length) === literal);
  const preferred = matching.filter(item => item.language === (isEn() ? "en" : "zh"));
  const spans = (preferred.length ? preferred : matching).sort((a, b) => a.start - b.start);
  const fragment = document.createDocumentFragment();
  let end = 0;
  let highlighted = false;
  for (const span of spans) {
    if (spans.some(other => other !== span && other.start < span.start + span.text.length
      && span.start < other.start + other.text.length)) continue;
    const start = leading + span.start;
    const link = textLink(entryHash(span.id), span.text, "reading-mention");
    link.title = t("阅读词条 · " + span.text, "Read entry · " + span.text);
    if (span.id === highlight) {
      highlighted = true;
      link.setAttribute("aria-current", "location");
    }
    const pair = element("span", "reading-mention-pair");
    pair.append(link, mentionPreview(span.id, span.text, true));
    fragment.append(original.slice(end, start), pair);
    if (origin) rememberMention(link, pair, origin, body, original, span);
    end = start + span.text.length;
  }
  if (end) {
    fragment.append(original.slice(end));
    body.replaceChildren(fragment);
    if (body.dataset.itemTitle) foldRepeatedLines(body, body.dataset.itemTitle);
  }
  const alternate = outgoing.find(item => item.id === highlight && item.language !== (isEn() ? "en" : "zh"));
  if (!highlighted && alternate) {
    const note = element("p", "muted reading-mention-note", t("英文说明中提到「" + alternate.text + "」。", "Mentioned in the Chinese description as “" + alternate.text + "”."));
    body.after(note);
  }
}

async function linkGuideFields(
  options: Options, outgoing: ReadingMention[], current: () => boolean, origin: MentionOrigin,
): Promise<void> {
  const { sections, highlight } = options;
  const fields = outgoing.filter(link => link.field);
  if (!fields.length || !globalThis.crypto?.subtle) return;
  const profiles = sections.querySelectorAll<HTMLElement>(':scope > .guide-profile[data-section-kind="overview"]');
  const overview = profiles[0];
  if (profiles.length !== 1 || !overview) return;
  await Promise.all([...new Set(fields.map(link => link.field!.label))].map(async label => {
    const links = fields.filter(link => link.field?.label === label);
    const field = links[0]?.field;
    if (!field || links.some(link => link.field?.sha256 !== field.sha256)) return;
    const body = await guideMentionBody(overview, field);
    if (!body || !current() || !sections.contains(body)) return;
    linkDescription(body, links, highlight, origin);
    revealMention(body, options);
  }));
}

export async function mountReadingMentions(options: Options): Promise<void> {
  const { api, build, entityId, signal, history, sections, anchor } = options;
  const dataset = api.datasetId;
  const locale = getLocale();
  const lang = dataset.endsWith("-guide") ? locale : undefined;
  const current = () => !signal.aborted && dataset === api.datasetId && locale === getLocale();
  if (!current()) return;
  const saved = history?.read("mentions");
  const initial: MentionView = saved?.expanded === true && saved.lang === lang && Array.isArray(saved.cursors)
    && saved.cursors.every(item => typeof item === "string" && item.length > 0 && item.length <= 2048)
    ? saved : { expanded: false, cursors: [] };
  const read = async (cursor?: string, limit = PAGE_SIZE) => {
    const page = await api.readingMentions(entityId, build, limit, cursor, signal);
    if (page.entity_id !== entityId || page.build_id !== build || page.dataset_id !== dataset) {
      throw new Error("Mention source changed");
    }
    return page;
  };
  let result: ReadingMentions;
  let cursor = initial.cursors.at(-1);
  try {
    result = await read(cursor);
  } catch {
    if (!cursor || !current()) return;
    cursor = undefined;
    result = await read();
  }
  if (!current() || result.availability !== "available") return;
  const origin = {
    article: sections.closest<HTMLElement>(".entry-detail-content") ?? sections,
    dataset, entityId, build, locale, signal,
  };
  const highlight = !anchor || anchor === "section-overview" ? options.highlight : null;
  const description = lang ? options.guideSummary
    : sections.querySelector<HTMLElement>('[data-section-kind="overview"] > .detail-description');
  if (description && !description.closest("[hidden]")) {
    linkDescription(description, result.outgoing.filter(link => !link.field), highlight, origin);
    if (highlight) revealMention(description, options);
  }
  if (lang) await linkGuideFields({ ...options, highlight }, result.outgoing, current, origin).catch(() => undefined);
  else if (result.outgoing.some(link => link.field)) {
    const passages = await chapterPassages(sections, result.outgoing).catch(() => []);
    for (const passage of passages) {
      if (!current()) return;
      const { body, links, text } = passage;
      if (!sections.contains(body) || body.textContent?.trim() !== text) continue;
      const selected = !anchor || anchor === passage.anchor ? options.highlight : null;
      linkDescription(body, links, selected, origin);
      if (selected) revealMention(body, options);
    }
  }
  if (!current() || !result.incoming.total) return;
  // Old history may start in the middle of an opaque cursor chain.
  if (cursor && result.incoming.items.length < result.incoming.total) {
    result = await read();
    if (!current() || !result.incoming.total) return;
  }
  await mountMentionList({
    first: result.incoming, entityId, lang, initial, history, current, attach: options.attach,
    hydrate: targets => {
      if (current()) hydrateEntryThumbnails(targets, api, signal, build);
    },
    more: async (next, limit) => (await read(next, limit)).incoming,
  });
}
