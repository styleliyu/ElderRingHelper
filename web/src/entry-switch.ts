import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import { datasetRelease, datasetShortName, datasetVersion, isGuideDataset, isNameOnlyCatalog } from "./dataset-selection";
import { matchesQuery } from "./dataset-comparison/identity";
import { citedBaseEntry } from "./entry-detail/diff-view";
import { fetchDetail } from "./entry-detail/reading-pairs";
import { verifiedReplacements } from "./entry-detail/replacements";
import type { MountNameLookup } from "./entry-detail/name-lookup";
import { displayEntryNames, t } from "./i18n";
import { button, element, statusElement } from "./dom";
import "./entry-switch.css";

interface Candidate {
  dataset: DatasetChoice;
  entityId: string;
  name: string;
  kind: "match" | "replaces" | "replaced_by" | "citation";
  version?: string;
  label?: string;
  names?: [string, string];
}

interface SwitchOptions {
  api: ApiClient;
  detail?: EntryDetailResponse;
  lookup?: MountNameLookup;
  config?: string;
  reload?: () => void;
  choices: DatasetChoice[];
  ids: string[];
  host: HTMLElement;
  commit: (target: DatasetChoice, detail?: EntryDetailResponse) => void;
}

function readable(choice?: DatasetChoice) {
  return !!choice?.available && choice.capabilities?.detail === true && choice.capabilities.catalog !== false
    && !isNameOnlyCatalog(choice) && !!datasetRelease(choice)
    && (!choice.release || choice.release.dataset === choice.id && choice.release.game === "eldenring");
}

async function readDestination(
  api: ApiClient, source: DatasetChoice, detail: EntryDetailResponse, item: Candidate, signal: AbortSignal,
) {
  const client = api.forDataset(item.dataset.id);
  if (api.datasetId !== source.id || client.datasetId !== item.dataset.id) throw new Error("Unexpected library");
  const [{ datasets }, origin, target] = await Promise.all([
    api.datasets(signal), api.diagnostics(signal), client.diagnostics(signal),
  ]);
  for (const previous of [source, item.dataset]) {
    const records = datasets.filter(choice => choice.id === previous.id);
    const book = records[0];
    if (records.length !== 1 || !book || !readable(book) || datasetRelease(book) !== datasetRelease(previous)
        || book.version !== previous.version || book.scope !== previous.scope
        || item.kind === "match" && !book.capabilities?.dataset_comparison) throw new Error("Library changed");
  }
  const build = target.detail?.build_id;
  if (signal.aborted || api.datasetId !== source.id || origin.status !== "ready" || target.status !== "ready"
      || !detail.build_id || origin.detail?.build_id !== detail.build_id || typeof build !== "string" || !build) {
    throw new Error("Edition changed");
  }
  return fetchDetail(client, item.dataset.id, item.entityId, signal, build);
}

async function resolveCandidates(
  api: ApiClient, detail: EntryDetailResponse, choices: DatasetChoice[], targets: DatasetChoice[], signal: AbortSignal,
) {
  const owner = api.datasetId;
  const active = new Map(choices.filter(choice => readable(choice) && choice.capabilities?.dataset_comparison)
    .map(choice => [choice.id, choice]));
  const candidates = new Map<string, Candidate>();
  const removed = new Set<string>();
  const byId = new Map(targets.map(choice => [choice.id, choice]));
  const source = choices.find(choice => choice.id === owner);
  let incomplete = false;
  for (const { item, version } of verifiedReplacements(detail, owner, [...byId.keys()])) {
    const dataset = byId.get(item.dataset);
    const guide = owner === "eldenring" ? dataset : source;
    if (!dataset || !readable(source) || !readable(dataset) || !guide || !isGuideDataset(guide)) continue;
    if ((guide.release?.release ?? guide.version) !== item.version || guide.version && guide.version !== item.version) {
      incomplete = true;
      continue;
    }
    candidates.set(item.dataset + "/" + item.entity_id, {
      kind: item.direction, dataset, entityId: item.entity_id, name: t(item.name, item.name_en), version: item.version,
      label: version, names: [item.name, item.name_en],
    });
  }
  const base = byId.get("eldenring");
  if (owner !== "eldenring" && !isGuideDataset(source) && readable(source) && base && readable(base)
      && !(active.has(owner) && active.has(base.id))) {
    const diffs = detail.sections.filter(section => section.kind === "dataset_diff");
    const section = diffs.length === 1 ? diffs[0] : undefined;
    const id = citedBaseEntry(section, owner);
    const { paired_name_zh: zh, paired_name_en: en } = section?.data ?? {};
    if (id && typeof zh === "string" && zh.trim() && typeof en === "string" && en.trim()) {
      candidates.set(base.id + "/" + id, {
        kind: "citation", dataset: base, entityId: id, name: displayEntryNames(zh, en).primary,
        names: [zh, en], label: datasetVersion(base),
      });
    }
  }
  if (active.has(owner) && targets.some(choice => active.has(choice.id)
      && (owner === "eldenring" || choice.id === "eldenring"))) {
    const id = detail.entry.entity_id;
    const response = await api.datasetComparisons(id, signal).catch(() => undefined);
    if (!response || !matchesQuery(response, owner, id, active)) {
      return { items: [...candidates.values()], removed, incomplete: true };
    }
    for (const pair of response.items) {
      const other = owner === "eldenring" ? pair.target : pair.original;
      const dataset = byId.get(other.dataset_id);
      if (!dataset) continue;
      if (pair.status === "removed") {
        removed.add(dataset.id);
        continue;
      }
      if (!other.entity_id) continue;
      const key = dataset.id + "/" + other.entity_id;
      if (candidates.has(key)) throw new Error("Conflicting comparison");
      candidates.set(key, {
        kind: "match", dataset, entityId: other.entity_id,
        name: displayEntryNames(other.name, other.name_en).primary, label: datasetVersion(dataset),
      });
    }
  }
  const items = [...candidates.values()];
  if (items.some(item => removed.has(item.dataset.id))) throw new Error("Conflicting comparison");
  return { items, removed, incomplete };
}

function missingMatch(targets: DatasetChoice[], removed: Set<string>) {
  if (removed.size === targets.length) return t("此版本已移除该条目，已保留原文。", "Removed in this version. Your entry is still open.");
  if (removed.size) {
    const names = targets.filter(item => removed.has(item.id)).map(datasetShortName).join("、");
    return t(`${names}已移除该条目，其他库暂无可靠对应。`, `Removed in ${names}. No verified match elsewhere.`);
  }
  if (targets.every(isNameOnlyCatalog)) return t("所选库只提供名称，已保留原文。", "Names only. Your entry is still open.");
  if (targets.every(isGuideDataset)) return t("图鉴暂无已核实的替换记录，已保留原文。", "No verified replacement. Your entry is still open.");
  return t("暂无可靠的对应词条，已保留当前阅读位置。", "No verified match. Your reading position is unchanged.");
}

export function beginEntrySwitch({ api, detail, lookup, config, reload, choices, ids, host, commit }: SwitchOptions): () => void {
  const targets = ids.map(id => choices.find(choice => choice.available && choice.id === id))
    .filter(choice => choice !== undefined);
  if (!targets.length) return () => {};
  const first = targets[0]!;
  const trigger = host.querySelector<HTMLButtonElement>(".dataset-picker__trigger");
  const controller = new AbortController();
  const { signal } = controller;
  const panel = element("aside", "entry-switch");
  panel.setAttribute("aria-label", t("切换资料库", "Switch library"));
  const heading = element("strong");
  const status = statusElement("div", "entry-switch__status");
  const actions = element("div", "entry-switch__actions");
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
  const readingOption = (replacement?: Candidate) => {
    if (!lookup || !targets.some(target => target.capabilities?.detail !== false && !isNameOnlyCatalog(target))) return;
    const slot = element("div", "entry-switch__reading");
    try {
      const read = lookup(slot, choices, [owner, ...targets.map(item => item.id)], signal,
        replacement && { dataset: replacement.dataset.id, id: replacement.entityId });
      if (!read) return;
      read.textContent = replacement ? t(`并读「${replacement.name}」`, `Read with ${replacement.name}`)
        : t("留在原文并排查阅", "Read side by side");
      return slot;
    } catch { return; }
  };
  const show = (text: string, options: HTMLButtonElement[] = [], reading?: HTMLElement) => {
    status.textContent = text;
    actions.replaceChildren(...options, ...(reading ? [reading] : []), browse);
    if (document.activeElement === trigger || document.activeElement === document.body) {
      (options[0] ?? browse).focus({ preventScroll: true });
    }
  };
  const fail = (retry: () => void) => {
    if (!current()) return;
    show(t("暂时无法核对目标词条，仍在阅读原文。", "Could not check the destination. Your entry is still open."),
      [button(t("重试", "Retry"), retry)]);
  };
  const open = async (item: Candidate): Promise<void> => {
    if (!current()) return;
    actions.replaceChildren();
    status.textContent = t(`正在打开「${item.name}」…`, `Opening ${item.name}…`);
    try {
      const source = choices.find(choice => choice.id === owner);
      if (!source || !detail) throw new Error("Missing article");
      const next = await readDestination(api, source, detail, item, signal);
      if (!current()) return;
      if (next.entry.availability !== "available") throw new Error("Unexpected destination");
      // The destination may now be on a different edition or a restricted projection.
      if (item.names && (next.entry.name_zh !== item.names[0] || next.entry.name_en !== item.names[1])) {
        throw new Error("Destination changed");
      }
      if (item.version && !verifiedReplacements(next, item.dataset.id, [owner]).some(({ item: back }) =>
        back.dataset === owner && back.entity_id === detail.entry.entity_id && back.version === item.version
        && back.name === detail.entry.name_zh && back.name_en === detail.entry.name_en
      )) throw new Error("Replacement changed");
      commit(item.dataset, next);
    } catch { fail(() => void open(item)); }
  };
  const check = async (): Promise<void> => {
    if (signal.aborted) return;
    actions.replaceChildren();
    status.textContent = t("正在核对对应词条…", "Checking for a matching entry…");
    if (!detail) {
      show(t("当前词条还未载入，可先浏览所选资料库。", "This entry has not loaded. You can browse the selection."),
        reload ? [button(t("重新核对", "Check again"), reload)] : []);
      return;
    }
    try {
      const { items, removed, incomplete } = await resolveCandidates(api, detail, choices, targets, signal);
      if (!current()) return;
      if (incomplete && !items.length) return fail(() => void check());
      if (!incomplete && !config && targets.length === 1 && items.length === 1 && items[0]!.kind === "match") return open(items[0]!);
      // Prepare the whole row offscreen so Browse never moves under the pointer.
      const reading = readingOption(items.length === 1 && items[0]?.version ? items[0] : undefined);
      if (!items.length) {
        show(missingMatch(targets, removed), [], reading);
        return;
      }
      const buttons = items.map(item => {
        const kind = item.kind === "match" ? t("对应词条", "Match")
          : item.kind === "citation" ? t("查看原版引用", "View cited entry")
          : item.kind === "replaced_by" ? t("替换为", "Replaced by") : t("原版物品", "Original item");
        const label = (targets.length === 1 ? "" : datasetShortName(item.dataset) + " · ") + kind + " · " + item.name;
        const choice = button(label, () => void open(item), "button button--primary entry-switch__candidate");
        if (item.label && items.length > 1) choice.append(element("small", "muted", item.label));
        return choice;
      });
      const message = items.some(item => item.kind === "citation")
        ? t("本篇引用了以下原版词条，尚未确认同物。", "This entry cites the base game. Identity is unconfirmed.")
        : items.some(item => item.version)
        ? config ? t("两版存在替换关系，原配置不会带入。", "This is a replacement. Your setup stays with the original.")
          : t("两版存在替换关系。", "These versions have a verified replacement.")
        : config ? t("原配置未核实可用，将打开目标库的默认档。", "Open the default configuration in this library.")
        : t("请选择要阅读的版本。", "Choose an entry to read.");
      if (incomplete) buttons.push(button(t("重试", "Retry"), () => void check()));
      const note = incomplete ? t(" 部分资料库暂时无法核对。", " Some libraries could not be checked.")
        : removed.size ? t(` ${targets.filter(book => removed.has(book.id)).map(datasetShortName).join("、")}已移除该条目。`,
          " Removed in some libraries.") : "";
      show(message + note, buttons, reading);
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
