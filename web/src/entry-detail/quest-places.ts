import type { ApiClient } from "../api/client";
import { isQuestPlaceId, isQuestPlaces, type QuestItemMention, type QuestPlaceStep } from "../api/quest-places";
import type { EntryDetailResponse } from "../api/types";
import { button, element as node } from "../dom";
import { isEn, localizedName, t } from "../i18n";
import { entryHash } from "../router";
import { showTrackerRegion } from "./quest-regions";
import { questStageAnchor } from "./quest-text";

interface Options {
  api: Pick<ApiClient, "datasetId" | "questPlaces">;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  attach: (section: HTMLElement) => void;
}

function basis(row: QuestPlaceStep | QuestItemMention) {
  const source = row.evidence_level === "guide" ? t("攻略提及", "Guide mention")
    : t("推测地点", "Location evidence · Reviewed inference");
  const status = {
    unverified: t("触发条件不明", "Step triggers unverified"),
    partial: t("部分触发条件不明", "Step triggers partly verified"),
    verified: t("触发条件已确认", "Step triggers verified"),
    conflicted: t("触发条件说法不一", "Sources disagree on step triggers"),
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

function stepCard(row: QuestPlaceStep | QuestItemMention, commonBasis = ""): HTMLElement {
  const card = node("article");
  const scope = row.scope === "base_game" ? t("本篇", "Base game") : "DLC";
  const quest = localizedName(row.quest_name, row.quest_name_en, "支线", "Quest");
  const order = t(`第 ${row.display_order} 步`, `Step ${row.display_order}`);
  const title = localizedName(row.title_zh, row.title_en, "查看步骤", "View step");
  const heading = node("h4", undefined, [order, title].join(" · "));
  card.append(node("p", "quest-places__quest", [scope, quest].join(" · ")), heading);
  if (!commonBasis) card.append(node("p", "quest-places__basis", basis(row)));

  const links = node("div", "quest-places__links");
  const names = row.characters.map(actor => localizedName(actor.name, actor.name_en, "相关人物", "Character"));
  const seen = new Map<string, number>(), counts = new Map<string, number>();
  for (const name of names) counts.set(name, (counts.get(name) ?? 0) + 1);
  row.characters.forEach((actor, index) => {
    const name = names[index]!;
    const count = counts.get(name)!;
    const position = (seen.get(name) ?? 0) + 1;
    seen.set(name, position);
    const label = count > 1 ? t(`${name}（同名 ${position}/${count}）`, `${name} (same name ${position}/${count})`) : name;
    const only = names.length === 1;
    const link = node("a", "text-link quest-places__step", only ? `${order} · ${title} →` : `${label} →`);
    link.href = entryHash(actor.member_id) + "?anchor=" + encodeURIComponent(questStageAnchor(row.stage_id));
    link.setAttribute("aria-label", [quest, label, order, title].join(" · "));
    if (only) heading.replaceChildren(link);
    else links.append(link);
  });
  if (row.has_warning) heading.append(node("small", "quest-places__warning", t("有提醒", "Warning")));
  if (links.childElementCount) card.append(links);
  return card;
}

export function questItemMentions(items: QuestItemMention[]): HTMLElement {
  const area = node("section", "detail-section quest-places quest-item-mentions");
  area.dataset.sectionKind = "quest_item_mentions";
  area.append(node("h2", undefined, t("提到此物品的支线", "Quests mentioning this item")),
    node("p", "muted quest-places__note", t("这一步未必能拿到该物品。",
      "These steps mention the item. Check the step for how it is used or obtained.")));
  const body = node("div", "quest-places__body");
  body.append(...items.map(item => stepCard(item)));
  area.append(body);
  return area;
}

function groups(items: QuestPlaceStep[]) {
  const sections = document.createDocumentFragment();
  for (const relation of ["stage_location", "text_mention"] as const) {
    const rows = items.filter(row => row.relation === relation);
    if (!rows.length) continue;
    const block = node("div", "quest-places__group");
    block.dataset.relation = relation;
    const title = relation === "stage_location" ? t("地点关联步骤", "Steps linked to this location")
      : t("步骤中提到此地", "Steps mentioning this place");
    const note = relation === "stage_location"
      ? t("人物未必会在这里出现。",
        "The location record alone cannot confirm whether a character appears here.")
      : t("仅凭地名无法确定人物位置。", "Text references only. These mentions cannot locate a character.");
    const common = rows.length > 1 && rows.every(row => basis(row) === basis(rows[0]!)) ? basis(rows[0]!) : "";
    if (rows.length !== items.length || relation === "text_mention") block.append(node("h3", undefined, title));
    const summary = !isEn() && relation === "stage_location" && common && rows[0]?.evidence_level !== "guide"
        && rows[0]?.script_verification_status === "unverified"
      ? "攻略只标出大致区域，人物出现条件不明。"
      : common ? `${common} · ${note}` : note;
    block.append(node("p", "quest-places__note", summary), ...rows.map(row => stepCard(row, common)));
    sections.append(block);
  }
  return sections;
}

export function mountQuestClues<T>(
  kind: "places" | "rewards", title: string, empty: string, failed: string,
  attach: Options["attach"], current: () => boolean, read: () => Promise<T>, render: (data: T) => Node[] | undefined,
  combine?: (section: HTMLElement) => boolean,
) {
  const area = node("section", "detail-section quest-" + kind);
  area.dataset.sectionKind = "quest_" + kind;
  const body = node("div", "quest-" + kind + "__body");
  area.append(node("h2", undefined, title), body);
  let registered = false;
  async function load(): Promise<void> {
    if (!current() || area.hasAttribute("aria-busy")) return;
    area.setAttribute("aria-busy", "true");
    const retry = body.querySelector("button");
    if (retry) {
      retry.ariaDisabled = "true";
      retry.textContent = t("重试中…", "Retrying…");
    }
    let contents: Node[];
    try {
      const data = await read();
      if (!current()) return;
      const rows = render(data);
      if (!rows || (!rows.length && !retry)) return;
      contents = rows.length ? rows : [node("p", "muted", empty)];
    } catch {
      if (!current()) return;
      const message = node("p", "muted", failed);
      message.setAttribute("role", "status");
      contents = [message, button(t("重试", "Retry"), load)];
    } finally {
      area.removeAttribute("aria-busy");
      if (retry) {
        retry.ariaDisabled = null;
        retry.textContent = t("重试", "Retry");
      }
    }
    const focused = retry === document.activeElement;
    body.replaceChildren(...contents);
    if (!combine?.(area) && !registered) {
      attach(area);
      registered = true;
    }
    if (focused) {
      const target = body.querySelector<HTMLElement>("button,a") ?? body;
      if (target === body) body.tabIndex = -1;
      target.focus();
    }
  }
  void load();
}

export function mountQuestPlaces({ api, detail, signal, attach }: Options): void {
  const dataset = api.datasetId, build = detail.build_id, id = detail.entry.entity_id;
  const current = () => !signal.aborted && api.datasetId === dataset && detail.build_id === build
    && detail.profile === "local-full" && detail.entry.entity_type === "location" && detail.entry.entity_id === id;
  if (dataset !== "eldenring" || typeof build !== "string" || !build.trim() || !isQuestPlaceId(id) || !current()) return;
  mountQuestClues("places", t("相关支线步骤", "Related quest steps"),
    t("暂未找到相关步骤。", "No related steps are available."), t("相关支线加载失败。", "Could not load related quests."),
    attach, current, () => api.questPlaces(id, build, signal), result => {
      if (!isQuestPlaces(result, dataset, id, build)) return;
      const items = result.items.filter(item => item.relation !== "stage_location"
        || showTrackerRegion(item.stage_id, item.location_id));
      return result.availability === "available" && items.length ? [groups(items)] : [];
    });
}
