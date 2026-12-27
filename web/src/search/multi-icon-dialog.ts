import { datasetShortName, datasetVersion } from "../datasets";
import { t } from "../i18n";
import { encodeSelection, mountCropControls } from "./icon-dialog";
import { canLookupInLibrary, closeOnNavigation, confirmObject, createIconLookup } from "./icon-lookup";
import { createIconQuery } from "./icon-query";
import type { MultiIconOptions } from "./multi-icon";
import { createIconGroup, iconFilters } from "./multi-icon-groups";
import type { DisplayedIcon } from "./multi-icon-source";
import { button, node } from "./multi-results";
import type { SearchState } from "./state";
import "./multi-icon.css";

function destination(): string {
  const url = new URL(import.meta.env.VITE_API_BASE || location.href, location.href);
  const local = ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname);
  if (local) return t("原图留在本机。确认后只把选区发给本机服务。", "The original stays on this device. Only the crop goes to the local service after you confirm.");
  return t(
    `原图留在本机。确认后只把选区发给 ${url.host}。`,
    `The original stays on this device. Confirm to send only the crop to ${url.host}.`,
  );
}

export function openMultiIconDialog(
  trigger: HTMLButtonElement, options: MultiIconOptions, state: SearchState, pageSignal: AbortSignal, source?: DisplayedIcon,
): void {
  if (pageSignal.aborted) return;
  const dialog = node("dialog", "icon-dialog multi-icon-dialog");
  dialog.id = "multi-icon-dialog";
  const top = node("header", "multi-icon-heading");
  const title = node("h2", "", source ? t("跨库找相似图标", "Find similar icons across datasets")
    : t("跨库以图搜图", "Search datasets by image"));
  title.id = "multi-icon-heading";
  dialog.setAttribute("aria-labelledby", title.id);
  const close = button("button button--quiet", source ? t("返回词条", "Back to entry") : t("关闭", "Close"), () => dismiss());
  top.append(title, close);
  const layout = node("div", "multi-icon-layout");
  const setup = node("div", "multi-icon-setup");
  const privacy = node("p", "multi-icon-privacy", source ? t(
    "外观相似不代表同一物品。请打开词条核对名称和效果。",
    "Similar icons may represent different items. Open an entry to check its name and effects.",
  ) : destination());
  const sources = node("fieldset", "multi-icon-sources");
  const legend = node("legend", "");
  const apply = node("label", "multi-icon-apply");
  const filters = node("input", "");
  filters.type = "checkbox";
  filters.checked = true;
  apply.append(filters, t("沿用当前分类与图鉴筛选", "Use current categories and catalog filters"));
  apply.hidden = state.contentScope === "all" && !state.entityTypes.length && !Object.keys(state.catalogFilters ?? {}).length;
  const choices = node("div", "multi-icon-choices");
  const skipped = node("details", "multi-icon-skipped");
  const skippedTitle = node("summary", "");
  const excluded = node("div", "multi-icon-excluded");
  skipped.append(skippedTitle, excluded);
  const transport = node("small", "muted multi-icon-transport");
  sources.append(legend, apply, choices);
  if (source) sources.append(transport);
  sources.append(skipped);
  if (state.query) sources.append(node("small", "muted", t(
    "不沿用搜索框里的文字，搜图后可单独筛选。", "The main search text stays separate. Refine the image results below.",
  )));
  const members = [...new Map(options.choices.map(choice => [choice.id, choice])).values()];
  let selectedIds = members.map(choice => choice.id);
  const lookup = members.some(canLookupInLibrary) ? createIconLookup({
    root: options.api, ids: members.map(choice => choice.id), choices: members,
    client: owner => options.api.forDataset(owner), href: options.entryHref, selectedIds: () => selectedIds,
  }) : undefined;
  const groups = members.map(choice => createIconGroup(options, choice, update, source,
    canLookupInLibrary(choice) ? lookup?.choose : undefined));
  const crop = node("fieldset", source ? "multi-icon-current" : "multi-icon-crop");
  const verification = new AbortController();
  let verifying = false;
  let readPixels: (() => string) | undefined;
  const results = node("div", "multi-icon-matches");
  results.hidden = true;
  const progress = node("h3", "multi-icon-progress");
  progress.tabIndex = -1;
  progress.setAttribute("aria-live", "polite");
  const hint = node("p", "muted", source ? t(
    "结果按各库内的相似度排列。打开词条后保留原本选中的资料库。",
    "Results are ranked within each dataset. Opening an entry keeps your original dataset selection.",
  ) : t(
    "按各库内的图标相似度排列。外观相似的词条可能有不同效果。",
    "Icons are ranked within each dataset. Similar icons can have different effects.",
  ));
  const filter = createIconQuery(() => {
    if (!readPixels || pageSignal.aborted || !dialog.isConnected) return;
    lookup?.clear();
    // A newly checked library still needs explicit crop confirmation.
    for (const group of groups) {
      if (group.section.dataset.status) void group.search(readPixels, filter.value);
    }
    update();
  });
  results.append(progress, filter.panel, hint);
  if (lookup?.recovery) results.append(lookup.recovery);
  results.append(...groups.map(group => group.section));

  function update(): void {
    const selected = groups.filter(group => group.check.checked);
    selectedIds = groups.filter(group => group.check.checked || group.check.disabled).map(group => group.check.value);
    const n = selected.length;
    if (source) {
      const modes = new Set(selected.map(group => group.method));
      transport.textContent = [
        modes.has("reference") && t(
          "找相似外观时只标明资料库、版本、词条和所选款式，不发送图片。",
          "Similar icon search sends the library, version, entry and selected appearance by reference. No image is sent.",
        ),
        modes.has("entity") && t("在本库查找时只标明词条。", "Searches in this library send only the entry reference."),
        modes.has("rgb") && t(
          "找同款图标时会发送当前图标的缩小副本。",
          "Same icon search sends a small copy of the current icon.",
        ),
      ].filter(Boolean).join(" ");
      transport.hidden = !n;
    }
    legend.textContent = t(`本次搜图 · 已选 ${n} 库`, `This search · ${n} selected`);
    crop.disabled = !n;
    if (!n) legend.textContent = t("请至少选择一个可用库", "Select an available dataset");
    const count = (status: string) => selected.filter(group => group.section.dataset.status === status).length;
    const ready = count("ready"), pending = count("pending"), failed = count("failed");
    if (lookup?.recovery) lookup.recovery.hidden = !!pending || !!results.querySelector('[data-match="strong"]');
    results.hidden = !(ready + pending + failed);
    if (results.hidden) {
      filter.reset();
      if (!source) readPixels = undefined;
    } else filter.panel.hidden = false;
    dialog.toggleAttribute("data-matches", !results.hidden);
    const added = n - ready - pending - failed;
    const send = crop.querySelector("button");
    const searchAdded = filter.value
      ? t("在新增库中按图文搜", "Search new datasets with image and text")
      : t("在新增库中搜图", "Search newly selected datasets");
    if (send && source) {
      send.hidden = verifying || !added;
      send.disabled = send.hidden;
      send.textContent = readPixels ? searchAdded : t("重试核对图标", "Retry icon check");
    } else if (send) {
      send.disabled = !added || !!crop.querySelector("canvas")?.hidden;
      send.textContent = added && !results.hidden ? searchAdded : t("用选区搜图", "Search selection");
    }
    progress.textContent = [
      t(`已查 ${ready}/${n} 库`, `${ready}/${n} searched`),
      pending && t(`${pending} 库匹配中`, `${pending} matching`),
      failed && t(`${failed} 库未完成`, `${failed} failed`),
      added && (source ? t(`${added} 库待查询`, `${added} not searched`) : t(`${added} 库待确认选区`, `${added} awaiting confirmation`)),
    ].filter(Boolean).join(" · ");
  }

  function reset(): void {
    lookup?.clear();
    if (results.hidden) return;
    for (const group of groups) group.clear();
    update();
  }

  function configure(): void {
    lookup?.resetScope();
    reset();
    const active = iconFilters(state, filters.checked);
    for (const group of groups) {
      group.configure(active);
      (group.check.disabled ? excluded : choices).append(group.selector);
    }
    const n = excluded.childElementCount;
    skipped.hidden = !n;
    skippedTitle.textContent = t(`${n} 库不参与本次搜图`, n === 1 ? "1 dataset excluded" : `${n} datasets excluded`);
    if (!choices.childElementCount) skipped.open = true;
    update();
  }

  function submit(pixels: () => string): void {
    if (pageSignal.aborted || !dialog.isConnected || crop.disabled) return;
    readPixels = pixels;
    for (const group of groups) {
      if (group.check.checked && !group.section.dataset.status) void group.search(pixels, filter.value);
    }
    update();
    progress.focus({ preventScroll: true });
    progress.scrollIntoView?.({ block: "nearest" });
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
    const notice = node("p", "muted");
    notice.setAttribute("role", "status");
    card.append(preview, description);
    start = async () => {
      if (verification.signal.aborted || verifying || crop.disabled || !dialog.isConnected) return;
      if (readPixels && source.current()) { submit(readPixels); return; }
      verifying = true;
      update();
      notice.textContent = t("正在核对当前图标…", "Checking this icon…");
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
        submit(readPixels);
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
      const check = confirmObject({ ...source, build: source.reference.build_id }, lookup.choose, true);
      if (check) crop.append(check);
    }
    setup.append(crop, privacy, sources);
    disposeCrop = () => {
      verification.abort();
      readPixels = undefined;
      preview.removeAttribute("src");
    };
  } else {
    disposeCrop = mountCropControls(dialog, rgb => submit(() => rgb), reset);
    crop.append(node("legend", "", t("框选图标", "Crop one icon")), ...dialog.childNodes);
    setup.append(privacy, sources, crop);
  }
  if (lookup) setup.append(lookup.panel);
  layout.append(setup, results);
  dialog.append(top, layout);

  let disposed = false;
  function dismiss(): void {
    if (disposed) return;
    disposed = true;
    filter.reset();
    readPixels = undefined;
    for (const group of groups) group.clear();
    lookup?.dispose();
    disposeCrop();
    pageSignal.removeEventListener("abort", dismiss);
    window.removeEventListener("pagehide", dismiss);
    if (dialog.open && typeof dialog.close === "function") dialog.close();
    dialog.remove();
    trigger.setAttribute("aria-expanded", "false");
    trigger.removeAttribute("aria-controls");
    if (!pageSignal.aborted && trigger.isConnected) trigger.focus({ preventScroll: true });
  }

  pageSignal.addEventListener("abort", dismiss, { once: true });
  window.addEventListener("pagehide", dismiss, { once: true });
  dialog.addEventListener("close", dismiss, { once: true });
  dialog.addEventListener("cancel", event => { event.preventDefault(); dismiss(); });
  closeOnNavigation(dialog, dismiss);
  trigger.setAttribute("aria-expanded", "true");
  trigger.setAttribute("aria-controls", dialog.id);
  (trigger.closest(".multi-search, .entry-detail-content") ?? trigger.parentElement)?.append(dialog);
  if (typeof dialog.showModal === "function") dialog.showModal();
  else dialog.setAttribute("open", "");
  close.focus({ preventScroll: true });
  if (start) { update(); start(); }
}
