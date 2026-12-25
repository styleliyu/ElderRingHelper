import type { ApiClient } from "../api/client";
import type { AnswerEvidence, AnswerResponse, DiagnosticsResponse } from "../api/types";
import { localizedName, t } from "../i18n";
import { datasetHref, entryHash } from "../router";

export interface CitationContext {
  api: ApiClient;
  diagnostics: DiagnosticsResponse;
  signal: AbortSignal;
}

export function bindCitationLinks(
  disclosure: HTMLDetailsElement,
  citedRows: { item: AnswerEvidence; entry: HTMLElement }[],
  answer: AnswerResponse,
  { api, diagnostics, signal }: CitationContext,
): void {
  const { datasetId } = api;
  const provenance = answer.retrieval_diagnostics;
  if (answer.status !== "ok" || !diagnostics.capabilities.detail ||
      (diagnostics.detail?.status != null && diagnostics.detail.status !== "ready") ||
      provenance?.dataset_id !== datasetId || !provenance.citation_targets ||
      !answer.build_id || (diagnostics.build_id != null && diagnostics.build_id !== answer.build_id)) return;

  const candidates: { id: string; entry: HTMLElement }[] = [];
  const seen = new Set<string>();
  for (const { item, entry } of citedRows) {
    if (seen.has(item.evidence_id)) return;
    seen.add(item.evidence_id);
    const target = provenance.citation_targets[item.evidence_id];
    const id = item.entity_id ?? (Array.isArray(item.entity_ids) && item.entity_ids.length === 1 ? item.entity_ids[0] : null);
    if (typeof id !== "string" || !id.trim() || id !== id.trim() || !target ||
        target.dataset_id !== datasetId || target.build_id !== answer.build_id ||
        (item.build_id != null && item.build_id !== answer.build_id) ||
        target.entity_id !== id || target.chunk_id !== item.chunk_id ||
        (target.chunk_id !== null && typeof target.chunk_id !== "string")) continue;
    candidates.push({ id, entry });
  }
  if (!candidates.length) return;

  // The detail projection can be built separately from the answer index.
  const detailBuild = typeof diagnostics.detail?.build_id === "string" ? diagnostics.detail.build_id : answer.build_id;
  const hydrate = (): void => {
    if (!disclosure.open || signal.aborted || api.datasetId !== datasetId) return;
    disclosure.removeEventListener("toggle", hydrate);
    void api.entrySummaries(candidates.map(candidate => candidate.id), signal, detailBuild).then(summaries => {
      if (signal.aborted || api.datasetId !== datasetId) return;
      for (const { id, entry } of candidates) {
        const summary = summaries.get(id);
        if (!summary) continue;
        const link = document.createElement("a");
        link.href = datasetHref(datasetId, entryHash(id));
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        const label = localizedName(summary.name_zh, summary.name_en, "", "");
        link.textContent = [t("打开词条", "Open entry"), label].filter(Boolean).join(" · ") + " ↗";
        link.title = t("在新标签页打开，保留当前对话", "Open in a new tab to keep this conversation");
        entry.append(link);
      }
    }, () => {
      if (!signal.aborted) disclosure.addEventListener("toggle", hydrate);
    });
  };
  disclosure.addEventListener("toggle", hydrate);
}
