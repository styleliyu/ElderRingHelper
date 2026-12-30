import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { datasetRelease, isNameOnlyCatalog } from "../dataset-selection";
import { button, element, textLink, statusElement } from "../dom";
import { t } from "../i18n";
import { mechanicTopic } from "../mod-mechanic-topics";
import { mechanicDirectory, mechanicEdition, mechanicNoteQuery, modMechanicNote, ownsModMechanic } from "../mod-mechanics";
import { entryHash } from "../router";
import "./mod-rules.css";

interface Options {
  api: ApiClient;
  book: DatasetChoice;
  detail: EntryDetailResponse;
  content: HTMLElement;
  signal: AbortSignal;
}

// A shared topic orders reading suggestions only. The target supplies its own conditions.
const topics = [
  /质变|砥石|词缀/,
  /弹反|弹刀|格挡|防御|反击|枪反|处决/,
  /形态|握法|变形|双持|切换/,
  /按键|输入|连击|连段|重击|取消/,
  /闪避|滑步|滑铲|翻滚/,
  /首领|头目|Boss|再战|连战|复活/i,
  /附魔/,
  /法术|施法|触媒|回蓝/,
  /召唤|骨灰|灵体/,
  /异常状态|冻伤|中毒|出血|发狂/,
  /职业|出身|初始|开局/,
  /强化|锻造|补正/,
  /商店|商人|交易|购买/,
  /制作|精炼/,
  /主线|支线|进度|路线|传送|赐福|搜集/,
  /难度|周目/,
  /联机|在线/,
];

function priority(owner: string, left: string, right: string) {
  const topic = topics.find(pattern => pattern.test(left) && pattern.test(right));
  if (!topic) return;
  const a = mechanicTopic(owner, left)?.labels, b = mechanicTopic(owner, right)?.labels;
  if (a && b && !a.some(label => b.includes(label))) return;
  return Number(!right.includes(left.match(topic)![0]));
}

function linkedHashes(content: HTMLElement, except?: HTMLElement) {
  const hashes = new Map<string, HTMLAnchorElement>();
  for (const link of content.querySelectorAll<HTMLAnchorElement>('a[href^="#/entry/"]')) {
    if (!except?.contains(link)) hashes.set(link.hash.split("?")[0]!, link);
  }
  return hashes;
}

export async function mountModRules(options: Options): Promise<void> {
  const { api, book, detail, content, signal } = options;
  const owner = book.id;
  const id = detail.entry.entity_id;
  const guide = owner.endsWith("-guide");
  let stale = false;
  const release = datasetRelease(book);
  const current = () => !stale && !signal.aborted && api.datasetId === owner && content.dataset.dataset === owner
    && book.available && book.id === owner && datasetRelease(book) === release && !isNameOnlyCatalog(book)
    && book.capabilities?.catalog !== false && book.capabilities?.detail !== false
    && (!book.release || (book.release.dataset === owner && book.release.game === "eldenring"));
  if (!current() || !release || !ownsModMechanic(owner, id) || !detail.build_id?.trim() || detail.status !== "found"
    || !modMechanicNote(detail, book)) return;
  const host = content.querySelector<HTMLElement>(guide
    ? '.detail-sections > .guide-profile[data-section-kind="overview"]'
    : '.detail-sections > [data-section-kind="mechanic"]');
  if (!host || host.querySelector(".mod-rules")) return;
  const saved = history.state?.reading;
  const { index, nextPage } = mechanicDirectory({ api, book, signal, current, stale: () => { stale = true; } }, [owner]);
  if (!await nextPage() || index.build !== detail.build_id || index.total < 2) return;
  if (index.loaded < index.total && !await nextPage()) return;
  const source = index.rows.find(item => item.id === id);
  if (!current() || !source || source.subcategory !== detail.entry.subcategory || source.name !== detail.entry.name_zh) return;

  const existing = new Set(linkedHashes(content).keys());
  const edition = mechanicEdition(detail);
  for (const link of detail.guide_links ?? []) existing.add(entryHash(link.entity_id));
  for (const peer of detail.catalog_navigation?.peers ?? []) existing.add(entryHash(peer.id));
  const choices = index.rows.flatMap(item => {
    const hash = entryHash(item.id);
    if (item.id === id || existing.has(hash)) return [];
    const preview = item.source?.label_zh === "适用版本" ? item.source.value_zh.trim() : item.edition;
    if (guide && preview !== edition) return [];
    const rank = priority(owner, source.name, item.name);
    return rank === undefined ? [] : [{ item, hash, rank }];
  }).sort((a, b) => a.rank - b.rank).slice(0, 3);
  if (!choices.length) return;
  if (!current() || !content.contains(host) || host.querySelector(".mod-rules")) return;
  const panel = element("details", "mod-rules");
  const list = element("ul");
  const summary = element("summary", undefined, t("本库延伸阅读", "Further reading"));
  const status = statusElement("div", "muted");
  panel.append(summary, list, status);
  const rows = new Map<string, HTMLElement | null>();
  let loading = false;
  const retry = button(t("读取失败，重试", "Load failed. Retry"), () => {
    summary.focus({ preventScroll: true });
    void load();
  });
  // Mention links may arrive after the article, including on a later page of incoming mentions.
  const refresh = () => {
    if (!current()) return;
    const linked = linkedHashes(content, panel);
    const available = choices.filter(({ hash }) => !linked.has(hash) && rows.get(hash) !== null);
    const focused = document.activeElement;
    const active = focused instanceof HTMLAnchorElement && list.contains(focused) ? focused : undefined;
    panel.hidden = !available.length;
    const links = available.flatMap(({ hash }) => rows.get(hash) ?? []).slice(0, 2);
    if (!loading && panel.open && links.length < 2 && available.some(({ hash }) => !rows.has(hash))) {
      if (!status.contains(retry)) status.replaceChildren(retry);
    } else if (!loading) retry.remove();
    if (links.length === list.children.length && links.every((row, i) => row === list.children[i])) return;
    list.replaceChildren(...links);
    if (active) (active.isConnected ? active : linked.get(active.hash) ?? summary).focus();
  };
  async function load() {
    if (loading || !current() || !panel.open || panel.hidden) return;
    const linked = linkedHashes(content, panel);
    const pending = choices.filter(({ hash }) => !linked.has(hash) && !rows.has(hash));
    if (!pending.length) return;
    loading = true;
    status.textContent = t("正在读取…", "Loading…");
    await Promise.all(pending.map(async ({ item, hash }) => {
      const other = await api.entryDetail<EntryDetailResponse>(item.id, mechanicNoteQuery(owner), signal)
        .catch(() => undefined);
      if (!current() || !other) return;
      rows.set(hash, null);
      if (other.status !== "found" || other.entry?.entity_id !== item.id || other.entry.name_zh !== item.name
        || other.entry.subcategory !== item.subcategory || other.build_id !== detail.build_id
        || other.data_version !== detail.data_version || other.profile !== detail.profile) return;
      if (guide && edition !== mechanicEdition(other)) return;
      const note = modMechanicNote(other, book, item.source);
      if (!note) return;
      const row = element("li");
      row.append(textLink(hash, item.title));
      const context = [note.condition, note.guideVersion].filter(Boolean);
      if (context.length) row.append(element("p", undefined, context.join(" · ")));
      rows.set(hash, row);
    }));
    if (!current() || !host?.contains(panel)) return;
    loading = false;
    status.replaceChildren();
    refresh();
  }
  panel.ontoggle = load;
  refresh();
  if (panel.hidden) return;
  host.insertBefore(panel, host.querySelector(":scope > .guide-sources"));
  if (saved?.owner === owner && saved.entity === id && saved.build === detail.build_id
    && choices.some(({ hash }) => hash === saved.focus)) panel.open = true;
  const observer = new MutationObserver(refresh);
  observer.observe(content, { childList: true, subtree: true });
  signal.addEventListener("abort", () => observer.disconnect(), { once: true });
}
