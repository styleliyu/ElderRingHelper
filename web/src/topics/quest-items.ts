import { validRewardPath } from "../api/quest-places";
import type { EntrySummaryItem, RewardBranch, RewardStep } from "../api/types";
import { count, fields, optional, text } from "../api/wiki-validation";
import { button, element as node, textLink } from "../dom";
import { aliasKey, entryTypeLabel } from "../entry-detail/entry-controls";
import { questStageAnchor } from "../entry-detail/quest-text";
import { isEn, localizedName, t } from "../i18n";
import { entryHash, topicHash } from "../router";
import { control, icon, paintIcons, watchSearch } from "./details";
import { articleName, scopeName, stepNumber } from "./index";
import type { TopicOptions } from "./page";
import { plainClick, topicOffset } from "./position";
import { mentionNote, questItemId, questTextDirectory, type Locale, type TextMatch } from "./quest-text-items";
import "./quest-items.css";

type Options = Pick<TopicOptions, "topic" | "readingOnly" | "read" | "write" | "query"> & {
  api: Partial<Pick<TopicOptions["api"], "datasetId" | "questItems" | "questTextItems" | "entrySummaries">>;
};

interface QuestItem extends RewardStep {
  entity_id: string;
  entity_type: string;
  name: string;
  name_en: string | null;
  scope: "base_game" | "dlc";
  relation: "reward" | "guide_item";
  checks: NonNullable<RewardStep["checks"]>;
  warnings: { stage_id: string; warning_zh: string | null; warning_en: string | null }[];
}

const itemFields = [
  "entity_id", "entity_type", "name", "name_en", "scope", "reward_id", "relation", "amount", "character_id",
  "character_name", "character_name_en", "quest_id", "quest_name", "quest_name_en", "stage_id", "display_order",
  "title_zh", "title_en", "script_verification_status", "evidence_level", "has_warning", "branches", "checks", "warnings",
];

function validItem(row: QuestItem): boolean {
  if (!fields(row, itemFields) || !questItemId(row.entity_id, row.entity_type) || !questItemId(row.reward_id, row.entity_type)
    || !text(row.name) || !optional(row.name_en) || (row.scope !== "base_game" && row.scope !== "dlc")
    || !text(row.character_id, 192) || !/^er:npc:[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(row.character_id)
    || !text(row.character_name) || !optional(row.character_name_en)
    || !text(row.quest_id, 192) || !/^er:quest:[a-z0-9][a-z0-9._-]*$/.test(row.quest_id)
    || !text(row.quest_name) || !optional(row.quest_name_en) || !count(row.display_order)
    || !optional(row.title_zh) || !optional(row.title_en) || !(row.title_zh || row.title_en)
    || !["unverified", "partial", "verified", "conflicted"].includes(row.script_verification_status)
    || typeof row.has_warning !== "boolean" || !Array.isArray(row.branches) || !Array.isArray(row.checks)
    || !validRewardPath(row) || !Array.isArray(row.warnings)) return false;
  if (row.relation === "reward") {
    if (row.evidence_level !== "guide" || (row.amount !== null && (!count(row.amount) || !row.amount))) return false;
  } else if (row.relation !== "guide_item" || row.evidence_level !== "reviewed_derivation" || row.amount !== null) return false;
  const stage = (id: string) => text(id, 192) && id.startsWith(row.quest_id + ":stage:")
    && /^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$/.test(id);
  if (!stage(row.stage_id) || !row.branches.every(branch =>
    fields(branch, ["stage_id", "kind", "label_zh", "label_en", "evidence_level"])
    && stage(branch.stage_id) && branch.stage_id !== row.stage_id && optional(branch.label_zh) && optional(branch.label_en)
    && ["guide", "reviewed_derivation"].includes(branch.evidence_level)
    && ["failure", "optional", "exclusive"].includes(branch.kind))) return false;
  const warned = new Set(row.has_warning ? [row.stage_id] : []);
  for (const check of row.checks) {
    if (!check.has_warning && !check.alternatives.length) return false;
    if (check.alternatives.some(c => c.evidence_level !== "guide" && c.evidence_level !== "reviewed_derivation")) return false;
    if (check.has_warning) warned.add(check.stage_id);
  }
  return row.warnings.every(w => fields(w, ["stage_id", "warning_zh", "warning_en"]) && warned.delete(w.stage_id)
    && optional(w.warning_zh, 1024) && optional(w.warning_en, 1024) && !!(w.warning_zh || w.warning_en));
}

function directory(value: unknown, build: string): QuestItem[] {
  if (!fields(value, ["dataset_id", "build_id", "availability", "total", "items"])
    || value.dataset_id !== "eldenring" || value.build_id !== build || !count(value.total)
    || !Array.isArray(value.items) || value.items.length !== value.total
    || value.availability !== (value.total ? "available" : "empty")) throw new Error("Invalid quest item directory");
  const seen = new Set<string>();
  for (const item of value.items) {
    if (!validItem(item)) throw new Error("Invalid quest item");
    const key = item.reward_id + "/" + item.stage_id;
    if (seen.has(key)) throw new Error("Duplicate quest item");
    seen.add(key);
  }
  return value.items;
}

type Match = QuestItem | TextMatch;
const relations = ["reward", "guide_item", "mention"] as const;
const kindOf = (item: Match) => item.relation === "text_mention" ? "mention" : item.relation;
const relationName = (kind: string) => kind === "reward" ? t("支线奖励", "Reviewed quest rewards")
  : kind === "guide_item" ? t("攻略关联", "Tracker-linked items") : t("正文提及", "Items mentioned in quest text");

const panelId = "quest-items";
const stageKey = (row: Match) => row.character_id + "/" + row.stage_id;
const itemKey = (row: Match) => row.entity_id + "/" + stageKey(row);

function combine(links: QuestItem[], textItems: TextMatch[]) {
  const linked = new Set(links.map(itemKey));
  return [...links, ...textItems.filter(match => !linked.has(itemKey(match)))];
}

function stageLink(item: Match, key: string, label: string) {
  const link = textLink(entryHash(item.character_id) + "?anchor=" + encodeURIComponent(questStageAnchor(key)), label);
  link.dataset.topicKey = "stage/" + stageKey(item) + "/" + key;
  return link;
}

function choiceLabel(choice: Omit<RewardBranch, "stage_id">) {
  const kind = choice.kind === "failure" ? t("失败分支", "Failure branch")
    : choice.kind === "exclusive" ? t("互斥选择", "Exclusive choice") : t("可选分支", "Optional branch");
  return [kind, localizedName(choice.label_zh, choice.label_en, "", "")].filter(Boolean).join(" · ");
}

function checks(item: QuestItem) {
  const box = node("details", "quest-items__checks");
  const title = node("summary", "", item.branches.length || item.checks.some(check => check.alternatives.length)
    ? t("分支与提醒", "View decision") : item.checks.length ? t("前序提醒", "Earlier warnings") : t("本步提醒", "Warning"));
  box.append(title);
  const warning = (id: string) => {
    const note = item.warnings.find(w => w.stage_id === id);
    return localizedName(note?.warning_zh, note?.warning_en, "查看注意事项", "Check the warning");
  };
  for (const branch of item.branches) {
    const line = node("p");
    line.append(stageLink(item, branch.stage_id, choiceLabel(branch)));
    box.append(line);
  }
  for (const check of item.checks) {
    const line = node("p");
    line.append(stageLink(item, check.stage_id, stepNumber(check.display_order)));
    for (const choice of check.alternatives) line.append(" · " + choiceLabel(choice));
    if (check.has_warning) line.append(" · " + warning(check.stage_id));
    box.append(line);
  }
  if (item.has_warning) box.append(node("p", "", t("本步提醒 · ", "Warning · ") + warning(item.stage_id)));
  if (box.childElementCount > 1) return box;
}

function itemLink(item: Match, locale: Locale) {
  const name = articleName(item);
  const mentioned = item.relation === "text_mention";
  const anchor = mentioned ? "section-quest-item-mentions" : "section-quest-rewards";
  const link = textLink(entryHash(item.entity_id) + "?anchor=" + anchor, "");
  const label = node("span", "", name);
  link.dataset.topicKey = mentioned ? "text/" + itemKey(item) : item.reward_id + "/" + item.stage_id + "/0";
  if (item.relation === "reward" && item.amount && item.amount > 1) label.append(" × " + item.amount);
  const note = mentioned ? mentionNote(item, locale) : entryTypeLabel(item.entity_type);
  if (note) label.append(node("small", "topic-note", note));
  link.append(icon(item.entity_id, name, item.entity_type), label);
  return link;
}

function stepRow(matches: Match[], locale: Locale) {
  const item = matches[0]!;
  const row = node("li", "quest-items__row");
  const detail = node("div", "quest-items__step");
  const quest = localizedName(item.quest_name, item.quest_name_en, "", "");
  const actor = localizedName(item.character_name, item.character_name_en, "", "");
  const title = localizedName(item.title_zh, item.title_en, "", "");
  const heading = [actor, stepNumber(item.display_order)].join(" · ");
  const stage = stageLink(item, item.stage_id, heading);
  const redundantQuest = actor.includes(quest.replace(/的任务$/, ""));
  const description = [item.scope === "dlc" && scopeName(item.scope), !redundantQuest && quest, title].filter(Boolean);
  stage.append(node("small", "topic-note", [...new Set(description)].join(" · ")));
  detail.append(stage);
  const items = node("div", "quest-items__links");
  for (const kind of relations) {
    const entries = matches.filter(row => kindOf(row) === kind);
    if (!entries.length) continue;
    const group = node("div", "quest-items__group");
    const names = node("div", "quest-items__names");
    names.append(...entries.map(entry => itemLink(entry, locale)));
    group.append(node("span", "topic-note", relationName(kind)), names);
    items.append(group);
  }
  row.append(detail, items);
  const structured = matches.find((m): m is QuestItem => m.relation !== "text_mention");
  const warnings = structured && checks(structured);
  if (warnings) row.append(warnings);
  if (item.script_verification_status === "conflicted") {
    row.append(node("p", "quest-items__conflict", t("说法不一，请核对支线。", "Sources disagree. Check the quest.")));
  }
  return row;
}

function requestedItems(query: URLSearchParams, build: string) {
  if (query.getAll("edition").length !== 1 || query.get("edition") !== build
    || query.getAll("items").length !== 1 || query.getAll("find").length > 1) return;
  const kind = query.get("items");
  const term = query.get("find") ?? "";
  if (term.length > 128 || !kind || !["all", ...relations].includes(kind)) return;
  return { term, kind: kind === "all" ? "" : kind };
}

function savedItems(options: Options, build: string) {
  const view = options.read();
  if (view?.id !== "quest-choices" || view.build !== build || !view.filter || view.filter.group !== view.selected
    || typeof view.filter.term !== "string") return;
  if (view.selected === panelId) return { ...view.filter, focus: view.focus, expanded: view.expanded, top: view.top };
  if (view.selected === "quest-text-items") return { term: view.filter.term, kind: "mention", focus: view.focus, expanded: false, top: view.top };
}

function restoreLink(host: HTMLElement, key: string, expanded?: boolean, top?: number) {
  if (!host.isConnected || (document.activeElement !== document.body && document.activeElement?.id !== "main-content")) return;
  const links = [...host.querySelectorAll<HTMLAnchorElement>("a[data-topic-key]")];
  const find = (id: string) => links.find(link => link.dataset.topicKey === id);
  let target = find(key);
  if (!target) {
    // Earlier topic visits saved a mention by member and step, or a reward by link order.
    const [item, second, third] = key.split("/");
    if (!second) target = links.find(link => link.dataset.topicKey?.startsWith("text/" + item + "/"));
    else if (second.startsWith("er:npc:")) target = find(["stage", second, third, third].join("/"));
    else if (second.startsWith("er:quest:")) {
      const row = find([item, second, 0].join("/"))?.closest("li");
      target = row?.querySelectorAll<HTMLAnchorElement>(".quest-items__step a, .quest-items__checks a")[Number(third) - 1];
    }
  }
  if (!target) return;
  const warnings = target.closest("li")?.querySelector<HTMLDetailsElement>(".quest-items__checks");
  if (warnings && (expanded || warnings.contains(target))) warnings.open = true;
  target.focus({ preventScroll: true });
  const offset = topicOffset(target, top);
  if (offset === undefined) target.scrollIntoView?.({ block: "center", behavior: "instant" });
  else scrollBy({ top: offset, behavior: "instant" });
}

function resultsFor(items: Match[], term: string, select: HTMLSelectElement, locale: Locale) {
  const tokens = term.trim().split(/\s+/).map(aliasKey).filter(Boolean);
  const groups = new Map<string, Match[]>();
  const counts = new Map<string, number>();
  for (const item of items) {
    const kind = kindOf(item);
    const keys = [item.name, item.name_en, item.character_name, item.character_name_en, item.quest_name,
      item.quest_name_en, item.title_zh, item.title_en, stepNumber(item.display_order), entryTypeLabel(item.entity_type),
      relationName(kind), scopeName(item.scope), item.relation === "text_mention" ? mentionNote(item, locale) : ""].map(aliasKey);
    if (!tokens.every(token => keys.some(key => key.includes(token)))) continue;
    counts.set(kind, (counts.get(kind) ?? 0) + 1);
    if (select.value && kind !== select.value) continue;
    const key = stageKey(item);
    const matches = groups.get(key) ?? [];
    matches.push(item);
    groups.set(key, matches);
  }
  for (const option of select.options) {
    if (!option.value) continue;
    const total = counts.get(option.value);
    option.textContent = relationName(option.value) + (tokens.length && total ? " · " + total : "");
  }
  return [...groups.values()].sort((left, right) => {
    const a = left[0]!, b = right[0]!;
    return relations.indexOf(kindOf(a)) - relations.indexOf(kindOf(b))
      || a.character_name.localeCompare(b.character_name) || a.quest_id.localeCompare(b.quest_id)
      || a.display_order - b.display_order || stageKey(a).localeCompare(stageKey(b));
  });
}

export function mountQuestItems(root: HTMLElement, options: Options, build: string, signal: AbortSignal) {
  const { api } = options;
  const locale = isEn() ? "en" : "zh";
  const active = () => !signal.aborted && api.datasetId === "eldenring" && !options.readingOnly
    && options.topic === "quest-choices" && !!build && isEn() === (locale === "en");
  if (!active() || (!api.questItems && !api.questTextItems)) return;
  const prior = savedItems(options, build);
  if (!options.query.has("items") && !prior) return;
  const saved = prior ?? requestedItems(options.query, build);
  const body = node("section", panelId);
  body.ariaLabel = t("支线物品", "Quest step items");
  const search = node("input", "quest-items__search");
  search.type = "search";
  search.autocomplete = "off";
  search.maxLength = 128;
  search.ariaLabel = search.placeholder = t("物品、人物或支线", "Find an item, character or quest");
  search.value = saved?.term.slice(0, search.maxLength) ?? "";
  const select = control("quest-items__kind", t("全部来源", "All records"), [...relations], relationName, saved?.kind ?? null);
  const tools = node("div", "quest-items__tools");
  tools.append(search, select);
  const status = node("div", "topic-note quest-items__status");
  status.role = "status";
  const results = node("ul", "quest-items__results");
  body.append(tools, status, results);
  root.append(body);

  let links: QuestItem[] | undefined;
  let mentions: TextMatch[] | undefined;
  const icons = new Map<string, EntrySummaryItem>();
  let busy = false;
  let focus = typeof prior?.focus === "string" ? prior.focus : undefined;
  function render() {
    if (!active()) return;
    const groups = resultsFor(combine(links ?? [], mentions ?? []), search.value, select, locale);
    results.replaceChildren(...groups.map(rows => stepRow(rows, locale)));
    paintIcons(results, icons);
    status.replaceChildren();
    if (busy) {
      status.append(t("正在查找支线物品…", "Loading quest items…"));
      return;
    }
    const missing = !links && !mentions ? t("支线物品", "Quest step items")
      : !links ? t("奖励和攻略关联", "Quest step items") : !mentions ? relationName("mention") : "";
    if (missing) {
      status.append(t("暂时无法读取" + missing + "。", "Cannot load " + missing + ". "),
        button(t("重试", "Retry"), () => {
          search.focus({ preventScroll: true });
          void load();
        }, "text-link"));
    } else if (!groups.length) {
      status.append(t("未找到符合条件的物品。", "No matches. Try another name or source."));
    }
    if (groups.some(rows => rows.some(row => row.relation !== "reward"))) {
      status.append(node("span", "", t("攻略或正文提及的物品未必能在这一步获得。", "These links may include purchases or drops.")));
    }
    if (focus) {
      restoreLink(root, focus, prior?.expanded, prior?.top);
      focus = undefined;
    }
  }

  async function load() {
    if (busy || (links && mentions) || !active()) return;
    busy = true;
    body.setAttribute("aria-busy", "true");
    render();
    const [rewards, textItems] = await Promise.allSettled([
      (async () => links ?? directory(await api.questItems?.(signal), build))(),
      (async () => mentions ?? questTextDirectory(await api.questTextItems?.(signal), build, locale))(),
    ]);
    if (!active()) return;
    if (rewards.status === "fulfilled") links = rewards.value;
    if (textItems.status === "fulfilled") mentions = textItems.value;
    busy = false;
    body.removeAttribute("aria-busy");
    render();
    const items = combine(links ?? [], mentions ?? []).filter(row => !icons.has(row.entity_id));
    if (!api.entrySummaries || !items.length) return;
    const summaries = await api.entrySummaries([...new Set(items.map(row => row.entity_id))], signal, build).catch(() => undefined);
    if (!summaries || !active()) return;
    for (const item of items) {
      const entry = summaries.get(item.entity_id);
      if (entry?.entity_id === item.entity_id && entry.entity_type === item.entity_type && !entry.mod_item) {
        icons.set(item.entity_id, entry);
      }
    }
    paintIcons(results, icons);
  }

  function filter() {
    focus = undefined;
    render();
    const query = new URLSearchParams({ items: select.value || "all", edition: build });
    if (search.value.trim()) query.set("find", search.value.trim());
    options.write({
      id: "quest-choices", selected: panelId, build, y: scrollY, offset: 0,
      filter: { group: panelId, term: search.value, kind: select.value },
    }, topicHash("quest-choices", query));
  }
  watchSearch(search, filter, signal);
  select.onchange = filter;
  root.addEventListener("click", event => {
    if (!active() || !plainClick(event) || !(event.target instanceof Element)) return;
    const link = event.target.closest<HTMLAnchorElement>("a[data-topic-key]");
    if (!link) return;
    options.write({
      id: "quest-choices", selected: panelId, build, y: scrollY, offset: 0, focus: link.dataset.topicKey,
      top: link.getBoundingClientRect().top,
      expanded: !!link.closest("li")?.querySelector(".quest-items__checks[open]"),
      filter: { group: panelId, term: search.value, kind: select.value },
    }, location.hash);
  }, { signal });
  void load();
}
