import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, QuestEvidenceLevel, QuestRewards } from "../api/types";
import { button, element as node, textLink } from "../dom";
import { localizedName, t } from "../i18n";
import { entryHash } from "../router";
import { questItemMentions } from "./quest-places";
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
  if (item.relation === "reward" && item.amount != null) heading.append(node("span", "quest-rewards__amount", ` × ${item.amount}`));
  card.append(heading);
  const status = item.script_verification_status;
  const note = [name, evidence(item.evidence_level)];
  if (item.relation === "guide_item") note.unshift(t("关联物品", "Guide-linked item"));
  if (item.relation === "reward") note.unshift(t("支线奖励", "Quest reward"));
  if (status === "conflicted") note.push(t("触发条件说法不一", "Sources disagree"));
  else if (status === "unverified") note.push(t("触发条件不明", "Script triggers unverified"));
  else if (status === "partial") note.push(t("部分触发条件不明", "Some conditions unverified"));
  card.append(node("p", "quest-rewards__basis", note.join(" · ")));
  if (item.reward_id !== center) {
    const member = textLink(entryHash(item.reward_id), t("查看这件物品", "View the linked variant"));
    card.append(member);
  }
  appendChecks(card, item);
  if (item.has_warning) card.append(node("p", "quest-rewards__warning", t(
    "请先看这一步的注意事项。",
    "This step has a warning. Check the quest instructions first.",
  )));
  for (const branch of item.branches) {
    const action = localizedName(branch.label_zh, branch.label_en, "查看选择", "View choice");
    const row = node("p", "quest-rewards__branch", `${branchKind(branch)} · ${evidence(branch.evidence_level)} `);
    row.append(stageLink(item, branch.stage_id, action));
    card.append(row);
  }
  const step = t(`第 ${item.display_order} 步`, `Step ${item.display_order}`);
  const link = stageLink(item, item.stage_id, `${step} · ${title} →`);
  link.classList.add("quest-rewards__step");
  card.append(link);
  return card;
}

export function mountQuestRewards({ api, detail, signal, attach, attachMentions }: Options): void {
  const { entity_id: id, entity_type: type } = detail.entry;
  const dataset = api.datasetId;
  if (signal.aborted || dataset !== "eldenring" || detail.profile !== "local-full" || !rewardTypes.has(type)) return;
  const area = node("section", "detail-section quest-rewards");
  area.dataset.sectionKind = "quest_rewards";
  const body = node("div", "quest-rewards__body");
  area.append(node("h2", undefined, t("支线获取线索", "Quest clues")), body);
  let attached = false;
  const current = () => !signal.aborted && api.datasetId === dataset
    && detail.profile === "local-full" && detail.entry.entity_id === id && detail.entry.entity_type === type;

  async function load(): Promise<void> {
    if (!current()) return;
    area.setAttribute("aria-busy", "true");
    try {
      const result = await api.questRewards(id, detail.build_id, signal);
      if (!current() || result.dataset_id !== dataset || result.entity_id !== id || result.build_id !== detail.build_id) return;
      if (attachMentions && result.mentions.length) {
        void Promise.resolve().then(() => {
          if (current()) attachMentions(questItemMentions(result.mentions));
        }).catch(() => { /* The reward evidence remains usable without text links. */ });
      }
      if (result.availability !== "available" || !result.items.length) {
        if (!attached) return;
        body.replaceChildren(node("p", "muted", t(
          "暂未找到支线获取线索。", "No verified quest clues are available.",
        )));
      } else {
        body.replaceChildren(...result.items.map(item => rewardStep(item, id)));
      }
    } catch {
      if (!current()) return;
      const retry = button(t("重试", "Retry"), () => { retry.disabled = true; void load(); });
      const message = node("p", "muted", t("支线获取线索加载失败。", "Could not load quest clues."));
      message.setAttribute("role", "status");
      body.replaceChildren(message, retry);
    } finally {
      area.removeAttribute("aria-busy");
    }
    if (!attached) {
      attach(area);
      attached = true;
    }
  }
  void load();
}
