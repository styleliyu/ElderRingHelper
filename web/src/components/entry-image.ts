import type { ApiClient } from "../api/client";
import type { EntryImage, ImageResource } from "../api/types";
import { IMAGE_VARIANT_ZH_TO_EN, isEn, t } from "../i18n";

export function resolveMediaUrl(url: string): string {
  const trimmed = url.trim();
  if (!trimmed) return "";
  if (trimmed.startsWith("/") || /^https?:\/\//i.test(trimmed)) return trimmed;
  return `/${trimmed}`;
}

function imageNode(resource: ImageResource, name: string, lazy: boolean): HTMLImageElement {
  const image = document.createElement("img");
  image.src = resolveMediaUrl(resource.url);
  image.alt = isEn() ? `${name} icon` : `${name}的游戏图标`;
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
): HTMLElement | null {
  if (!image?.thumbnail?.url?.trim()) return null;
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
  }, { once: true });
  frame.append(img);
  return frame;
}

export function hydrateEntryThumbnails(
  targets: Iterable<{ entityId: string; host: HTMLElement; label: string; size?: "default" | "compact" }>,
  api: Pick<ApiClient, "entrySummaries"> | null | undefined,
  signal?: AbortSignal,
): void {
  if (!api || typeof api.entrySummaries !== "function") return;
  const list = [...targets].filter((item) => item.entityId && item.host && !item.host.querySelector(".entry-thumbnail"));
  if (!list.length) return;
  const ids = [...new Set(list.map((item) => item.entityId))];
  void api.entrySummaries(ids, signal).then((summaries) => {
    if (signal?.aborted) return;
    for (const item of list) {
      if (!item.host.isConnected || item.host.querySelector(".entry-thumbnail")) continue;
      const summary = summaries.get(item.entityId);
      const thumb = entryThumbnail(summary?.image, item.label, item.size ?? "compact");
      if (thumb) item.host.prepend(thumb);
    }
  }).catch(() => { /* Summaries are optional visual enhancement; keep text links intact. */ });
}

export function entryPicture(image: EntryImage | null | undefined, name: string): HTMLElement | null {
  if (!image?.detail?.url?.trim()) return null;
  const figure = document.createElement("figure");
  figure.className = "entry-picture";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "entry-picture__zoom";
  button.setAttribute("aria-label", isEn() ? `Enlarge image of ${name}` : `放大${name}的图片`);
  const img = imageNode(image.detail, name, false);
  let selected = image.detail;
  button.append(img);
  const hint = document.createElement("figcaption");
  hint.textContent = t("点击图片放大", "Click image to enlarge");
  const dialog = document.createElement("dialog");
  dialog.className = "entry-image-dialog";
  dialog.setAttribute("aria-label", isEn() ? `Enlarged image of ${name}` : `${name}的放大图片`);
  const close = document.createElement("button");
  close.type = "button";
  close.className = "button button--quiet entry-image-dialog__close";
  close.textContent = t("关闭图片", "Close image");
  // Create the enlarged element on demand; lists never fetch detail resources.
  button.onclick = () => {
    dialog.replaceChildren(close, imageNode(selected, name, false));
    dialog.showModal();
  };
  close.onclick = () => dialog.close();
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener("close", () => button.focus());
  img.addEventListener("error", () => {
    if (!image.alternatives?.length) {
      const hero = figure.closest(".entry-heading--illustrated");
      figure.remove();
      hero?.classList.remove("entry-heading--illustrated");
      return;
    }
    img.hidden = true;
    button.disabled = true;
    hint.textContent = t("图片暂时无法加载", "Image unavailable");
  });
  figure.append(button, hint);
  if (image.alternatives?.length) {
    const choices = document.createElement("div");
    choices.className = "entry-picture__variants";
    for (const variant of image.alternatives) {
      const choice = document.createElement("button");
      choice.type = "button";
      choice.className = "button button--quiet";
      choice.textContent = isEn() ? (IMAGE_VARIANT_ZH_TO_EN[variant.label] ?? variant.label) : variant.label;
      choice.setAttribute("aria-pressed", String(variant.detail.url === image.detail.url));
      choice.onclick = () => {
        img.hidden = false;
        button.disabled = false;
        hint.textContent = t("点击图片放大", "Click image to enlarge");
        selected = variant.detail;
        img.src = resolveMediaUrl(variant.detail.url);
        img.width = variant.detail.width;
        img.height = variant.detail.height;
        for (const sibling of choices.querySelectorAll("button")) sibling.setAttribute("aria-pressed", String(sibling === choice));
      };
      choices.append(choice);
    }
    figure.append(choices);
  }
  figure.append(dialog);
  return figure;
}
