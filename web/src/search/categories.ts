import { element } from "../dom";
import { entrySigil } from "../components/sigil";
import { CATEGORY_LABELS_EN, ENTITY_TYPE_LABELS_EN, SEARCH_TYPE_LABELS_ZH, isEn, t } from "../i18n";
import type { CatalogResponse } from "./catalog";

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

export function catalogFacets() {
  return [
    ["weapon_types", t("武器类型", "Weapon Type")],
    ["effects", t("武器固有效果", "Passive Effects")],
    ["factions", t("已知阵营", "Factions")],
    ["armor_slots", t("防具部位", "Armor Slot")],
    ["place_regions", t("所在区域", "Region")],
    ["guide_roles", t("攻略内容与用途", "Guide topics and uses")],
    ["acquisition_types", t("获取途径", "How to obtain")],
    ["regions", t("获取地区", "Acquisition area")],
  ] as const;
}

export function coveredCategoryLabel(
  [id, label, members]: typeof CATEGORIES[number], typeCounts?: Record<string, number>,
): string {
  if (typeCounts && members.length > 1) {
    const supported = members.filter(type => (typeCounts[type] ?? 0) > 0);
    const single = supported.length === 1 ? supported[0] : undefined;
    // These three categories retain the broader heading even with one matching type.
    if (single && single !== "weapon" && single !== "character" && single !== "item") {
      return (isEn() ? ENTITY_TYPE_LABELS_EN[single] : SEARCH_TYPE_LABELS_ZH[single]) ?? categoryLabel(id, label);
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

export function railControls(strip: HTMLElement, tabs?: { signal: AbortSignal; manual: () => void }) {
  let position = 0;
  const limit = () => Math.max(0, strip.scrollWidth - strip.clientWidth);
  function arrow(direction: -1 | 1) {
    const button = element("button", tabs ? "multi-tab-scroll" : "category-quick__arrow");
    button.type = "button";
    button.dataset.direction = direction < 0 ? "left" : "right";
    if (tabs) {
      button.id = strip.id + "-" + button.dataset.direction;
      button.hidden = true;
      button.title = direction < 0 ? t("查看左侧资料库", "Show datasets to the left") : t("查看右侧资料库", "Show datasets to the right");
    } else {
      button.title = direction < 0 ? t("查看左侧分类", "Show categories to the left") : t("查看右侧分类", "Show categories to the right");
    }
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-controls", strip.id);
    button.onclick = () => {
      if (tabs?.signal.aborted || button.getAttribute("aria-disabled") === "true") return;
      tabs?.manual();
      move(strip.scrollLeft + direction * Math.floor(strip.clientWidth * .8));
    };
    return button;
  }
  const left = arrow(-1), right = arrow(1);
  function edge(button: HTMLButtonElement, reached: boolean) {
    button.setAttribute("aria-disabled", String(reached));
    button.tabIndex = reached ? -1 : 0;
  }
  function syncEdges() {
    position = strip.scrollLeft;
    edge(left, position <= 1);
    edge(right, limit() - position <= 1);
  }
  function move(next: number) {
    strip.scrollLeft = Math.max(0, Math.min(limit(), next));
    syncEdges();
  }
  strip.addEventListener("scroll", () => {
    if (tabs && Math.abs(strip.scrollLeft - Math.min(position, limit())) > 1) tabs.manual();
    syncEdges();
  }, { passive: true, signal: tabs?.signal });
  return { left, right, move, syncEdges, reset: () => { position = 0; } };
}

function categoryRail(strip: HTMLElement) {
  const rail = element("div", "category-rail");
  strip.id = `category-quick-${++nextQuickId}`;
  const { left, right, move, syncEdges } = railControls(strip);
  rail.append(left, strip, right);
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
  // ResizeObserver will measure an unpainted or previously hidden rail.
  return { rail, layout: () => { if (lastLayout || typeof ResizeObserver === "undefined") layout(); }, center };
}

export function createCategories(active: string, _multi?: boolean) {
  const field = element("fieldset", "filter-fieldset category-fieldset");
  const grid = element("div", "category-grid");
  field.append(element("legend", undefined, t("分类", "Categories")), grid);
  const quick = element("div", "category-quick");
  quick.setAttribute("role", "group");
  quick.setAttribute("aria-label", t("快速分类", "Quick categories"));
  const { rail, layout, center } = categoryRail(quick);
  const choices = CATEGORIES.map(category => {
    const [id, label, types] = category;
    const title = document.createTextNode(categoryLabel(id, label));
    const row = element("label", "category-chip");
    const input = element("input");
    input.type = "radio";
    input.name = "category";
    input.value = id;
    input.checked = id === active;
    const caption = element("span", "category-choice");
    caption.append(entrySigil(types[0] ?? "all"), title);
    row.append(input, caption);
    grid.append(row);
    const shortcut = element("button");
    shortcut.type = "button";
    shortcut.textContent = title.data;
    shortcut.dataset.category = id;
    shortcut.onclick = () => { input.click(); center(shortcut); };
    quick.append(shortcut);
    return { id, category, title, row, input, shortcut };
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
    const focused = document.activeElement;
    for (const choice of choices) {
      const { id, row, input, shortcut, category, title } = choice;
      title.data = shortcut.textContent = coveredCategoryLabel(category, typeCounts);
      const absent = typeCounts && category[2].length && category[2].every(type => !typeCounts[type]);
      const total = counts?.[id] ?? (absent ? 0 : undefined);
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
