import { button, element } from "../dom";
import { t } from "../i18n";
import type { SavedItem } from "../saved";
import { pickedEntry } from "./icon-saved";
import { onSearchInput } from "./interaction";
import type { VisualResponse } from "./visual";
import "./icon-query.css";

export const noIconQueryMatches = () => t(
  "没有同时匹配图片和文字的词条。试试清空文字。",
  "No entries match both the icon and text. Try clearing the text.",
);

export function createIconQuery(refresh: () => void) {
  const panel = element("div", "icon-query");
  const label = element("small");
  const input = element("input");
  input.type = "search";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.maxLength = 200;
  input.placeholder = t("名称、别名或描述", "Name, alias or description");
  const title = t("按名称或描述筛选", "Filter by name or description");
  input.setAttribute("aria-label", title);
  const apply = button(t("筛选", "Refine"), undefined, "button button--secondary");
  const clear = button(t("清空", "Clear"));
  const fold = element("details", "icon-refine");
  const summary = element("summary");
  const fields = element("div");
  summary.append(label);
  fields.append(input, apply, clear);
  fold.append(summary, fields);
  panel.append(fold);
  let value = "";
  function update(): void {
    label.textContent = value && (!fold.open || value !== input.value.trim())
      ? t(`当前文字条件 · ${value}`, `Text filter · ${value}`) : title;
    apply.disabled = input.value.trim() === value;
    clear.disabled = !input.value && !value;
  }
  function submit(): void {
    if (panel.hidden) return;
    const next = input.value.trim();
    if (next === value) return;
    value = next;
    update();
    refresh();
  }
  function restore(): void {
    input.value = "";
    submit();
    update();
    input.focus({ preventScroll: true });
  }
  onSearchInput(input, () => {
    if (!input.value) submit();
    update();
  });
  input.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === "Enter" || (event.key === "Escape" && (input.value || value))) {
      event.preventDefault();
      event.stopPropagation();
      if (event.key === "Enter") submit();
      else restore();
    }
  };
  fold.ontoggle = update;
  apply.onclick = () => { summary.focus(); submit(); };
  clear.onclick = restore;
  function reset(query?: string): void {
    panel.hidden = query === undefined;
    value = input.value = query ?? "";
    fold.open = !!query;
    update();
  }
  reset();
  return { panel, reset, get value() { return value; } };
}

export type CropHit = { data: VisualResponse; original?: VisualResponse; shared: boolean; batchEdition?: string };
export type CropPick = { owner: string; href: string; name: string; build: string; item?: SavedItem };
type CropResult = {
  query: string;
  hits: Map<string, CropHit>;
  pick?: CropPick;
  recheck?: CropPick;
};

function forgetLibrary(result: CropResult, owner: string) {
  result.hits.delete(owner);
  if (result.pick?.owner === owner) result.pick = undefined;
  if (result.recheck?.owner === owner) result.recheck = undefined;
}

// One dialog and one decoded image. Keep responses, never pixels or detached result controls.
export class CropReview {
  readonly records = new Map<string, CropResult>();
  private readonly batchEditions = new WeakMap<VisualResponse, string>();
  key = "";
  total = 1;
  refresh = () => {};
  keep: (owner: string) => boolean = () => true;

  constructor(readonly resume: (result: CropResult, pixels: () => string) => void) {}

  restart(query: string) {
    const prior = this.records.get(this.key);
    if (!prior) return;
    // A filtered-out choice cannot be saved or compared until its exact entry returns.
    this.records.set(this.key, { query, hits: new Map(), recheck: prior.pick ?? prior.recheck });
    this.refresh();
  }

  forget(key: string, dialog: HTMLDialogElement) {
    if (key !== this.key) {
      this.records.delete(key);
      return;
    }
    const result = this.records.get(key);
    if (!result) return;
    result.pick = result.recheck = undefined;
    for (const control of dialog.querySelectorAll<HTMLButtonElement>('.icon-crop-pick[aria-pressed="true"]')) {
      mark(control, false);
    }
  }

  clear(owner?: string) {
    if (!owner) this.records.clear();
    else for (const result of this.records.values()) forgetLibrary(result, owner);
    this.refresh();
  }

  cacheBatch(key: string, data: VisualResponse, edition: string) {
    const owner = data.dataset_id;
    let result = this.records.get(key);
    if (result?.query || result?.hits.has(owner)) return false;
    for (const record of this.records.values()) {
      const hit = record.hits.get(owner);
      if (hit && hit.data.build_id !== data.build_id) return false;
    }
    if (!result) {
      result = { query: "", hits: new Map() };
      this.records.set(key, result);
    }
    this.batchEditions.set(data, edition);
    result.hits.set(owner, {
      data, original: data, shared: data.cards.some(card => card.entries.length > 1), batchEdition: edition,
    });
    this.refresh();
    return true;
  }

  discardBatch(owner?: string) {
    for (const result of this.records.values()) {
      for (const [id, hit] of result.hits) {
        if (!hit.batchEdition || (owner && id !== owner)) continue;
        forgetLibrary(result, id);
      }
    }
    this.refresh();
  }

  label(key: string, action = t("已查", "Searched")) {
    const result = this.records.get(key);
    if (!result?.hits.size) return t("未查", "Unchecked");
    const count = result.hits.size;
    const progress = count < this.total ? t(`已查 ${count}/${this.total} 库`, `${count}/${this.total} searched`) : "";
    if (result.pick) return [progress, t("你已选定", "Picked")].filter(Boolean).join(" · ");
    const hits = [...result.hits.values()];
    if (progress) return progress;
    if (hits.some(hit => hit.shared)) return action + t(" · 同图多项", " · Shared icon");
    return hits.some(hit => hit.data.cards.length) ? action : action + t(" · 无匹配", " · No match");
  }

  remember(host: HTMLElement, data: VisualResponse, query: string, original?: VisualResponse, library = "") {
    const { dataset_id: owner, build_id: build } = data;
    const key = this.key;
    if (!key) return;
    if (typeof build !== "string" || !build.trim()) return this.clear(owner);
    for (const result of this.records.values()) {
      const prior = result.hits.get(owner);
      if (prior && prior.data.build_id !== build) { this.clear(owner); break; }
    }
    let result = this.records.get(key);
    if (!result || result.query !== query) {
      result = { query, hits: new Map() };
      this.records.set(key, result);
    }
    // Clearing a text refinement can restore the original response after restart().
    const batchEdition = this.batchEditions.get(data) ?? (original && this.batchEditions.get(original));
    result.hits.set(owner, { data, original, shared: !!host.querySelector(".visual-shared"), batchEdition });
    const links = [...host.querySelectorAll<HTMLAnchorElement>("a.visual-entry")];
    const prior = result.pick ?? result.recheck;
    const chosenLink = prior?.owner === owner && links.find(link => link.href === prior.href);
    if (prior?.owner === owner) {
      const item = chosenLink && pickedEntry(data, chosenLink.hash);
      result.pick = item && build === prior.build && item.id === prior.item?.id
        && item.entryType === prior.item.entryType && item.label === prior.item.label ? prior : undefined;
      if (chosenLink || !query || build !== prior.build) result.recheck = undefined;
    }
    const dialog = host.closest("dialog")!;
    for (const link of links) {
      const { href, hash } = link;
      const item = pickedEntry(data, hash);
      if (!item) continue;
      const name = [library, item.label].filter(Boolean).join(" · ");
      const pick = button("");
      pick.classList.add("icon-crop-pick");
      pick.title = name;
      pick.onclick = () => {
        if (!pick.isConnected || key !== this.key || this.records.get(key) !== result || result.hits.get(owner)?.data !== data
          || link.href !== href || data.dataset_id !== owner || data.build_id !== build || !this.keep(owner)) return;
        result.recheck = undefined;
        result.pick = pick.ariaPressed === "true" ? undefined : { owner, href, name, build, item };
        for (const control of dialog.querySelectorAll<HTMLButtonElement>(".icon-crop-pick")) {
          mark(control, control === pick && !!result.pick);
        }
        this.refresh();
        pick.scrollIntoView?.({ block: "nearest" });
      };
      const chosen = !!result.pick && chosenLink === link;
      mark(pick, chosen);
      link.after(pick);
      if (chosen) revealPickedIcon(link);
    }
  }
}

export function revealPickedIcon(target: HTMLElement) {
  const shared = target.closest("details");
  if (shared) shared.open = true;
  if (target.closest(".visual-card:nth-child(n+5)")) {
    target.closest(".multi-icon-cards")?.querySelector<HTMLButtonElement>('.multi-icon-more[aria-expanded="false"]')?.click();
  }
}

function mark(control: HTMLButtonElement, chosen: boolean) {
  control.ariaPressed = String(chosen);
  control.textContent = chosen ? t("已选定 · 撤销", "Picked · Undo") : t("选作本框结果", "Pick for this crop");
  control.setAttribute("aria-label", control.textContent + " · " + control.title);
}
