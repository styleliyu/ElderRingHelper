import type { ApiClient } from "../api/client";
import type { EntryImage, ImageResource } from "../api/types";
import { IMAGE_VARIANT_ZH_TO_EN, isEn, t } from "../i18n";
import { fitCatalogIcon } from "./entry-icon-fit";

export function resolveMediaUrl(url: string): string {
  const trimmed = url.trim();
  if (!trimmed) return "";
  if (trimmed.startsWith("/") || /^https?:\/\//i.test(trimmed)) return trimmed;
  return `/${trimmed}`;
}

function usableIcon(resource: ImageResource | null | undefined, datasetId?: string): resource is ImageResource {
  if (!resource || typeof resource.url !== "string") return false;
  const path = resolveMediaUrl(resource.url);
  const match = /^\/(?:datasets\/([a-z][a-z0-9-]{0,47})\/)?media\/[a-z0-9_/-]+\.(?:png|webp)$/i.exec(path);
  if (datasetId?.endsWith("-guide") && match?.[1] !== datasetId) return false;
  return Boolean(match && (!datasetId || !match[1] || match[1] === datasetId))
    && Number.isInteger(resource.width) && Number.isInteger(resource.height)
    && resource.width > 0 && resource.height > 0 && Math.max(resource.width, resource.height) <= 4096;
}

function imageNode(resource: ImageResource, name: string, lazy: boolean): HTMLImageElement {
  const image = document.createElement("img");
  image.src = resolveMediaUrl(resource.url);
  image.alt = isEn() ? `${name} icon` : `${name}的图标`;
  image.width = resource.width;
  image.height = resource.height;
  image.loading = lazy ? "lazy" : "eager";
  image.decoding = "async";
  return image;
}

export function entryThumbnail(
  image: EntryImage | null | undefined,
  name: string,
  size: "default" | "compact" = "default",
  datasetId?: string,
): HTMLElement | null {
  if (!usableIcon(image?.thumbnail, datasetId)) return null;
  const frame = document.createElement("span");
  frame.className = size === "compact" ? "entry-thumbnail entry-thumbnail--compact" : "entry-thumbnail";
  const img = imageNode(image.thumbnail, name, true);
  const removeOnBroken = (): void => {
    img.hidden = true;
    frame.remove();
  };
  img.addEventListener("error", removeOnBroken, { once: true });
  img.addEventListener("load", () => {
    if (img.naturalWidth === 0) removeOnBroken();
    else if (size === "default" && datasetId?.endsWith("-guide") && usableIcon(image.detail, datasetId)) {
      fitCatalogIcon(img, datasetId, resolveMediaUrl(image.detail.url));
    }
  }, { once: true });
  frame.append(img);
  return frame;
}

export function hydrateEntryThumbnails(
  targets: Iterable<{ entityId: string; host: HTMLElement; label: string; size?: "default" | "compact" }>,
  api: (Pick<ApiClient, "entrySummaries"> & Partial<Pick<ApiClient, "datasetId">>) | null | undefined,
  signal?: AbortSignal,
  expectedBuild?: string,
): void {
  if (!api || typeof api.entrySummaries !== "function") return;
  const datasetId = api.datasetId;
  const list = [...targets].filter((item) => item.entityId && item.host && !item.host.querySelector(".entry-thumbnail"));
  if (!list.length) return;
  const ids = [...new Set(list.map((item) => item.entityId))];
  void api.entrySummaries(ids, signal, expectedBuild).then((summaries) => {
    if (signal?.aborted || api.datasetId !== datasetId) return;
    for (const item of list) {
      if (!item.host.isConnected || item.host.querySelector(".entry-thumbnail")) continue;
      const summary = summaries.get(item.entityId);
      if (!summary || summary.entity_id !== item.entityId) continue;
      const thumb = entryThumbnail(summary.image, item.label, item.size ?? "compact", datasetId);
      if (thumb) item.host.prepend(thumb);
    }
  }).catch(() => { /* Summaries are optional visual enhancement; keep text links intact. */ });
}

export function entryPicture(image: EntryImage | null | undefined, name: string, datasetId?: string): HTMLElement | null {
  if (!usableIcon(image?.detail, datasetId)) return null;
  const variants = image.alternatives?.filter(variant => usableIcon(variant.detail, datasetId)) ?? [];
  const figure = document.createElement("figure");
  figure.className = "entry-picture";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "entry-picture__zoom";
  button.setAttribute("aria-haspopup", "dialog");
  button.setAttribute("aria-label", isEn() ? `Enlarge image of ${name}` : `放大${name}的图片`);
  const img = imageNode(image.detail, name, false);
  let selected = image.detail;
  button.append(img);
  const hint = document.createElement("figcaption");
  const zoomLabel = t("放大图标", "Enlarge icon");
  hint.textContent = zoomLabel;
  const dialog = document.createElement("dialog");
  dialog.className = "entry-image-dialog";
  dialog.setAttribute("aria-label", isEn() ? `Enlarged image of ${name}` : `${name}的放大图片`);
  const close = document.createElement("button");
  close.type = "button";
  close.className = "button button--quiet entry-image-dialog__close";
  close.textContent = t("关闭图片", "Close image");
  const title = document.createElement("strong");
  title.textContent = name;
  const tools = document.createElement("div");
  tools.className = "entry-image-dialog__tools";
  tools.append(title, close);
  const display = document.createElement("div");
  display.className = "entry-image-dialog__display";
  const switcher = document.createElement("div");
  switcher.className = "entry-image-dialog__switcher";
  const selectedLabel = document.createElement("span");
  selectedLabel.setAttribute("role", "status");
  const showSelected = (): void => {
    const enlarged = imageNode(selected, name, false);
    enlarged.addEventListener("error", () => {
      if (display.contains(enlarged)) display.textContent = t("图片暂时无法加载", "Image unavailable");
    }, { once: true });
    display.replaceChildren(enlarged);
  };
  button.onclick = () => {
    showSelected();
    dialog.replaceChildren(tools, display);
    if (switcher.childElementCount) dialog.append(switcher);
    dialog.showModal();
    close.focus();
  };
  close.onclick = () => dialog.close();
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener("close", () => {
    display.replaceChildren();
    button.focus({ preventScroll: true });
  });
  img.addEventListener("error", () => {
    if (!variants.length) {
      const hero = figure.closest(".entry-heading--illustrated");
      figure.remove();
      hero?.classList.remove("entry-heading--illustrated", "entry-heading--wide");
      return;
    }
    img.hidden = true;
    button.disabled = true;
    hint.textContent = t("图片暂时无法加载", "Image unavailable");
  });
  figure.append(button, hint);
  if (variants.length) {
    const choices = document.createElement("div");
    choices.className = "entry-picture__variants";
    choices.setAttribute("role", "group");
    choices.setAttribute("aria-label", t("图标样式", "Icon appearance"));
    for (const variant of variants) {
      const choice = document.createElement("button");
      choice.type = "button";
      choice.className = "button button--quiet";
      choice.textContent = isEn() ? (IMAGE_VARIANT_ZH_TO_EN[variant.label] ?? variant.label) : variant.label;
      if (variant.detail.url === image.detail.url) selectedLabel.textContent = choice.textContent;
      choice.setAttribute("aria-pressed", String(variant.detail.url === image.detail.url));
      choice.onclick = () => {
        img.hidden = false;
        button.disabled = false;
        hint.textContent = zoomLabel;
        selected = variant.detail;
        selectedLabel.textContent = choice.textContent;
        img.src = resolveMediaUrl(variant.detail.url);
        img.width = variant.detail.width;
        img.height = variant.detail.height;
        figure.closest(".entry-heading")?.classList.toggle("entry-heading--wide", selected.width > selected.height * 1.2);
        if (dialog.open) showSelected();
        for (const sibling of choices.querySelectorAll("button")) sibling.setAttribute("aria-pressed", String(sibling === choice));
      };
      choices.append(choice);
    }
    if (variants.length > 1) {
      const step = (direction: number): void => {
        const buttons = [...choices.querySelectorAll("button")];
        const current = buttons.findIndex(choice => choice.getAttribute("aria-pressed") === "true");
        const next = (current + direction + buttons.length) % buttons.length;
        buttons[next]?.click();
        if (!dialog.open) buttons[next]?.focus();
      };
      const previous = document.createElement("button");
      const next = document.createElement("button");
      previous.type = next.type = "button";
      previous.className = next.className = "button button--quiet";
      previous.textContent = t("上一款", "Previous");
      next.textContent = t("下一款", "Next");
      previous.onclick = () => step(-1);
      next.onclick = () => step(1);
      switcher.append(previous, selectedLabel, next);
      const switchVariant = (event: KeyboardEvent): void => {
        if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey
          || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        step(event.key === "ArrowLeft" ? -1 : 1);
      };
      choices.addEventListener("keydown", switchVariant);
      dialog.addEventListener("keydown", switchVariant);
    }
    figure.append(choices);
  }
  figure.append(dialog);
  return figure;
}
