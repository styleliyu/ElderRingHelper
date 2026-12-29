import type { ReadingMention } from "../api/reading-mentions";
import { isEn } from "../i18n";
import { entryHash } from "../router";

const rule = ":scope > .mechanic-rule-list > .mechanic-rule-item > p";
const fields = new Map([
  ["人物介绍", { kind: "biography", selector: ":scope > p.detail-description", en: "Biography" }],
  ["游戏原文", { kind: "biography", selector: ":scope > details.biography-excerpts > blockquote > p", en: "In-game text" }],
  ["机制说明", { kind: "mechanic", selector: ":scope > p.mechanic-summary", en: "Mechanic summary" }],
  ["规则说明", { kind: "mechanic", selector: rule + ".mechanic-rule-desc", en: "Rule description" }],
  ["规则效果", { kind: "mechanic", selector: rule + ".mechanic-rule-effect", en: "Rule effect" }],
]);

const anchors = ["section-overview", "section-biography", "section-mechanic"];

export function isMentionAnchor(value?: string | null): boolean {
  return !!value && anchors.includes(value);
}

export function mentionFieldLabel(label: string, guide: boolean) {
  const field = !guide && fields.get(label);
  return field && isEn() ? field.en + " (Chinese)" : label;
}

export function mentionHref(id: string, target: string, chapterLabel?: string): string {
  const kind = chapterLabel ? fields.get(chapterLabel)?.kind : "overview";
  return kind ? entryHash(id) + "?anchor=section-" + kind + "&mention=" + encodeURIComponent(target) : entryHash(id);
}

export function mentionDestination(id: string, target: string, href?: string): string {
  const hash = entryHash(id);
  return href && anchors.some(anchor => href === hash + "?anchor=" + anchor + "&mention=" + encodeURIComponent(target))
    ? href : hash;
}

export async function fieldDigest(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map(byte => byte.toString(16).padStart(2, "0")).join("");
}

// A label can describe several paragraphs. Bind only a unique paragraph with the recorded digest.
export async function chapterPassages(root: HTMLElement, outgoing: ReadingMention[]) {
  if (isEn() || !globalThis.crypto?.subtle) return [];
  const passages = [];
  for (const [label, { kind, selector }] of fields) {
    const links = outgoing.filter(link => link.language === "zh" && link.field?.label === label);
    if (!links.length) continue;
    const section = `:scope > [data-section-kind="${kind}"]`;
    const chapters = root.querySelectorAll<HTMLElement>(section);
    const chapter = chapters[0];
    if (!chapter || chapters.length !== 1) continue;
    const paragraphs = [...chapter.querySelectorAll<HTMLElement>(selector)];
    for (const body of paragraphs) {
      const text = body.textContent?.trim();
      if (body.childElementCount || !text || body.closest("[hidden]")
        || !links.some(link => Number.isSafeInteger(link.start) && link.start >= 0 && text.startsWith(link.text, link.start))) continue;
      passages.push(fieldDigest(text).then(hash => ({
        body, text, chapter, section, selector, anchor: "section-" + kind,
        links: links.filter(item => item.field?.sha256 === hash),
      })));
    }
  }
  const verified = await Promise.all(passages);
  return verified.filter(({ body, text, chapter, section, selector, links }) => {
    const chapters = root.querySelectorAll(section);
    if (!links.length || chapters.length !== 1 || chapters[0] !== chapter || body.childElementCount || body.closest("[hidden]")
      || body.textContent?.trim() !== text) return false;
    const matches = [...chapter.querySelectorAll(selector)].filter(item => item.textContent?.trim() === text);
    return matches.length === 1 && matches[0] === body;
  });
}
