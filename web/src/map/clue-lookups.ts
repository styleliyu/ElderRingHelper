import type { ApiClient } from "../api/client";
import type { MapRoutes } from "../api/map-routes";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";

type Reader = Pick<ApiClient, "datasetId" | "suggestions" | "entrySummaries">;
type Lookup = { label: string; hash: string; id: string };
const normalize = (value?: string | null) => value?.normalize("NFKC").trim().toLowerCase();

// Only offer a separate name search. These phrases do not establish a map position.
function clueTerms(data: MapRoutes): string[] {
  const terms = new Set<string>();
  if (data.article_total !== 1) return [];
  for (const row of data.items) {
    if (!row.location || row.place_id || !row.acquisition_id?.startsWith("er-ap:")) continue;
    const source = row.location.replace(/ \(region unconfirmed\)$/, "");
    const boss = /^(.+), ([^,]+) Boss$/.exec(source);
    const term = boss?.[2] ?? source.replace(/^(?:(?:corpse )?(?:near|around|in|at) |treasure · )/, "");
    if (term.length >= 2 && term.length <= 80) terms.add(term);
    if (terms.size === 2) break;
  }
  return [...terms];
}

export async function clueLookups(
  api: Reader, data: MapRoutes, filter: URLSearchParams, signal: AbortSignal,
): Promise<Lookup[]> {
  const active = () => !signal.aborted && api.datasetId === "eldenring" && data.dataset_id === api.datasetId;
  if (!active() || data.availability === "no_data") return [];
  const selected = !data.total && filter.get("entity_id");
  const words = data.total ? clueTerms(data) : !selected && filter.get("q") ? [filter.get("q")!] : [];
  const candidates = new Map<string, string>();
  if (selected) candidates.set(selected, "");
  for (const text of words) {
    const page = await api.suggestions(text, [api.datasetId], signal);
    if (!active()) return [];
    const exact = page.items.filter(row => row.dataset === data.dataset_id
      && [row.name, row.name_en].some(label => normalize(label) === normalize(text)));
    if (exact.length === 1) candidates.set(exact[0]!.id, text);
  }
  if (!candidates.size) return [];
  const summaries = await api.entrySummaries([...candidates.keys()], signal, data.build_id);
  if (!active()) return [];
  const links: Lookup[] = [];
  for (const [id, word] of candidates) {
    const row = summaries.get(id);
    if (row?.entity_id !== id || !row.name_zh || (word
      && ![row.name_zh, row.name_en].some(label => normalize(label) === normalize(word)))) continue;
    const name = displayEntryNames(row.name_zh, row.name_en).primary;
    if (data.total && row.entity_type === "location") {
      links.push({ id, label: t(`在地图搜索「${name}」`, `Search map for “${name}”`),
        hash: "#/map?" + new URLSearchParams({ q: name }) });
    } else if (!data.total || ["npc", "creature", "boss"].includes(row.entity_type)) {
      links.push({ id, label: t(`查看「${name}」词条`, `Read “${name}”`), hash: entryHash(id) });
    }
  }
  return links;
}
