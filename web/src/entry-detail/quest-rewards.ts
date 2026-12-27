import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, QuestEvidenceLevel, QuestRewards } from "../api/types";
import { localizedName, t } from "../i18n";
import { entryHash } from "../router";
import { questStageAnchor } from "./quest-text";
import "./quest-rewards.css";

type Step = QuestRewards["items"][number];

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

function text<K extends keyof HTMLElementTagNameMap>(tag: K, value: string, css?: string): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  el.textContent = value;
  if (css) el.className = css;
  return el;
}

function evidence(level: QuestEvidenceLevel): string {
  if (level === "reviewed_derivation") return t("审核推断", "Reviewed inference");
  if (level === "guide") return t("攻略记录", "Guide record");
  if (level === "game_script") return t("脚本依据", "Script evidence");
  return t("依据待核实", "Evidence unverified");
}

function stageLink(item: Step, stageId: string, label: string): HTMLAnchorElement {
  const link = text("a", label, "text-link");
  link.href = `${entryHash(item.character_id)}?anchor=${encodeURIComponent(questStageAnchor(stageId))}`;
  return link;
}

function rewardStep(item: Step, center: string): HTMLElement {
  const prefix = item.quest_id + ":stage:";
  if (!item.stage_id.startsWith(prefix) || item.branches.some(branch =>
    !branch.stage_id.startsWith(prefix) || branch.stage_id === item.stage_id
  )) throw new Error("Inconsistent reward stage");
  const card = document.createElement("article");
  const name = localizedName(item.character_name, item.character_name_en, "相关人物", "Character");
  const quest = localizedName(item.quest_name, item.quest_name_en, "支线", "Quest");
  const title = localizedName(item.title_zh, item.title_en, "查看此步", "View step");
  const heading = text("h3", quest);
  if (item.amount != null) heading.append(text("span", ` × ${item.amount}`, "quest-rewards__amount"));
  card.append(heading);
  const status = item.script_verification_status;
  const note = [name, evidence(item.evidence_level)];
  if (status === "conflicted") note.push(t("资料有分歧", "Sources disagree"));
  else if (status === "unverified") note.push(t("触发条件未经脚本核实", "Script triggers unverified"));
  else if (status === "partial") note.push(t("部分条件待核实", "Some conditions unverified"));
  card.append(text("p", note.join(" · "), "quest-rewards__basis"));
  if (item.reward_id !== center) {
    const member = text("a", t("查看对应的奖励配置", "View the awarded variant"), "text-link");
    member.href = entryHash(item.reward_id);
    card.append(member);
  }
  if (item.has_warning) card.append(text("p", t(
    "这一步有注意事项，请先核对支线说明。",
    "This step has a warning. Check the quest instructions first.",
  ), "quest-rewards__warning"));
  for (const branch of item.branches) {
    const kind = branch.kind === "exclusive" ? t("互斥选择", "Exclusive choice")
      : branch.kind === "failure" ? t("失败分支", "Failure branch") : t("可选分支", "Optional branch");
    const action = localizedName(branch.label_zh, branch.label_en, "查看选择", "View choice");
    const row = text("p", `${kind} · ${evidence(branch.evidence_level)} `, "quest-rewards__branch");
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
  const area = document.createElement("section");
  area.className = "detail-section quest-rewards";
  area.dataset.sectionKind = "quest_rewards";
  const body = document.createElement("div");
  body.className = "quest-rewards__body";
  area.append(text("h2", t("支线奖励来源", "Quest Reward Sources")), body);
  let attached = false;
  const current = () => !signal.aborted && api.datasetId === dataset;

  async function load(): Promise<void> {
    if (!current()) return;
    area.setAttribute("aria-busy", "true");
    try {
      const result = await api.questRewards(id, detail.build_id, signal);
      if (!current() || result.dataset_id !== dataset || result.entity_id !== id || result.build_id !== detail.build_id) return;
      if (attachMentions && result.mentions.length) {
        void import("./quest-places").then(({ questItemMentions }) => {
          if (current()) attachMentions(questItemMentions(result.mentions));
        }).catch(() => { /* The reward evidence remains usable without text links. */ });
      }
      if (result.availability !== "available" || !result.items.length) {
        if (!attached) return;
        body.replaceChildren(text("p", t(
          "暂未查到可核实的授予步骤。", "No verified reward step is available.",
        ), "muted"));
      } else {
        body.replaceChildren(...result.items.map(item => rewardStep(item, id)));
      }
    } catch {
      if (!current()) return;
      const retry = text("button", t("重试", "Retry"), "button button--quiet");
      retry.type = "button";
      retry.onclick = () => { retry.disabled = true; void load(); };
      const message = text("p", t("支线奖励加载失败。", "Could not load quest rewards."), "muted");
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
