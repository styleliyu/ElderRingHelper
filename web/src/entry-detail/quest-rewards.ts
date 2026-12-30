import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, QuestEvidenceLevel, QuestRewards } from "../api/types";
import { element as node, textLink } from "../dom";
import { localizedName, t } from "../i18n";
import { entryHash } from "../router";
import { mountQuestClues, questItemMentions } from "./quest-places";
import { questStageAnchor } from "./quest-text";
import "./quest-rewards.css";

type Step = QuestRewards["items"][number];
type Alternative = Omit<Step["branches"][number], "stage_id">;

function belongsTo(item: Step, id: unknown): id is string {
  return typeof id === "string" && /^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$/.test(id)
    && id.startsWith(item.quest_id + ":stage:");
}

interface Options {
  api: Pick<ApiClient, "datasetId" | "questRewards">;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  attach: (section: HTMLElement) => void;
  combine?: (section: HTMLElement) => boolean;
  attachMentions?: (section: HTMLElement) => void;
}

const rewardTypes = new Set([
  "weapon", "shield", "armor", "talisman", "sorcery", "incantation", "ash_of_war",
  "spirit_ash", "material", "consumable", "item",
]);

function evidence(level: QuestEvidenceLevel): string {
  if (level === "reviewed_derivation") return t("据线索推测", "Reviewed inference");
  if (level === "guide") return t("攻略提及", "Guide record");
  if (level === "game_script") return t("游戏设定", "Script evidence");
  return t("线索不足", "Evidence unverified");
}

function stageLink(item: Step, stageId: string, label: string): HTMLAnchorElement {
  return textLink(`${entryHash(item.character_id)}?anchor=${encodeURIComponent(questStageAnchor(stageId))}`, label);
}

function branchKind(branch: Alternative) {
  return branch.kind === "exclusive" ? t("互斥选择", "Exclusive choice")
    : branch.kind === "failure" ? t("失败分支", "Failure branch") : t("可选分支", "Optional branch");
}

function appendChecks(card: HTMLElement, item: Step) {
  const warnings = node("p", "quest-rewards__checks", t("前序提醒", "Earlier warnings"));
  for (const check of item.checks ?? []) {
    const step = t(`第 ${check.display_order} 步`, `Step ${check.display_order}`);
    if (check.has_warning) warnings.append(stageLink(item, check.stage_id, step));
    for (const choice of check.alternatives) {
      const row = node("p", "quest-rewards__branch");
      const action = localizedName(choice.label_zh, choice.label_en, "", "");
      row.append(stageLink(item, check.stage_id, step), t(" 另有", " also has a "),
        [branchKind(choice), action, evidence(choice.evidence_level)].filter(Boolean).join(" · "));
      if (choice.kind !== "optional") row.classList.add("quest-rewards__warning");
      card.append(row);
    }
  }
  if (warnings.childElementCount) card.append(warnings);
}

function rewardStep(item: Step, center: string): HTMLElement {
  if (!belongsTo(item, item.stage_id) || item.branches.some(branch =>
    !belongsTo(item, branch.stage_id) || branch.stage_id === item.stage_id
  )) throw new Error("Inconsistent reward stage");
  const card = node("article");
  const name = localizedName(item.character_name, item.character_name_en, "相关人物", "Character");
  const quest = localizedName(item.quest_name, item.quest_name_en, "支线", "Quest");
  const title = localizedName(item.title_zh, item.title_en, "查看此步", "View step");
  const heading = node("h3", undefined, quest);
  card.append(heading);
  if (item.directions) card.append(node("p", "quest-rewards__directions", t(item.directions.zh, item.directions.en)));
  const step = t(`第 ${item.display_order} 步`, `Step ${item.display_order}`);
  const link = stageLink(item, item.stage_id, `${step} · ${title} →`);
  link.classList.add("quest-rewards__step");
  if (item.has_warning && !item.directions) link.append(node("small", "quest-rewards__warning", t("查看注意事项", "Read warning")));
  card.append(link);
  if (item.relation === "reward" && item.amount != null && item.amount > 1) {
    card.append(node("span", "quest-rewards__amount", t(`可获得 ${item.amount} 件`, `Receive × ${item.amount}`)));
  }
  const notes = node("details", "quest-rewards__notes");
  notes.append(node("summary", undefined, item.branches.length
    ? t("分支选择与线索", "Choices and clues") : t("线索详情", "Clue details")));
  for (const branch of item.branches) {
    const action = localizedName(branch.label_zh, branch.label_en, "查看选择", "View choice");
    const row = node("p", "quest-rewards__branch", `${branchKind(branch)} · ${evidence(branch.evidence_level)} `);
    row.append(stageLink(item, branch.stage_id, action));
    notes.append(row);
  }
  appendChecks(notes, item);
  if (item.reward_id !== center) {
    const member = textLink(entryHash(item.reward_id), t("查看这件物品", "View the linked variant"));
    card.append(member);
  }
  const status = item.script_verification_status;
  const note = [evidence(item.evidence_level)];
  if (quest.startsWith(name.replace(/^“[^”]+”(?=.)/, ""))) link.ariaDescription = link.title = name;
  else note.unshift(name);
  if (item.relation === "guide_item") note.unshift(t("关联物品", "Guide-linked item"));
  if (item.relation === "reward") note.unshift(t("支线奖励", "Quest reward"));
  if (status === "conflicted") note.push(t("触发条件说法不一", "Sources disagree"));
  else if (status === "unverified") note.push(t("触发条件不明", "Script triggers unverified"));
  else if (status === "partial") note.push(t("部分触发条件不明", "Some conditions unverified"));
  notes.append(node("p", "quest-rewards__basis", note.join(" · ")));
  card.append(notes);
  return card;
}

export function mountQuestRewards({ api, detail, signal, attach, attachMentions, combine }: Options): void {
  const { entity_id: id, entity_type: type } = detail.entry;
  const dataset = api.datasetId, build = detail.build_id;
  const current = () => !signal.aborted && api.datasetId === dataset && detail.build_id === build
    && detail.profile === "local-full" && detail.entry.entity_id === id && detail.entry.entity_type === type;
  if (dataset !== "eldenring" || !rewardTypes.has(type) || !current()) return;
  mountQuestClues("rewards", t("支线获取线索", "Quest clues"),
    t("暂未找到支线获取线索。", "No verified quest clues are available."), t("支线获取线索加载失败。", "Could not load quest clues."),
    attach, current, () => api.questRewards(id, build, signal), result => {
      if (result.dataset_id !== dataset || result.entity_id !== id || result.build_id !== build) return;
      if (attachMentions && result.mentions.length) {
        void Promise.resolve().then(() => {
          if (current()) attachMentions(questItemMentions(result.mentions));
        }).catch(() => { /* The reward evidence remains usable without text links. */ });
      }
      return result.availability === "available" ? result.items.map(item => rewardStep(item, id)) : [];
    }, combine);
}
