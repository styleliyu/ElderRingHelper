import { characterId, questId } from "../api/quest-directory";
import type { QuestItemMention } from "../api/quest-places";
import type { QuestlineData, QuestStageData } from "../api/types";
import { questStageAnchor, questTextFragment } from "../entry-detail/quest-text";
import { displayEntryNames, getLocale, t } from "../i18n";
import { questTextDirectory, type TextMatch } from "../topics/quest-text-items";
import type { ReverseContext, ReverseGroup, ReverseRow } from "./reverse-links";
import { localEdition } from "./reverse-reading";

export function mentionBasis(step: QuestItemMention) {
  const action = step.interaction === "give" ? t("文中交出", "Give")
    : step.interaction === "receive" ? t("文中获得", "Receive")
      : step.interaction === "purchase" ? t("文中购买", "Purchase") : "";
  const fields = step.mention_fields.map(field => ({
    next: t("步骤", "Step"), warning: t("提醒", "Warning"), hint: t("补充", "Notes"), recap: t("回顾", "Recap"),
  })[field]);
  const language = step.mention_languages.includes(getLocale()) ? "" : t("英文正文", "Chinese text");
  return [action, fields.join(" / "), language].filter(Boolean).join(" · ");
}

function actorQuest(ctx: ReverseContext) {
  const { book, detail } = ctx;
  const caps = book.capabilities;
  const { entity_id: id, entity_type: type } = detail.entry;
  if (!ctx.current() || !localEdition(ctx) || type !== "character" || !characterId(id)
    || caps?.entry_links !== true || caps.wiki_topics !== true || caps.quest_rewards !== true
    || caps.quest_places !== true) return;
  const [section, duplicate] = detail.sections.filter(item => item.kind === "questline");
  const quest = section?.data as unknown as QuestlineData | undefined;
  if (!section || duplicate || !["available", "partial"].includes(section.availability)
    || !quest || !questId(quest.quest_id) || !quest.characters?.some(person =>
      person.role === "character" && person.entity_id === id)
    || !quest.stages?.some(step => step.mentions?.some(link => link.mapping_status === "mapped"
      && /^er:(?:weapon|protector|accessory|goods|gem):\d+$/.test(link.entity_id ?? "")
      && /^(next|warning|hint|recap)_(zh|en)$/.test(link.field_path)))) return;
  return quest;
}

function hasTextLink(step: QuestStageData, item: TextMatch, article?: HTMLElement) {
  if (step.display_order !== item.display_order || step.script_verification_status !== item.script_verification_status
    || step.rewards?.some(reward => reward.entity?.entity_id === item.item_id)) return false;
  const locale = getLocale();
  const stage = article && [...article.querySelectorAll<HTMLElement>(".questline-stage")]
    .find(node => node.id === questStageAnchor(step.stage_id));
  return item.mention_fields.every(field => {
    const preferred = `${field}_${locale}` as const;
    const language = step[preferred]?.trim() ? locale : locale === "zh" ? "en" : "zh";
    const path = `${field}_${language}` as const;
    const value = step[path];
    if (!value || !item.mention_languages.includes(language)) return false;
    const matches = (root: ParentNode) => [...root.querySelectorAll<HTMLElement>("a[data-quest-item-mention]")]
      .some(link => link.dataset.questItemMention === item.item_id);
    if (!matches(questTextFragment(value, path, step.mentions))) return false;
    return !article || !!stage && [...stage.querySelectorAll<HTMLElement>("[data-quest-field]")]
      .some(block => block.dataset.questField === path && matches(block));
  });
}

export async function readQuestText(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const quest = actorQuest(ctx);
  if (!quest) return [];
  const client = ctx.api.localReader?.();
  if (!client?.questTextItems || client.datasetId !== ctx.book.id) return [];
  const { entity_id: id } = ctx.detail.entry;
  const data = await client.questTextItems(ctx.signal);
  if (client.datasetId !== ctx.book.id || actorQuest(ctx) !== quest
    || ctx.api.localReader?.()?.datasetId !== client.datasetId) return [];
  const items = questTextDirectory(data, ctx.detail.build_id, getLocale())
    .filter(item => item.character_id === id && item.quest_id === quest.quest_id && item.scope === quest.scope)
    .sort((a, b) => a.display_order - b.display_order);
  const rows = new Map<string, ReverseRow>();
  for (const item of items) {
    const [step, duplicate] = quest.stages.filter(step => step.stage_id === item.stage_id);
    if (!step || duplicate || !hasTextLink(step, item, ctx.article)) continue;
    const note = [mentionBasis(item), item.has_warning && t("有注意事项", "Check warnings"),
      item.script_verification_status === "conflicted" && t("资料有分歧", "Sources disagree")].filter(Boolean).join(" · ");
    const key = item.item_id + "/" + note;
    const related = rows.get(key)?.related ?? [];
    related.push({ label: t("第 " + step.display_order + " 步", "Step " + step.display_order),
      href: ctx.href(id, questStageAnchor(step.stage_id)) });
    rows.set(key, { label: displayEntryNames(item.name, item.name_en).primary,
      href: ctx.href(item.item_id, "section-quest-item-mentions"), note, related });
  }
  return rows.size ? [{ title: t("支线正文提到的物品", "Items mentioned in quest text"), rows: [...rows.values()] }] : [];
}
