import type { EntryDetailResponse } from "../api/types";
import { button, element, textLink } from "../dom";
import { t } from "../i18n";
import type { LookupApi } from "./icon-lookup";
import { commonLinks, type PairTarget } from "./icon-pair";
import { relatedGroup } from "./relation-browser";
import { separateSharedAshes, sharedRelations } from "./shared-relations";
import "./object-selection.css";

export const MAX_OBJECTS = 6;

export interface CheckedObject {
  item: PairTarget;
  detail: EntryDetailResponse;
}

export function objectSelection(
  entries: PairTarget[], library: string, href: (id: string) => string,
  cancel: () => void, remove?: (id: string) => void,
) {
  const selected = element("div", "icon-lookup__pair object-selection");
  const header = element("div", "object-selection__header");
  const material = entries[0]!.type === "material";
  const label = material ? t("已选材料", "Ingredients") : t("已选战技", "Skills");
  const count = remove ? label + " " + entries.length + " / " + MAX_OBJECTS : label;
  const name = element("strong", "", count);
  name.append(element("small", "muted", library));
  header.append(name, button(t("取消组合", "Cancel pair"), cancel));
  const list = element("div", "object-selection__entries");
  list.setAttribute("role", "list");
  list.setAttribute("aria-label", count);
  for (const [index, { id, name }] of entries.entries()) {
    const item = element("span", "object-selection__item");
    item.setAttribute("role", "listitem");
    const label = entries.some(other => other.id !== id && other.name === name)
      ? name + "（" + t(`第 ${index + 1} 项`, `Pick ${index + 1}`) + "）" : name;
    item.append(textLink(href(id), label, "icon-lookup__entry"));
    if (remove && entries.length > 1) {
      const drop = button("×", () => remove(id), "object-selection__remove");
      drop.setAttribute("aria-label", t("移除", "Remove ") + label);
      item.append(drop);
    }
    list.append(item);
  }
  selected.append(header, list);
  if (entries.length === MAX_OBJECTS) {
    selected.append(element("p", "muted", t("已选满，移除一项后可继续添加。", "Remove one to add another.")));
  }
  return selected;
}

function emptyMessage(material: boolean, many: boolean) {
  if (material) return many
    ? t("已收录的配方没有同时用到全部所选材料。", "No recorded recipe uses all selected ingredients.")
    : t("已收录的配方没有同时使用这两种材料。", "No recorded recipe uses both materials.");
  return many
    ? t("已收录的武器中没有能分别安装全部所选战技的。", "No recorded weapon accepts every selected skill.")
    : t("已收录的武器中没有两种战技都能装的。", "No recorded weapon accepts both alternatives.");
}

export async function selectionResults(
  entries: CheckedObject[], api: LookupApi, signal: AbortSignal, href: (id: string) => string,
  current: () => boolean, status: HTMLElement,
) {
  const many = entries.length > 2;
  const material = entries[0]!.item.type === "material";
  status.textContent = many ? t("正在核对整组记录…", "Checking all entries…")
    : t("正在核对双方的全部记录…", "Checking both complete lists…");
  const group = many
    ? await sharedRelations(entries.map(pick => pick.item), api, signal, href, entries.map(pick => pick.detail))
    : await commonLinks(entries[0]!.item, entries[1]!.item, api, signal, href);
  if (!current()) return;
  if (!group.rows.length) {
    status.textContent = emptyMessage(material, many);
    return;
  }
  if (material) {
    status.textContent = many ? "" : t("配方可能还需其他材料或制作笔记。", "Recipes may require other materials or cookbooks.");
  } else {
    status.textContent = t("每把武器均可分别安装所选战技，一次只能选一种。", "Each weapon accepts the selected skills, one at a time.");
  }
  const ashes = material ? [] : separateSharedAshes(group);
  const section = relatedGroup(group, current);
  if (ashes.length) {
    const links = element("div", "icon-lookup__also");
    links.append(...ashes.map(ash => textLink(ash.href, ash.label, "icon-lookup__entry")));
    section.querySelector("strong")?.after(links);
  }
  return section;
}
