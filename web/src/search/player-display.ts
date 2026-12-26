import type { ModItemFact } from "../api/types";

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
  return ![fact.label_zh, fact.label_en].some(label => technicalFact.test(label?.trim() ?? ""));
}
