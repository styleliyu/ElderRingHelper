import type { ApiClient } from "../api/client";
import { isQuestPlaceId, isQuestPlaces, type QuestItemMention, type QuestPlaceStep } from "../api/quest-places";
import type { EntryDetailResponse } from "../api/types";
import { localizedName, t } from "../i18n";
import { entryHash } from "../router";
import { questStageAnchor } from "./quest-text";

interface Options {
  api: Pick<ApiClient, "datasetId" | "questPlaces">;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  attach: (section: HTMLElement) => void;
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, text: string, css?: string) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (css) el.className = css;
  return el;
}

function basis(row: QuestPlaceStep | QuestItemMention) {
  const source = row.evidence_level === "guide" ? t("攻略提及", "Guide mention")
    : t("地点依据 · 审核推断", "Location evidence · Reviewed inference");
  const status = {
    unverified: t("步骤触发条件未经脚本核实", "Step triggers unverified"),
    partial: t("步骤触发条件仅部分核实", "Step triggers partly verified"),
    verified: t("步骤触发条件已核实", "Step triggers verified"),
    conflicted: t("步骤触发条件有分歧", "Sources disagree on step triggers"),
  }[row.script_verification_status];
  if (row.relation === "stage_location") return [source, status].join(" · ");
  const language = row.mention_languages.length === 2 ? t("中英文", "Chinese and English")
    : row.mention_languages[0] === "en" ? t("英文", "English") : t("中文", "Chinese");
  const fields = "mention_fields" in row ? row.mention_fields.map(field => ({
    recap: t("回顾", "Recap"), next: t("下一步", "Next step"),
    hint: t("提示", "Hint"), warning: t("注意事项", "Warning"),
  })[field]).join(" / ") : t("下一步", "Next step");
  return [fields, language, source, status].join(" · ");
}

function stepCard(row: QuestPlaceStep | QuestItemMention): HTMLElement {
  const card = document.createElement("article");
  const scope = row.scope === "base_game" ? t("本篇", "Base game") : "DLC";
  const quest = localizedName(row.quest_name, row.quest_name_en, "支线", "Quest");
  const order = t(`第 ${row.display_order} 步`, `Step ${row.display_order}`);
  const title = localizedName(row.title_zh, row.title_en, "查看步骤", "View step");
  card.append(node("p", [scope, quest].join(" · "), "quest-places__quest"),
    node("h4", [order, title].join(" · ")), node("p", basis(row), "quest-places__basis"));
  if (row.has_warning) card.append(node("p", t(
    "这一步有注意事项，请先查看支线说明。", "Check the warning for this step before proceeding.",
  ), "quest-places__warning"));

  const links = node("div", "", "quest-places__links");
  const names = row.characters.map(actor => localizedName(actor.name, actor.name_en, "相关人物", "Character"));
  const seen = new Map<string, number>(), counts = new Map<string, number>();
  for (const name of names) counts.set(name, (counts.get(name) ?? 0) + 1);
  row.characters.forEach((actor, index) => {
    const name = names[index]!;
    const count = counts.get(name)!;
    const position = (seen.get(name) ?? 0) + 1;
    seen.set(name, position);
    const label = count > 1 ? t(`${name}（同名条目 ${position}/${count}）`, `${name} (same name ${position}/${count})`) : name;
    const link = node("a", t(`查看${label}的这一步 →`, `${label} · View step →`), "text-link quest-places__step");
    link.href = entryHash(actor.member_id) + "?anchor=" + encodeURIComponent(questStageAnchor(row.stage_id));
    link.setAttribute("aria-label", [link.textContent, quest, order, title].join(" · "));
    links.append(link);
  });
  card.append(links);
  return card;
}

export function questItemMentions(items: QuestItemMention[]): HTMLElement {
  const area = node("section", "", "detail-section quest-places quest-item-mentions");
  area.dataset.sectionKind = "quest_item_mentions";
  area.append(node("h2", t("提到此物品的支线", "Quests mentioning this item")),
    node("p", t("以下步骤在攻略正文中提到这件物品，能否在这一步获得请查看具体说明。",
      "These steps mention the item. Check the step for how it is used or obtained."), "muted quest-places__note"));
  const body = node("div", "", "quest-places__body");
  body.append(...items.map(stepCard));
  area.append(body);
  return area;
}

function groups(items: QuestPlaceStep[]) {
  const sections = document.createDocumentFragment();
  for (const relation of ["stage_location", "text_mention"] as const) {
    const rows = items.filter(row => row.relation === relation);
    if (!rows.length) continue;
    const block = node("div", "", "quest-places__group");
    block.dataset.relation = relation;
    const title = relation === "stage_location" ? t("地点关联步骤", "Steps linked to this location")
      : t("步骤中提到此地", "Steps mentioning this place");
    const note = relation === "stage_location"
      ? t("仅凭步骤中的地点记录，无法确认人物是否在此出现。",
        "The location record alone cannot confirm whether a character appears here.")
      : t("仅作文本索引，不能据此定位角色。", "Text references only. These mentions cannot locate a character.");
    block.append(node("h3", title + t(`（${rows.length}）`, ` (${rows.length})`)),
      node("p", note, "quest-places__note"), ...rows.map(stepCard));
    sections.append(block);
  }
  return sections;
}

export function mountQuestPlaces({ api, detail, signal, attach }: Options): void {
  const dataset = api.datasetId, build = detail.build_id, id = detail.entry.entity_id;
  const current = () => !signal.aborted && api.datasetId === dataset && detail.build_id === build
    && detail.profile === "local-full" && detail.entry.entity_type === "location" && detail.entry.entity_id === id;
  if (dataset !== "eldenring" || typeof build !== "string" || !build.trim() || !isQuestPlaceId(id) || !current()) return;
  const area = node("section", "", "detail-section quest-places");
  area.dataset.sectionKind = "quest_places";
  const body = node("div", "", "quest-places__body");
  area.append(node("h2", t("相关支线步骤", "Related quest steps")), body);
  let attached = false;

  async function load(): Promise<void> {
    if (!current() || area.hasAttribute("aria-busy")) return;
    area.setAttribute("aria-busy", "true");
    try {
      const result = await api.questPlaces(id, build, signal);
      if (!current() || !isQuestPlaces(result, dataset, id, build)) return;
      if (result.availability !== "available") {
        if (!attached) return;
        body.replaceChildren(node("p", t("暂无可核实的相关步骤。", "No related steps are available."), "muted"));
      } else {
        body.replaceChildren(groups(result.items));
      }
    } catch {
      if (!current()) return;
      const message = node("p", t("相关支线加载失败。", "Could not load related quests."), "muted");
      message.setAttribute("role", "status");
      const retry = node("button", t("重试", "Retry"), "button button--quiet");
      retry.type = "button";
      retry.onclick = () => void load();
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
