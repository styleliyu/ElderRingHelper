import { ApiClientError, type ApiClient } from "../api/client";
import { t } from "../i18n";

export function mountRandomEntry(
  host: HTMLElement, api: ApiClient, excludeId: string | undefined,
  navigate: (id: string) => void,
): () => void {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button--secondary";
  button.textContent = t("随机词条", "Random Entry");
  const status = document.createElement("span");
  status.setAttribute("role", "status");
  const controller = new AbortController();
  let pending = false;
  button.addEventListener("click", async () => {
    if (pending || controller.signal.aborted) return;
    pending = true;
    button.disabled = true;
    status.textContent = t("正在寻找词条…", "Finding an entry…");
    try {
      const result = await api.randomEntry(excludeId, controller.signal);
      if (controller.signal.aborted) return;
      if (result.status === "empty" && result.entity_id === null) {
        status.textContent = t("暂无其他可探索的词条。", "No other entries available.");
      } else if (result.status === "found" && result.entity_id && result.build_id) {
        navigate(result.entity_id);
      } else {
        throw new Error("invalid random entry response");
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      status.textContent = error instanceof ApiClientError && error.status === 404
        ? t("随机探索暂未启用。", "Random entry is disabled.")
        : t("暂时无法打开随机词条，请重试。", "Unable to open a random entry. Please try again.");
    } finally {
      pending = false;
      button.disabled = false;
    }
  });
  host.append(button, status);
  return () => controller.abort();
}
