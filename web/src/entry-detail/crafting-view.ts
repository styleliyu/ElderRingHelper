import "./crafting-view.css";
import { ApiClientError, type ApiClient } from "../api/client";
import { vanillaCraftingClient } from "../api/local-crafting";
import type { CraftingDirection, CraftingLink, CraftingResponse } from "../api/types";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { createStatePanel } from "../components/state-panel";
import { button as makeButton, element, textLink } from "../dom";
import type { PanelHistory } from "../entry-reading";
import { isEn, localizedName, t } from "../i18n";
import { recipeNote } from "./cookbook-recipes";
import { ingredientLine, mountRecipeRows, recipeLink, recipePreview, type RecipeContext, type RecipeRow } from "./recipe-reading";
import { mountVanillaPlanner } from "./vanilla-planner";
import { loadVanillaRecipe } from "./vanilla-recipe";

interface CraftingViewOptions {
  api: ApiClient;
  entityId: string;
  query: URLSearchParams;
  gameVersion: string;
  localBuild?: string;
  linksAvailable?: Promise<boolean>;
  history?: PanelHistory;
  updateQuery: (updates: Record<string, string | null>) => void;
  onSectionAvailable?: (section: HTMLElement) => void;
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

function validLink(link: CraftingLink, id: string, version?: string | null): boolean {
  return link.relation_type === "crafts_into" && !!link.recipe_id?.trim() && !!link.relation_id?.trim()
    && (link.direction === "inputs" ? link.product_entity_id === id
      : link.direction === "outputs" && link.material_entity_id === id)
    && link.source_entity_id === link.material_entity_id && link.target_entity_id === link.product_entity_id
    && endpointId(link) !== id && !!endpointId(link)?.trim()
    && !!link.game_version?.trim() && (!version || link.game_version === version)
    && Array.isArray(link.source_refs) && link.source_refs.length > 0
    && ["mapped", "unmapped", "not_required"].includes(link.unlock_status)
    && (link.unlock_status === "mapped" ? !!link.unlock_entity_id?.trim() : link.unlock_entity_id == null)
    && [link.quantity, link.output_quantity].every(n => Number.isSafeInteger(n) && n > 0);
}

function materialAmount(link: CraftingLink) {
  return localizedName(link.material_name_zh, link.material_name_en, "此材料", "This ingredient") + " ×" + link.quantity;
}

function recipeContext(link: CraftingLink, build: string, inputs?: CraftingLink[]): RecipeContext {
  return {
    build, source: link.direction === "inputs" ? link.product_entity_id : link.material_entity_id,
    product: link.product_entity_id, output: link.output_quantity,
    name: localizedName(link.product_name_zh, link.product_name_en, "", ""),
    single: materialAmount(link), materials: inputs?.map(materialAmount),
  };
}

function unlockCopy(link: CraftingLink, context?: RecipeContext, lookingUp = false): HTMLElement {
  const row = element("p", "crafting-unlock");
  if (link.unlock_status === "not_required") {
    row.textContent = t("无需制作笔记", "No cookbook required");
  } else if (link.unlock_status === "unmapped") {
    row.textContent = lookingUp ? t("需要制作笔记", "Requires a cookbook")
      : t("需要制作笔记，名称暂无。", "Requires a cookbook (name unavailable).");
  } else {
    row.append(t("需要解锁：", "Unlocked by: "));
    if (link.unlock_entity_id) {
      const linkNode = recipeLink("book", link.unlock_entity_id, t("查看对应制作笔记", "View Cookbook"), context);
      row.append(linkNode);
    } else {
      row.append(t("对应制作笔记", "Cookbook"));
    }
  }
  return row;
}

function renderCard(link: CraftingLink, showUnlock: boolean, previewable: boolean, context: RecipeContext): HTMLElement {
  const card = element("article", "crafting-card");
  card.dataset.craftingLinkId = link.relation_id;
  const heading = element("div", "crafting-card__heading");
  const title = element("h3");
  const id = endpointId(link);
  const name = endpointName(link);
  const input = link.direction === "inputs";
  const anchor = previewable ? recipeLink(input ? "material" : "product", id, name, context) : textLink(entryHref(id), name);
  anchor.classList.add("result-link");
  title.append(anchor);
  heading.append(title);
  if (previewable) {
    const preview = recipePreview(id, anchor, name);
    if (input) {
      preview.classList.add("crafting-material-preview");
      preview.setAttribute("aria-label", t(`预览材料「${name}」`, `Preview ingredient ${name}`));
    }
    heading.append(preview);
  }
  const quantity = input
    ? (isEn()
      ? `Requires ${link.quantity} to craft ${link.output_quantity}.`
      : `需要 ${link.quantity} 份材料，每次制作得到 ${link.output_quantity} 份产物。`)
    : (isEn()
      ? `Uses ${link.quantity} of this material to craft ${link.output_quantity}.`
      : `每次消耗 ${link.quantity} 份此材料，制作得到 ${link.output_quantity} 份产物。`);
  const material = localizedName(link.material_name_zh, link.material_name_en, "此材料", "this ingredient");
  const short = input ? t(`每批用量 ×${link.quantity}`, `Per batch ×${link.quantity}`)
    : t(`每批用${material} ×${link.quantity}，制得 ×${link.output_quantity}`,
      `Uses ${material} ×${link.quantity}, yields ×${link.output_quantity}`);
  card.append(heading, element("p", "crafting-quantity", previewable && (!input || !showUnlock) ? short : quantity));
  if (showUnlock) card.append(unlockCopy(link, context));
  return card;
}

function productRow(
  link: CraftingLink, previewable: boolean, build: string, signal: AbortSignal,
  client?: () => Promise<ApiClient | undefined>,
): RecipeRow {
  const context = recipeContext(link, build);
  const item = renderCard(link, !client, previewable, context);
  const names = [link.product_name_zh ?? "", link.product_name_en ?? ""];
  const row: RecipeRow = { id: link.recipe_id, item, names };
  if (!client) return row;
  const disclosure = element("details", "recipe-extra");
  const summary = element("summary", "text-link", t("材料与笔记", "Ingredients and cookbook"));
  const status = element("p", "muted", t("正在读取配方…", "Loading recipe…"));
  disclosure.append(summary, status);
  item.append(disclosure);
  const load = async () => {
    const api = await client();
    if (!api || signal.aborted) throw new Error();
    const id = link.product_entity_id;
    const [recipe, book] = await Promise.all([
      loadVanillaRecipe(api, id, build, signal),
      link.unlock_status === "unmapped" ? recipeNote(api, build, signal, {
        id, name: link.product_name_zh, recipeId: link.recipe_id, output: link.output_quantity,
      }, context).catch(() => undefined) : undefined,
    ]);
    const material = recipe?.rows.find(row => row.link.entity_id === link.material_entity_id);
    if (!recipe || !material || recipe.recipeId !== link.recipe_id || recipe.entry.name_zh !== link.product_name_zh
      || recipe.entry.name_en !== link.product_name_en || material.input !== link.quantity
      || material.output !== link.output_quantity || material.link.name_zh !== link.material_name_zh
      || material.link.name_en !== link.material_name_en || recipe.requiresNote !== (link.unlock_status !== "not_required")
      || (recipe.unlock?.id ?? null) !== (link.unlock_entity_id ?? null)) throw new Error();
    if (signal.aborted) return;
    const note = unlockCopy(link, context);
    status.replaceWith(ingredientLine(recipe, context, link.material_entity_id), note);
    if (recipe.unlock) {
      context.book = recipe.unlock.name;
      note.replaceChildren(t("制作笔记　", "Cookbook "), recipeLink("book", recipe.unlock.id, recipe.unlock.name, context));
    } else if (book) note.replaceChildren(t("笔记记载　", "Listed in "), book);
  };
  row.disclosure = disclosure;
  row.load = () => void load().catch(() => {
    if (!signal.aborted) status.replaceWith(unlockCopy(link, context), element("p", "muted",
      t("暂时无法显示其他材料，请打开成品查看。", "Open the item to check the other ingredients.")));
  });
  return row;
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
  const owner = options.api.datasetId;
  const shell = element("section", "detail-section crafting-explorer");
  shell.dataset.sectionKind = "crafting-links";
  const requested = options.query.get("crafting_direction");
  let direction: CraftingDirection = requested === "inputs" || requested === "outputs" ? requested : "both";
  let cursor = options.query.get("crafting_cursor");
  let controller: AbortController | null = null;
  let sequence = 0;
  let disposed = false;

  const render = (response: CraftingResponse, signal: AbortSignal, canRead: boolean): void => {
    if (response.status === "empty" && direction === "both") {
      container.replaceChildren();
      container.remove();
      return;
    }
    shell.replaceChildren();
    const heading = element("div", "explorer-heading");
    const copy = element("div");
    copy.append(element("h2", undefined, t("制作关系", "Crafting")));
    const filters = element("div", "explorer-controls");
    const choices: [CraftingDirection, string][] = [
      ["both", t("全部", "All")],
      ["inputs", t("由什么制作", "Crafted From")],
      ["outputs", t("可做成什么", "Used to Craft")],
    ];
    for (const [value, label] of choices) {
      const button = makeButton(label, undefined, `button button--quiet${direction === value ? " is-active" : ""}`);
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
    heading.append(copy);
    const inputs = response.links.filter(link => link.direction === "inputs");
    const outputs = response.links.filter(link => link.direction === "outputs");
    const partial = !!cursor || !!response.next_cursor;
    if (response.status === "empty" || (response.status === "ok"
      && (!options.localBuild || partial || (inputs.length && outputs.length)))) heading.append(filters);
    else if (response.status === "ok" && direction !== "both") {
      const all = filters.querySelector("button")!;
      all.textContent = t("查看全部制作关系", "Show all recipes");
      heading.append(all);
    }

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

    const content = element("div", "crafting-groups");
    const article = container.closest<HTMLElement>(".entry-detail-content[data-dataset]");
    const previewable = !!article && article.dataset.dataset === owner && !container.closest(".wiki-reader")
      && response.relationship_state === "available" && response.profile === "local-full";
    let reader: ReturnType<typeof vanillaCraftingClient> | undefined;
    const client = () => reader ??= vanillaCraftingClient(options.api, response.build_id, signal);
    for (const [title, links] of [
      [t("制作此物品需要", "Ingredients Required"), inputs],
      [t("这种材料可以制作", "Crafts Into"), outputs],
    ] as const) {
      if (!links.length) continue;
      const group = element("section", "crafting-group");
      const cards = element("div", "crafting-card-list recipe-list");
      const first = links[0]!;
      const sameRecipe = links === inputs && links.every(link =>
        link.recipe_id === first.recipe_id && link.product_entity_id === first.product_entity_id
        && link.unlock_status === first.unlock_status && link.unlock_entity_id === first.unlock_entity_id
        && link.game_version === first.game_version && link.output_quantity === first.output_quantity
        && link.product_name_zh === first.product_name_zh);
      const yieldLabel = sameRecipe && previewable
        ? t(` · 每批制得 ×${first.output_quantity}`, ` · Yields ×${first.output_quantity}`) : "";
      group.append(element("h3", undefined, title + yieldLabel));
      const complete = !partial && !response.is_truncated && response.total_links === response.links.length;
      const context = sameRecipe ? recipeContext(first, response.build_id, complete ? inputs : undefined) : undefined;
      if (sameRecipe) group.append(unlockCopy(first, context, canRead && complete));
      group.append(cards);
      if (links === inputs) {
        for (const link of links) cards.append(renderCard(link, !sameRecipe, previewable,
          context?.materials ? context : recipeContext(link, response.build_id)));
        if (sameRecipe && canRead && !partial) {
          void mountVanillaPlanner(group, options.api, options.entityId, response.build_id, signal, first, context)
            .catch(() => undefined);
        }
      } else {
        const rows = links.map(link => productRow(link, previewable, response.build_id, signal,
          canRead && link.game_version === "1.17.1" ? client : undefined));
        mountRecipeRows(cards, rows, "outputs", signal, options.history, partial);
      }
      content.append(group);
    }
    if (!content.childElementCount) content.append(element("p", "muted", t("当前方向没有符合条件的制作记录。", "No matching crafting recipes in this direction.")));

    shell.append(heading, content);
    const pagination = element("div", "pagination crafting-pagination");
    if (cursor) pagination.append(makeButton(t("回到第一页", "First page"), () => {
      cursor = null;
      options.updateQuery({ crafting_cursor: null });
      void run();
    }));
    if (response.next_cursor) {
      const next = makeButton(t("查看下一页", "Next Page"), undefined, "button button--secondary");
      next.addEventListener("click", () => {
        cursor = response.next_cursor ?? null;
        options.updateQuery({ crafting_cursor: cursor });
        void run();
      });
      pagination.append(next);
    }
    if (partial) shell.append(pagination);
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
    hydrateEntryThumbnails(targets, options.api, signal, response.build_id);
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
    const query = new URLSearchParams({ direction, limit: "200" });
    if (options.gameVersion) query.set("game_version", options.gameVersion);
    if (cursor) query.set("cursor", cursor);
    try {
      const response = await options.api.crafting<CraftingResponse>(options.entityId, query, current.signal);
      if (disposed || current.signal.aborted || currentSequence !== sequence || options.api.datasetId !== owner) return;
      if (response.schema_version !== "crafting-links-v1" || response.entity_id !== options.entityId
        || ("dataset_id" in response && response.dataset_id !== owner)
        || (options.localBuild && (options.localBuild !== response.build_id || response.direction !== direction))
        || !Array.isArray(response.links) || (response.status === "ok" && (response.relationship_state !== "available"
          || response.links.some(link => !validLink(link, options.entityId, options.gameVersion || response.game_version))))) {
        throw new Error("unsupported crafting response");
      }
      const canRead = !!options.localBuild && owner === "eldenring" && response.profile === "local-full"
        && response.status === "ok" && (await options.linksAvailable?.catch(() => false)) === true;
      if (!disposed && !current.signal.aborted && currentSequence === sequence && options.api.datasetId === owner) {
        render(response, current.signal, canRead);
      }
    } catch (error) {
      if (disposed || current.signal.aborted || currentSequence !== sequence || options.api.datasetId !== owner) return;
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
