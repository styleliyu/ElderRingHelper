import type { DatasetChoice } from "../api/types";
import { datasetIds, datasetScopeLabel, datasetVersion, linkedDatasets } from "../dataset-selection";
import { datasetDisplayLabel, t } from "../i18n";
import { selectionHref } from "../router";

export function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function questionScope(datasetId: string, activeChoice?: DatasetChoice, selected?: readonly string[]) {
  const [owner = "eldenring"] = datasetIds([datasetId]);
  const choice = activeChoice?.id === owner ? activeChoice : undefined;
  const ids = selected ? datasetIds(selected) : linkedDatasets(new URLSearchParams(location.search));
  const name = datasetDisplayLabel(owner, choice?.label, choice?.label_en);
  const details = choice ? [datasetVersion(choice), choice.scope || choice.mod_collection ? datasetScopeLabel(choice) : ""]
    .filter(Boolean).join(" · ") : "";
  return { owner, name, details, ids: ids.includes(owner) ? ids : [owner] };
}

export type QuestionScope = ReturnType<typeof questionScope>;

export function scopeBanner({ name, details, ids }: QuestionScope): HTMLElement {
  const banner = element("div", "chat-scope");
  banner.id = "chat-scope";
  banner.append(
    element("span", undefined, t("问答仅查", "Q&A only uses")),
    element("strong", undefined, name),
  );
  if (details) banner.append(element("span", "chat-scope__details", details));
  if (ids.length > 1) {
    banner.append(element("p", undefined, t(
      `已选 ${ids.length} 个资料库。跨库请用图鉴检索，切换问答库请在顶栏单选。`,
      `${ids.length} libraries selected. Use the catalog to search across them, or select one library in the header to switch Q&A.`,
    )));
  }
  return banner;
}

export function localSearch(scope: QuestionScope, question?: HTMLTextAreaElement) {
  const panel = element("aside", "chat-local");
  const title = t("本地图鉴检索", "Local catalog search");
  panel.setAttribute("role", "search");
  panel.setAttribute("aria-label", title);
  const count = scope.ids.length;
  const coverage = count > 1 ? t(`已选 ${count} 库`, `${count} selected libraries`) : scope.name;
  const input = element("input", "chat-local__input");
  input.type = "search";
  input.autocomplete = "off";
  input.maxLength = 1000;
  input.placeholder = t("物品、人物或地点", "Item, character or place");
  input.setAttribute("aria-label", t("图鉴关键词", "Catalog keywords"));
  input.setAttribute("aria-describedby", "chat-local-hint");
  const link = element("a", "button button--secondary chat-local__link");
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  const refreshLink = (): void => {
    const q = input.value.trim();
    link.href = selectionHref(scope.owner, scope.ids, q ? `#/search?${new URLSearchParams({ q })}` : "#/search");
    link.textContent = (q ? t("检索", "Search") : t("浏览", "Browse")) + " · " + coverage + " ↗";
  };
  input.addEventListener("input", refreshLink);
  input.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing || event.keyCode === 229 || event.repeat) return;
    event.preventDefault();
    refreshLink();
    link.click();
  });
  refreshLink();

  let previous = "";
  const transfer = element("button", "chat-local__transfer");
  transfer.type = "button";
  const updateTransfer = (): void => {
    const draft = question?.value.trim();
    transfer.hidden = !draft && !previous;
    transfer.textContent = draft
      ? t("带入当前问题", "Use draft question")
      : t("带入上次提问", "Use last question");
  };
  question?.addEventListener("input", updateTransfer);
  transfer.addEventListener("click", () => {
    input.value = (question?.value.trim() || previous).replace(/\s+/gu, " ");
    input.dispatchEvent(new Event("input"));
    input.focus();
    input.select();
  });
  updateTransfer();
  const hint = element("p", "chat-local__hint", t(
    "本地查找无需密钥，也不会把关键词发给外部问答服务。打开检索页后，关键词会出现在新标签页的网址中。",
    "Local lookup needs no key and does not share keywords with the external Q&A service. Opening search puts keywords in the new tab’s address.",
  ));
  hint.id = "chat-local-hint";
  panel.append(element("h3", undefined, title), input, transfer, link, hint);
  return {
    panel, input, link,
    remember(value: string) {
      previous = value;
      updateTransfer();
    },
    clear() {
      previous = "";
      input.value = "";
      input.dispatchEvent(new Event("input"));
      updateTransfer();
    },
  };
}
