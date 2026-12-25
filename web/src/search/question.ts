import type { PlayerSearchResponse, SearchQuestion } from "../api/types";
import type { ViewState } from "../components/state-panel";
import { t } from "../i18n";
import type { SearchState } from "./state";

export interface SearchPresentation {
  conditions: PlayerSearchResponse["query_conditions"];
  prompt?: ViewState;
  notice?: string;
}

function describeLookup(question: SearchQuestion): string | undefined {
  if (!question.subjects?.length) return;
  const names = question.subjects.map(name => t(`「${name}」`, `“${name}”`)).join(t("、", ", "));
  switch (question.kind) {
    case "subject": {
      const detail = question.goals.includes("detail");
      const acquisition = question.goals.includes("acquisition");
      if (detail && acquisition) {
        return t(`已按名称查找${names}的详情和获取方式。`, `Searched for details and ways to obtain ${names}.`);
      }
      if (acquisition) return t(`已按名称查找${names}的获取方式。`, `Searched for how to obtain ${names}.`);
      if (detail) return t(`已按名称查找${names}的详情。`, `Searched for details about ${names}.`);
      return t(`已按名称查找${names}。`, `Searched by name for ${names}.`);
    }
    case "default_skill":
      return t(`按自带战技${names}筛选。`, `Filtered by default skill ${names}.`);
    case "weapon_ashes":
      return t(`筛选可装在${names}上的战灰。`, `Filtered for Ashes of War compatible with ${names}.`);
    case "compatible":
      return t(`筛选可装配战灰${names}的装备。`, `Filtered for equipment that can take the ${names} Ash of War.`);
    case "skill":
      return t(`筛选自带战技${names}或可装配对应战灰的装备。`,
        `Filtered for equipment that starts with ${names} or can take its Ash of War.`);
  }
}

export function bindingLabel(question: SearchQuestion | undefined, entityId: string): string | undefined {
  const fields = question?.bindings?.[entityId];
  if (question?.kind !== "skill" || !Array.isArray(fields)) return;
  if (fields.includes("default_skill") && fields.includes("compatible_ash")) {
    return t("自带此战技，也可装配对应战灰", "Default skill and compatible Ash of War");
  }
  if (fields.includes("default_skill")) return t("自带此战技", "Default skill");
  if (fields.includes("compatible_ash")) return t("可装配对应战灰", "Compatible Ash of War");
}

export function prepareSearchPresentation(response: PlayerSearchResponse): SearchPresentation {
  const conditions = response.query_conditions;
  if (!conditions?.question) return { conditions };
  const { question } = conditions;
  const stopped = question.kind === "clarify" || question.kind === "unsupported";
  const usesMessage = stopped || question.kind === "partial";
  const localized = t(question.message ?? "", question.message_en ?? "").trim();
  const text = usesMessage
    ? localized || question.message?.trim() || question.message_en?.trim()
      || (stopped ? t("可以改用原句查找相关资料。", "Try the original wording to look for related entries.")
        : t("只识别了部分查询内容。", "Only part of the query was understood."))
    : describeLookup(question);
  if (!text) return { conditions };

  // Keep the cached response intact. The same notice may be read in another language.
  const duplicates = new Set(usesMessage ? [text, question.message?.trim(), question.message_en?.trim()] : [text]);
  const remaining = {
    ...conditions,
    issues: conditions.issues?.filter(issue => !duplicates.has(issue.trim())),
    notices: conditions.notices?.filter(notice => !duplicates.has(notice.trim())),
  };
  if (stopped && !response.groups.some(group => group.results.length)) {
    const title = question.kind === "clarify"
      ? t("请补充查询信息", "More details needed")
      : t("暂不支持此请求", "This request is not supported");
    return { conditions: remaining, prompt: { kind: "empty", title, message: text } };
  }
  return { conditions: remaining, notice: text };
}

export function originalQueryButton(state: SearchState, search: (next: SearchState) => void): HTMLButtonElement {
  const undo = document.createElement("button");
  undo.type = "button";
  undo.className = "button button--quiet";
  undo.dataset.action = "search-original-query";
  undo.textContent = t("按原句搜索", "Search the original query");
  undo.onclick = () => search({
    ...state,
    ignoredConditions: [...new Set([...(state.ignoredConditions ?? []), "question"])],
  });
  return undo;
}

export function renderQuestionNotice(notice: string, undo: HTMLButtonElement): HTMLElement {
  const row = document.createElement("div");
  row.className = "question-notice automatic-condition-chips";
  const text = document.createElement("p");
  text.textContent = notice;
  row.append(text, undo);
  return row;
}
