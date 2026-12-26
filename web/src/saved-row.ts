import type { EntrySummaryItem, ModItemPreview } from "./api/types";
import { isComparableType } from "./compare-fields";
import { entryThumbnail } from "./components/entry-image";
import { isEn, t } from "./i18n";
import type { SavedItem } from "./saved";
import { entryLabel, readableEntryText } from "./saved-label";
import { savedSource, type SavedCompare, type SavedDatasets, type SavedPageOptions } from "./saved-context";
import { savedTarget, savedTypeLabel } from "./saved-query";

export function element<K extends keyof HTMLElementTagNameMap>(
  tag: K, className: string, text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

type Summary = EntrySummaryItem & { mod_item?: ModItemPreview | null };

export function savedText(value: string): string {
  return value.normalize("NFKC").toLowerCase().trim();
}

export function savedRow(
  item: SavedItem, owner: string, selected: string[], fallbackCompare: SavedCompare | undefined, options: SavedPageOptions,
) {
  const { href, resume, sources, label: initialLabel, caption } = savedTarget(item, owner, selected, options.entryHref);
  const row = element("li", "saved-item");
  row.dataset.dataset = owner;
  row.dataset.kind = item.kind;
  if (item.kind === "entry") row.dataset.entityId = item.id;
  const info = element("div", "saved-item__info");
  const text = element("div", "saved-item__text");
  const link = element("a", "saved-item__link", initialLabel);
  link.href = href;
  const meta = element("div", "saved-item__meta");
  const source = element("span", "saved-item__source");
  meta.append(source);
  text.append(link, meta);
  if (caption) text.append(element("p", "saved-item__excerpt", caption));
  info.append(text);

  const actions = element("div", "record-actions");
  if (resume) {
    const jump = element("a", "button button--quiet saved-resume", t("回到保存页", "Resume"));
    jump.href = resume;
    jump.setAttribute("aria-label", t(`回到「${initialLabel}」的保存页`, `Resume “${initialLabel}”`));
    actions.append(jump);
  }
  const remove = element("button", "button button--quiet saved-remove", t("移除", "Remove"));
  remove.type = "button";
  actions.append(remove);
  row.append(info, actions);

  let entryType = item.entryType;
  let names = "";
  let searchable = "";
  const indexText = () => { searchable = savedText([item.label, names, source.title, text.textContent].join(" ")); };
  let compareControl: HTMLElement | undefined;
  let active = true;
  let comparable = false;

  function updateControls(): void {
    const label = link.textContent ?? item.label;
    const origin = selected.length > 1 ? ` · ${source.textContent}` : "";
    remove.setAttribute("aria-label", `${t("移除：", "Remove: ")}${label}${origin}`);
    compareControl?.remove();
    compareControl = undefined;
    if (item.kind !== "entry" || !active || !comparable || !isComparableType(entryType)) return;
    const compare = options.compareForDataset ? options.compareForDataset(owner) : fallbackCompare;
    if (!compare) return;
    compareControl = compare(item.id, label, entryType);
    actions.prepend(compareControl);
  }

  function updateType(): void {
    meta.querySelector(".saved-item__type")?.remove();
    if (entryType) meta.prepend(element("span", "detail-tag saved-item__type", savedTypeLabel(entryType)));
  }

  function unavailable(reason: string): void {
    if (!active) return;
    active = false;
    row.classList.add("saved-item--unavailable");
    link.removeAttribute("href");
    link.setAttribute("aria-disabled", "true");
    actions.querySelector(".saved-resume")?.remove();
    compareControl?.remove();
    meta.append(element("span", "saved-item__status", reason));
    indexText();
  }

  function setSources(choices?: SavedDatasets): void {
    const details = sources.map((id, index) => {
      const order = selected.indexOf(id);
      return savedSource(id, choices, order < 0 ? index + 1 : order + 1);
    });
    source.textContent = details.map(choice => choice.short).join(isEn() ? " · " : "、");
    source.title = details.map(choice => [choice.name, choice.version].filter(Boolean).join(" · ")).join("\n");
    comparable = details[0]?.comparable === true;
    if (details.every(choice => !choice.available)) {
      unavailable(t("资料库暂不可用", "Library unavailable"));
    } else if (details.some(choice => !choice.available)) {
      meta.append(element("span", "saved-item__status", t("部分库暂不可用", "Some libraries unavailable")));
    }
    updateControls();
    indexText();
  }

  function applySummary(summary: Summary): void {
    if (summary.entity_id !== item.id || !active) return;
    const label = entryLabel(item.id, summary.name_zh, summary.name_en, item.label);
    const mod = summary.mod_item;
    names = [summary.name_zh, summary.name_en, mod?.summary_zh, mod?.summary_en].filter(Boolean).join(" ");
    const type = summary.entity_type || entryType;
    if (label !== link.textContent || type !== entryType) {
      entryType = type;
      link.textContent = label;
      const previous = readableEntryText(item.label, item.id);
      if (previous && label !== previous) link.title = previous;
      else link.removeAttribute("title");
      updateType();
      updateControls();
    }
    const thumb = entryThumbnail(summary.image, label, "compact", owner);
    info.querySelector(".entry-thumbnail")?.remove();
    if (thumb) info.prepend(thumb);
    const excerpt = mod && t(mod.summary_zh, mod.summary_en)?.trim();
    text.querySelector(".saved-item__excerpt")?.remove();
    if (excerpt) text.append(element("p", "saved-item__excerpt", excerpt));
    indexText();
  }

  updateType();
  setSources();
  return {
    item, owner, row, remove, sources, applySummary, unavailable, setSources,
    get label() { return link.textContent || initialLabel; },
    get sourceLabel() { return source.textContent || ""; },
    get filterType() { return item.kind === "search" ? "search" : entryType || "other"; },
    matches(terms: readonly string[]) {
      const note = item.note ? savedText(item.note) : "";
      const notes = !!note && terms.every(term => note.includes(term));
      const any = notes || terms.every(term => searchable.includes(term) || note.includes(term));
      return { any, notes };
    },
  };
}

export type SavedRow = ReturnType<typeof savedRow>;
