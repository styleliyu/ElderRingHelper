import { ApiClientError, type ApiClient } from "../api/client";
import type { CraftingDirection, CraftingLink, CraftingResponse } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { createStatePanel } from "../components/state-panel";
import { isEn, localizedName, t } from "../i18n";

interface CraftingViewOptions {
  api: ApiClient;
  entityId: string;
  query: URLSearchParams;
  gameVersion: string;
  updateQuery: (updates: Record<string, string | null>) => void;
  onSectionAvailable?: (section: HTMLElement) => void;
}

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function entryHref(entityId: string): string {
  return `#/entry/${encodeURIComponent(entityId)}`;
}

function endpointName(link: CraftingLink): string {
  return link.direction === "inputs"
    ? localizedName(link.material_name_zh, link.material_name_en, "未命名材料", "Unnamed Material")
    : localizedName(link.product_name_zh, link.product_name_en, "未命名产物", "Unnamed Product");
}

function endpointId(link: CraftingLink): string {
  return link.direction === "inputs" ? link.material_entity_id : link.product_entity_id;
}

function unlockCopy(link: CraftingLink): HTMLElement {
  const row = element("p", "crafting-unlock");
  if (link.unlock_status === "not_required") {
    row.textContent = t("无需制作笔记", "No cookbook required");
  } else if (link.unlock_status === "unmapped") {
    row.textContent = t("需要制作笔记，名称暂无。", "Requires a cookbook (name unavailable).");
  } else {
    row.append(t("需要解锁：", "Unlocked by: "));
    if (link.unlock_entity_id) {
      const linkNode = element("a", "text-link", t("查看对应制作笔记", "View Cookbook"));
      linkNode.href = entryHref(link.unlock_entity_id);
      row.append(linkNode);
    } else {
      row.append(t("对应制作笔记", "Cookbook"));
    }
  }
  return row;
}

function renderCard(link: CraftingLink): HTMLElement {
  const card = element("article", "crafting-card");
  card.dataset.craftingLinkId = link.relation_id;
  const heading = element("div", "crafting-card__heading");
  const title = element("h3");
  const target = element("a", "result-link", endpointName(link));
  target.href = entryHref(endpointId(link));
  title.append(target);
  heading.append(
    title,
    element("span", "detail-tag", link.direction === "inputs" ? t("所需材料", "Ingredient") : t("可制作产物", "Crafted Item")),
  );
  const quantity = link.direction === "inputs"
    ? (isEn()
      ? `Requires ${link.quantity} to craft ${link.output_quantity}.`
      : `需要 ${link.quantity} 份材料，每次制作得到 ${link.output_quantity} 份产物。`)
    : (isEn()
      ? `Uses ${link.quantity} of this material to craft ${link.output_quantity}.`
      : `每次消耗 ${link.quantity} 份此材料，制作得到 ${link.output_quantity} 份产物。`);
  card.append(heading, element("p", "crafting-quantity", quantity), unlockCopy(link));
  return card;
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") return t("制作资料加载超时，请稍后重试。", "Crafting data timed out. Please try again.");
    if (error.kind === "network") return t("无法连接资料库，制作资料暂不可用。", "Unable to reach the knowledge base; crafting data is unavailable.");
    if (error.status === 404) return t("没有找到这个词条的制作资料。", "No crafting data found for this entry.");
  }
  return t("制作资料暂时无法加载，词条其他内容不受影响。", "Crafting data could not be loaded right now.");
}

export function mountCraftingView(container: HTMLElement, options: CraftingViewOptions): () => void {
  const requested = options.query.get("crafting_direction");
  let direction: CraftingDirection = requested === "inputs" || requested === "outputs" ? requested : "both";
  let cursor = options.query.get("crafting_cursor");
  let controller: AbortController | null = null;
  let sequence = 0;
  let disposed = false;

  const render = (response: CraftingResponse): void => {
    if (response.status === "empty" && direction === "both") {
      container.replaceChildren();
      container.remove();
      return;
    }
    const shell = element("section", "detail-section crafting-explorer");
    shell.dataset.sectionKind = "crafting-links";
    const heading = element("div", "explorer-heading");
    const copy = element("div");
    copy.append(
      element("h2", undefined, t("制作关系", "Crafting")),
      element("p", "muted", t("查看制作此物品所需材料，或这种材料能制成的物品。", "View ingredients needed to craft this item, or items crafted using it.")),
    );
    const filters = element("div", "explorer-controls");
    const choices: [CraftingDirection, string][] = [
      ["both", t("全部", "All")],
      ["inputs", t("由什么制作", "Crafted From")],
      ["outputs", t("可做成什么", "Used to Craft")],
    ];
    for (const [value, label] of choices) {
      const button = element("button", `button button--quiet${direction === value ? " is-active" : ""}`, label);
      button.type = "button";
      button.setAttribute("aria-pressed", String(direction === value));
      button.addEventListener("click", () => {
        if (direction === value) return;
        direction = value;
        cursor = null;
        options.updateQuery({ crafting_direction: value === "both" ? null : value, crafting_cursor: null });
        void run();
      });
      filters.append(button);
    }
    heading.append(copy, filters);

    if (response.status === "restricted_by_profile") {
      shell.append(heading, createStatePanel({ kind: "restricted", title: t("当前资料范围未开放制作详情", "Crafting Details Restricted"), message: response.note }));
      container.replaceChildren(shell);
      return;
    }

    if (response.status === "unavailable" || response.status === "error") {
      shell.append(heading, createStatePanel({
        kind: "error",
        title: response.status === "unavailable" ? t("制作关系暂不可用", "Crafting Unavailable") : t("制作关系计算失败", "Failed to Load Crafting"),
        message: response.note,
      }));
      container.replaceChildren(shell);
      return;
    }

    if (response.status === "empty") {
      shell.append(
        heading,
        createStatePanel({
          kind: "empty",
          title: t("当前方向暂无制作记录", "No Crafting Recipes Here"),
          message: t("可以切回“全部”，或查看另一个制作方向。", "Switch back to All or check the other crafting direction."),
        }),
      );
      container.replaceChildren(shell);
      return;
    }

    const note = element("div", "coverage-note");
    note.append(
      element("strong", undefined, isEn() ? `${response.total_links} crafting links` : `共找到 ${response.total_links} 条制作关系`),
      ...(isEn() ? [] : [element("p", undefined, response.note)]),
    );
    const content = element("div", "crafting-groups");
    const inputs = response.links.filter((link) => link.direction === "inputs");
    const outputs = response.links.filter((link) => link.direction === "outputs");
    for (const [title, description, links] of [
      [t("制作此物品需要", "Ingredients Required"), t("以下材料会用于制作当前物品。", "Materials used to craft this item."), inputs],
      [t("这种材料可以制作", "Crafts Into"), t("以下产物会消耗当前材料。", "Items that require this material."), outputs],
    ] as const) {
      if (!links.length) continue;
      const group = element("section", "crafting-group");
      group.append(element("h3", undefined, title), element("p", "muted", description));
      const cards = element("div", "crafting-card-list");
      for (const link of links) cards.append(renderCard(link));
      group.append(cards);
      content.append(group);
    }
    if (!content.childElementCount) content.append(element("p", "muted", t("当前方向没有符合条件的制作记录。", "No matching crafting recipes in this direction.")));

    const pagination = element("div", "pagination crafting-pagination");
    pagination.append(element("p", "muted", response.next_cursor
      ? t("本页已按服务端边界截取。", "More recipes available on the next page.")
      : t("已到制作记录末页。", "All crafting recipes shown.")));
    if (response.next_cursor) {
      const next = element("button", "button button--secondary", t("查看下一页", "Next Page"));
      next.type = "button";
      next.addEventListener("click", () => {
        cursor = response.next_cursor ?? null;
        options.updateQuery({ crafting_cursor: cursor });
        void run();
      });
      pagination.append(next);
    }
    shell.append(heading, note, content, pagination);
    container.replaceChildren(shell);
    options.onSectionAvailable?.(shell);
    const targets: { entityId: string; host: HTMLElement; label: string }[] = [];
    for (const card of shell.querySelectorAll<HTMLElement>(".crafting-card")) {
      const link = card.querySelector<HTMLAnchorElement>(".crafting-card__heading a.result-link");
      const titleHost = card.querySelector<HTMLElement>(".crafting-card__heading h3");
      const match = link?.getAttribute("href")?.match(/^#\/entry\/([^?#]+)/);
      if (match && titleHost) {
        targets.push({ entityId: decodeURIComponent(match[1]!), host: titleHost, label: link!.textContent ?? "" });
      }
    }
    hydrateEntryThumbnails(targets, options.api, controller?.signal);
  };

  const run = async (): Promise<void> => {
    controller?.abort();
    const current = new AbortController();
    controller = current;
    const currentSequence = ++sequence;
    container.replaceChildren(createStatePanel({
      kind: "loading",
      title: t("正在整理制作关系", "Loading Crafting"),
      message: t("读取材料、产物与数量。", "Loading ingredients, products, and quantities…"),
    }));
    const query = new URLSearchParams({ direction, limit: "12" });
    if (options.gameVersion) query.set("game_version", options.gameVersion);
    if (cursor) query.set("cursor", cursor);
    try {
      const response = await options.api.crafting<CraftingResponse>(options.entityId, query, current.signal);
      if (disposed || current.signal.aborted || currentSequence !== sequence) return;
      if (response.schema_version !== "crafting-links-v1" || response.entity_id !== options.entityId) {
        throw new Error("unsupported crafting response");
      }
      render(response);
    } catch (error) {
      if (disposed || current.signal.aborted || currentSequence !== sequence) return;
      container.replaceChildren(createStatePanel({
        kind: "error",
        title: t("制作关系暂不可用", "Crafting Unavailable"),
        message: errorMessage(error),
      }));
    }
  };

  void run();
  return () => {
    disposed = true;
    controller?.abort();
  };
}
