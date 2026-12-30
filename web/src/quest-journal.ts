import { temporaryFailure, type ApiClient } from "./api/client";
import type { EntryDetailResponse, QuestlineData } from "./api/types";
import { button, deferWhilePressed, element, textLink } from "./dom";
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

  let saved = history.state?.questJournal;
  let restore: (() => void) | undefined;
  if (saved) {
    history.replaceState({ ...history.state, questJournal: undefined }, "");
    for (const type of ["pointerdown", "keydown", "wheel", "touchstart"]) {
      window.addEventListener(type, () => { saved = undefined; }, { signal, passive: true, once: true });
    }
  }

  function trackReading(row: HTMLElement, key: string) {
    const panel = row.querySelector("details");
    // The same step can appear in the summary, the checklist and an earlier-item reminder.
    const matches = (hash: string) => [...row.querySelectorAll("a")].filter(link => link.hash === hash);
    row.addEventListener("click", event => {
      const link = event.target instanceof Element && event.target.closest("a");
      if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.defaultPrevented) return;
      const questJournal = { key, hash: link.hash, index: matches(link.hash).indexOf(link), top: link.getBoundingClientRect().top,
        open: panel?.open, filter: row.querySelector("select")?.value };
      const state = history.state;
      history.replaceState({ ...state, questJournal, savedView: state?.savedView && { ...state.savedView, key: undefined } }, "");
    });
    if (saved?.key !== key || !Number.isFinite(saved.top) || !Number.isSafeInteger(saved.index)) return;
    restore = () => {
      if (!saved || !row.isConnected || (document.activeElement !== document.body && !row.contains(document.activeElement))) return;
      if (panel) panel.open = saved.open === true;
      const filter = row.querySelector("select");
      if (filter && filter.value !== saved.filter && [...filter.options].some(option => option.value === saved.filter)) {
        filter.value = saved.filter;
        filter.dispatchEvent(new Event("change"));
      }
      const link = matches(saved.hash)[saved.index];
      if (!link || link.closest("[hidden],details:not([open])")) return;
      link.focus({ preventScroll: true });
      window.scrollBy({ top: link.getBoundingClientRect().top - saved.top, behavior: "instant" });
    };
  }

  function addRemoval(row: HTMLElement, name: string, key: string, progress: Progress, refresh: () => HTMLElement | undefined) {
    const actions = element("div", "quest-journal__actions");
    const remove = button(t("清除进度", "Clear progress"), () => {
      const cancel = button(t("取消", "Cancel"), () => {
        actions.replaceChildren(remove);
        remove.focus();
      }, "text-link");
      const confirm = button(t("确认清除", "Confirm"), () => {
        if (!active()) return;
        if (!currentProgress(key, progress)) {
          const latest = refresh();
          const note = element("small", "muted", latest ? "进度已更新，未清除。" : "进度有变，请重新打开收藏页。");
          if (latest) latest.prepend(note);
          else actions.replaceChildren(note);
          note.tabIndex = -1;
          note.focus();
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
        if (!list.childElementCount && !section.querySelector(":scope > [role=status]")) section.remove();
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
    const pending = records(prefix, build);
    if (!pending.length) return;
    const update = deferWhilePressed(section, signal).run;
    const canReadItems = () => active() && dataset.capabilities?.quest_rewards === true
      && dataset.capabilities.wiki_topics === true;
    const items = journalItemReader(api, build, signal, canReadItems);
    const show = (key: string, detail: EntryDetailResponse, quest: QuestlineData, previous?: HTMLElement): HTMLElement | undefined => {
      const entry = detail.entry.entity_id;
      const progress = readQuestProgress(key);
      if (progress?.entry !== entry) return;
      const current = journalRow(owner, detail, quest, progress);
      if (!current) return;
      trackReading(current.row, key);
      addRemoval(current.row, current.name, key, progress, () => show(key, detail, quest, current.row));
      if (previous) previous.replaceWith(current.row);
      else list.append(current.row);
      if (!section.parentNode) host.append(section);
      restore?.();
      void items(entry, quest, current.steps).then(groups => update(() => {
        if (!groups.size || !canReadItems() || current.row.parentNode !== list) return;
        if (!currentProgress(key, progress)) return;
        showJournalItems(current, groups);
        restore?.();
      })).catch(() => { /* Keep the current checklist when its optional directory is unavailable. */ });
      return current.body;
    };
    const notice = element("p", "muted", t("有支线暂时无法读取。", "Some quests couldn't be loaded."));
    const retry = button(t("重试", "Retry"), () => { if (!retry.ariaDisabled) void read(); }, "text-link");
    notice.setAttribute("role", "status");
    notice.append(retry);
    const read = async () => {
      retry.ariaDisabled = "true";
      retry.textContent = t("重试中…", "Retrying…");
      let first: HTMLElement | undefined;
      for (const record of pending.splice(0)) {
        const { key, entry } = record;
        if (!active()) return;
        try {
          const detail = await api.entryDetail!<EntryDetailResponse>(entry, new URLSearchParams({ include: "questline" }), signal);
          if (!active()) return;
          if (detail.build_id !== build || detail.entry.entity_id !== entry) continue;
          const sources = detail.sections.filter(source => questProgressKey(prefix, detail, source) === key);
          if (sources.length !== 1) continue;
          const body = show(key, detail, sources[0]!.data as unknown as QuestlineData);
          first ??= body;
        } catch (error) {
          if (temporaryFailure(error)) pending.push(record);
        }
      }
      if (!active()) return;
      if (pending.length) {
        retry.ariaDisabled = null;
        retry.textContent = t("重试", "Retry");
        if (!notice.parentNode) section.append(notice);
        if (!section.parentNode) host.append(section);
      } else {
        const focused = retry === document.activeElement;
        notice.remove();
        if (!list.childElementCount) section.remove();
        if (focused) (first?.querySelector("a") ?? host.querySelector<HTMLElement>("summary, button"))?.focus();
      }
    };
    await read();
  };
  void load().catch(() => { /* An unconfirmed build cannot open a local checklist. */ });
  return () => { controller.abort(); section.remove(); };
}
