import type { PlayerSearchResponse, SearchQuestion } from "../api/types";
import type { ViewState } from "../components/state-panel";
import { STAT_FILTER_LABELS_EN, t } from "../i18n";
import { STAT_LABELS } from "./filters";
import { intentLink } from "./intent-links";
import type { SearchState } from "./state";

export interface SearchPresentation {
  conditions: PlayerSearchResponse["query_conditions"];
  prompt?: ViewState;
  notice?: string;
}

type Conditions = NonNullable<SearchPresentation["conditions"]>;
const internalField = /\b(?:[a-z][a-z0-9]*_[a-z0-9_]+|er:[a-z]+:|[a-z]+\.[a-z_]+\b|(?:score|rank|bucket|cursor|model|index)\s*[:=])/iu;
const diagnostic = /向量|索引|算法|模型|候选池|调试|召回率|相关度分数|\b(?:traceback|exception|typeerror|valueerror|sqlite|bm25|onnx|fts5?|embedding|rerank|retrieval score|vector|stack trace)\b|[a-z]:\\|\/(?:v1|datasets|private|home|users|tmp)\//iu;

function publicText(text: string | undefined, en = false): string {
  if (!text?.trim()) return "";
  const labels = en ? STAT_FILTER_LABELS_EN : STAT_LABELS;
  const named = text.trim().replace(/\b(?:requirements\.\w+|status_buildup\.\w+|fp_cost|stamina_cost)\b/gu,
    key => Object.hasOwn(labels, key) ? labels[key]! : key);
  if (internalField.test(named) || diagnostic.test(named)) return "";
  return named.replaceAll("候选词条", "相关词条").replaceAll("候选结果", "可能相关的结果")
    .replaceAll("明确字段", "明确属性").replaceAll("识别字段", "识别属性");
}

function presentConditions(source: Conditions, duplicates: Set<string>): Conditions {
  function messages(zh: string[] | undefined, en: string[] | undefined, fallback: string) {
    const duplicate = (line: string) => duplicates.has(line.trim());
    // A bilingual pair refers to one notice. Remove both sides together before localizing.
    const aligned = zh?.length === en?.length;
    const keep = (lines: string[] | undefined, other: string[] | undefined, english: boolean) =>
      lines?.filter((line, i) => !duplicate(line) && !(aligned && other?.[i] && duplicate(other[i])))
        .map(line => publicText(line, english) || fallback);
    return [keep(zh, en, false), keep(en, zh, true)] as const;
  }
  const [issues, issues_en] = messages(source.issues, source.issues_en,
    t("有条件无法核对。请调整条件，或按原句搜索。", "Some filters could not be checked. Adjust them or search the original wording."));
  const [notices, notices_en] = messages(source.notices, source.notices_en,
    t("部分资料无法核对，请打开词条确认。", "Some details could not be checked. Open an entry to verify them."));
  return {
    ...source, issues, issues_en, notices, notices_en,
    interpretation: publicText(source.interpretation) || undefined,
    interpretation_en: publicText(source.interpretation_en, true) || undefined,
    applied: source.applied?.map((row, i) => ({
      ...row,
      label: publicText(row.label) || t("条件 ", "Filter ") + (i + 1),
      label_en: publicText(row.label_en, true) || undefined,
    })),
    choices: source.choices?.map(row => ({
      ...row, label: publicText(row.label), label_en: publicText(row.label_en, true) || undefined,
    })).filter(row => row.label),
  };
}

function describeLookup(question: SearchQuestion, groups: PlayerSearchResponse["groups"]): string | undefined {
  if (question.kind === "swappable") {
    return t("只列出至少有一条战灰兼容记录的装备。", "Showing equipment with at least one documented compatible Ash of War.");
  }
  if (question.kind === "innate") {
    return t("只列出有自带战技记录的装备。", "Showing equipment with a recorded default skill.");
  }
  if (!question.subjects?.length || question.subjects.some(value => !publicText(value))) return;
  const names = question.subjects.map(name => t(`「${name}」`, `“${name}”`)).join(t("、", ", "));
  switch (question.kind) {
    case "subject": {
      const detail = question.goals.includes("detail");
      const acquisition = question.goals.includes("acquisition");
      if (acquisition && groups.some(group => group.results.length)
        && !groups.some(group => group.results.some(row => row.intent_section === "acquisition" && intentLink(row)))) {
        return t(`已按名称查找${names}。本页结果暂无可直达的获取记录。`,
          `Searched by name for ${names}. No direct acquisition links on this page.`);
      }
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
  if (!conditions) return { conditions };
  if (!conditions.question) return { conditions: presentConditions(conditions, new Set()) };
  const { question } = conditions;
  const stopped = question.kind === "clarify" || question.kind === "unsupported";
  const usesMessage = stopped || question.kind === "partial";
  const original = publicText(question.message);
  const translated = publicText(question.message_en, true);
  const text = usesMessage
    ? t(original, translated) || original || translated
      || (stopped ? t("可以改用原句查找相关资料。", "Try the original wording to look for related entries.")
        : t("只识别了部分查询内容。", "Only part of the query was understood."))
    : describeLookup(question, response.groups);
  if (!text) return { conditions: presentConditions(conditions, new Set()) };

  // Keep the cached response intact. The same notice may be read in another language.
  const duplicates = new Set(usesMessage ? [text, question.message?.trim() || "", question.message_en?.trim() || ""] : [text]);
  const remaining = presentConditions(conditions, duplicates);
  if (stopped && !response.groups.some(group => group.results.length)) {
    const title = question.kind === "clarify"
      ? t("请补充查询信息", "More details needed")
      : t("暂不支持此请求", "This request is not supported");
    return { conditions: remaining, prompt: { kind: "empty", title, message: text } };
  }
  const count = question.same_name_count;
  const notice = count && count > 1 ? text + t(
    "有同名记录，可输入完整战灰名缩小范围。",
    " Multiple entries share this name. Try the full Ash of War name.",
  ) : text;
  return { conditions: remaining, notice };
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
