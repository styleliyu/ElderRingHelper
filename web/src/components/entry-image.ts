import { button as makeButton, element, statusElement } from "../dom";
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

function validIconSize(size: number): boolean {
  return Number.isInteger(size) && size > 0 && size <= 4096;
}

function usableIcon(resource: ImageResource | null | undefined, datasetId?: string): resource is ImageResource {
  if (!resource || typeof resource.url !== "string") return false;
  const path = resolveMediaUrl(resource.url);
  const match = /^\/(?:datasets\/([a-z][a-z0-9-]{0,47})\/)?media\/[a-z0-9_/-]+\.(?:png|webp)$/i.exec(path);
  if (datasetId?.endsWith("-guide") && match?.[1] !== datasetId) return false;
  return Boolean(match && (!datasetId || !match[1] || match[1] === datasetId))
    && validIconSize(resource.width) && validIconSize(resource.height);
}

function setImageSource(image: HTMLImageElement, resource: ImageResource): void {
  image.src = resolveMediaUrl(resource.url);
  image.width = resource.width;
  image.height = resource.height;
}

function imageNode(resource: ImageResource, name: string, lazy: boolean): HTMLImageElement {
  const image = element("img");
  setImageSource(image, resource);
  image.alt = isEn() ? `${name} icon` : `${name}的图标`;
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
  const frame = element("span", size === "compact" ? "entry-thumbnail entry-thumbnail--compact" : "entry-thumbnail");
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
  const figure = element("figure", "entry-picture");
  const button = makeButton("", undefined, "entry-picture__zoom");
  button.setAttribute("aria-haspopup", "dialog");
  button.setAttribute("aria-label", isEn() ? `Enlarge image of ${name}` : `放大${name}的图片`);
  const img = imageNode(image.detail, name, false);
  let selected = image.detail;
  button.append(img);
  const zoomLabel = t("放大图标", "Enlarge icon");
  const hint = element("figcaption", undefined, zoomLabel);
  const dialog = element("dialog", "entry-image-dialog");
  dialog.setAttribute("aria-label", isEn() ? `Enlarged image of ${name}` : `${name}的放大图片`);
  const close = makeButton(t("关闭图片", "Close image"), undefined, "button button--quiet entry-image-dialog__close");
  const title = element("strong", undefined, name);
  const tools = element("div", "entry-image-dialog__tools");
  tools.append(title, close);
  const display = element("div", "entry-image-dialog__display");
  const switcher = element("div", "entry-image-dialog__switcher");
  const selectedLabel = statusElement("span");
  const unavailable = () => t("图片暂时无法加载", "Image unavailable");
  const showSelected = (): void => {
    const enlarged = imageNode(selected, name, false);
    enlarged.addEventListener("error", () => {
      if (!display.contains(enlarged)) return;
      const message = statusElement("div", undefined, unavailable());
      message.append(makeButton(t("重试", "Retry"), () => {
        refresh();
        close.focus();
      }));
      display.replaceChildren(message);
    }, { once: true });
    display.replaceChildren(enlarged);
  };
  const refresh = (): void => {
    img.hidden = button.disabled = false;
    hint.textContent = zoomLabel;
    setImageSource(img, selected);
    if (dialog.open) showSelected();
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
    if (dialog.open) return;
    display.replaceChildren();
    const target = button.disabled ? figure.querySelector<HTMLButtonElement>('[aria-pressed="true"]') : button;
    target?.focus({ preventScroll: true });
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
    hint.textContent = unavailable();
  });
  figure.append(button, hint);
  if (variants.length) {
    const choices = element("div", "entry-picture__variants");
    choices.setAttribute("role", "group");
    choices.setAttribute("aria-label", t("图标样式", "Icon appearance"));
    const buttons = variants.map(variant => {
      const choice = makeButton(isEn() ? (IMAGE_VARIANT_ZH_TO_EN[variant.label] ?? variant.label) : variant.label);
      const active = variant.detail.url === image.detail.url;
      if (active) selectedLabel.textContent = choice.textContent;
      choice.setAttribute("aria-pressed", String(active));
      choice.onclick = () => {
        selected = variant.detail;
        selectedLabel.textContent = choice.textContent;
        refresh();
        figure.closest(".entry-heading")?.classList.toggle("entry-heading--wide", selected.width > selected.height * 1.2);
        for (const sibling of buttons) sibling.setAttribute("aria-pressed", String(sibling === choice));
      };
      return choice;
    });
    choices.append(...buttons);
    if (variants.length > 1) {
      const step = (direction: number): void => {
        const current = buttons.findIndex(choice => choice.getAttribute("aria-pressed") === "true");
        const next = buttons[(current + direction + buttons.length) % buttons.length];
        next?.click();
        if (!dialog.open) next?.focus();
      };
      switcher.append(
        makeButton(t("上一款", "Previous"), () => step(-1)),
        selectedLabel,
        makeButton(t("下一款", "Next"), () => step(1)),
      );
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
