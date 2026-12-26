import type { EntryDetailResponse, GuideLink } from "../api/types";
import { isEn, t } from "../i18n";
import { entryHash } from "../router";
import "./guide-lore.css";

const DATASET = "age-of-night-guide";
const PREFIX = "er:item:age-of-night-guide-";
const topicZh = "同主题 · ";
const topicEn = "Same topic · ";

type ScrollEntry = Pick<GuideLink, "entity_type" | "entity_id" | "name_zh" | "name_en">;
type TopicLink = GuideLink & { qualifier_zh: string; qualifier_en: string };

function text(value: unknown): value is string {
  return typeof value === "string" && !!value.trim();
}

function scroll(entry: Pick<EntryDetailResponse["entry"], keyof ScrollEntry>): entry is ScrollEntry {
  if (entry.entity_type !== "item" || !text(entry.name_en) || !text(entry.name_zh)) return false;
  const name = entry.name_en;
  if (name === "Scroll: Frederick's Last Promise") return entry.entity_id === PREFIX + "fredericks-last-promise";
  if (!name.startsWith("Scroll: ") && name !== "Keykeeper's Scroll" && name !== "Traveller's Guidance") return false;
  const slug = name.replace(/^Scroll: /, "").toLowerCase().replace(/['’]/g, "").replace(/[^a-z0-9]+/g, "-");
  return /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug) && entry.entity_id === PREFIX + "scroll-" + slug;
}

function topics(detail: EntryDetailResponse, dataset: string): { current: ScrollEntry; links: TopicLink[] } | null {
  if (dataset !== DATASET || detail.status !== "found" || !Array.isArray(detail.guide_links)
    || !scroll(detail.entry)) return null;
  const links = detail.guide_links.filter((link): link is TopicLink =>
    link?.kind === "related" && link.source_type === "mod_guide"
    && (link.direction === "incoming" || link.direction === "outgoing")
    && link.entity_id !== detail.entry.entity_id && scroll(link)
    && (link.evidence_id === detail.entry.entity_id || link.evidence_id === link.entity_id)
    && text(link.evidence_zh) && text(link.evidence_en)
    && text(link.qualifier_zh) && link.qualifier_zh.startsWith(topicZh) && text(link.qualifier_zh.slice(topicZh.length))
    && text(link.qualifier_en) && link.qualifier_en.startsWith(topicEn) && text(link.qualifier_en.slice(topicEn.length)),
  );
  return links.length ? { current: detail.entry, links } : null;
}

export function withoutGuideLore(detail: EntryDetailResponse, dataset: string): EntryDetailResponse {
  const matched = topics(detail, dataset);
  if (!matched) return detail;
  const rendered = new Set<GuideLink>(matched.links);
  return { ...detail, guide_links: detail.guide_links?.filter(link => !rendered.has(link)) };
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, part: string, label?: string): HTMLElementTagNameMap[K] {
  const result = document.createElement(tag);
  result.className = "guide-lore__" + part;
  if (label) result.textContent = label;
  return result;
}

function scrollLink(links: TopicLink[], current: ScrollEntry): HTMLLIElement {
  const target = links[0]!;
  const row = node("li", "row");
  const title = node("a", "target", t(target.name_zh, target.name_en));
  title.href = entryHash(target.entity_id);
  const evidence = node("details", "evidence");
  const toggle = node("summary", "toggle", t("引文与出处", "Citation"));
  toggle.setAttribute("aria-label", t("引文与出处 · ", "Citation · ") + title.textContent);
  evidence.append(toggle);
  const seen = new Set<string>();
  for (const link of links) {
    const key = JSON.stringify([link.evidence_id, link.evidence_zh, link.evidence_en]);
    if (seen.has(key)) continue;
    seen.add(key);
    const witness = link.evidence_id === current.entity_id ? current : target;
    const quote = node("blockquote", "quote", t(link.evidence_zh, link.evidence_en));
    quote.lang = isEn() ? "en" : "zh-CN";
    const source = node("a", "source", t("查看原文 · ", "Source entry · ") + t(witness.name_zh, witness.name_en));
    source.href = entryHash(link.evidence_id) + "?anchor=guide-excerpt";
    evidence.append(quote, source);
  }
  row.append(title, evidence);
  return row;
}

export function guideLore(detail: EntryDetailResponse, dataset: string): HTMLElement | null {
  const matched = topics(detail, dataset);
  if (!matched) return null;
  const groups = new Map<string, Map<string, TopicLink[]>>();
  for (const link of matched.links) {
    const theme = t(link.qualifier_zh.slice(topicZh.length), link.qualifier_en.slice(topicEn.length));
    const group = groups.get(theme) ?? new Map<string, TopicLink[]>();
    const entries = group.get(link.entity_id) ?? [];
    entries.push(link);
    group.set(link.entity_id, entries);
    groups.set(theme, group);
  }
  const nav = document.createElement("nav");
  nav.className = "guide-lore";
  const label = t("同主题卷轴", "Scrolls on the same topic");
  nav.setAttribute("aria-label", label);
  nav.append(node("h3", "heading", label));
  for (const [theme, group] of groups) {
    const block = node("div", "group");
    const list = node("ul", "list");
    list.setAttribute("aria-label", theme);
    for (const rows of group.values()) list.append(scrollLink(rows, matched.current));
    block.append(node("h4", "theme", theme), list);
    nav.append(block);
  }
  return nav;
}
