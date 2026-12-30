import { deferWhilePressed, statusElement } from "../dom";
import { datasetShortName, datasetVersion, isGuideDataset, isNameOnlyCatalog } from "../dataset-selection";
import { t } from "../i18n";
import { cropPrivacy, encodeSelection, imageFilterLabels, mountCropControls, revealIconMatches } from "./icon-dialog";
import { canLookupInLibrary, bindIconDialog, confirmObject, createIconLookup } from "./icon-lookup";
import { createIconQuery, CropReview, noIconQueryMatches } from "./icon-query";
import type { MultiIconOptions } from "./multi-icon";
import { createIconGroup, iconFilters } from "./multi-icon-groups";
import type { DisplayedIcon } from "./multi-icon-source";
import { button, node } from "./multi-results";
import type { SearchState } from "./state";
import "./multi-icon.css";

export function openMultiIconDialog(
  trigger: HTMLButtonElement, options: MultiIconOptions, state: SearchState, pageSignal: AbortSignal, source?: DisplayedIcon,
): void {
  if (pageSignal.aborted) return;
  const selection = options.api.selectionSignal;
  const dialog = node("dialog", "icon-dialog multi-icon-dialog");
  dialog.id = "multi-icon-dialog";
  const top = node("header", "multi-icon-heading");
  const title = node("h2", "", source ? t("跨库找相似图标", "Find similar icons across datasets")
    : t("以图搜图", "Search by image"));
  title.id = "multi-icon-heading";
  dialog.setAttribute("aria-labelledby", title.id);
  const close = button("button button--quiet", source ? t("返回词条", "Back to entry") : t("关闭", "Close"), () => dismiss());
  top.append(title, close);
  const layout = node("div", "multi-icon-layout");
  const setup = node("div", "multi-icon-setup");
  const url = new URL(import.meta.env.VITE_API_BASE || location.href, location.href);
  const local = ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname);
  const privacy = node("p", "multi-icon-privacy", source ? t(
    "外观相似不代表同一物品，请核对名称和效果。",
    "Similar icons may represent different items. Check names and effects.",
  ) : cropPrivacy(local ? undefined : url.host));
  const sources = node("fieldset", "multi-icon-sources");
  const legend = node("legend", "");
  const apply = node("label", "multi-icon-apply");
  const filters = node("input", "");
  filters.type = "checkbox";
  filters.checked = true;
  const labels = imageFilterLabels(trigger);
  apply.append(filters, labels ? t("沿用筛选", "Use filters") + " · " + labels
    : t("沿用当前分类与图鉴筛选", "Use current categories and catalog filters"));
  apply.hidden = state.contentScope === "all" && !state.entityTypes.length && !Object.keys(state.catalogFilters ?? {}).length;
  const choices = node("div", "multi-icon-choices");
  const skipped = node("details", "multi-icon-skipped");
  const skippedTitle = node("summary", "", t("不参与本次搜图的资料库", "Excluded datasets"));
  const excluded = node("div", "multi-icon-excluded");
  skipped.append(skippedTitle, excluded);
  const transport = node("small", "muted multi-icon-transport");
  sources.append(legend, apply, choices);
  if (source) sources.append(transport);
  sources.append(skipped);
  if (state.query) sources.append(node("small", "muted", t(
    "搜图时不沿用搜索词。", "The main search text is excluded.",
  )));
  const catalogue = source ? [] : (options.iconChoices?.() ?? []).filter(choice => choice.available);
  const members = [...new Map([...options.choices, ...catalogue].map(choice => [choice.id, choice])).values()];
  const scope = node("details", "icon-libraries");
  const summary = node("summary", "");
  const selectAll = button("button button--quiet", t("全选可用库", "Select all available"), () => {
    for (const group of groups) if (!group.check.disabled && !group.check.checked) group.check.click();
    summary.focus();
  });
  scope.append(summary, sources);
  if (!source) sources.insertBefore(selectAll, skipped);
  let selectedIds = members.map(choice => choice.id);
  const lookup = members.some(canLookupInLibrary) ? createIconLookup({
    root: options.api, ids: members.map(choice => choice.id), choices: members,
    client: owner => options.api.forDataset(owner), href: options.entryHref, selectedIds: () => selectedIds,
  }) : undefined;
  const review = source ? undefined : new CropReview((result, pixels) => {
    if (pageSignal.aborted || !dialog.isConnected || crop.disabled) return;
    readPixels = pixels;
    filter.reset(result.query);
    for (const group of groups) {
      const hit = result.hits.get(group.check.value);
      if (hit && group.check.checked) void group.search(pixels, result.query, false, hit);
    }
    update();
    if (!results.hidden) reveal();
  });
  const verification = new AbortController();
  const press = deferWhilePressed(dialog, verification.signal);
  const settled = () => press.pressed() ? new Promise<void>(resolve => press.run(resolve)) : undefined;
  const groups = members.map(choice => createIconGroup(options, choice, update, settled, source,
    canLookupInLibrary(choice) ? lookup?.choose : undefined, review));
  const crop = node("fieldset", source ? "multi-icon-current" : "multi-icon-crop");
  let sourceLookup: HTMLButtonElement | undefined;
  let verifying = false;
  let readPixels: (() => string) | undefined;
  const results = node("div", "multi-icon-matches");
  results.hidden = true;
  const progress = node("h3", "multi-icon-progress");
  progress.setAttribute("aria-live", "polite");
  const filter = createIconQuery(() => {
    if (!readPixels || pageSignal.aborted || !dialog.isConnected) return;
    lookup?.clear();
    review?.restart(filter.value);
    // A newly checked library still needs explicit crop confirmation.
    for (const group of groups) {
      if (group.section.dataset.status) void group.search(readPixels, filter.value, true);
    }
    update();
  });
  results.append(progress, filter.panel);
  results.append(...groups.map(group => group.section));
  if (lookup?.recovery) results.append(lookup.recovery);

  function reveal() {
    const ready = results.matches("[data-complete]:not([data-empty])");
    revealIconMatches(ready ? filter.panel : progress);
  }

  function update(): void {
    const selected = groups.filter(group => group.check.checked);
    selectedIds = groups.filter(group => group.enabled).map(group => group.check.value);
    const n = selected.length;
    if (source) {
      if (sourceLookup) sourceLookup.disabled = !selectedIds.includes(source.owner);
      const modes = new Set(selected.map(group => group.method));
      transport.textContent = [
        modes.has("reference") && t(
          "相似外观仅提交库、版本、词条和款式，不发送图片。",
          "Similar icon search uses library, version, entry and appearance references. No image is sent.",
        ),
        modes.has("entity") && t("本库查找仅标明词条。", "This library uses the entry reference only."),
        modes.has("rgb") && t(
          "同款图标会发送缩略图。",
          "Same icon search sends a small copy of the icon.",
        ),
      ].filter(Boolean).join(" ");
      transport.hidden = !n;
    }
    legend.textContent = t(`本次搜图 · 已选 ${n} 库`, `This search · ${n} selected`);
    const available = groups.filter(group => !group.check.disabled).length;
    const names = selected.map(group => group.selector.querySelector("span")!.textContent).join("、");
    const label = n && n <= 2 ? names : t(`已选 ${n} 库`, `${n} selected`);
    selectAll.hidden = available === n;
    crop.disabled = !n;
    if (!n) {
      scope.open = true;
      legend.textContent = t("请至少选择一个可用库", "Select an available dataset");
    }
    summary.textContent = n ? t(`搜图库 · ${label}`, `Search in · ${label}`) : legend.textContent;
    const count = (status: string) => selected.filter(group => group.section.dataset.status === status).length;
    const ready = count("ready"), pending = count("pending"), failed = count("failed");
    const waiting = count("waiting");
    if (lookup?.recovery) lookup.recovery.hidden = !ready || !!(pending + waiting + failed) || !!results.querySelector('[data-match="strong"]');
    const started = ready + pending + failed + waiting;
    results.hidden = !started && !source;
    if (!started) {
      dialog.removeAttribute("data-review");
      filter.reset();
      if (!source) readPixels = undefined;
    } else filter.panel.hidden = false;
    if (review) { review.total = n; review.refresh(); }
    const added = n - ready - pending - failed;
    const send = crop.querySelector<HTMLButtonElement>(source ? "button" : "canvas + button");
    const searchAdded = waiting ? t("在待查库中搜图", "Search pending datasets") : filter.value
      ? t("在新增库中按图文搜", "Search new datasets with image and text")
      : t("在新增库中搜图", "Search newly selected datasets");
    if (send && source) {
      send.hidden = verifying || !added;
      send.disabled = send.hidden;
      send.textContent = readPixels ? searchAdded : t("重试核对图标", "Retry icon check");
    } else if (send) {
      const canvas = crop.querySelector("canvas");
      send.toggleAttribute("data-view-only", !results.hidden && !added);
      send.disabled = !!send.hidden || !n || !!canvas?.hidden || !!canvas?.inert || canvas?.ariaInvalid === "true";
      if (!results.hidden) send.textContent = added ? searchAdded : t("查看结果", "View matches");
    }
    const complete = !source && ready === n && n > 0;
    const noMatches = complete && !results.querySelector(".visual-grid");
    const focus = document.activeElement;
    results.toggleAttribute("data-complete", complete);
    if (noMatches) results.dataset.empty = filter.value ? "text" : "";
    else delete results.dataset.empty;
    if (complete && !noMatches && focus === progress) {
      filter.panel.tabIndex = -1;
      filter.panel.focus({ preventScroll: true });
    }
    if (noMatches && !filter.value && !apply.hidden && filters.checked) {
      summary.textContent = [t("调整筛选", "Review filters"), label, labels].filter(Boolean).join(" · ");
    }
    progress.textContent = noMatches ? (filter.value ? noIconQueryMatches() : t("没有匹配的图标", "No matching icons")) : [
      t(`已查 ${ready}/${n} 库`, `${ready}/${n} searched`),
      pending && t(`${pending} 库匹配中`, `${pending} matching`),
      failed && t(`${failed} 库未完成`, `${failed} failed`),
      added && (source ? t(`${added} 库待查询`, `${added} not searched`) : t(`${added} 库待确认选区`, `${added} awaiting confirmation`)),
    ].filter(Boolean).join(" · ");
    if (waiting && send && !source) {
      progress.append(button("button button--secondary icon-confirm", searchAdded, () => send.click()));
    }
    if (noMatches && focus?.closest(".multi-icon-group") && results.contains(focus)) reveal();
  }

  function reset(reading = false): void {
    if (reading) lookup?.resetScope();
    else lookup?.clear();
    if (results.hidden) return;
    for (const group of groups) group.clear();
    update();
  }

  function configure(): void {
    lookup?.resetScope();
    reset();
    review?.clear();
    const active = iconFilters(state, filters.checked);
    for (const group of groups) {
      group.configure(active);
      (group.check.disabled ? excluded : choices).append(group.selector);
    }
    skipped.hidden = !excluded.childElementCount;
    if (!choices.childElementCount) skipped.open = true;
    update();
  }

  function submit(pixels: () => string, show = true): void {
    if (pageSignal.aborted || !dialog.isConnected || crop.disabled) return;
    readPixels = pixels;
    for (const group of groups) {
      if (group.check.checked && group.section.hidden) void group.search(pixels, filter.value);
    }
    update();
    if (show && !results.hidden) { scope.open = false; reveal(); }
  }

  filters.onchange = configure;
  choices.addEventListener("change", () => lookup?.resetScope());
  configure();
  let start: (() => void) | undefined;
  let disposeCrop: () => void;
  if (source) {
    const owner = members.find(choice => choice.id === source.owner)!;
    const card = node("div", "multi-icon-origin");
    const preview = node("img", "");
    preview.hidden = true;
    preview.alt = source.name;
    preview.decoding = "async";
    const description = node("div", "");
    const edition = [datasetShortName(owner), datasetVersion(owner)].filter(Boolean).join(" · ");
    description.append(node("strong", "", source.name), node("small", "muted", edition));
    const notice = statusElement("p", "muted");
    notice.tabIndex = -1;
    card.append(preview, description);
    start = async () => {
      if (verification.signal.aborted || verifying || crop.disabled || !dialog.isConnected) return;
      if (readPixels && source.current()) { submit(readPixels); return; }
      verifying = true;
      notice.textContent = t("正在核对当前图标…", "Checking this icon…");
      if (crop.contains(document.activeElement)) notice.focus();
      update();
      const focused = document.activeElement;
      const position = dialog.scrollTop;
      try {
        const img = await source.verify(verification.signal);
        if (verification.signal.aborted || !dialog.isConnected) return;
        if (!source.current()) throw new Error();
        // Read pixels only on demand for a legacy matcher. Reference queries work without canvas access.
        let encoded: string | undefined;
        readPixels = () => encoded ??= encodeSelection(img);
        preview.src = source.reference.detail_url;
        preview.hidden = false;
        notice.textContent = "";
        submit(readPixels, document.activeElement === focused && dialog.scrollTop === position);
      } catch {
        if (verification.signal.aborted || !dialog.isConnected) return;
        readPixels = undefined;
        preview.hidden = true;
        notice.textContent = t("无法核对图标或资料版本，请重试或刷新词条。",
          "Cannot verify the icon or dataset version. Retry or refresh the entry.");
      } finally {
        verifying = false;
        if (dialog.isConnected) update();
      }
    };
    crop.append(node("legend", "", t("当前图标", "Current icon")), card, notice,
      button("button button--secondary", "", start));
    if (lookup && canLookupInLibrary(owner)) {
      sourceLookup = confirmObject({ ...source, build: source.reference.build_id }, lookup.choose, true);
      if (sourceLookup) crop.append(sourceLookup);
    }
    setup.append(crop, privacy, sources);
    disposeCrop = () => {
      readPixels = undefined;
      preview.removeAttribute("src");
    };
  } else {
    const dataset = options.api.datasetId;
    disposeCrop = mountCropControls(dialog, rgb => submit(() => rgb), reset, review, {
      library: options.library,
      topics: () => {
        const vanilla = members.filter(choice => choice.id === "eldenring");
        if (pageSignal.aborted || options.api.datasetId !== dataset || !selectedIds.includes("eldenring")
          || vanilla.length !== 1 || !vanilla[0]?.available || vanilla[0].capabilities?.wiki_topics !== true) return;
        return options.api.forDataset("eldenring");
      },
      canCompare: owner => members.some(choice => choice.id === owner && !isNameOnlyCatalog(choice)
        && choice.capabilities?.detail !== false && (!isGuideDataset(choice) || !!choice.mod_collection?.items)),
      current: owner => !pageSignal.aborted && options.api.datasetId === dataset
        && members.some(choice => choice.id === owner && choice.available && choice.capabilities?.icon_search)
        && groups.some(group => group.check.value === owner && group.check.checked && !group.check.disabled),
    }, lookup, {
      api: options.api,
      targets: () => {
        const selected = groups.filter(group => group.check.checked);
        if (pageSignal.aborted || crop.disabled || options.api.datasetId !== dataset) return [];
        const targets = selected.map(group => group.batchTarget()).filter(target => target !== undefined);
        return targets.length === selected.length ? targets : [];
      },
      scope: () => JSON.stringify([filters.checked, filter.value, iconFilters(state, filters.checked)]),
    }, title);
    const workspace = dialog.querySelector<HTMLElement>(".icon-workspace");
    if (workspace) {
      const pane = workspace.querySelector<HTMLElement>(".icon-matches")!;
      workspace.remove();
      crop.append(...dialog.childNodes, workspace.querySelector(".icon-editor")!);
      workspace.prepend(crop);
      const file = crop.querySelector("input")!;
      file.title = privacy.textContent!;
      pane.querySelector(".icon-selection")!.after(scope);
      if (!local) scope.after(privacy);
      pane.append(results);
      if (lookup) pane.append(lookup.panel);
      setup.append(workspace);
    } else {
      crop.append(...dialog.childNodes);
      setup.append(privacy, sources, crop);
    }
  }
  if (!setup.contains(results)) {
    if (lookup) setup.append(lookup.panel);
    layout.append(setup, results);
  } else layout.append(setup);
  dialog.append(top, layout);

  let disposed = false;
  function dismiss(): void {
    if (disposed) return;
    disposed = true;
    verification.abort();
    filter.reset();
    readPixels = undefined;
    for (const group of groups) group.clear();
    lookup?.dispose();
    disposeCrop();
    unbind();
    selection?.removeEventListener("abort", dismiss);
    if (dialog.open && typeof dialog.close === "function") dialog.close();
    dialog.remove();
    trigger.setAttribute("aria-expanded", "false");
    trigger.removeAttribute("aria-controls");
    if (!pageSignal.aborted && !selection?.aborted && trigger.isConnected) trigger.focus({ preventScroll: true });
  }

  const unbind = bindIconDialog(dialog, pageSignal, dismiss);
  selection?.addEventListener("abort", dismiss, { once: true });
  trigger.setAttribute("aria-expanded", "true");
  trigger.setAttribute("aria-controls", dialog.id);
  const form = trigger.closest("form");
  if (form) form.after(dialog);
  else (trigger.closest(".multi-search, .entry-detail-content") ?? trigger.parentElement)?.append(dialog);
  if (typeof dialog.showModal === "function") dialog.showModal();
  else dialog.setAttribute("open", "");
  close.focus({ preventScroll: true });
  if (start) { update(); start(); }
}
