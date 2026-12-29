import type { ApiClient } from "../api/client";
import type { ReadingMention } from "../api/reading-mentions";
import type { EntryDetailResponse } from "../api/types";
import { element } from "../dom";
import { getLocale } from "../i18n";
import { chapterPassages, fieldDigest, mentionHref } from "./chapter-mentions";
import { guideProfile } from "./guide-profile";

export async function guideMentionBody(overview: HTMLElement, field: NonNullable<ReadingMention["field"]>) {
  if (!globalThis.crypto?.subtle) return;
  const terms = [...overview.querySelectorAll<HTMLElement>(":scope > .mod-fact-book .mod-facts > div > dt")]
    .filter(term => term.textContent === field.label);
  const term = terms[0];
  const body = term?.nextElementSibling;
  if (terms.length !== 1 || !term || term.hidden || term.childElementCount || !(body instanceof HTMLElement)
    || !body.matches("dd") || body.childElementCount || !body.textContent || body.closest("[hidden], details")) return;
  const original = body.textContent;
  const hash = await fieldDigest(original);
  if (field.sha256 === hash && overview.contains(term) && term.nextElementSibling === body
    && !term.hidden && !term.childElementCount && term.textContent === field.label
    && !body.childElementCount && body.textContent === original && !body.closest("[hidden], details")) return body;
}

function revealPreview(mark: HTMLElement) {
  const excerpts = mark.closest<HTMLDetailsElement>("details.biography-excerpts");
  if (excerpts) excerpts.open = true;
  const panel = mark.closest<HTMLElement>(".wiki-reader");
  if (!panel || panel.scrollTop) return;
  const top = panel.getBoundingClientRect().top;
  const bar = panel.querySelector(".wiki-reader__tools")?.getBoundingClientRect().height ?? 0;
  const target = mark.getBoundingClientRect();
  if (target.bottom > top + panel.clientHeight) {
    panel.scrollTop = target.top - top - bar - (panel.clientHeight - bar - target.height) / 2;
  }
}

// A reverse link names a source. Only its own outgoing span can locate the quoted name.
export async function highlightMention(
  body: HTMLElement, api: ApiClient, detail: EntryDetailResponse, mentioned: string, signal: AbortSignal,
  href?: string,
) {
  const dataset = api.datasetId;
  const language = getLocale();
  const source = detail.entry.entity_id;
  if (detail.profile !== "local-full" || source === mentioned || signal.aborted) return;
  const result = await api.readingMentions(source, detail.build_id, 1, undefined, signal);
  if (result.dataset_id !== dataset || result.build_id !== detail.build_id
    || result.entity_id !== source || result.availability !== "available") return;
  const { outgoing } = result;
  const hit = outgoing.find(item => item.id === mentioned && item.language === language);
  const active = () => body.isConnected && !signal.aborted && api.datasetId === dataset && language === getLocale();
  const guide = dataset.endsWith("-guide");
  if (!hit || !active()) return;
  const conflict = outgoing.some(other => {
    if (other === hit || other.language !== language || other.field?.label !== hit.field?.label) return false;
    if (other.field?.sha256 !== hit.field?.sha256) return guide;
    return other.start < hit.start + hit.text.length && hit.start < other.start + other.text.length;
  });
  if (conflict) return;
  const label = hit.field?.label;
  if (href && href !== mentionHref(source, mentioned, guide ? undefined : label)) return;
  const chapter = !!hit.field && !guide;
  let paragraph: HTMLElement | null | undefined;
  if (chapter) {
    const [passage] = await chapterPassages(body, [hit]);
    if (!passage || passage.body.textContent?.trim() !== passage.text || !body.contains(passage.body)
      || !detail.sections.some(section => section.kind === passage.chapter.dataset.sectionKind
        && ["available", "partial"].includes(section.availability))) return;
    paragraph = passage.body;
  } else {
    if (!detail.sections.some(section => section.kind === "overview"
      && ["available", "partial"].includes(section.availability))) return;
    paragraph = hit.field
      ? await guideMentionBody(guideProfile(detail, dataset, !!detail.image).overview, hit.field)
      : body.querySelector<HTMLElement>(guide ? ":scope > .detail-description" : '[data-section-kind="overview"] > .detail-description');
  }
  if (!paragraph || paragraph.childElementCount || !active()) return;
  const text = paragraph.textContent ?? "";
  const start = hit.start + text.length - text.trimStart().length;
  const end = start + hit.text.length;
  if (!Number.isSafeInteger(hit.start) || hit.start < 0 || text.slice(start, end) !== hit.text) return;
  const mark = element("mark", undefined, hit.text);
  if (guide && label) {
    const field = element("p", "detail-description");
    field.append(element("strong", undefined, label), document.createElement("br"), text.slice(0, start), mark, text.slice(end));
    body.querySelector("header")?.after(field);
  } else paragraph.replaceChildren(text.slice(0, start), mark, text.slice(end));
  if (chapter) revealPreview(mark);
}
