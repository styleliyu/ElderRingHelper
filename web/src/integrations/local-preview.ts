import type { ApiClient } from "../api/client";
import type { DatasetChoice, DiagnosticsResponse } from "../api/types";
import { datasetShortName, datasetVersion } from "../dataset-selection";
import { datasetDisplayLabel, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { localDetailBuild, localExcerpt, localHits, type LocalHit } from "./local-sources";
import { element, localSearch, type QuestionScope } from "./workspace";

interface LocalOptions {
  api: ApiClient;
  choices?: readonly DatasetChoice[];
  activeChoice?: DatasetChoice;
}

function library(id: string, choice?: DatasetChoice) {
  const section = element("section", "chat-sources__library");
  section.dataset.dataset = id;
  const name = choice ? datasetShortName(choice) : datasetDisplayLabel(id);
  const version = choice && datasetVersion(choice);
  const heading = element("h4", undefined, name);
  heading.append(element("span", undefined, version || t("未标注版本", "Version unavailable")));
  const body = element("div", "chat-sources__body", t("等待检索", "Queued"));
  section.append(heading, body);
  return { section, body, id, choice };
}

function showHit(body: HTMLElement, hit: LocalHit, owner: string, ids: string[]) {
  const article = element("article");
  const link = element("a", undefined, hit.name + " ↗");
  link.href = selectionHref(owner, ids, entryHash(hit.id));
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  const excerpt = element("p", undefined, hit.excerpt || t("正在读取摘录…", "Loading excerpt…"));
  article.append(link, excerpt);
  body.append(article);
  return excerpt;
}

export function localCatalog(
  scope: QuestionScope, options: LocalOptions, question?: HTMLTextAreaElement, diagnostics?: DiagnosticsResponse,
) {
  const { api, choices, activeChoice } = options;
  const catalog = localSearch(scope, question);
  const { panel, input, link } = catalog;
  const lookup = element("button", "button button--primary chat-local__lookup");
  lookup.type = "button";
  const actions = element("div", "chat-local__actions");
  link.before(actions);
  actions.append(lookup, link);
  const disclosure = element("details", "chat-sources");
  const summary = element("summary");
  summary.setAttribute("aria-live", "polite");
  const groups = element("div", "chat-sources__groups");
  disclosure.append(summary, element("p", "chat-local__hint", t(
    "每个资料库最多显示两条与问题密切相关的摘录。点击名称查看完整词条。",
    "See up to two closely related excerpts per library. Open a title for the full entry.",
  )), groups);
  panel.append(disclosure);

  let current: AbortController | undefined;
  const lookupLabel = t("查本地资料", "Look up locally");
  const reset = (): void => {
    current?.abort();
    current = undefined;
    lookup.textContent = lookupLabel;
    lookup.disabled = !input.value.trim();
    disclosure.hidden = true;
    groups.replaceChildren();
  };
  input.addEventListener("input", reset);
  reset();

  const lookupSources = async (): Promise<void> => {
    if (current) { reset(); return; }
    const query = input.value.trim();
    if (!query || api.datasetId !== scope.owner) return;
    const controller = new AbortController();
    current = controller;
    const { signal } = controller;
    const valid = () => !signal.aborted && api.datasetId === scope.owner && input.value.trim() === query;
    lookup.textContent = t("停止查询", "Cancel lookup");
    const results = scope.ids.map(id => library(id,
      choices?.find(item => item.id === id) ?? (activeChoice?.id === id ? activeChoice : undefined)));
    groups.replaceChildren(...results.map(result => result.section));
    groups.scrollTop = 0;
    disclosure.hidden = false;
    disclosure.open = true;
    let next = 0, done = 0;
    const progress = () => {
      summary.textContent = t(`来源摘录 · ${done}/${results.length} 库`, `Source excerpts · ${done}/${results.length} libraries`);
    };
    progress();

    const worker = async (): Promise<void> => {
      while (valid() && next < results.length) {
        const { body, id, choice } = results[next++]!;
        try {
          if (choice?.available === false) {
            body.textContent = t("本库暂不可用。", "This library is unavailable.");
            continue;
          }
          body.textContent = t("正在检索…", "Searching…");
          const client = api.forDataset(id);
          const { hits, build } = await localHits(client, query, signal);
          if (!valid()) return;
          if (!hits.length) {
            body.textContent = t("未找到密切相关的资料，可试试完整名称。", "No close matches. Try the full name.");
            continue;
          }
          body.replaceChildren();
          const missing = hits.map(hit => ({ hit, text: showHit(body, hit, id, scope.ids) }))
            .filter(row => !row.hit.excerpt);
          if (!missing.length) continue;
          const detailBuild = choice?.capabilities?.detail === false ? ""
            : await localDetailBuild(client, build, signal, id === scope.owner ? diagnostics : undefined);
          if (!valid()) return;
          for (const { hit, text } of missing) {
            const excerpt = detailBuild ? await localExcerpt(client, hit.id, detailBuild, signal) : "";
            if (!valid()) return;
            text.textContent = excerpt || t("暂无可核对的摘录。", "No verified excerpt available.");
          }
        } catch {
          if (valid()) body.textContent = t("本库查询未完成，请稍后重试。", "Could not search this library. Try again later.");
        } finally {
          done++;
          if (valid()) progress();
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(3, results.length) }, worker));
    if (current !== controller) return;
    if (!valid()) { reset(); return; }
    current = undefined;
    lookup.textContent = lookupLabel;
  };
  lookup.addEventListener("click", lookupSources);
  return {
    ...catalog,
    dispose() {
      lookup.removeEventListener("click", lookupSources);
      input.removeEventListener("input", reset);
      reset();
    },
  };
}
