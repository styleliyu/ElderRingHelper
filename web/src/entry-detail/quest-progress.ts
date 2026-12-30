import type { DatasetChoice, DetailSection, EntryDetailResponse, QuestlineData } from "../api/types";
import { button, element, statusElement, textLink } from "../dom";
import { t } from "../i18n";
import { journalSteps, questTargets, stepAlert } from "../quest-journal-steps";
import { entryHash } from "../router";
import { mountBranchChoices, type RouteChange } from "./quest-branch-choice";

export type QuestDataset = Pick<DatasetChoice, "id" | "version" | "release" | "capabilities"> & { available?: boolean };
type Bookmark = [id: string, time: number];

export function questProgressPrefix(dataset: QuestDataset) {
  const { id, release, version, capabilities } = dataset;
  // Shared readers can also have the local-full profile. Only local requests receive these capabilities.
  if (id !== "eldenring" || dataset.available !== true || (release && release.dataset !== id)
      || !capabilities || !(capabilities.quest_rewards === true || capabilities.quest_places === true)
      || capabilities.catalog_names_only || capabilities.detail === false) return;
  return "elden-rag:quest-progress:v1:" + JSON.stringify([id, release?.game, release?.release, version]).slice(0, -1) + ",";
}

export function questProgressKey(prefix: string, detail: EntryDetailResponse, source: DetailSection) {
  const quest = source.data?.quest_id;
  if (source.kind !== "questline" || (source.availability !== "available" && source.availability !== "partial")
    || typeof quest !== "string" || !/^er:quest:[a-z0-9][a-z0-9._-]*$/.test(quest)
    || !detail.build_id?.trim() || detail.profile !== "local-full" || detail.status !== "found"
    || detail.schema_version !== "entry-detail-v1" || detail.entry.entity_type !== "character"
    || !["available", "partial"].includes(detail.entry.availability)
    || ("dataset_id" in detail && detail.dataset_id !== "eldenring")
    || (source.data?.scope !== "base_game" && source.data?.scope !== "dlc")) return;
  const actors = source.data?.characters;
  if (!Array.isArray(actors) || !actors.some(actor =>
    actor?.role === "character" && actor.entity_id === detail.entry.entity_id)) return;
  return prefix + JSON.stringify([
    detail.build_id, detail.data_version, detail.profile, source.context?.game_version, source.data?.scope, quest,
  ]).slice(1);
}

function isBookmark(value: unknown): value is Bookmark {
  return Array.isArray(value) && value.length === 2 && typeof value[0] === "string"
    && Number.isSafeInteger(value[1]) && value[1] >= 0;
}

export function readQuestProgress(key: string) {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? "[]");
    const legacy = Array.isArray(value);
    const checks: unknown = legacy ? value : value?.done;
    if (!Array.isArray(checks) || (!legacy && typeof value?.entry !== "string")) return;
    const done = new Map<string, number>();
    for (const check of checks) {
      const pair = typeof check === "string" ? [check, value.updated ?? 0] : check;
      if (!isBookmark(pair)) return;
      done.set(pair[0], pair[1]);
    }
    const bookmark: Bookmark | undefined = isBookmark(value?.bookmark) && !done.has(value.bookmark[0])
      ? value.bookmark : undefined;
    const choices = new Map<string, number>();
    let updated = Math.max(bookmark?.[1] ?? 0, [...done.values()].at(-1) ?? 0);
    if (Array.isArray(value?.choices)) {
      for (const choice of value.choices) {
        if (!isBookmark(choice) || !choice[0].trim()) continue;
        choices.set(choice[0], choice[1]);
        updated = Math.max(updated, choice[1]);
      }
    }
    return { done, entry: legacy ? null : String(value.entry), bookmark, choices, updated };
  } catch { /* Keep page-only progress when storage is unavailable. */ }
}

export function mountQuestProgress(
  section: HTMLElement, datasetId: string, detail: EntryDetailResponse, dataset?: DatasetChoice,
) {
  const reading = section.matches(".quest-reading") ? section : section.querySelector<HTMLElement>(".quest-reading");
  const quest = reading?.dataset.questId;
  const heading = reading?.querySelector(".questline-heading");
  if (!reading || !quest || !heading || reading.querySelector(".quest-done")) return;
  const notes = heading.querySelector(".quest-notes-toggle");
  if (notes) notes.id = quest + "-notes";
  const prefix = dataset && questProgressPrefix(dataset);
  const [source, duplicate] = detail.sections.filter(item => item.kind === "questline" && item.data?.quest_id === quest);
  if (!prefix || !source || duplicate || dataset?.id !== datasetId) return;
  const key = questProgressKey(prefix, detail, source);
  if (!key) return;
  const rows = [...reading.querySelectorAll<HTMLElement>(".questline-stages > .questline-stage")];
  const ids = new Set(rows.map(stage => stage.id));
  if (!ids.size || ids.has("") || ids.size !== rows.length) return;
  const visible = journalSteps(source.data as unknown as QuestlineData, ids);
  if (visible.length !== ids.size) return;
  const fields = rows.flatMap(stage => {
    const header = stage.querySelector(".questline-stage__heading");
    const index = header?.querySelector(".quest-step__index");
    const title = header?.querySelector(".quest-step__title");
    return header && index && title ? [{ stage, header, index, title }] : [];
  });
  if (fields.length !== rows.length) return;
  const steps = fields.map(({ stage, header, index, title }) => {
    const { id } = stage;
    const name = `${index.textContent}. ${title.textContent}`;
    const label = element("label", "quest-done");
    const check = element("input");
    check.type = "checkbox";
    check.id = id + "-done";
    check.autocomplete = "off";
    check.setAttribute("aria-label", t("完成步骤 ", "Complete step ") + name);
    index.replaceWith(label);
    label.append(check, index);
    check.onchange = () => change(id, check.checked, stage);
    const pin = button("", () => change(id, "bookmark", stage), "text-link quest-resume-here");
    pin.id = id + "-pin";
    pin.setAttribute("aria-label", t("续读位置 · ", "Reading bookmark · ") + name);
    header.append(pin);
    return { id, stage, label, check, pin };
  });
  const resume = textLink("", "", "text-link quest-resume");
  const summary = reading.closest("details[data-section-kind=questline]")?.querySelector<HTMLElement>(":scope > summary[data-start]");
  const start = summary?.dataset.start;
  const notice = statusElement("small", "muted", t("进度仅本页有效", "Progress is only available on this page"));

  const saved = readQuestProgress(key);
  let done = saved?.done ?? new Map<string, number>();
  let bookmark = saved?.bookmark;
  let choices = saved?.choices ?? new Map<string, number>();
  const save = () => localStorage.setItem(key, JSON.stringify({
    entry: detail.entry.entity_id, done: [...done], bookmark,
    choices: choices.size ? [...choices] : undefined,
  }));
  // Older checklists have no character ID. Bind only on a verified visit, without promoting the quest.
  if (saved && !saved.entry && [...done.keys()].some(id => ids.has(id))) {
    try { save(); } catch { /* Existing checks remain usable. */ }
  }

  const change = (id: string, checked: boolean | "bookmark" | RouteChange, stage: HTMLElement) => {
    if (!dataset || questProgressPrefix(dataset) !== prefix || questProgressKey(prefix, detail, source) !== key) return;
    if (!notice.parentNode) {
      const current = readQuestProgress(key);
      if (current) {
        done = current.done;
        bookmark = current.bookmark;
        choices = current.choices;
      }
    }
    if (typeof checked === "object") {
      if (checked.remove) choices.delete(checked.id);
      else {
        for (const sibling of checked.group) choices.delete(sibling);
        choices.set(checked.id, Date.now());
      }
    } else if (checked === "bookmark") {
      if (!done.has(id)) bookmark = bookmark?.[0] === id ? undefined : [id, Date.now()];
    } else {
      done.delete(id);
      if (checked) done.set(id, Date.now());
      if (checked && bookmark?.[0] === id) bookmark = undefined;
    }
    try {
      if (done.size || bookmark || choices.size) save();
      else localStorage.removeItem(key);
      notice.remove();
    } catch {
      stage.prepend(notice);
    }
    render();
  };

  const paintRoutes = mountBranchChoices(detail.entry, visible, rows, (stage, choice) => change(stage.id, choice, stage));
  const render = () => {
    for (const { id, stage, label, check, pin } of steps) {
      check.checked = done.has(id);
      stage.toggleAttribute("data-quest-done", check.checked);
      label.title = check.checked ? t("撤销完成", "Undo completion") : t("标记完成", "Mark complete");
      const pinned = bookmark?.[0] === id;
      pin.hidden = check.checked;
      pin.setAttribute("aria-pressed", String(pinned));
      pin.title = pinned ? t("取消续读位置", "Remove bookmark") : t("从这里续读", "Resume here");
    }
    const plan = paintRoutes(choices);
    const [target] = questTargets(visible, done, bookmark?.[0], plan);
    if (summary && start !== undefined) {
      summary.dataset.start = target
        ? t(`续读位置 · 第 ${target.step.order} 步`, `Reading position · Step ${target.step.order}`)
        : start;
    }
    if (!target) {
      resume.remove();
      return;
    }
    const { step, title } = target;
    const hint = stepAlert(step, done, plan);
    resume.href = entryHash(detail.entry.entity_id) + "?anchor=" + encodeURIComponent(step.id);
    resume.dataset.questAnchor = step.id;
    resume.title = step.name;
    resume.textContent = hint ? title + " · " + hint : title;
    if (!resume.parentNode) heading.insertBefore(resume, heading.querySelector(":scope > .entry-name-en"));
  };
  render();
}
