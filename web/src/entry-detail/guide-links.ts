import type { EntryDetailResponse, GuideLink } from "../api/types";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash } from "../router";
import "./guide-links.css";

export const GUIDE_EXCERPT_ANCHOR = "guide-excerpt";

function hasText(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function displayable(link: GuideLink, entry: EntryDetailResponse["entry"], dataset: string): boolean {
  if (link?.source_type !== "mod_guide" || (link.direction !== "incoming" && link.direction !== "outgoing")
    || !["default_skill", "fixed_skill", "compatible_ash", "related"].includes(link.kind)) return false;
  if (link.kind !== "related") {
    const source = link.direction === "outgoing" ? entry.entity_type : link.entity_type;
    const target = link.direction === "outgoing" ? link.entity_type : entry.entity_type;
    if ((source !== "weapon" && source !== "shield")
      || target !== (link.kind === "compatible_ash" ? "ash_of_war" : "skill")) return false;
  }
  const prefix = "er:" + link.entity_type + ":" + dataset + "-";
  if (!hasText(link.entity_id) || link.entity_id === entry.entity_id || !link.entity_id.startsWith(prefix)
    || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(link.entity_id.slice(prefix.length))) return false;
  if (link.evidence_id !== entry.entity_id && link.evidence_id !== link.entity_id) return false;
  return [link.name_zh, link.name_en, link.evidence_zh, link.evidence_en].every(hasText)
    && ((link.qualifier_zh == null && link.qualifier_en == null)
      || (hasText(link.qualifier_zh) && hasText(link.qualifier_en)));
}

function phrasing(kind: GuideLink["kind"]): [string, string, string] {
  switch (kind) {
    case "default_skill":
      return [t("自带战技", "Default skill"), t("自带", " comes with "),
        t("。能否更换需另行确认。", " by default. Check separately whether you can replace it.")];
    case "fixed_skill":
      return [t("固定战技", "Fixed skill"), t("的战技固定为", " has "),
        t("，无法更换。", " as a fixed skill. You cannot replace it.")];
    case "compatible_ash":
      return [t("兼容战灰", "Compatible Ash of War"), t("可装配", " can equip "), t("。", ".")];
    case "related":
      return [t("相关词条", "Related entry"), t("关联到", " links to "),
        t("，仅供延伸阅读。", " for further reading only.")];
  }
}

function cardFor(
  link: GuideLink, entry: EntryDetailResponse["entry"], showExcerpt: () => void,
): HTMLElement {
  const card = document.createElement("article");
  card.className = "guide-link";
  const [label, verb, ending] = phrasing(link.kind);
  const badge = document.createElement("span");
  badge.className = "detail-tag";
  badge.textContent = label;

  const current = displayEntryNames(entry.name_zh, entry.name_en).primary;
  const other = document.createElement("a");
  other.className = "text-link";
  other.href = entryHash(link.entity_id);
  other.textContent = t(link.name_zh, link.name_en);
  const heading = document.createElement("h3");
  const outgoing = link.direction === "outgoing";
  heading.append(outgoing ? current : other, verb, outgoing ? other : current, ending);
  card.append(badge, heading);

  const qualifier = link.qualifier_zh && link.qualifier_en && t(link.qualifier_zh, link.qualifier_en);
  if (qualifier) {
    const scope = document.createElement("p");
    scope.className = "guide-link__scope";
    const title = document.createElement("strong");
    title.textContent = t("适用范围", "Applies to");
    scope.append(title, " ", qualifier);
    card.append(scope);
  }
  const quote = document.createElement("blockquote");
  quote.lang = isEn() ? "en" : "zh-CN";
  quote.textContent = t(link.evidence_zh, link.evidence_en);
  const source = document.createElement("a");
  source.className = "text-link guide-link__source";
  source.href = entryHash(link.evidence_id) + "?anchor=" + GUIDE_EXCERPT_ANCHOR;
  const local = link.evidence_id === entry.entity_id;
  source.textContent = t("原句出处 · ", "Source entry · ") + (local ? current : other.textContent);
  if (local) {
    source.addEventListener("click", event => {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      showExcerpt();
    });
  }
  card.append(quote, source);
  return card;
}

export function guideLinks(
  detail: EntryDetailResponse, dataset: string, showExcerpt: () => void,
): HTMLElement | null {
  if (!Array.isArray(detail.guide_links)) return null;
  const rows = detail.guide_links.filter(link => displayable(link, detail.entry, dataset));
  if (!rows.length) return null;

  const section = document.createElement("section");
  section.className = "detail-section guide-links";
  section.dataset.sectionKind = "guide_links";
  const title = document.createElement("h2");
  title.textContent = t("指南关联", "Guide links");
  const note = document.createElement("p");
  note.className = "guide-links__note";
  note.textContent = t(
    "每条关联都引用一篇指南的原句。游戏参数和实测结果需另行核对。",
    "Each link cites one guide entry. Check game data and in-game behavior separately.",
  );
  const list = document.createElement("div");
  list.className = "guide-links__cards";
  list.append(...rows.map(link => cardFor(link, detail.entry, showExcerpt)));
  section.append(title, note, list);
  return section;
}
