import type { ReadingMention, ReadingMentions } from "../api/reading-mentions";
import { getLocale, type Locale } from "../i18n";
import { entryHash } from "../router";

export interface MentionOrigin {
  article: HTMLElement;
  dataset: string;
  build: string;
  entityId: string;
  locale: Locale;
  signal: AbortSignal;
}

const mounted = new WeakMap<HTMLAnchorElement, {
  origin: MentionOrigin;
  pair: HTMLElement;
  body: HTMLElement;
  text: string;
  span: ReadingMention;
}>();

export function rememberMention(
  link: HTMLAnchorElement, pair: HTMLElement, origin: MentionOrigin, body: HTMLElement, text: string, span: ReadingMention,
) {
  mounted.set(link, { pair, origin, body, text, span: { ...span, field: span.field && { ...span.field } } });
}

// Consult the actual inline links in reading order. A matching URL or a cloned paragraph is insufficient.
export function mountedMentions(article: HTMLElement, data: ReadingMentions): ReadingMention[] {
  if (!article.isConnected) return [];
  const hits: ReadingMention[] = [];
  for (const link of article.querySelectorAll<HTMLAnchorElement>("a.reading-mention")) {
    const proof = mounted.get(link);
    if (!proof) continue;
    const { origin, pair, body, text, span } = proof;
    if (origin.article !== article || origin.signal.aborted || origin.locale !== getLocale()
      || origin.dataset !== data.dataset_id || origin.build !== data.build_id || origin.entityId !== data.entity_id
      || pair.parentElement !== body || pair.firstChild !== link || pair.textContent !== span.text
      || body.textContent !== text || link.closest("[hidden]")
      || link.textContent !== span.text || link.getAttribute("href") !== entryHash(span.id)) continue;
    const match = data.outgoing.find(item => item.id === span.id && item.language === span.language
      && item.text === span.text && item.start === span.start && item.field?.label === span.field?.label
      && item.field?.sha256 === span.field?.sha256);
    if (!match || hits.some(hit => hit.id === match.id)) continue;
    let offset = 0;
    for (let node = pair.previousSibling; node; node = node.previousSibling) offset += node.textContent?.length ?? 0;
    if (offset === text.length - text.trimStart().length + match.start) hits.push(match);
  }
  return hits;
}
