import { t } from "../i18n";

// Response details can contain validation input, local paths or service errors.
export function requestErrorMessage(path: string, status: number, code?: string): string {
  switch (code) {
    case "answer_session_expired":
      return t("问答授权已过期，请在问答设置中重新开启。", "Your Q&A session expired. Turn it on again in Q&A Settings.");
    case "answer_session_required":
      return t("请先在问答设置中开启问答。", "Turn on Q&A in Settings first.");
    case "invalid_cursor":
    case "cursor_mismatch":
      return t("搜索结果已更新，请重新搜索。", "The results have changed. Run your search again.");
    case "feedback_build_changed":
    case "feedback_entry_unavailable":
      return t("词条已变动，请重新打开词条再提交。", "The entry changed. Reopen it before sending feedback.");
    case "feedback_disabled":
      return t("暂时无法接收反馈。请先保留你的内容。", "Feedback is unavailable. Keep a copy of your message for now.");
    case "invalid_feedback":
      return t("请检查反馈内容，修改后再提交。", "Check your feedback and try again.");
  }
  if (status === 429) return t("操作太频繁，请稍等片刻再试。", "Please wait a moment before trying again.");
  if (status === 408 || status === 504) return t("等待时间过长，请稍后重试。", "This is taking too long. Try again shortly.");
  if (path.startsWith("/v1/settings/answering")) {
    if (status === 403) return t("请在本机打开助手后修改问答设置。", "Open the helper on this device to change Q&A settings.");
    if (status === 422) return t("请检查密钥，并确认已同意发送问题和资料片段。", "Check your key and confirm permission to share questions and excerpts.");
    return t("暂时无法使用问答设置，请检查本地服务并重试。", "Q&A settings are unavailable. Check the local service and try again.");
  }
  if (status === 401 || status === 403) return t("当前无法访问，请从助手首页重新打开。", "Access is unavailable. Reopen this page from the helper’s home screen.");
  if (status === 404 || code === "not_found") return t("没有找到这份资料，请检查所选资料库。", "This information was not found. Check the selected library.");
  if (status === 409) return t("资料已更新，请刷新页面后重试。", "The data has changed. Refresh the page and try again.");
  if (status === 413) return t("内容过大，请缩短文字或换用较小的图片。", "Shorten the text or choose a smaller image.");
  if (status === 400 || status === 422) {
    if (path === "/v1/icon-search") return t("请重新选择图标，或调整筛选条件。", "Choose the icon again or adjust your filters.");
    if (path === "/v1/answer") return t("请缩短问题并写明要查询的名称。", "Shorten the question and include a name.");
    return t("请检查输入内容和筛选条件后重试。", "Check the text and filters, then try again.");
  }
  if (code === "index_not_ready" || code === "data_unavailable") {
    return t("资料库暂不可用，请稍后重试或切换资料库。", "This library is unavailable. Try again later or switch libraries.");
  }
  return t("暂时无法完成操作，请稍后重试。", "This action could not be completed. Try again later.");
}
