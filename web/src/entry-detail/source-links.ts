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

function publicRevision(value?: string | null): string {
  if (typeof value !== "string" || value.includes("..") || /[0-9a-f]{16,}/i.test(value)) return "";
  return /^[\p{L}\p{N}_ .’'·()+（）–-]{1,96}$/u.test(value) ? value : "";
}

export function appendGuideSources(container: HTMLElement, sources: DetailSourceReference[]): void {
  const links = new Map<string, { host: string; revision: string }>();
  for (const source of sources) {
    const url = guideSourceUrl(source.url);
    if (!url || links.has(url.href)) continue;
    const revision = publicRevision(source.revision);
    links.set(url.href, { host: url.hostname, revision });
  }
  if (!links.size) return;
  const row = document.createElement("div");
  row.className = "guide-sources";
  const heading = document.createElement("strong");
  heading.textContent = t("资料来源", "Sources");
  row.append(heading);
  for (const [href, { host, revision }] of links) {
    const anchor = document.createElement("a");
    anchor.className = "text-link";
    anchor.href = href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    anchor.textContent = [host, revision].filter(Boolean).join(" · ") + " ↗";
    row.append(anchor);
  }
  container.append(row);
}
