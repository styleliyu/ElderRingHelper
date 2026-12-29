import type { ApiClient } from "../api/client";
import { characterId, questId, stageOf } from "../api/quest-directory";
import type { DatasetChoice, EntryDetailResponse, QuestlineData, QuestStageData } from "../api/types";
import { count, fields, text } from "../api/wiki-validation";
import { element, textLink } from "../dom";
import { isEn } from "../i18n";
import { entryHash } from "../router";
import { questStageAnchor } from "./quest-text";
import { questGuideName, questProse } from "./quest-wording";

interface Passage {
  quest_id: string;
  stage_id: string;
  display_order: number;
  source_character_id: string;
  source_character_name: string;
  field_path: "next_zh" | "warning_zh" | "hint_zh" | "recap_zh";
  start: number;
  end: number;
  label: string;
  character_id: string;
  target_quest_id: string;
}

function passage(row: unknown): row is Passage {
  return fields(row, ["quest_id", "stage_id", "display_order", "source_character_id", "source_character_name",
    "field_path", "start", "end", "label", "character_id", "target_quest_id", "quest_name", "character_name", "target_quest_name"])
    && questId(row.quest_id) && questId(row.target_quest_id) && row.quest_id !== row.target_quest_id
    && stageOf(row.stage_id, row.quest_id) && count(row.display_order) && row.display_order > 0
    && characterId(row.character_id) && characterId(row.source_character_id) && row.character_id !== row.source_character_id
    && text(row.source_character_name) && text(row.label) && count(row.start) && count(row.end)
    && row.end - row.start === row.label.length && text(row.field_path) && /^(next|warning|hint|recap)_zh$/.test(row.field_path);
}

function linkPassage(section: HTMLElement, step: QuestStageData, row: Passage) {
  const raw = step[row.field_path];
  if (!raw || raw.slice(row.start, row.end) !== row.label || step.display_order !== row.display_order) return;
  const stage = document.getElementById(questStageAnchor(step.stage_id));
  const block = stage?.querySelector<HTMLElement>(`[data-quest-field="${row.field_path}"]`);
  if (!block || !section.contains(block)) return;
  const field = row.field_path.slice(0, -3) as "next" | "warning" | "hint" | "recap";
  const displayed = block.textContent;
  const format = (part: string) => displayed === raw ? part : questProse(step, field, part);
  // Only link a literal run whose surrounding text survived the reading edits.
  const before = format(raw.slice(0, row.start));
  const name = format(row.label);
  if (!name || displayed !== before + name + format(raw.slice(row.end))) return;
  let start = before.length;
  for (const child of block.childNodes) {
    const length = child.textContent?.length ?? 0;
    if (start >= length) { start -= length; continue; }
    if (!(child instanceof Text) || child.data.slice(start, start + name.length) !== name) return;
    const link = textLink(entryHash(row.character_id) + "?anchor=section-questline", name, "questline-link");
    link.id = `${stage!.id}-person-${field}-${row.start}`;
    child.replaceWith(child.data.slice(0, start), link, child.data.slice(start + name.length));
    return;
  }
}

function incomingLinks(section: HTMLElement, rows: Passage[]) {
  const groups = new Map<string, Map<string, Passage>>();
  for (const row of rows) {
    const steps = groups.get(row.quest_id) ?? new Map<string, Passage>();
    if (!steps.has(row.stage_id)) steps.set(row.stage_id, row);
    groups.set(row.quest_id, steps);
  }
  if (!groups.size) return;
  const details = element("details", "quest-crossings");
  const list = element("ul");
  for (const group of groups.values()) {
    const steps = [...group.values()].sort((a, b) => a.display_order - b.display_order);
    const first = steps[0]!;
    const item = element("li");
    item.append(element("span", "", questGuideName(first.quest_id, first.source_character_name)));
    const links = element("div");
    for (const step of steps) {
      const href = entryHash(step.source_character_id) + "?anchor=" + encodeURIComponent(questStageAnchor(step.stage_id));
      const link = textLink(href, "第 " + step.display_order + " 步", "questline-link");
      link.ariaLabel = first.source_character_name + " · " + link.textContent;
      link.id = "quest-passage-" + step.stage_id;
      links.append(link);
    }
    item.append(links);
    list.append(item);
  }
  details.append(element("summary", "", "提到此人的其他支线 · " + groups.size), list);
  section.querySelector(".questline-stages")?.after(details);
}

export async function mountQuestCrossings(
  section: HTMLElement, detail: EntryDetailResponse, book: DatasetChoice, api: ApiClient, signal: AbortSignal,
) {
  const actor = detail.entry.entity_id;
  const id = section.dataset.questId;
  const caps = book.capabilities;
  if (isEn() || !questId(id) || !characterId(actor) || book.id !== "eldenring" || !book.available
    || !caps?.entry_links || !caps.quest_places || !caps.detail || caps.catalog_names_only
    || detail.mod_item || detail.profile !== "local-full" || !detail.build_id || api.datasetId !== book.id) return;
  const [source, duplicate] = detail.sections.filter(s => s.kind === "questline" && s.data?.quest_id === id);
  const quest = source?.data as unknown as QuestlineData | undefined;
  const local = api.localReader?.();
  if (!local || duplicate || !quest?.stages?.length) return;
  const result = await local.questCrossings(actor, signal).catch(() => undefined);
  if (signal.aborted || !section.isConnected || api.datasetId !== book.id || isEn()
    || !fields(result, ["dataset_id", "entity_id", "build_id", "items"]) || result.dataset_id !== book.id
    || result.entity_id !== actor || result.build_id !== detail.build_id || !Array.isArray(result.items)
    || !result.items.every(passage)) return;
  const incoming: Passage[] = [];
  for (const row of result.items) {
    if (row.character_id === actor && row.target_quest_id === id) incoming.push(row);
    if (row.source_character_id !== actor || row.quest_id !== id) continue;
    const step = quest.stages.find(s => s.stage_id === row.stage_id);
    if (step) linkPassage(section, step, row);
  }
  incomingLinks(section, incoming);
}
