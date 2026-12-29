import type { ApiClient } from "./api/client";
import type { EntryDetailResponse, QuestlineData } from "./api/types";
import { button, element, textLink } from "./dom";
import { branchPlan } from "./entry-detail/quest-branch-choice";
import {
  questProgressKey, questProgressPrefix, readQuestProgress, type QuestDataset,
} from "./entry-detail/quest-progress";
import { questGuideName, questRouteLabel } from "./entry-detail/quest-wording";
import { isEn, localizedName, t } from "./i18n";
import { journalItemReader, showJournalItems } from "./quest-journal-items";
import {
  branchLabel, journalPending, journalSteps, questTargets, routeConflict, stepAlert, type JournalStep,
} from "./quest-journal-steps";
import { datasetHref, entryHash } from "./router";
import "./quest-journal.css";

type JournalApi = Partial<Pick<ApiClient, "datasetId" | "entryDetail" | "diagnostics" | "questItems">>;
type Progress = NonNullable<ReturnType<typeof readQuestProgress>>;

function records(prefix: string, build: string) {
  const edition = prefix + JSON.stringify(build) + ",";
  const result: { key: string; entry: string; updated: number }[] = [];
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(edition)) continue;
      try {
        const rest = JSON.parse("[" + key.slice(edition.length));
        if (rest.length !== 5 || rest[1] !== "local-full" || !["base_game", "dlc"].includes(rest[3])
            || !/^er:quest:[a-z0-9][a-z0-9._-]*$/.test(rest[4])) continue;
      } catch { continue; }
      const saved = readQuestProgress(key);
      if (saved?.entry && (saved.done.size || saved.bookmark || saved.choices.size)
          && /^er:(?:npc|character):[a-z0-9][a-z0-9._:-]{0,180}$/i.test(saved.entry)) {
        result.push({ key, entry: saved.entry, updated: saved.updated });
      }
    }
  } catch { return []; }
  return result.sort((a, b) => b.updated - a.updated);
}

function currentProgress(key: string, progress: Progress) {
  const saved = readQuestProgress(key);
  const same = (a: ReadonlyMap<string, number>, b: ReadonlyMap<string, number>) =>
    a.size === b.size && [...a].every(([id, time]) => b.get(id) === time);
  return !!saved && saved.entry === progress.entry && saved.updated === progress.updated
    && saved.bookmark?.[0] === progress.bookmark?.[0] && saved.bookmark?.[1] === progress.bookmark?.[1]
    && same(saved.done, progress.done) && same(saved.choices, progress.choices);
}

function journalRow(owner: string, detail: EntryDetailResponse, quest: QuestlineData, progress: Progress) {
  const { done, bookmark, choices } = progress;
  const steps = journalSteps(quest);
  const plan = branchPlan(steps, choices);
  const targets = questTargets(steps, done, bookmark?.[0], plan);
  if (!targets.length) return;
  const actor = localizedName(detail.entry.name_zh, detail.entry.name_en, "", "");
  const original = localizedName(quest.name_zh, quest.name_en, actor, actor);
  const name = isEn() ? original : questGuideName(quest.quest_id, original);
  if (!name) return;
  const row = element("li", "quest-journal__quest");
  const body = element("div", "quest-journal__body");
  const links = element("div", "quest-journal__links");
  const order = (step: JournalStep) => t(`第 ${step.order} 步`, `Step ${step.order}`);
  const stepHref = (step: JournalStep) =>
    datasetHref(owner, entryHash(detail.entry.entity_id) + "?anchor=" + encodeURIComponent(step.id));
  const selected = new Map<JournalStep, string[]>();
  for (const choice of plan.selected) {
    const label = localizedName(choice.edge.label_zh, choice.edge.label_en, "", "");
    const action = isEn() ? label : questRouteLabel(choice.edge, label);
    const labels = selected.get(choice.from) ?? [];
    labels.push(action || choice.target.name || order(choice.target));
    selected.set(choice.from, labels);
  }
  function selectionLabel(step: JournalStep) {
    const choices = selected.get(step);
    if (choices) return "已选 " + choices.join("、") + " · 改选";
  }
  function stepLink(step: JournalStep, title: string) {
    const link = textLink(stepHref(step), step.name ? title + " · " + step.name : title);
    const info = [branchLabel(step, plan), stepAlert(step, done, plan)].filter(Boolean);
    if (info.length) link.append(element("span", "quest-journal__alert", " · " + info.join(" · ")));
    const chosen = selectionLabel(step);
    link.ariaLabel = [name, link.textContent, chosen].filter(Boolean).join(" · ");
    if (chosen) link.append(element("span", "quest-journal__selection", chosen));
    return link;
  }
  for (const { step, title } of targets) links.append(stepLink(step, title));
  const highlighted = new Set(targets.map(item => item.step));
  const latest = plan.selected.find(choice => !plan.unresolved.has(choice.from.id));
  for (const step of steps) {
    if (highlighted.has(step) || plan.other.has(step.id) || plan.unresolved.has(step.id)) continue;
    const selection = selectionLabel(step);
    const conflict = routeConflict(step, done, plan);
    if (selection && !conflict) {
      if (latest?.from !== step && !step.routes.some(route => highlighted.has(route.target))) continue;
      const link = textLink(stepHref(step), order(step) + " · " + selection, "text-link quest-journal__selection");
      link.ariaLabel = name + " · " + link.textContent;
      links.append(link);
      continue;
    }
    const leadsHere = step.routes.some(route => highlighted.has(route.target))
      && step.routes.some(route => ["exclusive", "failure"].includes(route.edge.transition_type));
    if (leadsHere || conflict) links.append(stepLink(step, order(step)));
  }
  body.append(links);
  const unchecked = journalPending(steps, done, plan);
  const decisions = new Set(steps.filter(step => !plan.other.has(step.id) && !plan.unresolved.has(step.id)
    && (step.routes.length > 1 || step.routes.some(route => route.edge.transition_type !== "normal")
      || step.data.script_verification_status === "conflicted" || step.data.warning_zh?.trim() || step.data.warning_en?.trim())));
  const reviewLinks = new Map<JournalStep, HTMLAnchorElement>();
  const reviewLink = (step: JournalStep) => stepLink(step,
    done.has(step.id) ? t("已勾 · ", "Checked · ") + order(step) : order(step));
  const view = { row, name, body, steps, done, plan, decisions, unchecked, reviewLinks, reviewLink, stepHref };
  if (steps.some(step => !highlighted.has(step))) showJournalItems(view, new Map());
  row.append(element("strong", "", name), body);
  return view;
}

export function mountQuestJournal(
  host: HTMLElement, api: JournalApi | undefined, dataset: QuestDataset | undefined,
): () => void {
  const owner = dataset?.id;
  const prefix = dataset && questProgressPrefix(dataset);
  if (!dataset || !owner || !prefix || !api?.entryDetail || !api.diagnostics || api.datasetId !== owner) return () => {};
  const controller = new AbortController();
  const { signal } = controller;
  const active = () => !signal.aborted && api.datasetId === owner && questProgressPrefix(dataset) === prefix;
  const section = element("section", "quest-journal");
  const list = element("ul");
  section.append(element("h2", "", t("继续支线", "Resume quests")), list);

  function addRemoval(row: HTMLElement, name: string, key: string, progress: Progress) {
    const actions = element("div", "quest-journal__actions");
    const remove = button(t("清除进度", "Clear progress"), () => {
      const cancel = button(t("取消", "Cancel"), () => {
        actions.replaceChildren(remove);
        remove.focus();
      }, "text-link");
      const confirm = button(t("确认清除", "Confirm"), () => {
        if (!active()) return;
        if (!currentProgress(key, progress)) {
          actions.replaceChildren(element("span", "muted", "进度有变化，请重新打开收藏"));
          return;
        }
        try { localStorage.removeItem(key); }
        catch {
          actions.replaceChildren(element("span", "muted", t("未能清除", "Could not clear")), cancel);
          cancel.focus();
          return;
        }
        const next = row.nextElementSibling ?? row.previousElementSibling;
        row.remove();
        if (!list.childElementCount) section.remove();
        (next?.querySelector("a") ?? host.querySelector<HTMLElement>("summary, button"))?.focus();
      }, "text-link");
      actions.replaceChildren(confirm, cancel);
      cancel.focus();
    }, "text-link");
    remove.setAttribute("aria-label", t(`清除「${name}」的支线进度`, `Clear progress for ${name}`));
    actions.append(remove);
    row.append(actions);
  }

  const load = async () => {
    const diagnostics = await api.diagnostics!(signal);
    const build = diagnostics.detail?.build_id;
    if (!active() || diagnostics.status !== "ready" || diagnostics.detail?.status !== "ready"
        || diagnostics.profile !== "local-full" || diagnostics.capabilities.quest_player_enabled !== true
        || typeof build !== "string" || !build.trim()) return;
    const canReadItems = () => active() && dataset.capabilities?.quest_rewards === true
      && dataset.capabilities.wiki_topics === true;
    const items = journalItemReader(api, build, signal, canReadItems);
    for (const { key, entry } of records(prefix, build)) {
      if (!active()) return;
      try {
        const detail = await api.entryDetail!<EntryDetailResponse>(entry, new URLSearchParams({ include: "questline" }), signal);
        if (!active()) return;
        if (detail.build_id !== build || detail.entry.entity_id !== entry) continue;
        const sources = detail.sections.filter(source => questProgressKey(prefix, detail, source) === key);
        if (sources.length !== 1) continue;
        const progress = readQuestProgress(key);
        if (progress?.entry !== entry) continue;
        const quest = sources[0]!.data as unknown as QuestlineData;
        const current = journalRow(owner, detail, quest, progress);
        if (!current) continue;
        addRemoval(current.row, current.name, key, progress);
        list.append(current.row);
        if (!section.parentNode) host.append(section);
        void items(entry, quest, current.steps).then(groups => {
          if (!groups.size || !canReadItems() || current.row.parentNode !== list) return;
          if (!currentProgress(key, progress)) return;
          showJournalItems(current, groups);
        }).catch(() => { /* Keep the current checklist when its optional directory is unavailable. */ });
      } catch { /* Never substitute local labels for a missing or restricted entry. */ }
    }
  };
  void load().catch(() => { /* An unconfirmed build cannot open a local checklist. */ });
  return () => { controller.abort(); section.remove(); };
}
