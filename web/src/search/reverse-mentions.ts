import { matchesReadingMentions } from "../api/reading-mentions";
import { mentionFieldLabel, mentionHref } from "../entry-detail/chapter-mentions";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { mountedMentions } from "../entry-detail/mounted-mentions";
import { displayEntryNames, getLocale, t } from "../i18n";
import { ownsEntry } from "./multi-icon-source";
import type { ReverseContext, ReverseGroup } from "./reverse-links";

type Source = Pick<ReverseContext, "api" | "book" | "detail">;

function permitted({ api, book, detail }: Source) {
  const { id, capabilities: caps, release } = book;
  if (!book.available || caps?.detail !== true || caps.catalog_names_only || api.datasetId !== id
    || !api.readingMentions || !api.localReader || !detail.build_id?.trim() || !detail.data_version?.trim()
    || detail.profile !== "local-full" || detail.schema_version !== "entry-detail-v1" || detail.status !== "found"
    || ("dataset_id" in detail && detail.dataset_id !== id) || !["available", "partial"].includes(detail.entry.availability)
    || !ownsEntry(id, detail.entry.entity_id, detail.entry.entity_type)
    || (book.api_prefix !== undefined && book.api_prefix !== (id === "eldenring" ? "" : "/datasets/" + id))
    || (release && (release.dataset !== id || release.game !== "eldenring" || !release.release?.trim()))) return false;
  if (id.endsWith("-guide")) return caps.guide_mentions === true && !!detail.mod_item;
  return caps.entry_links === true && !detail.mod_item && ["eldenring", "convergence", "the-hollow-throne"].includes(id);
}

function mentionReader(source: Source) {
  if (!permitted(source)) return;
  const client = source.api.localReader?.();
  if (client?.datasetId === source.book.id && typeof client.readingMentions === "function") return client;
}

export function canReadMentions(source: Source): boolean {
  return !!mentionReader(source);
}

export async function readMentions(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { book, detail, signal } = ctx;
  if (signal.aborted || !ctx.current()) return [];
  const client = mentionReader(ctx);
  if (!client) return [];
  const read = client.readingMentions.bind(client);
  const owner = book.id, build = detail.build_id, revision = detail.data_version, id = detail.entry.entity_id;
  const release = book.release?.release;
  const guide = owner.endsWith("-guide");
  const language = getLocale();
  const current = () => !signal.aborted && ctx.current() && getLocale() === language && permitted(ctx)
    && client.datasetId === owner && book.id === owner && book.release?.release === release && detail.entry.entity_id === id
    && detail.build_id === build && detail.data_version === revision;
  const sources = new Set<string>();
  const cursors = new Set<string>();
  const groups: ReverseGroup[] = [];
  const fieldName = (label?: string) => label ? mentionFieldLabel(label, guide)
    : guide ? t("图鉴概述", "Guide summary") : t("物品说明", "Item description");

  async function load(cursor?: string, expected?: number): Promise<ReverseGroup> {
    if (!current()) throw new Error("Mention lookup changed");
    const limit = cursor ? 12 : 4;
    const data = await read(id, build, limit, cursor, signal);
    if (!current() || !matchesReadingMentions(data, owner, id, build, limit, cursor, guide ? language : undefined)) {
      throw new Error("Invalid mention page");
    }
    const { items, next_cursor: next, total } = data.incoming;
    const size = sources.size + items.length;
    if ((expected !== undefined && expected !== total) || size > total || (size < total) !== !!next
      || (next && cursors.has(next))) throw new Error("Inconsistent mention list");
    const rows = items.map(item => {
      const type = guide && item.entity_type === "other_npc" ? "npc" : item.entity_type;
      if (sources.has(item.id) || !ownsEntry(owner, item.id, type)) throw new Error("Invalid mention source");
      return {
        label: displayEntryNames(item.name, item.name_en).primary,
        href: ctx.page(mentionHref(item.id, id, guide ? undefined : item.field_label)),
        note: entryTypeLabel(item.entity_type) + " · " + fieldName(item.field_label),
      };
    });
    if (!cursor && ctx.article && data.outgoing.length) {
      await ctx.mentionsReady;
      if (!current()) throw new Error("Mention lookup changed");
      const outgoing = mountedMentions(ctx.article, data)
        .filter(link => ownsEntry(owner, link.id, link.id.split(":")[1] ?? ""))
        .map(link => ({ label: link.text, href: ctx.href(link.id), note: fieldName(link.field?.label) }));
      if (outgoing.length) groups.push({ title: t("本条提到", "Mentioned in this entry"), rows: outgoing });
    }
    for (const item of items) sources.add(item.id);
    if (next) cursors.add(next);
    return {
      kind: "mentions", title: t("正文提到此条", "Mentions in other entries"), rows, total,
      more: next ? () => load(next, total) : undefined,
      all: next ? { label: t("在词条中查看全部提及", "See all mentions"), href: ctx.href(id, "section-mentions") } : undefined,
    };
  }
  const first = await load();
  if (first.rows.length) groups.push(first);
  return groups;
}
