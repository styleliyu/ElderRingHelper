import type { EntryDetailResponse, EntrySummaryItem, ModItemFact, ModItemPreview } from "./api/types";
import { internalGuideText } from "./entry-detail/source-links";
import { t } from "./i18n";
import { playerName, playerText, showCardFact } from "./search/player-display";

export function visible(value: unknown) {
  const text = typeof value === "string" ? playerText(value) : "";
  return internalGuideText(text) ? "" : text;
}

export function guideFact(fact?: ModItemFact) {
  if (!fact || !showCardFact(fact) || !visible(fact.label_zh) || internalGuideText(fact.label_en)) return "";
  const label = visible(t(fact.label_zh, fact.label_en));
  const value = visible(t(fact.value_zh, fact.value_en));
  return label && value ? label + " · " + value : "";
}

function guideFacts(card: ModItemPreview) {
  return Array.isArray(card.facts) ? card.facts.map(guideFact) : [];
}

export function mechanicPreview(item: EntrySummaryItem): string[] {
  const card = item.mod_item;
  if (!card || item.subcategory !== "mod_guide") return [];
  return [visible(t(card.summary_zh, card.summary_en)), ...guideFacts(card)].filter(Boolean);
}

function strings(value: unknown) {
  return Array.isArray(value) ? value.map(visible).filter(Boolean) : [];
}

function rows(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.filter(row => row && typeof row === "object" && !Array.isArray(row)) : [];
}

// The caller has verified the library, release and visible section. Keep each tier together.
export function mechanicTerms(detail: EntryDetailResponse): string[] {
  const terms: string[] = [];
  if (detail.entry.subcategory === "mod_guide" && detail.mod_item) {
    // Guide descriptions can contain generated index terms rather than a player-facing excerpt.
    terms.push(...guideFacts(detail.mod_item));
  } else {
    const section = detail.sections.find(row => row.kind === "mechanic");
    const data = section?.data;
    if (section?.availability !== "available" || !data || data.mode !== "standard") return [];
    for (const tier of rows(data.thresholds)) {
      terms.push([tier.label, tier.range_display, tier.value_display, tier.note].map(visible).filter(Boolean).join(" · "));
    }
    for (const rule of rows(data.rules)) {
      terms.push([rule.title, rule.trigger, rule.description, rule.effect].map(visible).filter(Boolean).join(" · "));
      for (const exception of strings(rule.exceptions)) terms.push("例外 · " + exception);
    }
    for (const limit of strings(data.limitations)) terms.push("限制 · " + limit);
    const comparison = visible(data.vanilla_comparison);
    if (comparison) terms.push("原版对比 · " + comparison);
    terms.push(...strings(data.global_impacts));
  }
  // Aliases are search hints, never a statement that two entries refer to the same thing.
  for (const alias of strings(detail.entry.aliases)) {
    if (playerName(alias)) terms.push("检索词 · " + alias);
  }
  return [...new Set(terms.filter(Boolean))];
}
