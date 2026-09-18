import { ApiClientError, type ApiClient } from "../api/client";
import type { CraftingDirection, CraftingLink, CraftingResponse } from "../api/types";
import { createStatePanel } from "../components/state-panel";

interface CraftingViewOptions {
  api: ApiClient;
  entityId: string;
  query: URLSearchParams;
  gameVersion: string;
  updateQuery: (updates: Record<string, string | null>) => void;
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
    ? link.material_name_zh ?? link.material_name_en ?? "未命名材料"
    : link.product_name_zh ?? link.product_name_en ?? "未命名产物";
}

function endpointId(link: CraftingLink): string {
  return link.direction === "inputs" ? link.material_entity_id : link.product_entity_id;
}

function unlockCopy(link: CraftingLink): HTMLElement {
  const row = element("p", "crafting-unlock");
  if (link.unlock_status === "not_required") {
    row.textContent = "无需制作笔记";
  } else if (link.unlock_status === "unmapped") {
    row.textContent = "需要制作笔记；当前资料尚未可靠映射具体笔记。";
  } else {
    row.append("需要解锁：");
    if (link.unlock_entity_id) {
      const linkNode = element("a", "text-link", "查看对应制作笔记");
      linkNode.href = entryHref(link.unlock_entity_id);
      row.append(linkNode);
    } else {
      row.append("对应制作笔记");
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
  heading.append(title, element("span", "detail-tag", link.direction === "inputs" ? "所需材料" : "可制作产物"));
  const quantity = link.direction === "inputs"
    ? `需要 ${link.quantity} 份材料，每次制作得到 ${link.output_quantity} 份产物。`
    : `每次消耗 ${link.quantity} 份此材料，制作得到 ${link.output_quantity} 份产物。`;
  card.append(heading, element("p", "crafting-quantity", quantity), unlockCopy(link));
  card.append(element("p", "muted", `适用游戏版本：${link.game_version}`));
  return card;
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") return "制作资料加载超时，请稍后重试。";
    if (error.kind === "network") return "无法连接资料库，制作资料暂不可用。";
    if (error.status === 404) return "没有找到这个词条的制作资料。";
  }
  return "制作资料暂时无法加载，词条其他内容不受影响。";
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
    copy.append(element("h2", undefined, "制作关系"), element("p", "muted", "查看制作此物品所需材料，或这种材料能制成的物品。"));
    const filters = element("div", "explorer-controls");
    const choices: [CraftingDirection, string][] = [["both", "全部"], ["inputs", "由什么制作"], ["outputs", "可做成什么"]];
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
      shell.append(heading, createStatePanel({ kind: "restricted", title: "当前资料范围未开放制作详情", message: response.note }));
      container.replaceChildren(shell);
      return;
    }

    if (response.status === "unavailable" || response.status === "error") {
      shell.append(heading, createStatePanel({
        kind: "error",
        title: response.status === "unavailable" ? "制作关系暂不可用" : "制作关系计算失败",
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
          title: "当前方向暂无制作记录",
          message: "可以切回“全部”，或查看另一个制作方向。",
        }),
      );
      container.replaceChildren(shell);
      return;
    }

    const note = element("div", "coverage-note");
    note.append(
      element("strong", undefined, `共找到 ${response.total_links} 条制作关系`),
      element("p", undefined, response.note),
    );
    const content = element("div", "crafting-groups");
    const inputs = response.links.filter((link) => link.direction === "inputs");
    const outputs = response.links.filter((link) => link.direction === "outputs");
    for (const [title, description, links] of [
      ["制作此物品需要", "以下材料会用于制作当前物品。", inputs],
      ["这种材料可以制作", "以下产物会消耗当前材料。", outputs],
    ] as const) {
      if (!links.length) continue;
      const group = element("section", "crafting-group");
      group.append(element("h3", undefined, title), element("p", "muted", description));
      const cards = element("div", "crafting-card-list");
      for (const link of links) cards.append(renderCard(link));
      group.append(cards);
      content.append(group);
    }
    if (!content.childElementCount) content.append(element("p", "muted", "当前方向没有符合条件的制作记录。"));

    const pagination = element("div", "pagination crafting-pagination");
    pagination.append(element("p", "muted", response.next_cursor ? "本页已按服务端边界截取。" : "已到制作记录末页。"));
    if (response.next_cursor) {
      const next = element("button", "button button--secondary", "查看下一页");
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
  };

  const run = async (): Promise<void> => {
    controller?.abort();
    const current = new AbortController();
    controller = current;
    const currentSequence = ++sequence;
    container.replaceChildren(createStatePanel({ kind: "loading", title: "正在整理制作关系", message: "读取材料、产物与数量。" }));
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
      container.replaceChildren(createStatePanel({ kind: "error", title: "制作关系暂不可用", message: errorMessage(error) }));
    }
  };

  void run();
  return () => {
    disposed = true;
    controller?.abort();
  };
}
