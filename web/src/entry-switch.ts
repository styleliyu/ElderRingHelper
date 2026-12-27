import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import { datasetShortName, isGuideDataset } from "./dataset-selection";
import { matchesQuery } from "./dataset-comparison/identity";
import { verifiedReplacements } from "./entry-detail/replacements";
import { displayEntryNames, t } from "./i18n";
import "./entry-switch.css";

interface Candidate {
  dataset: DatasetChoice;
  entityId: string;
  name: string;
  kind: "match" | "replaces" | "replaced_by";
}

interface SwitchOptions {
  api: ApiClient;
  detail: EntryDetailResponse | undefined;
  query?: URLSearchParams;
  choices: DatasetChoice[];
  ids: string[];
  host: HTMLElement;
  commit: (target: DatasetChoice, detail?: EntryDetailResponse) => void;
}

async function resolveCandidates(
  api: ApiClient, detail: EntryDetailResponse, choices: DatasetChoice[], targets: DatasetChoice[], signal: AbortSignal,
) {
  const owner = api.datasetId;
  const active = new Map(choices.filter(choice => choice.available && choice.capabilities?.dataset_comparison)
    .map(choice => [choice.id, choice]));
  const candidates = new Map<string, Candidate>();
  const removed = new Set<string>();
  const byId = new Map(targets.map(choice => [choice.id, choice]));
  const source = choices.find(choice => choice.id === owner);
  for (const { item } of verifiedReplacements(detail, owner, [...byId.keys()])) {
    const dataset = byId.get(item.dataset);
    const guide = owner === "eldenring" ? dataset : source;
    if (!dataset || !guide || !isGuideDataset(guide) || (guide.release?.release ?? guide.version) !== item.version) continue;
    candidates.set(item.dataset + "/" + item.entity_id, {
      kind: item.direction, dataset, entityId: item.entity_id, name: t(item.name, item.name_en),
    });
  }
  if (active.has(owner) && targets.some(choice => active.has(choice.id)
      && (owner === "eldenring" || choice.id === "eldenring"))) {
    const id = detail.entry.entity_id;
    const response = await api.datasetComparisons(id, signal);
    if (!matchesQuery(response, owner, id, active)) throw new Error("Comparison edition changed");
    for (const pair of response.items) {
      const other = owner === "eldenring" ? pair.target : pair.original;
      const dataset = byId.get(other.dataset_id);
      if (!dataset) continue;
      if (pair.status === "removed") {
        removed.add(dataset.id);
        continue;
      }
      if (!other.entity_id) continue;
      candidates.set(dataset.id + "/" + other.entity_id, {
        kind: "match", dataset, entityId: other.entity_id,
        name: displayEntryNames(other.name, other.name_en).primary,
      });
    }
  }
  const items = [...candidates.values()];
  if (items.some(item => removed.has(item.dataset.id))) throw new Error("Conflicting comparison");
  return { items, removed };
}

export function beginEntrySwitch({ api, detail, query, choices, ids, host, commit }: SwitchOptions): () => void {
  const targets = ids.map(id => choices.find(choice => choice.available && choice.id === id))
    .filter(choice => choice !== undefined);
  if (!targets.length) return () => {};
  const first = targets[0]!;
  const trigger = host.querySelector<HTMLButtonElement>(".dataset-picker__trigger");
  const controller = new AbortController();
  const { signal } = controller;
  const panel = document.createElement("aside");
  panel.className = "entry-switch";
  panel.setAttribute("aria-label", t("切换资料库", "Switch library"));
  const heading = document.createElement("strong");
  const status = document.createElement("div");
  status.className = "entry-switch__status";
  status.setAttribute("role", "status");
  const actions = document.createElement("div");
  actions.className = "entry-switch__actions";
  const button = (label: string, run: () => void, className = "button button--quiet") => {
    const node = document.createElement("button");
    node.type = "button";
    node.className = className;
    node.textContent = label;
    node.onclick = run;
    return node;
  };
  const close = (focus = false) => {
    controller.abort();
    panel.remove();
    if (focus) trigger?.focus({ preventScroll: true });
  };
  const dismiss = button("×", () => close(true), "entry-switch__close");
  dismiss.setAttribute("aria-label", t("关闭切库提示", "Dismiss library notice"));
  panel.append(heading, dismiss, status, actions);
  host.append(panel);
  const title = targets.length === 1 ? datasetShortName(first)
    : t(`已选 ${targets.length} 个资料库`, `${targets.length} libraries selected`);
  heading.textContent = title;
  const browse = button(targets.length === 1 ? t(`浏览${title}`, `Browse ${title}`)
    : t("浏览所选资料库", "Browse selection"), () => commit(first), "button button--secondary");
  const owner = api.datasetId;
  const current = () => !signal.aborted && panel.isConnected && owner === api.datasetId;
  const readingOption = async () => {
    if (!detail || !targets.some(target => target.capabilities?.detail !== false)) return;
    const { addNameLookup } = await import("./entry-detail/name-lookup");
    if (!current()) return;
    const slot = document.createElement("div");
    slot.className = "entry-switch__reading";
    const read = addNameLookup(slot, detail.entry, api, choices, [owner, ...targets.map(item => item.id)], signal,
      () => ({ detail, query: new URLSearchParams(query) }));
    if (!read) return;
    read.textContent = t("留在原文并排查阅", "Read side by side");
    return slot;
  };
  const show = (text: string, options: HTMLButtonElement[] = [], reading?: HTMLElement) => {
    status.textContent = text;
    actions.replaceChildren(...options, ...(reading ? [reading] : []), browse);
    if (document.activeElement === trigger || document.activeElement === document.body) {
      (options[0] ?? browse).focus({ preventScroll: true });
    }
  };
  const fail = (retry: () => void) => {
    if (signal.aborted) return;
    show(t("暂时无法核对目标词条，仍在阅读原文。", "Could not check the destination. Your entry is still open."),
      [button(t("重试", "Retry"), retry)]);
  };
  const open = async (item: Candidate): Promise<void> => {
    if (signal.aborted) return;
    actions.replaceChildren();
    status.textContent = t(`正在打开「${item.name}」…`, `Opening ${item.name}…`);
    try {
      const client = api.forDataset(item.dataset.id);
      if (client.datasetId !== item.dataset.id) throw new Error("Unexpected library");
      const next = await client.entryDetail<EntryDetailResponse>(item.entityId, new URLSearchParams(), signal);
      if (signal.aborted) return;
      if (next.schema_version !== "entry-detail-v1" || next.status !== "found"
          || next.entry?.entity_id !== item.entityId || !Array.isArray(next.sections) || !next.links) {
        throw new Error("Unexpected destination");
      }
      commit(item.dataset, next);
    } catch { fail(() => void open(item)); }
  };
  const check = async (): Promise<void> => {
    if (signal.aborted) return;
    actions.replaceChildren();
    status.textContent = t("正在核对对应词条…", "Checking for a matching entry…");
    if (!detail) {
      show(t("当前词条还未载入，可先浏览所选资料库。", "This entry has not loaded. You can browse the selection."));
      return;
    }
    try {
      const { items, removed } = await resolveCandidates(api, detail, choices, targets, signal);
      if (!current()) return;
      if (targets.length === 1 && items.length === 1 && items[0]!.kind === "match") return open(items[0]!);
      // Prepare the whole row offscreen so Browse never moves under the pointer.
      const reading = await readingOption().catch(() => undefined);
      if (!current()) return;
      if (!items.length) {
        show(removed.size === targets.length
          ? t("此版本已移除该条目，已保留原文。", "Removed in this version. Your entry is still open.")
          : t("暂无可靠的对应词条，已保留当前阅读位置。", "No verified match. Your reading position is unchanged."), [], reading);
        return;
      }
      const buttons = items.map(item => {
        const kind = item.kind === "match" ? t("对应词条", "Match")
          : item.kind === "replaced_by" ? t("替换为", "Replaced by") : t("原版物品", "Original item");
        const label = (targets.length === 1 ? "" : datasetShortName(item.dataset) + " · ") + kind + " · " + item.name;
        return button(label, () => void open(item), "button button--primary entry-switch__candidate");
      });
      show(items.some(item => item.kind !== "match")
        ? t("存在替换关系，打开后将使用目标库的资料。", "A replacement uses the destination library’s own data.")
        : t("请选择要阅读的版本。", "Choose an entry to read."), buttons, reading);
    } catch { fail(() => void check()); }
  };
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !panel.querySelector("dialog[open]")) { event.preventDefault(); close(true); }
  }, { signal });
  document.addEventListener("pointerdown", event => {
    if (event.target instanceof Node && !panel.contains(event.target)) close();
  }, { signal, capture: true });
  trigger?.addEventListener("click", () => close(), { signal });
  void check();
  return () => close();
}
