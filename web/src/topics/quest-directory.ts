import type { QuestDirectory, QuestRecord } from "../api/quest-directory";
import { element, textLink } from "../dom";
import { aliasKey } from "../entry-detail/entry-controls";
import { questStageAnchor } from "../entry-detail/quest-text";
import { questGuideName, questProse } from "../entry-detail/quest-wording";
import { entryHash, topicHash } from "../router";
import type { RecordGroup } from "./index";
import "./quest-directory.css";

const tabs = [["quests", "全部支线"], ["choices", "关键选择"], ["items", "相关物品"]] as const;

export function questTab(query: URLSearchParams) {
  if (query.has("items")) return tabs[2];
  if (query.get("view") === "quests") return tabs[0];
  const branch = query.get("view") === "choices" || ["q", "pick", "scope", "kind"].some(key => query.has(key));
  return branch ? tabs[1] : tabs[0];
}

export function questTabs(header: HTMLElement, query: URLSearchParams, build: string) {
  const [active] = questTab(query);
  if (!header.querySelector(".quest-tabs")) {
    const nav = element("nav", "quest-tabs");
    nav.ariaLabel = "支线查阅";
    for (const [tab, title] of tabs) {
      if (active === tab) {
        const current = element("span", "", title);
        current.ariaCurrent = "page";
        nav.append(current);
      } else {
        const params = tab === "items" ? new URLSearchParams({ items: "all", edition: build }) : new URLSearchParams({ view: tab });
        const link = textLink(topicHash("quest-choices", params), title);
        link.dataset.topicKey = tab;
        nav.append(link);
      }
    }
    header.querySelector(".topic-note")?.before(nav);
  }
  return active;
}

export function directoryGroups(directory: QuestDirectory): RecordGroup[] {
  return directory.items.map(item => {
    const name = questGuideName(item.quest_id, item.name);
    const people = item.characters.map(c => c.name).join(" · ");
    const stages = item.stages.map(s => ({
      ...s, title: questProse(s, "title", s.title) || s.title,
      warning: s.warning && questProse(s, "warning", s.warning).trim() || null,
    }));
    return {
      id: item.quest_id, scope: item.scope === "base_game" ? "base" : "dlc", article: item.characters[0]!.member_id,
      label: people, hint: stages.length + " 步", data: { ...item, name, stages },
      options: stages.map(s => ({
        kind: "stage",
        kinds: [s.choice ? "exclusive" : "", s.failure ? "failure" : "", s.warning ? "warning" : ""].filter(Boolean),
        key: aliasKey([people, item.name, name, s.title, s.warning, "第" + s.display_order + "步"].join(" ")),
      })),
    };
  });
}

export function showQuestRecord(host: HTMLElement, quest: QuestRecord, matches?: boolean[]) {
  const heading = element("header", "quest-directory-title");
  heading.append(element("h2", "", quest.name));
  for (const person of quest.characters) {
    const link = textLink(entryHash(person.member_id) + "?anchor=section-questline",
      quest.characters.length === 1 ? "阅读完整支线 →" : person.name + " →");
    link.dataset.topicKey = person.member_id;
    heading.append(link);
  }
  const list = element("ol", "quest-directory-stages");
  for (const [i, step] of quest.stages.entries()) {
    if (matches && !matches[i]) continue;
    const row = element("li");
    const href = entryHash(quest.characters[0]!.member_id) + "?anchor=" + encodeURIComponent(questStageAnchor(step.stage_id));
    const link = textLink(href, step.title);
    link.dataset.topicKey = step.stage_id;
    link.prepend(element("span", "", "第 " + step.display_order + " 步"));
    row.append(link);
    if (step.choice) row.append(element("small", "", "互斥选择"));
    if (step.failure) row.append(element("small", "", "可能错过"));
    if (step.warning) row.append(element("p", "", step.warning));
    list.append(row);
  }
  host.append(heading, list);
}
