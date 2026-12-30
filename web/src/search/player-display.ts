import type { ModItemFact } from "../api/types";
import { t } from "../i18n";

const lookupKey = /^(?:[a-z][\w.-]*:[\w.-]+:[\w:.-]+|[a-z][\w-]*_[\w.-]+|(?:items|requirements|status_buildup)\.[\w.-]+|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})$/iu;
const localPath = /(?:\b[a-z]:[\\/]|\\\\[\w.-]+\\|file:\/\/|(?:^|[\s（(：:])(?:\/(?:home|Users|tmp|mnt)\/|(?:\.\.?[\\/])?(?:artifacts|data|web)[\\/](?:rag|local|src)[\\/]))/iu;
const diagnostics = /(?:\b(?:entity_id|article_id|icon_id|group_id|rank_score|rerank_score|score|rank)\s*[:=]|(?:排序分|匹配分|相关度得分|内部编号|骨灰编号)\s*[:：=]|(?:^|\s)(?:er|mod):[\w:./-]+)/iu;
const technicalFact = /(?:编号|同版参数表|内部标识|数据来源路径|文件路径|排序分|匹配分|相关度得分|(?:\b|_)id$|^same-release parameters$|^file path$|^score$|^rank$)/iu;

// These checks only affect the text displayed on cards. IDs still identify links and filters.
export function playerText(value: string | null | undefined): string {
  if (typeof value !== "string") return "";
  const text = value.trim();
  return lookupKey.test(text) || localPath.test(text) || diagnostics.test(text) ? "" : text;
}

export function playerName(value: string | null | undefined): string {
  const text = playerText(value);
  return /^\d+$/.test(text) ? "" : text;
}

export function showCardFact(fact: ModItemFact): boolean {
  return !/^资料涵盖\s*\d+\s*个版本$/u.test(fact.value_zh?.trim())
    && ![fact.label_zh, fact.label_en].some(label => technicalFact.test(label?.trim() ?? ""));
}

export function cardFactText(fact: ModItemFact, alias = false) {
  if (/^(?:\d{4}-\d\d-\d\d 作者回复 · |指南|社区资料)未标版[号次](?: · 现版待核)?$/u.test(fact.value_zh)) {
    return t("未注明版本", "Version not specified");
  }
  const log = /^(\d[\d. →]*) · 日志记录，后续未核$/u.exec(fact.value_zh)?.[1]?.replaceAll(" ", "");
  if (log) return t("日志 " + log + "，后续未核", log + " notes · later unverified");
  return playerText(alias ? fact.value_en : t(fact.value_zh, fact.value_en));
}
