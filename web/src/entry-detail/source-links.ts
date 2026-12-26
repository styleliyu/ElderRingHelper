import type { DetailSourceReference } from "../api/types";
import { t } from "../i18n";

export function publicSourceUrl(value?: string | null): URL | null {
  if (!value || !/^https:\/\//i.test(value)) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url : null;
  } catch {
    return null;
  }
}

const guideQueryKeys = new Set(["tab", "file_id", "BH", "v", "category", "t"]);

function guideSourceUrl(value?: string | null): URL | null {
  if (typeof value !== "string" || !value.startsWith("https://") || value.length > 1024
    || /[\s\\\u0000-\u001f\u007f]/u.test(value)) return null;
  const url = publicSourceUrl(value);
  const host = value.slice(8).split(/[/?#]/, 1)[0];
  if (!url || host !== url.hostname || !/^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}$/.test(host)
    || /\.(?:local|internal|localhost)$/.test(host)) return null;
  if (url.searchParams.size > 8 || (url.search && url.search.slice(1).split("&").some(pair => !pair.includes("=")))) return null;
  for (const [name, item] of url.searchParams) {
    if (!guideQueryKeys.has(name) || !/^[a-zA-Z0-9._-]{1,80}$/.test(item)) return null;
  }
  return url;
}

export function internalGuideText(value: string): boolean {
  return /[0-9a-f]{16,}|\b(?:sha(?:-?(?:1|224|256|384|512))?|md5|checksum|hash|engus|zhocn|jpnjp)\b/i.test(value)
    || /\b(?:(?:raw|row|icon|asset|param|item|skill|entity|source|effect|text|model|spirit_ash)[_ -]?)?id(?:[mf])?\b/i.test(value)
    || /\b(?:EquipParam\w*|\w*ParamId|(?:Weapon|Goods|Gem|Accessory|Protector|Npc|Arts|Magic)(?:Name|Caption|Info)(?:_dlc0[12])?|SB_Icon\w*|MENU_\w+)\b/i.test(value)
    || /\.(?:fmg|tpf|dds|dcx|csv|xml|jsonl?|sqlite3?|bnd|bin|param|layout|xlsx?|tsv|zip|7z|rar|png|jpe?g|webp)\b/i.test(value)
    || /\b(?:native menu (?:atlas|icon)|local (?:package|item identity)|same-release equipment parameters|(?:model|item) review|row\s*#?\d+)\b/i.test(value)
    || /(?:^|\s)er:[a-z_]+:|[a-z]:[\\/]|\\\\|参数表|导出文件|哈希|校验和|骨灰编号/i.test(value);
}

function publicRevision(value?: string | null): string {
  if (typeof value !== "string" || value.includes("..") || !/^[\p{L}\p{N}_ .’'·()+（）–-]{1,96}$/u.test(value)) return "";
  return value.replace(/(?:公开索引|public index read|reviewed|consulted) (?=\d{4}-\d{2}-\d{2})/gi, "")
    .split(/\s*·\s*/).filter(part => part && !internalGuideText(part)
      && !/^(?:(?:r|oldid |wiki )\d+|\d{5,}|[a-z-]+-guide|public table snapshot)$/i.test(part)).join(" · ");
}

function publicLocator(value?: string | null): string {
  if (!value || typeof value !== "string" || value.length > 200) return "";
  const normalized = value.replace(/\b\d{1,2}:\d{2}(?::\d{2})?\b/g, "time").replaceAll(" / ", " ");
  if (normalized.includes("..") || internalGuideText(value) || /^\d+$|(?:^|\s)\d{5,}(?=\s|$)/.test(normalized)) return "";
  return /^[\p{L}\p{N}_ .’'·()+（）,，、–—×-]+$/u.test(normalized) ? value : "";
}

type GuideSource = Pick<DetailSourceReference, "url" | "revision"> & { locator?: string | null; source_id?: string };

export function appendGuideSources(
  container: HTMLElement,
  sources: GuideSource[],
  imageUrl?: string | null,
): void {
  const links = new Map<string, { host: string; revision: string; locator: string }>();
  const image = guideSourceUrl(imageUrl);
  for (const source of sources) {
    const url = guideSourceUrl(source?.url);
    if (!url) continue;
    const revision = publicRevision(source.revision);
    const locator = publicLocator(source.locator);
    const previous = links.get(url.href);
    if (previous && (previous.locator || (!locator && previous.revision))) continue;
    links.set(url.href, { host: url.hostname, revision, locator });
  }
  if (image && !links.has(image.href)) links.set(image.href, { host: image.hostname, revision: "", locator: "" });
  if (!links.size) return;
  const row = document.createElement("details");
  row.className = "guide-sources";
  const heading = document.createElement("summary");
  heading.textContent = t("资料来源", "Sources") + " · " + links.size;
  row.append(heading);
  for (const [href, { host, revision, locator }] of links) {
    const anchor = document.createElement("a");
    anchor.className = "text-link";
    anchor.href = href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    const credit = href === image?.href ? t("配图", "Image") : "";
    anchor.textContent = [...new Set([credit, host, locator, revision].filter(Boolean))].join(" · ") + " ↗";
    row.append(anchor);
  }
  container.append(row);
}
