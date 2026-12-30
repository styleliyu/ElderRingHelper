import { ApiClientError, temporaryFailure, type ApiClient } from "./api/client";
import type { DatasetChoice } from "./api/types";
import { button, element, statusElement } from "./dom";
import { entryTypeLabel } from "./entry-detail/entry-controls";
import { bounded, type ReadingPair } from "./entry-detail/reading-pairs";
import { t } from "./i18n";
import "./reading-picker.css";

interface Options<T> {
  api: ApiClient;
  source: "saved" | "multi";
  current: () => boolean;
  visible: () => T[];
  label: (article: T) => [string, string];
  relations?: { update: (items: T[]) => boolean; reset: () => void };
  book: (choices: DatasetChoice[], article: T) => DatasetChoice | undefined;
  verify: (api: ApiClient, book: DatasetChoice, article: T, signal: AbortSignal) => Promise<ReadingPair[0]>;
  read: (pair: ReadingPair, article: T, link: HTMLAnchorElement) => void;
}

export function readingPicker<T extends { owner: string; type: string }>(options: Options<T>) {
  const { api, source, relations } = options;
  const saved = source === "saved";
  const root = element("details", source + "-reading");
  root.hidden = true;
  const summary = element("summary", "", t("跨库并读", "Read across libraries"));
  if (!saved) summary.id = "multi-reading-toggle";
  const fields = element("div", source + "-reading__fields");
  const left = element("select"), right = element("select");
  left.ariaLabel = saved ? t("左侧收藏词条", "Left saved entry") : t("左侧词条", "Left entry");
  right.ariaLabel = saved ? t("右侧收藏词条", "Right saved entry") : t("右侧词条", "Right entry");
  const open = button(t("并读所选", "Read together"), undefined, "button button--secondary");
  open.disabled = true;
  const hint = t("从两个资料库各选一条。", "Pick an entry from each library.");
  const status = statusElement("small", "muted", hint);
  fields.append(left, right, open);
  root.append(summary, fields, status);

  const unavailable = new WeakSet<T>();
  let rows: T[] = [];
  let active: AbortController | undefined;
  let failed = false;
  const chosen = (field: HTMLSelectElement) => rows[field.selectedIndex - 1];
  function controls() {
    const a = chosen(left), b = chosen(right);
    for (const [field, other] of [[left, b], [right, a]] as const) {
      for (const option of field.options) {
        option.disabled = !!other && rows[option.index - 1]?.owner === other.owner;
      }
    }
    open.disabled = !!active || !a || !b || a.owner === b.owner;
  }
  function cancel() {
    active?.abort();
    active = undefined;
    failed = false;
    status.textContent = hint;
    controls();
  }
  function update() {
    const next = options.visible().filter(item => !unavailable.has(item));
    const onlyReplacement = relations?.update(next);
    fields.hidden = (!!onlyReplacement && !root.open) || new Set(next.map(item => item.owner)).size < 2;
    root.hidden = fields.hidden && !(failed && root.open);
    if (root.hidden) root.open = false;
    if (!root.open || fields.hidden) next.length = 0;
    if (next.length === rows.length && next.every((item, i) => item === rows[i])) return;
    const a = chosen(left), b = chosen(right);
    rows = next;
    const labels = rows.map(item => [...options.label(item), entryTypeLabel(item.type)].join(" · "));
    const seen = new Map<string, number>();
    for (const [i, label] of labels.entries()) {
      const prior = seen.get(label) ?? 0;
      if (prior) labels[i] = label + " (" + (prior + 1) + ")";
      seen.set(label, prior + 1);
    }
    for (const [field, previous] of [[left, a], [right, b]] as const) {
      field.replaceChildren(new Option(field.ariaLabel!, ""));
      rows.forEach((item, i) => field.append(new Option(labels[i]!, String(i + 1), false, item === previous)));
    }
    if (a !== chosen(left) || b !== chosen(right)) cancel();
    else controls();
  }
  function reset() {
    relations?.reset();
    root.open = false;
    root.hidden = true;
    rows = [];
    left.replaceChildren();
    right.replaceChildren();
    cancel();
  }
  async function check(book: DatasetChoice, article: T, signal: AbortSignal) {
    try { return await options.verify(api, book, article, signal); }
    catch (error) {
      if (!signal.aborted && (!(error instanceof ApiClientError) || error.kind === "invalid-response"
        || [401, 403, 404, 410].includes(error.status ?? 0))) unavailable.add(article);
      throw error;
    }
  }
  open.onclick = async () => {
    update();
    const a = chosen(left), b = chosen(right);
    if (!root.open || active || !a || !b || a.owner === b.owner) return;
    const focused = document.activeElement === open;
    const request = active = new AbortController();
    controls();
    status.textContent = t("正在核对两库词条…", "Checking both entries…");
    const current = () => {
      update();
      return active === request && root.open && chosen(left) === a && chosen(right) === b;
    };
    const verify = async (): Promise<ReadingPair> => {
      const { datasets } = await api.datasets(request.signal);
      if (request.signal.aborted || !current()) throw new Error("Selection changed");
      const first = options.book(datasets, a), second = options.book(datasets, b);
      if (!first || !second) throw new Error("Library changed");
      return Promise.all([check(first, a, request.signal), check(second, b, request.signal)]);
    };
    try {
      const pair = await bounded(request, verify());
      if (request.signal.aborted || !current()) return;
      const link = element("a");
      link.hidden = true;
      root.append(link);
      try { options.read(pair, a, link); }
      finally { link.remove(); }
    } catch (error) {
      if (active !== request || !root.open || !options.current()) return;
      if (request.signal.aborted || temporaryFailure(error)) {
        status.textContent = t("暂时无法核对，请重试。", "Could not check the entries. Try again.");
        return;
      }
      failed = true;
      left.selectedIndex = right.selectedIndex = 0;
      status.textContent = t("无法核对词条，请刷新后重选。", "Refresh and choose the entries again.");
      update();
    } finally {
      request.abort();
      if (active === request) {
        active = undefined;
        controls();
        if (focused && document.activeElement === document.body) {
          (fields.hidden ? summary : open.disabled ? left : open).focus({ preventScroll: true });
        }
      }
    }
  };
  left.onchange = right.onchange = cancel;
  root.ontoggle = () => {
    if (!root.open) cancel();
    update();
  };
  return { root, reset, update };
}
