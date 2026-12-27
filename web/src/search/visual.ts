import { entryTypeLabel } from "../entry-detail/entry-controls";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import type { ResultActions } from "./catalog";
import { catalogTextKey } from "./catalog-view";
import { confirmObject, type ChooseObject } from "./icon-lookup";
import "./visual.css";

interface VisualEntry {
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

export function withoutSource(data: VisualResponse, id: string): VisualResponse {
  const cards = data.cards.map(card => ({ ...card, entries: card.entries.filter(entry => entry.id !== id) }));
  return { ...data, cards: cards.filter(card => card.entries.length) };
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, name: string, text?: string): HTMLElementTagNameMap[K] {
  const element = document.createElement(tag);
  element.className = name;
  if (text) element.textContent = text;
  return element;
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

function visibleCards({ cards, dataset_id: dataset }: VisualResponse) {
  if (!Array.isArray(cards) || typeof dataset !== "string" || !/^[a-z][a-z0-9-]{0,47}$/.test(dataset)) return [];
  return cards.flatMap(card => {
    if (!Array.isArray(card?.entries) || !["strong", "possible"].includes(card.match)
      || !card.entries[0] || !ownedEntry(card.entries[0], dataset)) return [];
    const thumbnail = ownedThumbnail(card.thumbnail, dataset) ? card.thumbnail : null;
    if (!thumbnail && dataset.endsWith("-guide")) return [];
    const seen = new Set<string>();
    const entries = card.entries.filter(entry => {
      if (!ownedEntry(entry, dataset) || seen.has(entry.id)) return false;
      seen.add(entry.id);
      return true;
    });
    return [{ ...card, thumbnail, entries }];
  });
}

function appendEntry(host: HTMLElement, entry: VisualEntry, response: VisualResponse, actions?: ResultActions,
  choose?: ChooseObject, thumbnail?: string | null): void {
  const { primary, secondary } = displayEntryNames(entry.name, entry.name_en);
  const link = node("a", "result-link visual-entry");
  link.href = entryHash(entry.id);
  const name = node("span", "visual-entry__name", primary);
  if (secondary && catalogTextKey(secondary) !== catalogTextKey(primary)) {
    const alias = node("span", "visual-entry__alias", secondary);
    alias.lang = "en";
    name.append(alias);
  }
  if (thumbnail !== undefined) {
    const missing = () => node("span", "visual-entry__missing", t("图标暂不可用", "Icon unavailable"));
    if (thumbnail) {
      const icon = document.createElement("img");
      icon.width = icon.height = 160;
      icon.loading = "lazy";
      icon.decoding = "async";
      icon.alt = "";
      icon.addEventListener("error", () => icon.replaceWith(missing()), { once: true });
      icon.src = thumbnail;
      link.append(icon);
    } else link.append(missing());
  } else name.prepend(node("span", "visual-entry__type", entryTypeLabel(entry.type)));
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
  const title = document.createElement("h2");
  const cards = visibleCards(response);
  const count = cards.length;
  title.textContent = count ? t(`相似图标 · ${count}`, `Similar icons · ${count}`)
    : t("没有找到足够相似的图标", "No close matches");
  const guide = document.createElement("p");
  guide.className = "muted";
  guide.textContent = image
    ? count ? t("按图标相似度排列，相似外观不代表相同效果。", "Ranked by appearance. Similar icons may have different effects.")
      : t("试试框选单个完整图标，或放宽筛选条件。", "Crop to one whole icon or remove some filters.")
    : count
    ? t("按外观和名称推荐。多个词条共用一张图时，可展开查看。", "Ranked by appearance and name. Expand shared icons to see other entries.")
    : t("试试描述主体颜色、形状，或切回综合搜索查找名称。", "Try a colour and shape, or switch to standard search for names.");
  host.replaceChildren(title, guide);
  if (!count) return;
  const grid = document.createElement("div");
  grid.className = "visual-grid";
  for (const card of cards) {
    const [first, ...others] = card.entries;
    if (!first) continue;
    const tile = node("article", "visual-card");
    tile.dataset.match = card.match;
    const meta = node("div", "visual-card__meta");
    const strong = card.match === "strong";
    const label = node("span", "visual-match", strong ? t("较匹配", "Close match") : t("可能相关", "Possible match"));
    if (strong) label.classList.add("visual-match--strong");
    meta.append(node("span", "", entryTypeLabel(first.type)), label);
    tile.append(meta);
    appendEntry(tile, first, response, actions, choose, card.thumbnail);
    if (others.length) {
      const details = node("details", "visual-shared");
      details.open = !!choose && others.length <= 2;
      const more = node("summary", "", t(`另有 ${others.length} 个词条共用此图`, `${others.length} more with this icon`));
      const list = node("ul", "visual-shared__entries");
      for (const entry of others) {
        const row = document.createElement("li");
        appendEntry(row, entry, response, actions, choose);
        list.append(row);
      }
      details.append(more, list);
      tile.append(details);
    }
    grid.append(tile);
  }
  host.append(grid);
}
