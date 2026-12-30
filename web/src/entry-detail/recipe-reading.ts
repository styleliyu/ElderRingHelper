import type { EntryDetailResponse } from "../api/types";
import { button, element, textLink } from "../dom";
import type { PanelHistory } from "../entry-reading";
import { localizedName, t } from "../i18n";
import { entryHash } from "../router";
import { onSearchInput } from "../search/interaction";
import type { VanillaRecipe } from "./vanilla-recipe";

const SHORT_LIST = 6;
const QUERY_LENGTH = 80;

export interface RecipeReadingView {
  kind: "cookbook" | "outputs";
  query: string;
  expanded: boolean;
  open?: string;
}

export interface RecipeRow {
  id: string;
  item: HTMLElement;
  names: string[];
  disclosure?: HTMLDetailsElement;
  load?: () => void;
}

export interface RecipeContext {
  build: string;
  source: string;
  product: string;
  name: string;
  output: number;
  book?: string;
  single?: string;
  materials?: string[];
}

type RecipeKind = "product" | "material" | "book";
const previews = new WeakMap<HTMLElement, { id: string; kind: RecipeKind; recipe: RecipeContext }>();

export function recipePreviewSummary(
  trigger: HTMLElement | undefined, target: EntryDetailResponse, sourceId: string, dataset: string,
): HTMLElement | undefined {
  const match = trigger && previews.get(trigger);
  if (!match || dataset !== "eldenring" || target.profile !== "local-full" || target.status !== "found"
    || target.mod_item || target.entry?.availability !== "available" || target.entry.entity_id !== match.id
    || ("dataset_id" in target && target.dataset_id !== dataset)) return;
  const { recipe, kind } = match;
  if (recipe.source !== sourceId || !recipe.build || recipe.build !== target.build_id || !recipe.name
    || !Number.isSafeInteger(recipe.output) || recipe.output < 1 || sourceId === match.id
    || (kind === "product") !== (match.id === recipe.product)) return;
  const batch = kind === "product"
    ? t(`每批制得 ×${recipe.output}`, `Yields ×${recipe.output} per batch`)
    : t(`每批制得${recipe.name} ×${recipe.output}`, `Makes ${recipe.name} ×${recipe.output} per batch`);
  const parts = [batch];
  if (recipe.materials?.length) parts.push(...recipe.materials);
  else if (recipe.single) parts.push(t("本材料用量 ", "This ingredient ") + recipe.single);
  if (kind !== "book" && recipe.book) parts.push(t("笔记记载　", "Listed in ") + recipe.book);
  return element("p", "recipe-preview-summary", parts.join("　"));
}

export function recipeLink(kind: RecipeKind, id: string, name: string, recipe?: RecipeContext) {
  const anchor = kind === "book" ? "section-cookbook"
    : "section-crafting&crafting_direction=" + (kind === "product" ? "inputs" : "outputs");
  const link = textLink(entryHash(id) + "?anchor=" + anchor, name, "text-link recipe-" + kind);
  link.dataset.recipeHref = link.getAttribute("href")!;
  if (recipe) previews.set(link, { id, kind, recipe });
  return link;
}

export function recipePreview(id: string, link: HTMLAnchorElement, label: string) {
  const preview = button(t("预览", "Preview"), undefined, "button button--quiet recipe-preview");
  const context = previews.get(link);
  if (context?.id === id) previews.set(preview, context);
  preview.dataset.previewId = id;
  preview.dataset.recipeHref = link.getAttribute("href")!;
  preview.setAttribute("aria-label", t("预览", "Preview ") + label);
  preview.setAttribute("aria-haspopup", "dialog");
  preview.setAttribute("aria-expanded", "false");
  return preview;
}

export function ingredientLine(recipe: VanillaRecipe, context: RecipeContext, current?: string) {
  context.materials = recipe.rows.map(({ link, input }) =>
    localizedName(link.name_zh, link.name_en, "材料", "Ingredient") + " ×" + input);
  const other = recipe.rows.filter(row => row.link.entity_id !== current);
  const line = element("p", "recipe-ingredients");
  if (!other.length) {
    line.textContent = t("无需其他材料", "No other ingredients");
    return line;
  }
  line.append(element("span", "muted", current ? t("还需", "Also needs") : t("每批用量", "Per batch")));
  for (const { link, input } of other) {
    const name = localizedName(link.name_zh, link.name_en, "材料", "Ingredient");
    line.append(recipeLink("material", link.entity_id, name + " ×" + input, context));
  }
  return line;
}

const normalize = (value: string) => value.normalize("NFKC").trim().toLowerCase();

export function mountRecipeRows(
  list: HTMLElement, rows: RecipeRow[], kind: RecipeReadingView["kind"], signal: AbortSignal,
  history?: PanelHistory, partial = false,
) {
  const saved = history?.read("recipes");
  const initial = saved?.kind === kind ? saved : undefined;
  const searchable = rows.length > SHORT_LIST;
  const controls = element("div", "recipe-filter");
  const input = element("input");
  const count = element("span", "muted");
  const more = button("", undefined, "button button--quiet recipe-more");
  let expanded = initial?.expanded === true;
  let open = initial?.open;
  const save = () => {
    if (!signal.aborted) history?.write("recipes", { kind, query: input.value, expanded, open });
  };
  if (searchable) {
    input.type = "search";
    input.maxLength = QUERY_LENGTH;
    input.placeholder = partial ? t("查找本页成品", "Find on this page") : t("查找成品名称", "Find a crafted item");
    input.setAttribute("aria-label", input.placeholder);
    if (typeof initial?.query === "string") input.value = initial.query.slice(0, QUERY_LENGTH);
    count.setAttribute("role", "status");
    controls.append(input, count);
    list.before(controls);
    list.after(more);
  }
  const load = (row: RecipeRow) => {
    if (signal.aborted || row.item.hidden || !row.load) return;
    row.load();
    row.load = undefined;
  };
  for (const row of rows) {
    row.item.dataset.recipeId = row.id;
    list.append(row.item);
    const panel = row.disclosure;
    if (!panel) continue;
    panel.open = row.id === open;
    panel.ontoggle = () => {
      if (panel.open) {
        open = row.id;
        load(row);
      } else if (open === row.id) open = undefined;
      save();
    };
    panel.addEventListener("focusin", () => {
      if (panel.open && open !== row.id) {
        open = row.id;
        save();
      }
    });
  }
  const render = () => {
    const terms = normalize(input.value).split(/\s+/);
    let matches = 0;
    let firstExtra: HTMLElement | undefined;
    for (const row of rows) {
      const names = normalize(row.names.join(" "));
      const found = terms.every(term => names.includes(term));
      if (found) {
        matches++;
        if (matches === SHORT_LIST + 1) firstExtra = row.item;
      }
      row.item.hidden = !found || (matches > SHORT_LIST && !expanded);
      if (!row.disclosure || row.disclosure.open) load(row);
    }
    count.hidden = !input.value.trim();
    count.textContent = count.hidden ? "" : matches
      ? t(`共 ${matches} 项`, `${matches} ${matches === 1 ? "item" : "items"}`)
      : t("没有匹配的成品", "No matching items");
    list.hidden = !matches;
    more.hidden = matches > 0 && matches <= SHORT_LIST;
    more.textContent = !matches ? t("清除搜索", "Clear search")
      : expanded ? t("收起", "Show fewer") : t("查看全部成品", "Show all items");
    if (!matches) more.removeAttribute("aria-expanded");
    else more.setAttribute("aria-expanded", String(expanded));
    return firstExtra;
  };
  onSearchInput(input, () => {
    expanded = false;
    render();
    save();
  }, signal);
  more.onclick = () => {
    const clear = list.hidden;
    if (clear) input.value = "";
    expanded = !clear && !expanded;
    const firstExtra = render();
    save();
    if (!expanded) input.focus();
    else if (firstExtra) {
      firstExtra.tabIndex = -1;
      firstExtra.focus({ preventScroll: true });
      firstExtra.scrollIntoView?.({ block: "nearest" });
    }
  };
  render();
}
