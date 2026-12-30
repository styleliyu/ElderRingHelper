import { element as node } from "../dom";
import type { EntrySummaryItem } from "../api/types";
import type { QuestChoiceGroup, QuestChoiceStage, RemembranceGroup } from "../api/wiki-topics";
import { entryThumbnail } from "../components/entry-image";
import { entrySigil } from "../components/sigil";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { questStageAnchor } from "../entry-detail/quest-text";
import { displayEntryNames, localizedName, t } from "../i18n";
import { acquisitionHash, entryHash } from "../router";
import { articleName, kindName, scopeName, stepNumber, type RecordGroup } from "./index";
import { showQuestRecord } from "./quest-directory";

export { node };
export { onSearchInput as watchSearch } from "../search/interaction";

export function control(cls: string, title: string, entries: string[], label: (id: string) => string, value: string | null) {
  const select = node("select", cls + " text-select");
  select.ariaLabel = title;
  select.add(new Option(title, ""));
  for (const key of new Set(entries)) select.add(new Option(label(key), key, false, key === value));
  return select;
}

export function icon(id: string, title: string, kind: string) {
  const slot = node("span", "topic-icon");
  slot.setAttribute("aria-hidden", "true");
  slot.dataset.iconFor = id;
  slot.dataset.label = title;
  slot.append(entrySigil(kind));
  return slot;
}

export function paintIcons(host: HTMLElement, entries: Map<string, EntrySummaryItem>) {
  for (const slot of host.querySelectorAll<HTMLElement>("[data-icon-for]")) {
    const id = slot.dataset.iconFor!;
    const entry = entries.get(id);
    if (entry?.entity_id !== id || slot.querySelector("img")) continue;
    const thumb = entryThumbnail(entry.image, slot.dataset.label!, "default", "eldenring");
    if (thumb) slot.append(thumb);
  }
}

function entry(id: string, label: string) {
  const link = node("a", "topic-article", label);
  link.href = entryHash(id);
  return link;
}

export function preview(id: string, label: string) {
  const button = node("button", "topic-preview", t("预览", "Preview"));
  button.type = "button";
  button.dataset.previewId = id;
  button.setAttribute("aria-label", t(`预览${label}`, `Preview ${label}`));
  button.setAttribute("aria-haspopup", "dialog");
  return button;
}

function card(match: boolean | undefined) {
  const el = node("article", "topic-option");
  if (match) {
    el.classList.add("is-match");
    el.append(node("small", "topic-hit", t("符合筛选", "Matches filters")));
  }
  return el;
}

function exchange(body: HTMLElement, group: RemembranceGroup, matches: boolean[] | undefined, build: string) {
  const name = articleName(group);
  const heading = node("header", "topic-heading");
  const title = node("h2", "");
  title.append(entry(group.entity_id, name));
  const meta = node("div", "");
  meta.append(node("small", "", scopeName(group.scope) + " · " + t("兑换材料", "Exchange material")), title);
  heading.append(icon(group.entity_id, name, "item"), meta, preview(group.entity_id, name));
  body.append(heading);
  const options = node("div", "topic-exchanges");
  group.rewards.forEach((reward, index) => {
    const label = articleName(reward);
    const block = card(matches?.[index]);
    const header = node("header", "topic-reward");
    const title = node("h3", "");
    title.append(entry(reward.entity_id, label));
    const description = node("div", "");
    description.append(node("small", "", entryTypeLabel(reward.entity_type)), title);
    header.append(icon(reward.entity_id, label, reward.entity_type), description);
    block.append(header);
    for (const acquisition of reward.acquisitions) {
      const costs = node("ul", "topic-costs");
      for (const cost of acquisition.requirements) {
        const line = node("li", "");
        if (cost.currency === "runes") {
          line.append(node("span", "", t("额外卢恩", "Extra runes")), node("strong", "", cost.quantity.toLocaleString("en-US")));
        } else {
          const material = cost.entity_id === group.entity_id ? node("span", "", name)
            : entry(cost.entity_id, t("其他材料", "Other material"));
          line.append(material, node("strong", "", `× ${cost.quantity}`));
        }
        costs.append(line);
      }
      const link = node("a", "text-link topic-acquisition", t("兑换方式", "Exchange record"));
      link.href = acquisitionHash(acquisition.member_id, acquisition.acquisition_id, build);
      link.dataset.acquisitionId = acquisition.acquisition_id;
      link.dataset.build = build;
      link.setAttribute("aria-label", t(`查看${label}的兑换方式`, `Exchange record for ${label}`));
      block.append(costs, link);
    }
    block.append(preview(reward.entity_id, label));
    options.append(block);
  });
  body.append(options);
  if (group.pending_custom_rewards) body.append(node("p", "topic-caution", t(
    "未核实的定制组合未列入兑换表。",
    "Custom combinations awaiting a separate entry are excluded from the rewards above.",
  )));
}

function stepLinks(group: QuestChoiceGroup, stage: QuestChoiceStage) {
  const nav = node("div", "topic-steps");
  for (const actor of group.characters) {
    const step = stepNumber(stage.display_order);
    const label = t(`查看${articleName(actor)}的${step}`, `${articleName(actor)} · ${step}`);
    const link = node("a", "topic-step-link text-link", label);
    link.href = entryHash(actor.member_id) + "?anchor=" + encodeURIComponent(questStageAnchor(stage.stage_id));
    nav.append(link);
  }
  return nav;
}

const warning = (stage: QuestChoiceStage) => localizedName(stage.warning_zh, stage.warning_en, "", "");
const action = (stage: QuestChoiceStage) => localizedName(stage.next_zh, stage.next_en, "", "");
const recap = (stage: QuestChoiceStage) => localizedName(stage.recap_zh, stage.recap_en, "", "");

function branching(body: HTMLElement, group: QuestChoiceGroup, matches: boolean[] | undefined) {
  const { source, characters, choices } = group;
  const heading = node("header", "topic-heading");
  const sourceTitle = displayEntryNames(source.title_zh, source.title_en).primary;
  const quest = displayEntryNames(group.quest_name, group.quest_name_en).primary;
  const meta = node("div", "");
  meta.append(node("small", "", [scopeName(group.scope), quest, stepNumber(source.display_order)].join(" · ")),
    node("h2", "", sourceTitle));
  const first = characters[0]!;
  heading.append(icon(first.member_id, articleName(first), "character"), meta);
  const current = node("div", "topic-current");
  const warnings = choices.map(choice => warning(choice.target));
  const shared = choices.length > 1 && warnings.every(text => text === warnings[0]) ? warnings[0] : "";
  const cautions = new Set([warning(source), shared]);
  for (const text of cautions) {
    if (text) current.append(node("p", "topic-caution", text));
  }
  const context = action(source) || recap(source);
  if (context && !cautions.has(context)) {
    const setup = node("details", "topic-setup");
    setup.append(node("summary", "", t("前置条件", "How to reach this step")), node("p", "topic-next", context));
    current.append(setup);
  }
  current.append(stepLinks(group, source));
  body.append(heading, current);
  const list = node("div", "topic-branches");
  choices.forEach((choice, index) => {
    const { target } = choice;
    const block = card(matches?.[index]);
    const title = displayEntryNames(target.title_zh, target.title_en).primary;
    const label = localizedName(choice.label_zh, choice.label_en, "", "");
    const evidence = choice.evidence_level === "reviewed_derivation" ? t("据攻略推测", "Reviewed inference")
      : choice.evidence_level === "game_script" ? t("游戏内已确认", "Script evidence") : t("攻略记载", "Guide record");
    block.append(node("small", "topic-branch-kind", kindName(choice.kind) + " · " + evidence),
      node("h3", "", label || title));
    const note = warning(target);
    if (note && !cautions.has(note)) block.append(node("p", "topic-caution", note));
    const result = recap(target) || action(target) || title;
    if (result !== (label || title) && result !== note) block.append(node("p", "topic-recap", result));
    block.append(stepLinks(group, target));
    list.append(block);
  });
  body.append(list);
  const statuses = [source, ...choices.map(choice => choice.target)].map(stage => stage.script_verification_status);
  if (statuses.includes("conflicted")) body.append(node("p", "topic-caution", t(
    "资料有分歧，请先核对支线说明。", "Sources disagree. Check the quest steps before acting.",
  )));
  else if (statuses.some(status => status !== "verified")) body.append(node("p", "topic-note", t(
    "部分选择可能还有其他条件。",
    "Some steps lack full script verification. Treat the branch warnings as guidance.",
  )));
}

export function showGroup(body: HTMLElement, group: RecordGroup, matches: boolean[] | undefined, build: string) {
  body.replaceChildren();
  if ("rewards" in group.data) exchange(body, group.data, matches, build);
  else if ("stages" in group.data) showQuestRecord(body, group.data, matches);
  else branching(body, group.data, matches);
  for (const [index, element] of body.querySelectorAll<HTMLElement>("a, [data-preview-id]").entries()) {
    element.dataset.topicKey ??= element.dataset.acquisitionId ?? `${group.id}/${index}`;
  }
}
