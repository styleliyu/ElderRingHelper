import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import type { ResultActions } from "./catalog";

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

function entryLink(entry: VisualEntry): HTMLAnchorElement {
  const link = document.createElement("a");
  link.className = "result-link";
  link.href = entryHash(entry.id);
  link.textContent = displayEntryNames(entry.name, entry.name_en).primary;
  return link;
}

export function renderVisualResults(host: HTMLElement, response: VisualResponse, actions?: ResultActions, image = false): void {
  const title = document.createElement("h2");
  const count = response.cards.length;
  title.textContent = count ? t(`候选图标 · ${count}`, `Suggested icons · ${count}`)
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
  for (const card of response.cards) {
    const [first, ...others] = card.entries;
    if (!first) continue;
    const tile = document.createElement("article");
    const link = entryLink(first);
    const icon = document.createElement("img");
    icon.width = icon.height = 160;
    icon.loading = "lazy";
    icon.alt = "";
    icon.src = card.thumbnail;
    link.prepend(icon);
    const label = document.createElement("small");
    label.textContent = card.match === "strong" ? t("较匹配", "Close match") : t("可能相关", "Possible match");
    tile.append(link, label);
    if (others.length) {
      const details = document.createElement("details");
      const more = document.createElement("summary");
      more.textContent = t(`另有 ${others.length} 个词条共用此图`, `${others.length} more with this icon`);
      details.append(more, ...others.map(entryLink));
      tile.append(details);
    }
    if (actions) tile.append(actions(first.id, link.textContent ?? first.name, first.type));
    grid.append(tile);
  }
  host.append(grid);
}
