import { t } from "../i18n";
import type { CatalogResponse } from "./catalog";
import { button, node, type GroupElements } from "./multi-results";
import { iconCount } from "./multi-state";

export function compactSwitcher(groups: GroupElements[], show: (id?: string) => void) {
  const controls = node("div", "multi-switcher");
  const select = node("select", "multi-source");
  select.id = "multi-source";
  select.setAttribute("aria-label", t("查看各库结果", "Show results from"));
  const all = new Option(t("全部资料库", "All datasets"), "");
  const choices = groups.map(group => new Option(group.name, group.choice.id));
  select.append(all, ...choices);
  select.onchange = () => show(select.value || undefined);
  const neighbor = (direction: number) =>
    select.options[(select.selectedIndex + direction + select.length) % select.length]!;
  const step = (direction: number) => () => show(neighbor(direction).value || undefined);
  const previous = button("multi-step multi-step--previous", "", step(-1));
  const next = button("multi-step multi-step--next", "", step(1));
  previous.id = "multi-previous";
  next.id = "multi-next";
  controls.append(previous, select, next);

  function update(selected: string | undefined): void {
    groups.forEach((group, index) => {
      const status = group.tabCount.textContent;
      const label = status && selected !== group.choice.id ? `${status} · ${group.name}` : group.name;
      if (choices[index]!.text !== label) choices[index]!.text = label;
    });
    select.value = selected ?? "";
    select.title = select.selectedOptions[0]?.text ?? all.text;
    previous.setAttribute("aria-label", t(`查看上一组，${neighbor(-1).text}`, `Previous group, ${neighbor(-1).text}`));
    next.setAttribute("aria-label", t(`查看下一组，${neighbor(1).text}`, `Next group, ${neighbor(1).text}`));
  }
  return { controls, select, update };
}

type Source = GroupElements & { total?: number; inventory?: CatalogResponse };

function missingIcons(group: Source): boolean {
  return group.section.dataset.status === "missing-icons" && iconCount(group.choice, group.inventory) === 0;
}

function sourceButton(group: GroupElements, show: (id: string) => void): HTMLButtonElement {
  const pick = button("button button--quiet", group.name, () => {
    show(group.choice.id);
    group.title.focus({ preventScroll: true });
    group.title.scrollIntoView?.({ block: "nearest" });
  });
  pick.title = group.tab.title;
  pick.setAttribute("aria-controls", group.section.id);
  return pick;
}

export function groupOverview(panels: HTMLElement, groups: Source[], show: (id: string) => void) {
  const misses = node("div", "multi-misses");
  const label = node("span", "", t("没有匹配项", "No matches"));
  misses.append(label);
  const choices = groups.map(group => {
    const pick = sourceButton(group, show);
    pick.id = `multi-empty-${group.choice.id}`;
    misses.append(pick);
    return pick;
  });
  panels.append(misses);

  return (selected?: string): void => {
    let empty = 0, cards = 0, compact = 0;
    const pending: HTMLElement[] = [];
    let focus: HTMLButtonElement | undefined;
    groups.forEach((group, index) => {
      const { section, body, notice, total } = group;
      const ready = section.dataset.status === "ready" && !notice.hasChildNodes();
      const textOnly = ready && group.choice.capabilities?.icon_search !== true && iconCount(group.choice, group.inventory) === 0;
      const info = textOnly ? [group.caption, t("暂无图标", "No icons")].filter(Boolean).join(" · ") : group.caption;
      if (group.info.textContent !== info) {
        group.info.textContent = info;
        group.info.hidden = !info;
        group.tab.title = [group.name, info].filter(Boolean).join(" · ");
      }
      const folded = !selected && ready && total === 0 && !body.childElementCount;
      const summarized = !selected && missingIcons(group) && !notice.hasChildNodes() && !body.childElementCount;
      if (folded && section.contains(document.activeElement)) focus = choices[index];
      section.hidden = folded || summarized || (!!selected && selected !== group.choice.id);
      choices[index]!.hidden = !folded;
      if (folded) empty++;
      const count = ready && !body.hidden && (total === 1 || total === 2)
        ? body.querySelector(":scope > .catalog-results")?.childElementCount : undefined;
      if (count && count <= 2 && !body.querySelector(".catalog-pagination")) {
        section.dataset.cards = String(count);
        compact++;
        cards += count;
      } else if (!body.hasAttribute("inert")) {
        delete section.dataset.cards;
        if (section.dataset.status === "loading" && !body.childElementCount) pending.push(section);
      }
    });
    misses.hidden = empty === 0;
    label.hidden = empty === groups.length;
    panels.hidden = !selected && pending.length === groups.length;
    if (selected) delete panels.dataset.columns;
    else if (!groups.some(group => group.body.hasAttribute("inert"))) {
      // Reserve adjacent slots while the remaining libraries resolve.
      if (compact && pending.length) {
        const size = cards === compact ? 1 : 2;
        for (const section of pending) section.dataset.cards = String(size);
        compact += pending.length;
        cards += pending.length * size;
      }
      if (compact > 1) panels.dataset.columns = String(Math.min(cards, 4));
      else delete panels.dataset.columns;
    }
    focus?.focus({ preventScroll: true });
  };
}

export function renderCoverage(
  host: HTMLElement, groups: Source[], selected: string | undefined, clearButton: () => HTMLButtonElement | string, show: (id?: string) => void,
  includeText: () => void,
): void {
  const focus = groups.find(group => group.choice.id === selected);
  const focusedMissing = !!focus && missingIcons(focus);
  const known = groups.filter(group => group.total !== undefined);
  const pending = groups.some(group => group.section.dataset.status === "loading");
  const hasHits = known.some(group => group.total);
  const related = known.filter(group => group.total === 0 && group.body.querySelector(".multi-related"));
  const focusedRelated = focus && related.includes(focus);
  const relatedHint = t("只找到可能相关的词条，请核对。", "Only possible matches found. Please check them.");
  const issues = groups.filter(group =>
    ["missing-icons", "skipped", "error", "stale", "unavailable"].includes(group.section.dataset.status ?? ""));
  const expanded = host.querySelector("details")?.open;
  host.replaceChildren();
  if ((focus?.total === 0 || focusedMissing) && (hasHits || (!pending && related.length && !focusedRelated))) {
    if (!focusedMissing) host.append(node("span", "", focusedRelated ? relatedHint : t("本库没有匹配项。", "No matches here.")));
    host.append(button("button button--quiet", t("查看全部资料库", "View all datasets"), () => show()));
  } else if (!focusedMissing && !pending && known.length && !hasHits) {
    host.append(node("span", "", related.length ? relatedHint : t("已查资料库中没有匹配项。", "No matches in the datasets searched.")),
      clearButton());
  }
  if (!issues.length) return;
  const details = node("details", "multi-coverage");
  details.open = !!expanded;
  const count = (status: string) => issues.filter(group => group.section.dataset.status === status).length;
  const missing = count("missing-icons"), skipped = count("skipped");
  const unavailable = count("unavailable");
  const failed = count("error") + count("stale");
  const summary = [
    missing && t(`${missing} 库暂无已核实图标`, `${missing} without verified icons`),
    skipped && t(`${skipped} 库不适用`, `${skipped} skipped`),
    unavailable && t(`${unavailable} 库不可用`, `${unavailable} offline`),
    failed && t(`${failed} 库未加载`, `${failed} failed to load`),
  ].filter(Boolean).join(" · ");
  const list = node("ul", "");
  for (const group of issues) {
    const item = node("li", "");
    const pick = sourceButton(group, show);
    pick.id = `multi-issue-${group.choice.id}`;
    const reason = group.section.dataset.status === "skipped" ? group.notice.textContent : group.count.textContent;
    item.append(pick, node("span", "", reason ?? ""));
    list.append(item);
  }
  const heading = node("summary", "", summary);
  heading.id = "multi-coverage-heading";
  details.append(heading, list);
  host.append(details);
  if (focusedMissing || (!selected && missing && groups.every(group => !group.choice.available || missingIcons(group)))) {
    const include = button("button button--quiet", t("取消“仅带图标”", "Include text-only entries"), includeText);
    include.id = "multi-include-text";
    host.append(include);
  } else if (skipped + missing === groups.length) {
    host.append(clearButton());
  }
}
