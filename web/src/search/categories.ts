import { entrySigil } from "../components/sigil";
import { CATEGORY_LABELS_EN, ENTITY_TYPE_LABELS_EN, isEn, t } from "../i18n";
import type { CatalogResponse } from "./catalog";
import "./category-quick.css";

export const CATEGORIES = [
  ["all", "全部", []], ["classes", "职业", ["class"]], ["weapons", "武器", ["weapon", "shield", "ammo"]],
  ["armor", "防具", ["armor"]], ["talismans", "护符", ["talisman"]],
  ["arts", "战灰／战技", ["ash_of_war", "skill"]], ["spells", "法术", ["sorcery", "incantation"]],
  ["spirits", "骨灰", ["spirit_ash"]], ["characters", "人物", ["character", "other_npc"]],
  ["creatures", "生物／首领", ["creature", "boss"]], ["locations", "地点", ["location"]],
  ["items", "物品", ["material", "consumable", "item"]], ["mechanics", "机制", ["mechanic"]],
] as const;

export function categoryLabel(id: string, zh: string): string {
  return isEn() ? (CATEGORY_LABELS_EN[id] ?? zh) : zh;
}

const SINGLE_TYPE_LABELS: Record<string, string> = {
  shield: "盾牌", ammo: "箭与弩箭", ash_of_war: "战灰", skill: "战技", sorcery: "魔法",
  incantation: "祷告", other_npc: "其他 NPC", creature: "生物", boss: "首领", material: "材料", consumable: "消耗品",
};

export function coveredCategoryLabel(
  [id, label, members]: typeof CATEGORIES[number], typeCounts?: Record<string, number>,
): string {
  if (typeCounts && members.length > 1) {
    const supported = members.filter(type => (typeCounts[type] ?? 0) > 0);
    const single = supported.length === 1 ? supported[0] : undefined;
    if (single && SINGLE_TYPE_LABELS[single]) {
      return (isEn() ? ENTITY_TYPE_LABELS_EN[single] : SINGLE_TYPE_LABELS[single]) ?? categoryLabel(id, label);
    }
  }
  return categoryLabel(id, label);
}

// Older catalogs only return type facets. A multi-type article can belong to
// more than one bucket, so only report a count when it is unambiguous.
export function categoryCoverage(data: CatalogResponse): Record<string, number> | undefined {
  if (data.category_counts) return data.category_counts;
  if (!data.facets.types?.length) return undefined;
  const counts: Record<string, number> = { all: data.total };
  const byType = new Map(data.facets.types.map(option => [option.value, option.count]));
  for (const [id, , members] of CATEGORIES) {
    if (id === "all") continue;
    const present = members.map(type => byType.get(type) ?? 0).filter(value => value > 0);
    if (present.length <= 1) counts[id] = present[0] ?? 0;
  }
  return counts;
}

let nextQuickId = 0;

function categoryRail(strip: HTMLElement) {
  const rail = document.createElement("div");
  rail.className = "category-rail";
  strip.id = `category-quick-${++nextQuickId}`;
  function arrow(direction: -1 | 1): HTMLButtonElement {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "category-quick__arrow";
    button.dataset.direction = direction < 0 ? "left" : "right";
    button.title = direction < 0 ? t("查看左侧分类", "Show categories to the left") : t("查看右侧分类", "Show categories to the right");
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-controls", strip.id);
    button.hidden = true;
    button.onclick = () => {
      if (button.getAttribute("aria-disabled") !== "true") move(strip.scrollLeft + direction * Math.floor(strip.clientWidth * 0.8));
    };
    return button;
  }
  const left = arrow(-1), right = arrow(1);
  rail.append(left, strip, right);

  function edge(button: HTMLButtonElement, reached: boolean): void {
    button.setAttribute("aria-disabled", String(reached));
    button.tabIndex = reached ? -1 : 0;
  }
  function syncEdges(): void {
    edge(left, strip.scrollLeft <= 1);
    edge(right, strip.scrollWidth - strip.clientWidth - strip.scrollLeft <= 1);
  }
  function move(position: number): void {
    strip.scrollLeft = Math.max(0, Math.min(position, strip.scrollWidth - strip.clientWidth));
    syncEdges();
  }
  function center(button: HTMLElement): void {
    if (strip.clientWidth) move(button.offsetLeft - (strip.clientWidth - button.offsetWidth) / 2);
  }

  let lastLayout = "", lastSelection = "";
  function layout(): void {
    const width = rail.clientWidth;
    if (!width) { lastLayout = ""; return; }
    const focused = document.activeElement;
    left.hidden = right.hidden = strip.scrollWidth <= width + 1;
    const selected = strip.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (left.hidden && (focused === left || focused === right)) selected?.focus({ preventScroll: true });
    const selectedId = selected?.dataset.category ?? "";
    const target = selectedId === lastSelection && focused instanceof HTMLButtonElement
      && strip.contains(focused) && !focused.hidden ? focused : selected;
    lastSelection = selectedId;
    // Background counts can arrive in several waves. Leave a manual swipe alone.
    const key = [strip.clientWidth, target?.dataset.category, target?.offsetLeft, target?.offsetWidth].join(":");
    if (target && key !== lastLayout) center(target);
    else syncEdges();
    lastLayout = key;
  }
  strip.addEventListener("scroll", syncEdges, { passive: true });
  strip.addEventListener("focusin", event => {
    if (event.target instanceof HTMLButtonElement && event.target.matches(":focus-visible")) center(event.target);
  });
  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(() => {
      if (rail.isConnected) layout();
      else observer.disconnect();
    });
    observer.observe(rail);
  } else queueMicrotask(layout);
  return { rail, layout, center };
}

export function createCategories(active: string, multi = false) {
  const field = document.createElement("fieldset");
  field.className = "filter-fieldset category-fieldset";
  const legend = document.createElement("legend");
  legend.textContent = t("分类", "Categories");
  const scope = document.createElement("small");
  scope.textContent = multi ? t("已选库收录", "Selected datasets") : t("本库收录", "In dataset");
  legend.append(scope);
  const grid = document.createElement("div");
  grid.className = "category-grid";
  field.append(legend, grid);
  const quick = document.createElement("div");
  quick.className = "category-quick";
  quick.setAttribute("role", "group");
  quick.setAttribute("aria-label", t("快速分类", "Quick categories"));
  const { rail, layout, center } = categoryRail(quick);
  const choices = CATEGORIES.map(category => {
    const [id, label, types] = category;
    const title = document.createTextNode(categoryLabel(id, label));
    const row = document.createElement("label");
    row.className = "category-chip";
    const input = document.createElement("input");
    input.type = "radio";
    input.name = "category";
    input.value = id;
    input.checked = id === active;
    const caption = document.createElement("span");
    caption.className = "category-choice";
    const count = document.createElement("small");
    count.className = "category-count";
    caption.append(entrySigil(types[0] ?? "all"), title, count);
    row.append(input, caption);
    grid.append(row);
    const shortcut = document.createElement("button");
    shortcut.type = "button";
    shortcut.textContent = title.data;
    shortcut.dataset.category = id;
    shortcut.onclick = () => { input.click(); center(shortcut); };
    quick.append(shortcut);
    return { id, category, title, row, input, count, shortcut };
  });

  quick.addEventListener("keydown", event => {
    if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey || event.defaultPrevented) return;
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
    const visible = choices.filter(choice => !choice.shortcut.hidden);
    const index = visible.findIndex(choice => choice.shortcut === event.target);
    if (index < 0) return;
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? visible.length - 1
      : (index + (event.key === "ArrowRight" ? 1 : -1) + visible.length) % visible.length;
    const button = visible[next]!.shortcut;
    button.focus({ preventScroll: true });
    center(button);
  });

  function sync(counts?: Record<string, number>, typeCounts?: Record<string, number>): void {
    scope.hidden = !counts;
    const focused = document.activeElement;
    for (const choice of choices) {
      const { id, row, input, count, shortcut, category, title } = choice;
      title.data = shortcut.textContent = coveredCategoryLabel(category, typeCounts);
      const recorded = counts?.[id];
      const absent = typeCounts && category[2].length && category[2].every(type => !typeCounts[type]);
      const total = recorded ?? (absent ? 0 : undefined);
      const known = total !== undefined && Number.isSafeInteger(total) && total >= 0;
      count.textContent = known ? String(total) : "";
      input.setAttribute("aria-label", known ? `${title.data} (${total})` : title.data);
      shortcut.setAttribute("aria-label", input.getAttribute("aria-label")!);
      // A bookmarked category remains visible until the player leaves it.
      row.hidden = input.disabled = shortcut.hidden = id !== "all" && total === 0 && !input.checked;
      shortcut.setAttribute("aria-pressed", String(input.checked));
    }
    if (focused instanceof HTMLButtonElement && quick.contains(focused) && focused.hidden) {
      choices.find(choice => choice.input.checked)?.shortcut.focus({ preventScroll: true });
    }
    layout();
  }

  return { field, quick: rail, sync };
}
