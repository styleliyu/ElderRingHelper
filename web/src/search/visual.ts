import { element as node } from "../dom";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import type { ResultActions } from "./catalog";
import { catalogTextKey } from "./catalog-view";
import { confirmObject, type ChooseObject } from "./icon-lookup";
import { sharedEntries } from "./visual-shared";
import "./visual.css";

export interface VisualEntry {
  id: string;
  type: string;
  name: string;
  name_en?: string | null;
}

export interface VisualResponse {
  dataset_id: string;
  build_id: string;
  cards: { thumbnail: string; match: "strong" | "possible"; entries: VisualEntry[] }[];
}

export function matchesVisualResponse(data: VisualResponse, dataset: string): boolean {
  return data?.dataset_id === dataset && typeof data.build_id === "string"
    && !!data.build_id.trim() && Array.isArray(data.cards)
    && (!data.cards.length || data.cards.some(card => visiblePrimary(card, dataset)));
}

export function withoutSource(data: VisualResponse, id: string): VisualResponse {
  const cards = data.cards.map(card => ({ ...card, entries: card.entries.filter(entry => entry.id !== id) }));
  return { ...data, cards: cards.filter(card => card.entries.length) };
}

function ownedEntry(entry: VisualEntry, dataset: string): boolean {
  if (!entry || typeof entry.id !== "string" || !/^[a-zA-Z0-9:_-]+$/.test(entry.id)
    || typeof entry.type !== "string" || !/^[a-z][a-z0-9_]*$/.test(entry.type) || typeof entry.name !== "string"
    || (entry.name_en != null && typeof entry.name_en !== "string")) return false;
  if (!dataset.endsWith("-guide")) return !/^er:[^:]+:[a-z0-9-]+-guide-/.test(entry.id);
  const prefix = `er:${entry.type}:${dataset}-`;
  return entry.id.startsWith(prefix) && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(entry.id.slice(prefix.length));
}

function ownedThumbnail(url: string, dataset: string): boolean {
  if (typeof url !== "string") return false;
  const match = /^\/(?:datasets\/([a-z][a-z0-9-]{0,47})\/)?media\/entry-images\/(?:[a-zA-Z0-9_-]+\/)*[a-zA-Z0-9_-]+\.(?:webp|png)$/.exec(url);
  return Boolean(match && (match[1] ? match[1] === dataset : !dataset.endsWith("-guide")));
}

function visiblePrimary(card: VisualResponse["cards"][number], dataset: string) {
  return Array.isArray(card?.entries) && ["strong", "possible"].includes(card.match)
    && !!card.entries[0] && ownedEntry(card.entries[0], dataset)
    && (!dataset.endsWith("-guide") || ownedThumbnail(card.thumbnail, dataset));
}

function visibleCards({ cards, dataset_id: dataset }: VisualResponse) {
  if (!Array.isArray(cards) || typeof dataset !== "string" || !/^[a-z][a-z0-9-]{0,47}$/.test(dataset)) return [];
  return cards.flatMap(card => {
    if (!visiblePrimary(card, dataset)) return [];
    const thumbnail = ownedThumbnail(card.thumbnail, dataset) ? card.thumbnail : null;
    const seen = new Set<string>();
    const entries = card.entries.filter(entry => {
      if (!ownedEntry(entry, dataset) || seen.has(entry.id)) return false;
      seen.add(entry.id);
      return true;
    });
    return [{ ...card, thumbnail, entries }];
  });
}

function thumbnail(url: string | null): HTMLElement {
  const missing = () => node("span", "visual-entry__missing", t("图标暂不可用", "Icon unavailable"));
  if (!url) return missing();
  const icon = node("img");
  icon.width = icon.height = 160;
  icon.loading = "lazy";
  icon.decoding = "async";
  icon.alt = "";
  icon.addEventListener("error", () => icon.replaceWith(missing()), { once: true });
  icon.src = url;
  return icon;
}

function appendEntry(host: HTMLElement, entry: VisualEntry, response: VisualResponse, actions?: ResultActions,
  choose?: ChooseObject, icon?: HTMLElement): void {
  const { primary, secondary } = displayEntryNames(entry.name, entry.name_en);
  const link = node("a", "result-link visual-entry");
  link.href = entryHash(entry.id);
  const name = node("span", "visual-entry__name", primary);
  if (secondary && catalogTextKey(secondary) !== catalogTextKey(primary)) {
    const alias = node("span", "visual-entry__alias", secondary);
    alias.lang = "en";
    name.append(alias);
  }
  if (icon) link.append(icon);
  else name.prepend(node("span", "visual-entry__type", entryTypeLabel(entry.type)));
  link.append(name);
  host.append(link);
  if (choose) {
    const check = confirmObject({
      owner: response.dataset_id, build: response.build_id, id: entry.id, type: entry.type, name: primary,
    }, choose);
    if (check) host.append(check);
  }
  if (actions) host.append(actions(entry.id, primary, entry.type));
}

export function renderVisualResults(host: HTMLElement, response: VisualResponse, actions?: ResultActions,
  image = false, choose?: ChooseObject): void {
  const cards = visibleCards(response);
  if (!cards.length) {
    host.replaceChildren(node("h2", "", t("没有找到足够相似的图标", "No close matches")), node("p", "muted", image
      ? t("试试只框选图标，避开文字和背景。", "Crop to one whole icon or remove some filters.")
      : t("试试描述主体颜色、形状，或切回综合搜索查找名称。", "Try a colour and shape, or switch to standard search for names.")));
    return;
  }
  const heading = node("header", "results-header visual-heading");
  heading.append(node("h2", "", t("相似图标", "Similar icons")), node("p", "muted", image
    ? t("按图标相似度排列，相似外观不代表相同效果。", "Ranked by appearance. Similar icons may have different effects.")
    : t("按外观和名称推荐。", "Ranked by appearance and name.")));
  const grid = node("div", "visual-grid");
  for (const card of cards) {
    const [first] = card.entries;
    if (!first) continue;
    const tile = node("article", "visual-card");
    tile.dataset.match = card.match;
    const meta = node("div", "visual-card__meta");
    const strong = card.match === "strong";
    const shared = card.entries.length > 1;
    const label = node("span", "visual-match", strong
      ? shared ? t("图标较匹配", "Close icon match") : t("较匹配", "Close match")
      : t("可能相关", "Possible match"));
    if (strong) label.classList.add("visual-match--strong");
    const category = card.entries.every(entry => entry.type === first.type)
      ? entryTypeLabel(first.type) : t("多种类型", "Multiple types");
    meta.append(node("span", "", category), label);
    tile.append(meta);
    const icon = thumbnail(card.thumbnail);
    if (shared) {
      const details = sharedEntries(card.entries, icon, (row, entry) => appendEntry(row, entry, response, actions, choose));
      details.open = !!choose && card.entries.length <= 3;
      tile.append(details);
    } else appendEntry(tile, first, response, actions, choose, icon);
    grid.append(tile);
  }
  host.replaceChildren(heading, grid);
}
