import { element } from "../dom";
import { t } from "../i18n";
import "./collection-progress.css";

const storagePrefix = "elden-rag:collection-progress:v1:";
const progressKey = (build: string, slug: string, id: string) =>
  storagePrefix + JSON.stringify(["eldenring", build, slug, id]);

// Stored slugs are only candidates. The local directory supplies all titles and article IDs.
export function checkedCollectionSlugs(build: string) {
  const prefix = storagePrefix + JSON.stringify(["eldenring", build]).slice(0, -1) + ",";
  const slugs = new Set<string>();
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(prefix)) continue;
      let parts: unknown;
      try { parts = JSON.parse(key.slice(storagePrefix.length)); } catch { continue; }
      if (!Array.isArray(parts) || parts.length !== 4) continue;
      const [, , slug, id] = parts;
      if (typeof slug !== "string" || slug.length > 72 || !/^[a-z]+(?:-[a-z0-9]+)*$/.test(slug)
          || typeof id !== "string" || id.length > 192 || !/^er:[a-z0-9_]+:[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(id)) continue;
      if (key === progressKey(build, slug, id) && localStorage.getItem(key) === "1") slugs.add(slug);
    }
    return slugs;
  } catch { return; }
}

export function readCollectionChecks(build: string, slug: string, ids: Iterable<string>) {
  if (!build.trim() || !slug.trim()) return;
  const marked = new Set<string>();
  try {
    for (const id of ids) {
      if (localStorage.getItem(progressKey(build, slug, id)) === "1") marked.add(id);
    }
    return marked;
  } catch { return; }
}

function checkbox() {
  const input = element("input");
  input.type = "checkbox";
  input.autocomplete = "off";
  return input;
}

export function collectionProgress(
  host: HTMLElement, slug: string, build: string, rows: Map<string, HTMLElement>,
  signal: AbortSignal, onChange: () => void, uncheckedOnly?: boolean,
) {
  if (signal.aborted || !rows.size) return;
  const saved = readCollectionChecks(build, slug, rows.keys());
  let persistent = saved !== undefined;
  const marked = saved ?? new Set<string>();
  const only = checkbox();
  const includes = (id: string) => !only.checked || !marked.has(id);
  const reset = () => { only.checked = false; };

  const panel = element("details", "collection-progress");
  const summary = element("summary", "", t("清单进度", "Checklist"));
  const count = element("span", "collection-progress__count");
  count.role = "status";
  const progress = element("progress");
  progress.max = rows.size;
  progress.ariaHidden = "true";
  summary.append(count, progress);
  const tools = element("div", "collection-progress__tools");
  const filter = element("label", "collection-progress__filter");
  filter.append(only, t("只看未勾", "Unchecked only"));
  const note = element("span", "topic-note");
  note.role = "status";
  tools.append(filter, note);
  panel.append(summary, tools);
  host.append(panel);

  function describe() {
    const complete = marked.size === rows.size;
    progress.value = marked.size;
    count.textContent = (complete ? t("已全部勾选 ", "All checked ") : t("已勾 ", "Checked "))
      + marked.size + " / " + rows.size;
    const message = persistent
      ? t("进度仅存本机，与收藏分开。", "Saved on this device, separately from favorites.")
      : t("无法保存，勾选仅本页有效。", "Storage unavailable. Checks last only on this page.");
    if (note.textContent !== message) note.textContent = message;
  }

  const controls: { row: HTMLElement; label: HTMLLabelElement; input: HTMLInputElement }[] = [];
  function prepare() {
    for (const [id, row] of rows) {
      const label = element("label", "collection-progress__check");
      const input = checkbox();
      const name = row.querySelector<HTMLElement>(".topic-icon")?.dataset.label
        || row.querySelector(".topic-article")?.textContent || id;
      input.ariaLabel = t("勾选", "Check ") + name;
      input.checked = marked.has(id);
      label.append(input);
      const index = controls.length;
      controls.push({ row, label, input });
      input.addEventListener("change", () => {
        const moveFocus = only.checked && input.checked && document.activeElement === input;
        if (input.checked) marked.add(id);
        else marked.delete(id);
        if (persistent) {
          try {
            const key = progressKey(build, slug, id);
            if (input.checked) localStorage.setItem(key, "1");
            else localStorage.removeItem(key);
          } catch {
            persistent = false;
          }
        }
        describe();
        onChange();
        if (moveFocus && !signal.aborted) {
          const nearby = [...controls.slice(index + 1), ...controls.slice(0, index).reverse()];
          const next = nearby.find(control => !control.row.closest("[hidden]"));
          (next?.input ?? only).focus();
        }
      }, { signal });
    }
  }

  only.addEventListener("change", () => onChange(), { signal });
  function showChecks() {
    if (panel.open && !controls.length) prepare();
    for (const { row, label } of controls) {
      if (!panel.open) label.remove();
      else if (!label.parentNode) row.prepend(label);
    }
    if (!panel.open && only.checked) {
      reset();
      onChange();
    }
  }
  panel.addEventListener("toggle", showChecks, { signal });
  if (typeof uncheckedOnly === "boolean") {
    panel.open = true;
    only.checked = uncheckedOnly;
    // Settle row widths before the reader restores the saved link's position.
    showChecks();
  }
  signal.addEventListener("abort", () => {
    for (const { label } of controls) label.remove();
    panel.remove();
  }, { once: true });
  describe();
  return { includes, reset, uncheckedOnly: () => panel.open ? only.checked : undefined };
}
