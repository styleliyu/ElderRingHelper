import { t } from "../i18n";
import { button, node, type GroupElements } from "./multi-results";

type Group = GroupElements & { total?: number };

function hasResults(group: Group): boolean {
  return group.section.dataset.status === "ready" && (group.total ?? 0) > 0 && !!group.body.childElementCount;
}

export function createResultIndex(
  groups: Group[], show: (id: string) => void, layout: (selected?: string) => void,
) {
  const folded = new Set<string>();
  let selected: string | undefined;
  const jump = node("select", "multi-jump");
  jump.id = "multi-jump";
  const prompt = new Option(t("定位", "Jump"), "", true, true);
  prompt.disabled = true;
  const hits = node("optgroup", "");
  hits.label = t("有结果的资料库", "Datasets with results");
  const expand = new Option("", ":expand");
  jump.append(prompt, hits);

  const rows = groups.map(group => {
    const id = group.choice.id;
    group.body.id = `dataset-body-${id}`;
    const toggle = button("multi-fold", group.name, () => {
      if (selected || !hasResults(group)) return;
      if (folded.has(id)) folded.delete(id);
      else folded.add(id);
      update(selected);
    });
    toggle.id = `dataset-fold-${id}`;
    toggle.setAttribute("aria-controls", group.body.id);
    group.title.setAttribute("aria-label", group.name);
    return { group, id, toggle, option: new Option(group.name, id) };
  });

  function update(active?: string): void {
    selected = active;
    let count = 0;
    for (const { group, id, toggle, option } of rows) {
      const ready = hasResults(group);
      if (!ready || selected === id) folded.delete(id);
      const closed = folded.has(id);
      if (closed && group.body.contains(document.activeElement)) toggle.focus({ preventScroll: true });
      group.body.hidden = closed;
      if (ready && !selected) {
        if (!group.title.contains(toggle)) group.title.replaceChildren(toggle);
        const action = closed ? t("展开", "Expand") : t("收起", "Collapse");
        toggle.title = `${action} · ${group.name}`;
        toggle.setAttribute("aria-label", toggle.title);
        toggle.setAttribute("aria-expanded", String(!closed));
      } else if (group.title.contains(toggle)) {
        const focused = document.activeElement === toggle;
        group.title.replaceChildren(group.name);
        if (focused && !group.section.hidden) group.title.focus({ preventScroll: true });
      }
      if (!ready) {
        option.remove();
        continue;
      }
      const label = `${group.total} · ${group.name}` + (closed ? t(" · 已收起", " · Collapsed") : "");
      if (option.text !== label) option.text = label;
      const current = hits.children.item(count++);
      if (current !== option) hits.insertBefore(option, current);
    }
    if (folded.size && !selected) {
      expand.text = t(`展开全部（${folded.size}）`, `Expand all (${folded.size})`);
      if (!jump.contains(expand)) jump.insertBefore(expand, hits);
    } else expand.remove();
    jump.disabled = count === 0;
    jump.title = count ? t(`定位到有结果的资料库（${count}）`, `Jump to a dataset with results (${count})`)
      : t("暂无可定位的结果", "No results to jump to");
    jump.setAttribute("aria-label", jump.title);
    layout(selected);
  }

  jump.onchange = () => {
    const id = jump.value;
    jump.value = "";
    if (id === expand.value) {
      folded.clear();
      update(selected);
      jump.focus({ preventScroll: true });
      return;
    }
    const group = groups.find(row => row.choice.id === id);
    if (!group || !hasResults(group)) return;
    folded.delete(id);
    const switching = !!selected && selected !== id;
    if (switching) show(id);
    else update(selected);
    group.title.focus({ preventScroll: true });
    const align = () => {
      if (document.activeElement !== group.title || group.section.hidden) return;
      group.section.scrollIntoView?.({ block: "start", behavior: "instant" });
    };
    // A source switch queues the removal of the empty-source notice above the groups.
    if (switching) queueMicrotask(align);
    else align();
  };

  return { jump, update, reset: () => folded.clear() };
}
