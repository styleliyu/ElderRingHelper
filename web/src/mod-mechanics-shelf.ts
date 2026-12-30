import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse, ModItemFact } from "./api/types";
import { originQuery } from "./atlas-navigation";
import { datasetIds, datasetShortName, datasetVersion } from "./dataset-selection";
import { element as el, textLink } from "./dom";
import { readingPairTitle, readingSide } from "./entry-detail/reading-pairs";
import { displayEntryNames, getLocale, t } from "./i18n";
import { eligibleMechanicBook, mechanicLibrary, mechanicPair, type MechanicLibrary } from "./mod-mechanic-pair";
import { guideCondition, mechanicNoteQuery, modMechanicNote } from "./mod-mechanics";
import type { MechanicTitle } from "./mod-mechanics-directory";
import { modReadingPicker, type ModReadingOption } from "./mod-reading-picker";
import { playerName } from "./search/player-display";
import "./mod-mechanics.css";

// Each question needs a visible title and a condition from that very article.
const questions = [
  { title: "怎样防御和反击？", find: /格挡|防御|弹刀|弹反|枪反|防反/, fact: /时机|防御|反击窗口|适用攻击|适用对象|点按|按住/ },
  { title: "施法有哪些条件？", find: /施法|法术|触媒|法杖|祷告/, fact: /施法|触媒|记忆空格|适用范围|触发|消耗/ },
  { title: "武器招式怎么操作？", find: /握法|双持|变形武器|重击|连段|招式.*操作|战技.*输入|攻击取消/, fact: /操作|握法|切换|形态|时机|按键|按住|输入|重击/ },
  { title: "闪避怎样衔接？", find: /闪避|滑步|滑铲|翻滚|侧步/, fact: /衔接|负重|时机|输入|触发|适用状态/ },
  { title: "武器强化有哪些规则？", find: /武器.*强化|强化.*武器|装备强化|锻造石|强化材料/, fact: /强化|满级|材料|解锁|要求|铃珠/ },
  { title: "异常状态怎样生效？", find: /异常状态|死亡异常|冻伤|中毒|出血|发狂/, fact: /累积|触发|出血|冻伤|中毒|抗性/ },
  { title: "怎样再次挑战首领？", find: /再战|连战|复活.*(?:首领|Boss)|(?:首领|Boss).*复活/i, fact: /复活|再战|挑战|前提|解锁/ },
  { title: "开局职业有哪些差异？", find: /初始职业|开局职业|职业之路|初始装备|开局装备/, fact: /初始等级|起始能力值|出身|开局|适用范围/ },
] as const;

type Question = typeof questions[number];
type Reading = { href: string; name: string; label: string; condition: string; option?: ModReadingOption };

function questionMatches(library: MechanicLibrary) {
  const matches = new Map<Question, MechanicTitle[]>();
  for (const row of library.index.rows) {
    const question = questions.find(item => item.find.test(row.name));
    if (!question) continue;
    const items = matches.get(question) ?? [];
    items.push(row);
    matches.set(question, items);
  }
  return matches;
}

function article(book: DatasetChoice, question: Question, detail: EntryDetailResponse, version?: ModItemFact) {
  const title = playerName(detail.entry.name_zh);
  if (!eligibleMechanicBook(book) || !question.find.test(title)) return;
  const note = modMechanicNote(detail, book, version);
  if (!note) return;
  const facts = detail.mod_item?.facts ?? [];
  const condition = book.id.endsWith("-guide") ? guideCondition(facts, question.fact)
    || guideCondition(facts, /^(适用范围|适用对象|使用条件|触发条件|前置条件)$/) : note.condition;
  const name = playerName(displayEntryNames(detail.entry.name_zh, detail.entry.name_en).primary);
  if (!condition || !name) return;
  const owner = datasetShortName(book);
  const edition = note.guideVersion || datasetVersion(book);
  const label = edition.startsWith(owner + " ") ? edition : [owner, edition].filter(Boolean).join(" · ");
  // A title can locate an article. Its own visible explanation or condition must also address the question.
  const supported = [note.summary, condition].some(text => question.find.test(text.replaceAll(title, " ")));
  const side = supported && detail.links && readingPairTitle(detail) ? readingSide(book, detail, new URLSearchParams()) : undefined;
  const option = side && !side.query ? { book, side, name } : undefined;
  return { name, label, condition: book.id.endsWith("-guide") ? condition : note.summary, option };
}

async function readings(
  library: MechanicLibrary, matches: Map<Question, MechanicTitle[]>, shared: Question[], signal: AbortSignal,
) {
  const { api, book, index } = library;
  const result = new Map<Question, Reading>();
  for (const question of shared) {
    for (const item of (matches.get(question) ?? []).slice(0, 3)) {
      if (!library.current()) return result;
      const detail = await api.entryDetail<EntryDetailResponse>(item.id, mechanicNoteQuery(book.id), signal).catch(() => undefined);
      if (!library.current() || detail?.status !== "found" || detail.build_id !== index.build
        || detail.entry?.entity_id !== item.id || detail.entry.subcategory !== item.subcategory
        || playerName(detail.entry.name_zh) !== item.name) continue;
      const row = article(book, question, detail, item.source);
      if (row) {
        result.set(question, { ...row, href: item.href });
        break;
      }
    }
  }
  return result;
}

export async function loadModMechanicsShelf(
  host: HTMLElement, api: ApiClient, books: readonly DatasetChoice[], ids: readonly string[], signal: AbortSignal,
): Promise<void> {
  host.hidden = true;
  host.replaceChildren();
  const selection = datasetIds(ids);
  const owner = api.datasetId;
  const locale = getLocale();
  const current = () => !signal.aborted && owner === api.datasetId && locale === getLocale()
    && datasetIds(ids).join(",") === selection.join(",");
  const selected = selection.flatMap(id => {
    const matching = books.filter(book => book.id === id);
    return matching.length === 1 && matching[0] && eligibleMechanicBook(matching[0]) ? [matching[0]] : [];
  });
  if (!current() || selected.length < 2) return;
  const available = await Promise.all(selected.map(book =>
    mechanicLibrary(api, book, selection, () => current() && books.includes(book), signal).catch(() => undefined)));
  const libraries = available.filter((item): item is MechanicLibrary => !!item?.current());
  if (!current() || libraries.length < 2) return;
  const matches = libraries.map(questionMatches);
  const shared = questions.filter(question => matches.filter(group => group.has(question)).length >= 2);
  const records = await Promise.all(libraries.map((library, i) =>
    readings(library, matches[i]!, shared, signal).catch(() => undefined)));
  if (!current()) return;

  let choosing = false;
  const presetsAvailable = () => !choosing && current() && libraries.every(library => library.current());
  const groups = shared.flatMap(question => {
    const options: ModReadingOption[] = [];
    const rows = records.flatMap((result, index) => {
      const row = result?.get(question);
      if (!row || !libraries[index]?.current()) return [];
      const link = textLink(row.href, "", "mod-mechanics-shelf__entry");
      link.append(el("small", "muted", row.label), el("h3", undefined, row.name), el("p", undefined, row.condition));
      const li = el("li");
      li.append(link);
      if (row.option) options.push(row.option);
      return [li];
    });
    if (rows.length < 2) return [];
    const picker = modReadingPicker(api, selection, options, presetsAvailable,
      (book, detail) => !!article(book, question, detail)?.option);
    return [{ question, rows, picker }];
  });
  const first = groups[0];
  const line = el("div", "wiki-home__line");
  line.append(el("h2", undefined, t("跨库机制并读", "Mod mechanics")));
  const list = el("ul");
  list.setAttribute("aria-live", "polite");
  let picker: HTMLElement | undefined;
  let control: HTMLElement | undefined;
  const manual = mechanicPair(api, selection, libraries, current, signal, open => {
    choosing = open;
    const hidden = !presetsAvailable();
    if (control) control.hidden = hidden;
    list.hidden = hidden;
    if (picker) picker.hidden = hidden;
  });
  if (!first && !manual) return;

  host.classList.add("mod-mechanics-shelf");
  host.append(line);
  if (first) host.append(list);
  const show = (group: typeof groups[number]) => {
    if (!presetsAvailable()) return;
    list.replaceChildren(...group.rows);
    picker?.remove();
    picker = group.picker;
    if (picker) host.insertBefore(picker, manual?.panel.parentNode === host ? manual.panel : null);
  };
  if (first && groups.length > 1) {
    const select = el("select");
    select.setAttribute("aria-label", "选择玩法问题");
    const saved = history.state?.homeView?.key;
    for (const { question, rows, picker } of groups) {
      const selected = !!picker?.querySelector("[data-home-pair-key]") || rows.some(row => {
        const link = row.querySelector("a");
        return link && originQuery(link.search) + link.hash === saved;
      });
      select.append(new Option(question.title, question.title, false, selected));
    }
    const choose = () => show(groups[select.selectedIndex] ?? first);
    select.addEventListener("change", choose, { signal });
    control = select;
    line.append(select);
    choose();
  } else if (first) {
    control = el("span", "muted", first.question.title);
    line.append(control);
    show(first);
  }
  if (manual) {
    host.append(manual.panel);
    await manual.restore();
  }
  host.hidden = false;
}
