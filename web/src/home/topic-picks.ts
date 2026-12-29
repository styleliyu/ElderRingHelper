import type { Collection } from "../api/wiki-topics";
import { button, element } from "../dom";
import { t } from "../i18n";
import { playstyle, playstyles } from "../topics/playstyles";
import "./topic-picks.css";

const PAGE_SIZE = 3;

interface PickGroup {
  id: string;
  title: string;
  items: Collection[];
}

function pickGroups(items: Collection[]) {
  const groups: PickGroup[] = playstyles.map(style => ({
    id: style[0], title: t(style[1], style[2]), items: items.filter(item => playstyle(item.slug) === style),
  }));
  groups.push(
    { id: "themes", title: t("主题阅读", "Themes"), items: items.filter(item => !item.target && !playstyle(item.slug)) },
    { id: "sets", title: t("收集一览", "Collections"), items: items.filter(item => item.target > 0) },
  );
  const available = groups.filter(group => group.items.length);
  const picks = available.length > 1 ? [...new Set(available.map(group => group.items[0]!))] : items;
  const featured = { id: "", title: t("玩法精选", "Highlights"), items: picks };
  return available.length > 1 ? [featured, ...available] : [featured];
}

export function topicPicks(
  items: Collection[], build: string, ids: string[], readingOnly: boolean,
  active: () => boolean, show: (group: PickGroup, visible: Collection[]) => void,
) {
  const groups = pickGroups(items);
  const selection = ids.join(",");
  const saved = history.state?.homeTopicPicks;
  const prior = saved?.selection === selection && saved.build === build && saved.readingOnly === readingOnly
    ? saved : undefined;
  let group = groups.find(item => item.id === prior?.group) ?? groups[0]!;
  const first = group.id === prior?.group ? group.items.findIndex(item => item.slug === prior.first) : -1;
  let page = Math.max(0, Math.floor(first / PAGE_SIZE));
  const pages = () => Math.ceil(group.items.length / PAGE_SIZE);

  const select = element("select", "topic-picks__select");
  select.setAttribute("aria-label", t("按玩法浏览专题", "Browse topics by playstyle"));
  for (const item of groups) select.add(new Option(item.title, item.id, false, item === group));
  const pager = element("div", "topic-picks__pages");
  const position = element("span");
  position.setAttribute("role", "status");
  function step(delta: number, label: string) {
    const control = button(delta < 0 ? "‹" : "›", () => {
      if (!active() || pages() <= 1) return;
      page = (page + delta + pages()) % pages();
      paint(true);
    }, "topic-picks__step");
    control.setAttribute("aria-label", label);
    control.title = label;
    return control;
  }
  pager.append(step(-1, t("上一页专题", "Previous topics")), position, step(1, t("下一页专题", "Next topics")));
  function paint(save: boolean) {
    const start = page * PAGE_SIZE;
    const visible = group.items.slice(start, start + PAGE_SIZE);
    pager.hidden = pages() <= 1;
    position.textContent = `${page + 1} / ${pages()}`;
    show(group, visible);
    if (save) {
      const homeTopicPicks = { selection, build, readingOnly, group: group.id, first: visible[0]!.slug };
      history.replaceState({ ...history.state, homeTopicPicks }, "");
    }
  }
  select.onchange = () => {
    const next = groups.find(item => item.id === select.value);
    if (!active() || !next || next === group) return;
    group = next;
    page = 0;
    paint(true);
  };
  paint(false);
  return { select: groups.length > 1 ? select : undefined, pager };
}
