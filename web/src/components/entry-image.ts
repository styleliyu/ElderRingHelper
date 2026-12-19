import type { EntryImage, ImageResource } from "../api/types";
import { IMAGE_VARIANT_ZH_TO_EN, isEn, t } from "../i18n";

function imageNode(resource: ImageResource, name: string, lazy: boolean): HTMLImageElement {
  const image = document.createElement("img");
  image.src = resource.url;
  image.alt = isEn() ? `${name} icon` : `${name}的游戏图标`;
  image.width = resource.width;
  image.height = resource.height;
  image.loading = lazy ? "lazy" : "eager";
  image.decoding = "async";
  return image;
}

export function entryThumbnail(image: EntryImage | null | undefined, name: string): HTMLElement | null {
  if (!image) return null;
  const frame = document.createElement("span");
  frame.className = "entry-thumbnail";
  const img = imageNode(image.thumbnail, name, true);
  img.addEventListener("error", () => { img.hidden = true; }, { once: true });
  frame.append(img);
  return frame;
}

export function entryPicture(image: EntryImage | null | undefined, name: string): HTMLElement | null {
  if (!image) return null;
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
        img.src = variant.detail.url;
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
